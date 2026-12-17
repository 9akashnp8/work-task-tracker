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
    worklog-daily           # Python 3: context for /worklog:daily-log, and its commit
  lib/worklog/              # Python modules behind the commands
tests/                      # python3 -m unittest discover -s tests
  fixtures/                 # trimmed real sessions
docs/
  spec.md
```

The plugin lives in a subfolder because every marketplace example in the docs does it that way. A plugin at the marketplace root (`"source": "./"`) isn't confirmed to work.

Every skill sets `disable-model-invocation: true`. They all write to git, so only I should trigger them.

Skills are the current way to add commands. The docs say "Custom commands have been merged into skills", and `commands/` survives only for older plugins.

`worklog-sink`, `worklog-digest` and `worklog-daily` live in `bin/` because Claude Code puts that folder on the Bash tool's `PATH`. It's on the `PATH` of `` !`...` `` injected commands too (checked with Claude Code 2.1.351). `${CLAUDE_PLUGIN_ROOT}` is not set inside Bash commands Claude runs, so a script path built from it would break.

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

Skills pass these values to the `bin/` commands as command-line flags, using `${user_config.KEY}` substitution in the skill text. Claude Code substitutes non-sensitive values in skill content, and none of these are sensitive.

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
worklog-digest --include GLOBS --sink PATH [--emails EMAILS] [--date 2026-12-15] [--tz TZ] [--aliases ALIASES] [--projects-dir DIR]
```

`--date` defaults to today in `--tz`. `--projects-dir` defaults to `$CLAUDE_CONFIG_DIR/projects`, else `~/.claude/projects`. `--emails` takes my git author emails, comma-separated; without it no commits are listed.

It prints a Markdown digest to stdout, one section per project and one bullet per turn (a prompt and Claude's final reply to it). It prints nothing, and exits 0, when there's no work that day. Exit 2 means bad input, including a projects folder that doesn't exist; 4 means an unexpected error. Output is always UTF-8, whatever the console's code page.

```markdown
# Work digest for 2026-12-16 (UTC)

## demo-api

Branches: feat/greeting
Commits:
- 10:12 Add greet helper (a1b2c3d, feat/greeting)
Files: greet.py

- 00:00, continuing a prompt from 2026-12-15, on feat/greeting
  - Prompt: Create greet.py with a function greet(name) ...
  - Reply: I created `greet.py` ...
- 10:09, on feat/greeting
  - Prompt: ...
  - Reply: ...
  - Links: https://github.com/acme/demo-api/pull/12
```

How turns are built:

- A turn is a prompt plus everything Claude did until my next prompt in the same session. Agent notifications aren't prompts, so replies Claude gives after a background agent finishes belong to the turn that started it.
- A prompt that is only a pasted image reads as "(image)" and starts its own turn.
- A turn appears under every project its lines touched, each line going by its own `cwd`. A worktree counts as its main repo. A folder that no longer exists (a removed worktree, a deleted subfolder) is looked up from its nearest existing parent folder. The project name is the repo folder's name, unless `--aliases` renames it. Two projects with the same folder name get their parent folder added (`client-a/api`, `client-b/api`).
- The reply is the turn's final reply: the last text Claude wrote before my next prompt, whichever project it was written in. Every project the turn touched shows that same reply.
- Lines in folders outside `--include`, or inside `--sink`, don't count.
- Turns started by a `/worklog:` command, and slash commands Claude never answered (`/clear`, `/autocompact`), are left out. After `/worklog:daily-log` or `/worklog:weekly-report`, the rest of that session is me reviewing the draft, so it's left out too. Go back to work in a new session (or after `/clear`).
- A turn shows on every day it has lines. If the final reply came on a later day, the earlier day says "Reply: (continues on <date>)". On a later day the bullet is marked "continuing a prompt from <date>"; if the final reply came on an earlier day, it says "Reply: (given on <date>)".
- Prompts are cut to about 500 characters and replies to about 800, ending in " …". The cut is at a word when one ends near the limit, otherwise mid-word.
- `--include` globs work like `fnmatch`: `*` also crosses folders, and `dir/**` matches `dir` too. Windows paths (`C:\...`) are compared without regard to case or slash direction, in globs, `--sink`, `--aliases` and project names alike.
- `--aliases` pairs are split at `;`, and each pair at its last `=`, so a path may contain `=` but not `;`.
- `Branches:` lists the branches seen that day. A detached HEAD isn't a branch and is left out.
- Git is asked about each distinct folder once (`git rev-parse`, 10-second limit), and `git log` runs once per project (30-second limit). Without git, or for a folder git can't read, the folder's own name is the project name.
- A turn's heading names the branches its lines were on that day: `- 10:09, on feat/greeting`.

Known limits:

- A removed worktree that lived outside its repo (say `~/work/api-feature`) can't be traced back to the repo, so it shows under its own folder name.
- A deleted folder is looked up from its nearest existing parent. If that parent is inside some other repo (a dotfiles repo in `~`, say), the work lands under that repo.

Modules: `sessions.py` reads transcripts into records, `digest.py` builds turns and prints them, `repo.py` asks git which repo a folder is in and for my commits, `clock.py` holds dates and timezones, `errors.py` the exit codes.

### Reading sessions: the raw transcript files

Decided in ticket 01 by checking both options against real sessions written by Claude Code 2.1.347 and 2.1.348. The probe was then run on my Windows machine (474 sessions, Claude Code 2.1.270 to 2.1.330), and every field below holds there too.

The Agent SDK (`claude-agent-sdk` 0.2.195) lost on three counts:

- `get_session_messages()` returns each message as `{role, content}` only. No timestamp and no `cwd`, so a session can't be split at midnight or by project folder.
- It deliberately stops at compaction: messages before a `/compact` are dropped. A work log needs the whole day.
- It's a 301 MB install, because it bundles a copy of the CLI, and it pulls in `mcp`, `jsonschema` and `anyio`. The digest needs only the standard library.

It reads the same files directly, with no CLI process or network call, so it doesn't have data the files lack. One thing it does that we skip: it follows only the final branch of a conversation, dropping prompts that were edited or rewound. Rewound work may still have changed files, so the digest keeps it.

The docs warn the raw format "changes between versions". `scripts/probe_sessions.py` prints the shape of the transcripts on any machine (counts of line types, keys and block types, never content), so a new Claude Code version can be checked in a minute. Exactly one module reads the files and turns them into plain records (time, cwd, branch, role, text, files edited). The rest of the digest only sees those records, so a format change touches one file.

What the files look like (2.1.348):

- Sessions live at `~/.claude/projects/<encoded cwd>/<session-id>.jsonl`. Read only that level.
- Subagents get their own files at `<session-id>/subagents/agent-<id>.jsonl`, and workflow agents go deeper at `<session-id>/subagents/workflows/<run>/agent-<id>.jsonl`. Every line in them has `isSidechain: true`. Reading only the top level skips them. Skip any `isSidechain: true` line as well, in case that changes.
- Only lines with `type` `user` or `assistant` matter. There are about 30 other types (`attachment`, `system`, `api-request-blob`, `file-history-delta`, `custom-title` and more). Some of them repeat conversation content, `api-request-blob` especially, so reading them would double-count. Ignore every other type, including ones not seen yet.
- Every `user` and `assistant` line has `timestamp` (ISO 8601 UTC, ending in `Z`), `cwd`, `gitBranch`, `sessionId` and `uuid`. A line whose timestamp has no offset, or whose `cwd` or `sessionId` isn't a string, is skipped. A `uuid` already read is skipped, in case a resumed or forked session copies earlier lines into its own file. `gitBranch` is `HEAD` on a detached HEAD; the reader turns that into no branch.
- `cwd` can change inside one session, when Claude `cd`s somewhere or moves into a worktree. On my machine 279 of 474 sessions have more than one `cwd`. Assign each line to a project by its own `cwd`, mapped to that folder's git repo. A worktree belongs to its main repo, so use `git rev-parse --git-common-dir`, not `--show-toplevel`.
- 94 of 474 sessions on my machine span more than one UTC date, so splitting by line timestamp matters.
- One assistant reply is split over several lines (one per content block) that share `message.id`. Block types: `text`, `tool_use`, `thinking`.
- User `message.content` is a string or a list of `text`, `tool_result` and `image` blocks. A line holding only `tool_result` blocks isn't a prompt. A prompt with a pasted image keeps its `text` blocks; a prompt with only an image has no text and reads as "(image)".
- Assistant lines with `isApiErrorMessage: true` are API errors, not replies.
- Lines with `isMeta: true` aren't prompts. They hold skill bodies ("Base directory for this skill: ..."), hook output and messages from other agents. Skip them, and skip `isCompactSummary: true` lines, which repeat earlier work.
- Some non-meta user text isn't a prompt either: text starting with `<task-notification>`, `<local-command-stdout>`, `<local-command-caveat>` or `[Request interrupted`. `<system-reminder>...</system-reminder>` blocks can be appended to a real prompt, so strip them instead of dropping the line.
- A slash command looks like `<command-message>worklog:log</command-message>\n<command-name>/worklog:log</command-name>\n<command-args>...</command-args>`. Read it as the prompt `/worklog:log ...`. A built-in command with no Claude turn, such as `/autocompact`, has a `<command-name>` and nothing after it.
- `Edit` and `Write` tool calls have `input.file_path`. A handful of old `Write` calls use `path` instead, so accept both. On Windows some file changes go through the `PowerShell` tool, and those won't show up as edited files.
- One machine can hold hundreds of sessions and hundreds of thousands of lines. A file last modified before the requested day can't contain that day's lines, so skip it without opening it.

Test data lives in `tests/fixtures/projects/`, laid out like the real folder. See `tests/fixtures/README.md`.

### What goes in the digest

For each project, for the given date:

- My prompts, truncated to about 500 characters. Tool results are not prompts.
- Claude's final reply per turn, meaning the last assistant text before the next prompt, truncated to about 800 characters.
- Files edited by the `Edit`, `MultiEdit`, `Write` and `NotebookEdit` tools, relative to the repo root and deduplicated. A file edited in a worktree is relative to that worktree, even after a worktree under `.claude/worktrees/` is removed. Paths are matched by the cwd's own spelling, so a folder reached through a symlink, or a Windows short name, still works. Files outside the project (`/etc/hosts`, a plan in `~/.claude`) are left out, and the list stops at 20 with "and N more". Files changed through Bash (`sed`, a script) aren't listed; commits cover them.
- Branch names seen that day.
- PR, merge request and issue URLs (GitHub, Gitea, GitLab, Bitbucket, Jira, Linear) that appear in replies, or in my prompts, since a PR I paste for review is work too. They go on the turn they appear in, as `  - Links:`, once each. A URL counts only when its path has the shape of a PR or issue (`owner/repo/pull/12`, `group/project/-/merge_requests/7`, `browse/PROJ-9`), so `localhost:3000/api/issues/5` or `/blob/main/docs/issues/12` doesn't. Links Claude only cited, like an upstream bug, still appear; the daily-log skill leaves them out of the log.
- Commits by my author emails in that repo that day, from `git log --branches --remotes HEAD --no-merges`, each as `HH:MM subject (hash, branch)`. This picks up commits I made by hand too, on any branch. Stash and notes refs aren't read. A commit amended or rebased after a push leaves an old copy on the remote branch with the same author date and subject, and counts once. Emails match without regard to case, and the day is judged by the author date in `--tz`. A commit git can't date (a broken timezone) is skipped. A project that isn't a git repo, whose folder is gone, or where git fails or times out gets a `Commits: skipped, <why>` note instead.

A project's header lines come in this order: `Branches:`, `Commits:`, `Files:`. Each is left out when empty.

The digest skips:

- sessions whose `cwd` is inside the sink repo
- sessions, or turns, that only ran a `/worklog:` command
- subagent messages, since the parent session already covers that work
- tool output, file contents, thinking

Known gaps:

- Git commits get collected only for repos that had a Claude session that day. A day of hand-only commits in a repo with no session won't appear. Fine for v1.
- `git log --since` stops at the first commit dated before the cutoff, assuming history is in date order. The cutoff is a day before the day being logged, which covers small clock skew, but a commit whose committer date is badly wrong can still hide my commits made just before it. Reading the whole history instead is slow on big repos.

## `/worklog:daily-log [date]`

Date defaults to today. The skill injects `worklog-daily context` with `` !`...` ``, so today's digest and inbox are already in front of Claude when the skill loads. If an admin has set `disableSkillShellExecution`, the injection reads `[shell command execution disabled by policy]` and the skill runs the same command with the Bash tool.

1. Get the context for the date: `Date`, `Today`, a `Status`, the inbox and the digest.
2. Read `open-items.md` (ticket 07).
3. Draft `daily/<date>.md` in the sink, uncommitted, using the format below. One Done bullet per piece of work, not per commit or prompt.
4. Draft changes to `open-items.md`. New action items spotted in the digest ("need to ask Ravi about...") get added. Open items the day's work clearly completed get ticked. Claude doesn't invent plans. Plans only come from `/worklog:plan`.
5. Show the daily draft and the `open-items.md` diff in chat.
6. Wait. I either edit the files directly or ask for changes in chat ("drop the third bullet", "merge these two", "that item isn't done").
7. When I approve, commit `daily/<date>.md` and `open-items.md`, delete `inbox/<date>.md`, and push. Commit message: `daily: 2026-12-15`.

If I never approve, nothing gets committed. The next run for that date overwrites the draft. Running it again for a date that already has a committed log shows the existing log and asks before redrafting. A redraft keeps the old log's Other work, since that day's inbox file is gone, and Done bullets the digest doesn't show. The same run offers to push a log that was committed but not pushed, and to add inbox entries logged after the day's log was committed. If an uncommitted draft from an earlier run exists, it's shown, and Claude asks whether to keep reviewing it or redraft.

### `worklog-daily`

```
worklog-daily context --sink PATH --include GLOBS [--emails EMAILS] [--tz TZ] [--aliases ALIASES] [--date D] [--projects-dir DIR]
worklog-daily commit --sink PATH --date D
```

`context` prints `Date:`, `Today:`, `Status:` and `Daily file:` lines, then the committed log (if any), the inbox and the digest. It always exits 0, because a non-zero exit from an injected command stops the skill and shows only the command's stderr. Statuses:

- `ready`: there's work or an inbox entry to log.
- `nothing-to-log`: no work and an empty inbox. No file gets written.
- `already-logged`: HEAD has `daily/<date>.md`.
- `not-configured`: a setting is still a `${user_config...}` placeholder. The unset settings are listed.
- `error`: bad date or timezone, a sink that isn't a git repo, and so on. The error follows.

`Uncommitted draft: yes` appears when the daily file exists but differs from HEAD's. `Unpushed commits: yes` appears when the branch has commits its upstream lacks, or has never been pushed.

`commit` checks that the daily file exists and that its front matter has the right `date:` (quoted or not). It commits only that file and the deletion of `inbox/<date>.md` (`git commit --only`), so anything else in the sink stays out. An inbox file that was never committed is deleted once the log is. A refused commit puts the inbox file back and leaves the draft. If the daily file is the same as HEAD's:

- and an inbox file exists, its entries aren't in the log, so it refuses (exit 2) rather than delete them.
- otherwise it commits nothing and just pushes, so a rerun after a failed push sends the commit.

Exit codes are the shared ones (0, 1, 2, 3, 4). Git output is read as UTF-8 whatever the locale, since a committed log can hold any text.

How the skill is wired, and why (checked with Claude Code 2.1.351):

- Injected commands go through the same permission check as Bash, so `allowed-tools: Bash(worklog-daily *)` lets the injection run. An injected command containing a shell variable such as `$1` fails that check.
- `${user_config.KEY}` is substituted in injected commands but not in frontmatter, so `allowed-tools` can't name the sink path. The first write of the draft asks for permission. To skip that prompt, add `Edit(//absolute/path/to/sink/daily/**)` to `permissions.allow` in `~/.claude/settings.json`. The permissions docs (code.claude.com/docs/en/permissions) say `Write(path)` rules don't match, and to write an `Edit` rule instead.
- `$ARGUMENTS` is inserted as typed, without shell quoting. So the injected command never contains it: it always gathers today's context. For another day, Claude turns what I typed into YYYY-MM-DD and runs `worklog-daily context --date` with the Bash tool. Settings go in single quotes, so a path containing `'` would break the command.
- A skill's `allowed-tools` grant ends with the turn that ran it. The commit happens in a later turn, after I approve, so it asks for permission once more.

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

Adds `- [ ] <text> (added <today>)` under Action items in `open-items.md`. Commits (`todo: 2026-12-15`) and pushes.

## `/worklog:plan <text> [--next-week]`

Adds `- [ ] <text> (planned <today>, for <ISO week>)` under Planned, for the current ISO week or the next one with `--next-week`. Commits (`plan: 2026-12-15`, dated like every other commit except the weekly report) and pushes. Weeks are ISO weeks with the ISO year, so 2026-12-31 is in 2026-W53 and the week after is 2027-W01.

Both run `worklog-sink todo` or `worklog-sink plan`, with the same exit codes as `log`. The file format lives in one module, `lib/worklog/open_items.py`, which the daily log and weekly report will extend to tick and clear items. Since I edit the file by hand, the rules for adding an item are forgiving:

- The first use creates `open-items.md` with both headings.
- A new item goes right after the last list item under its heading, including any indented continuation lines, or right below the heading if there are none yet. `-`, `*`, `+` and numbered lists all count. Notes I keep in the file stay where they are.
- A section runs until the next `#` or `##` heading. `###` subheadings stay inside it.
- Headings match regardless of case, a leading BOM or closing `#`s. Headings inside code fences don't count.
- A missing Action items heading is added just before Planned. A missing Planned heading is added at the end.
- A file with CRLF line endings keeps them, so a new item shows up in git as one added line.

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
10. Run on Windows.

After two weeks of real use, decide on storage, PowerPoint output, the mod button and the OKR work.
