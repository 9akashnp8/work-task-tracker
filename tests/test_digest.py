"""Behaviour of `worklog-digest`, run as a real command."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from sink_case import GIT_ENV, REPO_ROOT, git
from transcript import line

DIGEST_CMD = REPO_ROOT / "plugins" / "worklog" / "bin" / "worklog-digest"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "projects"

PROMPT = (
    "Create greet.py with a function greet(name) that returns 'Hello, ' + name. Then edit it so the greeting "
    "is 'Hi, ' instead. Finally use the Agent tool (general-purpose subagent) to read greet.py and report how "
    "many lines it has. Reply with a one-line summary of what you did."
)
REPLY = (
    "I created `greet.py` with `greet(name)` returning `'Hello, ' + name`, changed the greeting to `'Hi, '`, "
    "and a general-purpose subagent read the file and reported 2 lines."
)


def run_digest(*args, projects=FIXTURES, include="/home/dev/work/**", sink="/home/dev/work-log", tz="UTC"):
    return subprocess.run(
        [str(DIGEST_CMD), "--projects-dir", str(projects), "--include", include, "--sink", sink, "--tz", tz, *args],
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
    )


class FixtureDigestTest(unittest.TestCase):
    def test_day_after_midnight_shows_the_continued_turn_and_the_days_own_turn(self):
        result = run_digest("--date", "2026-12-16")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            "# Work digest for 2026-12-16 (UTC)\n"
            "\n"
            "## demo-api\n"
            "\n"
            "Branches: feat/greeting\n"
            "Files: greet.py\n"
            "\n"
            "- 00:00, continuing a prompt from 2026-12-15, on feat/greeting\n"
            f"  - Prompt: {PROMPT}\n"
            f"  - Reply: {REPLY}\n"
            "- 10:09, on feat/greeting\n"
            f"  - Prompt: {PROMPT}\n"
            f"  - Reply: {REPLY}\n",
        )

    def test_day_before_midnight_shows_the_prompt_and_points_to_the_next_day(self):
        result = run_digest("--date", "2026-12-15")

        self.assertEqual(
            result.stdout,
            "# Work digest for 2026-12-15 (UTC)\n"
            "\n"
            "## demo-api\n"
            "\n"
            "Branches: feat/greeting\n"
            "Files: greet.py\n"
            "\n"
            "- 23:59, on feat/greeting\n"
            f"  - Prompt: {PROMPT}\n"
            "  - Reply: (continues on 2026-12-16)\n",
        )

    def test_timezone_moves_both_turns_onto_the_local_day(self):
        result = run_digest("--date", "2026-12-16", tz="Asia/Kolkata")

        self.assertIn("- 05:29, on feat/greeting\n", result.stdout)
        self.assertIn("- 15:39, on feat/greeting\n", result.stdout)
        self.assertNotIn("continuing", result.stdout)

    def test_folders_outside_include_are_left_out(self):
        result = run_digest("--date", "2026-12-16", include="/home/dev/other/**")

        self.assertEqual((result.returncode, result.stdout), (0, ""))

    def test_sessions_inside_the_sink_are_left_out(self):
        result = run_digest("--date", "2026-12-16", sink="/home/dev/work/demo-api")

        self.assertEqual(result.stdout, "")

    def test_a_day_with_no_work_prints_nothing(self):
        result = run_digest("--date", "2026-12-10")

        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_bad_date_is_refused(self):
        result = run_digest("--date", "16-12-2026")

        self.assertEqual(result.returncode, 2)
        self.assertIn("YYYY-MM-DD", result.stderr)


def entry(kind, text, cwd, time, session="s1", branch="main"):
    content = text if kind == "user" else [{"type": "text", "text": text}]
    return line(kind, content, timestamp=time, sessionId=session, cwd=cwd, gitBranch=branch)


def edit(path, cwd, time, tool="Edit", text=""):
    """An assistant line that edits `path` with `tool`, plus optional reply text."""
    blocks = [{"type": "tool_use", "name": tool, "input": {"file_path": path}}]
    if text:
        blocks.append({"type": "text", "text": text})
    return line("assistant", blocks, timestamp=time, cwd=cwd)


def make_commit(repo, message, email, when):
    env = {**os.environ, **GIT_ENV, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": when,
           "GIT_COMMITTER_DATE": when}
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", message], cwd=repo, env=env, check=True)
    return subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=repo, env=env, check=True,
                          capture_output=True, text=True).stdout.strip()


class SyntheticDigestTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.projects = self.tmp / "projects"

    def session(self, *lines, name="s1"):
        path = self.projects / "-some-dir" / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(l) + "\n" for l in lines))

    def repo(self, name):
        path = self.tmp / "work" / name
        path.mkdir(parents=True)
        git(path, "init", "-q", "-b", "main")
        git(path, "commit", "-q", "--allow-empty", "-m", "init")
        return path

    def digest(self, *args, include=None, sink="/nowhere"):
        return run_digest("--date", "2026-12-15", *args, projects=self.projects,
                          include=include or f"{self.tmp}/work/**", sink=sink)

    def test_worktree_counts_as_its_main_repo_and_aliases_rename_it(self):
        api = self.repo("billing-api")
        worktree = self.tmp / "work" / "wt-feature"
        git(api, "worktree", "add", "-q", "-b", "feature", str(worktree))
        self.session(
            entry("user", "Fix rounding", str(worktree), "2026-12-15T09:00:00Z", branch="feature"),
            entry("assistant", "Fixed it.", str(worktree), "2026-12-15T09:05:00Z", branch="feature"),
        )

        plain = self.digest()
        aliased = self.digest("--aliases", f"{api}=Billing API; /elsewhere=Other")

        self.assertIn("## billing-api\n", plain.stdout)
        self.assertNotIn("wt-feature", plain.stdout)
        self.assertIn("## Billing API\n", aliased.stdout)

    def test_each_line_counts_for_the_project_of_its_own_cwd(self):
        web, api = self.repo("web"), self.repo("api")
        self.session(
            entry("user", "Update the client and the server", str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "Client done.", str(web), "2026-12-15T09:01:00Z"),
            entry("assistant", "Server done too.", str(api), "2026-12-15T09:02:00Z"),
        )

        out = self.digest().stdout

        self.assertIn("## api\n\nBranches: main\n\n- 09:02, on main\n  - Prompt: Update the client and the server\n  - Reply: Server done too.\n", out)
        self.assertIn("## web\n\nBranches: main\n\n- 09:00, on main\n  - Prompt: Update the client and the server\n  - Reply: Server done too.\n", out)

    def test_mid_turn_text_before_midnight_is_not_the_reply(self):
        web = self.repo("web")
        self.session(
            entry("user", "Find the bug", str(web), "2026-12-15T23:50:00Z"),
            entry("assistant", "Let me look at the code first.", str(web), "2026-12-15T23:51:00Z"),
            entry("assistant", "Found it: an off-by-one.", str(web), "2026-12-16T00:10:00Z"),
        )

        first = self.digest().stdout
        second = run_digest("--date", "2026-12-16", projects=self.projects, include=f"{self.tmp}/work/**",
                            sink="/nowhere").stdout

        self.assertIn("  - Prompt: Find the bug\n  - Reply: (continues on 2026-12-16)\n", first)
        self.assertIn("continuing a prompt from 2026-12-15, on main\n  - Prompt: Find the bug\n"
                      "  - Reply: Found it: an off-by-one.\n", second)

    def test_a_later_day_with_only_tool_calls_points_back_to_the_reply(self):
        web = self.repo("web")
        tool_only = entry("assistant", "", str(web), "2026-12-16T00:05:00Z")
        tool_only["message"]["content"] = [{"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]
        self.session(
            entry("user", "Tidy up", str(web), "2026-12-15T23:50:00Z"),
            entry("assistant", "Tidied.", str(web), "2026-12-15T23:55:00Z"),
            tool_only,
        )

        out = run_digest("--date", "2026-12-16", projects=self.projects, include=f"{self.tmp}/work/**",
                         sink="/nowhere").stdout

        self.assertIn("  - Prompt: Tidy up\n  - Reply: (given on 2026-12-15)\n", out)

    def test_a_prompt_with_only_an_image_starts_its_own_turn(self):
        web = self.repo("web")
        image = entry("user", "", str(web), "2026-12-15T09:02:00Z")
        image["message"]["content"] = [{"type": "image", "source": {}}]
        self.session(
            entry("user", "Fix the header", str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "Header fixed.", str(web), "2026-12-15T09:01:00Z"),
            image,
            entry("assistant", "That is the footer.", str(web), "2026-12-15T09:03:00Z"),
        )

        out = self.digest().stdout

        self.assertIn("  - Prompt: Fix the header\n  - Reply: Header fixed.\n", out)
        self.assertIn("  - Prompt: (image)\n  - Reply: That is the footer.\n", out)

    def test_removed_worktrees_and_deleted_subfolders_still_count_as_their_repo(self):
        api = self.repo("billing-api")
        worktree = api / ".claude" / "worktrees" / "fix"
        git(api, "worktree", "add", "-q", "-b", "fix", str(worktree))
        git(api, "worktree", "remove", str(worktree))
        self.session(
            entry("user", "In a removed worktree", str(worktree), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(worktree), "2026-12-15T09:01:00Z"),
            entry("user", "In a deleted folder", str(api / "gone" / "deeper"), "2026-12-15T10:00:00Z"),
            entry("assistant", "Done.", str(api / "gone" / "deeper"), "2026-12-15T10:01:00Z"),
        )

        out = self.digest().stdout

        self.assertEqual(out.count("## "), 1, out)
        self.assertIn("## billing-api\n", out)

    def test_two_repos_with_the_same_folder_name_stay_apart(self):
        one, two = self.repo("client-a/api"), self.repo("client-b/api")
        self.session(
            entry("user", "Work for A", str(one), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(one), "2026-12-15T09:01:00Z"),
            entry("user", "Work for B", str(two), "2026-12-15T10:00:00Z"),
            entry("assistant", "Done.", str(two), "2026-12-15T10:01:00Z"),
        )

        out = self.digest().stdout

        self.assertIn("## client-a/api\n", out)
        self.assertIn("## client-b/api\n", out)

    def test_reviewing_a_daily_log_is_not_work(self):
        web = self.repo("web")
        self.session(
            entry("user", "<command-name>/worklog:daily-log</command-name>", str(web), "2026-12-15T17:00:00Z"),
            entry("assistant", "Here's the draft.", str(web), "2026-12-15T17:01:00Z"),
            entry("user", "Drop the third bullet", str(web), "2026-12-15T17:02:00Z"),
            entry("assistant", "Dropped.", str(web), "2026-12-15T17:03:00Z"),
        )
        self.session(
            entry("user", "Real work", str(web), "2026-12-15T18:00:00Z", session="s2"),
            entry("assistant", "Done.", str(web), "2026-12-15T18:01:00Z", session="s2"),
            name="s2",
        )

        out = self.digest().stdout

        self.assertNotIn("third bullet", out)
        self.assertIn("  - Prompt: Real work\n", out)

    def test_a_missing_projects_folder_is_an_error(self):
        result = self.digest()

        self.assertEqual(result.returncode, 2)
        self.assertIn("projects", result.stderr)

    def test_a_long_word_after_an_early_space_is_cut_not_dropped(self):
        web = self.repo("web")
        self.session(
            entry("user", "see https://example.com/" + "x" * 600, str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(web), "2026-12-15T09:01:00Z"),
        )

        prompt = next(l for l in self.digest().stdout.splitlines() if l.startswith("  - Prompt: "))

        self.assertGreater(len(prompt), 400)
        self.assertTrue(prompt.endswith("x …"))

    def test_output_is_utf8_whatever_the_console_encoding(self):
        web = self.repo("web")
        self.session(
            entry("user", "日本語のテスト 🚀", str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(web), "2026-12-15T09:01:00Z"),
        )

        result = subprocess.run(
            [str(DIGEST_CMD), "--projects-dir", str(self.projects), "--include", f"{self.tmp}/work/**",
             "--sink", "/nowhere", "--tz", "UTC", "--date", "2026-12-15"],
            env={**os.environ, **GIT_ENV, "PYTHONIOENCODING": "cp1252"}, capture_output=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("日本語のテスト 🚀".encode(), result.stdout)

    def test_without_git_on_path_folders_are_named_as_they_are(self):
        web = self.repo("web")
        (web / "src").mkdir()
        self.session(
            entry("user", "Some work", str(web / "src"), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(web / "src"), "2026-12-15T09:01:00Z"),
        )
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "python3").symlink_to(sys.executable)

        result = subprocess.run(
            [str(DIGEST_CMD), "--projects-dir", str(self.projects), "--include", f"{self.tmp}/work/**",
             "--sink", "/nowhere", "--tz", "UTC", "--date", "2026-12-15"],
            env={**os.environ, "PATH": str(bin_dir)}, capture_output=True, text=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("## src\n", result.stdout)

    def test_files_edited_that_day_are_listed_relative_to_the_repo(self):
        web = self.repo("web")
        self.session(
            entry("user", "Refactor the app", str(web), "2026-12-15T09:00:00Z"),
            edit(f"{web}/app.py", str(web), "2026-12-15T09:01:00Z", tool="Write"),
            edit(f"{web}/src/util.py", str(web / "src"), "2026-12-15T09:02:00Z", tool="MultiEdit"),
            edit(f"{web}/app.py", str(web), "2026-12-15T09:03:00Z"),
            edit("/etc/hosts", str(web), "2026-12-15T09:04:00Z", text="Done."),
        )

        out = self.digest().stdout

        self.assertIn("Files: app.py, src/util.py\n", out)
        self.assertNotIn("hosts", out)

    def test_files_edited_in_a_worktree_are_relative_to_that_worktree(self):
        api = self.repo("api")
        worktree = self.tmp / "work" / "api-feature"
        git(api, "worktree", "add", "-q", "-b", "feature", str(worktree))
        self.session(
            entry("user", "Add the feature", str(worktree), "2026-12-15T09:00:00Z"),
            edit(f"{worktree}/feature.py", str(worktree), "2026-12-15T09:01:00Z", text="Done."),
        )

        out = self.digest().stdout

        self.assertIn("## api\n", out)
        self.assertIn("Files: feature.py\n", out)

    def test_files_are_found_through_a_symlinked_folder_and_dot_dots(self):
        real = self.repo("real")
        link = self.tmp / "work" / "link"
        link.symlink_to(real)
        self.session(
            entry("user", "Work through the link", str(link), "2026-12-15T09:00:00Z"),
            edit(f"{link}/app.py", str(link), "2026-12-15T09:01:00Z"),
            edit(f"{link}/src/../lib.py", str(link), "2026-12-15T09:02:00Z", text="Done."),
        )

        out = self.digest().stdout

        self.assertIn("Files: app.py, lib.py\n", out)

    def test_files_in_a_removed_claude_worktree_are_relative_to_it(self):
        api = self.repo("api")
        worktree = api / ".claude" / "worktrees" / "feat"
        git(api, "worktree", "add", "-q", "-b", "feat", str(worktree))
        git(api, "worktree", "remove", str(worktree))
        self.session(
            entry("user", "Work in a worktree", str(worktree), "2026-12-15T09:00:00Z"),
            edit(f"{worktree}/src/a.py", str(worktree), "2026-12-15T09:01:00Z", text="Done."),
        )

        out = self.digest().stdout

        self.assertIn("## api\n", out)
        self.assertIn("Files: src/a.py\n", out)

    def test_a_session_inside_dot_git_counts_as_its_repo(self):
        web = self.repo("web")
        self.session(
            entry("user", "Fix the hook", str(web / ".git" / "hooks"), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(web / ".git" / "hooks"), "2026-12-15T09:01:00Z"),
        )

        out = self.digest("--emails", "me@example.com").stdout

        self.assertIn("## web\n", out)
        self.assertNotIn("not a git repo", out)

    def test_long_file_lists_are_cut(self):
        web = self.repo("web")
        self.session(
            entry("user", "Touch everything", str(web), "2026-12-15T09:00:00Z"),
            *(edit(f"{web}/f{i:02d}.py", str(web), f"2026-12-15T09:{i + 1:02d}:00Z") for i in range(25)),
        )

        out = self.digest().stdout

        self.assertIn("f19.py and 5 more\n", out)
        self.assertNotIn("f20.py", out)

    def test_pr_and_issue_links_are_listed_once_on_their_turn(self):
        web = self.repo("web")
        self.session(
            entry("user", "Review https://gitlab.com/acme/web/-/merge_requests/7 please", str(web),
                  "2026-12-15T09:00:00Z"),
            entry("assistant", "Opened https://github.com/acme/web/pull/12 (fixes "
                  "https://github.com/acme/web/issues/3). See https://github.com/acme/web/pull/12/files.",
                  str(web), "2026-12-15T09:01:00Z"),
            entry("user", "Next: PROJ-9", str(web), "2026-12-15T10:00:00Z"),
            entry("assistant", "Done, see https://acme.atlassian.net/browse/PROJ-9 and "
                  "https://linear.app/acme/issue/WEB-4/fix-it.", str(web), "2026-12-15T10:01:00Z"),
        )

        out = self.digest().stdout

        self.assertIn("  - Prompt: Review https://gitlab.com/acme/web/-/merge_requests/7 please\n"
                      "  - Reply: Opened https://github.com/acme/web/pull/12 (fixes https://github.com/acme/web/issues/3)."
                      " See https://github.com/acme/web/pull/12/files.\n"
                      "  - Links: https://gitlab.com/acme/web/-/merge_requests/7, https://github.com/acme/web/pull/12,"
                      " https://github.com/acme/web/issues/3\n", out)
        self.assertIn("  - Links: https://acme.atlassian.net/browse/PROJ-9, https://linear.app/acme/issue/WEB-4\n", out)

    def test_urls_that_only_look_like_issues_are_not_links(self):
        web = self.repo("web")
        self.session(
            entry("user", "Build the issues API", str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "It serves http://localhost:3000/api/issues/5 and mirrors "
                  "https://api.github.com/repos/o/r/issues/12; docs at "
                  "https://github.com/acme/web/blob/main/docs/issues/12 and https://example.com/blog/issue/42.",
                  str(web), "2026-12-15T09:01:00Z"),
        )

        self.assertNotIn("Links:", self.digest().stdout)

    def test_my_commits_that_day_are_listed_from_every_branch(self):
        web = self.repo("web")
        make_commit(web, "Yesterday's work", "me@example.com", "2026-12-14T16:00:00+00:00")
        mine = make_commit(web, "Add login form", "me@example.com", "2026-12-15T10:15:00+00:00")
        make_commit(web, "Someone else's work", "other@example.com", "2026-12-15T11:00:00+00:00")
        git(web, "checkout", "-q", "-b", "feature")
        by_hand = make_commit(web, "Fix typo by hand", "Me.Work@Example.com", "2026-12-15T18:30:00+00:00")
        git(web, "checkout", "-q", "main")
        self.session(
            entry("user", "Build the login form", str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(web), "2026-12-15T09:01:00Z"),
        )

        out = self.digest("--emails", "me@example.com, me.work@example.com").stdout

        self.assertIn(f"Commits:\n- 10:15 Add login form ({mine}, main)\n"
                      f"- 18:30 Fix typo by hand ({by_hand}, feature)\n", out)
        self.assertNotIn("Someone else", out)
        self.assertNotIn("Yesterday", out)

    def test_stash_notes_and_old_copies_of_amended_commits_are_not_commits(self):
        web = self.repo("web")
        old = make_commit(web, "Add login form", "me@example.com", "2026-12-15T10:15:00+00:00")
        git(web, "update-ref", "refs/remotes/origin/main", "HEAD")  # pushed, then amended below
        env = {**os.environ, **GIT_ENV, "GIT_AUTHOR_EMAIL": "me@example.com",
               "GIT_AUTHOR_DATE": "2026-12-15T10:15:00+00:00", "GIT_COMMITTER_DATE": "2026-12-15T11:00:00+00:00"}
        subprocess.run(["git", "commit", "-q", "--amend", "--allow-empty", "-m", "Add login form"], cwd=web,
                       env=env, check=True)
        (web / "wip.txt").write_text("wip\n")
        git(web, "add", "wip.txt")
        subprocess.run(["git", "stash", "-q"], cwd=web, check=True,
                       env={**env, "GIT_COMMITTER_EMAIL": "me@example.com", "GIT_COMMITTER_DATE": "2026-12-15T12:00:00+00:00",
                            "GIT_AUTHOR_DATE": "2026-12-15T12:00:00+00:00"})
        subprocess.run(["git", "notes", "add", "-m", "a note", "HEAD"], cwd=web, check=True, env=env)
        self.session(
            entry("user", "Build the login form", str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(web), "2026-12-15T09:01:00Z"),
        )

        out = self.digest("--emails", "me@example.com").stdout

        commits = out.split("Commits:\n", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(commits.count("\n- "), 0, commits)  # exactly one commit line
        self.assertTrue(commits.startswith("- 10:15 Add login form ("), commits)
        self.assertNotIn(old, commits)

    def test_odd_commits_are_skipped_or_read_without_breaking_the_digest(self):
        web = self.repo("web")
        make_commit(web, "Split \x1f by a separator", "me@example.com", "2026-12-15T10:00:00+00:00")
        tree = git(web, "rev-parse", "HEAD^{tree}").strip()
        parent = git(web, "rev-parse", "HEAD").strip()
        raw = (f"tree {tree}\nparent {parent}\n"
               "author Me <me@example.com> 1765793700 +2500\ncommitter Me <me@example.com> 1765793700 +2500\n\nBad zone\n")
        bad = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--literally", "--stdin"], cwd=web,
                             input=raw, capture_output=True, text=True, check=True).stdout.strip()
        git(web, "update-ref", "refs/heads/odd", bad)
        self.session(
            entry("user", "Work", str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(web), "2026-12-15T09:01:00Z"),
        )

        result = self.digest("--emails", "me@example.com")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("- 10:00 Split by a separator (", result.stdout)  # \x1f reads as a space
        self.assertNotIn("Bad zone", result.stdout)

    def test_commit_times_follow_the_timezone(self):
        web = self.repo("web")
        make_commit(web, "Late fix", "me@example.com", "2026-12-15T20:00:00+00:00")
        self.session(
            entry("user", "Late work", str(web), "2026-12-16T01:00:00+05:30"),
            entry("assistant", "Done.", str(web), "2026-12-15T19:31:00Z"),
        )

        out = run_digest("--date", "2026-12-16", "--emails", "me@example.com", projects=self.projects,
                         include=f"{self.tmp}/work/**", sink="/nowhere", tz="Asia/Kolkata").stdout

        self.assertIn("- 01:30 Late fix (", out)

    def test_folders_that_are_not_repos_or_are_gone_get_a_note_not_a_crash(self):
        notes = self.tmp / "work" / "notes"
        notes.mkdir(parents=True)
        gone = self.tmp / "work" / "gone"
        self.session(
            entry("user", "Write notes", str(notes), "2026-12-15T09:00:00Z", branch=""),
            entry("assistant", "Done.", str(notes), "2026-12-15T09:01:00Z", branch=""),
            entry("user", "Old work", str(gone), "2026-12-15T10:00:00Z", branch=""),
            entry("assistant", "Done.", str(gone), "2026-12-15T10:01:00Z", branch=""),
        )

        result = self.digest("--emails", "me@example.com")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("## notes\n\nCommits: skipped, not a git repo\n", result.stdout)
        self.assertIn("## gone\n\nCommits: skipped, the folder no longer exists\n", result.stdout)

    def test_no_commits_section_without_emails_or_without_commits(self):
        web = self.repo("web")
        empty = self.tmp / "work" / "empty"
        empty.mkdir()
        git(empty, "init", "-q", "-b", "main")
        self.session(
            entry("user", "Work", str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", str(web), "2026-12-15T09:01:00Z"),
            entry("user", "Start a repo", str(empty), "2026-12-15T10:00:00Z"),
            entry("assistant", "Done.", str(empty), "2026-12-15T10:01:00Z"),
        )

        without = self.digest()
        empty_repo = self.digest("--emails", "me@example.com")

        self.assertNotIn("Commits", without.stdout)
        self.assertEqual(empty_repo.returncode, 0, empty_repo.stderr)
        self.assertNotIn("Commits", empty_repo.stdout)

    def test_long_prompts_and_replies_are_cut_at_a_word(self):
        web = self.repo("web")
        self.session(
            entry("user", "word " * 200, str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "reply " * 200, str(web), "2026-12-15T09:01:00Z"),
        )

        out = self.digest().stdout
        prompt = next(l for l in out.splitlines() if l.startswith("  - Prompt: "))
        reply = next(l for l in out.splitlines() if l.startswith("  - Reply: "))

        self.assertTrue(prompt.endswith("word …"))
        self.assertLessEqual(len(prompt) - len("  - Prompt: "), 502)
        self.assertTrue(reply.endswith("reply …"))
        self.assertLessEqual(len(reply) - len("  - Reply: "), 802)

    def test_own_commands_and_unanswered_slash_commands_are_left_out(self):
        web = self.repo("web")
        self.session(
            entry("user", "<command-name>/worklog:log</command-name><command-args>x</command-args>", str(web), "2026-12-15T09:00:00Z"),
            entry("assistant", "Logged.", str(web), "2026-12-15T09:00:05Z"),
            entry("user", "<command-name>/clear</command-name>", str(web), "2026-12-15T09:01:00Z"),
            entry("user", "Real work", str(web), "2026-12-15T09:02:00Z"),
            entry("assistant", "Done.", str(web), "2026-12-15T09:03:00Z"),
        )

        out = self.digest().stdout

        self.assertNotIn("worklog:log", out)
        self.assertNotIn("/clear", out)
        self.assertIn("  - Prompt: Real work\n  - Reply: Done.\n", out)

    def test_windows_paths_match_without_regard_to_case_or_slashes(self):
        self.session(
            entry("user", "Windows work", "C:\\Users\\Dev\\Work\\Api", "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", "C:\\Users\\Dev\\Work\\Api", "2026-12-15T09:01:00Z"),
            entry("user", "Log stuff", "C:\\Users\\Dev\\Work-Log", "2026-12-15T10:00:00Z"),
            entry("assistant", "Done.", "C:\\Users\\Dev\\Work-Log", "2026-12-15T10:01:00Z"),
        )

        out = self.digest(include="c:/users/dev/**", sink="C:\\Users\\dev\\work-log").stdout

        self.assertIn("## Api\n", out)
        self.assertNotIn("Log stuff", out)

    def test_windows_case_is_ignored_in_globs_project_names_and_aliases(self):
        self.session(
            entry("user", "First", "C:\\Users\\Dev\\Work\\Api", "2026-12-15T09:00:00Z"),
            entry("assistant", "Done.", "C:\\Users\\Dev\\Work\\Api", "2026-12-15T09:01:00Z"),
            entry("user", "Second", "c:\\users\\dev\\work\\api", "2026-12-15T10:00:00Z"),
            entry("assistant", "Done.", "c:\\users\\dev\\work\\api", "2026-12-15T10:01:00Z"),
            entry("user", "Third", "C:\\a=b\\repo", "2026-12-15T11:00:00Z"),
            entry("assistant", "Done.", "C:\\a=b\\repo", "2026-12-15T11:01:00Z"),
        )

        out = self.digest("--aliases", "C:\\a=b\\repo=Odd Name", include="*/Work/**,*/a=b/*").stdout

        self.assertEqual(out.count("## "), 2, out)
        self.assertIn("## Api\n", out)
        self.assertIn("## Odd Name\n", out)


if __name__ == "__main__":
    unittest.main()
