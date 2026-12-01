"""A pack's SCIP indexer: approved by the person once per exact command, run by `map refresh` when stale.

Some indexers run the checkout's own code (build scripts, a build tool), so the command never runs until the
person approves it with `map lang approve <name> --yes`. The approval is the hash of the command and its
environment as the pack writes them; a changed command needs approving again. map never installs an indexer:
it shows the pack's install line for the person to run.

~/.map/approvals.json            {"<pack>": ["<approval key>", ...]}
<checkout dir>/<pack>.scip       the last index
<checkout dir>/<pack>.scip.json  {"key", "fingerprint", "blobs": {path: blob}} of the files it was built from
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time

from . import packs
from .base import atomic_write, locked, map_home, short_hash
from .extract import matches_glob


def _approvals_path():
    return os.path.join(map_home(), "approvals.json")


def _approvals():
    try:
        with open(_approvals_path()) as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError:
        return {}  # unreadable: nothing is approved
    return data if isinstance(data, dict) else {}


def approved_key(name, key) -> bool:
    """Whether the person approved this exact command (its key) under this name."""
    return key in (_approvals().get(name) or [])


def approve_key(name, key) -> str:
    home = map_home()
    with locked(home):
        data = _approvals()
        data[name] = sorted(set(data.get(name) or []) | {key})
        atomic_write(_approvals_path(), json.dumps(data, indent=2, sort_keys=True))
    return key


def approved(pack) -> bool:
    return bool(pack["indexer"]) and approved_key(pack["name"], packs.approval_key(pack))


def approve(pack) -> str:
    return approve_key(pack["name"], packs.approval_key(pack))


def _sub(s, values):
    for k, v in values.items():
        s = s.replace("{" + k + "}", v)
    return s


def render(pack, root, out, files):
    """The command and environment to run, with placeholders filled in."""
    home = map_home()
    values = {"root": root, "out": out, "cache": os.path.join(home, "cache", pack["name"]), "home": home}
    argv = []
    for a in pack["indexer"]["command"]:
        if a.startswith("{each:") and a.endswith("}"):
            argv += sorted(p for p in files if matches_glob(p, [a[6:-1]]))
        else:
            argv.append(_sub(a, values))
    env = {k: _sub(v, values) for k, v in pack["indexer"]["env"].items()}
    return argv, env


def install_line(pack) -> str:
    return _sub((pack["indexer"] or {}).get("install", ""), {"home": map_home()})


def installed(argv0) -> bool:
    if "/" in argv0:
        return os.path.isfile(argv0) and os.access(argv0, os.X_OK)
    return shutil.which(argv0) is not None


def fingerprint(blobs: dict) -> str:
    return short_hash(json.dumps(sorted(blobs.items())), 16)


def index_for(pack, checkout, folder, blobs, all_files, log):
    """(docs or None, blobs the index was built from, status, note). Runs the indexer only when the language's files
    changed since the last index and the person approved this exact command."""
    from . import scip

    name = pack["name"]
    out = os.path.join(folder, f"{name}.scip")
    side_path = out + ".json"
    key = packs.approval_key(pack) if pack["indexer"] else None
    side = None
    try:
        with open(side_path) as f:
            side = json.load(f)
    except (FileNotFoundError, ValueError):
        side = None
    usable = side is not None and side.get("key") == key and os.path.exists(out)

    def read_old(status, note):
        if not usable:
            return None, {}, status, note
        try:
            with open(out, "rb") as f:
                return scip.read(f.read()), side.get("blobs") or {}, status, note
        except (OSError, scip.ScipError) as e:
            return None, {}, "failed", f"its last index can't be read: {e}"

    if not pack["indexer"]:
        return None, {}, "no indexer", "its pack names no indexer"
    if not approved(pack):
        return None, {}, "not approved", (f"its indexer isn't approved. Ask the person, then run "
                                           f"`map lang approve {name} --yes`")
    fp = fingerprint(blobs)
    if usable and side.get("fingerprint") == fp:
        return read_old("ok", None)
    argv, env = render(pack, os.path.realpath(checkout), out + f".{os.getpid()}.tmp", all_files)
    if not installed(argv[0]):
        line = install_line(pack)
        return read_old("not installed", f"its indexer isn't installed ({argv[0]})."
                        + (f" Ask the person to run: {line}" if line else ""))
    os.makedirs(os.path.join(map_home(), "cache", name), exist_ok=True)
    tmp = argv_out = out + f".{os.getpid()}.tmp"
    started = time.time()
    log(f"{name}: running its indexer, {os.path.basename(argv[0])}")
    try:
        proc = subprocess.run(argv, cwd=checkout, env=dict(os.environ, **env), capture_output=True, text=True)
        rc, err = proc.returncode, (proc.stderr or proc.stdout or "").strip()
    except OSError as e:
        rc, err = -1, str(e)
    seconds = round(time.time() - started, 1)
    if rc != 0 or not os.path.exists(argv_out):
        if os.path.exists(tmp):
            os.unlink(tmp)
        lines = [l.strip() for l in err.splitlines() if l.strip()]
        # The line that says "error" says what's wrong; a stack trace after it doesn't.
        said = next((l for l in lines if "error" in l.lower()), lines[-1] if lines else "no output")[:200]
        return read_old("failed", f"its indexer failed (exit {rc}, {seconds} s): {said}")
    os.replace(tmp, out)
    atomic_write(side_path, json.dumps({"key": key, "fingerprint": fp, "blobs": blobs, "seconds": seconds}))
    log(f"{name}: indexed in {seconds} s")
    with open(out, "rb") as f:
        try:
            return scip.read(f.read()), blobs, "ok", None
        except scip.ScipError as e:
            return None, {}, "failed", f"its index can't be read: {e}"
