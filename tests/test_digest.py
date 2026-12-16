"""Behaviour of `worklog-digest`, run as a real command."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from sink_case import GIT_ENV, REPO_ROOT, git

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
            "\n"
            "- 00:00, continuing a prompt from 2026-12-15\n"
            f"  - Prompt: {PROMPT}\n"
            f"  - Reply: {REPLY}\n"
            "- 10:09\n"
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
            "\n"
            "- 23:59\n"
            f"  - Prompt: {PROMPT}\n"
            "  - Reply: (continues on 2026-12-16)\n",
        )

    def test_timezone_moves_both_turns_onto_the_local_day(self):
        result = run_digest("--date", "2026-12-16", tz="Asia/Kolkata")

        self.assertIn("- 05:29\n", result.stdout)
        self.assertIn("- 15:39\n", result.stdout)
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
    return {
        "type": kind, "timestamp": time, "sessionId": session, "cwd": cwd, "gitBranch": branch,
        "isSidechain": False, "message": {"role": kind, "content": content},
    }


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

        self.assertIn("## api\n\nBranches: main\n\n- 09:02\n  - Prompt: Update the client and the server\n  - Reply: Server done too.\n", out)
        self.assertIn("## web\n\nBranches: main\n\n- 09:00\n  - Prompt: Update the client and the server\n  - Reply: Client done.\n", out)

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


if __name__ == "__main__":
    unittest.main()
