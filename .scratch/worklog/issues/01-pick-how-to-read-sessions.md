# 01: Pick how to read sessions

**What to build:** A short written decision on how `worklog-digest` reads Claude Code sessions: the Agent SDK (`claude-agent-sdk`) or the raw transcript files. Includes trimmed real sessions to use as test data. See "Reading sessions" in `docs/spec.md`.

The deciding fact is whether the SDK's messages carry per-message timestamps. Without them, a session that runs past midnight can't be split between two days, so the raw files win.

This needs the user's machine, where the local sessions live. Either connect it to the session or have the user send a few session files.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] On real sessions, `list_sessions()` and `get_session_messages()` were run, and the output shows whether messages carry timestamps, how tool calls (name, file path) appear, and how subagent messages are marked
- [x] Checked whether the SDK reads local files with no network call or API key, and which Python version it needs
- [x] The same facts were checked in the raw files: `timestamp`, `cwd`, `gitBranch`, `type`, `isSidechain`, `message.content` block types, and how a slash command shows up in a user message
- [x] The decision and its reasons are recorded in the spec, replacing the "decided by ticket 01" section
- [x] At least three trimmed fixture sessions are saved for tests, with no client secrets. Between them they cover: a normal session, one that crosses midnight, one that uses a subagent, and one that only ran a `/worklog:` command

## Outcome

Raw transcript files, not the Agent SDK. The reasons and the format notes are in `docs/spec.md` under "Reading sessions".

The user's computer couldn't be attached (Windows computers can't be used from cloud sessions on this account), so this was done against sessions in the cloud container, Claude Code 2.1.347 and 2.1.348. The fixtures come from fresh sessions recorded for the purpose, not the user's work.

The user ran `python scripts/probe_sessions.py` on their Windows machine: 474 sessions, Claude Code 2.1.270 to 2.1.330. The keys match. It also showed workflow agents nested under `subagents/workflows/`, worktrees, compactions, `[Request interrupted` text, `api-request-blob` lines that repeat content, and `Write` calls using `path`. The spec and ticket 04 now cover these.

The user's machine is Windows. That raises issues for later tickets:

- `bin/` scripts are extensionless Python with `#!/usr/bin/env python3`. Claude Code's Bash tool on Windows runs Git Bash, where `python3` often isn't on PATH, or is the Microsoft Store stub. Ticket 10.
- Python on Windows has no timezone database, so `ZoneInfo("Asia/Kolkata")` fails unless `tzdata` is installed. `local` still works. Ticket 10.
- Transcript `cwd` values will be Windows paths (`C:\Users\...`), and include globs must match them case-insensitively. Ticket 04 has to handle this.
