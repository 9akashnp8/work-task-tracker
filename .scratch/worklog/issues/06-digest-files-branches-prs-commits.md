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
- The git questions moved to `worklog/repo.py`. One `git rev-parse` per folder now returns the main repo and the worktree's own top folder.
- Links come from prompts as well as replies, which goes beyond "PR or issue URLs from replies": a PR I paste in for review is work. Noted in the spec.
- `worklog-daily context` takes `--emails`, and `/worklog:daily-log` passes `git_author_emails`. The skill folds commits into bullets as "(3 commits, branch feat/x)" and ends a bullet with its PR link.
- `git log --since` assumes dates are in order; a skewed commit date can hide earlier commits. Listed as a known gap.
