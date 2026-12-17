"""The git questions the digest asks: which repo a folder belongs to, and my commits in it.

Nothing here raises. Without git, or for a folder git can't read, the answer says why.
"""

import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

GIT_TIMEOUT = 10  # seconds; a folder on a stalled network drive shouldn't hang the digest
LOG_TIMEOUT = 30
FIELD_SEP = "\x1f"
# Claude Code puts worktrees here; once removed, the folder name still marks the checkout.
CLAUDE_WORKTREE = re.compile(r"^(.*/\.claude/worktrees/[^/]+)(/|$)")


@dataclass(frozen=True)
class GitResult:
    out: str = ""
    problem: str = ""  # why git gave no answer; empty when it did


def run_git(folder, *args, timeout=GIT_TIMEOUT):
    try:
        result = subprocess.run(
            ["git", "-C", folder, *args],
            capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
            timeout=timeout,
        )
    except FileNotFoundError:
        return GitResult(problem="git isn't installed")
    except subprocess.TimeoutExpired:
        return GitResult(problem=f"git took over {timeout} seconds")
    except OSError as e:
        return GitResult(problem=f"git couldn't run: {e}")
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        return GitResult(problem=lines[0] if lines else f"git exited with {result.returncode}")
    return GitResult(out=result.stdout)


def is_not_a_repo(problem):
    return "not a git repository" in problem


@dataclass(frozen=True)
class Repo:
    main_folder: str  # the main repo folder, so a worktree maps to the repo it came from
    checkout_top: str  # the top of the checkout the cwd is in, spelled like the cwd


@dataclass(frozen=True)
class Lookup:
    repo: Repo = None  # None outside git, or when git couldn't answer
    problem: str = ""  # why git couldn't answer, when it's not just "not a repo"


def find_repo(cwd):
    """The repo holding cwd.

    A folder that's gone (a removed worktree, a deleted subfolder) is looked up from its
    nearest existing parent. The checkout top is worked out from cwd's own spelling, so
    symlinked folders and Windows short names still match the transcript's file paths.
    """
    folder = existing_parent(cwd)
    if folder is None:
        return Lookup()
    result = run_git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir",
                     "--is-inside-work-tree", "--show-prefix")
    if result.problem:
        return Lookup(problem="" if is_not_a_repo(result.problem) else result.problem)
    lines = result.out.splitlines() + [""]
    common, in_work_tree, prefix = Path(lines[0]), lines[1] == "true", lines[2]
    main_folder = str(common.parent if common.name == ".git" else common)
    if not in_work_tree:  # inside .git itself, or a bare repo
        return Lookup(Repo(main_folder, main_folder))
    top = strip_suffix(folder.replace("\\", "/"), prefix.rstrip("/"))
    if folder != cwd:
        removed = CLAUDE_WORKTREE.match(cwd.replace("\\", "/"))
        if removed:
            top = removed.group(1)
    return Lookup(Repo(main_folder, top))


def strip_suffix(path, suffix):
    if suffix and path.rstrip("/").endswith("/" + suffix):
        return path.rstrip("/")[: -len(suffix) - 1]
    return path


def existing_parent(cwd):
    """cwd, or its nearest parent folder that exists. None for a path from another OS."""
    if not os.path.isabs(cwd):
        return None
    path = Path(cwd)
    while not path.is_dir():
        if path.parent == path:
            return None
        path = path.parent
    return str(path)


@dataclass(frozen=True)
class Commit:
    time: datetime  # author date
    short_hash: str
    branch: str  # a branch the commit was reached from
    subject: str


@dataclass(frozen=True)
class CommitLookup:
    commits: list
    problem: str = ""


def my_commits(main_folder, emails, start, end):
    """Commits on local or remote branches whose author email is one of `emails` and
    whose author date falls in [start, end), oldest first.

    Stash and notes refs aren't read. A commit amended or rebased after a push, so that
    an old copy with the same author date and subject is still on a remote branch,
    counts once. A commit git can't date properly is skipped.
    """
    # --since filters on the committer date and stops at the first commit older than it.
    # A day's margin covers commits whose committer date is a little before their author date.
    since = (start - timedelta(days=1)).isoformat()
    result = run_git(main_folder, "log", "--branches", "--remotes", "HEAD", "--no-merges", "--source",
                     f"--since={since}", "--abbrev=7",
                     f"--format=%h{FIELD_SEP}%aI{FIELD_SEP}%ae{FIELD_SEP}%S{FIELD_SEP}%s",
                     timeout=LOG_TIMEOUT)
    if result.problem:
        if "does not have any commits" in result.problem or "unknown revision" in result.problem:
            return CommitLookup([])  # a repo with no commits yet
        return CommitLookup([], result.problem)
    wanted = {e.lower() for e in emails}
    commits = {}  # (author date, subject) -> Commit; git lists the newest copy first
    for row in result.out.splitlines():
        parts = row.split(FIELD_SEP, 4)
        if len(parts) != 5:
            continue
        short_hash, when, email, source, subject = parts
        try:
            time = datetime.fromisoformat(when)
        except ValueError:
            continue
        if email.lower() in wanted and start <= time < end:
            commits.setdefault((time, subject), Commit(time, short_hash, source, subject))
    return CommitLookup(sorted(commits.values(), key=lambda c: c.time))
