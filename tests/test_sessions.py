"""The session reader: transcript files in, plain records out."""

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "plugins" / "worklog" / "lib"))

from transcript import line  # noqa: E402
from worklog.sessions import read_records  # noqa: E402

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "projects"
NORMAL = "06653f90-65c5-4655-8ac0-b46b0d6471c6"


def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class FixtureSessionsTest(unittest.TestCase):
    def records(self, session):
        return [r for r in read_records(FIXTURES) if r.session_id == session]

    def test_normal_session_gives_one_prompt_then_replies_with_files(self):
        records = self.records(NORMAL)

        self.assertEqual(records[0].role, "user")
        self.assertTrue(records[0].text.startswith("Create greet.py with a function greet(name)"))
        self.assertEqual(records[0].cwd, "/home/dev/work/demo-api")
        self.assertEqual(records[0].branch, "feat/greeting")
        self.assertEqual(records[0].time, utc("2026-12-16T10:09:34.854Z"))
        self.assertTrue(all(r.role == "assistant" for r in records[1:]))
        edited = [f for r in records for f in r.files]
        self.assertEqual(edited, ["/home/dev/work/demo-api/greet.py", "/home/dev/work/demo-api/greet.py"])
        self.assertTrue(records[-1].text.startswith("I created `greet.py`"))

    def test_subagent_lines_are_not_read(self):
        # The subagent file shares the session id; its opening prompt would be a second user record.
        records = self.records(NORMAL)

        self.assertEqual([r.role for r in records].count("user"), 1)

    def test_slash_command_reads_as_name_and_args(self):
        prompts = [r.text for r in self.records("07a761b5-569b-4b17-b791-0fb646dd7a4b") if r.role == "user"]

        self.assertEqual(prompts, ["/worklog:log Interviewed backend candidate, didn't decide yet"])


class SyntheticSessionsTest(unittest.TestCase):
    def read(self, *lines, raw_lines=()):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "-home-dev-work-api" / "s1.jsonl"
        path.parent.mkdir()
        path.write_text("\n".join([*(json.dumps(l) for l in lines), *raw_lines]) + "\n")
        return list(read_records(tmp.name))

    def test_lines_claude_code_adds_itself_are_not_prompts(self):
        records = self.read(
            line("user", "Base directory for this skill: ...", isMeta=True),
            line("user", "Summary of the conversation so far", isCompactSummary=True),
            line("user", "<task-notification> <task-id>a1</task-id>"),
            line("user", "<local-command-stdout>Autocompact is on</local-command-stdout>"),
            line("user", [{"type": "text", "text": "[Request interrupted by user]"}]),
            line("user", [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]),
        )

        self.assertEqual(records, [])

    def test_system_reminders_are_stripped_from_a_real_prompt(self):
        records = self.read(line("user", "Fix the login bug\n<system-reminder>\nignore me\n</system-reminder>"))

        self.assertEqual([r.text for r in records], ["Fix the login bug"])

    def test_prompt_with_an_image_keeps_its_text(self):
        records = self.read(line("user", [{"type": "image", "source": {}}, {"type": "text", "text": "Why is this red?"}]))

        self.assertEqual([r.text for r in records], ["Why is this red?"])

    def test_api_errors_other_line_types_and_sidechains_are_ignored(self):
        records = self.read(
            line("assistant", [{"type": "text", "text": "API Error: overloaded"}], isApiErrorMessage=True),
            {"type": "api-request-blob", "sessionId": "s1", "message": {"content": [{"type": "text", "text": "dup"}]}},
            line("user", "subagent prompt", isSidechain=True),
            line("assistant", [{"type": "text", "text": "Done."}]),
        )

        self.assertEqual([(r.role, r.text) for r in records], [("assistant", "Done.")])

    def test_write_with_path_and_thinking_blocks(self):
        records = self.read(
            line("assistant", [
                {"type": "thinking", "thinking": "secret"},
                {"type": "tool_use", "name": "Write", "input": {"path": "/home/dev/work/api/old.py"}},
                {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}},
            ]),
        )

        self.assertEqual([(r.text, r.files) for r in records], [("", ["/home/dev/work/api/old.py"])])

    def test_broken_lines_are_skipped(self):
        records = self.read(
            line("user", "Kept"),
            {"type": "user", "sessionId": "s1", "message": {"content": "no timestamp"}},
            raw_lines=["{not json", "[1, 2]"],
        )

        self.assertEqual([r.text for r in records], ["Kept"])

    def test_prompt_with_only_an_image_still_counts(self):
        records = self.read(line("user", [{"type": "image", "source": {}}]))

        self.assertEqual([r.text for r in records], ["(image)"])

    def test_lines_with_a_bad_cwd_or_a_time_without_an_offset_are_skipped(self):
        records = self.read(
            line("user", "No offset", timestamp="2026-12-15T10:00:00"),
            line("user", "Null cwd", cwd=None),
            line("user", "Number cwd", cwd=7),
            line("user", "Kept"),
        )

        self.assertEqual([r.text for r in records], ["Kept"])

    def test_detached_head_reads_as_no_branch(self):
        records = self.read(line("user", "On a detached head", gitBranch="HEAD"))

        self.assertEqual([r.branch for r in records], [""])

    def test_a_line_copied_into_another_file_is_read_once(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name in ("s1", "s2"):
            path = Path(tmp.name) / "-home-dev-work-api" / f"{name}.jsonl"
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(line("user", "Once", uuid="u1")) + "\n")

        self.assertEqual([r.text for r in read_records(tmp.name)], ["Once"])

    def test_files_last_modified_before_the_window_are_not_opened(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "-home-dev-work-api" / "s1.jsonl"
        path.parent.mkdir()
        path.write_text(json.dumps(line("user", "Old work")) + "\n")
        old = utc("2026-12-14T12:00:00Z").timestamp()
        os.utime(path, (old, old))

        self.assertEqual(list(read_records(tmp.name, modified_since=utc("2026-12-15T00:00:00Z"))), [])
        self.assertEqual(len(list(read_records(tmp.name, modified_since=utc("2026-12-14T00:00:00Z")))), 1)


if __name__ == "__main__":
    unittest.main()
