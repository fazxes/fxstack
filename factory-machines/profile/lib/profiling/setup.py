"""Project setups: ~/.profiling/custom-to-<name>/ with config.toml (the repos it applies to, run counts, the noise
limit, the build, the repo's own benchmarks) and notes.md (what profiling this project needs to know)."""

from __future__ import annotations

import os
import re

from .base import ProfileError, SetupProblem, atomic_write, load_toml, profiling_home, read_text
from . import catalog

DEFAULTS = {
    "repos": [],
    "min_runs": 30,        # the floor on timed runs, whatever the percentile needs
    "warmups": 3,          # untimed runs before warm timing
    "noise_max": 0.05,     # the noise probe's largest accepted variation
    "build": "",           # the command that builds what users run, such as an optimized release build
    "benchmarks": [],      # [{name, command, kind, notes}]: the repo's own benchmark commands
}
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "templates", "setup")


def folder(name: str) -> str:
    return os.path.join(profiling_home(), f"custom-to-{name}")


def names() -> list:
    home = profiling_home()
    if not os.path.isdir(home):
        return []
    return sorted(e[len("custom-to-"):] for e in os.listdir(home)
                  if e.startswith("custom-to-") and os.path.isfile(os.path.join(home, e, "config.toml")))


def load(name: str) -> dict:
    path = os.path.join(folder(name), "config.toml")
    if not os.path.isfile(path):
        raise SetupProblem(f"no setup named {name}: expected {path}. `profile setup list` shows the ones there are.")
    raw = load_toml(path)
    conf = dict(DEFAULTS)
    conf.update(raw)
    conf["name"] = name
    return conf


def check(name: str) -> list:
    try:
        conf = load(name)
        raw = load_toml(os.path.join(folder(name), "config.toml"))
    except ProfileError as err:
        return [str(err)]
    out = [f"config.toml: unknown key {k!r}" for k in raw if k not in DEFAULTS]
    if not isinstance(conf["repos"], list) or any(not re.match(r"^[^/\s]+/[^/\s]+$", str(r)) for r in conf["repos"]):
        out.append("repos: a list of owner/name")
    if not isinstance(conf["min_runs"], int) or conf["min_runs"] < 1:
        out.append("min_runs: a positive whole number")
    if not isinstance(conf["warmups"], int) or conf["warmups"] < 0:
        out.append("warmups: zero or more")
    if not isinstance(conf["noise_max"], (int, float)) or not 0 < conf["noise_max"] < 1:
        out.append("noise_max: a fraction between 0 and 1, such as 0.05")
    for n, bench in enumerate(conf["benchmarks"]):
        if not isinstance(bench, dict) or not bench.get("name") or not bench.get("command"):
            out.append(f"benchmarks[{n}]: needs a name and a command")
        elif bench.get("kind") and bench["kind"] not in catalog.KINDS:
            out.append(f"benchmarks[{n}]: kind {bench['kind']!r} is not one of {', '.join(catalog.KINDS)}")
    if not os.path.isfile(os.path.join(folder(name), "notes.md")):
        out.append("notes.md: missing; write what profiling this project needs to know")
    return out


def choose(repo: str, wanted=None):
    """(name, conf): the setup named with --with, else the one that lists the repo, else the defaults."""
    if wanted:
        return wanted, load(wanted)
    matching = [n for n in names() if repo in (load(n).get("repos") or [])]
    if len(matching) > 1:
        raise SetupProblem(f"setups {', '.join(matching)} all list {repo}; keep one, or choose with --with")
    if matching:
        return matching[0], load(matching[0])
    conf = dict(DEFAULTS)
    conf["name"] = None
    return None, conf


def new(name: str, repo=None) -> str:
    if not NAME.match(name):
        raise ProfileError(f"{name!r} is not a setup name: use lowercase letters, digits, and '-'")
    target = folder(name)
    if os.path.exists(target):
        raise ProfileError(f"{target} already exists; edit it, or choose another name")
    config = read_text(os.path.join(TEMPLATES, "config.toml"))
    if repo:
        config = config.replace("repos = []", f'repos = ["{repo}"]', 1)
    atomic_write(os.path.join(target, "config.toml"), config)
    atomic_write(os.path.join(target, "notes.md"), read_text(os.path.join(TEMPLATES, "notes.md")))
    return target
