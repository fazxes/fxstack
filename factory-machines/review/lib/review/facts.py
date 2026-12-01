"""Facts about a change, found from its diff, and the lists the agent must answer item by item.

Facts decide which questions apply. Lists are things the script found that each
need a verdict, such as every new function, or every caller of a changed one.
Every fact is a plain pattern match or a count, so the same diff always gives
the same facts.
"""

from __future__ import annotations

import os
import re
import subprocess

from . import packs as packs_mod

MAX_LINES = 400  # changed lines outside tests past which 4c asks why the change cannot be split
DOC_EXT = {".md", ".mdx", ".markdown", ".txt", ".rst", ".adoc"}
CODE_EXT = {".c", ".h", ".cc", ".cpp", ".hpp", ".java", ".kt", ".swift", ".rb", ".sh", ".bash", ".lua", ".cs",
            ".php", ".m", ".scala", ".ex", ".exs", ".dart", ".sql"}
DEP_FILES = {"package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb",
             "Cargo.toml", "Cargo.lock", "go.mod", "go.sum", "pyproject.toml", "poetry.lock", "uv.lock",
             "requirements.txt", "build.zig.zon", "Gemfile", "Gemfile.lock", "pom.xml", "build.gradle",
             "build.gradle.kts"}
GENERIC_TEST = re.compile(r"(^|/)(tests?|spec|__tests__)/|[._-](test|spec)\.\w+$|(^|/)test_")

RX = {
    "bug_title": re.compile(r"^\s*(fix|bugfix|hotfix)\b", re.I),
    "outside_input": re.compile(r"read(All|ToEnd|File|Line)?\w*\(|openFile|\bopen\(|fs\.read|stdin|argv|\bargs\(|getenv|"
                                r"environ|request|fetch\(|http|socket|recv|json\.(parse|load)|JSON\.parse|parseFrom|"
                                r"deserializ|unmarshal|decode", re.I),
    "parser": re.compile(r"pars|decod|lexer|tokeni|deseriali|unmarshal", re.I),
    "net_proc_fs": re.compile(r"http|socket|fetch\(|connect\(|request\(|spawn|\bexec|subprocess|Popen|Child|"
                              r"unlink|rename|mkdir|createFile|openFile|writeFile|\bfs\.|std\.fs|\bDir\b|\bFile\b"),
    "concurrency": re.compile(r"Thread|thread::|\bspawn\(|\basync\b|\bawait\b|[Mm]utex|RwLock|\block\w*\(|\bunlock\(|atomic|Atomic|"
                              r"goroutine|go func|\bchan\b|Promise\.all|channel|Condition|WaitGroup|[Ss]emaphore"),
    "auth": re.compile(r"\b(auth|oauth|login|logout|token|credential|password|passwd|permission|secret|apikey|"
                       r"api_key|acl|rbac)\w*", re.I),
    "saved_path": re.compile(r"migrat|schema|persist|storage|session|\.sql$|(^|/)db/|database", re.I),
    "saved_line": re.compile(r"\b(migrat\w*|schema_?version|serializ\w*|persist\w*)", re.I),
    "user_facing_path": re.compile(r"(^|/)(cli|cmd|commands?|ui|tui|views?|components?|pages?|screens?|help|templates?)(/|\.|_)|"
                                   r"(^|/)(README|docs?/)", re.I),
    "ui_path": re.compile(r"(^|/)(ui|tui|views?|components?|pages?|screens?|widgets?)(/|\.|_)|\.(tsx|jsx|vue|svelte|html|css|scss)$", re.I),
    "platform": re.compile(r"\b(builtin\.os|target\.os|sys\.platform|process\.platform|runtime\.GOOS|target_os|_WIN32|"
                           r"__APPLE__|__linux__|darwin|windows|macos|freebsd)\b", re.I),
    "claim": re.compile(r"\b(faster|slower|smaller|quicker|reduc\w*|improv\w*|more reliable|speed\w*|"
                        r"\d+(\.\d+)?\s?(%|x|ms|kb|mb|gb))(?!\w)", re.I),
    "flag": re.compile(r"[\"'](--[a-z][a-z0-9-]+)[\"']"),
    "env": re.compile(r"(?:getenv|environ(?:\.get)?|process\.env|env::var|os\.Getenv|getEnvVar\w*|EnvMap\.get)\W{1,3}([A-Z][A-Z0-9_]{2,})"),
    "secret": re.compile(r"(?i)(api[_-]?key|secret|token|password|passwd|bearer)\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']|"
                         r"sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}"),
    "number": re.compile(r"(?<![\w.$])(-?\d+(?:\.\d+)?)(?![\w.])"),
    "url": re.compile(r"https?://[^\s\"'`)]+"),
    "path_lit": re.compile(r"[\"']((?:~|/)[\w.-]+(?:/[\w.-]+)+)[\"']"),
    "named_const": re.compile(r"^\s*(?:pub\s+|export\s+)?(?:const|let|var|final|static|#define)\s+\w+\s*[:=]|^\s*[A-Z][A-Z0-9_]{2,}\s*[:=]"),
    "string": re.compile(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'"),
    "todo": re.compile(r"\b(TODO|FIXME|XXX)\b"),
    "todo_owned": re.compile(r"#\d+|https?://|\b(TODO|FIXME|XXX)\s*\([\w@.-]+\)"),
    "code_like": re.compile(r"[;{]\s*$|\)\s*$|\s=\s.*\("),
    "mermaid": re.compile(r"```mermaid\b"),
}
GENERIC_NAMES = {"data", "info", "manager", "helper", "util", "utils", "handle", "process", "do"}
CAP = {"new_units": 60, "callers": 40, "practice_flags": 60, "per_rule": 12}


def _git(cwd: str, *args) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, errors="replace").stdout


def parse_diff(diff: str) -> dict:
    """{path: {"added": [(line, text)], "removed": [text], "hunks": [new_start]}} from a -U0 diff."""
    files, cur, old, new_line = {}, None, None, 0
    for line in diff.splitlines():
        if line.startswith("--- "):
            old = line[6:] if line.startswith("--- a/") else None
        elif line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else old
            files.setdefault(cur, {"added": [], "removed": [], "hunks": []})
        elif line.startswith("@@") and cur:
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", line)
            new_line = int(m.group(1)) if m else 0
            files[cur]["hunks"].append(new_line)
        elif cur and line.startswith("+"):
            files[cur]["added"].append((new_line, line[1:]))
            new_line += 1
        elif cur and line.startswith("-"):
            files[cur]["removed"].append(line[1:])
    return files


def _def_name(pack, text: str):
    if not pack or not pack["def"]:
        return None
    m = pack["def"].match(text)
    return next((g for g in m.groups() if g), None) if m else None


def _words(name: str) -> set:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).replace("_", " ")
    return {w.lower() for w in spaced.split()}


def _strip_strings(text: str) -> str:
    return RX["string"].sub('""', text)


class Change:
    """One change: its files, lines, and the packs for its languages."""

    def __init__(self, checkout, base, head, head_wt, base_wt, pr, active):
        self.head_wt, self.base_wt, self.pr, self.active = head_wt, base_wt, pr, active
        self.status = {}
        for row in _git(checkout, "diff", "--name-status", "-M", base, head).splitlines():
            parts = row.split("\t")
            if len(parts) >= 2:
                self.status[parts[-1]] = parts[0][0]
        self.diff = parse_diff(_git(checkout, "diff", "-U0", "--no-color", "--no-ext-diff", base, head))
        self.base, self.checkout = base, checkout

    def pack(self, path):
        return packs_mod.for_path(self.active, path)

    def is_doc(self, path) -> bool:
        base = os.path.basename(path).upper()
        return (os.path.splitext(path)[1].lower() in DOC_EXT or path.startswith("docs/")
                or base.startswith(("LICENSE", "CHANGELOG", "NOTICE")))

    def is_test(self, path) -> bool:
        pack = self.pack(path)
        if pack and pack["test_paths"] and pack["test_paths"].search(path):
            return True
        return bool(GENERIC_TEST.search(path))

    def is_generated(self, path) -> bool:
        return (os.path.basename(path) in DEP_FILES and path.endswith(("lock", ".lock", ".lockb", ".sum", "lock.json", ".yaml"))
                or "/vendor/" in path or path.startswith(("vendor/", "dist/")) or ".min." in path)

    def is_code(self, path) -> bool:
        return bool(self.pack(path)) or os.path.splitext(path)[1] in CODE_EXT

    def prod_files(self):
        return [p for p in self.status if self.is_code(p) and not self.is_test(p) and not self.is_generated(p)]

    def added(self, path):
        return self.diff.get(path, {}).get("added", [])

    def head_lines(self, path) -> list:
        full = os.path.join(self.head_wt, path)
        if not os.path.isfile(full):
            return []
        with open(full, encoding="utf-8", errors="replace") as handle:
            return handle.read().splitlines()

    def uses_elsewhere(self, name: str, path: str) -> int:
        out = _git(self.head_wt, "grep", "-l", "-w", "-F", "-e", name)
        return len([f for f in out.splitlines() if f and f != path])


NEAR = 25  # lines of the PR's code on each side of a change that count as the code the change sits in


def _any_line(change: Change, rx, prod_only=True, near=0) -> bool:
    """True when a line the change adds or removes matches rx. With near, a line of the PR's file that many
    lines from a change counts too: a change that edits code next to a lock is concurrent code, even when the
    change adds no lock of its own."""
    files = change.prod_files() if prod_only else list(change.status)
    for p in files:
        d = change.diff.get(p, {})
        if any(rx.search(text) for _, text in d.get("added", [])) or any(rx.search(text) for text in d.get("removed", [])):
            return True
        if near:
            lines = change.head_lines(p)
            spots = [n for n, _ in d.get("added", [])] + d.get("hunks", [])
            if any(rx.search(lines[i]) for n in spots for i in range(max(0, n - 1 - near), min(len(lines), n + near))):
                return True
    return False


def _indent(text: str) -> int:
    return len(text) - len(text.lstrip())


def _block_end(lines: list, i: int) -> int:
    """The last line of the block that starts at line i: its closing brace at the same indent, or i itself."""
    if not lines[i].rstrip().endswith("{"):
        return i
    for j in range(i + 1, len(lines)):
        if lines[j].strip().startswith("}") and _indent(lines[j]) <= _indent(lines[i]):
            return j
    return len(lines) - 1


def test_code_lines(change: Change, path: str) -> set:
    """0-based lines of a product file that are test code: inside test blocks, or in helpers only those tests use."""
    pack, lines = change.pack(path), change.head_lines(path)
    if not pack or not pack["test_line"]:
        return set()
    test = set()
    for i, text in enumerate(lines):
        if pack["test_line"].search(text):
            test.update(range(i, _block_end(lines, i) + 1))
    if not test:
        return test
    for i, text in enumerate(lines):
        name = _def_name(pack, text)
        if not name or _indent(text) != 0 or i in test:
            continue
        own = set(range(i, _block_end(lines, i) + 1))
        word = re.compile(r"\b" + re.escape(name) + r"\b")
        uses = [j for j, t in enumerate(lines) if j not in own and word.search(t)]
        # Used, and only by tests: in this file only inside test blocks, and nowhere else in the repo.
        if uses and all(j in test for j in uses) and change.uses_elsewhere(name, path) == 0:
            test |= own
    return test


def new_units(change: Change) -> list:
    items = []
    for path in change.prod_files():
        if change.status.get(path) == "A":
            items.append(f"{path} (new file)")
        pack = change.pack(path)
        old = {_def_name(pack, t) for t in change.diff.get(path, {}).get("removed", [])}
        seen = set()
        test_lines = test_code_lines(change, path)
        for line, text in change.added(path):
            name = _def_name(pack, text)
            if name and (line - 1) in test_lines:
                continue
            if name and name not in old and name not in seen:
                seen.add(name)
                items.append((path, name))
    out = []
    for item in items[: CAP["new_units"]]:
        if isinstance(item, tuple):
            path, name = item
            out.append(f"{path}: {name} (used in {change.uses_elsewhere(name, path)} other files)")
        else:
            out.append(item)
    if len(items) > CAP["new_units"]:
        out.append(f"(and {len(items) - CAP['new_units']} more new pieces not listed)")
    return out


def nearby_tests(change: Change) -> list:
    """Existing test files nearest the change: the changed ones, then those that name a changed file's module."""
    found = [p for p, s in change.status.items() if change.is_test(p) and s != "D"]
    tests = [p for p in _git(change.head_wt, "ls-files").splitlines() if change.is_test(p) and p not in found]
    for path in change.prod_files():
        stem = os.path.splitext(os.path.basename(path))[0]
        if len(stem) < 4 or not tests:
            continue
        out = _git(change.head_wt, "grep", "-l", "-w", "-F", "-e", stem, "--", *tests)
        found += [p for p in out.splitlines() if p and p not in found]
        if len(found) >= 12:
            break
    return found[:12]


def changed_functions(change: Change) -> list:
    """(path, name) of existing functions on main whose bodies the change edits."""
    found = []
    for path in change.prod_files():
        if change.status.get(path) != "M":
            continue
        pack, lines = change.pack(path), change.head_lines(path)
        base_text = _git(change.checkout, "show", f"{change.base}:{path}")
        base_defs = {_def_name(pack, t) for t in base_text.splitlines()}
        for start in change.diff[path]["hunks"]:
            for i in range(min(start, len(lines)) - 1, -1, -1):
                name = _def_name(pack, lines[i])
                if name:
                    if name in base_defs and (path, name) not in found:
                        found.append((path, name))
                    break
    return found


def callers(change: Change) -> list:
    items = []
    for path, name in changed_functions(change):
        out = _git(change.head_wt, "grep", "-n", "-w", "-F", "-e", name)
        # Tests that call it are not users of its behavior, so they are not listed.
        rows = [r for r in out.splitlines() if r and not r.startswith(path + ":") and not change.is_test(r.split(":", 1)[0])]
        for row in rows[:8]:
            file, line = row.split(":", 2)[:2]
            items.append(f"{name} <- {file}:{line}")
        if len(items) >= CAP["callers"]:
            break
    return items[: CAP["callers"]]


def practice_flags(change: Change, units: list) -> list:
    """Candidates for the good practices the script can spot. Each needs `fix` or `fine` with a reason."""
    flags, count = [], {}

    def add(rule, where, what):
        count[rule] = count.get(rule, 0) + 1
        if count[rule] <= CAP["per_rule"]:
            flags.append(f"{rule} {where}: {what}")

    for path in change.prod_files():
        pack = change.pack(path)
        comment = pack["comment"] if pack else ""
        added = change.added(path)
        head = change.head_lines(path)
        comments = code = 0
        windows = {}
        rows = []
        for line, text in added:
            stripped = text.strip()
            if not stripped:
                continue
            if comment and stripped.startswith(comment):
                comments += 1
                body = stripped[len(comment):]
                if RX["todo"].search(body) and not RX["todo_owned"].search(body):
                    add("GP-17", f"{path}:{line}", "a TODO with no issue link or owner")
                elif RX["code_like"].search(body):
                    add("GP-17", f"{path}:{line}", "looks like commented-out code")
                continue
            code += 1
            rows.append((line, stripped))
            bare = _strip_strings(text)
            if not RX["named_const"].search(text):
                nums = [n for n in RX["number"].findall(bare) if n not in ("0", "1", "-1")]
                if nums:
                    add("GP-6", f"{path}:{line}", f"number {nums[0]} written into the code")
            for url in RX["url"].findall(text):
                add("GP-6", f"{path}:{line}", f"URL {url} written into the code")
            for lit in RX["path_lit"].findall(text):
                add("GP-6", f"{path}:{line}", f"path {lit} written into the code")
            if pack and pack["bool_param"] and pack["bool_param"].search(text):
                add("GP-16", f"{path}:{line}", "a function takes a true/false argument")
            if pack and pack["debug_print"] and pack["debug_print"].search(text):
                add("GP-21", f"{path}:{line}", "a debug print")
            if pack and pack["sleep"] and pack["sleep"].search(text):
                add("GP-21", f"{path}:{line}", "a sleep")
        if code >= 10 and comments * 5 > code:
            add("GP-17", path, f"{comments} comment lines for {code} new lines of code (more than 1 for every 5)")
        # GP-18: five lines in a row repeated elsewhere in the change, ignoring numbers and strings.
        for i in range(len(rows) - 4):
            key = "\n".join(RX["number"].sub("0", _strip_strings(t)) for _, t in rows[i:i + 5])
            windows.setdefault(key, []).append(rows[i][0])
        for key, starts in windows.items():
            if len(starts) > 1 and starts[-1] - starts[0] >= 5:
                add("GP-18", f"{path}:{starts[0]}", f"the same 5 lines appear again at line {starts[1]}")
        # GP-4 and GP-14 need the whole file as it is on the PR.
        if len(head) > 800 and len(added) > len(change.diff[path]["removed"]):
            add("GP-4", path, f"the file grows to {len(head)} lines (over 800)")
        defs = [(i, _def_name(pack, t), len(t) - len(t.lstrip())) for i, t in enumerate(head) if _def_name(pack, t)]
        touched = {line for line, _ in added}
        for n, (i, name, indent) in enumerate(defs):
            end = defs[n + 1][0] if n + 1 < len(defs) else len(head)
            if end - i > 60 and any(i < t <= end for t in touched):
                add("GP-4", f"{path}:{i + 1}", f"{name} is {end - i} lines long (over 60)")
        unit = 4 if not any(t.startswith("  ") and not t.startswith("    ") for t in head) else 2
        def_indent = 0
        for i, text in enumerate(head):
            if _def_name(pack, text):
                def_indent = len(text) - len(text.lstrip())
            if (i + 1) in touched and text.strip():
                raw = text[: len(text) - len(text.lstrip())].replace("\t", " " * unit)
                level = (len(raw) - def_indent) // unit - 1
                if level > 3:
                    add("GP-14", f"{path}:{i + 1}", f"nested {level} levels deep (over 3)")
    for item in units:
        m = re.match(r"(.+?): (\S+) \(used in (\d+) other files\)$", item)
        if not m:
            continue
        path, name, uses = m.group(1), m.group(2), int(m.group(3))
        if _words(name) & GENERIC_NAMES:
            add("GP-13", path, f"{name} has a generic word in its name")
        pack = change.pack(path)
        public = pack and pack["pub"] and any(pack["pub"].match(t) and name in t for _, t in change.added(path))
        if public and uses == 0:
            add("GP-2", path, f"{name} is public but nothing outside its file uses it")
    for path in change.status:
        pack = change.pack(path)
        if change.is_test(path) and pack and pack["skip_test"]:
            for line, text in change.added(path):
                if pack["skip_test"].search(text):
                    add("GP-21", f"{path}:{line}", "a newly skipped test")
    over = {rule: n - CAP["per_rule"] for rule, n in count.items() if n > CAP["per_rule"]}
    flags += [f"{rule} (and {n} more like these, not listed)" for rule, n in over.items()]
    return flags[: CAP["practice_flags"]]


def compute(change: Change) -> tuple:
    """(facts, lists) for the change."""
    files, prod = list(change.status), change.prod_files()
    pr = change.pr
    commits = [c.strip().splitlines()[0] for c in pr.get("commits", []) if c.strip()]
    units = new_units(change)
    unit_names = [u for u in units if ": " in u]
    calls = callers(change)
    options, imports, secrets = [], [], []
    for path in prod:
        pack = change.pack(path)
        removed = set(change.diff.get(path, {}).get("removed", []))
        for line, text in change.added(path):
            for flag in RX["flag"].findall(text) + RX["env"].findall(text):
                options.append(f"{flag} ({path}:{line})")
            if pack and pack["import"] and pack["import"].search(text) and text not in removed:
                imports.append(f"{path}:{line}: {text.strip()[:100]}")
    for path in files:
        for line, text in change.added(path):
            if RX["secret"].search(text):
                secrets.append(f"{path}:{line}")
    lines = sum(len(change.diff.get(p, {}).get("added", [])) + len(change.diff.get(p, {}).get("removed", [])) for p in prod)
    changed = [f"{p} ({change.status[p]})" for p in files]
    scope = list(changed)
    if lines > MAX_LINES:
        scope.append(f"(size) {lines} changed lines outside tests, over {MAX_LINES}: say why it cannot be split")
    # A new folder that holds only tests moves no code; renames still count.
    new_dirs = {os.path.dirname(p) for p, s in change.status.items() if s == "A" and os.path.dirname(p) and not change.is_test(p)}
    new_dirs = {d for d in new_dirs if not _git(change.checkout, "ls-tree", change.base, d + "/").strip()}
    text = (pr.get("title", "") + "\n" + pr.get("body", ""))
    facts = {
        "always": True,
        "bug_fix": bool(any(re.search(r"bug|fix", l, re.I) for l in pr.get("labels") or [])
                        or RX["bug_title"].search(pr.get("title", "")) or any(RX["bug_title"].search(c) for c in commits)),
        "code_changed": any(not change.is_doc(p) for p in files),
        "tests_changed": any(change.is_test(p) for p in files) or any(
            (change.pack(p) or {}).get("test_line") and change.pack(p)["test_line"].search(t)
            for p in files for _, t in change.added(p)),
        "new_units": bool(units),
        "outside_input": _any_line(change, RX["outside_input"]),
        "parser": any(RX["parser"].search(u.split(": ", 1)[1]) for u in unit_names) or any(RX["parser"].search(os.path.basename(p)) for p in prod),
        "net_proc_fs": _any_line(change, RX["net_proc_fs"]),
        "concurrency": _any_line(change, RX["concurrency"], near=NEAR),
        "auth_paths": bool(any(RX["auth"].search(p) for p in prod) or _any_line(change, RX["auth"])),
        "deps_changed": any(os.path.basename(p) in DEP_FILES for p in files),
        "saved_formats": bool(any(RX["saved_path"].search(p) for p in prod) or _any_line(change, RX["saved_line"])),
        "public_interface": any((change.pack(p) or {}).get("pub") and change.pack(p)["pub"].search(t)
                                for p in prod for t in [x for _, x in change.added(p)] + change.diff.get(p, {}).get("removed", [])),
        "user_facing": bool(any(RX["user_facing_path"].search(p) for p in files) or bool(options)),
        "user_interface": bool(any(RX["ui_path"].search(p) for p in files)),
        "platform_code": _any_line(change, RX["platform"]),
        "shared_function_changed": bool(calls),
        "claim_in_description": bool(RX["claim"].search(text)),
        "structural_change": any(s == "R" for s in change.status.values()) or bool(new_dirs),
    }
    lists = {
        "changed_files": changed, "prod_files": list(prod), "scope_files": scope, "new_units": units, "callers": calls,
        "new_options": options[:40], "new_imports": imports[:40], "secret_like": secrets[:40],
        "practice_flags": practice_flags(change, units), "nearby_tests": nearby_tests(change),
    }
    facts["changed_lines_outside_tests"] = lines
    facts["mermaid_blocks"] = len(RX["mermaid"].findall(pr.get("body", "")))
    return facts, lists
