"""Language packs: what code, tests, definitions, and commands look like in each language."""

from __future__ import annotations

import glob
import os
import re

from .base import load_toml

PATTERNS = ("test_paths", "test_line", "def", "pub", "import", "bool_param", "debug_print", "sleep", "skip_test", "skipped", "passed")
ROLES = ("build", "format", "lint", "typecheck", "test")


def load_all(machine_dir: str) -> list:
    packs = []
    for path in sorted(glob.glob(os.path.join(machine_dir, "packs", "*.toml"))):
        raw = load_toml(path)
        pack = {"name": raw["name"], "detect": raw.get("detect", []), "extensions": raw.get("extensions", []),
                "comment": raw.get("comment", ""), "commands": raw.get("command", [])}
        for key in PATTERNS:
            pack[key] = re.compile(raw[key], re.M) if raw.get(key) else None
        packs.append(pack)
    return packs


def count(rx, text: str):
    """The total a test runner prints: the sum of every match's number, or the number of matches. None without a pattern."""
    if rx is None:
        return None
    total = 0
    for m in rx.finditer(text or ""):
        number = next((g for g in m.groups() if g), None) if m.groups() else None
        total += int(number) if number else 1
    return total


def detect(packs: list, root: str, files: list) -> list:
    """The packs this repo uses: a marker file at its root, or a changed file with the pack's extension.

    Packs with a marker come first, so the repo's own language picks the commands, not a language the change only touches.
    """
    exts = {os.path.splitext(f)[1] for f in files}
    marked = [p for p in packs if any(os.path.exists(os.path.join(root, d)) for d in p["detect"])]
    touched = [p for p in packs if p not in marked and exts & set(p["extensions"])]
    return marked + touched


def for_path(active: list, path: str):
    ext = os.path.splitext(path)[1]
    return next((p for p in active if ext in p["extensions"]), None)


def _usable(cmd: dict, root: str) -> bool:
    if any(not os.path.exists(os.path.join(root, f)) for f in cmd.get("exists", [])):
        return False
    mentions = cmd.get("mentions")
    if mentions:
        for name in mentions.get("files", []):
            path = os.path.join(root, name)
            if os.path.isfile(path):
                with open(path, encoding="utf-8", errors="replace") as handle:
                    if mentions.get("text", "") in handle.read():
                        return True
        return False
    return True


def commands(active: list, root: str) -> dict:
    """{role: command}: for each role, the first usable command of the first pack that has one."""
    found = {}
    for pack in active:
        for cmd in pack["commands"]:
            role = cmd.get("role")
            if role in ROLES and role not in found and _usable(cmd, root):
                found[role] = cmd["run"]
    return found
