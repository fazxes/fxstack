"""Project setups: one project's release settings, rules, examples, and follow-up tasks, in ~/.release/custom-to-<name>/.

A setup is a folder with:
  config.toml   the repos it applies to, the version and changelog files, the release PR, the CI policy (which gates
                the script may approve and which only the person may), the public checks, banned phrases, and tasks
  rules.md      the project's own changelog rules, on top of the skill's rules.md
  examples.md   changelog entries the project shipped
  tasks.md      how to do each follow-up task

The skill never changes. A release uses the setup that lists its repo, or the one named with --setup.
"""

from __future__ import annotations

import copy
import glob
import os
import re
import shutil

from .base import ReleaseError, SetupProblem, atomic_write, load_toml, read_text, release_home

DEFAULTS = {
    "repos": [], "product": "", "tag_prefix": "v", "base": "main", "version_file": "", "version_pattern": "",
    "changelog_file": "CHANGELOG.md", "markers": ["<!-- release:start -->", "<!-- release:end -->"],
    "sections": ["Breaking Changes", "New Features", "Improvements", "Bug Fixes", "Security"],
    "summary_max": 400, "bullet_max": 360, "identity": {}, "sign": True, "branch": "prepare-v{version}",
    "title": "Prepare v{version} release", "labels": [], "body": "", "merge": "merge", "checks": [],
    "worktree_root": "", "workflows": [], "expect_runs": [], "approve": [], "final": [], "cancel_superseded": [],
    "cancel_older_waiting": [], "rerun_once": [], "verify_url": "", "verify_expect": "", "release_assets_min": 0,
    "npm_package": "", "banned": [], "tasks": [],
}
WHEN = ("after-approve", "during-ci", "after-public")
KINDS = ("pr", "note")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
REPO = re.compile(r"^[^/\s]+/[^/\s]+$")
TEMPLATES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))),
                         "templates", "setup")
LISTS = ("repos", "sections", "labels", "checks", "workflows", "expect_runs", "approve", "final", "cancel_superseded",
         "cancel_older_waiting", "rerun_once")
STRINGS = ("product", "tag_prefix", "base", "version_file", "version_pattern", "changelog_file", "branch", "title",
           "body", "merge", "worktree_root", "verify_url", "verify_expect", "npm_package")


def folder(name: str) -> str:
    return os.path.join(release_home(), f"custom-to-{name}")


def names() -> list:
    return sorted(os.path.basename(p)[len("custom-to-"):] for p in glob.glob(os.path.join(release_home(), "custom-to-*"))
                  if os.path.isdir(p))


def _raw(name: str) -> dict:
    path = os.path.join(folder(name), "config.toml")
    return load_toml(path) if os.path.isfile(path) else {}


def load(name) -> dict:
    """The setup's settings over the defaults; with no name, the defaults alone."""
    conf = copy.deepcopy(DEFAULTS)
    if name:
        if not os.path.isdir(folder(name)):
            raise SetupProblem(f"no setup named {name!r} (setups on this machine: {', '.join(names()) or 'none yet'})")
        conf.update(_raw(name))
        conf["name"] = name
    return conf


def choose(repo: str, named) -> str | None:
    if named:
        load(named)
        return named
    matches = [n for n in names() if repo and repo in (_raw(n).get("repos") or [])]
    if len(matches) > 1:
        raise SetupProblem(f"several setups list {repo} ({', '.join(matches)}); pass --setup <name>")
    return matches[0] if matches else None


def check(name: str) -> list:
    """Everything wrong with one setup, as sentences. Empty when it is usable."""
    if not os.path.isdir(folder(name)):
        return [f"no setup named {name!r}"]
    try:
        raw = _raw(name)
    except ReleaseError as err:
        return [str(err)]
    out = [f"config.toml: unknown key {k!r}" for k in raw if k not in DEFAULTS]
    conf = dict(DEFAULTS, **raw)
    for key in LISTS:
        if not isinstance(conf[key], list) or any(not isinstance(v, str) for v in conf[key]):
            out.append(f"config.toml: {key} must be a list of strings")
    for key in STRINGS:
        if not isinstance(conf[key], str):
            out.append(f"config.toml: {key} must be a string")
    if isinstance(conf["repos"], list) and any(isinstance(r, str) and not REPO.match(r) for r in conf["repos"]):
        out.append("config.toml: repos must be written \"owner/name\"")
    both = sorted(set(conf["approve"]) & set(conf["final"])) if isinstance(conf["approve"], list) and \
        isinstance(conf["final"], list) else []
    for env in both:
        out.append(f"config.toml: {env!r} is in both approve and final; a gate is either the script's or the person's")
    if isinstance(conf["version_pattern"], str) and conf["version_pattern"]:
        try:
            if "version" not in re.compile(conf["version_pattern"]).groupindex:
                out.append("config.toml: version_pattern needs a (?P<version>...) group")
        except re.error as err:
            out.append(f"config.toml: version_pattern is not a valid regex: {err}")
    if not (isinstance(conf["markers"], list) and len(conf["markers"]) == 2 and all(isinstance(m, str) for m in conf["markers"])):
        out.append("config.toml: markers must be [start, end]")
    for key in ("summary_max", "bullet_max"):
        if not isinstance(conf[key], int) or conf[key] <= 0:
            out.append(f"config.toml: {key} must be a positive whole number")
    if not isinstance(conf["release_assets_min"], int) or conf["release_assets_min"] < 0:
        out.append("config.toml: release_assets_min must be a whole number")
    if not isinstance(conf["sign"], bool):
        out.append("config.toml: sign must be true or false")
    if conf["merge"] not in ("merge", "squash", "rebase"):
        out.append("config.toml: merge must be merge, squash, or rebase")
    identity = conf["identity"]
    if not isinstance(identity, dict) or any(k not in ("name", "email") or not isinstance(v, str) for k, v in identity.items()):
        out.append("config.toml: identity must be { name = \"...\", email = \"...\" }")
    for entry in conf["banned"] if isinstance(conf["banned"], list) else [None]:
        if not isinstance(entry, dict) or not isinstance(entry.get("phrase"), str) or not isinstance(entry.get("use"), str):
            out.append("config.toml: each [[banned]] needs a phrase and the words to use instead")
    ids = set()
    for task in conf["tasks"] if isinstance(conf["tasks"], list) else [None]:
        if not isinstance(task, dict) or not isinstance(task.get("id"), str) or not isinstance(task.get("title"), str):
            out.append("config.toml: each [[tasks]] needs an id and a title")
            continue
        if task["id"] in ids:
            out.append(f"config.toml: task {task['id']!r} is listed twice")
        ids.add(task["id"])
        if task.get("when") not in WHEN:
            out.append(f"config.toml: task {task['id']!r} has when = {task.get('when')!r}; use one of {', '.join(WHEN)}")
        if task.get("kind") not in KINDS:
            out.append(f"config.toml: task {task['id']!r} has kind = {task.get('kind')!r}; use pr or note")
    return out


def new(name: str, repos=()) -> str:
    if not NAME.match(name or ""):
        raise ReleaseError(f"{name!r} is not a setup name: use lowercase letters, digits, and '-', such as acme")
    bad = [r for r in repos if not REPO.match(r)]
    if bad:
        raise ReleaseError(f"{', '.join(bad)}: a repo is written \"owner/name\"")
    path = folder(name)
    if os.path.exists(path):
        raise ReleaseError(f"{path} already exists; edit its files, then run `release setup check {name}`")
    os.makedirs(path)
    for file in ("rules.md", "examples.md", "tasks.md"):
        shutil.copy(os.path.join(TEMPLATES, file), os.path.join(path, file))
    template = read_text(os.path.join(TEMPLATES, "config.toml"))
    listed = ", ".join(f'"{r}"' for r in repos)
    atomic_write(os.path.join(path, "config.toml"), template.replace("repos = []", f"repos = [{listed}]", 1))
    return path


def describe() -> list:
    lines = []
    for name in names():
        try:
            repos = ", ".join(_raw(name).get("repos") or []) or f"only with --setup {name}"
        except ReleaseError as err:
            repos = f"broken: {err}"
        lines.append(f"  {name}: applies to {repos}  ({folder(name)})")
    return lines
