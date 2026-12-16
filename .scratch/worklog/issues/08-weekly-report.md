# 08: `/worklog:weekly-report`

**What to build:** `/worklog:weekly-report [week]` builds `weekly/<ISO week>.md` from that week's reviewed daily logs and `open-items.md`, following the company template: Summary, Action Items, Planned for Next Week, Challenges, Achievements. It has the same review loop as the daily log. On approval it commits, clears that week's ticked items from `open-items.md`, and pushes.

**Blocked by:** 07

**Status:** ready-for-agent

- [ ] The week defaults to the current ISO week and covers Monday to Friday
- [ ] For each weekday with no daily log (up to today, or up to Friday for a past week), it offers to run the daily log first. If I decline, the days are listed in `missing_days`
- [ ] Each section is filled as the spec says: Summary covers everything briefly, Action Items are the unticked actions, Planned lists carried-over this-week plans plus next-week plans, Challenges are merged, and Achievements are 2 to 5 impact-worded highlights
- [ ] On approval, one commit holds the report and the `open-items.md` cleanup, with message `weekly: <week>`
- [ ] If the week already has a report, it shows that report and asks before redrafting
