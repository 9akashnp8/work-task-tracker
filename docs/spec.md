# Work log plugin: v1 spec

Status: agreed design, not built yet. Date: 2026-12-15.

## Why

Most of my work happens in Claude Code sessions. Every Friday I owe my manager a weekly report. Every month I fill in my OKRs, and once a year there's a mid-year review. Right now I rebuild all of that from memory.

This plugin reads my local Claude Code transcripts, drafts a daily log I review and commit, and builds the weekly report from those reviewed logs. The committed history is the raw material for OKRs and the mid-year review later.

## Scope

In v1:

- Daily log drafted from local Claude Code transcripts and git commits, reviewed before commit.
- Manual entries for non-code work (`/log`), action items (`/todo`) and plans (`/plan`).
- A rolling `open-items.md` that tracks action items and plans across days.
- Weekly report in Markdown, following the company template.

Not in v1:

- Cloud sessions (claude.ai/code). Their transcripts never reach the local disk. Nearly all my sessions are local.
- PowerPoint output. The report currently goes out as a .pptx, but Markdown is enough for the PoC.
- OKR mapping and mid-year review summaries.
- Linear, Jira or other ticketing sync.
- Starring notable items during daily review.
- A storage backend more secure than a private git repo. Markdown in git is for proving the idea. If it works, storage moves somewhere more locked down.

## Repositories and files

There are two repos and one config file, kept apart so the plugin can be shared without exposing any logs.

### Plugin repo (this repo, `work-task-tracker`)

```
.claude-plugin/
  plugin.json
  marketplace.json        # lets me install the plugin from this repo
commands/
  daily-log.md
  weekly-report.md
  log.md
  todo.md
  plan.md
scripts/
  digest.py               # transcript + git digest, stdlib only
tests/
  fixtures/               # sample .jsonl transcripts
  test_digest.py          # unittest, no third-party deps
docs/
  spec.md
```

Commands call the script through `${CLAUDE_PLUGIN_ROOT}/scripts/digest.py`. Plugin commands may show up namespaced (`/work-log:daily-log`). The short names in this spec assume no clash.

### Sink repo (separate, private, e.g. `work-log`)

```
daily/2026-12-15.md
weekly/2026-W51.md
inbox/2026-12-15.md       # /log entries waiting for the next /daily-log
open-items.md
```

Weeks use ISO week numbers. The plugin commits and pushes to this repo. If the push fails, the commit stays local and the command says so.

### Config: `~/.config/work-log/config.json`

```json
{
  "sink_path": "~/code/work-log",
  "include": ["~/work/**"],
  "git_author_emails": ["me@company.com"],
  "project_aliases": { "~/work/acme-bff": "Acme Checkout BFF" },
  "timezone": "local"
}
```

- `sink_path`: local clone of the sink repo.
- `include`: glob list of work directories. A session counts only if its `cwd` matches. Anything outside is ignored, so a forgotten personal repo fails safe.
- `git_author_emails`: used to filter `git log`.
- `project_aliases`: optional display names. The default project name is the git repo's folder name, or the `cwd` folder name outside git.
- `timezone`: `local` or an IANA name. A day is a calendar day in this timezone, so work after midnight belongs to the next date.

If the config file is missing, every command stops and prints a sample config.

### One-time setup

1. Create the private sink repo and clone it.
2. Write the config file.
3. Set `"cleanupPeriodDays": 365` in `~/.claude/settings.json`. Claude Code deletes transcripts after 30 days by default, which limits backfill.
4. Install the plugin from this repo's marketplace.

## Capture: the digest script

Nothing runs in the background. No hooks. `/daily-log` reads the transcripts at the moment you run it, which also makes backfill free for any day still on disk.

```
python3 scripts/digest.py --date 2026-12-15 [--config PATH]
```

It prints a Markdown digest to stdout, one section per project. Exit code 0 with an empty digest means no work was found for that day.

### Input

Transcripts live in `~/.claude/projects/<encoded-path>/<session-id>.jsonl`, one JSON object per line. The fields the script relies on:

- `timestamp` (ISO 8601, UTC), converted to the configured timezone to pick lines for the date. Sessions that cross midnight get split by line.
- `cwd`, used for the include filter and project grouping. The folder name under `projects/` encodes the path lossily, so the script reads `cwd` from the lines instead.
- `gitBranch`
- `type` (`user`, `assistant`, others ignored) and `message.content` (a string or a list of blocks).
- `isSidechain`. Subagent lines get skipped, since the parent session already covers that work.

The transcript format is undocumented and can change between Claude Code versions. The first build task is to check these fields against real transcripts on my machine and save trimmed copies as test fixtures. The parser should skip lines it can't read instead of crashing.

### What goes in the digest

For each project, for the given date:

- My prompts. These are `user` lines with text content. Lines that are only `tool_result` blocks are not prompts. Each prompt gets truncated to about 500 characters.
- Claude's final reply per turn, meaning the last assistant text block before the next prompt, truncated to about 800 characters.
- Files edited, taken from `tool_use` blocks named `Edit`, `MultiEdit`, `Write` and `NotebookEdit` (`input.file_path`), made relative to the repo root and deduplicated.
- Branch names seen that day.
- PR or issue URLs that appear in replies.
- Commits by my author emails in that repo that day: `git log --author=<email> --since=<day start> --until=<day end> --format=...`. This picks up commits I made by hand too.

The script skips:

- sessions whose `cwd` is inside `sink_path`
- sessions, or turns, that only ran `/daily-log`, `/weekly-report`, `/log`, `/todo` or `/plan`
- tool output, file contents, thinking blocks

Known gap: git commits get collected only for repos that had a Claude session that day. A day of hand-only commits in a repo with no session won't appear. Fine for v1.

## `/daily-log [date]`

Date defaults to today.

1. Run the digest script for the date.
2. Read `inbox/<date>.md` (from `/log`) and `open-items.md`.
3. Draft `daily/<date>.md` in the sink, uncommitted, using the format below. Claude writes the Done bullets from the digest, one bullet per piece of work, not per commit or prompt.
4. Draft changes to `open-items.md`. New action items Claude spotted in the digest ("need to ask Ravi about...") get added. Open items the day's work clearly completed get ticked. Claude does not invent plans. Plans only come from `/plan`.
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

Ticked items stay until the weekly report for their week is committed. After that, `/weekly-report` removes them. The committed weekly report and daily logs keep the history.

There are no item IDs. Claude matches work to items by meaning, and I confirm every tick during review.

## `/log <text>`

Appends a bullet to `inbox/<today>.md`, commits (`log: 2026-12-15`), pushes. No review step, since I typed it.

## `/todo <text>`

Adds `- [ ] <text> (added <today>)` under Action items in `open-items.md`. Commits and pushes.

## `/plan <text> [--next-week]`

Adds a planned item for the current ISO week, or the next one with `--next-week`. Commits and pushes.

## `/weekly-report [week]`

Week defaults to the current ISO week. A week is Monday to Friday.

1. Check for a daily file for each weekday up to today, or up to Friday for a past week. For each missing day, offer to run `/daily-log` for it first, each with its own review. The report only uses reviewed daily logs. If I decline, the report notes which days are missing.
2. Read the week's daily files and `open-items.md`.
3. Draft `weekly/<week>.md` using the template below.
4. Same review loop as `/daily-log`. When I approve, remove the ticked items for that week from `open-items.md`, commit both files (`weekly: 2026-W51`), and push.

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

## Build order

1. Check the transcript format on real data and save fixtures.
2. `digest.py` with unit tests against the fixtures.
3. Plugin manifest, marketplace entry, `/log`, `/todo`, `/plan`.
4. `/daily-log`.
5. `/weekly-report`.
6. Use it for two weeks, then decide on storage, PowerPoint output and the OKR work.
