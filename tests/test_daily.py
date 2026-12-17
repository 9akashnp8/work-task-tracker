"""Behaviour of `worklog-daily`, run as a real command against temp git repos."""

import os
import subprocess

from sink_case import GIT_ENV, REPO_ROOT, SinkRepoCase, git

DAILY_CMD = REPO_ROOT / "plugins" / "worklog" / "bin" / "worklog-daily"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "projects"
WORK_DAY = "2026-12-16"  # the fixtures have work on this day
NOW = "2026-12-17T10:00:00+00:00"

DRAFT = f"""---
date: {WORK_DAY}
projects: [demo-api]
---
## Done
### demo-api
- Added a greet() helper

## Other work
- Interviewed backend candidate
"""


class DailyCase(SinkRepoCase):
    def daily(self, command, *args, sink=None, now=NOW, env=None):
        return subprocess.run(
            [str(DAILY_CMD), command, "--sink", str(sink or self.sink), *args],
            env={**os.environ, **GIT_ENV, "WORKLOG_NOW": now, **(env or {})},
            capture_output=True,
            text=True,
        )

    def context(self, *args, include="/home/dev/work/**", sink=None, now=NOW, env=None):
        return self.daily("context", "--include", include, "--tz", "UTC", "--aliases", "none",
                          "--projects-dir", str(FIXTURES), *args, sink=sink, now=now, env=env)

    def commit_file(self, rel_path, text, message="setup", push=True):
        path = self.sink / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
        git(self.sink, "add", rel_path)
        git(self.sink, "commit", "-m", message)
        if push:
            git(self.sink, "push")


class DailyContextTest(DailyCase):
    def test_a_day_with_work_and_inbox_is_ready_with_both_shown(self):
        self.commit_file(f"inbox/{WORK_DAY}.md", "- Interviewed backend candidate\n")

        result = self.context("--date", WORK_DAY)

        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn(f"Date: {WORK_DAY}\n", out)
        self.assertIn("Today: 2026-12-17\n", out)
        self.assertIn("Status: ready\n", out)
        self.assertIn(f"Daily file: {self.sink / 'daily' / (WORK_DAY + '.md')}\n", out)
        self.assertIn("- Interviewed backend candidate\n", out)
        self.assertIn(f"# Work digest for {WORK_DAY} (UTC)\n", out)
        self.assertIn("## demo-api\n", out)

    def test_my_emails_reach_the_digest(self):
        result = self.context("--date", WORK_DAY, "--emails", "me@example.com")

        # The fixtures' folders don't exist here, so the digest says why it has no commits.
        self.assertIn("Commits: skipped, the folder no longer exists\n", result.stdout)

    def test_date_defaults_to_today(self):
        result = self.context(now="2026-12-16T12:00:00+00:00")

        self.assertIn(f"Date: {WORK_DAY}\n", result.stdout)
        self.assertIn("Status: ready\n", result.stdout)

    def test_inbox_alone_is_enough_to_log(self):
        self.commit_file("inbox/2026-12-10.md", "- Planning meeting\n")

        result = self.context("--date", "2026-12-10")

        self.assertIn("Status: ready\n", result.stdout)
        self.assertIn("- Planning meeting\n", result.stdout)
        self.assertIn("(no Claude Code work that day)", result.stdout)

    def test_no_work_and_no_inbox_is_nothing_to_log(self):
        result = self.context("--date", "2026-12-10")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Status: nothing-to-log\n", result.stdout)

    def test_a_committed_log_is_shown_instead_of_redrafting(self):
        self.commit_file(f"daily/{WORK_DAY}.md", DRAFT)

        result = self.context("--date", WORK_DAY)

        self.assertIn("Status: already-logged\n", result.stdout)
        self.assertIn("- Added a greet() helper\n", result.stdout)
        self.assertIn("## demo-api\n", result.stdout)  # the digest too, in case I want to redraft

    def test_an_uncommitted_draft_is_mentioned(self):
        (self.sink / "daily").mkdir()
        (self.sink / "daily" / f"{WORK_DAY}.md").write_text(DRAFT)

        result = self.context("--date", WORK_DAY)

        self.assertIn("Status: ready\n", result.stdout)
        self.assertIn("Uncommitted draft: yes\n", result.stdout)

    def test_a_committed_log_with_crlf_endings_is_not_a_draft(self):
        self.commit_file(f"daily/{WORK_DAY}.md", DRAFT.replace("\n", "\r\n").encode())

        result = self.context("--date", WORK_DAY)

        self.assertIn("Status: already-logged\n", result.stdout)
        self.assertNotIn("Uncommitted draft", result.stdout)

    def test_a_commit_that_was_not_pushed_is_flagged(self):
        self.commit_file(f"daily/{WORK_DAY}.md", DRAFT, push=False)

        before = self.context("--date", WORK_DAY)
        git(self.sink, "push")
        after = self.context("--date", WORK_DAY)

        self.assertIn("Unpushed commits: yes\n", before.stdout)
        self.assertNotIn("Unpushed", after.stdout)

    def test_the_committed_log_reads_as_utf8_whatever_the_locale(self):
        self.commit_file(f"daily/{WORK_DAY}.md", DRAFT + "- Reviewed Ānanya’s PR — merged\n")

        result = self.context("--date", WORK_DAY,
                              env={"LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"})

        self.assertIn("Status: already-logged\n", result.stdout)
        self.assertIn("Ānanya’s PR — merged", result.stdout)
        self.assertNotIn("Uncommitted draft", result.stdout)

    def test_unset_settings_say_not_configured_and_still_exit_0(self):
        result = self.context("--emails", "${user_config.git_author_emails}",
                              include="${user_config.include}", sink="${user_config.sink_path}")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Status: not-configured\n", result.stdout)
        self.assertIn("sink_path", result.stdout)
        self.assertIn("include", result.stdout)
        self.assertIn("git_author_emails", result.stdout)

    def test_problems_are_reported_as_an_error_status_and_exit_0(self):
        for args, sink, expected in (
            (("--date", "16-12-2026"), None, "YYYY-MM-DD"),
            (("--date", "20261216"), None, "YYYY-MM-DD"),
            ((), self.tmp / "not-a-repo", "not a git repo"),
            (("--tz", "Mars/Olympus"), None, "unknown timezone"),
        ):
            with self.subTest(expected=expected):
                result = self.context(*args, sink=sink)

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Status: error\n", result.stdout)
                self.assertIn(expected, result.stdout)


class DailyCommitTest(DailyCase):
    def write_draft(self, text=DRAFT, day=WORK_DAY):
        path = self.sink / "daily" / f"{day}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        return path

    def commit(self, day=WORK_DAY):
        return self.daily("commit", "--date", day)

    def test_commits_the_log_and_removes_the_inbox_in_one_pushed_commit(self):
        self.commit_file(f"inbox/{WORK_DAY}.md", "- Interviewed backend candidate\n")
        self.write_draft()

        result = self.commit()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.remote_log()[0], f"daily: {WORK_DAY}")
        files = git(self.remote, "show", "--name-status", "--format=", "main").split("\n")
        self.assertIn(f"A\tdaily/{WORK_DAY}.md", files)
        self.assertIn(f"D\tinbox/{WORK_DAY}.md", files)
        self.assertFalse((self.sink / "inbox" / f"{WORK_DAY}.md").exists())
        self.assertEqual(git(self.sink, "status", "--porcelain"), "")

    def test_without_an_inbox_only_the_log_is_committed(self):
        self.write_draft()

        result = self.commit()

        self.assertEqual(result.returncode, 0, result.stderr)
        files = git(self.remote, "show", "--name-only", "--format=", "main").split()
        self.assertEqual(files, [f"daily/{WORK_DAY}.md"])

    def test_other_changes_in_the_sink_stay_out_of_the_commit(self):
        self.commit_file("notes.md", "old\n")
        (self.sink / "notes.md").write_text("staged\n")
        git(self.sink, "add", "notes.md")
        (self.sink / "scratch.md").write_text("untracked\n")
        self.write_draft()

        self.commit()

        files = git(self.remote, "show", "--name-only", "--format=", "main").split()
        self.assertEqual(files, [f"daily/{WORK_DAY}.md"])
        self.assertEqual(git(self.sink, "diff", "--cached", "--name-only").split(), ["notes.md"])

    def test_a_missing_or_mismatched_log_is_refused(self):
        self.commit_file(f"inbox/{WORK_DAY}.md", "- Kept\n")
        missing = self.commit()
        self.write_draft(DRAFT.replace(f"date: {WORK_DAY}", "date: 2026-12-01"))
        mismatched = self.commit()

        self.assertEqual((missing.returncode, mismatched.returncode), (2, 2))
        self.assertIn("no daily log", missing.stderr)
        self.assertIn("date: 2026-12-01", mismatched.stderr)
        self.assertEqual(self.remote_log()[0], "setup")
        self.assertTrue((self.sink / "inbox" / f"{WORK_DAY}.md").exists())

    def test_inbox_entries_added_after_the_log_was_committed_are_not_deleted(self):
        self.commit_file(f"daily/{WORK_DAY}.md", DRAFT)
        self.commit_file(f"inbox/{WORK_DAY}.md", "- Late call with Ravi\n")

        result = self.commit()

        self.assertEqual(result.returncode, 2)
        self.assertIn(f"inbox/{WORK_DAY}.md", result.stderr)
        self.assertEqual(self.remote_log()[0], "setup")
        self.assertTrue((self.sink / "inbox" / f"{WORK_DAY}.md").exists())

    def test_a_draft_hidden_from_git_status_is_still_committed(self):
        git(self.sink, "config", "status.showUntrackedFiles", "no")
        self.write_draft()

        result = self.commit()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.remote_log()[0], f"daily: {WORK_DAY}")

    def test_an_inbox_removed_with_git_rm_is_removed_in_the_commit(self):
        self.commit_file(f"inbox/{WORK_DAY}.md", "- Kept\n")
        git(self.sink, "rm", "-q", f"inbox/{WORK_DAY}.md")
        self.write_draft()

        result = self.commit()

        self.assertEqual(result.returncode, 0, result.stderr)
        files = git(self.remote, "ls-tree", "-r", "--name-only", "main").split()
        self.assertNotIn(f"inbox/{WORK_DAY}.md", files)
        self.assertEqual(git(self.sink, "status", "--porcelain"), "")

    def test_an_inbox_file_never_committed_is_removed_once_the_log_is(self):
        (self.sink / "inbox").mkdir()
        (self.sink / "inbox" / f"{WORK_DAY}.md").write_text("- Hand-made entry\n")
        self.write_draft()

        result = self.commit()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.sink / "inbox" / f"{WORK_DAY}.md").exists())
        self.assertEqual(git(self.sink, "status", "--porcelain"), "")

    def test_front_matter_date_may_be_quoted_or_commented(self):
        for line in (f'date: "{WORK_DAY}"', f"date: '{WORK_DAY}'  # backfilled"):
            with self.subTest(line=line):
                self.write_draft(DRAFT.replace(f"date: {WORK_DAY}", line))

                result = self.commit()

                self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_refused_commit_puts_the_inbox_back_and_keeps_the_draft(self):
        self.commit_file(f"inbox/{WORK_DAY}.md", "- Kept\n")
        draft = self.write_draft()
        hook = self.sink / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\necho no commits today >&2\nexit 1\n")
        hook.chmod(0o755)

        result = self.commit()

        self.assertEqual(result.returncode, 1)
        self.assertIn("no commits today", result.stderr)
        self.assertEqual((self.sink / "inbox" / f"{WORK_DAY}.md").read_text(), "- Kept\n")
        self.assertEqual(draft.read_text(), DRAFT)
        self.assertEqual(git(self.sink, "status", "--porcelain"), f"?? daily/\n")

    def test_a_failed_push_keeps_the_commit_and_a_rerun_pushes_it(self):
        self.write_draft()
        git(self.sink, "remote", "set-url", "origin", str(self.tmp / "gone.git"))

        failed = self.commit()
        git(self.sink, "remote", "set-url", "origin", str(self.remote))
        rerun = self.commit()

        self.assertEqual(failed.returncode, 3)
        self.assertEqual(git(self.sink, "log", "-1", "--format=%s"), f"daily: {WORK_DAY}\n")
        self.assertEqual(rerun.returncode, 0, rerun.stderr)
        self.assertIn("nothing new to commit", rerun.stdout)
        self.assertEqual(self.remote_log()[0], f"daily: {WORK_DAY}")

    def test_a_redrafted_log_replaces_the_committed_one(self):
        self.commit_file(f"daily/{WORK_DAY}.md", DRAFT)
        self.write_draft(DRAFT + "\n## Challenges\n- Flaky test\n")

        result = self.commit()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.remote_log()[0], f"daily: {WORK_DAY}")
        self.assertIn("Flaky test", git(self.remote, "show", f"main:daily/{WORK_DAY}.md"))
