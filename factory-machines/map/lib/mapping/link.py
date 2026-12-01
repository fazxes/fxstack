"""Calls and references for a pack language, from its SCIP index. What the index can't vouch for is name-only.

For each file the index covers, with the same content it had when indexed:
  a reference whose symbol is defined in the repo  -> exact; a call when the source after it is `(`
                                                      (after optional generic arguments), else a use as a value
  a symbol with no definition, from another package -> external
  a symbol with no definition, from the repo's own package, or a `local` symbol with no definition in its own
  file (the indexer couldn't link it across files)  -> name-only
Every name followed by `(` that the index has no occurrence for (a macro body, code built only on another
platform) stays a name-only call, and so does every call in a file the index doesn't cover or that changed
after indexing. Without an index, every call is name-only. Nothing is dropped.
"""

from __future__ import annotations

import bisect

from . import scip
from .extract import FN_KINDS, call_follows


class _Spans:
    """The innermost function or test around a character index in one file."""

    def __init__(self, path, decls):
        spans = sorted((d["start_byte"], -d["end_byte"], i) for i, d in enumerate(decls) if d["kind"] in FN_KINDS)
        self.path = path
        self.starts = [s for s, _, _ in spans]
        self.rest = [(-e, i) for _, e, i in spans]
        self.decls = decls

    def at(self, index):
        k = bisect.bisect_right(self.starts, index)
        for j in range(k - 1, -1, -1):
            end, i = self.rest[j]
            if end > index:
                return f"{self.path}#{i}"
        return None


def _package(symbol):
    parts = symbol.split(" ")
    return " ".join(parts[:3]) if len(parts) >= 5 else symbol


def _display(symbol):
    return symbol.rsplit(" ", 1)[-1].replace("`", "")


def name_only_rows(path, f, reason):
    rows = []
    for c in f["calls"]:
        caller = f"{path}#{c['in']}" if c["in"] >= 0 else None
        rows.append({"path": path, "line": c["line"], "col": c["col"], "caller": caller, "target": None,
                     "cls": "name-only", "reason": reason, "external": None, "chain": ".".join(c["chain"])})
    return rows


def decorator_refs(facts):
    """A decorated function is used by its decorator, which receives it: one use as a value per decorator."""
    return [{"path": path, "line": d["decorated"], "col": 1, "caller": None, "target": f"{path}#{i}", "chain": "@decorator"}
            for path, f in sorted(facts.items()) for i, d in enumerate(f["decls"]) if d.get("decorated")]


def link(facts: dict, text_of, docs, indexed: dict, current: dict, no_index_reason: str):
    """(calls, refs) for one pack language. facts: {path: facts} of this language; text_of(path) the file's text;
    docs: the read index or None; indexed: {path: blob} when the index was built; current: {path: blob} now."""
    calls, refs = [], decorator_refs(facts)
    if docs is None:
        for path, f in sorted(facts.items()):
            calls += name_only_rows(path, f, no_index_reason)
        return calls, refs
    by_path = {}
    for d in docs:
        if d["path"] in by_path:  # the same file in two projects: one document
            by_path[d["path"]]["occurrences"] = by_path[d["path"]]["occurrences"] + d["occurrences"]
        else:
            by_path[d["path"]] = dict(d)
    defs, repo_packages = {}, set()
    for d in by_path.values():
        for occ in d["occurrences"]:
            sym, roles = occ[4], occ[5]
            if roles & scip.DEFINITION and not sym.startswith("local "):
                defs.setdefault(sym, (d["path"], occ[0], occ[1], d["encoding"]))
                repo_packages.add(_package(sym))
    lines_cache = {}

    def lines(path):
        if path not in lines_cache:
            try:
                lines_cache[path] = text_of(path).split("\n")
            except OSError:
                lines_cache[path] = []
        return lines_cache[path]

    decl_at_cache = {}

    def decl_at(path, line0, col, encoding):
        """The gid of the declaration whose name is at (line0, col), or None when it isn't one map lists."""
        key = (path, line0, col)
        if key not in decl_at_cache:
            gid = None
            f = facts.get(path)
            src = lines(path)
            if f is not None and line0 < len(src):
                at = scip.column(src[line0], col, encoding)
                for i, dd in enumerate(f["decls"]):
                    if dd["line"] == line0 + 1 and src[line0][at:].startswith(dd["name"] or "\0"):
                        gid = f"{path}#{i}"
                        break
            decl_at_cache[key] = gid
        return decl_at_cache[key]

    for path, f in sorted(facts.items()):
        doc = by_path.get(path)
        if doc is None:
            calls += name_only_rows(path, f, "not in the index")
            continue
        if indexed.get(path) != current.get(path):
            calls += name_only_rows(path, f, "changed since the index")
            continue
        src = lines(path)
        starts = [0]
        for ln in src:
            starts.append(starts[-1] + len(ln) + 1)
        spans = _Spans(path, f["decls"])
        enc = doc["encoding"]
        local_defs = {o[4]: (o[0], o[1]) for o in doc["occurrences"] if o[5] & scip.DEFINITION and o[4].startswith("local ")}
        import_lines = {s["line"] for s in f.get("modules", [])}
        # A declaration's own name is never a call, even when the indexer records it as a reference (a method
        # that implements another one's type, such as a wrapper's `commit(...) {`).
        decl_names = {(dd["line"] - 1, dd.get("col", 0) - 1) for dd in f["decls"]}
        covered = set()
        for line0, col, end_line, end_col, sym, roles in doc["occurrences"]:
            if line0 >= len(src) or end_line >= len(src):
                continue
            start = scip.column(src[line0], col, enc)
            covered.add((line0, start))
            if roles & scip.DEFINITION or roles & scip.IMPORT or (line0 + 1) in import_lines or (line0, start) in decl_names:
                continue
            end = scip.column(src[end_line], end_col, enc)
            is_call = call_follows(src[end_line], end)
            name = src[line0][start:end] if end_line == line0 else sym
            base = {"path": path, "line": line0 + 1, "col": start + 1, "caller": spans.at(starts[line0] + start),
                    "chain": name}
            if sym.startswith("local "):
                if sym not in local_defs:
                    if is_call:
                        calls.append(dict(base, target=None, cls="name-only", reason="the indexer couldn't link it",
                                          external=None))
                    continue
                target = decl_at(path, local_defs[sym][0], local_defs[sym][1], enc)
            elif sym in defs:
                dpath, dl, dc, denc = defs[sym]
                target = decl_at(dpath, dl, dc, denc)
            else:
                if is_call:
                    if _package(sym) in repo_packages:
                        calls.append(dict(base, target=None, cls="name-only", reason="defined nowhere in the index",
                                          external=None))
                    else:
                        calls.append(dict(base, target=None, cls="external", reason=None, external=_display(sym)))
                continue
            if is_call:
                calls.append(dict(base, target=target, cls="exact",
                                  reason=None if target else "not a function map lists", external=None))
            elif target is not None:
                tpath, ti = target.rsplit("#", 1)
                if facts[tpath]["decls"][int(ti)]["kind"] in FN_KINDS:
                    refs.append(dict(base, target=target))
        for c in f["calls"]:
            if (c["line"] - 1, c["col"] - 1) not in covered:
                caller = f"{path}#{c['in']}" if c["in"] >= 0 else None
                calls.append({"path": path, "line": c["line"], "col": c["col"], "caller": caller, "target": None,
                              "cls": "name-only", "reason": "not in the index", "external": None,
                              "chain": ".".join(c["chain"])})
    seen = set()
    out = []
    for r in calls:
        k = (r["path"], r["line"], r["col"], r["target"], r["cls"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    rseen = set()
    rout = []
    for r in refs:
        k = (r["path"], r["line"], r["col"], r["target"])
        if k not in rseen:
            rseen.add(k)
            rout.append(r)
    return out, rout
