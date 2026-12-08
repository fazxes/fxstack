"""Language packs: what code, tests, definitions, and commands look like in each language."""

from __future__ import annotations

import glob
import os
import re

from .base import load_toml

PATTERNS = ("test_paths", "test_line", "def", "pub", "import", "bool_param", "debug_print", "sleep", "skip_test", "skipped", "passed",
            "cached")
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


def compare_test_counts(pack: dict, head_log: str, base_log: str) -> tuple:
    """Compares the passed and skipped counts of one test command on the PR and on main: (notes, broke, unclear).

    A step that reused an earlier run (the pack's `cached` pattern) prints no counts, so its tests are missing from
    that side's totals, and the two totals do not count the same tests. Then no difference is read from them, in
    either direction: the counts are named as not comparable instead, so a cached step on one side is never a
    newly skipped test, and a real new skip is never hidden behind it.
    """
    counts = {side: (count(pack["passed"], log), count(pack["skipped"], log)) for side, log in (("head", head_log), ("base", base_log))}
    notes = [f"passed and skipped: PR {counts['head'][0]} and {counts['head'][1]}, main {counts['base'][0]} and {counts['base'][1]}"]
    cached = {side: count(pack.get("cached"), log) or 0 for side, log in (("head", head_log), ("base", base_log))}
    if cached["head"] or cached["base"]:
        notes.append(f"test steps that reused an earlier run, whose tests these totals leave out: PR {cached['head']}, main {cached['base']}")
        return notes, [], ["the test counts, since some test steps reused an earlier run; run the test command with no reused results on both sides"]
    broke = []
    if None not in (counts["head"][1], counts["base"][1]) and counts["head"][1] > counts["base"][1]:
        broke.append(f"{counts['head'][1] - counts['base'][1]} newly skipped tests")
    return notes, broke, []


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
