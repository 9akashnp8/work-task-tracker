# 07: Daily log updates open items, plus Challenges

**What to build:** `/worklog:daily-log` also proposes changes to `open-items.md`: new action items it spotted in the day's work, and existing items the day's work completed. It shows them as a diff next to the daily draft. It also writes a Challenges section. On approval, both files are committed together.

**Blocked by:** 03, 05

**Status:** ready-for-agent

- [ ] New action items are added with `(added <date>)`. It never adds plans, which only come from `/worklog:plan`
- [ ] Completed items are ticked with `done <date>`, and each proposed tick is listed so I can reject it
- [ ] Challenges come from the digest (long debugging stretches, reverts, repeated failures), and I can add or remove them during review
- [ ] One commit holds the daily file, the `open-items.md` change and the inbox deletion
- [ ] If I reject every open-items change, the daily log still commits on its own
