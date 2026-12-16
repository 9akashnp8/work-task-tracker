---
name: todo
description: Add an action item (an open to-do or follow-up) to open-items.md in the work log
argument-hint: "<what needs doing>"
disable-model-invocation: true
allowed-tools: Bash(worklog-sink todo *)
---

Add one action item to `open-items.md` in the work log sink. It shows up under Action Items in the weekly report until a daily log review ticks it off.

The item text is everything after the command:

<item>
$ARGUMENTS
</item>

If the item is empty, ask what to add and stop. Don't make one up.

If the sink path here still reads as a `${...}` placeholder, the plugin isn't configured: say to run `/plugin configure worklog@work-task-tracker` and stop. Sink path: `${user_config.sink_path}`

Otherwise run this once with the Bash tool, passing the item text exactly as written as the last argument, after `--`. Put it in single quotes, writing each `'` inside it as `'\''`:

```
worklog-sink todo --sink "${user_config.sink_path}" --tz "${user_config.timezone}" -- '<item text>'
```

Then reply with one line based on the exit code:

- 0: say it was added to `open-items.md`.
- 3: say it was added and committed but not pushed, and quote git's error.
- 1 or 2: say nothing was added, and quote the error.
- 4: say something unexpected went wrong, quote the error, and suggest checking `open-items.md` in the sink repo by hand.

Don't edit any files yourself, and don't run other git commands.
