# 03: `/worklog:todo` and `/worklog:plan`

**What to build:** `/worklog:todo <text>` adds an unticked action item to `open-items.md` in the sink. `/worklog:plan <text>` adds a planned item for the current ISO week, or for next week with `--next-week`. Each command commits and pushes.

**Blocked by:** 02

**Status:** done

- [x] The first use creates `open-items.md` with both sections from the spec
- [x] Todo items read `- [x] <text> (added <date>)` under Action items
- [x] Plan items read `- [x] <text> (planned <date>, for <ISO week>)` under Planned. `--next-week` gives the next ISO week, including across a year boundary
- [x] Existing items and the order of the file stay as they were
- [x] Commits and pushes the same way as `/worklog:log`, and neither skill can be triggered by Claude

## Notes from building it

- Checked with `claude -p` against a temporary sink: `/worklog:todo` and `/worklog:plan ... --next-week` wrote the right lines, committed and pushed. "Add a todo to my work log: book the design review." didn't trigger either skill.
- New items go after the last list item under their heading, not at the end of the section, so free-text notes in the file stay put.
