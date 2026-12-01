"""Checks on the words the model writes: real length, and no vague phrases."""

from __future__ import annotations

import re

# Phrases that sound like a finding but say nothing a reader can check.
VAGUE = (
    "should work", "should be fine", "looks fine", "looks good", "looks ok", "seems fine", "seems ok",
    "probably", "seems", "i think", "i believe", "i guess", "etc.", "etc", "and so on", "maybe",
    "might be fine", "not sure", "in general", "generally fine", "as expected", "nothing special",
    "standard stuff", "tbd", "to be decided", "n/a for now", "obviously", "clearly fine",
)
_VAGUE_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(p) for p in sorted(VAGUE, key=len, reverse=True)) + r")(?![A-Za-z])", re.I)


def vague_phrases(text: str) -> list:
    """The vague phrases in text, lower case, in order."""
    return [m.group(1).lower() for m in _VAGUE_RE.finditer(text or "")]


def check_text(where: str, value, min_len: int, problems: list) -> None:
    """Adds a problem when value is not a string of at least min_len characters, or has a vague phrase."""
    if not isinstance(value, str) or len(value.strip()) < min_len:
        problems.append(f"{where}: write at least {min_len} characters")
        return
    found = vague_phrases(value)
    if found:
        problems.append(f"{where}: vague phrase {found[0]!r}; say exactly what is true and how you know")
