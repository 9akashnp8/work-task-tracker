"""Behaviour of `worklog-sink log`, run as a real command against temp git repos."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SINK_CMD = REPO_ROOT / "plugins" / "worklog" / "bin" / "worklog-sink"

GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def git(cwd, *args):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**os.environ, **GIT_ENV},
        check=True,
        capture_output=True,
        text=True,
    ).stdout


NOW = "2026-12-15T10:00:00+00:00"
DAY = "2026-12-15"


class SinkLogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.remote = self.tmp / "remote.git"
        self.sink = self.tmp / "sink"
        git(self.tmp, "init", "--bare", "-b", "main", str(self.remote))
        git(self.tmp, "clone", str(self.remote), str(self.sink))
        git(self.sink, "commit", "--allow-empty", "-m", "init")
        git(self.sink, "push", "-u", "origin", "main")
        self.inbox = self.sink / "inbox" / f"{DAY}.md"

    def log(self, *args, now=NOW, tz="UTC", sink=None):
        return subprocess.run(
            [str(SINK_CMD), "log", "--sink", str(sink or self.sink), "--tz", tz, *args],
            env={**os.environ, **GIT_ENV, "WORKLOG_NOW": now},
            capture_output=True,
            text=True,
        )

    def remote_log(self):
        return git(self.remote, "log", "--format=%s", "main").splitlines()

    def test_first_entry_creates_inbox_file_commits_and_pushes(self):
        result = self.log("Interviewed backend candidate")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.inbox.read_text(), "- Interviewed backend candidate\n")
        self.assertEqual(self.remote_log()[0], f"log: {DAY}")

    def test_date_follows_timezone(self):
        # 20:00 UTC on the 15th is 01:30 on the 16th in India.
        result = self.log("Late call", now="2026-12-15T20:00:00+00:00", tz="Asia/Kolkata")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.sink / "inbox" / "2026-12-16.md").exists())
        self.assertEqual(self.remote_log()[0], "log: 2026-12-16")

    def test_second_entry_appends_to_same_file(self):
        self.log("First thing")
        self.log("Second thing")

        self.assertEqual(self.inbox.read_text(), "- First thing\n- Second thing\n")
        self.assertEqual(self.remote_log()[:2], [f"log: {DAY}", f"log: {DAY}"])

    def test_appends_cleanly_to_file_edited_by_hand_without_trailing_newline(self):
        self.inbox.parent.mkdir()
        self.inbox.write_text("- Typed by hand")

        self.log("From the command")

        self.assertEqual(self.inbox.read_text(), "- Typed by hand\n- From the command\n")

    def test_multiline_text_becomes_one_bullet(self):
        self.log("Reviewed PR\n  for the billing team")

        self.assertEqual(self.inbox.read_text(), "- Reviewed PR for the billing team\n")

    def test_other_staged_changes_are_not_swept_into_the_commit(self):
        (self.sink / "notes.md").write_text("unrelated\n")
        git(self.sink, "add", "notes.md")

        self.log("Something")

        committed = git(self.sink, "show", "--name-only", "--format=", "HEAD").split()
        self.assertEqual(committed, [f"inbox/{DAY}.md"])

    def test_success_output_names_the_file_and_says_pushed(self):
        result = self.log("Something")

        self.assertIn(f"inbox/{DAY}.md", result.stdout)
        self.assertIn("pushed", result.stdout)

    def test_push_failure_keeps_local_commit_and_says_so(self):
        git(self.sink, "remote", "set-url", "origin", str(self.tmp / "missing.git"))

        result = self.log("Offline work")

        self.assertEqual(result.returncode, 3)
        self.assertEqual(git(self.sink, "log", "-1", "--format=%s"), f"log: {DAY}\n")
        self.assertIn("not pushed", result.stdout)

    def test_branch_without_upstream_is_pushed_to_origin(self):
        git(self.sink, "checkout", "-b", "fresh")

        result = self.log("On a new branch")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(git(self.remote, "log", "-1", "--format=%s", "fresh"), f"log: {DAY}\n")

    def test_sink_that_is_not_a_git_repo_is_refused_and_nothing_written(self):
        plain = self.tmp / "plain"
        plain.mkdir()

        result = self.log("Something", sink=plain)

        self.assertEqual(result.returncode, 2)
        self.assertIn("not a git repo", result.stderr)
        self.assertFalse((plain / "inbox").exists())

    def test_refused_commit_leaves_inbox_as_it_was(self):
        self.log("Already there")
        hook = self.sink / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)

        result = self.log("Should not stick")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.inbox.read_text(), "- Already there\n")
        self.assertEqual(git(self.sink, "status", "--porcelain"), "")

    def test_subfolder_of_another_repo_is_refused_as_sink(self):
        sub = self.sink / "not-the-sink"
        sub.mkdir()

        result = self.log("Something", sink=sub)

        self.assertEqual(result.returncode, 2)
        self.assertIn("not the top of a git repo", result.stderr)
        self.assertFalse((sub / "inbox").exists())

    def test_text_that_looks_like_an_option_is_logged_after_double_dash(self):
        result = self.log("--", "-h is what I typed")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.inbox.read_text(), "- -h is what I typed\n")

    def test_refused_commit_keeps_hand_edits_staged(self):
        self.log("Already there")
        self.inbox.write_text("- Already there\n- Typed by hand\n")
        git(self.sink, "add", str(self.inbox))
        hook = self.sink / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)

        self.log("Should not stick")

        self.assertEqual(self.inbox.read_text(), "- Already there\n- Typed by hand\n")
        self.assertEqual(git(self.sink, "status", "--porcelain"), f"M  inbox/{DAY}.md\n")

    def test_clock_override_without_offset_is_refused(self):
        result = self.log("Something", now="2026-12-15T10:00:00")

        self.assertEqual(result.returncode, 2)
        self.assertIn("WORKLOG_NOW", result.stderr)

    def test_unexpected_failure_gets_its_own_exit_code(self):
        self.inbox.parent.mkdir()
        self.inbox.mkdir()  # a directory where the file should be

        result = self.log("Something")

        self.assertEqual(result.returncode, 4)
        self.assertNotIn("Traceback", result.stderr)

    def test_empty_text_is_refused(self):
        result = self.log("   ")

        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.sink / "inbox").exists())

    def test_unknown_timezone_is_refused(self):
        result = self.log("Something", tz="Mars/Olympus")

        self.assertEqual(result.returncode, 2)
        self.assertIn("Mars/Olympus", result.stderr)


if __name__ == "__main__":
    unittest.main()
