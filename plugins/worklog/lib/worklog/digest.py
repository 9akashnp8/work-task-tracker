"""Build the day's work digest from Claude Code sessions. See `worklog-digest --help`.

Prints Markdown to stdout: one section per project, one bullet per turn (a prompt of
mine and Claude's final reply to it). Prints nothing when there's no work that day.
Exit codes are in worklog.errors.ExitCode: 0 printed (or nothing to print), 2 bad
input, 4 unexpected error.
"""

import argparse
import fnmatch
import os
import re
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, tzinfo
from pathlib import Path

from worklog.clock import day_bounds, parse_day, resolve_tz, today
from worklog.errors import ExitCode, UsageError
from worklog.sessions import Record, read_records

PROMPT_LIMIT = 500
REPLY_LIMIT = 800
OWN_COMMANDS = "/worklog:"
# After these, the rest of the session is me reviewing a draft, not work.
REVIEW_COMMANDS = ("/worklog:daily-log", "/worklog:weekly-report")
GIT_TIMEOUT = 10  # seconds; a folder on a stalled network drive shouldn't hang the digest


# ---------------------------------------------------------------- paths


def normalise(path):
    """Forward slashes and no trailing slash, so two spellings of one folder compare equal."""
    path = path.replace("\\", "/")
    return path.rstrip("/") or path[:1]


def ignores_case(path):
    """Windows paths (C:/...) are compared without regard to case, wherever the digest runs."""
    return os.name == "nt" or re.match(r"^[A-Za-z]:(/|$)", path) is not None


def folded(path):
    """A key for a normalised path: lower-cased when it's a Windows path."""
    return path.lower() if ignores_case(path) else path


def expand(path):
    return normalise(os.path.expanduser(path.strip()))


def is_inside(path, folder):
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def matches_any(path, globs):
    """fnmatch-style globs, where `*` also crosses folders; `dir/**` matches `dir` itself too."""
    return any(fnmatch.fnmatchcase(path, g) or (g.endswith("/**") and path == g[:-3]) for g in globs)


class Scope:
    """Which working folders count: inside an --include glob and not inside the sink."""

    def __init__(self, include, sink):
        self.globs = [expand(g) for g in include.split(",") if g.strip()]
        if not self.globs:
            raise UsageError("--include needs at least one folder glob")
        self.sink = expand(sink)

    def contains(self, cwd):
        path, globs, sink = normalise(cwd), self.globs, self.sink
        if ignores_case(path):
            path, globs, sink = path.lower(), [g.lower() for g in globs], sink.lower()
        return matches_any(path, globs) and not is_inside(path, sink)


def parse_aliases(text):
    """'path=Name; path=Name' (or 'none') into {folded path: Name}. A path may itself hold '='."""
    aliases = {}
    if text.strip().lower() in ("", "none"):
        return aliases
    for pair in text.split(";"):
        if not pair.strip():
            continue
        if "=" not in pair:
            raise UsageError(f"project alias needs the form path=Name: {pair.strip()}")
        path, name = pair.rsplit("=", 1)
        aliases[folded(expand(path))] = name.strip()
    return aliases


class Projects:
    """Maps a working folder to its project: its git repo, worktrees included."""

    def __init__(self, aliases):
        self.aliases = aliases
        self.keys = {}  # cwd -> project key (the folded repo folder)
        self.spelling = {}  # project key -> repo folder as first seen

    def key(self, cwd):
        if cwd not in self.keys:
            root = normalise(repo_root(cwd) or cwd)
            self.keys[cwd] = folded(root)
            self.spelling.setdefault(self.keys[cwd], root)
        return self.keys[cwd]

    def names(self, keys):
        """Display names for project keys: the alias, else the folder name. Folder names
        shared by two projects get their parent folders added until they differ."""
        names, depth = {}, 1
        pending = list(keys)
        while pending:
            tried = {k: self.aliases.get(k) or tail(self.spelling[k], depth) for k in pending}
            counts = defaultdict(int)
            for name in tried.values():
                counts[name.lower()] += 1
            pending = []
            for k, name in tried.items():
                if counts[name.lower()] == 1 or k in self.aliases or name == self.spelling[k]:
                    names[k] = name
                else:
                    pending.append(k)
            depth += 1
        return names


def tail(path, parts):
    return "/".join(path.split("/")[-parts:]) or path


def repo_root(cwd):
    """The main repo folder for cwd, so a worktree maps to the repo it came from.

    A folder that's gone (a removed worktree, a deleted subfolder) is looked up from its
    nearest existing parent. None outside git, or when git isn't available.
    """
    folder = existing_parent(cwd)
    if folder is None:
        return None
    try:
        result = subprocess.run(
            ["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    common = Path(result.stdout.strip())
    return str(common.parent if common.name == ".git" else common)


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


# ---------------------------------------------------------------- turns


@dataclass
class Turn:
    """One prompt and everything Claude did until the next prompt in the same session."""

    prompt: Record = None  # None if the session's file starts mid-turn
    replies: list = field(default_factory=list)  # assistant Records

    @property
    def records(self):
        return ([self.prompt] if self.prompt else []) + self.replies

    @property
    def session_id(self):
        return self.records[0].session_id

    @property
    def prompt_text(self):
        return self.prompt.text if self.prompt else ""

    @property
    def final_reply(self):
        """The last assistant text in the turn, or None if Claude wrote none."""
        return next((r for r in reversed(self.replies) if r.text), None)

    @property
    def is_own_command(self):
        return self.prompt_text.startswith(OWN_COMMANDS)

    @property
    def is_local_command(self):
        """A slash command Claude never answered, like /clear or /autocompact."""
        return self.prompt_text.startswith("/") and not self.replies


def build_turns(records):
    turns, current = [], {}
    for record in records:
        if record.role == "user":
            current[record.session_id] = Turn(prompt=record)
            turns.append(current[record.session_id])
        else:
            if record.session_id not in current:
                current[record.session_id] = Turn()
                turns.append(current[record.session_id])
            current[record.session_id].replies.append(record)
    return turns


def work_turns(turns):
    """Turns that are work: not /worklog: commands, unanswered slash commands, or the
    review that follows a /worklog:daily-log or /worklog:weekly-report in its session."""
    reviewing = set()
    for turn in turns:
        if turn.prompt_text.startswith(REVIEW_COMMANDS):
            reviewing.add(turn.session_id)
        if turn.session_id in reviewing or turn.is_own_command or turn.is_local_command:
            continue
        yield turn


# ---------------------------------------------------------------- digest


@dataclass(frozen=True)
class Day:
    """One calendar day in the digest's timezone."""

    date: date
    tz_name: str
    start: datetime  # UTC
    end: datetime  # UTC
    tz: tzinfo  # None for this machine's local timezone

    @classmethod
    def of(cls, day, tz_name):
        start, end = day_bounds(day, tz_name)
        return cls(day, tz_name, start, end, resolve_tz(tz_name))

    def contains(self, record):
        return self.start <= record.time < self.end

    def local_time(self, record):
        return record.time.astimezone(self.tz)

    def local_date(self, record):
        return self.local_time(record).date().isoformat()


@dataclass
class Bullet:
    time: datetime
    lines: list
    branches: set


def build_digest(day, tz_name, include, sink, aliases, projects_dir):
    """The digest for `day` (a date, or None for today) as Markdown; "" for a day with no work."""
    day = Day.of(day or today(tz_name), tz_name)
    scope = Scope(include, sink)
    projects = Projects(parse_aliases(aliases))
    if not Path(projects_dir).is_dir():
        raise UsageError(f"no Claude Code projects folder at {projects_dir}")

    bullets = defaultdict(list)  # project key -> [Bullet]
    for turn in work_turns(build_turns(read_records(projects_dir, modified_since=day.start))):
        for key, records in records_by_project(turn, projects, scope).items():
            todays = [r for r in records if day.contains(r)]
            if todays:
                bullets[key].append(render_turn(turn, todays, day))

    return render(day, projects.names(bullets), bullets)


def records_by_project(turn, projects, scope):
    groups = defaultdict(list)
    for record in turn.records:
        if scope.contains(record.cwd):
            groups[projects.key(record.cwd)].append(record)
    return groups


def render_turn(turn, todays, day):
    """A turn's bullet for one project on one day; `todays` are that project's records that day."""
    heading = f"- {day.local_time(todays[0]).strftime('%H:%M')}"
    if turn.prompt is not None and not day.contains(turn.prompt):
        heading += f", continuing a prompt from {day.local_date(turn.prompt)}"
    lines = [heading]
    if turn.prompt is not None:
        lines.append(f"  - Prompt: {shorten(turn.prompt.text, PROMPT_LIMIT)}")
    lines.append(f"  - Reply: {reply_for(turn, day)}")
    branches = {r.branch for r in todays if r.branch}
    return Bullet(todays[0].time, lines, branches)


def reply_for(turn, day):
    reply = turn.final_reply
    if reply is None:
        return "(none)"
    if reply.time >= day.end:
        return f"(continues on {day.local_date(reply)})"
    if reply.time < day.start:
        return f"(given on {day.local_date(reply)})"
    return shorten(reply.text, REPLY_LIMIT)


def shorten(text, limit):
    """Text on one line, cut to about `limit` characters at a word, ending " …"."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if text[limit] != " ":
        space = cut.rfind(" ")
        if space > limit * 0.8:  # a word ends close to the limit; otherwise cut mid-word
            cut = cut[:space]
    return cut.rstrip() + " …"


def render(day, names, bullets):
    if not bullets:
        return ""
    out = [f"# Work digest for {day.date.isoformat()} ({day.tz_name})"]
    for key in sorted(bullets, key=lambda k: names[k].lower()):
        turns = sorted(bullets[key], key=lambda b: b.time)
        branches = sorted(set().union(*(b.branches for b in turns)))
        out += ["", f"## {names[key]}", ""]
        if branches:
            out += [f"Branches: {', '.join(branches)}", ""]
        for bullet in turns:
            out += bullet.lines
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- command


def default_projects_dir():
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    return str(Path(config) / "projects") if config else str(Path.home() / ".claude" / "projects")


def iso_date(text):
    try:
        return parse_day(text)
    except UsageError:
        raise argparse.ArgumentTypeError(f"must be YYYY-MM-DD, got: {text}")


def add_source_args(parser):
    """The flags that say which sessions count, shared with `worklog-daily context`."""
    parser.add_argument("--include", required=True, help="comma-separated globs of work folders")
    parser.add_argument("--tz", default="local", help="IANA timezone, or 'local'")
    parser.add_argument("--aliases", default="none", help="'path=Name; path=Name', or 'none'")
    parser.add_argument("--projects-dir", default=default_projects_dir(),
                        help="Claude Code's projects folder (default: ~/.claude/projects)")


def main(argv):
    # Windows consoles and pipes default to a legacy code page; the digest is UTF-8 Markdown.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="worklog-digest", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", type=iso_date, help="day to digest, YYYY-MM-DD (default: today)")
    parser.add_argument("--sink", required=True, help="the sink repo; sessions inside it are skipped")
    add_source_args(parser)
    args = parser.parse_args(argv)
    try:
        sys.stdout.write(build_digest(args.date, args.tz, args.include, args.sink, args.aliases,
                                      args.projects_dir))
        return ExitCode.OK
    except UsageError as e:
        print(f"worklog-digest: {e}", file=sys.stderr)
        return ExitCode.BAD_INPUT
    except Exception as e:  # noqa: BLE001 - the caller needs a clean message, not a traceback
        print(f"worklog-digest: unexpected error: {e!r}", file=sys.stderr)
        return ExitCode.UNEXPECTED
