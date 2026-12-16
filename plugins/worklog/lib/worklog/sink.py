"""Commands that write to the sink repo, commit and push.

Exit codes:
  0  written, committed and pushed
  1  git refused the commit (the file is left as it was)
  2  bad input: sink is not a git repo, empty text, unknown timezone
  3  committed locally, but the push failed
"""

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class UsageError(Exception):
    pass


def git(sink, *args):
    return subprocess.run(["git", "-C", str(sink), *args], capture_output=True, text=True)


def resolve_tz(tz_name):
    if tz_name in ("", "local"):
        return None
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise UsageError(f"unknown timezone: {tz_name}")


def today(tz_name):
    """Today's date in tz_name. WORKLOG_NOW (ISO 8601 with offset) overrides the clock."""
    tz = resolve_tz(tz_name)
    override = os.environ.get("WORKLOG_NOW")
    now = datetime.fromisoformat(override) if override else datetime.now(timezone.utc)
    return now.astimezone(tz).date().isoformat()


def open_sink(sink_arg):
    sink = Path(sink_arg).expanduser()
    top = git(sink, "rev-parse", "--show-toplevel") if sink.is_dir() else None
    if top is None or top.returncode != 0:
        raise UsageError(f"sink is not a git repo: {sink}")
    return sink


def push(sink):
    """Push the current branch. Returns None on success, else git's error text."""
    has_upstream = git(sink, "rev-parse", "--abbrev-ref", "@{upstream}").returncode == 0
    result = git(sink, "push") if has_upstream else git(sink, "push", "-u", "origin", "HEAD")
    return None if result.returncode == 0 else result.stderr.strip()


def append_and_commit(sink, rel, line, message):
    """Append `line` to sink/rel, commit only that file, push. Returns an exit code."""
    path = sink / rel
    existed = path.exists()
    before = path.read_text() if existed else ""
    prefix = "\n" if before and not before.endswith("\n") else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{before}{prefix}{line}\n")

    git(sink, "add", rel)
    commit = git(sink, "commit", "-m", message, "--", rel)
    if commit.returncode != 0:
        git(sink, "reset", "--quiet", "--", rel)
        if existed:
            path.write_text(before)
        else:
            path.unlink()
        print(f"git commit failed, nothing saved:\n{commit.stderr.strip()}", file=sys.stderr)
        return 1

    error = push(sink)
    if error:
        print(f"Added to {rel} and committed, but not pushed:\n{error}")
        return 3
    print(f"Added to {rel}, committed and pushed.")
    return 0


def cmd_log(args):
    sink = open_sink(args.sink)
    text = " ".join(args.text.split())
    if not text:
        raise UsageError("nothing to log: text is empty")
    day = today(args.tz)
    return append_and_commit(sink, f"inbox/{day}.md", f"- {text}", f"log: {day}")


def main(argv):
    parser = argparse.ArgumentParser(prog="worklog-sink", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    log = sub.add_parser("log", help="add a bullet to today's inbox file")
    log.add_argument("--sink", required=True, help="path to the sink git repo")
    log.add_argument("--tz", default="local", help="IANA timezone, or 'local'")
    log.add_argument("text")
    log.set_defaults(run=cmd_log)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except UsageError as e:
        print(f"worklog-sink: {e}", file=sys.stderr)
        return 2
