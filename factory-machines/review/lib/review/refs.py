"""References an answer gives as proof, and whether they point at something real.

  path:line          a line in the PR's worktree
  base:path:line     a line in main's worktree
  r12                run record 12
"""

from __future__ import annotations

import os
import re

FILE_LINE = re.compile(r"^(?:(base|head):)?([^\s:][^:]*):([0-9]+)$")
RECORD = re.compile(r"^r([0-9]+)$")
# References written inside free text, such as a list item's verdict.
INLINE_FILE_LINE = re.compile(r"(?<![\w/.:-])((?:base:|head:)?[\w./-]*[\w-]\.[\w]+:[0-9]+)")
INLINE_RECORD = re.compile(r"(?<![\w-])(r[0-9]+)(?![\w-])")


def _has_line(path: str, line: int) -> bool:
    if not os.path.isfile(path) or line < 1:
        return False
    with open(path, encoding="utf-8", errors="replace") as handle:
        for number, _ in enumerate(handle, start=1):
            if number == line:
                return True
    return False


def check_cite(ref, head_wt: str, base_wt: str) -> str | None:
    """None when ref is a file:line that exists, else why it is not."""
    if not isinstance(ref, str) or not ref.strip():
        return "an empty cite"
    ref = ref.strip()
    m = FILE_LINE.match(ref)
    if not m:
        return f"{ref!r} is not a cite; write path:line, or base:path:line for main"
    root = base_wt if m.group(1) == "base" else head_wt
    full = os.path.normpath(os.path.join(root, m.group(2)))
    if not full.startswith(os.path.normpath(root) + os.sep):
        return f"{ref}: the path leaves the worktree"
    if not _has_line(full, int(m.group(3))):
        return f"{ref}: {'main' if m.group(1) == 'base' else 'the PR'} has no such file and line"
    return None


def record_number(ref) -> int | None:
    m = RECORD.match(ref.strip()) if isinstance(ref, str) else None
    return int(m.group(1)) if m else None


def inline(text: str) -> tuple:
    """(file:line cites, run ids) written inside text."""
    text = text or ""
    return INLINE_FILE_LINE.findall(text), INLINE_RECORD.findall(text)
