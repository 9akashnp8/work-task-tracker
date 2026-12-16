"""Build transcript lines shaped like Claude Code's, for tests."""


def line(kind, content, **fields):
    """A `user` or `assistant` line with the fields the reader needs; `fields` override them."""
    return {
        "type": kind,
        "timestamp": "2026-12-15T10:00:00.000Z",
        "sessionId": "s1",
        "cwd": "/home/dev/work/api",
        "gitBranch": "main",
        "isSidechain": False,
        "message": {"role": kind, "content": content},
        **fields,
    }
