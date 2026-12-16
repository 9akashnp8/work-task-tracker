# 04: Digest: prompts and replies for one day

**What to build:** `worklog-digest --date <day>` prints a Markdown digest. For each project it lists my prompts and Claude's final reply per turn, for that calendar day only. It reads sessions the way ticket 01 decided, through a single session-reading module. The command is on Claude's PATH when the plugin is enabled.

**Blocked by:** 01, 02

**Status:** done

- [x] Only one module knows the session format. It returns plain records (time, cwd, branch, role, text, files edited), and everything else works from those records
- [x] Only sessions whose `cwd` matches an `include` glob appear. The sink repo and turns that only ran a `/worklog:` command are skipped
- [x] Subagent messages, tool output and thinking are left out
- [x] Day boundaries follow `--tz`. A session that crosses midnight contributes to both days
- [x] Prompts are cut to about 500 characters and replies to about 800
- [x] Projects are named by git repo folder, with aliases from `--aliases` applied
- [x] A day with no matching work prints an empty digest and exits 0. A line that can't be read is skipped, not fatal
- [x] Each line gets its project from its own `cwd`, because `cwd` can change inside a session. A git worktree counts as its main repo
- [x] Reads only `user` and `assistant` lines from top-level session files. `api-request-blob` and the other line types are ignored, and so are API error messages
- [x] Files last modified before the requested day are skipped without being opened. The user's machine has 474 sessions
- [x] Slash commands read as `/name args`. `isMeta` lines, compact summaries, `<task-notification>`, `<local-command-stdout>` and `[Request interrupted` aren't prompts. `<system-reminder>` blocks are stripped from prompts
- [x] A day that has a turn's reply but not its prompt (the midnight fixture on the 16th) still shows the reply, marked as continuing from the day before
- [x] Paths are compared the Windows way when the transcripts hold Windows paths: case-insensitive, `\` and `/` both accepted
- [x] Unit tests (standard library `unittest`) run against the ticket 01 fixtures and cover each point above

## Notes from building it

- Tested at two seams agreed with the user: the session reader against the fixtures plus synthetic lines, and the `worklog-digest` command against fixtures and temporary git repos (worktree, aliases, Windows paths).
- Ran it on this cloud session's own transcript for 2026-12-15 and 2026-12-16. Prompts and final replies came out right. `/autocompact` and agent notifications were left out, and the turns before and after midnight landed on the right days.
- `--emails` isn't accepted yet. Ticket 06 adds it with the git commits.
- Code review (spec and standards) found and fixed:
  - The reply is now the turn's final reply across midnight and across projects. An earlier version showed a "Let me look…" progress line as the reply when the answer came after midnight, or when it was written in another project.
  - Image-only prompts start their own turn as "(image)". Before, their reply overwrote the previous turn's.
  - Lines with no timestamp offset or a non-string `cwd` are skipped. Before, they crashed the whole digest.
  - Removed worktrees and deleted subfolders map to their repo via the nearest existing parent.
  - Projects are keyed by repo folder, so two repos called `api` stay apart (`client-a/api`, `client-b/api`).
  - Review turns after `/worklog:daily-log` or `/worklog:weekly-report` in the same session are left out.
  - A missing projects folder is exit 2, `--sink` is required, and output is UTF-8 on any console.
  - No git on PATH, or a hung git, falls back to the folder name.
  - Prompts no longer lose everything after an early space when a long URL follows.
  - Windows case is ignored in globs, sink, aliases and project names. Alias paths may contain `=`.
  - Lines already read (same `uuid`) are skipped. The midnight fixture got fresh uuids for this.
- Known limits are listed in the spec under "How turns are built".
