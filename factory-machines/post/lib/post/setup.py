"""Project setups: a project's own shape, voice, and examples, kept in ~/.post/custom-to-<name>/.

A setup is a folder with:
  config.toml   the repos it applies to and the release shape: product, link, closing bullet, glyph, limits,
                maintainers credits never thank, and banned phrases with what to say instead
  rules.md      the project's own rules, on top of the skill's rules.md
  examples.md   posts the project accepted, and what was cut and why

The skill itself never changes. A post uses the setup that lists its repo, or the one named with --setup;
with none, only the generic checks apply.
"""

from __future__ import annotations

import copy
import glob
import os
import re
import shutil

from .base import PostError, atomic_write, load_toml, post_home

DEFAULTS = {
    "repos": [], "product": "", "link": "", "closing": "", "glyph": "•", "bullets": [3, 8], "bullet_max": 60,
    "tagline_max": 80, "length_max": 280, "maintainers": [], "banned": [],
}
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
REPO = re.compile(r"^[^/\s]+/[^/\s]+$")
TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))),
                         "templates", "setup")


def folder(name: str) -> str:
    return os.path.join(post_home(), f"custom-to-{name}")


def names() -> list:
    return sorted(os.path.basename(p)[len("custom-to-"):] for p in glob.glob(os.path.join(post_home(), "custom-to-*"))
                  if os.path.isdir(p))


def _raw(name: str) -> dict:
    path = os.path.join(folder(name), "config.toml")
    return load_toml(path) if os.path.isfile(path) else {}


def load(name: str) -> dict:
    if not os.path.isdir(folder(name)):
        raise PostError(f"no setup named {name!r} (setups on this machine: {', '.join(names()) or 'none yet'})")
    conf = copy.deepcopy(DEFAULTS)
    conf.update(_raw(name))
    conf["name"] = name
    return conf


def choose(repo: str, named) -> str | None:
    """The setup a post uses: the one named, else the one that lists this repo, else none."""
    if named:
        load(named)  # an unknown name stops here
        return named
    matches = [n for n in names() if repo and repo in (_raw(n).get("repos") or [])]
    if len(matches) > 1:
        raise PostError(f"several setups list {repo} ({', '.join(matches)}); pass --setup <name>")
    return matches[0] if matches else None


def check(name: str) -> list:
    """Everything wrong with one setup, as sentences. Empty when it is usable."""
    try:
        raw = _raw(name) if os.path.isdir(folder(name)) else None
    except PostError as err:
        return [str(err)]
    if raw is None:
        return [f"no setup named {name!r}"]
    out = [f"config.toml: unknown key {k!r}" for k in raw if k not in DEFAULTS]
    conf = dict(DEFAULTS, **raw)
    if not isinstance(conf["repos"], list) or any(not isinstance(r, str) or not REPO.match(r) for r in conf["repos"]):
        out.append("config.toml: repos must be a list of \"owner/name\" strings")
    for key in ("product", "link", "closing", "glyph"):
        if not isinstance(conf[key], str):
            out.append(f"config.toml: {key} must be a string")
    if isinstance(conf["link"], str) and conf["link"] and "{version}" not in conf["link"]:
        out.append("config.toml: link must contain {version}, such as https://example.com/changelog#v{version}")
    if not isinstance(conf["glyph"], str) or not conf["glyph"].strip() or len(conf["glyph"]) > 2:
        out.append("config.toml: glyph must be one character, such as \"•\"")
    bullets = conf["bullets"]
    if not (isinstance(bullets, list) and len(bullets) == 2 and all(isinstance(b, int) for b in bullets)
            and 1 <= bullets[0] <= bullets[1]):
        out.append("config.toml: bullets must be [fewest, most], such as [5, 8]")
    for key in ("bullet_max", "tagline_max", "length_max"):
        if not isinstance(conf[key], int) or conf[key] <= 0:
            out.append(f"config.toml: {key} must be a positive whole number")
    if not isinstance(conf["maintainers"], list) or any(not isinstance(m, str) for m in conf["maintainers"]):
        out.append("config.toml: maintainers must be a list of GitHub logins")
    for entry in conf["banned"] if isinstance(conf["banned"], list) else [None]:
        if not isinstance(entry, dict) or not isinstance(entry.get("phrase"), str) or not isinstance(entry.get("use"), str):
            out.append("config.toml: each [[banned]] needs a phrase and the words to use instead")
    return out


def new(name: str, repos=()) -> str:
    if not NAME.match(name or ""):
        raise PostError(f"{name!r} is not a setup name: use lowercase letters, digits, and '-', such as acme")
    bad = [r for r in repos if not REPO.match(r)]
    if bad:
        raise PostError(f"{', '.join(bad)}: a repo is written \"owner/name\"")
    path = folder(name)
    if os.path.exists(path):
        raise PostError(f"{path} already exists; edit its files, then run `post setup check {name}`")
    os.makedirs(path)
    for file in ("rules.md", "examples.md"):
        shutil.copy(os.path.join(TEMPLATES, file), os.path.join(path, file))
    template = open(os.path.join(TEMPLATES, "config.toml"), encoding="utf-8").read()
    listed = ", ".join(f'"{r}"' for r in repos)
    atomic_write(os.path.join(path, "config.toml"), template.replace("repos = []", f"repos = [{listed}]", 1))
    return path


def describe() -> list:
    lines = []
    for name in names():
        try:
            repos = ", ".join(_raw(name).get("repos") or []) or f"only with --setup {name}"
        except PostError as err:
            repos = f"broken: {err}"
        lines.append(f"  {name}: applies to {repos}  ({folder(name)})")
    return lines
