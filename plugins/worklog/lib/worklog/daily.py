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
from enum import Enum

from worklog import digest
from worklog.clock import parse_day, today
from worklog.errors import ExitCode, UsageError
from worklog.sink import (
    commit_only, committed_text, git, has_unpushed_commits, inbox_path, is_tracked, report_push,
    require_sink_root, unchanged_since_head,
)

PLACEHOLDER = "${user_config."
# argparse dest -> the userConfig key the skill fills it from
USER_CONFIG_KEY = {"sink": "sink_path", "include": "include", "emails": "git_author_emails",
                   "tz": "timezone", "aliases": "project_aliases"}


class Status(str, Enum):
    READY = "ready"
    NOTHING_TO_LOG = "nothing-to-log"
    ALREADY_LOGGED = "already-logged"
    NOT_CONFIGURED = "not-configured"
    ERROR = "error"


def daily_path(day):
    return f"daily/{day}.md"


# ---------------------------------------------------------------- context


def cmd_context(args):
    try:
        print(context(args), end="")
    except UsageError as e:
        print(f"Status: {Status.ERROR.value}\nError: {e}")
    except Exception as e:  # noqa: BLE001 - the skill must load; Claude reports the error
        print(f"Status: {Status.ERROR.value}\nError: unexpected error: {e!r}")
    return ExitCode.OK


def context(args):
    unset = [key for dest, key in USER_CONFIG_KEY.items() if PLACEHOLDER in getattr(args, dest)]
    if unset:
        return f"Status: {Status.NOT_CONFIGURED.value}\nUnset settings: {', '.join(unset)}\n"

    sink = require_sink_root(args.sink)
    now = today(args.tz)
    day = parse_day(args.date) if args.date else now
    daily_rel = daily_path(day)
    committed_log = committed_text(sink, daily_rel)
    inbox_file = sink / inbox_path(day)
    inbox = inbox_file.read_text(encoding="utf-8").strip() if inbox_file.exists() else ""
    digest_text = digest.build_digest(day, args.tz, args.include, str(sink), args.aliases,
                                      args.projects_dir, args.emails).strip()

    if committed_log is not None:
        status = Status.ALREADY_LOGGED
    elif not digest_text and not inbox:
        status = Status.NOTHING_TO_LOG
    else:
        status = Status.READY

    out = [f"Date: {day}", f"Today: {now}", f"Status: {status.value}", f"Daily file: {sink / daily_rel}"]
    if (sink / daily_rel).exists() and not unchanged_since_head(sink, daily_rel):
        out.append("Uncommitted draft: yes")
    if has_unpushed_commits(sink):
        out.append("Unpushed commits: yes")
    if committed_log is not None:
        out += ["", "## Committed log", "", committed_log.strip()]
    out += ["", f"## Inbox ({inbox_path(day)})", "", inbox or "(empty)"]
    out += ["", "## Digest", "", digest_text or "(no Claude Code work that day)"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- commit


def front_matter_date(text):
    """The `date:` value from the file's front matter, unquoted, or None."""
    match = re.match(r"\A\ufeff?---\n(.*?)\n---", text, re.DOTALL)
    if not match:
        return None
    found = re.search(r"""^date:\s*(["']?)([^\s"'#]+)\1\s*(#.*)?$""", match.group(1), re.MULTILINE)
    return found.group(2) if found else None


def check_daily_file(sink, day):
    daily = sink / daily_path(day)
    text = daily.read_text(encoding="utf-8") if daily.is_file() else ""
    if not text.strip():
        raise UsageError(f"no daily log to commit at {daily}")
    found = front_matter_date(text)
    if found != str(day):
        raise UsageError(f"{daily_path(day)} must start with front matter holding date: {day}, "
                         f"but it has date: {found or '(none)'}")


def cmd_commit(args):
    sink = require_sink_root(args.sink)
    day = parse_day(args.date)
    daily_rel, inbox_rel = daily_path(day), inbox_path(day)
    check_daily_file(sink, day)

    inbox = sink / inbox_rel
    inbox_bytes = inbox.read_bytes() if inbox.exists() else None
    inbox_committed = committed_text(sink, inbox_rel) is not None

    if unchanged_since_head(sink, daily_rel):
        if inbox_bytes is not None:
            raise UsageError(f"{inbox_rel} has entries that aren't in {daily_rel} yet. "
                             "Add them to the log (or delete the inbox file), then commit again.")
        if not inbox_committed:
            return report_push(sink, f"{daily_rel} is already committed; nothing new to commit.")

    # The inbox goes in the same commit when HEAD has it. One that was never committed
    # is deleted once the log is in, since the draft was made from it.
    paths = [daily_rel] + ([inbox_rel] if inbox_committed else [])
    if inbox_committed and inbox_bytes is not None:
        inbox.unlink()

    def restore():
        if inbox_committed and inbox_bytes is not None:
            inbox.write_bytes(inbox_bytes)

    refused = commit_only(sink, paths, f"daily: {day}", restore)
    if refused:
        print(f"The draft is still at {daily_rel}.", file=sys.stderr)
        return refused

    if not inbox_committed and inbox_bytes is not None:
        if is_tracked(sink, inbox_rel):
            git(sink, "rm", "--cached", "--quiet", "--", inbox_rel)
        inbox.unlink()
    removed = f" and removed {inbox_rel}" if inbox_bytes is not None or inbox_committed else ""
    return report_push(sink, f"Committed {daily_rel}{removed}.")


# ---------------------------------------------------------------- command


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="worklog-daily", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    ctx = sub.add_parser("context", help="print the day's status, inbox and digest")
    ctx.add_argument("--sink", required=True, help="path to the sink git repo")
    ctx.add_argument("--date", help="YYYY-MM-DD (default: today)")
    ctx.add_argument("--emails", default="", help="my git author emails, comma-separated")
    digest.add_source_args(ctx)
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
