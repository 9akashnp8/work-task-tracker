# 06: Digest: files, branches, PR links, commits

**What to build:** The digest gains, per project: files edited (relative to the repo root, deduplicated), branch names seen that day, PR or issue URLs from replies, and my git commits that day by any of my author emails. Daily drafts start citing these ("3 commits, branch feat/x").

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] Files come from the Edit, MultiEdit, Write and NotebookEdit tool calls, via the session-reading module
- [ ] Commits come from `git log` for each project repo, filtered by author email and the day's start and end in the configured timezone. Commits I made by hand show up
- [ ] A repo that no longer exists, or isn't a git repo, is skipped with a note, not a crash
- [ ] Unit tests cover the new sections. The git part is tested against a temporary repo
