"""What /worklog:daily-log needs: the day's context, and the commit once I approve.

  context  prints the date, a status, the inbox and the digest, as Markdown for Claude.
           It always exits 0, because the skill injects it when it loads and a failing
           command would stop the skill. Problems show as "Status: error" or
           "Status: not-configured".
  commit   commits daily/<date>.md, removes inbox/<date>.md in the same commit, and
           pushes. Exit codes as in worklog.errors.ExitCode: 0 committed and pushed (or
           nothing new to commit, and pushed), 1 git refused the commit, 2 bad input,
           3 committed but not pushed, 4 unexpected error.
"""

import argparse
import re
import sys
from datetime import date

from worklog import digest
from worklog.clock import today
from worklog.errors import ExitCode, UsageError
from worklog.sink import git, push, require_sink_root

PLACEHOLDER = "${user_config."
SETTING_FOR = {"sink": "sink_path", "include": "include", "tz": "timezone", "aliases": "project_aliases"}


def daily_path(day):
    return f"daily/{day}.md"


def inbox_path(day):
    return f"inbox/{day}.md"


def parse_day(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise UsageError(f"--date must be YYYY-MM-DD, got: {text}")


def is_tracked(sink, rel_path):
    return git(sink, "ls-files", "--error-unmatch", "--", rel_path).returncode == 0


def committed_text(sink, rel_path):
    """The file as of the last commit, or None if it isn't in it."""
    shown = git(sink, "show", f"HEAD:{rel_path}")
    return shown.stdout if shown.returncode == 0 else None


# ---------------------------------------------------------------- context


def cmd_context(args):
    try:
        print(context(args), end="")
    except UsageError as e:
        print(f"Status: error\nError: {e}")
    except Exception as e:  # noqa: BLE001 - the skill must load; Claude reports the error
        print(f"Status: error\nError: unexpected error: {e!r}")
    return ExitCode.OK


def context(args):
    unset = [SETTING_FOR[k] for k in SETTING_FOR if PLACEHOLDER in getattr(args, k)]
    if unset:
        return f"Status: not-configured\nUnset settings: {', '.join(unset)}\n"

    sink = require_sink_root(args.sink)
    now = today(args.tz)
    day = parse_day(args.date) if args.date else now
    daily = sink / daily_path(day)
    logged = committed_text(sink, daily_path(day))
    inbox_file = sink / inbox_path(day)
    inbox = inbox_file.read_text(encoding="utf-8").strip() if inbox_file.exists() else ""
    work = digest.build_digest(argparse.Namespace(
        date=day, tz=args.tz, include=args.include, sink=str(sink), aliases=args.aliases,
        projects_dir=args.projects_dir,
    )).strip()

    if logged is not None:
        status = "already-logged"
    elif not work and not inbox:
        status = "nothing-to-log"
    else:
        status = "ready"

    out = [f"Date: {day}", f"Today: {now}", f"Status: {status}", f"Daily file: {daily}"]
    if daily.exists() and (logged is None or daily.read_text(encoding="utf-8") != logged):
        out.append("Uncommitted draft: yes")
    if logged is not None:
        out += ["", "## Committed log", "", logged.strip()]
    out += ["", f"## Inbox ({inbox_path(day)})", "", inbox or "(empty)"]
    out += ["", "## Digest", "", work or "(no Claude Code work that day)"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- commit


def front_matter_date(text):
    """The `date:` value from the file's front matter, or None."""
    match = re.match(r"\A\ufeff?---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    if not match:
        return None
    found = re.search(r"^date:\s*(\S+)\s*$", match.group(1), re.MULTILINE)
    return found.group(1) if found else None


def cmd_commit(args):
    sink = require_sink_root(args.sink)
    day = parse_day(args.date)
    daily_rel, inbox_rel = daily_path(day), inbox_path(day)
    daily = sink / daily_rel
    if not daily.is_file() or not daily.read_text(encoding="utf-8").strip():
        raise UsageError(f"no daily log to commit at {daily}")
    found = front_matter_date(daily.read_text(encoding="utf-8"))
    if found != str(day):
        raise UsageError(f"{daily_rel} must start with front matter holding date: {day}, "
                         f"but it has date: {found or '(none)'}")

    inbox = sink / inbox_rel
    inbox_tracked = is_tracked(sink, inbox_rel)
    daily_tracked = is_tracked(sink, daily_rel)
    daily_changed = git(sink, "status", "--porcelain", "--", daily_rel).stdout.strip() != ""
    if not daily_changed and not inbox_tracked:
        return report_push(sink, f"{daily_rel} is already committed, nothing new to commit.")

    paths = [daily_rel] + ([inbox_rel] if inbox_tracked else [])
    inbox_bytes = inbox.read_bytes() if inbox_tracked and inbox.exists() else None
    if inbox_bytes is not None:
        inbox.unlink()
    if not daily_tracked:
        git(sink, "add", "--intent-to-add", "--", daily_rel)
    result = git(sink, "commit", "--only", "-m", f"daily: {day}", "--", *paths)
    if result.returncode != 0:
        if not daily_tracked:
            git(sink, "rm", "--cached", "--quiet", "--", daily_rel)
        if inbox_bytes is not None:
            inbox.write_bytes(inbox_bytes)
        details = "\n".join(s for s in (result.stdout.strip(), result.stderr.strip()) if s)
        print(f"git commit failed, nothing committed; the draft is still at {daily_rel}:\n"
              f"{details or '(git gave no reason; a commit hook may have refused it)'}", file=sys.stderr)
        return ExitCode.COMMIT_REFUSED

    removed = f" and removed {inbox_rel}" if inbox_tracked else ""
    return report_push(sink, f"Committed {daily_rel}{removed}.")


def report_push(sink, done):
    error = push(sink)
    if error:
        print(f"{done} Not pushed:\n{error}")
        return ExitCode.NOT_PUSHED
    print(f"{done} Pushed.")
    return ExitCode.OK


# ---------------------------------------------------------------- command


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="worklog-daily", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    ctx = sub.add_parser("context", help="print the day's status, inbox and digest")
    ctx.add_argument("--sink", required=True, help="path to the sink git repo")
    ctx.add_argument("--include", required=True, help="comma-separated globs of work folders")
    ctx.add_argument("--tz", default="local", help="IANA timezone, or 'local'")
    ctx.add_argument("--aliases", default="none", help="'path=Name; path=Name', or 'none'")
    ctx.add_argument("--date", help="YYYY-MM-DD (default: today)")
    ctx.add_argument("--projects-dir", default=digest.default_projects_dir(),
                     help="Claude Code's projects folder (default: ~/.claude/projects)")
    ctx.set_defaults(run=cmd_context)

    commit = sub.add_parser("commit", help="commit the approved daily log and push")
    commit.add_argument("--sink", required=True, help="path to the sink git repo")
    commit.add_argument("--date", required=True, help="YYYY-MM-DD")
    commit.set_defaults(run=cmd_commit)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except UsageError as e:
        print(f"worklog-daily: {e}", file=sys.stderr)
        return ExitCode.BAD_INPUT
    except Exception as e:  # noqa: BLE001 - the caller needs a clean message, not a traceback
        print(f"worklog-daily: unexpected error: {e!r}", file=sys.stderr)
        return ExitCode.UNEXPECTED
