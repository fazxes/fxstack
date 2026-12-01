"""What post needs from the system: its home folder, files, TOML, and commands. Standard library only."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - depends on the interpreter
    tomllib = None

# 0 keep going, 1 a gate refused, 2 setup problem.
OK, GATE, SETUP = 0, 1, 2


class PostError(Exception):
    """A setup problem the person or the agent has to fix before the command can work."""


def post_home() -> str:
    """The one folder post reads its setups from: ~/.post, or POST_HOME when it is set."""
    return os.path.abspath(os.path.expanduser(os.environ.get("POST_HOME") or "~/.post"))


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
        raise PostError(f"file not found: {path}") from err


def load_toml(path: str) -> dict:
    if tomllib is None:
        raise PostError(f"post reads TOML, which needs Python 3.11 or newer; this is Python {sys.version.split()[0]}.")
    try:
        with open(path, "rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError as err:
        raise PostError(f"file not found: {path}") from err
    except tomllib.TOMLDecodeError as err:
        raise PostError(f"{path} is not valid TOML: {err}") from err


def run_cmd(args, cwd=None, timeout=120):
    """Runs a command and returns its stdout; a missing command or a failure is a setup problem."""
    try:
        proc = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                              text=True, errors="replace")
    except FileNotFoundError as err:
        raise PostError(f"command not found: {err.filename}") from err
    except subprocess.TimeoutExpired as err:
        raise PostError(f"`{' '.join(args)}` timed out after {timeout} s") from err
    if proc.returncode != 0:
        raise PostError(f"`{' '.join(args)}` failed with exit code {proc.returncode}: {proc.stderr.strip()[:300]}")
    return proc.stdout


def repo_id(cwd: str) -> str:
    """owner/name from the origin remote of the git checkout at cwd, or '' outside a checkout."""
    try:
        url = run_cmd(["git", "-C", cwd, "remote", "get-url", "origin"]).strip().rstrip("/")
    except PostError:
        return ""
    url = url[:-4] if url.endswith(".git") else url
    match = re.search(r"[:/]([^/:]+)/([^/:]+)$", url)
    return f"{match.group(1)}/{match.group(2)}" if match else ""
