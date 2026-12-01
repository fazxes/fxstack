"""Project setups: ~/.decision-maker/custom-to-<name>/ with config.toml and notes.md, matched to a checkout by repo id.

config.toml:

    [repo]
    id = "owner/name"

    [scratch]
    base = "HEAD"        # what the scratch clone for small runs starts from: HEAD, or a ref such as origin/main

notes.md holds the repo's own decision rules: what its maintainers call too much, not enough, or the wrong owner.
Without a setup, decision-maker still runs, on its core questions and rules.md.
"""

from __future__ import annotations

import glob
import os
import re

from .base import SetupProblem, decision_home, load_toml

KNOWN = {"repo": {"id"}, "scratch": {"base"}}


def problems(cfg: dict) -> list:
    out = []
    for section, value in cfg.items():
        if section not in KNOWN:
            out.append(f"[{section}]: not a section ({', '.join(sorted(KNOWN))})")
        elif not isinstance(value, dict) or set(value) - KNOWN[section]:
            out.append(f"[{section}]: keys are {sorted(KNOWN[section])}")
    if str((cfg.get("repo") or {}).get("id", "")).count("/") != 1:
        out.append('[repo] id must be "owner/name"')
    return out


def fill(cfg: dict) -> dict:
    return {"repo": dict(cfg.get("repo") or {}), "scratch": dict({"base": "HEAD"}, **(cfg.get("scratch") or {}))}


def find(repo_id: str):
    """(name, config with defaults, folder) of the setup for this repo, or (None, defaults, None)."""
    for path in sorted(glob.glob(os.path.join(decision_home(), "custom-to-*", "config.toml"))):
        cfg = load_toml(path)
        if (cfg.get("repo") or {}).get("id") == repo_id:
            bad = problems(cfg)
            if bad:
                raise SetupProblem(f"{path}: {bad[0]}. Fix it, then run `decide setup check`.")
            folder = os.path.dirname(path)
            return os.path.basename(folder)[len("custom-to-"):], fill(cfg), folder
    return None, fill({}), None


TEMPLATE = '[repo]\nid = "{repo}"\n\n[scratch]\nbase = "HEAD"\n'
NOTES = """# Decisions in {name}

What this repo's maintainers call too much, not enough, or the wrong owner, with an example of each: where state
lives, which helpers to reuse, what a change must not widen, and the traps.
"""


def new(name: str, repo: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        raise SetupProblem("a setup name is lowercase letters, digits, and dashes")
    folder = os.path.join(decision_home(), f"custom-to-{name}")
    if os.path.exists(folder):
        raise SetupProblem(f"{folder} exists already")
    os.makedirs(folder)
    with open(os.path.join(folder, "config.toml"), "w") as f:
        f.write(TEMPLATE.format(repo=repo))
    with open(os.path.join(folder, "notes.md"), "w") as f:
        f.write(NOTES.format(name=name))
    return folder


def check(name: str) -> list:
    path = os.path.join(decision_home(), f"custom-to-{name}", "config.toml")
    if not os.path.isfile(path):
        raise SetupProblem(f"no setup {name}: {path} doesn't exist")
    return problems(load_toml(path))
