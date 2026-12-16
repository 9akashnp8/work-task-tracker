# 03: `/worklog:todo` and `/worklog:plan`

**What to build:** `/worklog:todo <text>` adds an unticked action item to `open-items.md` in the sink. `/worklog:plan <text>` adds a planned item for the current ISO week, or for next week with `--next-week`. Each command commits and pushes.

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] The first use creates `open-items.md` with both sections from the spec
- [ ] Todo items read `- [ ] <text> (added <date>)` under Action items
- [ ] Plan items read `- [ ] <text> (planned <date>, for <ISO week>)` under Planned. `--next-week` gives the next ISO week, including across a year boundary
- [ ] Existing items and the order of the file stay as they were
- [ ] Commits and pushes the same way as `/worklog:log`, and neither skill can be triggered by Claude
