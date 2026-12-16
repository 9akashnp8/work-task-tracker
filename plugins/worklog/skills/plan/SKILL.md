---
name: plan
description: Add a planned item for this week, or next week with --next-week, to open-items.md in the work log
argument-hint: "<what you plan to do> [--next-week]"
disable-model-invocation: true
allowed-tools: Bash(worklog-sink plan *)
---

Add one planned item to `open-items.md` in the work log sink, for the current ISO week or the next one. Unfinished plans for this week and plans for next week make up Planned for Next Week in the weekly report.

Everything after the command:

<input>
$ARGUMENTS
</input>

If the input contains `--next-week` as a separate word, at the start or the end, take it out: the item is for next week. Everything else is the item text.

If the item text is empty, ask what to plan and stop. Don't make one up.

If the sink path here still reads as a `${...}` placeholder, the plugin isn't configured: say to run `/plugin configure worklog@work-task-tracker` and stop. Sink path: `${user_config.sink_path}`

Otherwise run this once with the Bash tool, passing the item text exactly as written as the last argument, after `--`. Add `--next-week` before the `--` only if it was in the input. Put the text in single quotes, writing each `'` inside it as `'\''`:

```
worklog-sink plan --sink "${user_config.sink_path}" --tz "${user_config.timezone}" [--next-week] -- '<item text>'
```

Then reply with one line based on the exit code:

- 0: say it was planned, for this week or next week.
- 3: say it was planned and committed but not pushed, and quote git's error.
- 1 or 2: say nothing was added, and quote the error.
- 4: say something unexpected went wrong, quote the error, and suggest checking `open-items.md` in the sink repo by hand.

Don't edit any files yourself, and don't run other git commands.
