"""Language packs: how map reads a language other than Zig. Settings only, never code.

A pack is TOML. map ships some in ../../languages/<name>.toml; a person or their agent adds more as
~/.map/languages/<name>/pack.toml, and a pack there replaces a shipped one with the same name.

  name = "rust"                    the folder's name
  grammar = "rust"                 an ast-grep language, or a table {".tsx" = "tsx", ...} per extension
  extensions = [".rs"]
  import_style = ""                "", "python-modules", or "tsconfig-paths" (import code in resolve.py)
  [[functions]]                    each node of this kind is a function
  kind = "function_item"
  name = "name"                    the field that holds its name
  value = []                       only when its `value` field is one of these kinds (const f = () => ...)
  [[containers]]                   each node of this kind names the declarations inside it
  kind = "impl_item"
  name = "type"
  value = []
  decl = false                     also list it as a declaration (default true; an impl block is not one)
  [tests]                          which functions are tests
  name_prefix = "test"             the name starts with this ...
  container_prefix = "Test"        ... and it sits at the top or in a container starting with this
  attributes = ["#[test]"]         an attribute or decorator just before it contains this text
  files = ["*.test.ts"]            every function in a file matching one of these globs
  [indexer]                        optional: the language's SCIP indexer, run only after the person approves
  command = ["rust-analyzer", "scip", "{root}", "--output", "{out}"]
  env = {CARGO_TARGET_DIR = "{cache}/target"}
  install = "rustup component add rust-analyzer"   shown to the person; map never runs it

Placeholders: {root} the checkout, {out} the index file to write, {cache} a scratch folder for this
language under ~/.map, {home} ~/.map. An argument that is exactly {each:<glob>} becomes one argument per
checkout file matching the glob (a glob without / matches file names), such as every tsconfig.json.
The indexer runs in the checkout and must not write there; {cache} is the place for its own files.
"""

from __future__ import annotations

import glob
import json
import os

from .base import SetupProblem, map_home, short_hash

SHIPPED = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "languages")
BUILT_IN = {".zig": "zig"}  # Zig has its own resolver, not a pack
STYLES = ("", "python-modules", "tsconfig-paths")
KEYS = {"name", "grammar", "extensions", "import_style", "functions", "containers", "tests", "indexer"}
RULE_KEYS = {"functions": {"kind", "name", "value"}, "containers": {"kind", "name", "value", "decl"}}
TEST_KEYS = {"name_prefix", "container_prefix", "attributes", "files"}
INDEXER_KEYS = {"command", "env", "install"}


def _toml(path):
    try:
        import tomllib
    except ModuleNotFoundError as err:  # pragma: no cover - Python older than 3.11
        raise SetupProblem("Language packs are TOML, which needs Python 3.11 or newer.") from err
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as err:
        raise SetupProblem(f"{path} is not valid TOML: {err}") from err


def _strings(v):
    return isinstance(v, list) and all(isinstance(x, str) and x for x in v)


def validate(raw: dict, path: str, name: str) -> dict:
    """The pack as a plain dict with every key filled in. Refuses unknown keys and wrong types."""
    def bad(msg):
        raise SetupProblem(f"{path}: {msg}")

    extra = set(raw) - KEYS
    if extra:
        bad(f"unknown keys: {', '.join(sorted(extra))} (allowed: {', '.join(sorted(KEYS))})")
    if raw.get("name") != name:
        bad(f'name must be "{name}", the name of its file or folder')
    exts = raw.get("extensions")
    if not _strings(exts) or not all(e.startswith(".") for e in exts):
        bad('extensions is a list like [".rs"]')
    grammar = raw.get("grammar")
    if isinstance(grammar, str) and grammar:
        grammar = {e: grammar for e in exts}
    elif isinstance(grammar, dict) and set(grammar) == set(exts) and all(isinstance(g, str) and g for g in grammar.values()):
        grammar = dict(grammar)
    else:
        bad("grammar is one ast-grep language name, or a table naming one for each extension")
    style = raw.get("import_style", "")
    if style not in STYLES:
        bad(f"import_style is one of {', '.join(repr(s) for s in STYLES)}")
    rules = {}
    for key, allowed in RULE_KEYS.items():
        entries = raw.get(key, [])
        if not isinstance(entries, list):
            bad(f"{key} must be tables: write [[{key}]]")
        rules[key] = []
        for i, r in enumerate(entries):
            where = f"[[{key}]] number {i + 1}"
            if not isinstance(r, dict):
                bad(f"{where} must be a table")
            if set(r) - allowed:
                bad(f"{where} has unknown keys: {', '.join(sorted(set(r) - allowed))} (allowed: {', '.join(sorted(allowed))})")
            if not isinstance(r.get("kind"), str) or not r["kind"] or not isinstance(r.get("name"), str) or not r["name"]:
                bad(f'{where} needs kind and name, like kind = "function_item", name = "name"')
            value = r.get("value", [])
            if not isinstance(value, list) or not all(isinstance(x, str) and x for x in value):
                bad(f"{where}: value is a list of node kinds")
            decl = r.get("decl", True)
            if not isinstance(decl, bool):
                bad(f"{where}: decl is true or false")
            rules[key].append({"kind": r["kind"], "name": r["name"], "value": value, "decl": decl})
    if not rules["functions"]:
        bad("needs at least one [[functions]] rule")
    tests = raw.get("tests", {})
    if not isinstance(tests, dict) or set(tests) - TEST_KEYS:
        bad(f"[tests] takes only {', '.join(sorted(TEST_KEYS))}")
    for k in ("name_prefix", "container_prefix"):
        if not isinstance(tests.get(k, ""), str):
            bad(f"[tests] {k} is text")
    for k in ("attributes", "files"):
        if k in tests and not _strings(tests[k]):
            bad(f"[tests] {k} is a list of text")
    indexer = raw.get("indexer")
    if indexer is not None:
        if not isinstance(indexer, dict) or set(indexer) - INDEXER_KEYS:
            bad(f"[indexer] takes only {', '.join(sorted(INDEXER_KEYS))}")
        if not _strings(indexer.get("command")) or "{out}" not in " ".join(indexer["command"]):
            bad('[indexer] command is a list like ["tool", "index", "--output", "{out}"] and must write {out}')
        env = indexer.get("env", {})
        if not isinstance(env, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items()):
            bad("[indexer] env is a table of text")
        if not isinstance(indexer.get("install", ""), str):
            bad("[indexer] install is text")
        indexer = {"command": list(indexer["command"]), "env": dict(env), "install": indexer.get("install", "")}
    pack = {
        "name": name, "grammar": grammar, "extensions": list(exts), "import_style": style,
        "functions": rules["functions"], "containers": rules["containers"],
        "tests": {"name_prefix": tests.get("name_prefix", ""), "container_prefix": tests.get("container_prefix", ""),
                  "attributes": list(tests.get("attributes", [])), "files": list(tests.get("files", []))},
        "indexer": indexer, "path": path,
    }
    pack["hash"] = short_hash(json.dumps({k: v for k, v in pack.items() if k != "path"}, sort_keys=True), 12)
    return pack


def user_dir() -> str:
    return os.path.join(map_home(), "languages")


def load_all() -> dict:
    """{name: pack}: the shipped packs, then the person's, which replace a shipped one by name."""
    found = {}
    for path in sorted(glob.glob(os.path.join(SHIPPED, "*.toml"))):
        name = os.path.basename(path)[:-5]
        found[name] = (path, "shipped")
    for path in sorted(glob.glob(os.path.join(user_dir(), "*", "pack.toml"))):
        found[os.path.basename(os.path.dirname(path))] = (path, "yours")
    packs = {}
    for name, (path, origin) in sorted(found.items()):
        pack = validate(_toml(path), path, name)
        pack["origin"] = origin
        packs[name] = pack
    by_ext = {}
    for name, pack in packs.items():
        for ext in pack["extensions"]:
            if ext in BUILT_IN:
                raise SetupProblem(f"{pack['path']}: {ext} is read by map itself; remove it from the pack")
            if ext in by_ext:
                raise SetupProblem(f"{ext} is claimed by two packs, {by_ext[ext]} and {name}; keep it in one")
            by_ext[ext] = name
    return packs


def by_extension(packs: dict) -> dict:
    """{".ext": (pack name, grammar)}, with Zig as ("zig", "zig")."""
    out = {ext: (lang, lang) for ext, lang in BUILT_IN.items()}
    for name, pack in packs.items():
        for ext in pack["extensions"]:
            out[ext] = (name, pack["grammar"][ext])
    return out


def approval_key(pack: dict) -> str:
    """What the person approves: the exact indexer command and environment."""
    ix = pack["indexer"] or {}
    return short_hash(json.dumps({"command": ix.get("command"), "env": ix.get("env")}, sort_keys=True), 16)
