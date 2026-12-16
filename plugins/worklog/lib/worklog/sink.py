"""Commands that write to the sink repo, commit and push.

Exit codes (see ExitCode):
  0  written, committed and pushed
  1  git refused the commit; the file and the index are as they were
  2  bad input: sink is not a git repo root, empty text, unknown timezone
  3  committed locally, but the push failed
  4  unexpected error; check the sink by hand
"""

import argparse
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from enum import IntEnum
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ExitCode(IntEnum):
    OK = 0
    COMMIT_REFUSED = 1
    BAD_INPUT = 2
    NOT_PUSHED = 3
    UNEXPECTED = 4


class UsageError(Exception):
    pass


# Never wait on a credential prompt: the caller is usually Claude's Bash tool.
GIT_ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}


def git(sink, *args):
    return subprocess.run(
        ["git", "-C", str(sink), *args],
        env=GIT_ENV,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )


def resolve_tz(tz_name):
    if tz_name in ("", "local"):
        return None
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise UsageError(f"unknown timezone: {tz_name}")


def now_utc():
    """The current time. WORKLOG_NOW (ISO 8601 with an offset) overrides the clock, for tests."""
    override = os.environ.get("WORKLOG_NOW")
    if not override:
        return datetime.now(timezone.utc)
    try:
        moment = datetime.fromisoformat(override)
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise UsageError(f"WORKLOG_NOW must be ISO 8601 with an offset, got: {override}")
    return moment


def today(tz_name):
    """Today's date in tz_name ('local' for this machine's timezone)."""
    return now_utc().astimezone(resolve_tz(tz_name)).date()


def iso_week(day):
    """The ISO week holding `day`, as YYYY-Www. The year is the ISO year, so 2027-01-01 is 2026-W53."""
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def require_sink_root(sink_arg):
    """Return the sink path, refusing anything that isn't the top folder of a git repo."""
    sink = Path(sink_arg).expanduser()
    if not sink.is_dir():
        raise UsageError(f"sink is not a git repo: {sink}")
    toplevel = git(sink, "rev-parse", "--show-toplevel")
    if toplevel.returncode != 0:
        raise UsageError(f"sink is not a git repo: {sink}")
    if Path(toplevel.stdout.strip()).resolve() != sink.resolve():
        raise UsageError(f"sink is not the top of a git repo: {sink} is inside {toplevel.stdout.strip()}")
    return sink


def push(sink):
    """Push the current branch. Returns None on success, else git's error text."""
    has_upstream = git(sink, "rev-parse", "--abbrev-ref", "@{upstream}").returncode == 0
    result = git(sink, "push") if has_upstream else git(sink, "push", "-u", "origin", "HEAD")
    return None if result.returncode == 0 else result.stderr.strip()


def append_line(line):
    """A change that adds `line` at the end of the file."""
    def change(text):
        separator = "\n" if text and not text.endswith("\n") else ""
        return f"{text}{separator}{line}\n"
    return change


OPEN_ITEMS = "open-items.md"
ACTION_ITEMS = "## Action items"
PLANNED = "## Planned"


def add_to_section(heading, line):
    """A change that adds `line` after the last list item under `heading` in open-items.md.

    With no items under the heading yet, the line goes right below it. Creates the file
    with both sections if it's empty, and adds the heading at the end if it's missing.
    Everything else in the file, notes included, stays where it was.
    """
    def change(text):
        lines = text.splitlines() if text.strip() else [ACTION_ITEMS, "", PLANNED]
        start = next((i for i, l in enumerate(lines) if l.strip().lower() == heading.lower()), None)
        if start is None:
            while lines and not lines[-1].strip():
                lines.pop()
            lines += ["", heading, line] if lines else [heading, line]
        else:
            end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
            items = [i for i in range(start + 1, end) if lines[i].lstrip().startswith(("- ", "* "))]
            lines.insert(items[-1] + 1 if items else start + 1, line)
        return "\n".join(lines) + "\n"
    return change


def change_commit_push(sink, rel_path, change, message):
    """Rewrite sink/rel_path with change(old_text), commit only that file, push.

    Returns an ExitCode. The commit takes the file straight from the working tree
    (`git commit --only`), so other staged changes stay out of it, and a refused
    commit leaves the index alone.
    """
    path = sink / rel_path
    is_new = not path.exists()
    before = "" if is_new else path.read_text(encoding="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(change(before), encoding="utf-8")

    tracked = git(sink, "ls-files", "--error-unmatch", "--", rel_path).returncode == 0
    if not tracked:
        git(sink, "add", "--intent-to-add", "--", rel_path)
    commit = git(sink, "commit", "--only", "-m", message, "--", rel_path)
    if commit.returncode != 0:
        if tracked:
            path.write_text(before, encoding="utf-8")
        else:
            git(sink, "rm", "--cached", "--quiet", "--", rel_path)
            if is_new:
                path.unlink()
            else:
                path.write_text(before, encoding="utf-8")
        details = "\n".join(s for s in (commit.stdout.strip(), commit.stderr.strip()) if s)
        print(f"git commit failed, nothing saved:\n{details or '(git gave no reason; a commit hook may have refused it)'}",
              file=sys.stderr)
        return ExitCode.COMMIT_REFUSED

    error = push(sink)
    if error:
        print(f"Added to {rel_path} and committed, but not pushed:\n{error}")
        return ExitCode.NOT_PUSHED
    print(f"Added to {rel_path}, committed and pushed.")
    return ExitCode.OK


def entry_text(raw):
    """The entry as one line, with runs of whitespace (newlines included) collapsed."""
    text = " ".join(raw.split())
    if not text:
        raise UsageError("nothing to add: text is empty")
    return text


def cmd_log(args):
    sink = require_sink_root(args.sink)
    text = entry_text(args.text)
    day = today(args.tz).isoformat()
    return change_commit_push(sink, f"inbox/{day}.md", append_line(f"- {text}"), f"log: {day}")


def cmd_todo(args):
    sink = require_sink_root(args.sink)
    text = entry_text(args.text)
    day = today(args.tz).isoformat()
    line = f"- [ ] {text} (added {day})"
    return change_commit_push(sink, OPEN_ITEMS, add_to_section(ACTION_ITEMS, line), f"todo: {day}")


def cmd_plan(args):
    sink = require_sink_root(args.sink)
    text = entry_text(args.text)
    day = today(args.tz)
    week = iso_week(day + timedelta(days=7) if args.next_week else day)
    line = f"- [ ] {text} (planned {day.isoformat()}, for {week})"
    return change_commit_push(sink, OPEN_ITEMS, add_to_section(PLANNED, line), f"plan: {week}")


def add_common_args(parser):
    parser.add_argument("--sink", required=True, help="path to the sink git repo")
    parser.add_argument("--tz", default="local", help="IANA timezone, or 'local'")
    parser.add_argument("text", help="the entry; put -- before it if it may start with '-'")


def main(argv):
    parser = argparse.ArgumentParser(prog="worklog-sink", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    log = sub.add_parser("log", help="add a bullet to today's inbox file")
    add_common_args(log)
    log.set_defaults(run=cmd_log)

    todo = sub.add_parser("todo", help="add an action item to open-items.md")
    add_common_args(todo)
    todo.set_defaults(run=cmd_todo)

    plan = sub.add_parser("plan", help="add a planned item to open-items.md")
    add_common_args(plan)
    plan.add_argument("--next-week", action="store_true", help="plan it for next ISO week, not this one")
    plan.set_defaults(run=cmd_plan)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except UsageError as e:
        print(f"worklog-sink: {e}", file=sys.stderr)
        return ExitCode.BAD_INPUT
    except Exception as e:  # noqa: BLE001 - the caller needs a clean message, not a traceback
        print(f"worklog-sink: unexpected error: {e!r}", file=sys.stderr)
        return ExitCode.UNEXPECTED
