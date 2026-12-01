"""What release needs from the system: its home folder, files, TOML, commands, git, HTTP, and a lock.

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
import urllib.request

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows: the lock works within one process only
    fcntl = None

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - depends on the interpreter
    tomllib = None

# 0 keep going, 1 a gate refused, 2 setup problem, 3 wait for the person.
OK, GATE, SETUP, WAIT = 0, 1, 2, 3


class ReleaseError(Exception):
    """A gate refused, with the sentence that says what to do."""


class SetupProblem(ReleaseError):
    """The machine or its setup can't run: a missing Python feature, broken TOML, an unknown setup."""


def release_home() -> str:
    """The one folder release keeps its setups and release state in: ~/.release, or RELEASE_HOME."""
    return os.path.abspath(os.path.expanduser(os.environ.get("RELEASE_HOME") or "~/.release"))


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
        # newline="" reads a file exactly as atomic_write wrote it: PR descriptions can carry \r\n, and
        # translating it would change the text, so an evidence file's hash would no longer match.
        with open(path, encoding="utf-8", errors="replace", newline="") as handle:
            return handle.read()
    except FileNotFoundError as err:
        raise ReleaseError(f"file not found: {path}") from err


def load_toml(path: str) -> dict:
    if tomllib is None:
        raise SetupProblem(f"release reads TOML, which needs Python 3.11 or newer; this is Python {sys.version.split()[0]}.")
    try:
        with open(path, "rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError as err:
        raise SetupProblem(f"file not found: {path}") from err
    except tomllib.TOMLDecodeError as err:
        raise SetupProblem(f"{path} is not valid TOML: {err}") from err


@contextlib.contextmanager
def locked(folder: str):
    """Holds the folder's lock while state changes, so two sessions can't move one release at once."""
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, ".lock"), "w") as handle:
        if fcntl is not None:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as err:
                raise ReleaseError(f"another session is changing this release ({folder}); wait for it to finish") from err
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_UN)


def have(command: str) -> bool:
    return shutil.which(command) is not None


def run(args, cwd=None, timeout=300) -> str:
    """Runs a command and returns its stdout. A missing command or a failure is a ReleaseError."""
    try:
        proc = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                              text=True, errors="replace")
    except FileNotFoundError as err:
        raise ReleaseError(f"command not found: {err.filename}") from err
    except subprocess.TimeoutExpired as err:
        raise ReleaseError(f"`{' '.join(args)}` timed out after {timeout} s") from err
    if proc.returncode != 0:
        detail = (proc.stderr.strip() or proc.stdout.strip())[:400]
        raise ReleaseError(f"`{' '.join(args)}` failed with exit code {proc.returncode}: {detail}")
    return proc.stdout


def git(cwd: str, *args, timeout=300) -> str:
    return run(["git", "-C", cwd, *args], timeout=timeout)


def top_level(cwd: str) -> str:
    try:
        return git(cwd, "rev-parse", "--show-toplevel").strip()
    except ReleaseError as err:
        raise ReleaseError(f"{cwd} is not inside a git checkout; run release from the repo you release") from err


def repo_id(checkout: str) -> str:
    """owner/name from the origin remote, or '' when there is none."""
    try:
        url = git(checkout, "remote", "get-url", "origin").strip().rstrip("/")
    except ReleaseError:
        return ""
    url = url[:-4] if url.endswith(".git") else url
    match = re.search(r"[:/]([^/:]+)/([^/:]+)$", url)
    return f"{match.group(1)}/{match.group(2)}" if match else ""


def http_get(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "release-check"})
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - the setup names the URL
        return response.read().decode("utf-8", "replace")
