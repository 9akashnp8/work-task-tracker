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
from datetime import date
from pathlib import Path

from worklog.clock import day_bounds, resolve_tz, today
from worklog.errors import ExitCode, UsageError
from worklog.sessions import read_records

PROMPT_LIMIT = 500
REPLY_LIMIT = 800
OWN_COMMANDS = "/worklog:"


# ---------------------------------------------------------------- paths


def normalise(path):
    """A path in a form two paths can be compared in: forward slashes, no trailing slash.

    Windows paths (C:\\... or C:/...) are also lower-cased, since Windows ignores case.
    """
    path = path.replace("\\", "/").rstrip("/")
    if re.match(r"^[A-Za-z]:/", path + "/") or os.name == "nt":
        path = path.lower()
    return path


def expand(path):
    return normalise(os.path.expanduser(path.strip()))


def is_inside(path, folder):
    return path == folder or path.startswith(folder + "/")


def matches_any(path, globs):
    """fnmatch-style globs, where `*` also crosses folders; `dir/**` matches `dir` itself too."""
    return any(fnmatch.fnmatchcase(path, g) or (g.endswith("/**") and path == g[:-3]) for g in globs)


def parse_aliases(text):
    """'path=Name; path=Name' (or 'none') into {normalised path: Name}."""
    aliases = {}
    if text.strip().lower() in ("", "none"):
        return aliases
    for pair in text.split(";"):
        if not pair.strip():
            continue
        if "=" not in pair:
            raise UsageError(f"project alias needs the form path=Name: {pair.strip()}")
        path, name = pair.split("=", 1)
        aliases[expand(path)] = name.strip()
    return aliases


class Projects:
    """Names the project a working folder belongs to: its git repo, worktrees included."""

    def __init__(self, aliases):
        self.aliases = aliases
        self.roots = {}

    def root(self, cwd):
        """The repo folder for cwd, spelled as on disk (or as in the transcript, outside git)."""
        if cwd not in self.roots:
            self.roots[cwd] = (repo_root(cwd) or cwd).replace("\\", "/").rstrip("/")
        return self.roots[cwd]

    def name(self, cwd):
        root = self.root(cwd)
        return self.aliases.get(normalise(root)) or root.rsplit("/", 1)[-1] or root


def repo_root(cwd):
    """The main repo folder for cwd, so a worktree maps to the repo it came from. None outside git."""
    if not os.path.isdir(cwd):
        return None
    result = subprocess.run(
        ["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True, text=True, stdin=subprocess.DEVNULL,
    )
    if result.returncode != 0:
        return None
    common = Path(result.stdout.strip())
    return str(common.parent if common.name == ".git" else common)


# ---------------------------------------------------------------- turns


@dataclass
class Turn:
    """One prompt and everything Claude did until the next prompt in the same session."""

    prompt: object = None  # the user Record, or None if the session's file starts mid-turn
    records: list = field(default_factory=list)  # assistant Records

    @property
    def is_own_command(self):
        return self.prompt is not None and self.prompt.text.startswith(OWN_COMMANDS)

    @property
    def is_local_command(self):
        """A slash command Claude never answered, like /clear or /autocompact."""
        return self.prompt is not None and self.prompt.text.startswith("/") and not self.records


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
            current[record.session_id].records.append(record)
    return turns


# ---------------------------------------------------------------- digest


def build_digest(args):
    day = date.fromisoformat(args.date) if args.date else today(args.tz)
    tz = resolve_tz(args.tz)
    start, end = day_bounds(day, args.tz)
    globs = [expand(g) for g in args.include.split(",") if g.strip()]
    if not globs:
        raise UsageError("--include needs at least one folder glob")
    sink = expand(args.sink) if args.sink else None
    projects = Projects(parse_aliases(args.aliases))

    def counts(record):
        path = normalise(record.cwd)
        return matches_any(path, globs) and not (sink and is_inside(path, sink))

    def on_day(record):
        return start <= record.time < end

    def local(record):
        return record.time.astimezone(tz)

    by_project = defaultdict(list)  # name -> [(sort time, bullet lines, branches)]
    for turn in build_turns(read_records(args.projects_dir, modified_since=start)):
        if turn.is_own_command or turn.is_local_command:
            continue
        everything = ([turn.prompt] if turn.prompt else []) + turn.records
        for name, project_records in group_by_project(everything, projects, counts).items():
            todays = [r for r in project_records if on_day(r)]
            if not todays:
                continue
            by_project[name].append(render_turn(turn, todays, project_records, on_day, local))

    return render(day, args.tz, by_project)


def group_by_project(records, projects, counts):
    groups = defaultdict(list)
    for record in records:
        if counts(record):
            groups[projects.name(record.cwd)].append(record)
    return groups


def render_turn(turn, todays, project_records, on_day, local):
    first = todays[0]
    heading = f"- {local(first).strftime('%H:%M')}"
    if turn.prompt is not None and not on_day(turn.prompt):
        heading += f", continuing a prompt from {local(turn.prompt).date().isoformat()}"
    lines = [heading]
    if turn.prompt is not None:
        lines.append(f"  - Prompt: {shorten(turn.prompt.text, PROMPT_LIMIT)}")
    replies = [r for r in todays if r.role == "assistant" and r.text]
    if replies:
        lines.append(f"  - Reply: {shorten(replies[-1].text, REPLY_LIMIT)}")
    else:
        later = [r for r in project_records if r.time > todays[-1].time and r.role == "assistant"]
        note = f"continues on {local(later[0]).date().isoformat()}" if later else "none"
        lines.append(f"  - Reply: ({note})")
    branches = {r.branch for r in todays if r.branch and r.branch != "HEAD"}
    return first.time, lines, branches


def shorten(text, limit):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut + " …"


def render(day, tz_name, by_project):
    if not by_project:
        return ""
    out = [f"# Work digest for {day.isoformat()} ({tz_name})"]
    for name in sorted(by_project, key=str.lower):
        turns = sorted(by_project[name], key=lambda t: t[0])
        branches = sorted(set().union(*(b for _, _, b in turns)))
        out += ["", f"## {name}", ""]
        if branches:
            out += [f"Branches: {', '.join(branches)}", ""]
        for _, lines, _ in turns:
            out += lines
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- command


def default_projects_dir():
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    return str(Path(config) / "projects") if config else str(Path.home() / ".claude" / "projects")


def main(argv):
    parser = argparse.ArgumentParser(prog="worklog-digest", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", help="day to digest, YYYY-MM-DD (default: today)")
    parser.add_argument("--include", required=True, help="comma-separated globs of work folders")
    parser.add_argument("--sink", help="the sink repo; sessions inside it are skipped")
    parser.add_argument("--tz", default="local", help="IANA timezone, or 'local'")
    parser.add_argument("--aliases", default="none", help="'path=Name; path=Name', or 'none'")
    parser.add_argument("--projects-dir", default=default_projects_dir(),
                        help="Claude Code's projects folder (default: ~/.claude/projects)")
    args = parser.parse_args(argv)
    try:
        if args.date:
            try:
                date.fromisoformat(args.date)
            except ValueError:
                raise UsageError(f"--date must be YYYY-MM-DD, got: {args.date}")
        sys.stdout.write(build_digest(args))
        return ExitCode.OK
    except UsageError as e:
        print(f"worklog-digest: {e}", file=sys.stderr)
        return ExitCode.BAD_INPUT
    except Exception as e:  # noqa: BLE001 - the caller needs a clean message, not a traceback
        print(f"worklog-digest: unexpected error: {e!r}", file=sys.stderr)
        return ExitCode.UNEXPECTED
