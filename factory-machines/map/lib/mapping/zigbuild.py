"""`map build`: a Zig build's steps, the compilations each one runs, and the file each module name stands for.

It reads the build system's own configuration, not build.zig's text. map runs
`zig build --print-configuration-path` in the checkout, which runs the checkout's build.zig, so it waits for
the person's approval of that exact command once, like an indexer (`map build approve`). Zig's cache for it goes
under ~/.map, never into the checkout. map then reads the file with zig_build_reader.zig, which it compiles with
the same `zig` into ~/.map/cache/ (Zig 0.17 or newer, whose standard library describes the format). The answer is
for the default options: no -D flags.

A compilation gets every module its root module imports by name, directly or through other modules' imports, as
`zig build` passes them to the compiler. Which source files a compilation then reads is up to the compiler (a
`test` block's imports count only in test builds), so map doesn't list files beyond each module's root.
"""

from __future__ import annotations

import collections
import json
import os
import shutil
import tempfile

from . import indexer
from .base import MapError, SetupProblem, Wait, map_home, run, short_hash

APPROVAL = "zig build"
COMMAND = ["zig", "build", "--print-configuration-path", "--cache-dir", "<map's cache for this checkout>"]
READER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zig_build_reader.zig")


def approval_key() -> str:
    return short_hash(json.dumps(COMMAND), 16)


def _zig():
    zig = shutil.which("zig")
    if not zig:
        raise SetupProblem("`map build` needs `zig` on PATH, the one the checkout builds with")
    return zig


def _reader(zig):
    version = run([zig, "version"], check=True).stdout.strip()
    with open(READER, "rb") as f:
        source = f.read()
    folder = os.path.join(map_home(), "cache", "zig-build-reader", short_hash(version + source.decode("utf-8", "replace"), 16))
    exe = os.path.join(folder, "reader")
    if os.path.isfile(exe):
        return exe, version
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        shutil.copy(READER, os.path.join(tmp, "reader.zig"))
        p = run([zig, "build-exe", "-O", "ReleaseSafe", "reader.zig", "--cache-dir", os.path.join(tmp, "cache"),
                 f"-femit-bin={os.path.join(tmp, 'reader')}"], cwd=tmp)
        if p.returncode != 0:
            first = next((l for l in (p.stderr or p.stdout).splitlines() if "error" in l), (p.stderr or "").strip()[:200])
            raise SetupProblem(f"`map build` reads Zig 0.17's build configuration, and couldn't build its reader with "
                               f"zig {version}: {first.strip()}")
        os.replace(os.path.join(tmp, "reader"), exe)
    return exe, version


def approve(yes: bool) -> int:
    shown = " ".join(COMMAND)
    if not yes:
        raise Wait(f"`map build` runs `{shown}` in the checkout. That runs the checkout's build.zig, its own code. "
                   "Ask the person; after they agree, run `map build approve --yes`.")
    indexer.approve_key(APPROVAL, approval_key())
    print(f"approved: `{shown}`")
    return 0


def configure(checkout, cache):
    if not os.path.isfile(os.path.join(checkout, "build.zig")):
        raise MapError("there is no build.zig at the checkout's root, so there is no Zig build to read")
    if not indexer.approved_key(APPROVAL, approval_key()):
        approve(False)
    zig = _zig()
    exe, version = _reader(zig)
    p = run([zig, "build", "--print-configuration-path", "--cache-dir", cache], cwd=checkout)
    if p.returncode != 0:
        lines = (p.stderr or p.stdout).strip().splitlines()
        # Zig's error lines say what's wrong; the code excerpts and reference trace after them don't.
        errors = [l.strip() for l in lines if "error:" in l][:3] or lines[-6:]
        raise MapError(f"`zig build` couldn't configure this checkout's build with zig {version}:\n" + "\n".join(errors))
    path = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
    if not os.path.isfile(path):
        raise MapError(f"`zig build --print-configuration-path` named no file ({path!r})")
    r = run([exe, path])
    if r.returncode != 0:
        raise MapError(f"map couldn't read the build configuration: {(r.stderr or '').strip()[-300:]}")
    return parse(r.stderr), version


def module_files(checkout):
    """For `map refresh`: the file each Zig module name stands for, read from the build.

    Returns ({name: path}, {name: why it isn't one file here}, status, note); status is None when there's no
    build.zig. It never asks and never fails the refresh: it reads the build only after the person approved
    `zig build`, and a build that won't configure becomes the note. A name counts only when every import of it
    in the build is the same file in this checkout, since map follows a name the same way in every file.
    """
    from .index import checkout_dir
    if not os.path.isfile(os.path.join(checkout, "build.zig")):
        return {}, {}, None, None
    if not indexer.approved_key(APPROVAL, approval_key()):
        return {}, {}, "not approved", ("map reads them from build.zig once the person approves `zig build`: "
                                        "ask them, then run `map build approve --yes` and `map refresh`")
    try:
        g, _ = configure(checkout, os.path.join(checkout_dir(checkout), "zig-cache"))
    except (MapError, SetupProblem) as e:
        return {}, {}, "failed", "; ".join(l.strip() for l in str(e).splitlines() if l.strip())
    seen = collections.defaultdict(set)  # name -> {("file", path) or ("other", what it is)}
    for imports in g["imports"].values():
        for name, other in imports:
            m = g["modules"].get(other) or {"package": "root", "file": "-"}
            if m["file"] == "generated":
                seen[name].add(("other", "generated by the build"))
            elif m["file"] == "-":
                seen[name].add(("other", "a module with no root file"))
            elif m["package"] != "root":
                seen[name].add(("other", f"from the dependency {m['package']}"))
            else:
                seen[name].add(("file", m["file"]))
    files, why = {}, {}
    for name, where in seen.items():
        (kind, what), = where if len(where) == 1 else ((None, None),)
        if kind == "file":
            files[name] = what
        elif kind == "other":
            why[name] = what
        else:
            why[name] = "different modules in different compilations: " + ", ".join(sorted(w for _, w in where))
    return files, why, "read", None


def parse(text):
    g = {"steps": {}, "deps": collections.defaultdict(list), "compiles": {}, "modules": {}, "imports": collections.defaultdict(list)}
    for line in text.splitlines():
        p = line.split("\t")
        if p[0] == "step" and len(p) >= 4:
            g["steps"][int(p[1])] = {"tag": p[2], "name": p[3], "description": p[4] if len(p) > 4 else ""}
        elif p[0] == "dep" and len(p) == 3:
            g["deps"][int(p[1])].append(int(p[2]))
        elif p[0] == "compile" and len(p) == 5:
            g["compiles"][int(p[1])] = {"kind": p[2], "root": int(p[3]), "name": p[4]}
        elif p[0] == "module" and len(p) == 4:
            g["modules"][int(p[1])] = {"package": p[2], "file": p[3]}
        elif p[0] == "import" and len(p) == 4:
            g["imports"][int(p[1])].append((p[2], int(p[3])))
    return g


def _compiles_under(g, si, seen=None):
    """The compilations a step runs itself or through the steps it depends on, in the order it reaches them."""
    seen = set() if seen is None else seen
    if si in seen:
        return []
    seen.add(si)
    out = [si] if si in g["compiles"] else []
    for d in g["deps"].get(si, []):
        out += [c for c in _compiles_under(g, d, seen) if c not in out]
    return out


def _where(g, mod):
    m = g["modules"].get(mod, {"package": "root", "file": "-"})
    if m["file"] == "generated":
        return "generated by the build"
    if m["file"] == "-":
        return "no root file"
    return m["file"] if m["package"] == "root" else f"{m['package']}:{m['file']}"


def _modules(g, root):
    """[(depth, name, module)] for a compilation's module tree, each module expanded once."""
    out, shown = [], {root}

    def walk(mod, depth):
        for name, other in g["imports"].get(mod, []):
            out.append((depth, name, other, other in shown))
            if other not in shown:
                shown.add(other)
                walk(other, depth + 1)

    walk(root, 0)
    return out


def _label(g, c):
    comp = g["compiles"][c]
    return f"{comp['kind']} {comp['name']} (root {_where(g, comp['root'])})"


def cmd_build(checkout, args):
    from .index import checkout_dir
    if args.action == "approve":
        return approve(args.yes)
    if args.yes:
        raise MapError("`--yes` goes with `map build approve`")
    g, version = configure(checkout, os.path.join(checkout_dir(checkout), "zig-cache"))
    top = [si for si, s in sorted(g["steps"].items()) if s["tag"] == "top_level"]
    names = {g["steps"][si]["name"]: si for si in top}
    print(f"map build: build.zig with zig {version}, default options (no -D flags): {len(top)} top-level steps, "
          f"{len(g['compiles'])} compilations")
    if args.has:
        return _has(g, top, args.has)
    if args.step and args.step not in names:
        raise MapError(f"there is no top-level step {args.step!r}; the steps are: {', '.join(names)}")
    shown_under = {}
    for si in top:
        step = g["steps"][si]
        if args.step and step["name"] != args.step:
            continue
        print(f"{step['name']}: {step['description']}")
        cs = _compiles_under(g, si)
        if not cs:
            print("  no compilations")
        for c in cs:
            if c in shown_under and not args.step:
                print(f"  {_label(g, c)}: its modules are under {shown_under[c]}")
                continue
            shown_under.setdefault(c, step["name"])
            print(f"  {_label(g, c)}")
            for depth, name, mod, again in _modules(g, g["compiles"][c]["root"]):
                print(f"  {'  ' * (depth + 1)}{name}: {_where(g, mod)}{'  (its imports are above)' if again and g['imports'].get(mod) else ''}")
    return 0


def _has(g, top, path):
    from .modules import relative
    path = relative(path)
    rooted = {m for m, info in g["modules"].items() if info["package"] == "root" and info["file"] == path}
    if not rooted:
        files = sorted({i["file"] for i in g["modules"].values() if i["package"] == "root" and i["file"] not in ("-", "generated")})
        raise MapError(f"no module in this build has {path} as its root file. The modules' root files are: {', '.join(files)}")
    print(f"steps whose compilations get the module rooted at {path}:")
    hits = 0
    for si in top:
        found = []
        for c in _compiles_under(g, si):
            root = g["compiles"][c]["root"]
            how = ["as its root module"] if root in rooted else []
            how += [f"as {name}" for _, name, mod, _ in _modules(g, root) if mod in rooted]
            if how:
                found.append(f"{_label(g, c)} {', '.join(dict.fromkeys(how))}")
        if found:
            hits += 1
            print(f"{g['steps'][si]['name']}: " + "; ".join(found))
    print(f"{hits} of {len(top)} top-level steps; the other {len(top) - hits} don't")
    return 0
