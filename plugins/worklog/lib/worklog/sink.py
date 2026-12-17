"""Commands that write to the sink repo, commit and push.

Exit codes (see worklog.errors.ExitCode):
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
from datetime import timedelta
from functools import partial
from pathlib import Path

from worklog import open_items
from worklog.clock import iso_week, today
from worklog.errors import ExitCode, UsageError


# Never wait on a credential prompt: the caller is usually Claude's Bash tool.
GIT_ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}


def git(sink, *args):
    """Run git in the sink. Output is read as UTF-8, whatever the locale: it can hold file content."""
    return subprocess.run(
        ["git", "-C", str(sink), *args],
        env=GIT_ENV,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )


def inbox_path(day):
    return f"inbox/{day}.md"


def is_tracked(sink, rel_path):
    """Whether git's index has the file (committed, or staged to be)."""
    return git(sink, "ls-files", "--error-unmatch", "--", rel_path).returncode == 0


def committed_text(sink, rel_path):
    """The file as of HEAD, or None if HEAD doesn't have it (or there's no commit yet)."""
    shown = git(sink, "show", f"HEAD:{rel_path}")
    return shown.stdout if shown.returncode == 0 else None


def unchanged_since_head(sink, rel_path):
    """Whether the file on disk is the one in HEAD."""
    return (committed_text(sink, rel_path) is not None
            and git(sink, "diff", "--quiet", "HEAD", "--", rel_path).returncode == 0)


def has_unpushed_commits(sink):
    """Whether HEAD has commits its upstream lacks. A branch never pushed counts."""
    if git(sink, "rev-parse", "--verify", "--quiet", "HEAD").returncode != 0:
        return False
    ahead = git(sink, "rev-list", "--count", "@{upstream}..HEAD")
    return ahead.returncode != 0 or ahead.stdout.strip() != "0"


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


def append_line(text, line):
    """Return `text` with `line` added at the end."""
    separator = "\n" if text and not text.endswith("\n") else ""
    return f"{text}{separator}{line}\n"


def commit_only(sink, paths, message, restore):
    """Commit `paths` exactly as they are in the working tree, and nothing else.

    `git commit --only` leaves other staged changes out. New files are added with
    --intent-to-add first. If git refuses, the index is put back, `restore()` undoes the
    caller's file changes, git's reason goes to stderr, and COMMIT_REFUSED is returned.
    Returns None when committed.
    """
    added = []
    for rel_path in paths:
        if (sink / rel_path).exists() and not is_tracked(sink, rel_path):
            added.append(rel_path)
    result = git(sink, "add", "--intent-to-add", "--", *added) if added else None
    if result is None or result.returncode == 0:
        result = git(sink, "commit", "--only", "-m", message, "--", *paths)
    if result.returncode == 0:
        return None
    if added:
        git(sink, "rm", "--cached", "--quiet", "--ignore-unmatch", "--", *added)
    restore()
    details = "\n".join(s for s in (result.stdout.strip(), result.stderr.strip()) if s)
    print(f"git commit failed, nothing committed:\n"
          f"{details or '(git gave no reason; a commit hook may have refused it)'}", file=sys.stderr)
    return ExitCode.COMMIT_REFUSED


def report_push(sink, done):
    """Push, and print `done` with how the push went. Returns OK or NOT_PUSHED."""
    error = push(sink)
    if error:
        print(f"{done} It's not pushed:\n{error}")
        return ExitCode.NOT_PUSHED
    print(f"{done} It's pushed.")
    return ExitCode.OK


def change_commit_push(sink, rel_path, change, message):
    """Rewrite sink/rel_path with change(old_text), commit only that file, push.

    `change` gets and returns text with "\n" line endings; a file that used CRLF is
    written back with CRLF. Returns an ExitCode. A refused commit leaves the file
    byte-for-byte and the index as they were.
    """
    path = sink / rel_path
    is_new = not path.exists()
    original = b"" if is_new else path.read_bytes()
    text = original.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    changed = change(text.replace("\r\n", "\n"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(changed.replace("\n", eol).encode("utf-8"))

    def restore():
        if is_new:
            path.unlink()
        else:
            path.write_bytes(original)

    refused = commit_only(sink, [rel_path], message, restore)
    if refused:
        return refused
    return report_push(sink, f"Added to {rel_path} and committed.")


def entry_text(raw):
    """The entry as one line, with runs of whitespace (newlines included) collapsed."""
    text = " ".join(raw.split())
    if not text:
        raise UsageError("nothing to add: text is empty")
    return text


def prepare(args):
    """Check the inputs every command shares. Returns (sink, text, today's date)."""
    return require_sink_root(args.sink), entry_text(args.text), today(args.tz)


def cmd_log(args):
    sink, text, day = prepare(args)
    line = f"- {text}"
    return change_commit_push(sink, inbox_path(day), partial(append_line, line=line), f"log: {day}")


def cmd_todo(args):
    sink, text, day = prepare(args)
    line = open_items.todo_line(text, day)
    add = partial(open_items.add_item, section=open_items.Section.ACTION_ITEMS, line=line)
    return change_commit_push(sink, open_items.FILE, add, f"todo: {day}")


def cmd_plan(args):
    sink, text, day = prepare(args)
    line = open_items.plan_line(text, day, iso_week(day + timedelta(days=7) if args.next_week else day))
    add = partial(open_items.add_item, section=open_items.Section.PLANNED, line=line)
    return change_commit_push(sink, open_items.FILE, add, f"plan: {day}")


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
