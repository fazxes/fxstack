"""`map diff`: the functions and tests a change added, changed, or removed.

Both sides of the change are parsed the way `refresh` parses a file, with facts cached by content, so no fresh map
is needed. A function or test is changed when a line from its first line (`pub fn`, `def`, `test`, ...) through
its last was added, removed, or modified, on either side; doc comments and edits between declarations aren't
inside it. Declarations are matched across the sides by file, kind, and name with their containers. A type
declared inside a function, such as a test's fake, has its members under that function, without the line number
the index adds, so a member still matches after lines above it move. A function that moves to another file, or is
renamed, is removed and added.

The change is read as git reads it:
  map diff              the working tree, untracked files included, against HEAD
  map diff A            the working tree against A
  map diff A B, A..B    commit A against commit B
  map diff A...B        the merge base of A and B against B
"""

from __future__ import annotations

import collections
import os
import re

from . import engine, extract, packs
from .base import MapError, git, run

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
LOCAL = re.compile(r"@\d+")  # the "<scope>@<line>" the index gives a type declared inside a function


def _commit(checkout, rev):
    p = run(["git", "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"], cwd=checkout)
    if p.returncode != 0:
        raise MapError(f"{rev!r} isn't a commit here. Give a commit, branch, or tag, such as `map diff main`.")
    return p.stdout.strip()


def revisions(checkout, args):
    """(base commit, head commit or None for the working tree, a label for the header)."""
    if len(args) > 2:
        raise MapError("`map diff` takes at most two revisions: `map diff`, `map diff A`, `map diff A B`, `A..B`, or `A...B`")
    if len(args) == 2:
        a, b = (_commit(checkout, x) for x in args)
        return a, b, f"{args[0]} to {args[1]}"
    if not args:
        return _commit(checkout, "HEAD"), None, "HEAD to the working tree"
    spec = args[0]
    if "..." in spec:
        left, right = spec.split("...", 1)
        right_c = _commit(checkout, right or "HEAD")
        base = run(["git", "merge-base", _commit(checkout, left or "HEAD"), right_c], cwd=checkout)
        if base.returncode != 0:
            raise MapError(f"{left} and {right or 'HEAD'} have no merge base")
        return base.stdout.strip(), right_c, f"the merge base of {left or 'HEAD'} and {right or 'HEAD'} to {right or 'HEAD'}"
    if ".." in spec:
        left, right = spec.split("..", 1)
        return _commit(checkout, left or "HEAD"), _commit(checkout, right or "HEAD"), f"{left or 'HEAD'} to {right or 'HEAD'}"
    return _commit(checkout, spec), None, f"{spec} to the working tree"


def changed_lines(checkout, base, head):
    """{path: (old lines, new lines)} that the change touched. Untracked files count as wholly added (line 0)."""
    out = collections.defaultdict(lambda: (set(), set()))
    args = ["-c", "core.quotePath=false", "diff", "-U0", "--no-color", "--no-ext-diff", "--no-renames", base]
    old_path = path = None
    for line in git(checkout, *args, *([head] if head else []), "--").splitlines():
        if line.startswith("diff --git "):
            old_path = path = None
        elif path is None and line.startswith("--- "):
            old_path = None if line[4:] == "/dev/null" else line[6:]
        elif path is None and line.startswith("+++ "):
            path = old_path if line[4:] == "/dev/null" else line[6:]
            out[path]
        elif path is not None:
            m = HUNK.match(line)
            if m:
                a, b = int(m.group(1)), int(m.group(2) or 1)
                c, d = int(m.group(3)), int(m.group(4) or 1)
                out[path][0].update(range(a, a + b))
                out[path][1].update(range(c, c + d))
    if head is None:
        for p in git(checkout, "ls-files", "--others", "--exclude-standard", "-z").split("\0"):
            if p:
                out[p][1].add(0)
    return out


def _text(checkout, rev, path, notes):
    """The file's text on one side, or None where it doesn't exist (or isn't a regular file there)."""
    if rev is None:
        full = os.path.join(checkout, path)
        if not os.path.lexists(full):
            return None  # deleted in the working tree
        # Only a regular file at exactly this path: a symlink anywhere on the way (the file, or a folder replaced
        # by a link to somewhere else) would read outside the checkout.
        inside = os.path.realpath(full) == os.path.join(os.path.realpath(checkout), *path.split("/"))
        if not inside or not os.path.isfile(full):
            notes.append(f"{path}: not a regular file in the working tree, so map didn't read it")
            return None
        with open(full, "rb") as f:
            return f.read().decode("utf-8", "replace")
    mode = git(checkout, "ls-tree", rev, "--", path).split(" ", 1)[0]
    if not mode:
        return None
    if mode != "100644" and mode != "100755":
        notes.append(f"{path}: not a regular file at {rev[:9]}, so map didn't read it")
        return None
    return git(checkout, "show", f"{rev}:{path}")


def _decls(sg, lang, pack, path, text):
    """[(kind, name with containers, first line, last line)] for the functions and tests in text."""
    f = extract.facts(sg.SgRoot, lang, text, pack, path)
    rows = []
    for d in f["decls"]:
        if d["kind"] not in extract.FN_KINDS:
            continue
        if d["kind"] == "test" and d["start_byte"] == 0 and d["end_byte"] == len(text):
            continue  # a test file's whole-file test, which only gives its top-level calls a test to belong to
        container = LOCAL.sub("", d["container"])
        name = f'test "{d["name"]}"' if lang == "zig" and d["kind"] == "test" else d["name"]
        rows.append((d["kind"], f"{container}.{name}" if container else name,
                     text.count("\n", 0, d["start_byte"]) + 1, d["end"]))
    return rows, f["errors"]


def _keyed(rows):
    seen = collections.Counter()
    out = {}
    for row in sorted(rows, key=lambda r: r[2]):
        k = (row[0], row[1])
        out[k + (seen[k],)] = row
        seen[k] += 1
    return out


def cmd_diff(checkout, args):
    sg = engine.load()
    base, head, label = revisions(checkout, args.revisions)
    all_packs = packs.load_all()
    by_ext = packs.by_extension(all_packs)
    changed = changed_lines(checkout, base, head)
    notes, unread, results = [], [], []
    for path in sorted(changed):
        ext = os.path.splitext(path)[1]
        if ext == ".zig":
            lang, pack = "zig", None
        elif ext in by_ext:
            lang = by_ext[ext][0]
            pack = all_packs[lang]
        else:
            unread.append(path)
            continue
        old_lines, new_lines = changed[path]
        sides = {}
        for side, rev in (("before", base), ("after", head)):
            text = _text(checkout, rev, path, notes)
            if text is None:
                sides[side] = {}
                continue
            rows, errors = _decls(sg, lang, pack, path, text)
            if errors:
                notes.append(f"{path}: a syntax error {side} the change, at line {errors[0]}; "
                             "declarations around it may be missing")
            sides[side] = _keyed(rows)
        old, new = sides["before"], sides["after"]
        whole_new = 0 in new_lines
        # Zig test blocks read `test "name"`; a pack language's tests keep their names and say so in the label.
        tag = (lambda kind: ", test" if kind == "test" and lang != "zig" else "")
        for k, (kind, shown, first, last) in new.items():
            if k not in old:
                results.append((path, first, shown, "added" + tag(kind)))
            else:
                b = old[k]
                if whole_new or any(first <= n <= last for n in new_lines) or any(b[2] <= n <= b[3] for n in old_lines):
                    results.append((path, first, shown, "changed" + tag(kind)))
        for k, (kind, shown, first, last) in old.items():
            if k not in new:
                results.append((path, first, shown, f"removed{tag(kind)}, line {first} before the change"))
    print(f"map diff: {label} ({base[:9]}{' to ' + head[:9] if head else ''}), {len(changed)} files changed, "
          f"{len(changed) - len(unread)} in languages map reads")
    for path, first, shown, status in sorted(results, key=lambda r: (r[0], r[3].startswith("removed"), r[1])):
        print(f"{path}:{first}  {shown}  [{status}]")
    counts = collections.Counter(r[3].split(",")[0] for r in results)
    print(f"{len(results)} functions and tests: {counts['added']} added, {counts['changed']} changed, "
          f"{counts['removed']} removed")
    for n in notes:
        print(f"NOTE: {n}")
    if unread:
        shown = ", ".join(unread[:8]) + (f", and {len(unread) - 8} more" if len(unread) > 8 else "")
        print(f"NOTE: {len(unread)} changed files are in languages map doesn't read: {shown}")
    return 0
