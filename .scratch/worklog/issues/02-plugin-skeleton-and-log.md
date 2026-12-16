# 02: Plugin skeleton and `/worklog:log`

**What to build:** The thinnest working version of the whole plugin. After installing `worklog` from this repo's marketplace, Claude Code asks for the plugin settings. Running `/worklog:log Interviewed backend candidate` appends a bullet to today's inbox file in the sink repo, commits it and pushes it.

This ticket proves packaging, `userConfig`, skill substitution and git writes all work before anything harder gets built on them.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] A marketplace at the repo root lists one plugin, `worklog`, located in a subfolder
- [x] The plugin manifest declares all five `userConfig` keys from the spec, with types, descriptions and defaults
- [x] `claude plugin validate --strict` passes on the plugin
- [x] `claude --plugin-dir` loads it, and `/worklog:log <text>` appears with an argument hint (loading and running checked headless; the hint itself only shows in the interactive picker, not checked)
- [x] The skill sets `disable-model-invocation: true`, and Claude doesn't trigger it on its own when asked "log that I interviewed someone"
- [x] Running it creates or appends to `inbox/<today>.md` in the sink, then commits with `log: <date>` and pushes
- [x] If the push fails, the commit stays and the command says so
- [x] Today's date follows the `timezone` setting

## Notes from building it

- Checked with `claude -p` against a temporary sink repo: install from the local marketplace, set the settings with `claude plugin configure --values-stdin`, run `/worklog:log`, entries with apostrophes and a leading `-` land correctly. "log that I interviewed someone" did not trigger the skill.
- `claude plugin install` from the command line doesn't ask for the settings. It says to run `/plugin configure worklog@work-task-tracker`.
- An unset setting reaches the skill as the literal text `${user_config.sink_path}`. The skill checks for that and stops.
