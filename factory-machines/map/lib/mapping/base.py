"""What map needs from the system: its home folder, files, a lock, commands, and git.

Standard library only.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import subprocess
import tempfile

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows: the lock works within one process only
    fcntl = None

# 0 keep going, 1 a gate refused, 2 setup problem, 3 wait for the person.
OK, GATE, SETUP, WAIT = 0, 1, 2, 3


class MapError(Exception):
    """A gate refused, with the sentence that says what to do."""


class SetupProblem(MapError):
    """map can't run here: no engine, not a git checkout, a broken config."""


class Wait(MapError):
    """The person has to decide, such as approving a download."""


def map_home() -> str:
    """The one folder map keeps everything in: ~/.map, or MAP_HOME."""
    return os.path.abspath(os.path.expanduser(os.environ.get("MAP_HOME") or "~/.map"))


def atomic_write_bytes(path: str, data: bytes) -> None:
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def atomic_write(path: str, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


@contextlib.contextmanager
def locked(folder: str):
    """Holds the repo folder's lock while its map changes, so two refreshes can't interleave."""
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, ".lock"), "a") as handle:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_UN)


def run(cmd: list, cwd=None, input_text=None, check=False) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(cmd, cwd=cwd, input=input_text, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, errors="replace")
    except FileNotFoundError as err:
        raise SetupProblem(f"{cmd[0]} is not installed or not on PATH") from err
    if check and proc.returncode != 0:
        raise MapError(f"{' '.join(cmd[:3])} failed ({proc.returncode}): {(proc.stderr or proc.stdout).strip()[:300]}")
    return proc


def git(cwd: str, *args: str, input_text=None) -> str:
    return run(["git", *args], cwd=cwd, input_text=input_text, check=True).stdout


def top_level(cwd: str) -> str:
    proc = run(["git", "rev-parse", "--show-toplevel"], cwd=cwd)
    if proc.returncode != 0:
        raise SetupProblem("map works on a git checkout, and this folder isn't in one.")
    return proc.stdout.strip()


def repo_id(checkout: str) -> str:
    """owner/name from the origin remote; local/<folder> when there is none."""
    proc = run(["git", "remote", "get-url", "origin"], cwd=checkout)
    match = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", proc.stdout.strip()) if proc.returncode == 0 else None
    if match:
        return f"{match.group(1)}/{match.group(2)}"
    return "local/" + os.path.basename(checkout.rstrip("/"))


def repo_home(checkout: str) -> str:
    """~/.map/<owner>__<name>/: facts shared by every worktree of the repo."""
    return os.path.join(map_home(), repo_id(checkout).replace("/", "__"))


def short_hash(text: str, n: int = 16) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]
