"""The format of open-items.md: two sections of checklist items.

    ## Action items
    - [ ] Reply to Ravi on the API contract (added 2026-12-15)

    ## Planned
    - [ ] Add retry logic to sync job (planned 2026-12-15, for 2026-W51)

People edit this file by hand, so the functions here change only what they must and
leave notes, extra headings and odd formatting where they were. Text passed in and
returned uses "\n" line endings; the caller keeps the file's own endings.
"""

import re
from enum import Enum

FILE = "open-items.md"


class Section(Enum):
    ACTION_ITEMS = "Action items"
    PLANNED = "Planned"

    @property
    def heading(self):
        return f"## {self.value}"


# A heading of level 1 or 2 ends a section; "### Sub" headings stay inside it.
SECTION_END = re.compile(r"^#{1,2}(\s|$)")
LIST_ITEM = re.compile(r"^\s*([-*+]|\d+[.)])\s")
FENCE = re.compile(r"^\s*(```|~~~)")


def todo_line(text, day):
    return f"- [ ] {text} (added {day})"


def plan_line(text, day, week):
    return f"- [ ] {text} (planned {day}, for {week})"


def add_item(text, section, line):
    """Return `text` with `line` added after the last item under `section`.

    With no items under the heading yet, the line goes right below it. An empty file
    gets both headings. A missing Action items heading goes just before Planned; a
    missing Planned heading goes at the end.
    """
    lines = text.split("\n") if text.strip() else [Section.ACTION_ITEMS.heading, "", Section.PLANNED.heading, ""]
    if lines[-1] == "":
        lines.pop()  # the empty string after the final newline

    start = find_heading(lines, section)
    if start is None:
        lines = add_heading(lines, section)
        start = find_heading(lines, section)

    end = next((i for i in range(start + 1, len(lines)) if SECTION_END.match(lines[i])), len(lines))
    lines.insert(end_of_last_item(lines, start, end), line)
    return "\n".join(lines) + "\n"


def heading_title(line):
    """The title of a level-2 heading line, or None. Ignores a BOM and closing #s."""
    match = re.match(r"^##\s+(.*?)\s*#*\s*$", line.lstrip("﻿"))
    return match.group(1).strip().lower() if match else None


def find_heading(lines, section):
    in_fence = False
    for i, line in enumerate(lines):
        if FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence and heading_title(line) == section.value.lower():
            return i
    return None


def add_heading(lines, section):
    planned = find_heading(lines, Section.PLANNED)
    if section is Section.ACTION_ITEMS and planned is not None:
        return lines[:planned] + [section.heading, ""] + lines[planned:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines + ([""] if lines else []) + [section.heading]


def end_of_last_item(lines, start, end):
    """The index just past the last list item in lines[start+1:end], continuation lines included."""
    position = start + 1
    i = start + 1
    while i < end:
        if LIST_ITEM.match(lines[i]):
            i += 1
            # Indented, non-blank lines after an item belong to it, unless they start a new item.
            while i < end and lines[i][:1].isspace() and lines[i].strip() and not LIST_ITEM.match(lines[i]):
                i += 1
            position = i
        else:
            i += 1
    return position
