"""Questions over a built index. Every answer line is `path:line  name  [class]`.

Classes: resolved (Zig: map followed what the source states), exact (a pack language: its SCIP index named
the definition), unresolved: <reason> (Zig: a call by the same name whose target needs inference),
name-only: <reason> (a pack language: a call by the same name the index doesn't vouch for), and for uses of a
function as a value, "used as a value" (calls through it can't be followed). Lists are complete unless a line
says how many more there are.
"""

from __future__ import annotations

import fnmatch

from .base import MapError
from .modules import relative

FN = ("fn",)
UNRESOLVED_SHOWN = 25


class Index:
    def __init__(self, db, state=None):
        self.db = db
        self.state = state or {}  # the map's state.json: how it was built

    def decl(self, gid):
        row = self.db.execute("SELECT gid, path, name, qname, kind, container, line, end_line FROM decls WHERE gid=?", (gid,)).fetchone()
        return _decl(row) if row else None

    def target(self, spec: str, kinds=FN) -> dict:
        """One declaration from path:line, Container.name, or name. Several matches refuse with the list."""
        rows = []
        if ":" in spec and spec.rsplit(":", 1)[1].isdigit():
            path, line = spec.rsplit(":", 1)
            path, line = relative(path), int(line)
            exact = self.db.execute("SELECT gid, path, name, qname, kind, container, line, end_line FROM decls "
                                    "WHERE path=? AND line=?", (path, line)).fetchall()
            rows = [r for r in exact if r[4] in kinds] or exact
            if not rows:
                inside = self.db.execute("SELECT gid, path, name, qname, kind, container, line, end_line FROM decls "
                                         "WHERE path=? AND line<=? AND end_line>=? AND kind IN ('fn','test') "
                                         "ORDER BY line DESC LIMIT 1", (path, line, line)).fetchall()
                rows = inside
            if not rows:
                known = self.db.execute("SELECT 1 FROM files WHERE path=?", (path,)).fetchone()
                raise MapError(f"no declaration at {spec}" + ("" if known else f": {path} isn't in the map"))
        else:
            rows = self.db.execute("SELECT gid, path, name, qname, kind, container, line, end_line FROM decls WHERE qname=?",
                                   (spec,)).fetchall()
            if not rows:
                rows = self.db.execute("SELECT gid, path, name, qname, kind, container, line, end_line FROM decls WHERE name=?",
                                       (spec,)).fetchall()
            rows = [r for r in rows if r[4] in kinds] or rows
        if not rows:
            raise MapError(f"nothing named {spec} in the map. Try `map find {spec}`.")
        if len(rows) > 1:
            listed = "\n".join(f"{r[1]}:{r[6]}  {r[3]}  [{r[4]}]" for r in sorted(rows, key=lambda r: (r[1], r[6])))
            raise MapError(f"{spec} names {len(rows)} declarations. Ask again with one of these:\n{listed}")
        return _decl(rows[0])

    def callers(self, d):
        resolved = self.db.execute("SELECT c.path, c.line, c.caller, c.cls FROM calls c WHERE c.target=? "
                                   "ORDER BY c.path, c.line, c.col", (d["gid"],)).fetchall()
        as_value = self.db.execute("SELECT r.path, r.line, r.caller FROM refs r WHERE r.target=? ORDER BY r.path, r.line, r.col",
                                   (d["gid"],)).fetchall()
        maybe = self.db.execute("SELECT c.path, c.line, c.caller, c.cls || ': ' || c.reason FROM calls c JOIN files f ON f.path = c.path "
                                "WHERE c.target IS NULL AND c.cls IN ('unresolved', 'name-only') AND c.last=? "
                                "AND c.reason NOT IN ('not-a-function') "
                                "AND f.lang IN (" + ",".join("?" * len(self.family(d))) + ") ORDER BY c.path, c.line, c.col",
                                (d["name"], *self.family(d))).fetchall()
        return resolved, as_value, maybe

    def family(self, d):
        """Languages whose calls can reach d: its own (a pack covers every extension of its language)."""
        row = self.db.execute("SELECT lang FROM files WHERE path=?", (d["path"],)).fetchone()
        return (row[0] if row else "zig",)

    def callees(self, d):
        return self.db.execute("SELECT c.path, c.line, c.target, c.cls, c.reason, c.external, c.chain FROM calls c WHERE c.caller=? "
                               "ORDER BY c.line, c.col", (d["gid"],)).fetchall()

    def name_of(self, gid):
        if gid is None:
            return "(top level)"
        row = self.db.execute("SELECT qname, kind FROM decls WHERE gid=?", (gid,)).fetchone()
        if row is None:
            return "?"
        return ("test " + repr(row[0])) if row[1] == "test" else row[0]

    def reach(self, d, max_depth=50):
        """Everything above d through resolved calls: {gid: (depth, via)}, plus what couldn't be followed."""
        seen = {d["gid"]: (0, None)}
        frontier = [d["gid"]]
        gaps = []  # (gid whose callers are incomplete, kind, count)
        depth = 0
        while frontier and depth < max_depth:
            depth += 1
            nxt = []
            for gid in frontier:
                node = self.decl(gid)
                for (caller,) in self.db.execute("SELECT DISTINCT caller FROM calls WHERE target=? AND caller IS NOT NULL", (gid,)):
                    if caller not in seen:
                        seen[caller] = (depth, gid)
                        nxt.append(caller)
                values = self.db.execute("SELECT COUNT(*) FROM refs WHERE target=?", (gid,)).fetchone()[0]
                if values:
                    gaps.append((gid, "used as a value", values))
                if node is not None:
                    fam = self.family(node)
                    maybe = self.db.execute("SELECT COUNT(*) FROM calls c JOIN files f ON f.path = c.path WHERE c.target IS NULL "
                                            "AND c.cls IN ('unresolved', 'name-only') AND c.last=? "
                                            "AND c.reason NOT IN ('not-a-function', 'unknown') "
                                            "AND f.lang IN (" + ",".join("?" * len(fam)) + ")", (node["name"], *fam)).fetchone()[0]
                    if maybe:
                        gaps.append((gid, "unresolved or name-only calls by that name", maybe))
            frontier = [g for g in nxt if (self.decl(g) or {}).get("kind") != "test"]
        return seen, gaps

    def outline(self, path):
        rows = self.db.execute("SELECT gid, path, name, qname, kind, container, line, end_line FROM decls WHERE path=? "
                               "ORDER BY line", (path,)).fetchall()
        if not rows and not self.db.execute("SELECT 1 FROM files WHERE path=?", (path,)).fetchone():
            raise MapError(f"{path} isn't in the map (map reads Zig and the languages it has packs for: `map lang list`).")
        out = []
        for r in rows:
            d = _decl(r)
            # For a function: (calls, uses as a value, unresolved calls by its name), the same rows `callers` lists.
            out.append((d, tuple(len(x) for x in self.callers(d)) if d["kind"] == "fn" else None))
        return out

    def find(self, pattern):
        rows = self.db.execute("SELECT gid, path, name, qname, kind, container, line, end_line FROM decls ORDER BY path, line").fetchall()
        return [_decl(r) for r in rows if fnmatch.fnmatchcase(r[2], pattern) or fnmatch.fnmatchcase(r[3], pattern)]

    def stats(self):
        by = self.db.execute("SELECT cls, COALESCE(reason, ''), COUNT(*) FROM calls GROUP BY cls, reason ORDER BY 3 DESC").fetchall()
        errors = [(p, e) for p, e in self.db.execute("SELECT path, errors FROM files WHERE errors != '[]' ORDER BY path")]
        langs = self.db.execute("SELECT lang, COUNT(*) FROM files GROUP BY lang ORDER BY 2 DESC").fetchall()
        return by, errors, langs


def _decl(row):
    gid, path, name, qname, kind, container, line, end = row
    return {"gid": gid, "path": path, "name": name, "qname": qname, "kind": kind, "container": container, "line": line, "end": end}
