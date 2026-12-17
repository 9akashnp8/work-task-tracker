# 05: `/worklog:daily-log` with Done and Other work

**What to build:** `/worklog:daily-log [date]` gets the day's digest, merges in that day's inbox, and drafts `daily/<date>.md` with Done (by project) and Other work. It shows the draft and waits while I request edits. On approval it commits, deletes the inbox file and pushes. This is the first end-to-end daily log, without open items or Challenges.

**Blocked by:** 04

**Status:** done

- [x] The digest reaches Claude through `` !`worklog-daily context ...` `` injection, with the settings passed as flags. If shell injection is disabled, the skill runs the same command with the Bash tool instead
- [x] The date defaults to today, and a past date works for backfill
- [x] The draft matches the daily format in the spec. Front matter lists the projects, there is one Done bullet per piece of work, and empty sections are left out
- [x] Nothing gets committed until I approve. Edits I ask for in chat, or make to the file directly, are kept
- [x] On approval it commits `daily: <date>`, removes `inbox/<date>.md` in the same commit, and pushes
- [x] If the date already has a committed log, it shows that log and asks before redrafting
- [x] An empty digest and empty inbox give "nothing to log", not an empty file

## Notes from building it

- The skill injects `worklog-daily context`, which wraps the digest with the date, a status and the inbox, instead of `worklog-digest` alone. `worklog-daily commit` does the commit. See "`worklog-daily`" in the spec.
- Tested at the command seam: `tests/test_daily.py` runs both subcommands against a temp sink and the session fixtures.
- Checked against Claude Code 2.1.351 with a probe skill: `bin/` is on PATH for injected commands, which go through Bash permission checks. A non-zero exit stops the skill. `${user_config...}` is substituted in injected commands but not in frontmatter. `$ARGUMENTS` is not shell-quoted, so it never goes into the injected command.
- End to end with `claude -p` in an isolated config:
  - A real session in a demo repo, then `/worklog:log`, then `/worklog:daily-log`, drafted Done and Other work correctly.
  - "drop the (not yet tested) note" edited the file.
  - "approve" committed `daily: <date>` with the inbox deletion and pushed.
  - Rerunning showed the committed log and asked before redrafting. That run showed a redraft would lose Other work, so the skill now keeps it.
  - `yesterday` resolved to the right date: nothing to log.
  - A date argument with `"; touch ...` ran nothing; Claude asked which day I meant.
