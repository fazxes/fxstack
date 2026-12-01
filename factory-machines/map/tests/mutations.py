"""Breaks each check in a copy of the machine and confirms the tests fail. A mutation that survives is a check no test holds.

Each mutation runs only the test class that holds its check. The engine must be installed (see test_map.py).
Run: python3 factory-machines/map/tests/mutations.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX, RE, QU, CL, IX, EN = ("lib/mapping/extract.py", "lib/mapping/resolve.py", "lib/mapping/query.py",
                          "lib/mapping/cli.py", "lib/mapping/index.py", "lib/mapping/engine.py")
Z, K, S, P, T, O, M = "ZigTests", "ZigConstructTests", "StalenessTests", "PythonTests", "TypeScriptTests", "OutputTests", "EngineMissingTests"
H = "HostileCheckoutTests"
BN = "bin/map"
MD = "lib/mapping/modules.py"
MO, RU, DG, ML = "ModuleTests", "RuleTests", "DiagramTests", "MermaidLimitTests"
LK, PK, SC, IN, LG = "lib/mapping/link.py", "lib/mapping/packs.py", "lib/mapping/scip.py", "lib/mapping/indexer.py", "lib/mapping/lang.py"
LU, RL, IT, LT, PT, SR, NI = ("LinkUnitTests", "RustLinkTests", "IndexerTests", "LangTests", "PackTests", "ScipReaderTests",
                              "NoIndexTests")
DF, DT = "lib/mapping/diff.py", "DiffTests"
ZB, ZT = "lib/mapping/zigbuild.py", "ZigBuildTests"

# (file, exact text, replacement, what breaks, test class)
MUTATIONS = [
    (EX, '        for kind in ("import_statement", "export_statement"):',
     '        for kind in ("import_statement",):',
     "`export ... from` isn't an import", MO),
    (EX, 'fn.kind() == "import" or (fn.kind()',
     'False or (fn.kind()',
     "import() isn't an import", MO),
    (RE, '            if not level and spec.split(".")[0] in STDLIB:',
     '            if False:',
     'a standard library import resolves to a repo file of the same name', MO),
    (RE, '"in_test": s["in"] in tests}',
     '"in_test": False}',
     "imports inside test blocks aren't marked", MO),
    (RE, '        target = self.ts_module(path, spec) or self.ts_alias(path, spec) or self._data_file(path, spec)',
     '        target = self.ts_module(path, spec) or self._data_file(path, spec)',
     "tsconfig paths aren't followed", MO),
    (RE, '        return target if target in self.all_files else None',
     '        return None',
     "an import of a JSON file isn't an edge", MO),
    (RE, '            hits += [self.py_module(path, (spec + "." if spec else "") + n, level) for n in s.get("names", [])]',
     '            hits += []',
     '`from m import sub` misses the submodule', MO),
    (IX, '    if not full.startswith(os.path.realpath(checkout) + os.sep) or not os.path.isfile(full):\n        return None',
     '    if False:\n        return None',
     'a tsconfig outside the checkout is read through a link', MO),
    (IX, '    shape = re.sub(r",(\\s*[}\\]])", r"\\1", "".join(out))',
     '    shape = "".join(out)',
     "a tsconfig with trailing commas isn't read", MO),
    (IX, '            if parent["paths"] is not None:',
     '            if False:',
     'paths from an extended tsconfig are lost', MO),
    (MD, '                    if p not in seen and (not reverse or src(p)):',
     '                    if p not in seen:',
     "--from doesn't limit the walk", MO),
    (MD, '                if kind == "internal" and t and test(t) and not test(p) and src(p)]',
     '                if kind == "internal" and t and test(t) and src(p)]',
     'rdeps of a folder lists imports inside it', MO),
    (MD, '                elif child in on:\n                    low[node] = min(low[node], index[child])',
     '                elif child in on:\n                    pass',
     'cycle groups split apart', MO),
    (MD, '            if a != b:\n                edges[(a, b)] += 1',
     '            if True:\n                edges[(a, b)] += 1',
     'a folder gets an edge to itself', MO),
    (MD, '        self.sites = [r for r in rows if tests or not r[5]]',
     '        self.sites = rows',
     '--no-tests keeps test imports', MO),
    (MD, '    while path.startswith("./"):\n        path = path[2:]', '    path = path.lstrip("./")',
     'a path like .github/x loses its dot', MO),
    (CL, '    if args.depth < 1:\n        raise MapError', '    if False:\n        raise MapError', 'modules --depth 0 crashes instead of refusing', MO),
    (MD, '        if not indirect:\n            return found',
     '        if True:\n            return found',
     'rules miss indirect chains', RU),
    (MD, 'MERMAID_EDGES = 500\n',
     'MERMAID_EDGES = 5000\n',
     "a diagram past Mermaid's edge limit is drawn", ML),
    (MD, '        if len(text) <= MERMAID_TEXT or keep == 0:',
     '        if True:',
     "a diagram past Mermaid's text limit is drawn", ML),
    (CL, '            if extra:\n                raise SetupProblem(f"{where} has unknown keys',
     '            if False:\n                raise SetupProblem(f"{where} has unknown keys',
     'a misspelled rule key passes quietly', RU),
    (CL, '            try:\n                m.scope(folder)\n            except MapError:',
     '            try:\n                pass\n            except MapError:',
     'a rule naming an empty folder passes', RU),
    (CL, '        for s in stale:',
     '        for s in []:',
     "a stale ignore isn't noted", RU),
    (CL, '    return GATE if failed else OK',
     '    return OK',
     'a broken rule exits 0', RU),
    (CL, '            if e[0] != e[1]:\n                w[e] = w.get(e, 0) + 1\n        levels.append((name, w))\n    print_mermaid(*mermaid(levels), caveat)',
     '            if e[0] != e[1]:\n                w[e] = w.get(e, 0) + 1\n        levels.append((name, {}))\n    print_mermaid(*mermaid(levels), caveat)',
     'call diagrams draw no edges', DG),
    (BN, '    os.execv(exe, [exe, "-I", os.path.realpath(__file__)] + sys.argv[1:])',
     '    os.execv(exe, [exe, os.path.realpath(__file__)] + sys.argv[1:])',
     "map and its refresh workers can import the checkout's modules", H),
    (EN, '    proc = run([sys.executable, "-I", "-m", "pip", "install", "--quiet", "--disable-pip-version-check",\n'
         '                "--target", tmp, PIN], cwd=parent)',
     '    proc = run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",\n'
     '                "--target", tmp, PIN])',
     "the engine install can run the checkout's pip.py", H),
    (CL, "    if stale and not stale_ok:", "    if False:", "a stale map answers without a refresh", S),
    (CL, "    return GATE if stale else OK\n\n\ndef cmd_refresh", "    return OK\n\n\ndef cmd_refresh",
     "status of a stale map exits 0", S),
    (EN, '        raise Wait(f"map needs its parsing engine', '        raise SetupProblem(f"map needs its parsing engine',
     "an engine download doesn't wait for the person", M),
    (EN, "        raise SetupProblem(\n            f\"The parsing engine isn't installed",
     "        raise Wait(\n            f\"The parsing engine isn't installed", "a missing engine isn't a setup problem", M),
    (IX, "            if row:\n                cached[path] = json.loads(row[0])", "            if False:\n                pass",
     "a refresh reparses unchanged files", S),
    (IX, '    for table, order in (("files", "path"),', '    for table, order in (("meta", "key"), ("files", "path"),',
     "the digest depends on where and when the map was built", O),
    (EX, "        self._scopes = None  # a new fn or test changes which scope encloses a site", "        pass",
     "a decl added after the first site leaves the scope table stale", K),
    (EX, '        if k == "error_union_type" and node.text().lstrip().startswith("!"):', "        if False:",
     "!f(x) is not a call to f", K),
    (EX, '        if k in ("try_expression", "catch_expression",', '        if k in ("_none_", "catch_expression",',
     "try x is not x", K),
    (EX, '        if k == "struct_initializer":  # T{ ... } is a value of T', "        if False:",
     "T{} is not a value of T", K),
    (EX, "                local_types.append((v, i, name, init))", "                pass",
     "types declared inside a function are dropped", K),
    (EX, "                        if made is not None:  # a generic type", "                        if False:",
     "a generic type's methods are dropped", K),
    (EX, '        for payload in self.root.find_all(kind="payload"):', "        for payload in []:",
     "a loop capture is an unknown name", K),
    (RE, '        if t in ("anytype", "type"):', "        if False:", "anytype is not generic", Z),
    (RE, '        if t.startswith("fn") or t.startswith("*const fn"):', "        if False:",
     "a function-pointer call isn't flagged", Z),
    (RE, '            if maker.kind == "decl":', "            if False:", "a written generic type doesn't resolve", K),
    (RE, "        return found[k - 1] if k else found[0]", "        return found[0]",
     "a name declared in two blocks takes the first", K),
    (RE, "            base = posixpath.dirname(from_path)", "            base = from_path",
     "relative Python imports start from the wrong folder", MO),
    (EX, '''("name", "left"), ("payload",))''', '''("name", "left"), ("payload", "initializer_list"))''',
     "a function in a table isn't a use", Z),
    (CL, 'use += ": unreferenced" if not (calls or values or maybe) else ""', 'use += ": unreferenced" if not calls else ""',
     "a function used only as a value is called unreferenced", Z),
    (RE, 'if not r["chain"] or r["chain"][-1] not in fn_names:', 'if not r["chain"] or r["chain"][0] not in fn_names:',
     "a module chain used as a value is dropped", Z),
    (QU, "        if len(rows) > 1:", "        if False:", "an ambiguous name answers for one of its matches", Z),
    (QU, '        return (row[0] if row else "zig",)',
     '        return tuple(r[0] for r in self.db.execute("SELECT DISTINCT lang FROM files"))',
     "another language's same-named call is a candidate", K),
    (QU, "            frontier = [g for g in nxt if (self.decl(g) or {}).get(\"kind\") != \"test\"]", "            frontier = []",
     "impact stops after direct callers", Z),
    # Language packs, the SCIP reader, and linking
    (LK, '''                        calls.append(dict(base, target=None, cls="name-only", reason="the indexer couldn't link it",''',
     '''                        None and calls.append(dict(base, target=None, cls="name-only", reason="the indexer couldn't link it",''',
     "a call the indexer couldn't link is dropped instead of listed", LU),
    (LK, '                    if _package(sym) in repo_packages:', '                    if False:',
     "a repo symbol defined nowhere is called external", LU),
    (LK, '        if indexed.get(path) != current.get(path):', '        if False:',
     "a file changed since the index still gets exact calls", LU),
    (LK, '            if (c["line"] - 1, c["col"] - 1) not in covered:', '            if False:',
     "a call the index never saw (a macro body) is dropped", LU),
    (LK, ' or (line0, start) in decl_names:', ':',
     "a declaration's own name, recorded as a reference, becomes a call", LU),
    (LK, '            is_call = call_follows(src[end_line], end)', '            is_call = True',
     "a use as a value becomes a call", LU),
    (LK, '    calls, refs = [], decorator_refs(facts)', '    calls, refs = [], []',
     "a decorated function isn't used by its decorator", P),
    (EX, '    if text.startswith("::", i):', '    if False:',
     "a call with turbofish generic arguments isn't a call", LU),
    (EX, '            if any(a in x for a in t["attributes"] for x in texts):', '            if False:',
     "an attribute doesn't mark a test", RL),
    (EX, '    return any(fnmatch.fnmatchcase(path if "/" in p else base, p) for p in patterns)', '    return False',
     "a test file's functions aren't tests", T),
    (EX, '                    if rule["value"]:\n                        v = n.field("value")', '                    if False:\n                        v = n.field("value")',
     "a pack rule's value condition is ignored", T),
    (SC, '        elif f in (8, 9) and w == 2:', '        elif False:', "typed ranges are ignored", SR),
    (SC, '        if i > end:\n            raise ScipError', '        if False:\n            raise ScipError',
     "a truncated index reads as if whole", SR),
    (PK, '    if extra:\n        bad(f"unknown keys:', '    if False:\n        bad(f"unknown keys:',
     "a pack with an unknown key loads", PT),
    (PK, '            if ext in by_ext:', '            if False:', "two packs can claim one extension", PT),
    (PK, '''        if not _strings(indexer.get("command")) or "{out}" not in " ".join(indexer["command"]):''',
     '''        if not _strings(indexer.get("command")):''',
     "an indexer command that writes no index loads", PT),
    (PK, '    return short_hash(json.dumps({"command": ix.get("command"), "env": ix.get("env")}, sort_keys=True), 16)',
     '    return short_hash(json.dumps({"env": ix.get("env")}, sort_keys=True), 16)',
     "a changed indexer command keeps its approval", PT),
    (IN, '    return bool(pack["indexer"]) and approved_key(pack["name"], packs.approval_key(pack))',
     '    return bool(pack["indexer"])', "an unapproved indexer runs", IT),
    (IN, '    if usable and side.get("fingerprint") == fp:', '    if False:',
     "the indexer reruns when nothing changed", IT),
    (IN, '    usable = side is not None and side.get("key") == key and os.path.exists(out)',
     '    usable = side is not None and os.path.exists(out)',
     "an index from a command no longer approved is still used", IT),
    (LG, '    if not args.yes:\n        print(f"map refresh would run', '    if False:\n        print(f"map refresh would run',
     "approve without --yes records the approval", IT),
    (LG, '''            if not any(_kind_exists(sg, g, rule["kind"]) for g in set(pk["grammar"].values())):''',
     '            if False:', "check passes a kind no grammar has", LT),
    (LG, '        if nodes and named == 0:', '        if False:', "check passes a rule whose nodes lack its field", LT),
    (LG, '    if os.path.exists(path):\n        raise MapError(f"{path} exists.', '    if False:\n        raise MapError(f"{path} exists.',
     "new overwrites a pack", LT),
    (IX, '                if not engine.has_language(sg, g):', '                if False:',
     "refresh crashes on a pack whose grammar the engine lacks", LT),
    (CL, '        if info.get("status") != "ok":', '        if False:',
     "the header doesn't say why calls are name-only", NI),
    (CL, '''            f"(of {state.get('files', 0)} in the checkout), built {when}")''', '''            f"built {when}")''',
     "the header's file count reads like a cap", O),

    ("languages/python.toml", 'files = ["test_*.py", "*_test.py"]\n', '', "a unittest FooTests method isn't a test", "PythonTests"),
    # map diff
    (DF, "any(first <= n <= last for n in new_lines)", "False", "a line inserted inside a function isn't a change", DT),
    (DF, "any(b[2] <= n <= b[3] for n in old_lines)", "False", "a line deleted inside a function isn't a change", DT),
    (DF, 'container = LOCAL.sub("", d["container"])', 'container = d["container"]',
     "a test's fake type no longer matches once lines above it move", DT),
    (DF, "            if p:\n                out[p][1].add(0)", "            if False:\n                out[p][1].add(0)",
     "untracked files are left out of a working-tree change", DT),
    (DF, '        inside = os.path.realpath(full) == os.path.join(os.path.realpath(checkout), *path.split("/"))',
     "        inside = True", "a symlink in the working tree, or a linked folder above a file, is read", DT),
    (DF, '        if d["kind"] == "test" and d["start_byte"] == 0 and d["end_byte"] == len(text):', "        if False:",
     "a test file's whole-file test is listed", DT),
    (DF, '    if "..." in spec:', "    if False:", "A...B doesn't start from the merge base", DT),
    (DF, "    if p.returncode != 0:\n        raise MapError(f\"{rev!r} isn't a commit here.",
     "    if False:\n        raise MapError(f\"{rev!r} isn't a commit here.", "a revision that isn't a commit is passed to git", DT),
    (DF, "    if len(args) > 2:", "    if False:", "a third revision is ignored", DT),
    (DF, '            path = old_path if line[4:] == "/dev/null" else line[6:]',
     '            path = None if line[4:] == "/dev/null" else line[6:]', "a deleted file's functions aren't removed", DT),
    (DF, "    if unread:", "    if False:", "changed files map can't read aren't named", DT),
    # map build
    (ZB, "    if not indexer.approved_key(APPROVAL, approval_key()):\n        approve(False)",
     "    if False:\n        approve(False)", "build.zig runs before the person approves", ZT),
    (ZB, "    if not yes:", "    if False:", "map build approve records an approval without --yes", ZT),
    (ZB, '    p = run([zig, "build", "--print-configuration-path", "--cache-dir", cache], cwd=checkout)',
     '    p = run([zig, "build", "--print-configuration-path"], cwd=checkout)', "zig's cache is written into the checkout", ZT),
    (ZB, "        out += [c for c in _compiles_under(g, d, seen) if c not in out]", "        pass",
     "a step's compilations through the steps it depends on are left out", ZT),
    (ZB, "                walk(other, depth + 1)", "                pass", "a module's own imports are left out", ZT),
    (ZB, '            how += [f"as {name}" for _, name, mod, _ in _modules(g, root) if mod in rooted]', "            how += []",
     "--has sees only root modules, not imported ones", ZT),
    (ZB, '        return "generated by the build"', '        return m["file"]', "a generated module isn't called generated", ZT),
    (ZB, '    if not os.path.isfile(os.path.join(checkout, "build.zig")):\n        raise MapError("there is no build.zig',
     '    if False:\n        raise MapError("there is no build.zig', "a checkout without build.zig reaches zig", ZT),
    (ZB, '    if not os.path.isfile(os.path.join(checkout, "build.zig")):\n        return {}, {}, None, None',
     '    if False:\n        return {}, {}, None, None', "a checkout without build.zig gets a zig build status", Z),
    (ZB, "    if args.step and args.step not in names:", "    if False:", "an unknown --step prints nothing and passes", ZT),
    (ZB, "    if not rooted:", "    if False:", "--has with a file no module roots passes", ZT),
    ("tests/test_map.py", 'zig build (?:test|run|install|fuzz|bench)\\b"', 'zig build (?:never-a-command)\\b"',
     "the naming ban lets a repo's `zig build test` into the machine", "NameTests"),
    ("lib/mapping/cli.py", '        if args.cmd == "build" and args.action == "approve":\n            return zigbuild.approve(args.yes)',
     '        if False:\n            return zigbuild.approve(args.yes)', "approving map build needs a checkout", "ZigBuildTests"),
    (ZB, '        errors = [l.strip() for l in lines if "error:" in l][:3] or lines[-6:]', "        errors = lines[-6:]",
     "a build.zig that won't configure is reported by its last lines, not its error", ZT),
    # module names from the build, leading dots, the indexer's error line
    (CL, "        settings = dict(settings, zig_packages={**names, **mapped})",
     "        settings = dict(settings, zig_packages=dict(mapped))", "refresh ignores the build's module names", ZT),
    (CL, "        settings = dict(settings, zig_packages={**names, **mapped})",
     "        settings = dict(settings, zig_packages={**mapped, **names})", "the build's names win over the setup's", ZT),
    (ZB, "        (kind, what), = where if len(where) == 1 else ((None, None),)", "        (kind, what) = sorted(where)[0]",
     "a name that stands for different files is tied to one of them", ZT),
    (ZB, "    if not indexer.approved_key(APPROVAL, approval_key()):\n        return {}, {}, \"not approved\"",
     "    if False:\n        return {}, {}, \"not approved\"", "an unapproved build reads as failed, not as waiting for approval", ZT),
    (ZB, "    except (MapError, SetupProblem) as e:\n        return {}, {}, \"failed\"",
     "    except SetupProblem as e:\n        return {}, {}, \"failed\"", "a build that won't configure fails the refresh", ZT),
    (CL, '    if zb.get("status") != "read" and zb.get("unfollowed"):', "    if False:",
     "nothing says module names weren't read from the build", ZT),
    (CL, "            said = {s: reasons.get(s) or (absent if kind == \"package\" else None) for s, _ in some}",
     "            said = {s: None for s, _ in some}", "an unfollowed module name loses the build's reason", ZT),
    (QU, "            path, line = relative(path), int(line)", "            path, line = path.lstrip(\"./\"), int(line)",
     "a path:line target drops a leading dot", Z),
    (CL, "    path = relative(args.path)", "    path = args.path.lstrip(\"./\")", "`map file` drops a leading dot", Z),
    (IN, "        said = next((l for l in lines if \"error\" in l.lower()), lines[-1] if lines else \"no output\")[:200]",
     "        said = (lines[-1] if lines else \"no output\")[:200]", "a failed indexer is reported by its last line", IT),
]


def main() -> int:
    survivors = 0
    for path, old, new, what, target in MUTATIONS:
        tmp = tempfile.mkdtemp(prefix="map-mutant-")
        try:
            copy = os.path.join(tmp, "map")
            shutil.copytree(MACHINE_DIR, copy, ignore=shutil.ignore_patterns("__pycache__"))
            file = os.path.join(copy, path)
            with open(file, encoding="utf-8") as handle:
                text = handle.read()
            if text.count(old) != 1:
                print(f"BROKEN MUTATION ({text.count(old)} matches): {what}")
                survivors += 1
                continue
            with open(file, "w", encoding="utf-8") as handle:
                handle.write(text.replace(old, new))
            proc = subprocess.run([sys.executable, "-m", "unittest", f"test_map.{target}"],
                                  cwd=os.path.join(copy, "tests"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if proc.returncode == 0:
                print(f"SURVIVED: {what}")
                survivors += 1
            else:
                print(f"caught: {what}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(MUTATIONS) - survivors} of {len(MUTATIONS)} mutations caught")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
