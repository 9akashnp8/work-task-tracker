# 06: Digest: files, branches, PR links, commits

**What to build:** The digest gains, per project: files edited (relative to the repo root, deduplicated), branch names seen that day, PR or issue URLs from replies, and my git commits that day by any of my author emails. Daily drafts start citing these ("3 commits, branch feat/x").

**Blocked by:** 04

**Status:** done

- [x] Files come from the Edit, MultiEdit, Write and NotebookEdit tool calls, via the session-reading module
- [x] Commits come from `git log` for each project repo, filtered by author email and the day's start and end in the configured timezone. Commits I made by hand show up
- [x] A repo that no longer exists, or isn't a git repo, is skipped with a note, not a crash
- [x] Unit tests cover the new sections. The git part is tested against a temporary repo

## Notes from building it

- Tested at the command seam, with real temp git repos: files (worktree, outside the project, cut at 20), links (GitHub, GitLab, from prompts and replies, once each), commits (other authors, other days, other branches, case of the email, timezone), and the "not a git repo" and "folder gone" notes.
- The git questions moved to `worklog/repo.py`. One `git rev-parse` per folder returns the main repo, whether the folder is in a work tree, and its prefix within the checkout.
- Links come from prompts as well as replies, which goes beyond "PR or issue URLs from replies": a PR I paste in for review is work. They sit on each turn, not on the project, so the skill knows which work a link belongs to. Noted in the spec.
- `worklog-daily context` takes `--emails`, and `/worklog:daily-log` passes `git_author_emails`. The skill folds commits into bullets as "(3 commits, branch feat/x)" and ends a bullet with its PR link.
- `git log --since` assumes dates are in order; a skewed commit date can hide earlier commits. Listed as a known gap.
- Code review (spec and standards) found and fixed:
  - `git log --all` listed stash and notes commits as mine. It now reads `--branches --remotes HEAD`.
  - A commit amended or rebased after a push was listed twice, because the old copy is still on the remote branch. Commits now count once per author date and subject.
  - One commit with a broken timezone crashed the whole digest, and a `\x1f` in a subject dropped the commit. Both are handled.
  - Files were dropped when the cwd was reached through a symlink (all of `/tmp` on macOS) or a Windows short name. The checkout top is now taken from the cwd's own spelling. `..` in paths is resolved.
  - A removed `.claude/worktrees/<name>` worktree gave paths starting `.claude/worktrees/<name>/`. Now they're relative to the worktree.
  - A cwd inside `.git` stopped counting as its repo. Fixed.
  - The link pattern took any `/issues/N` path, like a local API route or a docs folder. Now only PR and issue URL shapes count.
  - Nothing said which branch a commit or turn was on, so "(3 commits, branch feat/x)" was a guess. Commits now show their branch, and turn headings say `, on <branch>`.
  - The skill turned each unmatched hand commit into its own bullet. It now groups them by piece of work, and only links a PR or issue the work was on.
  - A git timeout or refusal was reported as "not a git repo". The note now gives git's reason.
  - Refactors: `Options` replaces `build_digest`'s seven parameters, `Project`/`Place` replace five parallel dicts, `--emails` moved into the shared flags, and `Day.clock` formats times for turns and commits alike.
