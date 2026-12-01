"""The checkout's files as they are on disk: tracked, plus untracked files git doesn't ignore.

Each file's id is its git blob hash of the working-tree content, so facts are cached by content and shared by
every worktree. The fingerprint (commit plus every path and hash) says whether a map is still current.
"""

from __future__ import annotations

import hashlib
import os

from .base import git

def _split_z(text: str) -> list:
    return [x for x in text.split("\0") if x]


def files(checkout: str) -> dict:
    """{path: blob hash} for every file on disk that git tracks or would track."""
    out = {}
    for entry in _split_z(git(checkout, "ls-files", "-s", "-z")):
        meta, path = entry.split("\t", 1)
        mode, sha, _stage = meta.split()
        if mode == "160000":  # a submodule: not this repo's source
            continue
        out[path] = sha
    changed, gone = [], set()
    status = _split_z(git(checkout, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames"))
    for entry in status:
        code, path = entry[:2], entry[3:]
        if "D" in code and code[1] == "D" or code == "D ":
            gone.add(path)
        elif code == "??" or code[1] in "MT" or code[0] in "AM":
            if os.path.isfile(os.path.join(checkout, path)):
                changed.append(path)
    for path in gone:
        out.pop(path, None)
    if changed:
        shas = git(checkout, "hash-object", "--stdin-paths", input_text="\n".join(changed) + "\n").split()
        out.update(zip(changed, shas))
    return {p: s for p, s in out.items() if os.path.isfile(os.path.join(checkout, p))}


def head(checkout: str) -> str:
    try:
        return git(checkout, "rev-parse", "HEAD").strip()
    except Exception:  # a repo with no commits yet
        return "none"


def fingerprint(checkout: str, inventory: dict) -> str:
    h = hashlib.sha256()
    h.update(head(checkout).encode())
    for path in sorted(inventory):
        h.update(f"\n{path} {inventory[path]}".encode())
    return h.hexdigest()[:20]
