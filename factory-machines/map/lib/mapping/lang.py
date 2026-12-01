"""`map lang`: list, scaffold, check, and approve language packs (packs.py has the format)."""

from __future__ import annotations

import collections
import os

from . import engine, indexer, inventory, packs
from .extract import find_kind
from .base import OK, MapError, Wait, atomic_write

SAMPLES = 200
FUNCTION_WORDS = ("function", "method")
CONTAINER_WORDS = ("class", "struct", "impl", "trait", "interface", "enum", "module", "mod_", "namespace", "object")
DECLARATION_ENDS = ("_item", "_declaration", "_definition")  # grammars name declarations this way, not expressions


def _samples(checkout, exts):
    paths = sorted(p for p in inventory.files(checkout) if os.path.splitext(p)[1] in exts)
    if len(paths) > SAMPLES:  # spread over the tree, not the first folder
        step = len(paths) / SAMPLES
        paths = [paths[int(i * step)] for i in range(SAMPLES)]
    return paths


def _parse(sg, checkout, path, grammar):
    with open(os.path.join(checkout, path), "rb") as f:
        return sg.SgRoot(f.read().decode("utf-8", "replace"), grammar).root()


def _kind_exists(sg, grammar, kind):
    try:
        sg.SgRoot("", grammar).root().find_all(kind=kind)
        return True
    except RuntimeError:
        return False


def _named_kinds(root):
    """{kind: field} for node kinds in this tree whose nodes carry a name (or, for impl-like blocks, a type)."""
    out = collections.Counter()
    fields = {}
    stack = [root]
    while stack:
        n = stack.pop()
        stack.extend(n.children())
        if not n.is_named():
            continue
        for field in ("name", "type"):
            if n.field(field) is not None:
                out[n.kind()] += 1
                fields.setdefault(n.kind(), field)
                break
    return out, fields


def cmd_list(args):
    for name, pk in packs.load_all().items():
        ix = pk["indexer"]
        if ix is None:
            state = "no indexer"
        else:
            argv, _ = indexer.render(pk, "{root}", "{out}", {})
            state = ("approved" if indexer.approved(pk) else "not approved") + \
                    (", installed" if indexer.installed(argv[0]) else ", not installed")
        print(f"{name}  [{pk['origin']}]  {' '.join(pk['extensions'])}  indexer: {state}")
    print("zig  [built in]  .zig  resolved by map itself")
    return OK


def cmd_new(checkout, args):
    sg = engine.load()
    name = args.name
    if name == "zig" or not name.replace("-", "").replace("_", "").isalnum():
        raise MapError(f"{name!r} can't be a pack name: use letters, digits, - and _ (and not zig)")
    path = os.path.join(packs.user_dir(), name, "pack.toml")
    if os.path.exists(path):
        raise MapError(f"{path} exists. Edit it, then run `map lang check {name}`.")
    exts = [e if e.startswith(".") else "." + e for e in args.ext]
    if not engine.has_language(sg, args.grammar):
        raise MapError(f"{args.grammar!r} isn't a grammar the engine has. Its languages are listed at "
                       "https://ast-grep.github.io/reference/languages.html")
    samples = _samples(checkout, set(exts))[:20]
    if not samples:
        raise MapError(f"there are no {' or '.join(exts)} files in this checkout to learn from. Run it in one that has them.")
    kinds, fields = collections.Counter(), {}
    for p in samples:
        k, f = _named_kinds(_parse(sg, checkout, p, args.grammar))
        kinds.update(k)
        for kk, ff in f.items():
            fields.setdefault(kk, ff)
    decls = [k for k in kinds if k.endswith(DECLARATION_ENDS)]
    fns = [k for k in decls if any(w in k for w in FUNCTION_WORDS) and fields[k] == "name"]
    cons = [k for k in decls if any(w in k for w in CONTAINER_WORDS) and k not in fns]
    lines = [f"# The {name} pack for map. Format: `map lang` help and packs.py. Check it with `map lang check {name}`.",
             f'name = "{name}"', f'grammar = "{args.grammar}"',
             "extensions = [" + ", ".join(f'"{e}"' for e in exts) + "]", 'import_style = ""', ""]
    for k in sorted(fns):
        lines += ["[[functions]]", f'kind = "{k}"', f'name = "{fields[k]}"', ""]
    for k in sorted(cons):
        lines += ["[[containers]]", f'kind = "{k}"', f'name = "{fields[k]}"'] + (["decl = false"] if "impl" in k else []) + [""]
    lines += ["[tests]", "# name_prefix, container_prefix, attributes, files: see packs.py", "",
              "# [indexer]  the language's SCIP indexer, if it has one (https://github.com/scip-code/scip#indexers):",
              '# command = ["tool", "index", "--output", "{out}"]', '# install = "how the person installs it"']
    atomic_write(path, "\n".join(lines) + "\n")
    print(f"wrote {path}, guessed from {len(samples)} files. Node kinds with a name, most common first:")
    for k, n in kinds.most_common(25):
        print(f"  {k} ({fields[k]}): {n}")
    print(f"Fix the guesses (functions, containers, tests), then run `map lang check {name}`.")
    return OK


def _find(name):
    all_packs = packs.load_all()
    if name not in all_packs:
        raise MapError(f"there is no {name} pack. `map lang list` shows them; `map lang new {name}` starts one.")
    return all_packs[name]


def cmd_check(checkout, args):
    sg = engine.load()
    pk = _find(args.name)
    problems = []
    for ext, g in sorted(pk["grammar"].items()):
        if not engine.has_language(sg, g):
            problems.append(f"grammar {g!r} (for {ext}) isn't one the engine has")
    if problems:
        raise MapError(f"{pk['path']}: " + "; ".join(problems))
    for role in ("functions", "containers"):
        for i, rule in enumerate(pk[role]):
            if not any(_kind_exists(sg, g, rule["kind"]) for g in set(pk["grammar"].values())):
                problems.append(f"[[{role}]] number {i + 1}: no grammar of this pack has a {rule['kind']} node "
                                f"({', '.join(sorted(set(pk['grammar'].values())))})")
    samples = _samples(checkout, set(pk["extensions"]))
    if not samples:
        raise MapError(f"there are no {' or '.join(pk['extensions'])} files in this checkout to check {args.name} against.")
    counts = {(role, i): [0, 0] for role in ("functions", "containers") for i in range(len(pk[role]))}  # nodes, named
    broken, kinds_seen, fields = 0, collections.Counter(), {}
    for p in samples:
        root = _parse(sg, checkout, p, pk["grammar"][os.path.splitext(p)[1]])
        if root.find(kind="ERROR") is not None:
            broken += 1
        for role in ("functions", "containers"):
            for i, rule in enumerate(pk[role]):
                for n in find_kind(root, rule["kind"]):
                    if rule["value"]:
                        v = n.field("value")
                        if v is None or v.kind() not in rule["value"]:
                            continue
                    counts[(role, i)][0] += 1
                    if n.field(rule["name"]) is not None:
                        counts[(role, i)][1] += 1
        if len(kinds_seen) < 5 or sum(counts[k][1] for k in counts) == 0:
            k, f = _named_kinds(root)
            kinds_seen.update(k)
            fields.update({kk: ff for kk, ff in f.items() if kk not in fields})
    print(f"{args.name}: {len(samples)} sample files, {broken} with parse errors")
    for (role, i), (nodes, named) in counts.items():
        rule = pk[role][i]
        print(f"  [[{role}]] {rule['kind']} ({rule['name']}): {named} named of {nodes}"
              + ("  (not used in these files)" if nodes == 0 else ""))
        if nodes and named == 0:
            problems.append(f"[[{role}]] number {i + 1}: no {rule['kind']} node has a `{rule['name']}` field")
    if not any(named for (role, _), (_, named) in counts.items() if role == "functions"):
        problems.append("no function in the samples matches a [[functions]] rule")
    if broken * 2 > len(samples):
        problems.append(f"{broken} of {len(samples)} samples fail to parse: the grammar doesn't fit these files")
    ix = pk["indexer"]
    if ix:
        argv, _ = indexer.render(pk, os.path.realpath(checkout), "{out}", inventory.files(checkout))
        print(f"  indexer: {' '.join(argv)}")
        print(f"    {'approved' if indexer.approved(pk) else 'not approved (ask the person, then `map lang approve ' + args.name + ' --yes`)'}; "
              f"{'installed' if indexer.installed(argv[0]) else 'not installed: ' + (indexer.install_line(pk) or 'see the pack')}")
    else:
        print("  indexer: none, so calls are name-only")
    if problems:
        hint = ", ".join(f"{k} ({fields[k]})" for k, _ in kinds_seen.most_common(15))
        raise MapError("the pack doesn't fit these files:\n  " + "\n  ".join(problems)
                       + (f"\nNode kinds with a name in the samples: {hint}" if hint else ""))
    print(f"{args.name}: OK. `map refresh` uses it.")
    return OK


def cmd_approve(args):
    pk = _find(args.name)
    ix = pk["indexer"]
    if not ix:
        raise MapError(f"the {args.name} pack names no indexer, so there's nothing to approve")
    argv, env = indexer.render(pk, "{root}", "{out}", {})
    if not args.yes:
        print(f"map refresh would run, in the checkout:\n  {' '.join(argv)}")
        if env:
            print("  with " + " ".join(f"{k}={v}" for k, v in sorted(env.items())))
        print("Some indexers run the checkout's own code (build scripts, a build tool) while indexing.")
        line = indexer.install_line(pk)
        if line and not indexer.installed(argv[0]):
            print(f"It isn't installed yet. To install it: {line}")
        raise Wait(f"ask the person. After they agree, run `map lang approve {args.name} --yes`.")
    key = indexer.approve(pk)
    print(f"approved the {args.name} indexer ({key}). `map refresh` runs it when {args.name} files change.")
    return OK


def main(args, checkout_of):
    if args.action == "list":
        return cmd_list(args)
    if not args.name:
        raise MapError(f"`map lang {args.action}` needs a pack name")
    if args.action == "approve":
        return cmd_approve(args)
    checkout = checkout_of()
    if args.action == "new":
        if not args.ext or not args.grammar:
            raise MapError("`map lang new <name> --ext .x --grammar <language>` needs --ext and --grammar")
        return cmd_new(checkout, args)
    return cmd_check(checkout, args)
