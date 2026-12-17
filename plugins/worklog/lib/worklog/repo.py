"""The git questions the digest asks: which repo a folder belongs to, and my commits in it.

Every call has a time limit and never raises: without git, or for a folder git can't
read, the answer is None.
"""

import os
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

GIT_TIMEOUT = 10  # seconds; a folder on a stalled network drive shouldn't hang the digest
LOG_TIMEOUT = 30
FIELD = "\x1f"


def run_git(folder, *args, timeout=GIT_TIMEOUT):
    """git's stdout, or None if git is missing, too slow, or fails."""
    try:
        result = subprocess.run(
            ["git", "-C", folder, *args],
            capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


@dataclass(frozen=True)
class Repo:
    root: str  # the main repo folder, so a worktree maps to the repo it came from
    top: str  # the top folder of the checkout the cwd is in: the worktree itself, for a worktree


def find_repo(cwd):
    """The repo holding cwd, or None outside git.

    A folder that's gone (a removed worktree, a deleted subfolder) is looked up from its
    nearest existing parent.
    """
    folder = existing_parent(cwd)
    if folder is None:
        return None
    out = run_git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel")
    lines = out.splitlines() if out else []
    if len(lines) != 2:
        return None
    common = Path(lines[0])
    return Repo(root=str(common.parent if common.name == ".git" else common), top=lines[1])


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
    subject: str


def my_commits(repo_root, emails, start, end):
    """Commits on any branch whose author email is one of `emails` and whose author date
    falls in [start, end), oldest first. None if git can't read the repo."""
    # --since filters on the committer date, which is never before the author date.
    out = run_git(repo_root, "log", "--all", "--no-merges", f"--since={start.isoformat()}",
                  "--abbrev=7", f"--format=%h{FIELD}%aI{FIELD}%ae{FIELD}%s", timeout=LOG_TIMEOUT)
    if out is None:
        return None
    wanted = {e.lower() for e in emails}
    commits = {}
    for row in out.splitlines():
        parts = row.split(FIELD)
        if len(parts) != 4:
            continue
        short_hash, when, email, subject = parts
        time = datetime.fromisoformat(when)
        if email.lower() in wanted and start <= time < end:
            commits[short_hash] = Commit(time, short_hash, subject)
    return sorted(commits.values(), key=lambda c: c.time)
