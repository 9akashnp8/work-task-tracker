# 02: Plugin skeleton and `/worklog:log`

**What to build:** The thinnest working version of the whole plugin. After installing `worklog` from this repo's marketplace, Claude Code asks for the plugin settings. Running `/worklog:log Interviewed backend candidate` appends a bullet to today's inbox file in the sink repo, commits it and pushes it.

This ticket proves packaging, `userConfig`, skill substitution and git writes all work before anything harder gets built on them.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] A marketplace at the repo root lists one plugin, `worklog`, located in a subfolder
- [ ] The plugin manifest declares all five `userConfig` keys from the spec, with types, descriptions and defaults
- [ ] `claude plugin validate --strict` passes on the plugin
- [ ] `claude --plugin-dir` loads it, and `/worklog:log <text>` appears with an argument hint
- [ ] The skill sets `disable-model-invocation: true`, and Claude doesn't trigger it on its own when asked "log that I interviewed someone"
- [ ] Running it creates or appends to `inbox/<today>.md` in the sink, then commits with `log: <date>` and pushes
- [ ] If the push fails, the commit stays and the command says so
- [ ] Today's date follows the `timezone` setting
