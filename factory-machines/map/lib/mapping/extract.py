"""One file's facts, read from its syntax tree. No resolution happens here; resolve.py links files.

Facts are plain JSON so they can be cached by content:
  decls:  {name, kind, container, line, end, start_byte, end_byte, pub, params, returns, type, init}
          kind is fn, test, const, var, field, class, or type. container is the dotted path of
          enclosing types or object literals inside the file ("" at the top).
  calls:  {line, col, chain, in}   chain is the callee as names: ["self", "pacer", "enqueue"].
          "()" marks a call result, "@import:<path>" an import, "@This" the enclosing type, "new" a
          constructor; in is the index of the enclosing fn or test decl, or -1.
  refs:   {line, col, chain, in}   a name or chain in a value position: an argument, an element, a default,
          a right-hand side, a return value, an export. The resolver keeps the ones that name a function.
  locals: {in, name, type, init}   a variable inside a function: its written type and/or the chain it was
          initialized from.
  modules:{line, spec, in, ...}    every import site, for the module map (see _module_sites).
  errors: [line, ...]              lines inside a part of the tree that failed to parse.

Zig has its own walker and resolver. Every other language is read through its pack (packs.py): decls come
from the pack's functions, containers, and tests rules, and calls are every name followed by `(`, linked
later by link.py through the language's SCIP index, or left name-only.
"""

from __future__ import annotations

import bisect
import fnmatch
import os
import re

FN_KINDS = ("fn", "test")


def facts(sg_root_cls, lang: str, text: str, pack: dict = None, path: str = "") -> dict:
    """One file's facts. lang is "zig" or a pack's name; pack is that pack (packs.py), path the file's path."""
    grammar = pack["grammar"][os.path.splitext(path)[1]] if pack else lang
    root = sg_root_cls(text, grammar).root()
    out = {"lang": lang, "decls": [], "calls": [], "refs": [], "locals": [], "imports": [], "modules": [], "errors": []}
    out["errors"] = sorted({e.range().start.line + 1 for e in root.find_all(kind="ERROR")})
    walker = _Zig(root, out) if pack is None else _Pack(root, out, pack, path, text)
    walker.run()
    out["modules"] = _module_sites(root, "zig" if pack is None else pack["import_style"], walker)
    return out


def _module_sites(root, style, walker):
    """Every import site, for the module map: {"line", "spec", "in"} (the enclosing fn or test, or -1).

    Python sites add "level" (the leading dots) and "names" (each name a `from` import brings in, since a name
    may be a submodule). Imports written inside string literals aren't syntax, so they never appear.
    """
    sites = []

    def add(node, spec, **extra):
        sites.append(dict({"line": node.range().start.line + 1, "spec": spec, "in": walker.enclosing(node)}, **extra))

    if style == "zig":
        for b in root.find_all(kind="builtin_function"):
            head = b.child(0)
            s = b.find(kind="string_content")
            if head is not None and head.text() == "@import" and s is not None:
                add(b, s.text())
    elif style == "python-modules":
        for imp in root.find_all(kind="import_statement"):
            for n in imp.children():
                name = n.field("name") if n.kind() == "aliased_import" else n if n.kind() == "dotted_name" else None
                if name is not None:
                    add(imp, name.text(), level=0, names=[])
        for imp in root.find_all(kind="import_from_statement"):
            mod = imp.field("module_name")
            if mod is None:
                continue
            text = mod.text()
            names = []
            for n in imp.children():
                if n == mod:
                    continue
                name = n.field("name") if n.kind() == "aliased_import" else n if n.kind() == "dotted_name" else None
                if name is not None:
                    names.append(name.text())
            add(imp, text.lstrip("."), level=len(text) - len(text.lstrip(".")), names=names)
    elif style == "tsconfig-paths":
        for kind in ("import_statement", "export_statement"):  # export_statement: `export ... from "x"`
            for st in root.find_all(kind=kind):
                src = st.field("source")
                frag = src.find(kind="string_fragment") if src is not None else None
                if frag is not None:
                    add(st, frag.text())
        for call in root.find_all(kind="call_expression"):  # import("x") and require("x")
            fn = call.field("function")
            if fn is None or not (fn.kind() == "import" or (fn.kind() == "identifier" and fn.text() == "require")):
                continue
            args = call.field("arguments")
            first = next((a for a in (args.children() if args is not None else []) if a.is_named()), None)
            frag = first.find(kind="string_fragment") if first is not None and first.kind() == "string" else None
            if frag is not None:
                add(call, frag.text())
    return sites


class _Base:
    def __init__(self, root, out):
        self.root, self.out = root, out
        self._scopes = None

    def decl(self, node, name_node, kind, container, **extra):
        r = node.range()
        at = (name_node or node).range().start
        d = {"name": name_node.text() if name_node is not None else extra.pop("name", "(unnamed)"),
             "kind": kind, "container": container, "line": at.line + 1, "col": at.column + 1,
             "end": r.end.line + 1, "start_byte": r.start.index, "end_byte": r.end.index,
             "pub": extra.pop("pub", True), "params": extra.pop("params", []), "returns": extra.pop("returns", None),
             "type": extra.pop("type", None), "init": extra.pop("init", None)}
        d.update(extra)
        self.out["decls"].append(d)
        self._scopes = None  # a new fn or test changes which scope encloses a site
        return len(self.out["decls"]) - 1

    def enclosing(self, node) -> int:
        """Index of the innermost fn or test decl around node, or -1.

        Decls can still arrive after the first call (types declared inside a function), so decl() resets the table.
        """
        if self._scopes is None:
            spans = sorted((d["start_byte"], -d["end_byte"], i) for i, d in enumerate(self.out["decls"]) if d["kind"] in FN_KINDS)
            self._scopes = ([s for s, _, _ in spans], [(-e, i) for _, e, i in spans])
        starts, rest = self._scopes
        at = node.range().start.index
        best = -1
        k = bisect.bisect_right(starts, at)
        for j in range(k - 1, -1, -1):
            end, i = rest[j]
            if end > at:
                if best == -1 or self.out["decls"][i]["start_byte"] >= self.out["decls"][best]["start_byte"]:
                    best = i
                break  # innermost: the latest start that still contains the node
        return best

    @staticmethod
    def line_of(node):
        return node.range().start.line + 1

    def site(self, node, chain, key):
        p = node.range().start
        self.out[key].append({"line": p.line + 1, "col": p.column + 1, "chain": chain, "in": self.enclosing(node)})

    def value_uses(self, names, chains, callee, skip_fields, skip_parents, keep_named=()):
        """Every name or chain in a value position, as refs.

        Skipped: a name inside a longer chain (the whole chain is the use), a callee (already a call), a
        declaration's own name or parameter, an assignment's target, and import bindings. keep_named lists
        parents whose name field is a use, such as an export list.
        """
        for kind in names + chains:
            for n in self.root.find_all(kind=kind):
                p = n.parent()
                if p is None:
                    continue
                pk = p.kind()
                if pk in chains or pk in skip_parents:
                    continue
                if pk in callee and (p.field(callee[pk]) if callee[pk] else p.child(0)) == n:
                    continue
                if any(p.field(f) == n for f in skip_fields if not (f == "name" and pk in keep_named)):
                    continue
                if not self.value_position(n, p, pk):
                    continue
                self.site(n, [n.text()] if kind in names else self.chain(n), "refs")

    def value_position(self, node, parent, parent_kind) -> bool:
        return True


# ---------------------------------------------------------------------------------------------- Zig

ZIG_CONTAINERS = ("struct_declaration", "enum_declaration", "union_declaration", "opaque_declaration")


class _Zig(_Base):
    def run(self):
        self.container_body(self.root, "")
        local_types = []
        for v in self.root.find_all(kind="variable_declaration"):
            i = self.enclosing(v)
            if i < 0:
                continue
            name, typ, init = self.var_parts(v)
            if name is not None and init is not None and init.kind() in ZIG_CONTAINERS:
                local_types.append((v, i, name, init))
        for v, i, name, init in local_types:
            # A type declared inside a function, such as a test's fake: its members live under "<scope>@<line>.Name".
            scoped = f"{self.out['decls'][i]['name']}@{self.out['decls'][i]['line']}.{name.text()}"
            self.out["locals"].append({"in": i, "line": self.line_of(v), "name": name.text(), "type": None,
                                       "init": ["@local:" + scoped]})
            self.container_body(init, scoped)
        for v in self.root.find_all(kind="variable_declaration"):
            i = self.enclosing(v)
            if i < 0:
                continue
            name, typ, init = self.var_parts(v)
            if init is not None and init.kind() in ZIG_CONTAINERS:
                continue
            if name is not None and name.text() != "_":
                self.out["locals"].append({"in": i, "line": self.line_of(v), "name": name.text(), "type": typ.text() if typ is not None else None,
                                           "init": self.chain(init) if init is not None else None})
        for payload in self.root.find_all(kind="payload"):
            i = self.enclosing(payload)
            if i >= 0:
                for ident in payload.children():
                    if ident.kind() == "identifier" and ident.text() != "_":
                        self.out["locals"].append({"in": i, "line": self.line_of(ident), "name": ident.text(),
                                                   "type": None, "init": ["?capture"]})
        for c in self.root.find_all(kind="call_expression"):
            fn = c.field("function") or c.child(0)
            if fn is not None:
                self.site(c, self.chain(fn), "calls")
        self.value_uses(("identifier",), ("field_expression",), {"call_expression": None},
                        ("name", "left"), ("payload",))

    def value_position(self, node, parent, parent_kind) -> bool:
        # const x = f: x is the declaration's name, f a value. `_ = f` parses the same way.
        return parent_kind != "variable_declaration" or self.var_parts(parent)[0] != node

    def var_parts(self, v):
        name = typ = init = None
        seen_colon = seen_eq = False
        for ch in v.children():
            t = ch.kind()
            if not ch.is_named():
                if ch.text() == ":":
                    seen_colon = True
                elif ch.text() == "=":
                    seen_eq = True
                continue
            if name is None and t == "identifier":
                name = ch
            elif seen_eq and init is None:
                init = ch
            elif seen_colon and not seen_eq and typ is None:
                typ = ch
        return name, typ, init

    def container_body(self, node, container):
        for ch in node.children():
            k = ch.kind()
            pub = bool(ch.child(0) is not None and ch.child(0).kind() == "pub")
            if k == "function_declaration":
                name = ch.field("name")
                if name is None:
                    continue
                params = []
                ps = ch.field("parameters") or next((x for x in ch.children() if x.kind() == "parameters"), None)
                for p in (ps.children() if ps is not None else []):
                    if p.kind() == "parameter":
                        pn, pt = p.field("name"), p.field("type")
                        params.append([pn.text() if pn else "_", pt.text() if pt else None])
                ret = ch.field("type")
                self.decl(ch, name, "fn", container, pub=pub, params=params, returns=ret.text() if ret else None)
                if ret is not None and ret.text() == "type":
                    body = ch.field("body")
                    for r in (body.find_all(kind="return_expression") if body is not None else []):
                        made = next((c for c in r.children() if c.kind() in ZIG_CONTAINERS), None)
                        if made is not None:  # a generic type: fn F(comptime T: type) type { return struct {...}; }
                            self.container_body(made, (container + "." if container else "") + name.text())
                            break
            elif k == "test_declaration":
                s = ch.find(kind="string_content")
                self.decl(ch, None, "test", container, name=s.text() if s else "(unnamed)", pub=False)
            elif k == "variable_declaration":
                name, typ, init = self.var_parts(ch)
                if name is None:
                    continue
                kind = "var" if any((not c.is_named()) and c.text() == "var" for c in ch.children()) else "const"
                info = self.init_info(init)
                self.decl(ch, name, kind, container, pub=pub, type=typ.text() if typ is not None else None, init=info)
                if init is not None and init.kind() in ZIG_CONTAINERS:
                    self.container_body(init, (container + "." if container else "") + name.text())
            elif k == "container_field":
                fname, ftype = ch.field("name"), ch.field("type")
                if fname is not None:
                    default = ch.children()[-1] if ch.children() else None
                    self.decl(ch, fname, "field", container, type=ftype.text() if ftype else None)

    def init_info(self, init):
        if init is None:
            return None
        k = init.kind()
        if k == "builtin_function":
            b = init.child(0)
            if b is not None and b.text() == "@import":
                s = init.find(kind="string_content")
                return {"kind": "import", "path": s.text() if s else ""}
            if b is not None and b.text() == "@This":
                return {"kind": "this"}
            return {"kind": "builtin", "name": b.text() if b else ""}
        if k in ZIG_CONTAINERS:
            return {"kind": "container", "what": k.split("_")[0]}
        if k in ("identifier", "field_expression"):
            return {"kind": "alias", "chain": self.chain(init)}
        if k == "call_expression":
            return {"kind": "call", "chain": self.chain(init)}
        return None

    def chain(self, node) -> list:
        """The names along a callee or value: a.b.c, with "()" for a call result and markers for builtins."""
        k = node.kind()
        if k == "identifier":
            return [node.text()]
        if k == "field_expression":
            obj, mem = node.field("object"), node.field("member")
            if obj is None or mem is None:
                return ["?"]
            return self.chain(obj) + [mem.text()]
        if k == "call_expression":
            fn = node.field("function") or node.child(0)
            return (self.chain(fn) if fn is not None else ["?"]) + ["()"]
        if k in ("try_expression", "catch_expression", "null_coercion_expression", "dereference_expression",
                 "parenthesized_expression"):
            # try x, x catch y, x.?, x.*, (x): the same value without its error, optional, or pointer.
            inner = next((c for c in node.children() if c.is_named()), None)
            return self.chain(inner) if inner is not None else ["?" + k]
        if k == "struct_initializer":  # T{ ... } is a value of T
            ty = next((c for c in node.children() if c.is_named()), None)
            return self.chain(ty) if ty is not None and ty.kind() != "initializer_list" else ["?" + k]
        if k == "binary_expression":
            op = node.field("operator")
            left = node.field("left")
            if op is not None and op.text() == "orelse" and left is not None:
                return self.chain(left)
            return ["?" + k]
        if k == "error_union_type" and node.text().lstrip().startswith("!"):
            # `!f(x)` in an expression is boolean not of a call; the grammar reads `!f` as an error union type.
            inner = [c for c in node.children() if c.is_named()]
            return self.chain(inner[-1]) if len(inner) == 1 else ["?" + k]
        if k == "builtin_function":
            b = node.child(0)
            name = b.text() if b is not None else "@?"
            if name == "@import":
                s = node.find(kind="string_content")
                return ["@import:" + (s.text() if s else "")]
            if name == "@This":
                return ["@This"]
            return [name + "()"]
        return ["?" + k]


# ---------------------------------------------------------------------------------------------- packs

NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*\Z")


def call_follows(text: str, i: int) -> bool:
    """Whether text at index i (just after a name) opens a call: `(`, after optional `::` and `<generic args>`."""
    n = len(text)
    while i < n and text[i] in " \t":
        i += 1
    if text.startswith("::", i):
        i += 2
    if i < n and text[i] == "<":
        depth = 0
        while i < n:
            c = text[i]
            if c == "<":
                depth += 1
            elif c == ">":
                depth -= 1
                if depth == 0:
                    i += 1
                    break
            elif c in ";{}" or (c == "\n" and depth > 1):
                return False
            i += 1
        else:
            return False
        while i < n and text[i] in " \t":
            i += 1
    return i < n and text[i] == "("


def matches_glob(path: str, patterns) -> bool:
    """A pattern with a / matches the whole path; one without matches the file name."""
    base = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path if "/" in p else base, p) for p in patterns)


def find_kind(root, kind):
    """Every node of this kind, or none when the grammar has no such kind: one pack covers several grammars
    (TypeScript's abstract classes aren't in the JavaScript grammar)."""
    try:
        return root.find_all(kind=kind)
    except RuntimeError:
        return []


class _Pack(_Base):
    """Decls from a pack's rules; every name followed by `(` as a call site for link.py."""

    def __init__(self, root, out, pack, path, text):
        super().__init__(root, out)
        self.pack, self.path, self.text = pack, path, text

    def run(self):
        found = []  # (start, -end, node, role, rule, name node)
        for role in ("containers", "functions"):
            for rule in self.pack[role]:
                for n in find_kind(self.root, rule["kind"]):
                    if rule["value"]:
                        v = n.field("value")
                        if v is None or v.kind() not in rule["value"]:
                            continue
                    name = n.field(rule["name"])
                    if name is None:
                        continue  # anonymous: nothing to name it by
                    r = n.range()
                    found.append((r.start.index, -r.end.index, n, role, rule, name))
        found.sort(key=lambda x: (x[0], x[1]))
        tests = self.pack["tests"]
        test_file = matches_glob(self.path, tests["files"])
        names = set()
        stack = []  # (end index, name) of the enclosing containers and functions
        for start, neg_end, node, role, rule, name_node in found:
            while stack and stack[-1][0] <= start:
                stack.pop()
            container = ".".join(n for _, n in stack)
            # `impl<W> Standard<W>` names Standard: generic arguments aren't part of the name people use.
            name = name_node.text().strip("'\"`").split("<", 1)[0].strip() or name_node.text()
            p = name_node.range().start
            names.add((p.line, p.column))
            # name= replaces the node's text, so a quoted object key ("commit") is listed without its quotes.
            if role == "containers":
                if rule["decl"]:
                    self.decl(node, name_node, "class", container, name=name)
            else:
                kind = "test" if test_file or self.is_test(node, name, container) else "fn"
                parent = node.parent()
                decorator = next((c for c in parent.children() if "decorator" in c.kind()), None) \
                    if parent is not None and "decorated" in parent.kind() else None
                # A decorator receives the function itself, so the function is used even if nothing names it.
                self.decl(node, name_node, kind, container, name=name, pub=not name.startswith("_"),
                          decorated=decorator.range().start.line + 1 if decorator is not None else None)
            stack.append((-neg_end, name))
        if test_file:  # calls outside any function in a test file still belong to a test
            lines = self.text.count("\n") + 1
            self.out["decls"].append({"name": self.path.rsplit("/", 1)[-1], "kind": "test", "container": "", "line": 1,
                                      "end": lines, "start_byte": 0, "end_byte": len(self.text), "pub": False,
                                      "params": [], "returns": None, "type": None, "init": None})
            self._scopes = None
        self.call_sites(names)

    def is_test(self, node, name, container):
        t = self.pack["tests"]
        if t["name_prefix"] and name.startswith(t["name_prefix"]):
            if not t["container_prefix"] or not container or container.split(".")[-1].startswith(t["container_prefix"]):
                return True
        if t["attributes"]:
            texts = []
            sib = node.prev()
            while sib is not None and ("attribute" in sib.kind() or "decorator" in sib.kind() or "comment" in sib.kind()):
                texts.append(sib.text())
                sib = sib.prev()
            parent = node.parent()
            if parent is not None and "decorated" in parent.kind():
                texts += [c.text() for c in parent.children() if "decorator" in c.kind()]
            if any(a in x for a in t["attributes"] for x in texts):
                return True
        return False

    def call_sites(self, decl_names):
        """Every named leaf that reads as a name and is followed by `(`, except a declaration's own name."""
        stack = [self.root]
        text = self.text
        while stack:
            n = stack.pop()
            ch = n.children()
            if ch:
                stack.extend(reversed(ch))
                continue
            if not n.is_named():
                continue
            word = n.text()
            if not NAME.match(word):
                continue
            r = n.range()
            if (r.start.line, r.start.column) in decl_names or not call_follows(text, r.end.index):
                continue
            self.out["calls"].append({"line": r.start.line + 1, "col": r.start.column + 1, "chain": [word],
                                      "in": self.enclosing(n)})
