"""Read Claude Code session transcripts into plain records.

This is the only module that knows the transcript format; docs/spec.md ("Reading
sessions") describes it. Everything else in the digest works from `Record`s.

Only top-level session files are read (`<projects>/<dir>/<session-id>.jsonl`), so
subagent files under `<session-id>/subagents/` are skipped. Within a file only `user`
and `assistant` lines count; every other line type, known or not, is ignored.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

EDIT_TOOLS = {"Edit", "MultiEdit", "Write", "NotebookEdit"}

# User text that Claude Code adds itself; a line starting with one of these isn't a prompt.
NOT_PROMPTS = ("<task-notification>", "<local-command-stdout>", "<local-command-caveat>", "[Request interrupted")
SYSTEM_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
COMMAND_NAME = re.compile(r"<command-name>(.*?)</command-name>", re.DOTALL)
COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)


@dataclass
class Record:
    """One prompt from me (role "user") or one piece of Claude's reply (role "assistant")."""

    time: datetime  # UTC
    session_id: str
    cwd: str
    branch: str
    role: str
    text: str  # the prompt, or the reply's text blocks joined; may be empty for tool-only lines
    files: list = field(default_factory=list)  # files this line edited or wrote


def read_records(projects_dir, modified_since=None):
    """Yield Records from every session file, file by file, in file order.

    Files last modified before `modified_since` (a UTC datetime) are skipped unopened.
    Lines that aren't valid JSON, or lack the fields a record needs, are skipped.
    """
    for path in sorted(Path(projects_dir).glob("*/*.jsonl")):
        if modified_since is not None and path.stat().st_mtime < modified_since.timestamp():
            continue
        yield from read_file(path)


def read_file(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            try:
                line = json.loads(raw)
            except json.JSONDecodeError:
                continue
            record = to_record(line) if isinstance(line, dict) else None
            if record is not None:
                yield record


def to_record(line):
    kind = line.get("type")
    if kind not in ("user", "assistant") or line.get("isSidechain"):
        return None
    message = line.get("message")
    try:
        time = datetime.fromisoformat(line["timestamp"].replace("Z", "+00:00"))
        base = dict(time=time, session_id=line["sessionId"], cwd=line["cwd"], branch=line.get("gitBranch") or "")
    except (KeyError, TypeError, AttributeError, ValueError):
        return None
    if not isinstance(message, dict):
        return None
    if kind == "user":
        text = prompt_text(line, message.get("content"))
        return Record(role="user", text=text, **base) if text else None
    if line.get("isApiErrorMessage"):
        return None
    return Record(role="assistant", text=reply_text(message.get("content")), files=edited_files(message.get("content")), **base)


def prompt_text(line, content):
    """The prompt I typed, or None if this user line isn't one."""
    if line.get("isMeta") or line.get("isCompactSummary"):
        return None
    if isinstance(content, str):
        parts = [content]
    elif isinstance(content, list):
        parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    else:
        return None
    text = SYSTEM_REMINDER.sub("", "\n".join(parts)).strip()
    if not text or text.startswith(NOT_PROMPTS):
        return None
    name = COMMAND_NAME.search(text)
    if name:
        args = COMMAND_ARGS.search(text)
        return " ".join(p for p in (name.group(1).strip(), args.group(1).strip() if args else "") if p)
    return text


def reply_text(content):
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text").strip()


def edited_files(content):
    if not isinstance(content, list):
        return []
    files = []
    for b in content:
        if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in EDIT_TOOLS:
            tool_input = b.get("input") if isinstance(b.get("input"), dict) else {}
            path = tool_input.get("file_path") or tool_input.get("path") or tool_input.get("notebook_path")
            if isinstance(path, str):
                files.append(path)
    return files
