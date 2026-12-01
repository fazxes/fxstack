"""What the review needs from the system: files, commands, git, its state, and locks. Standard library only."""

from __future__ import annotations

import contextlib
import datetime as _dt
import json
import os
import re
import subprocess
import sys
import tempfile
import threading

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows: locks work within one process only
    fcntl = None

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - depends on the interpreter
    tomllib = None

# 0 keep going, 1 a gate refused, 2 setup problem.
OK, GATE, SETUP = 0, 1, 2


class ReviewError(Exception):
    """A setup problem the person or the agent has to fix before the command can work."""


def review_home() -> str:
    """The one folder every review on this machine writes to: ~/.review, or REVIEW_HOME when it is set."""
    return os.path.abspath(os.path.expanduser(os.environ.get("REVIEW_HOME") or "~/.review"))


# ---------------------------------------------------------------- files and time


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def atomic_write(path: str, text: str) -> None:
    """Writes the whole file or nothing, so a crash never leaves half a state file."""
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
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def load_toml(path: str) -> dict:
    if tomllib is None:
        raise ReviewError(f"review reads TOML, which needs Python 3.11 or newer; this is Python {sys.version.split()[0]}. "
                          "Run it with a newer python3.")
    try:
        with open(path, "rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError as err:
        raise ReviewError(f"file not found: {path}") from err
    except tomllib.TOMLDecodeError as err:
        raise ReviewError(f"{path} is not valid TOML: {err}") from err


# ---------------------------------------------------------------- commands and git


def run_cmd(args, cwd=None, timeout=None, check=True):
    """Runs a command and returns (exit code, combined stdout and stderr)."""
    try:
        proc = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
                              text=True, errors="replace")
    except subprocess.TimeoutExpired as err:
        output = err.output if isinstance(err.output, str) else (err.output or b"").decode("utf-8", "replace")
        return 124, output + f"\n[review] command timed out after {timeout} s\n"
    except FileNotFoundError as err:
        if check:
            raise ReviewError(f"command not found: {err.filename}") from err
        return 127, str(err)
    if check and proc.returncode != 0:
        raise ReviewError(f"`{' '.join(args)}` failed with exit code {proc.returncode}:\n{proc.stdout.strip()}")
    return proc.returncode, proc.stdout


def git(cwd, *args, check=True, timeout=300) -> str:
    return run_cmd(["git", "-C", cwd, *args], check=check, timeout=timeout)[1]


def top_level(cwd: str) -> str:
    code, out = run_cmd(["git", "-C", cwd, "rev-parse", "--show-toplevel"], check=False)
    if code != 0:
        raise ReviewError(f"{cwd} is not inside a git checkout. Run review from inside the repo you want to review.")
    return out.strip()


def main_checkout(cwd: str) -> str:
    """The repo's main checkout, even when cwd is one of its worktrees."""
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.dirname(common) if os.path.basename(common) == ".git" else common


def repo_id(checkout: str) -> str:
    """owner/name from the origin remote's URL, or local/<folder> for a repo without one."""
    code, out = run_cmd(["git", "-C", checkout, "remote", "get-url", "origin"], check=False)
    url = out.strip().rstrip("/")
    url = url[:-4] if url.endswith(".git") else url
    match = re.search(r"[:/]([^/:]+)/([^/:]+)$", url) if code == 0 else None
    return f"{match.group(1)}/{match.group(2)}" if match else "local/" + os.path.basename(checkout)


def default_branch(checkout: str) -> str:
    """origin's default branch, such as origin/main or origin/master."""
    code, out = run_cmd(["git", "-C", checkout, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], check=False)
    return out.strip() if code == 0 and out.strip() else "origin/main"


def rev_parse(cwd: str, ref: str) -> str:
    code, out = run_cmd(["git", "-C", cwd, "rev-parse", "--verify", "--quiet", ref + "^{commit}"], check=False)
    if code != 0:
        raise ReviewError(f"{ref} is not a commit in {cwd}")
    return out.strip()


# ---------------------------------------------------------------- state and locks


_THREAD_LOCKS: dict = {}


@contextlib.contextmanager
def file_lock(path: str):
    """An exclusive lock on path, held by one holder at a time across threads and processes. Waits its turn."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _THREAD_LOCKS.setdefault(path, threading.Lock()):
        handle = open(path, "a+")
        try:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_EX)
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()


class Store:
    """One review's state: one JSON file in its folder, written whole, changed only under its own lock."""

    def __init__(self, folder: str, version: int):
        self.dir = folder
        self.version = version
        self.path = os.path.join(folder, "state.json")
        self.lock_path = os.path.join(folder, "lock")

    def load(self) -> dict:
        try:
            data = json.loads(read_text(self.path))
        except FileNotFoundError as err:
            raise ReviewError(f"{self.dir} has no state.json; it is not a review") from err
        except json.JSONDecodeError as err:
            raise ReviewError(f"{self.path} is not valid JSON ({err}). Do not edit it by hand.") from err
        if data.get("version") != self.version:
            raise ReviewError(f"{self.path} has state version {data.get('version')}; this review reads version {self.version}")
        return data

    def save(self, data: dict) -> None:
        atomic_write(self.path, json.dumps(data, indent=2, sort_keys=True) + "\n")

    def locked(self):
        """Every holder keeps the lock for a moment only, never while a command runs."""
        return file_lock(self.lock_path)
