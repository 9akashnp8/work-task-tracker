# Work log plugin: v1 spec

Status: agreed design, not built yet. Last updated 2026-12-16, after checking it against the Claude Code docs at code.claude.com.

## Why

Most of my work happens in Claude Code sessions. Every Friday I owe my manager a weekly report. Every month I fill in my OKRs, and once a year there's a mid-year review. Right now I rebuild all of that from memory.

This plugin reads my local Claude Code sessions, drafts a daily log I review and commit, and builds the weekly report from those reviewed logs. The committed history is the raw material for OKRs and the mid-year review later.

## Scope

In v1:

- Daily log drafted from local Claude Code sessions and git commits, reviewed before commit.
- Manual entries for non-code work (`/worklog:log`), action items (`/worklog:todo`) and plans (`/worklog:plan`).
- A rolling `open-items.md` that tracks action items and plans across days.
- Weekly report in Markdown, following the company template.
- A `/worklog:doctor` setup check.

Not in v1:

- Cloud sessions (claude.ai/code). Their transcripts never reach the local disk. Nearly all my sessions are local.
- PowerPoint output. The report currently goes out as a .pptx, but Markdown is enough for the PoC.
- OKR mapping and mid-year review summaries.
- Linear, Jira or other ticketing sync.
- Starring notable items during daily review.
- A mod with a pane and a "Generate weekly report" button. Mod buttons can call `$.prompt.submit({ asUser: true, text })`, but the docs don't confirm the text runs as a slash command. Needs testing first.
- A `claude plugin eval` suite for draft quality. Every eval run is a real model call, so it waits until the drafts are worth tuning.
- CI.
- Running `/worklog:daily-log` on a schedule. Cloud scheduled tasks can't read local transcripts, and scheduled runs don't execute skills marked `disable-model-invocation`. Since every log gets reviewed anyway, nothing is lost.
- A storage backend more secure than a private git repo. Markdown in git is for proving the idea. If it works, storage moves somewhere more locked down.

## Plugin

The plugin is named `worklog`. Claude Code namespaces every plugin skill as `/plugin-name:skill-name`, so the commands are `/worklog:daily-log` and so on. A plugin can't register a bare `/daily-log`.

### Plugin repo (this repo, `work-task-tracker`)

```
.claude-plugin/
  marketplace.json          # one entry, source "./plugins/worklog"
plugins/worklog/
  .claude-plugin/
    plugin.json             # name, version, description, userConfig
  skills/
    daily-log/SKILL.md
    weekly-report/SKILL.md
    log/SKILL.md
    todo/SKILL.md
    plan/SKILL.md
    doctor/SKILL.md
  bin/
    worklog-sink            # Python 3: writes to the sink repo, commits, pushes
    worklog-digest          # Python 3: builds the day's digest
  lib/worklog/              # Python modules behind both commands
tests/                      # python3 -m unittest discover -s tests
  fixtures/                 # trimmed real sessions
docs/
  spec.md
```

The plugin lives in a subfolder because every marketplace example in the docs does it that way. A plugin at the marketplace root (`"source": "./"`) isn't confirmed to work.

Every skill sets `disable-model-invocation: true`. They all write to git, so only I should trigger them.

Skills are the current way to add commands. The docs say "Custom commands have been merged into skills", and `commands/` survives only for older plugins.

`worklog-sink` and `worklog-digest` live in `bin/` because Claude Code puts that folder on the Bash tool's `PATH`. `${CLAUDE_PLUGIN_ROOT}` is not set inside Bash commands Claude runs, so a script path built from it would break.

### Configuration: `userConfig`

Claude Code stores these in my `settings.json` under `pluginConfigs`. No hand-written config file. The docs say Claude Code asks for them when the plugin is enabled. Installing from the command line (`claude plugin install`) doesn't ask: it says the options are unset and to run `/plugin configure`.

| Key | Type | Required | Example |
|---|---|---|---|
| `sink_path` | directory | yes | `~/code/work-log` |
| `include` | string, comma-separated globs | yes | `~/work/**, ~/clients/**` |
| `git_author_emails` | string, comma-separated | yes | `me@company.com` |
| `timezone` | string | no, default `local` | `Asia/Kolkata` |
| `project_aliases` | string, `path=Name` pairs separated by `;` | no, default `none` | `~/work/acme-bff=Acme Checkout BFF` |

Lists are plain comma-separated strings, not `multiple: true`. The docs don't say how an array value appears when substituted into a skill, so I'm not relying on it. The docs also don't say what an unset key turns into. In practice it stays as the literal text `${user_config.sink_path}`, so every optional key has a default (`none` means no aliases), and skills stop with a "run `/plugin configure`" message when a required value is still a placeholder.

Skills pass these values to `worklog-digest` as command-line flags, using `${user_config.KEY}` substitution in the skill text. Claude Code substitutes non-sensitive values in skill content, and none of these are sensitive.

- `include`: a session counts only if its `cwd` matches one of these globs. Anything outside is ignored, so a forgotten personal repo fails safe.
- `project_aliases`: optional display names. The default project name is the git repo's folder name, or the `cwd` folder name outside git.
- `timezone`: a day is a calendar day in this timezone, so work after midnight belongs to the next date.

### Install and setup

1. Create the private sink repo and clone it.
2. `claude plugin marketplace add 9akashnp8/work-task-tracker`, then `claude plugin install worklog@work-task-tracker`. Fill in the settings with `/plugin configure worklog@work-task-tracker`.
3. Set `"cleanupPeriodDays": 365` in `~/.claude/settings.json`. Claude Code deletes transcripts after 30 days by default, which limits backfill.
4. Run `/worklog:doctor`.

For development: `claude --plugin-dir plugins/worklog` loads the plugin for one session, `/reload-plugins` picks up edits, and `claude plugin validate plugins/worklog --strict` checks the structure.

## Sink repo (separate, private, e.g. `work-log`)

```
daily/2026-12-15.md
weekly/2026-W51.md
inbox/2026-12-15.md       # /worklog:log entries waiting for the next daily log
open-items.md
```

Weeks use ISO week numbers. The plugin commits and pushes to this repo. If the push fails, the commit stays local and the command says so.

## Capture: `worklog-digest`

Nothing runs in the background and there are no hooks. A `SessionEnd` hook would only get a share of a 1.5-second time limit anyway. `/worklog:daily-log` reads sessions at the moment I run it, which also makes backfill free for any day still on disk.

```
worklog-digest --date 2026-12-15 --sink PATH --include GLOBS --emails EMAILS [--tz TZ] [--aliases ALIASES]
```

It prints a Markdown digest to stdout, one section per project. Exit code 0 with an empty digest means no work was found for that day.

### Reading sessions: decided by ticket 01

The docs say the transcript format "is internal to Claude Code and changes between versions", and point to the Agent SDK instead. There are two candidates:

- Agent SDK (`pip install claude-agent-sdk`): `list_sessions()` returns each session's `cwd`, `created_at`, `last_modified` and `git_branch`. `get_session_messages()` returns messages with an untyped `message` field. The docs don't say whether messages carry timestamps or how tool calls are shaped.
- Raw files at `~/.claude/projects/<encoded-path>/<session-id>.jsonl`. Every line has `timestamp`, `cwd`, `gitBranch`, `type`, `isSidechain` and `message.content`. No dependencies, but the format can change without notice.

Per-message timestamps are the deciding fact. Without them a session that runs past midnight can't be split between two days. If the SDK provides them, the SDK wins. Otherwise the raw files win.

Either way, exactly one module reads sessions and turns them into plain records (time, cwd, branch, role, text, files edited). The rest of the digest only sees those records, so a format change touches one file.

### What goes in the digest

For each project, for the given date:

- My prompts, truncated to about 500 characters. Tool results are not prompts.
- Claude's final reply per turn, meaning the last assistant text before the next prompt, truncated to about 800 characters.
- Files edited by the `Edit`, `MultiEdit`, `Write` and `NotebookEdit` tools, relative to the repo root and deduplicated.
- Branch names seen that day.
- PR or issue URLs that appear in replies.
- Commits by my author emails in that repo that day, from `git log`. This picks up commits I made by hand too.

The digest skips:

- sessions whose `cwd` is inside the sink repo
- sessions, or turns, that only ran a `/worklog:` command
- subagent messages, since the parent session already covers that work
- tool output, file contents, thinking

Known gap: git commits get collected only for repos that had a Claude session that day. A day of hand-only commits in a repo with no session won't appear. Fine for v1.

## `/worklog:daily-log [date]`

Date defaults to today. The skill runs `worklog-digest` with `` !`...` `` injection, so the digest is already in front of Claude when the skill loads. If an admin has set `disableSkillShellExecution`, the skill falls back to running the command with the Bash tool.

1. Get the digest for the date.
2. Read `inbox/<date>.md` and `open-items.md`.
3. Draft `daily/<date>.md` in the sink, uncommitted, using the format below. One Done bullet per piece of work, not per commit or prompt.
4. Draft changes to `open-items.md`. New action items spotted in the digest ("need to ask Ravi about...") get added. Open items the day's work clearly completed get ticked. Claude doesn't invent plans. Plans only come from `/worklog:plan`.
5. Show the daily draft and the `open-items.md` diff in chat.
6. Wait. I either edit the files directly or ask for changes in chat ("drop the third bullet", "merge these two", "that item isn't done").
7. When I approve, commit `daily/<date>.md` and `open-items.md`, delete `inbox/<date>.md`, and push. Commit message: `daily: 2026-12-15`.

If I never approve, nothing gets committed. The next run for that date overwrites the draft. Running it again for a date that already has a committed log shows the existing log and asks before redrafting.

### Daily file format

```markdown
---
date: 2026-12-15
projects: [billing-api, infra]
---
## Done
### billing-api
- Added idempotency keys to the payment webhook handler (3 commits, branch feat/idempotency)
### infra
- Fixed flaky CI cache step

## Other work
- Interviewed backend candidate

## Challenges
- Webhook retries masked a race condition. Took half a day to reproduce.
```

Empty sections are left out. Challenges come from the digest (long debugging stretches, reverts, repeated failures) plus anything I add during review.

## `open-items.md`

One rolling checklist. Daily files record what happened. This file records what's still open.

```markdown
## Action items
- [ ] Reply to Ravi on the API contract (added 2026-12-15)
- [x] Send staging creds to QA (added 2026-12-12, done 2026-12-15)

## Planned
- [ ] Add retry logic to sync job (planned 2026-12-15, for 2026-W51)
- [ ] Migrate auth to new SDK (planned 2026-12-15, for 2026-W52)
```

Ticked items stay until the weekly report for their week is committed. After that, `/worklog:weekly-report` removes them. The committed weekly report and daily logs keep the history.

There are no item IDs. Claude matches work to items by meaning, and I confirm every tick during review.

## `/worklog:log <text>`

Appends a bullet to `inbox/<today>.md`, commits (`log: 2026-12-15`), pushes. No review step, since I typed it.

The skill has Claude run `worklog-sink log --sink ... --tz ... '<text>'` and report the result. All the file and git work happens in `worklog-sink`, which `/worklog:todo` and `/worklog:plan` reuse. It commits only the file it changed, so other staged changes in the sink stay out of the commit. It refuses a sink path that isn't the top folder of a git repo, so a wrong path inside some other repo can't commit there. It never waits on a git credential prompt. Exit codes: 0 pushed, 1 git refused the commit (file and index left as they were), 2 bad input, 3 committed but not pushed, 4 unexpected error. `WORKLOG_NOW` (ISO 8601 with an offset) overrides the clock for tests.

## `/worklog:todo <text>`

Adds `- [ ] <text> (added <today>)` under Action items in `open-items.md`. Commits and pushes.

## `/worklog:plan <text> [--next-week]`

Adds a planned item for the current ISO week, or the next one with `--next-week`. Commits and pushes.

## `/worklog:weekly-report [week]`

Week defaults to the current ISO week. A week is Monday to Friday.

1. Check for a daily file for each weekday up to today, or up to Friday for a past week. For each missing day, offer to run the daily log for it first, each with its own review. The report only uses reviewed daily logs. If I decline, the report notes which days are missing.
2. Read the week's daily files and `open-items.md`.
3. Draft `weekly/<week>.md` using the template below.
4. Same review loop as the daily log. When I approve, remove the ticked items for that week from `open-items.md`, commit both files (`weekly: 2026-W51`), and push.

### Weekly template

The section order follows the company template.

```markdown
---
week: 2026-W51
from: 2026-12-14
to: 2026-12-18
missing_days: []
---
## Summary
- Short bullets covering everything done this week, grouped by project.

## Action Items
- Unticked action items from open-items.md.

## Planned for Next Week
- Unticked plans for this week (carried over), marked as such.
- Plans for next week.

## Challenges
- Merged from the week's Challenges sections.

## Achievements
- 2 to 5 notable outcomes, written as impact. Claude picks them from the week's Done items. I edit during review.
```

Summary covers everything briefly. Achievements are the curated highlights, and they're the section that feeds the mid-year review.

## `/worklog:doctor`

Checks that the settings are filled in, the sink path is a git repo with a remote, the include globs match at least one directory, and `cleanupPeriodDays` is set above 30. Prints what's wrong and how to fix it. Writes nothing.

## Build order

The tickets live in `.scratch/worklog/issues/`. Each lists the tickets that block it.

1. Pick how to read sessions (needs my machine).
2. Plugin skeleton and `/worklog:log`.
3. `/worklog:todo` and `/worklog:plan`.
4. Digest: prompts and replies for one day.
5. `/worklog:daily-log` with Done and Other work.
6. Digest: files, branches, PR links, commits.
7. Daily log updates open items, plus Challenges.
8. `/worklog:weekly-report`.
9. `/worklog:doctor` and README.

After two weeks of real use, decide on storage, PowerPoint output, the mod button and the OKR work.
