# 04: Digest: prompts and replies for one day

**What to build:** `worklog-digest --date <day>` prints a Markdown digest. For each project it lists my prompts and Claude's final reply per turn, for that calendar day only. It reads sessions the way ticket 01 decided, through a single session-reading module. The command is on Claude's PATH when the plugin is enabled.

**Blocked by:** 01, 02

**Status:** ready-for-agent

- [ ] Only one module knows the session format. It returns plain records (time, cwd, branch, role, text, files edited), and everything else works from those records
- [ ] Only sessions whose `cwd` matches an `include` glob appear. The sink repo and turns that only ran a `/worklog:` command are skipped
- [ ] Subagent messages, tool output and thinking are left out
- [ ] Day boundaries follow `--tz`. A session that crosses midnight contributes to both days
- [ ] Prompts are cut to about 500 characters and replies to about 800
- [ ] Projects are named by git repo folder, with aliases from `--aliases` applied
- [ ] A day with no matching work prints an empty digest and exits 0. A line that can't be read is skipped, not fatal
- [ ] Each line gets its project from its own `cwd`, because `cwd` can change inside a session. A git worktree counts as its main repo
- [ ] Reads only `user` and `assistant` lines from top-level session files. `api-request-blob` and the other line types are ignored, and so are API error messages
- [ ] Files last modified before the requested day are skipped without being opened. The user's machine has 474 sessions
- [ ] Slash commands read as `/name args`. `isMeta` lines, compact summaries, `<task-notification>`, `<local-command-stdout>` and `[Request interrupted` aren't prompts. `<system-reminder>` blocks are stripped from prompts
- [ ] A day that has a turn's reply but not its prompt (the midnight fixture on the 16th) still shows the reply, marked as continuing from the day before
- [ ] Paths are compared the Windows way when the transcripts hold Windows paths: case-insensitive, `\` and `/` both accepted
- [ ] Unit tests (standard library `unittest`) run against the ticket 01 fixtures and cover each point above
