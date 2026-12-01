"""The checks a post must pass before anyone sees it.

- A release post has the setup's shape: "<product> v<version>", a short tagline, a bounded number of short bullets
  that all use one glyph, the closing bullet, and the raw changelog link last.
- Every number in a post comes from the source (the changelog or brief), with its unit, and keeps a qualifier
  such as "up to" when the source always uses one.
- A release post says nothing a reader new to the product can't use: no code, flags, environment variables, or
  function calls in a bullet, and no "faster" or "smaller" without its number.
- When the source measures a gain (a % or ×), the release post quotes at least one.
- Nothing X shows badly: Markdown, hashtags, emoji in a release post, or a phrase the setup bans.
- The post fits the setup's length, counted as X counts it, with every link as 23 characters.
"""

from __future__ import annotations

import re

QUALIFIERS = ("up to", "about", "over", "under", "nearly", "roughly", "around", "approximately", "almost",
              "more than", "less than", "~")
URL = re.compile(r"https?://\S+")
VERSION = re.compile(r"(?<![\w.])v?(\d+\.\d+\.\d+)(?![\w.]*\d)")
BULLET_START = "•▪▫◽◾■□●○◦‣⁃-*·"
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
HASHTAG = re.compile(r"(?:^|\s)(#[A-Za-z]\w*)")
MD_LINK = re.compile(r"\[[^\]\n]+\]\([^)\s]+\)")
UNIT = r"%|×|x(?![A-Za-z])|MiB|MB|KiB|KB|GiB|GB|ms|µs|us(?![A-Za-z])"
NUMBER = re.compile(r"(?<![\w.\-])(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s?(" + UNIT + r"))?(?![\w])")
URL_LENGTH = 23
NEEDS_SPACE = {"MiB", "MB", "KiB", "KB", "GiB", "GB", "ms", "µs"}
NOTE_MAX = 160
COMPARATIVE = re.compile(r"\b(faster|quicker|slower|smaller|lighter|leaner|larger|bigger|less|fewer|cheaper)\b", re.I)
INTERNALS = [
    (re.compile(r"`"), "code formatting"),
    (re.compile(r"(?<![\w-])--[a-z]"), "a command-line flag"),
    (re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b"), "an environment variable"),
    (re.compile(r"\b\w+\(\)"), "a function call"),
]


def x_length(text: str) -> int:
    """Characters as X counts them: every link is 23, trailing spaces on a line don't count."""
    lines = [line.rstrip() for line in text.strip().splitlines()]
    return len(URL.sub("x" * URL_LENGTH, "\n".join(lines)))


def kind_of(text: str) -> str:
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return "release" if re.fullmatch(r"\S.* v\d+\.\d+\.\d+", first) else "other"


def source_version(source: str | None) -> str:
    match = VERSION.search(source or "")
    return match.group(1) if match else ""


def _unit(unit: str | None) -> str:
    if not unit:
        return ""
    return {"x": "×", "us": "µs"}.get(unit, unit)


def _tokens(text: str):
    """(number, unit, start) for each number in text, ignoring links and version numbers."""
    text = VERSION.sub(lambda m: " " * len(m.group(0)), URL.sub(lambda m: " " * len(m.group(0)), text))
    for match in NUMBER.finditer(text):
        yield match.group(1).replace(",", ""), _unit(match.group(2)), match.start()


def _show(number: str, unit: str) -> str:
    return number + (" " if unit in NEEDS_SPACE else "") + unit


def _qualifier_before(text: str, start: int) -> str:
    before = text[max(0, start - 16):start].lower().rstrip()
    return next((q for q in QUALIFIERS if before.endswith(q)), "")


def _qualified_in_clause(text: str, start: int) -> bool:
    """True when a qualifier comes earlier in the same line and sentence, as in "up to 4× larger (16 MiB)"."""
    line_start = text.rfind("\n", 0, start) + 1
    clause = re.split(r"[.;:!?](?:\s|$)", text[line_start:start].lower())[-1]
    return any(re.search(r"(?<![\w])" + re.escape(q) + r"(?![\w])", clause) if q != "~" else q in clause
               for q in QUALIFIERS)


def _numbers(post: str, source: str | None, problems: list) -> None:
    found = list(_tokens(post))
    if not found:
        return
    if source is None:
        shown = ", ".join(sorted({_show(n, u) for n, u, _ in found}))
        problems.append(f"the post has numbers ({shown}) but no source to check them against; "
                        "pass the changelog or brief with --source")
        return
    in_source = list(_tokens(source))
    with_unit = {(n, u) for n, u, _ in in_source}
    plain = {n for n, _, _ in in_source}
    seen = set()
    for number, unit, start in found:
        key = (number, unit)
        if key in seen:
            continue
        seen.add(key)
        if (unit and key not in with_unit) or (not unit and number not in plain):
            problems.append(f"{_show(number, unit)} is not in the source; every number must come from the "
                            "changelog or brief, with the same unit")
            continue
        occurrences = [s for n, u, s in in_source if n == number and (u == unit or not unit)]
        qualifiers = [_qualifier_before(source, s) for s in occurrences]
        if occurrences and all(qualifiers) and not _qualified_in_clause(post, start):
            problems.append(f"the source says \"{qualifiers[0]} {_show(number, unit)}\"; keep \"{qualifiers[0]}\" "
                            "in the post so the number stays true")


def _words(post: str, conf: dict, kind: str, problems: list) -> None:
    if MD_LINK.search(post):
        problems.append("Markdown links don't render on X; write the raw URL")
    if "**" in post or "__" in post:
        problems.append("Markdown bold doesn't render on X; write plain text")
    tags = HASHTAG.findall(URL.sub(" ", post))
    if tags:
        problems.append(f"hashtags ({', '.join(tags)}) don't belong in the post")
    if kind == "release" and EMOJI.search(post):
        problems.append("emoji don't belong in a release post")
    for banned in conf.get("banned", []):
        if banned.get("release_only") and kind != "release":
            continue
        phrase = banned.get("phrase", "")
        if phrase and re.search(r"(?<![\w])" + re.escape(phrase) + r"(?![\w])", post, re.I):
            why = f" ({banned['why']})" if banned.get("why") else ""
            problems.append(f"\"{phrase}\": use {banned.get('use', 'other words')} instead{why}")


def _release(lines: list, conf: dict, version: str, problems: list) -> None:
    product = conf.get("product", "")
    title = lines[0] if lines else ""
    match = re.fullmatch(r"(\S.*?) v(\d+\.\d+\.\d+)", title)
    if not match:
        problems.append(f"the first line must be \"{product or '<product>'} v<version>\", not \"{title}\"")
    else:
        if product and match.group(1) != product:
            problems.append(f"the first line must name the product as \"{product}\", not \"{match.group(1)}\"")
        if version and match.group(2) != version:
            problems.append(f"the first line says v{match.group(2)}, but the source is {version}")
        version = version or match.group(2)
    body = [line for line in lines[1:] if line]
    glyph = conf.get("glyph", "•")
    is_bullet = [bool(line) and line[0] in BULLET_START and line[1:2] == " " for line in body]
    if not body or is_bullet[0]:
        problems.append("a tagline is required on the line after the first")
    elif len(body[0]) > conf["tagline_max"]:
        problems.append(f"the tagline is {len(body[0])} characters; keep it to {conf['tagline_max']}")
    elif not body[0].endswith("."):
        problems.append("the tagline must end with a period")
    bullets = [line for line, b in zip(body, is_bullet) if b]
    measured = [b for b in bullets if any(u in ("%", "×") for _, u, _ in _tokens(b))]
    if body and not is_bullet[0] and COMPARATIVE.search(body[0]) and not measured:
        problems.append("the tagline claims a gain, but no bullet gives its number")
    for line in bullets:
        text = line[2:].strip()
        if COMPARATIVE.search(text) and not list(_tokens(text)):
            problems.append(f"\"{text[:40]}\" says \"{COMPARATIVE.search(text).group(0)}\" with no number; "
                            "give the measured number from the source, or cut the line")
        for pattern, what in INTERNALS:
            if pattern.search(text):
                problems.append(f"\"{text[:40]}\" has {what}; a release bullet says what the reader gains, not how")
    for line in bullets:
        if not line.startswith(glyph + " "):
            problems.append(f"\"{line[:30]}\" starts with \"{line[0]}\"; use the setup's bullet glyph \"{glyph}\"")
        text = line[2:].strip()
        if len(text) > conf["bullet_max"]:
            problems.append(f"the bullet \"{text[:40]}...\" is {len(text)} characters; keep each to {conf['bullet_max']}")
    low, high = conf["bullets"]
    if not low <= len(bullets) <= high:
        problems.append(f"{len(bullets)} bullets; use {low} to {high}")
    closing = conf.get("closing", "")
    if closing and (not bullets or bullets[-1][2:].strip() != closing):
        problems.append(f"the last bullet must be \"{closing}\"")
    link = conf.get("link", "")
    if link and version:
        want = link.format(version=version)
        if not body or body[-1] != want:
            problems.append(f"the post must end with the changelog link {want}, on its own line")


def check(post: str, source: str | None, conf: dict, kind: str | None = None) -> list:
    """Every problem with the post, as sentences. Empty when the post can go out."""
    lines = [line.rstrip() for line in post.strip().splitlines()]
    kind = kind or kind_of(post)
    problems = []
    if kind == "release":
        _release(lines, conf, source_version(source), problems)
        number_text = "\n".join(lines[1:])  # the title's version is not a claim
    else:
        number_text = "\n".join(lines)
    _numbers(number_text, source, problems)
    if kind == "release" and source is not None:
        gains = sorted({_show(n, u) for n, u, _ in _tokens(source) if u in ("%", "×")})
        if gains and not any(u in ("%", "×") for _, u, _ in _tokens(number_text)):
            problems.append(f"the source measures gains ({', '.join(gains[:4])}{', ...' if len(gains) > 4 else ''}); "
                            "lead with at least one")
    _words("\n".join(lines), conf, kind, problems)
    length = x_length(post)
    if length > conf["length_max"]:
        problems.append(f"the post is {length} characters as X counts them (links count {URL_LENGTH}); "
                        f"the limit is {conf['length_max']}")
    return problems


def check_note(note: str) -> list:
    """A note to the person goes under the post: one sentence, short, only when something couldn't be done."""
    if "\n" in note.strip():
        return ["the note must be one line"]
    if len(note.strip()) > NOTE_MAX:
        return [f"the note is {len(note.strip())} characters; keep it to {NOTE_MAX}, one sentence"]
    if len(re.findall(r"[.!?](?:\s|$)", note.strip())) > 1:
        return ["the note must be one sentence"]
    return []


def reply(post: str, note: str | None) -> str:
    """The exact reply: the post in one plain-text block, then the note, if any."""
    return "```text\n" + "\n".join(line.rstrip() for line in post.strip().splitlines()) + "\n```" + \
        (f"\n\n{note.strip()}" if note and note.strip() else "")
