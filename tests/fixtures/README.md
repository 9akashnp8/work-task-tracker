# Test fixtures

`projects/` is laid out like `~/.claude/projects`. Every file is a trimmed copy of a real session written by Claude Code 2.1.348 on 2026-12-16. They were trimmed with a one-off script that:

- kept only the keys the digest might read, plus enough of the rest to look real
- cut long text, tool input and tool output to a few hundred characters, and replaced thinking with `(trimmed)`
- rewrote paths to `/home/dev/...`

| Session | What it covers |
|---|---|
| `-home-dev-work-demo-api/06653f90-...jsonl` | A normal session in a git repo on branch `feat/greeting`. One prompt; Claude writes `greet.py`, edits it, starts a subagent, and replies. |
| `-home-dev-work-demo-api/06653f90-.../subagents/agent-ad87a3d735c856adc.jsonl` | That session's subagent, in its own file with `isSidechain: true`, plus the `.meta.json` Claude Code writes beside it. |
| `-home-dev-work-demo-api/5d0b3c2e-...jsonl` | **Edited:** the same session with a new session id, new line uuids and every timestamp shifted to start at 2026-12-15T23:59:55Z. The prompt, Write and Edit fall on the 15th; the subagent call and the final reply fall on the 16th (UTC). |
| `-home-dev-work-notes/07a761b5-...jsonl` | A session that only ran `/worklog:log Interviewed backend candidate, didn't decide yet`. Includes the skill body as an `isMeta` line and the `worklog-sink` Bash call. |

`../../scripts/probe_sessions.py tests/fixtures/projects` summarises their shape.
