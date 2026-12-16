#!/usr/bin/env python3
"""Summarise the shape of Claude Code session transcripts without printing their content.

Run it on any machine to check that its Claude Code writes the fields worklog-digest relies on:

    python scripts/probe_sessions.py                  # reads ~/.claude/projects
    python scripts/probe_sessions.py PATH/TO/projects

It prints counts of line types, keys, content block types and so on. It never prints
prompts, replies, file paths or tool input values, so the output is safe to paste.
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def main(argv):
    root = Path(argv[0]) if argv else Path.home() / ".claude" / "projects"
    if not root.is_dir():
        print(f"no such folder: {root}")
        return 2

    top_files = sorted(root.glob("*/*.jsonl"))
    subagent_files = sorted(root.glob("*/*/subagents/*.jsonl"))
    other_files = sorted(set(root.rglob("*.jsonl")) - set(top_files) - set(subagent_files))

    print(f"projects folder: {root}")
    print(f"session files (projects/<dir>/<id>.jsonl): {len(top_files)}")
    print(f"subagent files (projects/<dir>/<id>/subagents/*.jsonl): {len(subagent_files)}")
    print(f"other .jsonl files: {len(other_files)}")
    for f in other_files[:5]:
        print(f"  other: {f.relative_to(root).parts[1:]}")

    for label, files in (("SESSION FILES", top_files), ("SUBAGENT FILES", subagent_files)):
        summarise(label, files)
    return 0


def summarise(label, files):
    types = Counter()
    keys_by_type = defaultdict(Counter)
    versions = Counter()
    content_kinds = defaultdict(Counter)  # type -> "str" / block types
    tool_names = Counter()
    tool_input_keys = defaultdict(Counter)
    sidechain = Counter()
    user_text_markers = Counter()
    bad_lines = 0
    sessions_crossing_midnight_utc = 0
    sessions_with_multiple_cwds = 0

    for f in files:
        days, cwds = set(), set()
        for raw in f.open(encoding="utf-8", errors="replace"):
            try:
                line = json.loads(raw)
            except json.JSONDecodeError:
                bad_lines += 1
                continue
            if not isinstance(line, dict):
                bad_lines += 1
                continue
            t = line.get("type", "<none>")
            types[t] += 1
            keys_by_type[t].update(line.keys())
            if "version" in line:
                versions[line["version"]] += 1
            if "isSidechain" in line:
                sidechain[(t, line["isSidechain"])] += 1
            if isinstance(line.get("timestamp"), str):
                days.add(line["timestamp"][:10])
            if line.get("cwd"):
                cwds.add(line["cwd"])
            msg = line.get("message")
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if isinstance(content, str):
                content_kinds[t]["str"] += 1
                note_markers(content, user_text_markers, t)
            elif isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    bt = block.get("type", "<none>")
                    content_kinds[t][bt] += 1
                    if bt == "text":
                        note_markers(block.get("text", ""), user_text_markers, t)
                    if bt == "tool_use":
                        tool_names[block.get("name")] += 1
                        if isinstance(block.get("input"), dict):
                            tool_input_keys[block.get("name")].update(block["input"].keys())
        sessions_crossing_midnight_utc += len(days) > 1
        sessions_with_multiple_cwds += len(cwds) > 1

    print(f"\n=== {label} ({len(files)}) ===")
    print(f"unreadable lines: {bad_lines}")
    print(f"files spanning more than one UTC date: {sessions_crossing_midnight_utc}")
    print(f"files with more than one cwd: {sessions_with_multiple_cwds}")
    print(f"Claude Code versions: {dict(versions.most_common(5))}")
    print(f"line types: {dict(types.most_common())}")
    for t, keys in sorted(keys_by_type.items()):
        n = types[t]
        present = {k: f"{c}/{n}" for k, c in sorted(keys.items())}
        print(f"  keys in '{t}' lines: {present}")
    for t, kinds in sorted(content_kinds.items()):
        print(f"  message.content in '{t}' lines: {dict(kinds.most_common())}")
    print(f"isSidechain values: {dict(sidechain)}")
    print(f"tool_use names (top 20): {dict(tool_names.most_common(20))}")
    for name in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        if name in tool_input_keys:
            print(f"  {name} input keys: {dict(tool_input_keys[name])}")
    print(f"markers in user text: {dict(user_text_markers)}")


MARKERS = ("<command-name>", "<command-message>", "<command-args>", "<local-command-stdout>",
           "<system-reminder>", "<task-notification>", "[Request interrupted")


def note_markers(text, counter, line_type):
    if line_type != "user" or not isinstance(text, str):
        return
    for m in MARKERS:
        if m in text:
            counter[m] += 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
