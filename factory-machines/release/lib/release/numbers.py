"""Numbers in public copy: find them with their units, and check them against the evidence.

The same rules as the post machine's check, kept here so this machine installs on its own.
"""

from __future__ import annotations

import re

QUALIFIERS = ("up to", "about", "over", "under", "nearly", "roughly", "around", "approximately", "almost",
              "more than", "less than", "~")
URL = re.compile(r"https?://\S+")
VERSION = re.compile(r"(?<![\w.])v?(\d+\.\d+\.\d+)(?![\w.]*\d)")
UNIT = r"%|×|x(?![A-Za-z])|MiB|MB|KiB|KB|GiB|GB|ms|µs|us(?![A-Za-z])"
NUMBER = re.compile(r"(?<![\w.\-])(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s?(" + UNIT + r"))?(?![\w])")
NEEDS_SPACE = {"MiB", "MB", "KiB", "KB", "GiB", "GB", "ms", "µs"}


def _unit(unit):
    return {"x": "×", "us": "µs"}.get(unit, unit) if unit else ""


def tokens(text: str):
    """(number, unit, start) for each number in text, ignoring links and version numbers."""
    text = VERSION.sub(lambda m: " " * len(m.group(0)), URL.sub(lambda m: " " * len(m.group(0)), text))
    for match in NUMBER.finditer(text):
        yield match.group(1).replace(",", ""), _unit(match.group(2)), match.start()


def show(number: str, unit: str) -> str:
    return number + (" " if unit in NEEDS_SPACE else "") + unit


def _qualifier_before(text: str, start: int) -> str:
    before = text[max(0, start - 16):start].lower().rstrip()
    return next((q for q in QUALIFIERS if before.endswith(q)), "")


def _qualified_in_clause(text: str, start: int) -> bool:
    line_start = text.rfind("\n", 0, start) + 1
    clause = re.split(r"[.;:!?](?:\s|$)", text[line_start:start].lower())[-1]
    return any(re.search(r"(?<![\w])" + re.escape(q) + r"(?![\w])", clause) if q != "~" else q in clause
               for q in QUALIFIERS)


def check(text: str, evidence: str) -> list:
    """Every number in text not backed by the evidence, or stripped of a qualifier the evidence always uses."""
    problems = []
    found = list(tokens(evidence))
    with_unit = {(n, u) for n, u, _ in found}
    plain = {n for n, _, _ in found}
    for number, unit, start in tokens(text):  # every occurrence: a qualified summary can't cover a bare bullet
        key = (number, unit)
        if (unit and key not in with_unit) or (not unit and number not in plain):
            message = (f"{show(number, unit)} is not in the evidence; every number must come from a merged PR's "
                       "description or a `release measure` output, with the same unit")
        else:
            occurrences = [s for n, u, s in found if n == number and (u == unit or not unit)]
            qualifiers = [_qualifier_before(evidence, s) for s in occurrences]
            if not (occurrences and all(qualifiers) and not _qualified_in_clause(text, start)):
                continue
            message = (f"the evidence says \"{qualifiers[0]} {show(number, unit)}\"; keep \"{qualifiers[0]}\" "
                       "so the number stays true")
        if message not in problems:
            problems.append(message)
    return problems
