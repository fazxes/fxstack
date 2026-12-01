"""The parsing engine: ast-grep-py, pinned, installed per Python version under ~/.map/engine/.

Its wheels are built for one Python version each, so the folder is py<major>.<minor>. MAP_ENGINE names another
folder (tests use it). Nothing is downloaded without `--yes`.
"""

from __future__ import annotations

import os
import shutil
import sys

from .base import SetupProblem, Wait, map_home, run

def _pin() -> str:
    """The pinned engine from the machine's requirements.txt, the one place the version is written."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "requirements.txt")
    with open(path, encoding="utf-8") as f:
        return next(line.strip() for line in f if line.strip().startswith("ast-grep-py=="))


PIN = _pin()
VERSION = PIN.split("==")[1]


def engine_dir() -> str:
    if os.environ.get("MAP_ENGINE"):
        return os.path.abspath(os.path.expanduser(os.environ["MAP_ENGINE"]))
    return os.path.join(map_home(), "engine", f"py{sys.version_info[0]}.{sys.version_info[1]}")


def install_command() -> str:
    return "map engine install --yes"


def load():
    """Imports ast_grep_py from the engine folder, or explains how to install it."""
    folder = engine_dir()
    if not os.path.isdir(os.path.join(folder, "ast_grep_py")):
        raise SetupProblem(
            f"The parsing engine isn't installed for Python {sys.version_info[0]}.{sys.version_info[1]} "
            f"(looked in {folder}). Run `{install_command()}`: it downloads {PIN} from PyPI into that folder.")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import ast_grep_py  # noqa: F401  (raises when the wheel doesn't match this Python)
    found = installed_version(folder)
    if found != VERSION:
        raise SetupProblem(f"{folder} holds ast-grep-py {found}, but map is tested with {VERSION}. "
                           f"Remove that folder and run `{install_command()}`.")
    return ast_grep_py


def installed_version(folder: str) -> str:
    for name in os.listdir(folder):
        if name.startswith("ast_grep_py-") and name.endswith(".dist-info"):
            return name[len("ast_grep_py-"):-len(".dist-info")]
    return "unknown"


def install(yes: bool) -> str:
    folder = engine_dir()
    if os.path.isdir(os.path.join(folder, "ast_grep_py")):
        return f"The engine is already installed: {folder}"
    if not yes:
        raise Wait(f"map needs its parsing engine, {PIN} (about 45 MB), from PyPI, installed into {folder}. "
                   f"Ask the person, and if they agree, run `{install_command()}`.")
    parent = os.path.dirname(folder)
    os.makedirs(parent, exist_ok=True)
    tmp = folder + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    # Isolated (-I), from a folder map owns: agreeing to download the engine must never run a pip.py, or
    # any other module, from the checkout map was started in.
    proc = run([sys.executable, "-I", "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                "--target", tmp, PIN], cwd=parent)
    if proc.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        raise SetupProblem(f"pip couldn't install {PIN}: {(proc.stderr or proc.stdout).strip()[:400]}")
    os.replace(tmp, folder)
    return f"Installed {PIN} into {folder}"


def has_language(sg, name: str) -> bool:
    """Whether the engine has this grammar. An unknown one panics inside the engine, which Python raises as a
    BaseException, so it's caught here and nowhere else."""
    try:
        sg.SgRoot("", name)
        return True
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException:  # pyo3's PanicException
        return False
