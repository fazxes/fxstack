"""Module questions over a built index: who imports what, folder graphs, cycles, layer rules, and diagrams.

Every edge is an import site the source states (`path:line`). Only internal edges, to a file in this checkout,
are followed. External imports and package names no setup maps are counted and named, never followed.
"""

from __future__ import annotations

import collections
import posixpath

from .base import MapError

# Mermaid's defaults, which a diagram can't raise (they are "secure" settings): past either, it refuses to draw.
MERMAID_EDGES = 500
MERMAID_TEXT = 50_000


FAMILY = {"zig": "zig", "python": "python", "typescript": "script", "tsx": "script", "javascript": "script"}


class Modules:
    def __init__(self, db, tests=True):
        rows = db.execute("SELECT path, line, spec, target, kind, in_test FROM imports ORDER BY path, line").fetchall()
        self.sites = [r for r in rows if tests or not r[5]]
        self.lang = dict(db.execute("SELECT path, lang FROM files"))
        self.files = set(self.lang)
        self.out = collections.defaultdict(list)  # file -> [(line, target)], internal edges only
        self.into = collections.defaultdict(list)  # file -> [(importer, line)]
        for path, line, _spec, target, kind, _t in self.sites:
            if kind == "internal" and target != path:
                self.out[path].append((line, target))
                self.into[target].append((path, line))
        self.known = self.files | set(self.into)  # code files, plus data files something imports

    # ------------------------------------------------------------------------------------------ scopes

    def scope(self, spec):
        """A file, or a folder (every file under it). Returns (test, label, is_folder)."""
        spec = relative(spec)
        if spec in self.known:
            return (lambda p: p == spec), spec, False
        folder = spec.rstrip("/")
        test = under(folder)
        if not any(test(p) for p in self.known):
            raise MapError(f"nothing under {spec or 'the checkout'} is in the map. `map status` lists what map reads.")
        return test, (folder + "/") if folder else "(the checkout)", True

    # ------------------------------------------------------------------------------------------ edges

    def deps(self, spec):
        test, label, _ = self.scope(spec)
        return label, [r for r in self.sites if test(r[0])]

    def rdeps(self, spec, source=None):
        """Direct import sites into the scope from outside it (and from under `source`, when given)."""
        test, label, _ = self.scope(spec)
        src = under(source) if source else (lambda p: True)
        rows = [(p, line, t, in_test) for p, line, _s, t, kind, in_test in self.sites
                if kind == "internal" and t and test(t) and not test(p) and src(p)]
        return label, rows

    def walk(self, spec, reverse, source=None):
        """Every file reached through imports: {file: (depth, via)}, via being the next file toward the scope."""
        test, label, _ = self.scope(spec)
        src = under(source) if source else (lambda p: True)
        start = sorted(p for p in self.known if test(p))
        seen = {p: (0, None) for p in start}
        frontier, depth = start, 0
        while frontier:
            depth += 1
            nxt = []
            for f in frontier:
                step = [p for p, _ in self.into[f]] if reverse else [t for _, t in self.out[f]]
                for p in step:
                    if p not in seen and (not reverse or src(p)):
                        seen[p] = (depth, f)
                        nxt.append(p)
            frontier = sorted(set(nxt))
        return label, {p: v for p, v in seen.items() if not test(p)}

    def unmapped(self, test, langs=None):
        """Package names and unresolved imports in files `test` accepts (and in `langs`, when given), which `map`
        can't follow: [(kind, spec, count)]. Imports never cross languages, so other languages' gaps don't matter."""
        c = collections.Counter((kind, spec) for p, _l, spec, _t, kind, _i in self.sites
                                if kind in ("package", "unresolved") and test(p)
                                and (langs is None or FAMILY.get(self.lang.get(p)) in langs))
        return [(k, s, n) for (k, s), n in sorted(c.items())]

    # ------------------------------------------------------------------------------------------ folders

    def folders(self, folder, depth):
        """Import counts between the folders `depth` levels below `folder`: ({(a, b): sites}, leaving, groups)."""
        folder = folder.strip().strip("/") if folder not in (".", "./") else ""
        test = under(folder)
        if not any(test(p) for p in self.known):
            raise MapError(f"nothing under {folder or 'the checkout'} is in the map.")
        edges, leaving, groups = collections.Counter(), 0, set()
        for p in self.known:
            if test(p):
                groups.add(group_of(p, folder, depth))
        for path, line, _s, target, kind, _i in self.sites:
            if kind != "internal" or not test(path):
                continue
            if not test(target):
                leaving += 1
                continue
            a, b = group_of(path, folder, depth), group_of(target, folder, depth)
            if a != b:
                edges[(a, b)] += 1
        return dict(edges), leaving, sorted(groups)

    # ------------------------------------------------------------------------------------------ cycles

    def cycles(self, folder, flat):
        """Groups of files that import each other (strongly connected, two or more files), largest first."""
        folder = folder.strip().strip("/") if folder not in (".", "./") else ""
        if flat:
            inside = {p for p in self.known if posixpath.dirname(p) == folder}
        else:
            inside = {p for p in self.known if under(folder)(p)}
        if not inside:
            raise MapError(f"no mapped files {'directly in' if flat else 'under'} {folder or 'the checkout'}.")
        graph = {p: sorted({t for _, t in self.out[p] if t in inside}) for p in sorted(inside)}
        groups = [sorted(g) for g in strongly_connected(graph) if len(g) > 1]
        groups.sort(key=lambda g: (-len(g), g))
        selfs = sorted({p for p in inside for _, t in self.out.get(p, []) if t == p})
        return groups, graph, selfs

    def families(self, test):
        return {FAMILY.get(self.lang.get(p)) for p in self.known if test(p)} - {None}

    def inner_edges(self, group):
        members = set(group)
        return [(p, line, t) for p in group for line, t in self.out[p] if t in members]

    # ------------------------------------------------------------------------------------------ rules

    def violations(self, sources, targets, indirect, ignore):
        """Imports from files under `sources` into files under `targets`, as [(chain of (file, line))].

        A direct import is one hop. With indirect, a source with no direct import gets its shortest chain: one
        reverse search from the targets gives every file its next hop, so the cost is one pass over the edges.
        """
        is_src, is_dst = any_under(sources), any_under(targets)
        skip = set(ignore)
        out = collections.defaultdict(list)
        for p, edges in self.out.items():
            for line, t in edges:
                if (p, t) not in skip:
                    out[p].append((line, t))
        found = []
        direct = set()
        for p in sorted(out):
            if is_src(p) and not is_dst(p):
                for line, t in out[p]:
                    if is_dst(t):
                        found.append([(p, line), (t, None)])
                        direct.add(p)
        if not indirect:
            return found
        nxt = {}  # file -> (line, next file) on a shortest path to any target
        into = collections.defaultdict(list)
        for p, edges in out.items():
            for line, t in edges:
                into[t].append((p, line))
        frontier = sorted(t for t in self.known if is_dst(t))
        reached = set(frontier)
        while frontier:
            new = []
            for t in frontier:
                for p, line in sorted(into[t]):
                    if p not in reached:
                        reached.add(p)
                        nxt[p] = (line, t)
                        new.append(p)
            frontier = sorted(new)
        for p in sorted(nxt):
            if is_src(p) and not is_dst(p) and p not in direct:
                chain, cur = [], p
                while cur in nxt:
                    line, t = nxt[cur]
                    chain.append((cur, line))
                    cur = t
                found.append(chain + [(cur, None)])
        return found


# ---------------------------------------------------------------------------------------------- helpers


def relative(path):
    """A path as the map stores it: no leading "./" (a leading dot that names a folder, like .github, stays)."""
    path = (path or "").strip()
    while path.startswith("./"):
        path = path[2:]
    return "" if path in (".", "/") else path


def under(folder):
    folder = (folder or "").strip().strip("/")
    if not folder or folder == ".":
        return lambda p: True
    return lambda p: p == folder or p.startswith(folder + "/")


def any_under(folders):
    tests = [under(f) for f in folders]
    return lambda p: any(t(p) for t in tests)


def group_of(path, folder, depth):
    rel = path[len(folder) + 1:] if folder else path
    parts = rel.split("/")[:-1][:depth]
    if not parts:
        return folder or "."
    return "/".join(([folder] if folder else []) + parts)


def strongly_connected(graph):
    """Tarjan's algorithm without recursion (a 245-file group would overflow Python's stack)."""
    index, low, on, stack, out = {}, {}, set(), [], []
    counter = 0
    for root in graph:
        if root in index:
            continue
        work = [(root, iter(graph[root]))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on.add(root)
        while work:
            node, it = work[-1]
            child = next(it, None)
            if child is not None:
                if child not in index:
                    index[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on.add(child)
                    work.append((child, iter(graph.get(child, []))))
                elif child in on:
                    low[node] = min(low[node], index[child])
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                group = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    group.append(w)
                    if w == node:
                        break
                out.append(group)
    return out


# ---------------------------------------------------------------------------------------------- Mermaid


def mermaid(levels, nodes_at=None):
    """A flowchart from the finest level that Mermaid will draw.

    levels: [(name, {(a, b): weight})], finest first. nodes_at: {name: [labels]} for nodes with no edges.
    Returns (text, note); the note says what was folded or dropped, and is None when nothing was.
    """
    first = levels[0][1]
    for name, edges in levels:
        text = flowchart(edges, (nodes_at or {}).get(name, ()))
        if len(edges) <= MERMAID_EDGES and len(text) <= MERMAID_TEXT:
            if name == levels[0][0]:
                return text, None
            return text, (f"folded to {name}: the full diagram has {len(first)} edges, and Mermaid draws at most "
                          f"{MERMAID_EDGES} edges and {MERMAID_TEXT:,} characters")
    name, edges = levels[-1]
    ranked = sorted(edges.items(), key=lambda kv: (-kv[1], kv[0]))
    keep = len(ranked[:MERMAID_EDGES])
    while True:
        text = flowchart(dict(ranked[:keep]))
        if len(text) <= MERMAID_TEXT or keep == 0:
            break
        keep = keep * 9 // 10
    return text, (f"folded to {name} and still too big: kept the {keep} edges with the most imports or calls, "
                  f"dropped {len(ranked) - keep} of {len(ranked)}")


def flowchart(edges, extra_nodes=()):
    labels = sorted({x for e in edges for x in e} | set(extra_nodes))
    ids = {lab: f"n{i}" for i, lab in enumerate(labels)}
    lines = ["flowchart LR"]
    lines += [f'  {ids[lab]}["{_label(lab)}"]' for lab in labels]
    for (a, b), w in sorted(edges.items()):
        lines.append(f"  {ids[a]} -->|{w}| {ids[b]}" if w > 1 else f"  {ids[a]} --> {ids[b]}")
    return "\n".join(lines)


def _label(text):
    return text.replace('"', "#quot;")
