# 09: `/worklog:doctor` and README

**What to build:** `/worklog:doctor` checks the setup and says what to fix. A README in this repo explains install, settings and the daily and weekly routine.

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] Doctor checks that the required settings are set, that the sink path is a git repo with a remote, that each include glob matches at least one directory, that `cleanupPeriodDays` is above 30, and that `worklog-digest` is on PATH
- [ ] Doctor writes nothing and can't be triggered by Claude on its own
- [ ] The README covers creating the sink repo, adding the marketplace, installing, the settings and what each means, setting `cleanupPeriodDays`, and local development with `--plugin-dir` and `validate`
