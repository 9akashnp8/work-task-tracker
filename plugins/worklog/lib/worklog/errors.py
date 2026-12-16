"""Exit codes and errors shared by the worklog commands."""

from enum import IntEnum


class ExitCode(IntEnum):
    OK = 0
    COMMIT_REFUSED = 1
    BAD_INPUT = 2
    NOT_PUSHED = 3
    UNEXPECTED = 4


class UsageError(Exception):
    """Bad input from the caller: the command prints it and exits with BAD_INPUT."""
