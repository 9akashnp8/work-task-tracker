# 05: `/worklog:daily-log` with Done and Other work

**What to build:** `/worklog:daily-log [date]` gets the day's digest, merges in that day's inbox, and drafts `daily/<date>.md` with Done (by project) and Other work. It shows the draft and waits while I request edits. On approval it commits, deletes the inbox file and pushes. This is the first end-to-end daily log, without open items or Challenges.

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] The digest reaches Claude through `` !`worklog-digest ...` `` injection, with the settings passed as flags. If shell injection is disabled, the skill runs the same command with the Bash tool instead
- [ ] The date defaults to today, and a past date works for backfill
- [ ] The draft matches the daily format in the spec. Front matter lists the projects, there is one Done bullet per piece of work, and empty sections are left out
- [ ] Nothing gets committed until I approve. Edits I ask for in chat, or make to the file directly, are kept
- [ ] On approval it commits `daily: <date>`, removes `inbox/<date>.md` in the same commit, and pushes
- [ ] If the date already has a committed log, it shows that log and asks before redrafting
- [ ] An empty digest and empty inbox give "nothing to log", not an empty file
