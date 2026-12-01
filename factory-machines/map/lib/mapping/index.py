"""Builds the map: parse what changed, resolve everything, write the query index.

~/.map/<owner>__<name>/
  facts.sqlite                 one row per file content, keyed by blob hash and extractor version
  checkouts/<id>/index.sqlite  the query index for one checkout, replaced whole on refresh
  checkouts/<id>/state.json    the fingerprint it was built from, and counts
  checkouts/<id>/<pack>.scip   a pack language's last SCIP index (indexer.py)
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from . import engine, extract, indexer, inventory, link, packs, resolve
from .base import SetupProblem, atomic_write, locked, repo_home, short_hash

LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def extractor_version() -> str:
    with open(extract.__file__, "rb") as f:
        return short_hash(f.read().decode("utf-8", "replace") + engine.VERSION, 12)


def checkout_dir(checkout: str) -> str:
    return os.path.join(repo_home(checkout), "checkouts", short_hash(os.path.realpath(checkout), 12))


def _init_worker(lib, engine_dir):
    for p in (engine_dir, lib):
        if p not in sys.path:
            sys.path.insert(0, p)


def _parse(args):
    abs_path, lang, pack, rel = args
    from ast_grep_py import SgRoot
    from mapping import extract as ex
    with open(abs_path, "rb") as f:
        text = f.read().decode("utf-8", "replace")
    return ex.facts(SgRoot, lang, text, pack, rel)


def _facts_db(home):
    os.makedirs(home, exist_ok=True)
    db = sqlite3.connect(os.path.join(home, "facts.sqlite"))
    db.execute("CREATE TABLE IF NOT EXISTS facts (sha TEXT, version TEXT, lang TEXT, json TEXT, PRIMARY KEY (sha, version, lang))")
    return db


def refresh(checkout: str, settings: dict = None, log=print, zig_build: dict = None) -> dict:
    """zig_build: how refresh read the build's module names ({status, note, reasons}), kept in the state."""
    sg = engine.load()
    settings = settings or {}
    home = repo_home(checkout)
    with locked(home):
        started = time.time()
        files = inventory.files(checkout)
        ignore = settings.get("ignore") or []
        all_packs = packs.load_all()
        for name, pk in all_packs.items():
            for g in sorted(set(pk["grammar"].values())):
                if not engine.has_language(sg, g):
                    raise SetupProblem(f"the {name} pack names grammar {g!r}, which the engine doesn't have. "
                                       f"Fix {pk['path']}, then run `map lang check {name}`.")
        by_ext = packs.by_extension(all_packs)
        lang_of = {p: by_ext[os.path.splitext(p)[1]][0] for p in files if os.path.splitext(p)[1] in by_ext}
        wanted = {p: s for p, s in files.items() if p in lang_of and not _ignored(p, ignore)}
        base_version = extractor_version()
        versions = {"zig": base_version, **{n: base_version + ":" + pk["hash"] for n, pk in all_packs.items()}}
        db = _facts_db(home)
        cached, todo = {}, []
        for path, sha in sorted(wanted.items()):
            lang = lang_of[path]
            row = db.execute("SELECT json FROM facts WHERE sha=? AND version=? AND lang=?", (sha, versions[lang], lang)).fetchone()
            if row:
                cached[path] = json.loads(row[0])
            else:
                todo.append(path)
        jobs = [(os.path.join(checkout, p), lang_of[p], all_packs.get(lang_of[p]), p) for p in todo]
        if len(jobs) > 48:
            with ProcessPoolExecutor(min(8, os.cpu_count() or 2), initializer=_init_worker, initargs=(LIB, engine.engine_dir())) as ex:
                parsed = list(ex.map(_parse, jobs, chunksize=8))
        else:
            parsed = [extract.facts(sg.SgRoot, lang, open(p, "rb").read().decode("utf-8", "replace"), pack, rel)
                      for p, lang, pack, rel in jobs]
        for path, f in zip(todo, parsed):
            cached[path] = f
            db.execute("INSERT OR REPLACE INTO facts VALUES (?, ?, ?, ?)",
                       (wanted[path], versions[f["lang"]], f["lang"], json.dumps(f, separators=(",", ":"))))
        db.commit()
        db.close()
        styles = {n: pk["import_style"] for n, pk in all_packs.items()}
        program = resolve.Program(cached, dict(settings, ts_configs=ts_configs(checkout, files), all_files=files, styles=styles))
        calls, refs = program.resolve_all()
        imports = program.module_edges()
        folder = checkout_dir(checkout)
        os.makedirs(folder, exist_ok=True)
        languages = {}
        for name in sorted({lang_of[p] for p in wanted} - {"zig"}):
            mine = {p: f for p, f in cached.items() if f["lang"] == name}
            blobs = {p: wanted[p] for p in mine}
            docs, indexed, status, note = indexer.index_for(all_packs[name], checkout, folder, blobs, files, log)
            more_calls, more_refs = link.link(mine, lambda p: _read(checkout, p), docs, indexed, blobs,
                                              "no index: " + (note or status) if docs is None else "")
            calls += more_calls
            refs += more_refs
            stale = sum(1 for p in blobs if docs is not None and indexed.get(p) != blobs[p])
            languages[name] = {"files": len(mine), "status": status, "note": note, "stale_files": stale}
        state = {
            "checkout": os.path.realpath(checkout), "head": inventory.head(checkout),
            "fingerprint": inventory.fingerprint(checkout, files), "built_at": int(time.time()),
            "files": len(files), "mapped": len(wanted), "parsed": len(todo), "version": base_version,
            "languages": languages,
        }
        if zig_build:
            unfollowed = sum(1 for e in imports if e["kind"] == "package")
            state["zig_build"] = dict(zig_build, unfollowed=unfollowed)
        tmp = os.path.join(folder, f".index-{os.getpid()}.sqlite")
        if os.path.exists(tmp):
            os.unlink(tmp)
        _write_index(tmp, program, cached, wanted, calls, refs, imports, state)
        os.replace(tmp, os.path.join(folder, "index.sqlite"))
        state["seconds"] = round(time.time() - started, 2)
        atomic_write(os.path.join(folder, "state.json"), json.dumps(state, indent=2, sort_keys=True))
        log(f"parsed {len(todo)} of {len(wanted)} files ({len(files)} in the checkout), "
            f"{len(calls)} calls, in {state['seconds']} s")
        return state


def _read(checkout, path):
    with open(os.path.join(checkout, path), "rb") as f:
        return f.read().decode("utf-8", "replace")


def _ignored(path, patterns):
    import fnmatch
    return any(fnmatch.fnmatch(path, p) or path.startswith(p.rstrip("*")) for p in patterns)


SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE files (path TEXT PRIMARY KEY, lang TEXT, sha TEXT, errors TEXT);
CREATE TABLE decls (gid TEXT PRIMARY KEY, path TEXT, name TEXT, qname TEXT, kind TEXT, container TEXT,
                    line INTEGER, end_line INTEGER, pub INTEGER);
CREATE TABLE calls (path TEXT, line INTEGER, col INTEGER, caller TEXT, target TEXT, cls TEXT, reason TEXT,
                    external TEXT, chain TEXT, last TEXT);
CREATE TABLE refs (path TEXT, line INTEGER, col INTEGER, caller TEXT, target TEXT, chain TEXT);
CREATE TABLE imports (path TEXT, line INTEGER, spec TEXT, target TEXT, kind TEXT, in_test INTEGER);
CREATE INDEX imports_path ON imports (path);
CREATE INDEX imports_target ON imports (target);
CREATE INDEX calls_target ON calls (target);
CREATE INDEX calls_caller ON calls (caller);
CREATE INDEX calls_last ON calls (last);
CREATE INDEX refs_target ON refs (target);
CREATE INDEX decls_name ON decls (name);
CREATE INDEX decls_path ON decls (path);
"""


def _write_index(path, program, facts, shas, calls, refs, imports, state):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO meta VALUES (?, ?)", [(k, json.dumps(v)) for k, v in sorted(state.items())])
    db.executemany("INSERT INTO files VALUES (?, ?, ?, ?)",
                   [(p, f["lang"], shas[p], json.dumps(f["errors"])) for p, f in sorted(facts.items())])
    db.executemany("INSERT INTO decls VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   [(gid, d["path"], d["name"], program.qualified(gid), d["kind"], d["container"], d["line"], d["end"],
                     int(bool(d.get("pub")))) for gid, d in sorted(program.decls.items())])
    db.executemany("INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   [(c["path"], c["line"], c["col"], c["caller"], c["target"], c["cls"], c["reason"], c["external"],
                     c["chain"], c["chain"].rsplit(".", 1)[-1]) for c in calls])
    db.executemany("INSERT INTO refs VALUES (?, ?, ?, ?, ?, ?)",
                   [(r["path"], r["line"], r["col"], r["caller"], r["target"], r["chain"]) for r in refs])
    db.executemany("INSERT INTO imports VALUES (?, ?, ?, ?, ?, ?)",
                   [(i["path"], i["line"], i["spec"], i["target"], i["kind"], int(i["in_test"])) for i in imports])
    db.commit()
    db.close()


def open_index(checkout: str):
    folder = checkout_dir(checkout)
    path = os.path.join(folder, "index.sqlite")
    state_path = os.path.join(folder, "state.json")
    if not os.path.exists(path) or not os.path.exists(state_path):
        return None, None
    with open(state_path) as f:
        state = json.load(f)
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True), state


def digest(db) -> str:
    """A hash of the index's content, without the build time: equal inputs give equal digests."""
    h = hashlib.sha256()
    for table, order in (("files", "path"), ("decls", "gid"), ("calls", "path, line, col, chain"), ("refs", "path, line, col, chain"),
                         ("imports", "path, line, spec, target")):
        for row in db.execute(f"SELECT * FROM {table} ORDER BY {order}"):
            h.update(repr(row).encode())
    return h.hexdigest()[:16]


def ts_configs(checkout: str, files) -> list:
    """Each tsconfig.json in the checkout, read as data (nothing in it runs), with relative `extends` followed.

    One entry per config: {dir, paths, paths_dir, base_url}. paths resolve against base_url when it is set,
    otherwise against the folder of the config that wrote them, as tsc does.
    """
    out = []
    for rel in sorted(p for p in files if posixpath.basename(p) == "tsconfig.json"):
        opts = _ts_options(checkout, rel, 0)
        if opts is None:
            continue
        out.append({"dir": posixpath.dirname(rel), "paths": opts["paths"] or {}, "base_url": opts["base_url"],
                    "paths_dir": opts["base_url"] if opts["base_url"] is not None else opts["paths_dir"]})
    return out


def _ts_options(checkout, rel, depth):
    full = os.path.realpath(os.path.join(checkout, rel))
    if not full.startswith(os.path.realpath(checkout) + os.sep) or not os.path.isfile(full):
        return None  # never read outside the checkout, through `..` or a link, nor a device or pipe
    try:
        with open(full, encoding="utf-8") as f:
            cfg = _jsonc(f.read())
    except (OSError, ValueError):
        return None
    if not isinstance(cfg, dict):
        return None
    here = posixpath.dirname(rel)
    merged = {"paths": None, "paths_dir": here, "base_url": None}
    ext = cfg.get("extends")
    for e in [ext] if isinstance(ext, str) else ext if isinstance(ext, list) else []:
        if not (isinstance(e, str) and e.startswith(".")) or depth >= 8:
            continue  # a package (`@tsconfig/node20`) lives outside the checkout
        target = posixpath.normpath(posixpath.join(here, e))
        target = target if target.endswith(".json") else target + ".json"
        parent = _ts_options(checkout, target, depth + 1)
        if parent:
            if parent["paths"] is not None:
                merged["paths"], merged["paths_dir"] = parent["paths"], parent["paths_dir"]
            if parent["base_url"] is not None:
                merged["base_url"] = parent["base_url"]
    co = cfg.get("compilerOptions") if isinstance(cfg.get("compilerOptions"), dict) else {}
    if isinstance(co.get("baseUrl"), str):
        merged["base_url"] = posixpath.normpath(posixpath.join(here, co["baseUrl"]))
    if isinstance(co.get("paths"), dict):
        merged["paths"] = {k: [s for s in v if isinstance(s, str)] for k, v in co["paths"].items() if isinstance(v, list)}
        merged["paths_dir"] = here
    return merged


def _jsonc(text: str):
    """JSON with comments and trailing commas, as tsconfig.json allows."""
    out, strings, i, n = [], [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':  # a string is set aside, so neither comment nor comma rules touch its text
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            strings.append(text[i:j + 1])
            out.append(f"\x01{len(strings) - 1}\x01")
            i = j + 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    shape = re.sub(r",(\s*[}\]])", r"\1", "".join(out))
    return json.loads(re.sub("\x01(\\d+)\x01", lambda m: strings[int(m.group(1))], shape))
