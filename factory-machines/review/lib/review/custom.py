"""Custom setups: optional sub-topics for one project, repo, or domain, kept in ~/.review/custom-to-<name>/.

A setup is a folder with two files, both optional:
  config.toml      repos = ["owner/name", ...]: the repos it applies to on its own
  questions.toml   [[question]] adds a sub-topic, [[tighten]] changes a core one, [[off]] turns one off

The core sub-topics in this skill never change. A review uses every setup that lists its repo, plus any
named with `review start ... --with <name>`; with none, it uses the core alone.
"""

from __future__ import annotations

import glob
import os
import re
import shutil

from . import questions
from .base import ReviewError, atomic_write, load_toml, review_home

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
REPO = re.compile(r"^[^/\s]+/[^/\s]+$")
CONFIG_KEYS = {"repos"}
TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "templates", "custom")


def folder(name: str) -> str:
    return os.path.join(review_home(), f"custom-to-{name}")


def names() -> list:
    """Every setup on this machine, by name."""
    return sorted(os.path.basename(p)[len("custom-to-"):] for p in glob.glob(os.path.join(review_home(), "custom-to-*"))
                  if os.path.isdir(p))


def _config(name: str) -> dict:
    path = os.path.join(folder(name), "config.toml")
    return load_toml(path) if os.path.isfile(path) else {}


def repos(name: str) -> list:
    value = _config(name).get("repos", [])
    return [r for r in value if isinstance(r, str)] if isinstance(value, list) else []


def for_repo(repo_id: str, named=()) -> list:
    """The setups a review of repo_id uses: those that list it, then any named. A named setup must exist."""
    chosen = [n for n in names() if repo_id in repos(n)]
    for n in named:
        if not os.path.isdir(folder(n)):
            known = ", ".join(names()) or "none yet"
            raise ReviewError(f"no custom setup named {n!r} (setups on this machine: {known}). "
                              f"Make one with `review custom new {n}`.")
        if n not in chosen:
            chosen.append(n)
    return chosen


def apply(core: list, chosen: list) -> tuple:
    """(sub-topics, notes) after each chosen setup turns some off, tightens some, and adds its own, in that order.

    A broken entry is skipped and named in the notes, so a review still runs; `review custom check` refuses it.
    """
    qs = [dict(q, source="core") for q in core]
    notes = []
    for name in chosen:
        source = f"custom-to-{name}"
        path = os.path.join(folder(name), "questions.toml")
        raw = load_toml(path) if os.path.isfile(path) else {}
        for entry in raw.get("off", []):
            qid, reason = entry.get("id"), str(entry.get("reason", "")).strip()
            if qid not in {q["id"] for q in qs}:
                notes.append(f"{source}: off: no sub-topic {qid!r}; skipped")
            elif len(reason) < 20:
                notes.append(f"{source}: off: sub-topic {qid} needs a reason of at least 20 characters; it stays on")
            else:
                qs = [q for q in qs if q["id"] != qid]
                notes.append(f"{source} turns sub-topic {qid} off: {reason}")
        for entry in raw.get("tighten", []):
            qid = entry.get("id")
            old = next((q for q in qs if q["id"] == qid), None)
            if old is None:
                notes.append(f"{source}: tighten: no sub-topic {qid!r}; skipped")
                continue
            merged = dict(old, **{k: v for k, v in entry.items() if k != "id"}, source=source)
            bad = questions.problems({k: v for k, v in merged.items() if k != "source"}, questions.FACTS)
            if bad:
                notes.append(f"{source}: tighten {qid}: {'; '.join(bad)}; skipped")
                continue
            qs = [merged if q["id"] == qid else q for q in qs]
        for entry in raw.get("question", []):
            bad = questions.problems(entry, questions.FACTS)
            if entry.get("id") in {q["id"] for q in qs}:
                bad.append("an id that is already used")
            if bad:
                notes.append(f"{source}: sub-topic {entry.get('id')!r}: {'; '.join(bad)}; skipped")
                continue
            q = dict(entry, source=source)
            q.setdefault("group", "Custom")
            after = q.pop("after", None)
            ids = [x["id"] for x in qs]
            qs.insert(ids.index(after) + 1 if after in ids else len(qs), q)  # without `after`, at the end
    return qs, notes


def check(name: str, machine_dir: str) -> list:
    """Everything wrong with one setup, as sentences. Empty when every entry is usable."""
    if not os.path.isdir(folder(name)):
        return [f"no custom setup named {name!r}"]
    out = []
    try:
        cfg = _config(name)
        out += [f"config.toml: unknown key {k!r}; use {sorted(CONFIG_KEYS)}" for k in cfg if k not in CONFIG_KEYS]
        listed = cfg.get("repos", [])
        if not isinstance(listed, list) or any(not isinstance(r, str) or not REPO.match(r) for r in listed):
            out.append("config.toml: repos must be a list of \"owner/name\" strings")
        raw = {}
        path = os.path.join(folder(name), "questions.toml")
        if os.path.isfile(path):
            raw = load_toml(path)
        out += [f"questions.toml: unknown table [[{k}]]; use [[question]], [[tighten]], or [[off]]"
                for k in raw if k not in ("question", "tighten", "off")]
        _, notes = apply(questions.load(machine_dir), [name])
        out += [n.split(": ", 1)[1] for n in notes if n.endswith("skipped") or n.endswith("stays on")]
    except ReviewError as err:
        out.append(str(err))
    return out


def new(name: str, repo_ids=()) -> str:
    """Makes ~/.review/custom-to-<name>/ from the template and returns its path."""
    if not NAME.match(name or ""):
        raise ReviewError(f"{name!r} is not a setup name: use lowercase letters, digits, and '-', such as web or security")
    bad = [r for r in repo_ids if not REPO.match(r)]
    if bad:
        raise ReviewError(f"{', '.join(bad)}: a repo is written \"owner/name\"")
    path = folder(name)
    if os.path.exists(path):
        raise ReviewError(f"{path} already exists; edit its questions.toml, or check it with `review custom check {name}`")
    os.makedirs(path)
    shutil.copy(os.path.join(TEMPLATES, "questions.toml"), os.path.join(path, "questions.toml"))
    listed = ", ".join(f'"{r}"' for r in repo_ids)
    atomic_write(os.path.join(path, "config.toml"),
                 "# The repos this setup applies to on its own, as \"owner/name\". Leave it empty to use the setup\n"
                 "# only when a review starts with --with " + name + ".\n" + f"repos = [{listed}]\n")
    return path


def describe(machine_dir: str) -> list:
    """One line per setup: its name, the repos it applies to, and what it changes."""
    lines = []
    for name in names():
        path = os.path.join(folder(name), "questions.toml")
        raw = load_toml(path) if os.path.isfile(path) else {}
        counts = ", ".join(f"{len(raw.get(k, []))} {word}" for k, word in (("question", "added"), ("tighten", "tightened"), ("off", "off")))
        where = ", ".join(repos(name)) or f"only with --with {name}"
        lines.append(f"  {name}: {counts}; applies to {where}  ({folder(name)})")
    return lines
