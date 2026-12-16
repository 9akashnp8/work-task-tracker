"""Shared setup for tests that run `worklog-sink` against a temp sink repo and remote."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SINK_CMD = REPO_ROOT / "plugins" / "worklog" / "bin" / "worklog-sink"

GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}

NOW = "2026-12-15T10:00:00+00:00"
DAY = "2026-12-15"


def git(cwd, *args):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**os.environ, **GIT_ENV},
        check=True,
        capture_output=True,
        text=True,
    ).stdout


class SinkRepoCase(unittest.TestCase):
    """A sink repo cloned from a bare remote, with one commit pushed to main."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.remote = self.tmp / "remote.git"
        self.sink = self.tmp / "sink"
        git(self.tmp, "init", "--bare", "-b", "main", str(self.remote))
        git(self.tmp, "clone", str(self.remote), str(self.sink))
        git(self.sink, "commit", "--allow-empty", "-m", "init")
        git(self.sink, "push", "-u", "origin", "main")

    def sink_cmd(self, command, *args, now=NOW, tz="UTC", sink=None):
        return subprocess.run(
            [str(SINK_CMD), command, "--sink", str(sink or self.sink), "--tz", tz, *args],
            env={**os.environ, **GIT_ENV, "WORKLOG_NOW": now},
            capture_output=True,
            text=True,
        )

    def remote_log(self):
        return git(self.remote, "log", "--format=%s", "main").splitlines()
