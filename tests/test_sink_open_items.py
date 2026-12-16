"""Behaviour of `worklog-sink todo` and `worklog-sink plan`, which edit open-items.md."""

from sink_case import DAY, SinkRepoCase, git


class OpenItemsTest(SinkRepoCase):
    def setUp(self):
        super().setUp()
        self.items = self.sink / "open-items.md"

    def todo(self, *args, **kwargs):
        return self.sink_cmd("todo", *args, **kwargs)

    def plan(self, *args, **kwargs):
        return self.sink_cmd("plan", *args, **kwargs)

    def test_first_todo_creates_file_with_both_sections_commits_and_pushes(self):
        result = self.todo("Reply to Ravi on the API contract")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.items.read_text(),
            "## Action items\n"
            f"- [ ] Reply to Ravi on the API contract (added {DAY})\n"
            "\n"
            "## Planned\n",
        )
        self.assertEqual(self.remote_log()[0], f"todo: {DAY}")

    def test_plan_goes_under_planned_for_the_current_iso_week(self):
        result = self.plan("Add retry logic to sync job")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.items.read_text(),
            "## Action items\n"
            "\n"
            "## Planned\n"
            f"- [ ] Add retry logic to sync job (planned {DAY}, for 2026-W51)\n",
        )
        self.assertEqual(self.remote_log()[0], f"plan: {DAY}")

    def test_next_week_flag_plans_for_the_following_iso_week(self):
        self.plan("--next-week", "Migrate auth to new SDK")

        self.assertIn(f"- [ ] Migrate auth to new SDK (planned {DAY}, for 2026-W52)\n", self.items.read_text())
        self.assertEqual(self.remote_log()[0], f"plan: {DAY}")

    def test_next_week_crosses_the_year_boundary(self):
        # 2026-12-31 is a Thursday in ISO week 2026-W53; the next week is 2027-W01.
        self.plan("This week", now="2026-12-31T10:00:00+00:00")
        self.plan("--next-week", "Next week", now="2026-12-31T10:00:00+00:00")

        text = self.items.read_text()
        self.assertIn("- [ ] This week (planned 2026-12-31, for 2026-W53)\n", text)
        self.assertIn("- [ ] Next week (planned 2026-12-31, for 2027-W01)\n", text)

    def commit_items(self, text):
        self.items.write_text(text)
        git(self.sink, "add", "open-items.md")
        git(self.sink, "commit", "-m", "hand edit")

    def test_new_items_go_after_existing_ones_and_nothing_else_moves(self):
        self.commit_items(
            "## Action items\n"
            "- [ ] Reply to Ravi (added 2026-12-14)\n"
            "- [x] Send staging creds to QA (added 2026-12-12, done 2026-12-15)\n"
            "\n"
            "## Planned\n"
            "- [ ] Add retry logic (planned 2026-12-14, for 2026-W51)\n"
            "\n"
            "Notes I keep at the bottom.\n"
        )

        self.todo("Book the design review")
        self.plan("--next-week", "Migrate auth")

        self.assertEqual(
            self.items.read_text(),
            "## Action items\n"
            "- [ ] Reply to Ravi (added 2026-12-14)\n"
            "- [x] Send staging creds to QA (added 2026-12-12, done 2026-12-15)\n"
            f"- [ ] Book the design review (added {DAY})\n"
            "\n"
            "## Planned\n"
            "- [ ] Add retry logic (planned 2026-12-14, for 2026-W51)\n"
            f"- [ ] Migrate auth (planned {DAY}, for 2026-W52)\n"
            "\n"
            "Notes I keep at the bottom.\n",
        )

    def test_a_missing_section_is_added_at_the_end(self):
        self.commit_items("## Action items\n- [ ] Reply to Ravi (added 2026-12-14)\n")

        self.plan("Add retry logic")

        self.assertEqual(
            self.items.read_text(),
            "## Action items\n"
            "- [ ] Reply to Ravi (added 2026-12-14)\n"
            "\n"
            "## Planned\n"
            f"- [ ] Add retry logic (planned {DAY}, for 2026-W51)\n",
        )

    def test_empty_text_is_refused_and_file_untouched(self):
        result = self.todo("  ")

        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.items.exists())

    def test_wrapped_item_keeps_its_continuation_line(self):
        self.commit_items("## Action items\n- [ ] Reply to Ravi\n  about the API contract\n\n## Planned\n")

        self.todo("New one")

        self.assertEqual(
            self.items.read_text(),
            f"## Action items\n- [ ] Reply to Ravi\n  about the API contract\n- [ ] New one (added {DAY})\n\n## Planned\n",
        )

    def test_numbered_and_plus_lists_count_as_items(self):
        self.commit_items("## Action items\n1. [ ] First\n+ [ ] Second\n")

        self.todo("Third")

        self.assertEqual(self.items.read_text(), f"## Action items\n1. [ ] First\n+ [ ] Second\n- [ ] Third (added {DAY})\n")

    def test_a_top_level_heading_ends_the_section_but_a_subheading_does_not(self):
        self.commit_items(
            "## Action items\n- [ ] A\n### Waiting on others\n- [ ] B\n\n# Archive\n- old done thing\n\n## Planned\n"
        )

        self.todo("C")

        self.assertEqual(
            self.items.read_text(),
            "## Action items\n- [ ] A\n### Waiting on others\n- [ ] B\n"
            f"- [ ] C (added {DAY})\n\n# Archive\n- old done thing\n\n## Planned\n",
        )

    def test_headings_inside_code_fences_are_ignored(self):
        self.commit_items("Example:\n```\n## Action items\n- [ ] sample\n```\n\n## Action items\n- [ ] Real\n")

        self.todo("New")

        self.assertEqual(
            self.items.read_text(),
            f"Example:\n```\n## Action items\n- [ ] sample\n```\n\n## Action items\n- [ ] Real\n- [ ] New (added {DAY})\n",
        )

    def test_heading_with_bom_or_closing_hashes_still_matches(self):
        self.items.write_bytes("﻿## Action items ##\n- [ ] A\n".encode("utf-8"))
        git(self.sink, "add", "open-items.md")
        git(self.sink, "commit", "-m", "hand edit")

        self.todo("B")

        self.assertEqual(
            self.items.read_bytes().decode("utf-8"), f"﻿## Action items ##\n- [ ] A\n- [ ] B (added {DAY})\n"
        )

    def test_missing_action_items_heading_goes_before_planned(self):
        self.commit_items("## Planned\n- [ ] P (planned 2026-12-14, for 2026-W51)\n")

        self.todo("T")

        self.assertEqual(
            self.items.read_text(),
            f"## Action items\n- [ ] T (added {DAY})\n\n## Planned\n- [ ] P (planned 2026-12-14, for 2026-W51)\n",
        )

    def test_crlf_file_keeps_crlf_and_only_the_new_line_changes(self):
        self.items.write_bytes(b"## Action items\r\n- [ ] A\r\n\r\n## Planned\r\n")
        git(self.sink, "add", "open-items.md")
        git(self.sink, "commit", "-m", "hand edit")

        self.todo("B")

        self.assertEqual(
            self.items.read_bytes(), f"## Action items\r\n- [ ] A\r\n- [ ] B (added {DAY})\r\n\r\n## Planned\r\n".encode()
        )
        stat = git(self.sink, "show", "--numstat", "--format=", "HEAD")
        self.assertEqual(stat.split()[:2], ["1", "0"])

    def test_refused_commit_restores_a_crlf_file_byte_for_byte(self):
        original = b"## Action items\r\n- [ ] A\r\n"
        self.items.write_bytes(original)
        git(self.sink, "add", "open-items.md")
        git(self.sink, "commit", "-m", "hand edit")
        hook = self.sink / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)

        result = self.todo("B")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.items.read_bytes(), original)
        self.assertEqual(git(self.sink, "status", "--porcelain"), "")
