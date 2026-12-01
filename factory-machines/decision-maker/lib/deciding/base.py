"""What decision-maker needs from the system: its home folder, files, TOML, commands, git, and a lock.

Standard library only.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows: the lock works within one process only
    fcntl = None

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - depends on the interpreter
    tomllib = None

# 0 keep going, 1 a gate refused, 2 setup problem, 3 wait for the person, 4 stopped.
OK, GATE, SETUP, WAIT, STOPPED = 0, 1, 2, 3, 4


class DecideError(Exception):
    """A gate refused, with the sentence that says what to do."""


class SetupProblem(DecideError):
    """The machine or its setup can't run: a missing Python feature, broken TOML, an unknown setup."""


class Wait(DecideError):
    """The person has to decide; the message is what to ask them."""


def decision_home() -> str:
    """The one folder decision-maker keeps its setups and runs in: ~/.decision-maker, or DECISION_HOME."""
    return os.path.abspath(os.path.expanduser(os.environ.get("DECISION_HOME") or "~/.decision-maker"))


def atomic_write(path: str, text: str) -> None:
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except FileNotFoundError as err:
        raise DecideError(f"file not found: {path}") from err


def load_toml(path: str) -> dict:
    if tomllib is None:
        raise SetupProblem(f"decision-maker reads TOML, which needs Python 3.11 or newer; this is Python {sys.version.split()[0]}.")
    try:
        with open(path, "rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError as err:
        raise SetupProblem(f"file not found: {path}") from err
    except tomllib.TOMLDecodeError as err:
        raise SetupProblem(f"{path} is not valid TOML: {err}") from err


@contextlib.contextmanager
def locked(folder: str):
    """Holds the run folder's lock while state changes, so two sessions can't move one run at once."""
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, ".lock"), "a") as handle:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_UN)


def run(cmd: list, cwd=None, timeout=None, check=False) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                              errors="replace", timeout=timeout)
    except FileNotFoundError as err:
        raise DecideError(f"{cmd[0]} is not installed or not on PATH") from err
    except subprocess.TimeoutExpired as err:
        raise DecideError(f"{' '.join(cmd)} took longer than {timeout} s") from err
    if check and proc.returncode != 0:
        raise DecideError(f"{' '.join(cmd)} failed ({proc.returncode}): {(proc.stderr or proc.stdout).strip()[:400]}")
    return proc


def have(tool: str) -> bool:
    return shutil.which(tool) is not None


def tool_version(tool: str) -> str:
    """The first line of `<tool> --version`, or "absent"."""
    if not have(tool):
        return "absent"
    try:
        proc = subprocess.run([tool, "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              errors="replace", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return "present"
    return (proc.stdout.strip().splitlines() or ["present"])[0][:120]


def git(cwd: str, *args: str) -> str:
    return run(["git", *args], cwd=cwd, check=True).stdout.strip()


def top_level(cwd: str):
    """The git checkout around cwd, or None when cwd isn't in one."""
    proc = run(["git", "rev-parse", "--show-toplevel"], cwd=cwd)
    return proc.stdout.strip() if proc.returncode == 0 else None


def repo_id(checkout) -> str:
    """owner/name from the origin remote; "local" when there is no checkout or no recognizable remote."""
    if not checkout:
        return "local"
    proc = run(["git", "remote", "get-url", "origin"], cwd=checkout)
    match = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", proc.stdout.strip()) if proc.returncode == 0 else None
    return f"{match.group(1)}/{match.group(2)}" if match else "local"
