"""Links every Zig call and reference to the declaration it names, and every import to its file.

Zig is the one language map resolves itself (no Zig indexer exists). Other languages come from packs: their
calls are linked by link.py through a SCIP index, and their imports here, by the pack's import style
(python-modules or tsconfig-paths).

Only what the source states is followed: names in scope, imports, declarations, written types, and written
return types. When a step needs inference, the call is unresolved with a reason, never guessed:
  generic        the value's type is a parameter (anytype, a type function, a type parameter)
  fn-pointer     the callee is a value holding a function
  inferred-type  the value's type is never written (a local set from something map can't follow, a capture)
  unknown        the name isn't declared anywhere map can see
  complex        the callee is an expression map doesn't follow (indexing, dereference, optional unwrap)
"""

from __future__ import annotations

import bisect
import os
import posixpath
import re
import sys


# Top-level standard library modules: a Python import of one is external even when a repo file shares its name.
STDLIB = frozenset(getattr(sys, "stdlib_module_names", ()))

ZIG_PRIMITIVES = {"void", "bool", "noreturn", "type", "anyerror", "anyopaque", "comptime_int", "comptime_float",
                  "usize", "isize", "c_int", "c_uint", "c_long", "c_ulong", "c_char", "f16", "f32", "f64", "f80", "f128"}


class Thing:
    """What a name or chain stands for while resolving: a file, a type, a value of a type, a decl, or outside."""
    __slots__ = ("kind", "path", "container", "gid", "why")

    def __init__(self, kind, path=None, container=None, gid=None, why=None):
        self.kind, self.path, self.container, self.gid, self.why = kind, path, container, gid, why

    def __repr__(self):  # pragma: no cover - debugging aid
        return f"Thing({self.kind}, {self.path}, {self.container}, {self.gid}, {self.why})"


def unresolved(why):
    return Thing("unresolved", why=why)


class Program:
    def __init__(self, facts_by_path: dict, settings: dict = None):
        self.facts = facts_by_path
        self.settings = settings or {}
        self.decls = {}       # gid -> decl (with "path" and "i")
        self.top = {}         # path -> {name: gid}
        self.members = {}     # (path, container) -> {name: gid}
        self.containers = {}  # (path, container) -> gid of the decl that defines it
        for path, f in facts_by_path.items():
            self.top[path] = {}
            for i, d in enumerate(f["decls"]):
                gid = f"{path}#{i}"
                d = dict(d, path=path, i=i, gid=gid)
                self.decls[gid] = d
                if d["kind"] == "test":
                    continue
                if d["container"]:
                    self.members.setdefault((path, d["container"]), {}).setdefault(d["name"], gid)
                else:
                    self.top[path].setdefault(d["name"], gid)
                full = (d["container"] + "." if d["container"] else "") + d["name"]
                if d["kind"] in ("class",) or (d.get("init") or {}).get("kind") in ("container", "object"):
                    self.containers[(path, full)] = gid
        self._locals = {}  # (path, scope, name) -> that scope's locals with the name, in line order
        for path, f in facts_by_path.items():
            for l in f["locals"]:
                self._locals.setdefault((path, l["in"], l["name"]), []).append(l)
        for v in self._locals.values():
            v.sort(key=lambda l: l["line"])
        self._type_cache = {}  # (path, container, text) -> Thing: a written type means the same at every use
        self._decl_cache = {}  # gid -> Thing: what a declaration stands for doesn't depend on who names it
        self.styles = self.settings.get("styles") or {}  # pack name -> import style
        self.py_modules = self._python_modules()
        self.zig_packages = {k: v for k, v in (self.settings.get("zig_packages") or {}).items()}
        # Each tsconfig.json as {dir, paths, paths_dir, base_url}, nearest (longest folder) first.
        self.ts_configs = sorted(self.settings.get("ts_configs") or [], key=lambda c: -len(c["dir"]))
        self.all_files = frozenset(self.settings.get("all_files") or ())  # every checkout file, code or not

    # ------------------------------------------------------------------------------------------ shared

    def qualified(self, gid) -> str:
        d = self.decls[gid]
        return (d["container"] + "." if d["container"] else "") + d["name"]

    def resolve_all(self):
        """Every call and reference: (path, site, target gid or None, class, reason, external name)."""
        calls, refs = [], []
        fn_names = {d["name"] for d in self.decls.values() if d["kind"] == "fn"}
        for path, f in sorted(self.facts.items()):
            lang = f["lang"]
            if lang != "zig":
                continue  # a pack language: link.py links its calls
            for c in f["calls"]:
                t = self.resolve_chain(path, lang, c["chain"], c["in"], c["line"], call=True)
                calls.append(self._row(path, c, t))
            for r in f["refs"]:
                if not r["chain"] or r["chain"][-1] not in fn_names:
                    continue  # names no function anywhere: a value, not a function
                t = self.resolve_chain(path, lang, r["chain"], r["in"], r["line"], call=False)
                if t.kind == "decl" and self.decls[t.gid]["kind"] == "fn":
                    refs.append(self._row(path, r, t))
        return calls, refs

    def module_edges(self):
        """Every import site as {path, line, spec, target, kind, in_test}.

        kind: internal (target is a file in the checkout), external (std, the standard library, or a package from
        outside), package (a Zig named module no setup maps to a file), or unresolved (a relative path that isn't a
        file here). Python counts the modules an import names, not the parent packages Python runs first.
        """
        rows = []
        for path, f in sorted(self.facts.items()):
            tests = {i for i, d in enumerate(f["decls"]) if d["kind"] == "test"}
            for s in f.get("modules", []):
                style = "zig" if f["lang"] == "zig" else self.styles.get(f["lang"], "")
                for target, kind in self._module_targets(path, style, s):
                    rows.append({"path": path, "line": s["line"], "spec": ("." * s.get("level", 0)) + s["spec"],
                                 "target": target, "kind": kind, "in_test": s["in"] in tests})
        return rows

    def _module_targets(self, path, style, s):
        spec = s["spec"]
        if style == "zig":
            t = self.zig_import(path, spec)
            if t.kind == "module":
                return [(t.path, "internal")]
            if spec in ("std", "builtin", "root"):
                return [(None, "external")]
            return [(None, "package" if t.kind == "external" else "unresolved")]
        if style == "python-modules":
            level = s.get("level", 0)
            if not level and spec.split(".")[0] in STDLIB:
                return [(None, "external")]
            hits = [self.py_module(path, spec, level) if spec or level else None]
            hits += [self.py_module(path, (spec + "." if spec else "") + n, level) for n in s.get("names", [])]
            hits = [h for h in dict.fromkeys(hits) if h and h != path]
            if hits:
                return [(h, "internal") for h in hits]
            return [(None, "unresolved" if level else "external")]
        target = self.ts_module(path, spec) or self.ts_alias(path, spec) or self._data_file(path, spec)
        if target:
            return [(target, "internal")] if target != path else []
        return [(None, "unresolved" if spec.startswith(".") else "external")]

    def _data_file(self, from_path, spec):
        """An import of a checkout file map doesn't parse (JSON, CSS): still an edge to that file."""
        if not spec.startswith("."):
            return None
        target = posixpath.normpath(posixpath.join(posixpath.dirname(from_path), spec))
        return target if target in self.all_files else None

    def ts_alias(self, from_path, spec):
        """A non-relative TypeScript import through the nearest tsconfig's `paths` (or `baseUrl`), as tsc resolves it."""
        cfg = None
        for c in self.ts_configs:  # longest folder first: the nearest tsconfig.json above the file
            if not c["dir"] or from_path.startswith(c["dir"] + "/"):
                cfg = c
                break
        if cfg is None:
            return None
        best = None  # tsc picks the pattern with the longest prefix before its `*`
        for pattern, subs in cfg["paths"].items():
            if "*" in pattern:
                pre, post = pattern.split("*", 1)
                if spec.startswith(pre) and spec.endswith(post) and len(spec) >= len(pre) + len(post):
                    if best is None or len(pre) > len(best[0]):
                        best = (pre, subs, spec[len(pre):len(spec) - len(post)])
            elif spec == pattern:
                best = (pattern + "\0", subs, "")  # an exact pattern beats every wildcard
                break
        tries = [(cfg["paths_dir"], s.replace("*", best[2])) for s in best[1]] if best else []
        if cfg["base_url"] is not None:  # with baseUrl, a bare name is also tried against it
            tries.append((cfg["base_url"], spec))
        for root, t in tries:
            found = self.ts_file(posixpath.normpath(posixpath.join(root, t)) if root else posixpath.normpath(t))
            if found:
                return found
        return None

    def _row(self, path, site, t):
        caller = f"{path}#{site['in']}" if site["in"] >= 0 else None
        base = {"path": path, "line": site["line"], "col": site["col"], "caller": caller, "chain": ".".join(site["chain"])}
        if t.kind == "decl" and self.decls[t.gid]["kind"] in ("fn", "class"):
            gid = t.gid
            if self.decls[gid]["kind"] == "class":  # a constructor call: Python Class(), TypeScript new C()
                init = self.members.get((self.decls[gid]["path"], self.qualified(gid)), {})
                gid = init.get("__init__") or init.get("constructor") or gid
            return dict(base, target=gid, cls="resolved", reason=None, external=None)
        if t.kind == "external":
            return dict(base, target=None, cls="external", reason=None, external=t.why)
        if t.kind == "unresolved":
            return dict(base, target=None, cls="unresolved", reason=t.why, external=None)
        return dict(base, target=None, cls="unresolved", reason="not-a-function", external=None)

    def resolve_chain(self, path, lang, chain, scope, line, call):
        if not chain or chain[0].startswith("?"):
            return unresolved("complex")
        return self.zig_chain(path, chain, scope, line)

    def scope_decl(self, path, scope):
        return self.decls.get(f"{path}#{scope}") if scope is not None and scope >= 0 else None

    def local(self, path, scope, name, line):
        """The latest local named name before line in the scope, as (type text, init chain)."""
        found = self._locals.get((path, scope, name))
        if not found:
            return None
        if not line:
            return found[-1]
        k = bisect.bisect_right([l["line"] for l in found], line)
        # The latest one at or before the use; when it's declared later (a later block), the first one.
        return found[k - 1] if k else found[0]

    def member(self, path, container, name):
        gid = self.members.get((path, container), {}).get(name)
        return gid

    # ------------------------------------------------------------------------------------------ Zig

    def zig_import(self, from_path, literal):
        if literal in ("std", "builtin", "root"):
            return Thing("external", why=literal)
        if literal.endswith(".zig") or "/" in literal:
            target = posixpath.normpath(posixpath.join(posixpath.dirname(from_path), literal))
            if target in self.facts:
                return Thing("module", path=target)
            return unresolved("unknown")
        mapped = self.zig_packages.get(literal)
        if mapped and mapped in self.facts:
            return Thing("module", path=mapped)
        return Thing("external", why=literal)

    def zig_name(self, path, container, name):
        """Zig container scoping: the container's decls, then each enclosing container's, then the file's."""
        c = container
        while True:
            gid = self.member(path, c, name) if c else self.top.get(path, {}).get(name)
            if gid:
                return gid
            if not c:
                return None
            c = c.rpartition(".")[0]

    def zig_decl_thing(self, gid, depth=0):
        """What a Zig decl stands for when named: a file, a type, a value of its written type, or itself."""
        hit = self._decl_cache.get(gid)
        if hit is not None:
            return hit
        thing = self._zig_decl_thing(gid, depth)
        if depth == 0 or thing.kind != "unresolved" or thing.why != "complex":  # a depth cut-off isn't the answer
            self._decl_cache[gid] = thing
        return thing

    def _zig_decl_thing(self, gid, depth=0):
        d = self.decls[gid]
        if depth > 12:
            return unresolved("complex")
        if d["kind"] == "fn":
            return Thing("decl", gid=gid)
        init = d.get("init") or {}
        k = init.get("kind")
        if k == "import":
            return self.zig_import(d["path"], init["path"])
        if k == "container":
            return Thing("type", path=d["path"], container=self.qualified(gid))
        if k == "this":
            return Thing("type", path=d["path"], container=d["container"])
        if d.get("type"):
            return self.zig_type(d["path"], d["container"], d["type"], depth + 1, value=True)
        if k == "alias":
            return self.zig_walk(d["path"], d["container"], init["chain"], None, d["line"], depth + 1)
        if k == "call":
            return self.zig_walk(d["path"], d["container"], init["chain"], None, d["line"], depth + 1)
        return unresolved("inferred-type")

    def zig_type(self, path, container, text, depth=0, value=False):
        """A written Zig type, as the type it names. value=True means 'a value of this type'."""
        key = (path, container, text)
        hit = self._type_cache.get(key)
        if hit is not None:
            return hit
        thing = self._zig_type(path, container, text, depth)
        if thing.kind != "unresolved" or thing.why != "complex":
            self._type_cache[key] = thing
        return thing

    def _zig_type(self, path, container, text, depth=0):
        t = text.strip()
        if "!" in t and not t.startswith("fn") and "(" not in t.split("!")[-1][:1]:
            t = t.rsplit("!", 1)[1].strip()
        while True:
            m = re.match(r"^(\*\s*const\s+|\*\s*|\?|\[\]\s*const\s+|\[\]|\[\*\]|\[\*:[^\]]*\]|\[[^\]]*\]|const\s+|volatile\s+)", t)
            if not m:
                break
            t = t[m.end():].strip()
        if t.startswith("fn") or t.startswith("*const fn"):
            return unresolved("fn-pointer")
        if t in ("anytype", "type"):
            return unresolved("generic")
        if t in ZIG_PRIMITIVES or re.match(r"^[iu]\d+$", t):
            return Thing("external", why=t)
        if t == "@This()":
            return Thing("type", path=path, container=container)
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_.]*)\((.*)\)$", t)
        if m:
            # Name(args): a written generic type. When Name is a fn returning a struct map has read, its methods
            # are that struct's decls; anything else (std.ArrayList(u8), a type parameter) stays unresolved.
            maker = self.zig_walk(path, container, m.group(1).split("."), None, 0, depth + 1)
            if maker.kind == "decl":
                d = self.decls[maker.gid]
                if d.get("returns") == "type" and (d["path"], self.qualified(maker.gid)) in self.members:
                    return Thing("type", path=d["path"], container=self.qualified(maker.gid))
            if maker.kind == "external":
                return Thing("external", why=maker.why + "(...)")
            return unresolved("generic")
        if "(" in t:
            return unresolved("generic")
        parts = t.split(".")
        if not all(re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", p) for p in parts):
            return unresolved("complex")
        thing = self.zig_walk(path, container, parts, None, 0, depth + 1)
        return thing

    def zig_local_type(self, path, scope, line, text, depth):
        """A written type that names a type declared inside the same function."""
        t = re.sub(r"^[*?\s]*(const\s+)?", "", text.strip())
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", t):
            return None
        loc = self.local(path, scope, t, line)
        if loc is not None and loc["init"] and loc["init"][0].startswith("@local:"):
            return Thing("type", path=path, container=loc["init"][0][len("@local:"):])
        return None

    def zig_walk(self, path, container, chain, scope, line, depth=0):
        """Resolves a Zig name chain in (path, container), with scope the enclosing fn decl index or None."""
        if depth > 16:
            return unresolved("complex")
        head, rest = chain[0], chain[1:]
        if head == "@This":
            thing = Thing("type", path=path, container=container)
        elif head.startswith("@local:"):
            thing = Thing("type", path=path, container=head[len("@local:"):])
        elif head.startswith("@import:"):
            thing = self.zig_import(path, head[len("@import:"):])
        elif head.startswith("@"):
            return unresolved("complex")
        else:
            thing = None
            fn = self.scope_decl(path, scope)
            if fn is not None:
                for pname, ptype in fn.get("params") or []:
                    if pname == head:
                        if ptype is None:
                            return unresolved("inferred-type")
                        thing = self.zig_type(path, fn["container"], ptype, depth + 1, value=True)
                        if thing.kind == "unresolved" and thing.why == "fn-pointer" and rest:
                            return unresolved("complex")
                        break
                if thing is None:
                    loc = self.local(path, scope, head, line)
                    if loc is not None:
                        if loc["type"]:
                            thing = self.zig_local_type(path, scope, line, loc["type"], depth) or \
                                self.zig_type(path, fn["container"], loc["type"], depth + 1, value=True)
                        elif loc["init"] and not loc["init"][0].startswith("?"):
                            thing = self.zig_walk(path, fn["container"], loc["init"], scope, line, depth + 1)
                        else:
                            return unresolved("inferred-type")
            if thing is None:
                gid = self.zig_name(path, fn["container"] if fn is not None else container, head)
                if gid is None:
                    return unresolved("unknown")
                thing = self.zig_decl_thing(gid, depth + 1)
        for part in rest:
            if thing.kind in ("unresolved", "external"):
                if thing.kind == "external":
                    thing = Thing("external", why=f"{thing.why}.{part}")
                    continue
                return thing
            if part == "()":
                if thing.kind == "decl" and self.decls[thing.gid]["kind"] == "fn":
                    d = self.decls[thing.gid]
                    if d.get("returns") == "type" and (d["path"], self.qualified(thing.gid)) in self.members:
                        thing = Thing("type", path=d["path"], container=self.qualified(thing.gid))  # a generic type
                        continue
                    if not d.get("returns"):
                        return unresolved("inferred-type")
                    thing = self.zig_type(d["path"], d["container"], d["returns"], depth + 1, value=True)
                    continue
                return unresolved("fn-pointer" if thing.kind == "value" else "complex")
            thing = self.zig_member(thing, part, depth)
        return thing

    def zig_member(self, thing, part, depth):
        if thing.kind == "module":
            gid = self.top.get(thing.path, {}).get(part)
            return self.zig_decl_thing(gid, depth + 1) if gid else unresolved("unknown")
        if thing.kind == "type":
            gid = self.member(thing.path, thing.container, part)
            if gid is None:
                return unresolved("unknown")
            d = self.decls[gid]
            if d["kind"] == "field":
                return self.zig_type(d["path"], d["container"], d["type"] or "", depth + 1, value=True) if d.get("type") else unresolved("inferred-type")
            return self.zig_decl_thing(gid, depth + 1)
        if thing.kind == "decl":
            return unresolved("complex")
        return unresolved("complex")

    def zig_chain(self, path, chain, scope, line):
        fn = self.scope_decl(path, scope)
        container = fn["container"] if fn is not None else ""
        # A parameter or local of function-pointer type comes back from zig_type as unresolved: fn-pointer.
        thing = self.zig_walk(path, container, chain, scope, line)
        if thing.kind == "type":
            return unresolved("not-a-function")
        return thing

    # ------------------------------------------------------------------------------------------ Python

    def _python_modules(self):
        """Dotted module names for every Python file, under every folder that could be on sys.path."""
        names = {}
        for path, f in self.facts.items():
            if self.styles.get(f["lang"]) != "python-modules":
                continue
            parts = os.path.splitext(path)[0].split("/")
            if parts[-1] == "__init__":
                parts = parts[:-1]
            for i in range(len(parts)):
                names.setdefault(".".join(parts[i:]), []).append(path)
        return names

    def py_module(self, from_path, dotted, level=0):
        if level:
            base = posixpath.dirname(from_path)
            for _ in range(level - 1):
                base = posixpath.dirname(base)
            rel = dotted.replace(".", "/") if dotted else ""
            for cand in (posixpath.join(base, rel) + ".py" if rel else None, posixpath.join(base, rel, "__init__.py")):
                if cand and cand in self.facts:
                    return cand
            return None
        paths = self.py_modules.get(dotted, [])
        if len(paths) == 1:
            return paths[0]
        if len(paths) > 1:
            def shared(p):
                return len(os.path.commonprefix([p.split("/"), from_path.split("/")]))
            best = sorted(paths, key=lambda p: (-shared(p), p))
            if shared(best[0]) > shared(best[1]):
                return best[0]
        return None

    # ------------------------------------------------------------------------------------------ TypeScript and JavaScript

    def ts_module(self, from_path, spec):
        if not spec.startswith("."):
            return None
        return self.ts_file(posixpath.normpath(posixpath.join(posixpath.dirname(from_path), spec)))

    def ts_file(self, base):
        """The file an import of `base` loads: itself, with a script extension, or its folder's index file."""
        stem = re.sub(r"\.(js|mjs|cjs|jsx)$", "", base)
        for cand in (base, stem + ".ts", stem + ".tsx", stem + ".d.ts", stem + ".js", stem + ".mjs", stem + ".jsx",
                     stem + ".mts", stem + "/index.ts", stem + "/index.tsx", stem + "/index.js"):
            if cand in self.facts:
                return cand
        return None
