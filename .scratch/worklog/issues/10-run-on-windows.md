# 10: Run on Windows

**What to build:** The plugin works on the user's Windows machine. That's where they use Claude Code, and Claude Code's Bash tool there runs Git Bash. `worklog-sink`, and later `worklog-digest`, start even when the only Python on PATH is `python` or `py`, not `python3`. Named timezones work.

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] The `bin/` commands start from Git Bash on Windows when Python is reachable as `python3`, `python` or `py -3`. They skip the Microsoft Store `python3` stub, and if no Python is found they print a clear message naming what they tried
- [ ] A named timezone works on Windows. Either install the `tzdata` package automatically or tell the user how. If the timezone database is missing, the error says so instead of "unknown timezone"
- [ ] The `/worklog:log` skill's command works when the sink path is a Windows path (`C:\Users\...` or `C:/Users/...`)
- [ ] Checked on the user's machine. This can't be done from the cloud container: the user runs `/worklog:log` once and reports the result
