"""Breaks each check in a copy of the machine and confirms the tests fail. A mutation that survives is a check no test holds.

Run: python3 factory-machines/post/tests/mutations.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (file, exact text, replacement, what breaks)
MUTATIONS = [
    ("lib/post/check.py", "if (unit and key not in with_unit) or (not unit and number not in plain):", "if False:",
     "a number that is not in the source is accepted"),
    ("lib/post/check.py", "if occurrences and all(qualifiers) and not _qualified_in_clause(post, start):", "if False:",
     "a dropped \"up to\" is accepted"),
    ("lib/post/check.py", "    if source is None:\n        shown", "    if False:\n        shown",
     "numbers with no source to check are accepted"),
    ("lib/post/check.py", "if version and match.group(2) != version:", "if False:", "a title with the wrong version is accepted"),
    ("lib/post/check.py", "elif len(body[0]) > conf[\"tagline_max\"]:", "elif False:", "a long tagline is accepted"),
    ("lib/post/check.py", "if not line.startswith(glyph + \" \"):", "if False:", "another bullet glyph is accepted"),
    ("lib/post/check.py", "if len(text) > conf[\"bullet_max\"]:", "if False:", "a long bullet is accepted"),
    ("lib/post/check.py", "if not low <= len(bullets) <= high:", "if False:", "any number of bullets is accepted"),
    ("lib/post/check.py", "if closing and (not bullets or bullets[-1][2:].strip() != closing):", "if False:",
     "the closing bullet is optional"),
    ("lib/post/check.py", "if not body or body[-1] != want:", "if False:", "the changelog link is optional"),
    ("lib/post/check.py", "if MD_LINK.search(post):", "if False:", "Markdown links are accepted"),
    ("lib/post/check.py", "    if tags:\n", "    if False:\n", "hashtags are accepted"),
    ("lib/post/check.py", "if kind == \"release\" and EMOJI.search(post):", "if False:", "emoji in a release post are accepted"),
    ("lib/post/check.py", "if phrase and re.search(", "if False and re.search(", "a banned phrase is accepted"),
    ("lib/post/check.py", "if length > conf[\"length_max\"]:", "if False:", "a post over the length limit is accepted"),
    ("lib/post/check.py", "return len(URL.sub(\"x\" * URL_LENGTH, \"\\n\".join(lines)))", "return len(\"\\n\".join(lines))",
     "links count their full length"),
    ("lib/post/credits.py", "if not login or login.lower() in skip or login.endswith(\"[bot]\") or login.startswith(\"app/\"):",
     "if not login:", "maintainers and bots are thanked"),
    ("lib/post/credits.py", "names.append(f\"@{handle}\" if handle else login)", "names.append(login)",
     "X handles are not used"),
    ("lib/post/setup.py", "matches = [n for n in names() if repo and repo in (_raw(n).get(\"repos\") or [])]", "matches = []",
     "a setup that lists the repo is not used"),
    ("lib/post/setup.py", "if isinstance(conf[\"link\"], str) and conf[\"link\"] and \"{version}\" not in conf[\"link\"]:",
     "if False:", "a link with no version is accepted"),
    ("lib/post/setup.py", "and 1 <= bullets[0] <= bullets[1]):", "):", "bullets [9, 2] are accepted"),
    ("lib/post/setup.py", "out = [f\"config.toml: unknown key {k!r}\" for k in raw if k not in DEFAULTS]", "out = []",
     "an unknown setting is accepted"),
    ("lib/post/setup.py", "    if os.path.exists(path):\n        raise", "    if False:\n        raise",
     "a setup can be made over another"),
    ("lib/post/cli.py", "                return GATE\n            print(f\"OK (", "                return OK\n            print(f\"OK (",
     "post check passes a refused draft"),
    ("bin/post", "if newer:  #", "if False:  #", "an old python stops instead of using a newer one"),
    ("lib/post/check.py", "elif not body[0].endswith(\".\"):", "elif False:", "a tagline with no period is accepted"),
    ("lib/post/check.py", "if body and not is_bullet[0] and COMPARATIVE.search(body[0]) and not measured:", "if False:",
     "a tagline can claim a gain no bullet measures"),
    ("lib/post/check.py", "if COMPARATIVE.search(text) and not list(_tokens(text)):", "if False:",
     "\"faster\" with no number is accepted"),
    ("lib/post/check.py", "            if pattern.search(text):", "            if False:", "code, flags and function calls are accepted"),
    ("lib/post/check.py", "if gains and not any(u in (\"%\", \"×\") for _, u, _ in _tokens(number_text)):", "if False:",
     "a release post can skip every measured gain"),
    ("lib/post/check.py", "if banned.get(\"release_only\") and kind != \"release\":", "if False:",
     "a release-only phrase is banned everywhere"),
    ("lib/post/check.py", "    if len(note.strip()) > NOTE_MAX:", "    if False:", "a long note is accepted"),
    ("lib/post/check.py", "    if len(re.findall(r\"[.!?](?:\\s|$)\", note.strip())) > 1:", "    if False:",
     "a note of several sentences is accepted"),
    ("lib/post/check.py", "    if \"\\n\" in note.strip():", "    if False:", "a note of several lines is accepted"),
    ("lib/post/check.py", "(f\"\\n\\n{note.strip()}\" if note and note.strip() else \"\")", "\"\"",
     "the reply drops the note"),
    ("lib/post/cli.py", "+ (check.check_note(args.note) if args.note else [])", "+ []", "post check ignores the note's checks"),
]


def run_tests(machine: str) -> bool:
    proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", os.path.join(machine, "tests"), "-q"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=machine)
    return proc.returncode == 0


def main() -> int:
    survived = []
    for path, old, new, what in MUTATIONS:
        tmp = tempfile.mkdtemp(prefix="post-mut-")
        try:
            machine = os.path.join(tmp, "factory-machines", "post")
            shutil.copytree(MACHINE_DIR, machine, ignore=shutil.ignore_patterns("__pycache__"))
            target = os.path.join(machine, path)
            with open(target) as handle:
                text = handle.read()
            if text.count(old) != 1:
                print(f"STALE   {path}: the text to break is not there exactly once: {old[:60]!r}")
                survived.append(what)
                continue
            with open(target, "w") as handle:
                handle.write(text.replace(old, new))
            if run_tests(machine):
                print(f"SURVIVED  {what}")
                survived.append(what)
            else:
                print(f"caught    {what}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(MUTATIONS) - len(survived)}/{len(MUTATIONS)} mutations caught")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
