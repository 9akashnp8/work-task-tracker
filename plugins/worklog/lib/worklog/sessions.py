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
    Lines that aren't valid JSON, or lack the fields a record needs, are skipped. A line
    seen before (same `uuid`, as when a resumed session copies earlier lines) is skipped.
    """
    seen = set()
    for path in sorted(Path(projects_dir).glob("*/*.jsonl")):
        if modified_since is not None and path.stat().st_mtime < modified_since.timestamp():
            continue
        for line in read_lines(path):
            uuid = line.get("uuid")
            if isinstance(uuid, str):
                if uuid in seen:
                    continue
                seen.add(uuid)
            record = to_record(line)
            if record is not None:
                yield record


def read_lines(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            try:
                line = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(line, dict):
                yield line


def to_record(line):
    kind = line.get("type")
    if kind not in ("user", "assistant") or line.get("isSidechain"):
        return None
    message = line.get("message")
    time = parse_time(line.get("timestamp"))
    session_id, cwd = line.get("sessionId"), line.get("cwd")
    if time is None or not isinstance(message, dict) or not is_text(session_id) or not is_text(cwd):
        return None
    branch = line.get("gitBranch")
    branch = branch if is_text(branch) and branch != "HEAD" else ""  # HEAD means detached: no branch
    base = dict(time=time, session_id=session_id, cwd=cwd, branch=branch)
    if kind == "user":
        text = prompt_text(line, message.get("content"))
        return Record(role="user", text=text, **base) if text else None
    if line.get("isApiErrorMessage"):
        return None
    return Record(role="assistant", text=text_of(message.get("content")).strip(), files=edited_files(message.get("content")), **base)


def is_text(value):
    return isinstance(value, str) and value != ""


def parse_time(value):
    """A UTC-aware datetime from an ISO 8601 timestamp, or None if it's missing or has no offset."""
    if not isinstance(value, str):
        return None
    try:
        time = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return time if time.tzinfo is not None else None


def blocks(content):
    """Message content as a list of blocks: a plain string is one text block."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    return []


def text_of(content):
    return "\n".join(b.get("text") or "" for b in blocks(content) if b.get("type") == "text")


def prompt_text(line, content):
    """The prompt I typed, or None if this user line isn't one. A bare image reads as "(image)"."""
    if line.get("isMeta") or line.get("isCompactSummary"):
        return None
    text = SYSTEM_REMINDER.sub("", text_of(content)).strip()
    if not text:
        return "(image)" if any(b.get("type") == "image" for b in blocks(content)) else None
    if text.startswith(NOT_PROMPTS):
        return None
    name = COMMAND_NAME.search(text)
    if name:
        args = COMMAND_ARGS.search(text)
        return " ".join(p for p in (name.group(1).strip(), args.group(1).strip() if args else "") if p)
    return text


def edited_files(content):
    files = []
    for b in blocks(content):
        if b.get("type") == "tool_use" and b.get("name") in EDIT_TOOLS:
            tool_input = b.get("input") if isinstance(b.get("input"), dict) else {}
            path = tool_input.get("file_path") or tool_input.get("path") or tool_input.get("notebook_path")
            if isinstance(path, str):
                files.append(path)
    return files
