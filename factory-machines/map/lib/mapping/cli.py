"""Command line for map. See ../../SKILL.md for when to use each command."""

from __future__ import annotations

import argparse
import glob
import json
import os
import posixpath
import sys
import time

from . import diff, engine, index, inventory, lang, zigbuild
from .base import GATE, OK, SETUP, WAIT, MapError, SetupProblem, Wait, map_home, repo_id, top_level
from .modules import Modules, mermaid, relative
from .query import UNRESOLVED_SHOWN, Index


def settings_for(checkout: str) -> tuple:
    """The custom setup whose repo.id matches this checkout, as (name, settings), or (None, {})."""
    rid = repo_id(checkout)
    for path in sorted(glob.glob(os.path.join(map_home(), "custom-to-*", "config.toml"))):
        try:
            import tomllib
        except ModuleNotFoundError as err:  # pragma: no cover - Python older than 3.11
            raise SetupProblem("A map setup is TOML, which needs Python 3.11 or newer.") from err
        try:
            with open(path, "rb") as f:
                cfg = tomllib.load(f)
        except tomllib.TOMLDecodeError as err:
            raise SetupProblem(f"{path} is not valid TOML: {err}") from err
        if (cfg.get("repo") or {}).get("id") == rid:
            return os.path.basename(os.path.dirname(path)), {
                "ignore": cfg.get("ignore") or [],
                "zig_packages": (cfg.get("zig") or {}).get("packages") or {},
                "rules": rules_from(cfg, path),
            }
    return None, {}


RULE_KEYS = {
    "forbidden": {"name", "from", "to", "indirect", "ignore"},
    "layers": {"name", "layers", "indirect", "ignore"},
    "independence": {"name", "modules", "indirect", "ignore"},
}


def rules_from(cfg, path):
    """A setup's import rules as [(kind, name, [(sources, targets)], indirect, ignore)]. Refuses typos.

    forbidden: nothing under `from` imports anything under `to`. layers: high to low, a layer never imports one
    above it, and folders on one line split by `|` never import each other. independence: no module imports
    another. indirect (default true) counts chains through other files; ignore lists "a -> b" file imports.
    """
    out = []
    for kind, keys in RULE_KEYS.items():
        entries = cfg.get(kind) or []
        if not isinstance(entries, list):
            raise SetupProblem(f"{path}: `{kind}` must be tables: write [[{kind}]]")
        for i, r in enumerate(entries):
            where = f"{path}: [[{kind}]] number {i + 1}"
            if not isinstance(r, dict):
                raise SetupProblem(f"{where} must be a table")
            extra = set(r) - keys
            if extra:
                raise SetupProblem(f"{where} has unknown keys: {', '.join(sorted(extra))} (allowed: {', '.join(sorted(keys))})")
            if not isinstance(r.get("name"), str) or not r["name"].strip():
                raise SetupProblem(f"{where} needs a name")
            indirect = r.get("indirect", True)
            if not isinstance(indirect, bool):
                raise SetupProblem(f"{where}: indirect is true or false")
            ignore = []
            for e in r.get("ignore") or []:
                if not isinstance(e, str) or "->" not in e:
                    raise SetupProblem(f'{where}: each ignore entry looks like "src/a.zig -> src/b.zig"')
                a, b = (relative(x) for x in e.split("->", 1))
                ignore.append((a, b))
            pairs = []
            if kind == "forbidden":
                pairs.append((_rule_paths(r, "from", where), _rule_paths(r, "to", where)))
            elif kind == "layers":
                levels = [[x.strip() for x in line.split("|") if x.strip()] for line in _rule_paths(r, "layers", where)]
                if len(levels) < 2 and all(len(lv) < 2 for lv in levels):
                    raise SetupProblem(f"{where} needs two or more layers")
                for hi in range(len(levels)):
                    for lo in range(hi + 1, len(levels)):
                        pairs.append((levels[lo], levels[hi]))  # a lower layer never imports a higher one
                pairs += [([a], [b]) for lv in levels for a in lv for b in lv if a != b]
            else:
                mods = _rule_paths(r, "modules", where)
                if len(mods) < 2:
                    raise SetupProblem(f"{where} needs two or more modules")
                pairs += [([a], [b]) for a in mods for b in mods if a != b]
            out.append((kind, r["name"].strip(), pairs, indirect, ignore))
    return out


def _rule_paths(r, key, where):
    v = r.get(key)
    v = [v] if isinstance(v, str) else v
    if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
        raise SetupProblem(f"{where} needs `{key}`: a list of folders or files")
    return [x.strip() for x in v]


def header(checkout, state, stale):
    age = int(time.time()) - int(state.get("built_at", 0))
    when = f"{age // 60} min ago" if age >= 60 else "just now"
    # "mapped of total": a bare count reads like a cap; map maps every file in a language it reads.
    line = (f"map: {repo_id(checkout)} @ {state.get('head', '?')[:9]}, {state.get('mapped', 0)} files mapped "
            f"(of {state.get('files', 0)} in the checkout), built {when}")
    if stale:
        line += "\nSTALE: the checkout changed after this map was built, so answers may be wrong. Run `map refresh`."
    for name, info in sorted((state.get("languages") or {}).items()):
        if info.get("status") != "ok":
            line += f"\nNOTE: {name} calls are name-only: {info.get('note') or info.get('status')}."
        elif info.get("stale_files"):
            line += (f"\nNOTE: {info['stale_files']} {name} files changed after their last index, "
                     "so their calls are name-only.")
    zb = state.get("zig_build") or {}
    if zb.get("status") != "read" and zb.get("unfollowed"):
        line += (f"\nNOTE: {zb['unfollowed']} Zig imports use module names map hasn't read from build.zig, so "
                 f"imports and calls through them are missing: {zb.get('note') or zb.get('status')}.")
    return line


def load(checkout, stale_ok):
    db, state = index.open_index(checkout)
    if db is None:
        raise MapError("There's no map of this checkout yet. Run `map refresh` (it takes seconds).")
    current = inventory.fingerprint(checkout, inventory.files(checkout))
    stale = current != state.get("fingerprint")
    if stale and not stale_ok:
        raise MapError(f"STALE: the checkout changed after the map was built at {state.get('head', '?')[:9]}. "
                       "Run `map refresh`, then ask again. (`--stale-ok` answers from the old map.)")
    return Index(db, state), state, stale


def show_site(path, line, name, cls):
    return f"{path}:{line}  {name}  [{cls}]"


def cmd_callers(ix, args):
    d = ix.target(args.target)
    resolved, as_value, maybe = ix.callers(d)
    print(f"callers of {d['qname']} ({d['path']}:{d['line']}):")
    for path, line, caller, cls in resolved:
        print(show_site(path, line, ix.name_of(caller), cls))
    if maybe:
        print(f"calls named `{d['name']}` whose target map can't settle (they may or may not be this one):")
        for path, line, caller, why in maybe[:UNRESOLVED_SHOWN]:
            print(show_site(path, line, ix.name_of(caller), why))
        if len(maybe) > UNRESOLVED_SHOWN:
            print(f"... and {len(maybe) - UNRESOLVED_SHOWN} more (`--all` lists them)" if not args.all else "")
            if args.all:
                for path, line, caller, why in maybe[UNRESOLVED_SHOWN:]:
                    print(show_site(path, line, ix.name_of(caller), why))
    linked = ", ".join(f"{n} {c}" for c, n in sorted(_count(r[3] for r in resolved).items())) or "0 linked"
    print(f"{linked}, {len(maybe)} unsettled by that name, {len(as_value)} uses as a value"
          + (" (`map refs` lists them)" if as_value else ""))
    if args.mermaid:
        sites = [(ix.decl(c) if c else None, path) for path, _line, c, _cls in resolved]
        draw_calls(ix, [(c, path, d) for c, path in sites], f"{len(maybe)} unresolved calls by that name aren't drawn" if maybe else None)
    return OK


def cmd_refs(ix, args):
    d = ix.target(args.target)
    resolved, as_value, maybe = ix.callers(d)
    print(f"references to {d['qname']} ({d['path']}:{d['line']}):")
    rows = [(p, l, c, cls) for p, l, c, cls in resolved] + [(p, l, c, "used as a value") for p, l, c in as_value]
    for path, line, caller, cls in sorted(rows, key=lambda r: (r[0], r[1], r[3])):
        print(show_site(path, line, ix.name_of(caller), cls))
    print(f"{len(resolved)} calls, {len(as_value)} uses as a value; {len(maybe)} unsettled calls by that name (see `map callers`)")
    return OK


def cmd_callees(ix, args):
    d = ix.target(args.target)
    print(f"calls made by {d['qname']} ({d['path']}:{d['line']}-{d['end']}):")
    for path, line, target, cls, reason, external, chain in ix.callees(d):
        if cls in ("resolved", "exact") and target:
            t = ix.decl(target)
            print(show_site(path, line, f"{t['qname']} -> {t['path']}:{t['line']}", cls))
        elif cls == "external":
            print(show_site(path, line, external, "external"))
        else:
            print(show_site(path, line, chain, f"{cls}: {reason}"))
    return OK


def walk_report(ix, args, tests_only):
    d = ix.target(args.target)
    seen, gaps = ix.reach(d, args.depth)
    items = [(gid, depth, via) for gid, (depth, via) in seen.items() if gid != d["gid"]]
    items = [(g, dep, via, ix.decl(g)) for g, dep, via in items]
    if tests_only:
        items = [x for x in items if x[3]["kind"] == "test"]
        print(f"tests that reach {d['qname']} ({d['path']}:{d['line']}) through linked calls:")
    else:
        items = [x for x in items if x[3]["kind"] != "test"]
        print(f"functions that reach {d['qname']} ({d['path']}:{d['line']}) through linked calls:")
    link_cls = "resolved" if ix.family(d) == ("zig",) else "exact"
    for gid, depth, via, decl in sorted(items, key=lambda x: (x[1], x[3]["path"], x[3]["line"])):
        name = ix.name_of(gid)
        print(f"{decl['path']}:{decl['line']}  {name}  [{link_cls}, depth {depth}, via {ix.name_of(via)}]")
    print(f"{len(items)} {'tests' if tests_only else 'functions'}")
    if gaps:
        print("not followed (reach through these is possible but unproven):")
        for gid, kind, count in gaps:
            g = ix.decl(gid)
            print(f"  {g['path']}:{g['line']}  {g['qname']}: {count} {kind}")
    if getattr(args, "mermaid", False):
        draw_calls(ix, [(decl, decl["path"], ix.decl(via)) for _g, _dep, via, decl in items],
                   "functions under `not followed` may reach it too, and aren't drawn" if gaps else None)
    return OK


def draw_calls(ix, edges, caveat):
    """A call diagram: edges are (caller decl or None, caller's file, callee decl). Folds to files, then folders."""
    def fn(d, path):
        return f"{d['qname']} ({posixpath.basename(d['path'])}:{d['line']})" if d else f"(top level of {path})"
    levels = []
    for name, key in (("functions", lambda d, path: fn(d, path)), ("files", lambda d, path: d["path"] if d else path),
                      ("folders", lambda d, path: posixpath.dirname(d["path"] if d else path) or ".")):
        w = {}
        for caller, path, callee in edges:
            e = (key(caller, path), key(callee, callee["path"]))
            if e[0] != e[1]:
                w[e] = w.get(e, 0) + 1
        levels.append((name, w))
    print_mermaid(*mermaid(levels), caveat)


def print_mermaid(text, note, caveat=None):
    print("```mermaid")
    print(text)
    print("```")
    for line in (note, caveat):
        if line:
            print(f"NOTE: {line}")


def cmd_impact(ix, args):
    return walk_report(ix, args, tests_only=False)


def cmd_tests_for(ix, args):
    return walk_report(ix, args, tests_only=True)


def cmd_file(ix, args):
    path = relative(args.path)
    print(f"{path}:")
    for d, counts in ix.outline(path):
        use = ""
        if counts is not None:
            calls, values, maybe = counts
            use = f", {calls} callers"
            use += f", {values} used as a value" if values else ""
            use += f", {maybe} unsettled by name" if maybe else ""
            use += ": unreferenced" if not (calls or values or maybe) else ""
        print(f"  {d['line']}-{d['end']}  {d['kind']}  {d['qname']}{use}")
    if args.mermaid:
        rows = ix.db.execute("SELECT caller, target FROM calls WHERE path=? AND cls IN ('resolved', 'exact') AND caller IS NOT NULL "
                             "AND target LIKE ?", (path, path.replace("%", "_") + "#%")).fetchall()
        decls = {d["gid"]: d for d, _ in ix.outline(path)}
        levels = []
        for name, key in (("functions", lambda d: d["qname"]), ("containers", lambda d: d["container"] or "(top level)")):
            w = {}
            for a, b in rows:
                if a in decls and b in decls:
                    e = (key(decls[a]), key(decls[b]))
                    if e[0] != e[1]:
                        w[e] = w.get(e, 0) + 1
            levels.append((name, w))
        fns = [d["qname"] for d in decls.values() if d["kind"] == "fn"]
        print_mermaid(*mermaid(levels, {"functions": fns}), "edges are calls inside this file; callers from other files aren't drawn")
    return OK


def plural(n, word, many=None):
    return f"{n} {word if n == 1 else many or word + 's'}"


def _count(items):
    out = {}
    for x in items:
        out[x] = out.get(x, 0) + 1
    return out


KIND_NOTE = {"external": "external", "package": "package no setup maps to a file", "unresolved": "no such file"}


def cmd_deps(ix, args):
    m = Modules(ix.db, tests=not args.no_tests)
    if args.all:
        label, reached = m.walk(args.target, reverse=False)
        print(f"files {label} imports, directly or through other files:")
        for p, (depth, via) in sorted(reached.items(), key=lambda kv: (kv[1][0], kv[0])):
            print(f"{p}  [depth {depth}" + (f", via {via}]" if depth > 1 else "]"))
        print(plural(len(reached), "file"))
        scope = m.scope(args.target)[0]
        test = lambda p: p in reached or scope(p)  # noqa: E731
    else:
        label, rows = m.deps(args.target)
        print(f"imports in {label}:")
        for path, line, spec, target, kind, in_test in rows:
            cls = "internal" if kind == "internal" else KIND_NOTE[kind]
            print(f"{path}:{line}  {target if kind == 'internal' else spec}  [{cls}{', in a test' if in_test else ''}]")
        n = sum(1 for r in rows if r[4] == "internal")
        print(f"{plural(n, 'import')} of files in this checkout, {len(rows) - n} other{'' if len(rows) - n == 1 else 's'}")
        test = scope = m.scope(args.target)[0]
    unfollowed(m, test, scope, ix.state)
    return OK


def cmd_rdeps(ix, args):
    m = Modules(ix.db, tests=not args.no_tests)
    if args.all:
        label, reached = m.walk(args.target, reverse=True, source=args.source)
        where = f" under {args.source.rstrip('/')}/" if args.source else ""
        print(f"files{where} that import {label}, directly or through other files:")
        for p, (depth, via) in sorted(reached.items(), key=lambda kv: (kv[1][0], kv[0])):
            print(f"{p}  [depth {depth}" + (f", via {via}]" if depth > 1 else "]"))
        direct = sum(1 for d, _ in reached.values() if d == 1)
        print(f"{plural(len(reached), 'file')} ({direct} import{'s' if direct == 1 else ''} it directly)")
    else:
        label, rows = m.rdeps(args.target, args.source)
        print(f"imports of {label}" + (f" from under {args.source.rstrip('/')}/" if args.source else "") + ":")
        for path, line, target, in_test in rows:
            print(f"{path}:{line}  {target}  [internal{', in a test' if in_test else ''}]")
        print(f"{plural(len(rows), 'import')} from {plural(len({r[0] for r in rows}), 'file')}")
    unfollowed(m, lambda p: True, m.scope(args.target)[0], ix.state)
    return OK


def unfollowed(m, test, scope=None, state=None):
    """Name the imports map can't follow that could hide edges here: those in the scope's languages."""
    gaps = m.unmapped(test, m.families(scope) if scope else None)
    zb = (state or {}).get("zig_build") or {}
    reasons = zb.get("reasons") or {}
    if zb.get("status") == "read":
        package = "Zig module names that aren't one file in this checkout (the build says what each is)"
    else:
        package = ("Zig module names from the build, which map can't tie to a file (" +
                   (zb["note"] + "; or " if zb.get("note") else "") +
                   "if one is a file here, map it in the setup's [zig] packages; until then, edges through it are missing)")
    for kind, why in (("package", package),
                      ("unresolved", "relative imports of files that aren't in the checkout (often build output)")):
        some = sorted(((s, n) for k, s, n in gaps if k == kind), key=lambda g: (-g[1], g[0]))
        absent = "build.zig's default build has no module by that name" if zb.get("status") == "read" else None
        if some:
            said = {s: reasons.get(s) or (absent if kind == "package" else None) for s, _ in some}
            named = ", ".join(f"{s} ({n}{', ' + said[s] if said[s] else ''})" for s, n in some[:6])
            named += f", and {len(some) - 6} more" if len(some) > 6 else ""
            print(f"not followed: {why}: {named}")


def cmd_modules(ix, args):
    if args.depth < 1:
        raise MapError("--depth is how many folder levels to group by: 1 or more")
    m = Modules(ix.db, tests=not args.no_tests)
    edges, leaving, groups = m.folders(args.folder, args.depth)
    top = args.folder.strip().strip("/") or "the checkout"
    if args.mermaid:
        levels, nodes = [], {}
        for d in range(args.depth, 0, -1):
            e, _, g = m.folders(args.folder, d)
            levels.append((f"folders {d} level{'s' if d > 1 else ''} down", e))
            nodes[levels[-1][0]] = g
        print_mermaid(*mermaid(levels, nodes), f"edge labels count import sites; {plural(leaving, 'import')} leave {top}")
        return OK
    for (a, b), n in sorted(edges.items()):
        print(f"{a} -> {b}  [{n} import{'s' if n > 1 else ''}]")
    print(f"{plural(len(groups), 'folder')}, {plural(len(edges), 'edge')} between them; {plural(leaving, 'import')} leave {top}")
    inside = (lambda p: p.startswith(top + "/")) if top != "the checkout" else (lambda p: True)
    unfollowed(m, inside, inside, ix.state)
    return OK


def cmd_cycles(ix, args):
    m = Modules(ix.db, tests=not args.no_tests)
    groups, _graph, selfs = m.cycles(args.folder, args.flat)
    for g in groups:
        print(f"cycle group of {len(g)} files:")
        for p in g:
            print(f"  {p}")
        inner = m.inner_edges(g)
        if len(g) <= 12:
            for p, line, target in inner:
                print(f"    {p}:{line} -> {target}")
        else:
            print(f"    {len(inner)} imports inside this group; `map deps <file>` lists one file's")
    where = f"{'directly in' if args.flat else 'under'} {args.folder.strip().strip('/') or 'the checkout'}"
    print(f"{plural(len(groups), 'cycle group')} among the files {where}"
          + (("; 1 file imports itself" if len(selfs) == 1 else f"; {len(selfs)} files import themselves")
             + " (not counted)" if selfs else ""))
    return OK


def cmd_check(ix, args):
    name, settings = settings_for(args.checkout)
    rules = settings.get("rules") or []
    if not rules:
        rid = repo_id(args.checkout)
        raise SetupProblem((f"the setup {name} has no import rules." if name else f"no map setup matches this checkout ({rid}).")
                           + f" Write them in {os.path.join(map_home(), (name or 'custom-to-<name>'), 'config.toml')}"
                           + ("" if name else f' with [repo] id = "{rid}"')
                           + ": [[forbidden]], [[layers]], or [[independence]] tables (rules.md shows the format).")
    m = Modules(ix.db)
    edges = {(p, t) for p, out in m.out.items() for _l, t in out}
    for _kind, rule, pairs, _indirect, _ignore in rules:  # a misspelled folder would pass every check
        for folder in sorted({f for s, d in pairs for f in s + d}):
            try:
                m.scope(folder)
            except MapError:
                raise SetupProblem(f"rule {rule!r} names {folder}, but nothing in the map is under it") from None
    failed = 0
    for kind, rule, pairs, indirect, ignore in rules:
        chains = []
        for src, dst in pairs:
            chains += m.violations(src, dst, indirect, ignore)
        stale = [f"{a} -> {b}" for a, b in ignore if (a, b) not in edges]
        if not chains:
            print(f"PASS {rule}")
        else:
            failed += 1
            print(f"FAIL {rule}: {plural(len(chains), 'import')} break{'s' if len(chains) == 1 else ''} it")
            shown = chains if args.all else chains[:50]
            for chain in shown:
                hops = " -> ".join(f"{p}:{line}" if line else p for p, line in chain)
                print(f"  {hops}  [{'direct' if len(chain) == 2 else 'through ' + plural(len(chain) - 2, 'file')}]")
            if len(chains) > len(shown):
                print(f"  ... and {len(chains) - len(shown)} more (`--all` lists them)")
        for s in stale:
            print(f"  NOTE: ignore {s!r} matches no import; remove it")
    print(f"{plural(len(rules), 'rule')}, {failed} broken")
    return GATE if failed else OK


def cmd_find(ix, args):
    found = ix.find(args.pattern)
    for d in found[:200]:
        print(f"{d['path']}:{d['line']}  {d['qname']}  [{d['kind']}]")
    print(f"{len(found)} declarations" + (" (first 200 shown)" if len(found) > 200 else ""))
    return OK


def cmd_status(checkout, args):
    db, state = index.open_index(checkout)
    if db is None:
        print("no map of this checkout yet: run `map refresh`")
        return GATE
    ix = Index(db)
    current = inventory.fingerprint(checkout, inventory.files(checkout))
    stale = current != state.get("fingerprint")
    print(header(checkout, state, stale))
    if args.digest:
        print(f"digest {index.digest(db)}")
        return GATE if stale else OK
    by, errors, langs = ix.stats()
    print("files: " + ", ".join(f"{n} {lang}" for lang, n in langs))
    total = sum(n for _, _, n in by) or 1
    print("calls: " + ", ".join(f"{n} {cls}{': ' + reason if reason else ''} ({100 * n // total}%)" for cls, reason, n in by))
    name, _ = settings_for(checkout)
    print(f"setup: {name or 'none'}")
    zb = state.get("zig_build")
    if zb:
        print(f"zig build: {zb['status']}" + (f", {zb.get('names', 0)} module names tied to files" if zb["status"] == "read" else
                                               f" ({zb.get('note')})" if zb.get("note") else ""))
    if errors:
        print(f"parse errors in {len(errors)} files (facts near those lines may be missing):")
        for path, lines in errors[:50]:
            print(f"  {path}: lines {', '.join(str(x) for x in json.loads(lines)[:8])}")
    return GATE if stale else OK


def cmd_refresh(checkout, args):
    _, settings = settings_for(checkout)
    names, reasons, status, note = zigbuild.module_files(checkout)
    if status:
        mapped = settings.get("zig_packages") or {}  # a setup's own mapping wins over the build's
        settings = dict(settings, zig_packages={**names, **mapped})
        build = {"status": status, "note": note, "names": len(names),
                 "reasons": {n: r for n, r in reasons.items() if n not in mapped}}
    index.refresh(checkout, settings, zig_build=build if status else None)
    return OK


def cmd_engine(args):
    if args.action == "check":
        engine.load()
        print(f"engine: ast-grep-py {engine.VERSION} in {engine.engine_dir()}")
        return OK
    print(engine.install(args.yes))
    return OK


QUERIES = {"callers": cmd_callers, "callees": cmd_callees, "refs": cmd_refs, "impact": cmd_impact,
           "tests-for": cmd_tests_for, "file": cmd_file, "find": cmd_find, "deps": cmd_deps, "rdeps": cmd_rdeps,
           "modules": cmd_modules, "cycles": cmd_cycles, "check": cmd_check}


def parser():
    p = argparse.ArgumentParser(prog="map", description="Mechanical code maps of a git checkout.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("refresh", help="build or update the map of this checkout")
    st = sub.add_parser("status", help="the map's commit, freshness, coverage, and parse errors")
    st.add_argument("--digest", action="store_true", help="print a hash of the index's content")
    for name, helptext in (("callers", "who calls a function"), ("callees", "what a function calls"),
                           ("refs", "calls and uses as a value"), ("impact", "every function that reaches it"),
                           ("tests-for", "every test that reaches it")):
        q = sub.add_parser(name, help=helptext)
        q.add_argument("target", help="path:line, Container.name, or name")
        q.add_argument("--stale-ok", action="store_true")
        q.add_argument("--all", action="store_true", help="list every unresolved call, not the first 25")
        q.add_argument("--depth", type=int, default=50)
        if name in ("callers", "impact"):
            q.add_argument("--mermaid", action="store_true", help="also draw it as a Mermaid flowchart")
    f = sub.add_parser("file", help="a file's declarations with line ranges")
    f.add_argument("path")
    f.add_argument("--stale-ok", action="store_true")
    f.add_argument("--mermaid", action="store_true", help="also draw the calls inside the file")
    for name, helptext in (("deps", "what a file or folder imports"), ("rdeps", "who imports a file or folder")):
        q = sub.add_parser(name, help=helptext)
        q.add_argument("target", help="a file, or a folder for every file under it")
        q.add_argument("--all", action="store_true", help="directly or through other files")
        q.add_argument("--no-tests", action="store_true", help="leave out imports inside test blocks")
        q.add_argument("--stale-ok", action="store_true")
        if name == "rdeps":
            q.add_argument("--from", dest="source", help="only importers under this folder (a walk goes only through them)")
    md = sub.add_parser("modules", help="imports between folders")
    md.add_argument("folder", nargs="?", default="")
    md.add_argument("--depth", type=int, default=1, help="how many folder levels below it to group by")
    md.add_argument("--mermaid", action="store_true")
    md.add_argument("--no-tests", action="store_true")
    md.add_argument("--stale-ok", action="store_true")
    cy = sub.add_parser("cycles", help="groups of files that import each other")
    cy.add_argument("folder", nargs="?", default="")
    cy.add_argument("--flat", action="store_true", help="only the files directly in the folder")
    cy.add_argument("--no-tests", action="store_true")
    cy.add_argument("--stale-ok", action="store_true")
    ck = sub.add_parser("check", help="check the setup's import rules (forbidden, layers, independence)")
    ck.add_argument("--all", action="store_true", help="list every import that breaks a rule")
    ck.add_argument("--stale-ok", action="store_true")
    fd = sub.add_parser("find", help="declarations by name or glob")
    fd.add_argument("pattern")
    fd.add_argument("--stale-ok", action="store_true")
    df = sub.add_parser("diff", help="the functions and tests a change added, changed, or removed")
    df.add_argument("revisions", nargs="*", metavar="revision",
                    help="none: the working tree against HEAD; A: the working tree against A; A B or A..B: A against B; "
                         "A...B: their merge base against B")
    bd = sub.add_parser("build", help="a Zig build: its steps, their compilations, and the file each module name stands for")
    bd.add_argument("action", nargs="?", choices=["approve"], help="approve: record that the person agreed to run `zig build`")
    bd.add_argument("--has", metavar="FILE", help="only the steps whose compilations get the module rooted at this file")
    bd.add_argument("--step", help="only this top-level step")
    bd.add_argument("--yes", action="store_true", help="approve: the person agreed")
    e = sub.add_parser("engine", help="check or install the parsing engine")
    e.add_argument("action", choices=["check", "install"])
    e.add_argument("--yes", action="store_true", help="the person agreed to the download")
    lg = sub.add_parser("lang", help="language packs: list, new, check, approve")
    lg.add_argument("action", choices=["list", "new", "check", "approve"])
    lg.add_argument("name", nargs="?")
    lg.add_argument("--ext", action="append", default=[], help="new: a file extension, such as .rs (repeat for more)")
    lg.add_argument("--grammar", help="new: the ast-grep language name, such as rust")
    lg.add_argument("--yes", action="store_true", help="approve: the person agreed to run this indexer")
    return p


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.cmd == "engine":
            return cmd_engine(args)
        if args.cmd == "lang":
            return lang.main(args, lambda: top_level(os.getcwd()))
        if args.cmd == "build" and args.action == "approve":
            return zigbuild.approve(args.yes)  # an approval is the person's, not a checkout's
        checkout = top_level(os.getcwd())
        if args.cmd == "refresh":
            return cmd_refresh(checkout, args)
        if args.cmd == "status":
            return cmd_status(checkout, args)
        if args.cmd == "diff":
            return diff.cmd_diff(checkout, args)
        if args.cmd == "build":
            return zigbuild.cmd_build(checkout, args)
        ix, state, stale = load(checkout, getattr(args, "stale_ok", False))
        print(header(checkout, state, stale))
        args.checkout = checkout
        return QUERIES[args.cmd](ix, args)
    except Wait as err:
        print(f"WAIT: {err}")
        return WAIT
    except SetupProblem as err:
        print(f"SETUP: {err}")
        return SETUP
    except MapError as err:
        print(f"REFUSED: {err}")
        return GATE


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
