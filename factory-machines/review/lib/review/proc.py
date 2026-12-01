"""Running one command with a deadline that kills its whole process group.

A shell command can start children that outlive the shell. Killing only the
shell leaves them running, so a hung scenario would keep a port or a file
open. The command runs in its own session; on timeout the whole group gets
SIGTERM, then SIGKILL after a short grace.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time

TIMEOUT_EXIT = 124


def run(cmd, cwd: str, timeout: float, output_path: str, env: dict | None = None, grace: float = 3.0) -> tuple:
    """(exit code, seconds, timed out). Output (stdout and stderr) goes to output_path."""
    start = time.monotonic()
    with open(output_path, "wb") as out:
        proc = subprocess.Popen(cmd, cwd=cwd, shell=isinstance(cmd, str), stdout=out, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, env=env, start_new_session=True)
        try:
            code = proc.wait(timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_group(proc, grace)
            code = TIMEOUT_EXIT
        else:
            # The command ended; anything it left behind in its group is stopped too.
            _signal_group(proc.pid, signal.SIGKILL)
    return code, round(time.monotonic() - start, 3), timed_out


def _signal_group(pid: int, sig) -> None:
    try:
        os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def _kill_group(proc, grace: float) -> None:
    _signal_group(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        pass
    _signal_group(proc.pid, signal.SIGKILL)
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        pass
