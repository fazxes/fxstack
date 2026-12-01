"""The changelog entry: the check it must pass before the person sees it, and the edits the cut makes.

An entry is "## <version>", one bold summary paragraph, then "### <section>" headings from the setup, each with
"- " bullets that are plain sentences. The check also refuses PR numbers, commit hashes, mentions, a misspelled
product name, banned phrases, numbers the evidence doesn't back, and any merged PR left unaccounted for.
"""

from __future__ import annotations

import re

from . import numbers
from .base import ReleaseError

PR_REF = re.compile(r"(?<![\w&/])#\d+\b")
HASH = re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b")
MENTION = re.compile(r"(?<![\w.])@[A-Za-z0-9][\w-]*")
CODE = re.compile(r"`[^`\n]*`")
AI_CREDIT = re.compile(r"co-authored-by|generated (?:with|by)|(?:written|made|built) (?:with|by) (?:ai|an? llm|claude|chatgpt|codex)"
                       r"|ai[- ]assisted|assisted by (?:ai|an? llm)", re.I)
REASON_MIN = 12


def _structure(lines, version, conf, problems):
    """Returns (summary, [(section, [bullets])]) and adds every shape problem."""
    if not lines or lines[0].strip() != f"## {version}":
        problems.append(f"the first line must be \"## {version}\"")
    rest = lines[1:]
    while rest and not rest[0].strip():
        rest = rest[1:]
    summary = ""
    if rest and rest[0].strip().startswith("**") and rest[0].strip().endswith("**") and len(rest[0].strip()) > 4:
        summary = rest[0].strip()[2:-2].strip()
        if len(summary) > conf["summary_max"]:
            problems.append(f"the summary is {len(summary)} characters; keep it to {conf['summary_max']}")
        rest = rest[1:]
    else:
        problems.append("the summary must be one bold paragraph right after the heading, as **...**")
        if rest and not rest[0].startswith(("### ", "- ")):
            rest = rest[1:]
    sections, current = [], None
    for line in rest:
        text = line.rstrip()
        if not text.strip():
            continue
        if text.startswith("### "):
            current = (text[4:].strip(), [])
            sections.append(current)
        elif text.startswith("- "):
            if current is None:
                problems.append(f"\"{text[:40]}\" comes before any ### section")
            else:
                current[1].append(text[2:].strip())
        else:
            problems.append(f"\"{text[:40]}\" is neither a ### section nor a - bullet; after the summary, write only those")
    seen = set()
    for name, bullets in sections:
        if name not in conf["sections"]:
            problems.append(f"section \"{name}\" isn't one of the setup's: {', '.join(conf['sections'])}")
        if name in seen:
            problems.append(f"section \"{name}\" is used twice; put its bullets under one heading")
        seen.add(name)
        if not bullets:
            problems.append(f"section \"{name}\" is empty; remove it")
        for bullet in bullets:
            if bullet.startswith("**"):
                problems.append(f"\"{bullet[:40]}\" starts with a bold name; write a plain sentence")
            if not bullet.rstrip(")\"'`").endswith("."):
                problems.append(f"\"{bullet[:40]}\" must end with a period")
            if len(bullet) > conf["bullet_max"]:
                problems.append(f"\"{bullet[:40]}...\" is {len(bullet)} characters; keep each bullet to {conf['bullet_max']}")
    return summary, sections


def _gains(text: str) -> bool:
    return any(unit in ("%", "×") for _, unit, _ in numbers.tokens(text))


def _hygiene(entry, conf, problems):
    prose = CODE.sub(" ", entry)
    for pattern, why in ((PR_REF, "no PR or issue numbers in public copy"), (HASH, "no commit hashes in public copy"),
                         (MENTION, "no mentions or contributor names in public copy")):
        for found in sorted(set(pattern.findall(prose))):
            problems.append(f"\"{found}\": {why}")
    for found in sorted(set(m.group(0) for m in AI_CREDIT.finditer(prose))):
        problems.append(f"\"{found}\": nothing in public copy credits AI or a tool")
    product = conf.get("product", "")
    if product:
        for found in sorted(set(re.findall(r"\b" + re.escape(product) + r"\b", prose, re.I))):
            if found != product:
                problems.append(f"\"{found}\": spell the product \"{product}\"")
    for banned in conf.get("banned", []):
        phrase = banned.get("phrase", "")
        if phrase and re.search(r"(?<![\w])" + re.escape(phrase) + r"(?![\w])", prose, re.I):
            why = f" ({banned['why']})" if banned.get("why") else ""
            problems.append(f"\"{phrase}\": use {banned.get('use', 'other words')} instead{why}")


def _coverage(prs, coverage, problems):
    numbers_ = {str(p["number"]): p for p in prs}
    included = 0
    for key, pr in numbers_.items():
        value = str(coverage.get(key, "")).strip()
        if not value:
            problems.append(f"PR {key} ({pr.get('title', '')[:50]}) has no coverage entry; mark it \"in\" or "
                            "\"out: <reason>\" in coverage.json")
        elif value == "in":
            included += 1
        elif value.startswith("out"):
            reason = value[3:].lstrip(":").strip()
            if len(reason) < REASON_MIN:
                problems.append(f"PR {key}: give a reason of at least {REASON_MIN} characters for leaving it out")
        else:
            problems.append(f"PR {key}: coverage must be \"in\" or \"out: <reason>\", not \"{value[:30]}\"")
    for key in coverage:
        if str(key) not in numbers_:
            problems.append(f"coverage names PR {key}, which isn't in this release")
    if numbers_ and not included:
        problems.append("at least one merged PR must be in the changelog")


def check(entry: str, version: str, conf: dict, evidence: str, prs: list, coverage: dict) -> list:
    """Every problem with the entry, as sentences. Empty when it can go to the person."""
    problems = []
    lines = entry.strip("\n").splitlines()
    for marker in conf["markers"]:
        if marker in entry:
            problems.append(f"remove the \"{marker}\" marker; the cut adds the markers to the file")
    summary, sections = _structure(lines, version, conf, problems)
    bullets = "\n".join(b for _, items in sections for b in items)
    if _gains(bullets) and not _gains(summary):
        problems.append("the summary must lead with at least one measured number (a % or ×) from the bullets")
    _hygiene(entry, conf, problems)
    problems += numbers.check("\n".join(lines[1:]), evidence)
    _coverage(prs, coverage, problems)
    return problems


def bump(text: str, pattern: str, version: str) -> str:
    """The version file with its one version replaced; anything but exactly one match is refused."""
    matches = list(re.finditer(pattern, text, re.M))
    if len(matches) != 1:
        raise ReleaseError(f"the version pattern must match exactly once in the version file; it matched {len(matches)} times")
    start, end = matches[0].span("version")
    return text[:start] + version + text[end:]


def insert(text: str, entry: str, markers: list) -> str:
    """The changelog file with the entry first, wrapped in the markers, and the markers gone from older entries."""
    start, end = markers
    kept = [line for line in text.splitlines() if line.strip() not in (start, end)]
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)) + "\n"
    lines = entry.strip("\n").splitlines()
    heading, body = lines[0], "\n".join(lines[1:]).strip("\n")
    block = f"{heading}\n\n{start}\n\n{body}\n\n{end}\n\n"
    at = re.search(r"^## ", cleaned, re.M)
    if at:
        return cleaned[:at.start()] + block + cleaned[at.start():]
    return cleaned.rstrip("\n") + "\n\n" + block
