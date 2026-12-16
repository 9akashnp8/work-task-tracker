---
name: log
description: Add a non-code work entry (meeting, interview, review) to today's work log inbox
argument-hint: "<what you did>"
disable-model-invocation: true
allowed-tools: Bash(worklog-sink log *)
---

Add one entry to today's work log inbox. The next `/worklog:daily-log` folds it into the daily log.

The entry text is everything after the command:

<entry>
$ARGUMENTS
</entry>

If the entry is empty, ask what to log and stop. Don't make one up.

If the sink path here still reads as a `${...}` placeholder, the plugin isn't configured: say to run `/plugin configure worklog@work-task-tracker` and stop. Sink path: `${user_config.sink_path}`

Otherwise run this once with the Bash tool, passing the entry text exactly as written as the last argument, after `--`. Put it in single quotes, writing each `'` inside it as `'\''`:

```
worklog-sink log --sink "${user_config.sink_path}" --tz "${user_config.timezone}" -- '<entry text>'
```

Then reply with one line based on the exit code:

- 0: say it was logged, and to which file.
- 3: say it was logged and committed but not pushed, and quote git's error.
- 1 or 2: say nothing was logged, and quote the error.
- 4: say something unexpected went wrong, quote the error, and suggest checking `inbox/` in the sink repo by hand.

Don't edit any files yourself, and don't run other git commands.
