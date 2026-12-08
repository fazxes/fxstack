"""The review as an exam: start, the hard checks, one area of sub-topics at a time, runs, answers, the report."""

from __future__ import annotations

import contextlib
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time

from . import STATE_VERSION, answers, custom, facts, packs, proc, questions
from .base import (ReviewError, Store, atomic_write, default_branch, file_lock, git, main_checkout, now_iso, read_text,
                   repo_id, rev_parse, review_home, run_cmd, top_level)

MACHINE_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", ".."))
DEFAULT_TIMEOUT = 3600
MAX_RUNS = 4
OPEN, NA, UNCHECKED = "open", "not asked", "unchecked"
ANSWERED = ("fine", "problem", "not_applicable")
HARD = answers.HARD
RUNNER_SCRATCH = ".review-scratch"  # the copy of a run's scratch folder, inside the worktree the runner copies
# Review runs per PR for each model family, set by the person in ~/.review/run-limits.json, such as
# {"runs_per_pr": {"small": 2, "large": 1}}. Every started run counts, also one that was stopped.
RUN_LIMITS_FILE = "run-limits.json"
# A fix check, the run after a finished review of the same PR, asks only the earlier run's blocking
# problems, these sub-topics, and the script's hard checks.
FIX_CHECK_KEEP = ("0a",)


def _runner() -> dict:
    """An optional remote runner for the heavy hard checks, so reviews do not load this machine. It
    comes from runner.json in REVIEW_HOME: {"prefix": [argv...], "done": [argv...], "env": {...}}.
    Each hard check runs as the prefix followed by the check as one quoted argument; "done" runs in
    each worktree before it is removed; "{review}" in an env value becomes the review's name.
    Without the file, or with REVIEW_LOCAL=1, checks run here as before."""
    if os.environ.get("REVIEW_LOCAL"):
        return {}
    try:
        with open(os.path.join(review_home(), "runner.json"), encoding="utf-8") as handle:
            runner = json.load(handle)
    except (OSError, ValueError):
        return {}
    return runner if isinstance(runner, dict) and isinstance(runner.get("prefix"), list) and runner["prefix"] else {}


def _names_runner(cmd: str, prefix: list) -> bool:
    """True when cmd starts with the runner's own command, so the run would wrap the runner in itself."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = cmd.split()
    own = [str(a) for a in prefix]
    return len(words) >= len(own) and os.path.basename(words[0]) == os.path.basename(own[0]) and words[1:len(own)] == own[1:]


SIDES = {"head": "the PR", "base": "main"}


class Refused(Exception):
    """A gate refused: the agent fixes what it says and tries again (exit 1)."""


class Review:
    """One review: its own folder, state, and lock, so reviews of the same repo run side by side."""

    def __init__(self, folder: str):
        self.dir = folder
        self.name = os.path.basename(folder)
        self.store = Store(folder, STATE_VERSION)

    def read(self) -> dict:
        with self.store.locked():
            return self.store.load()

    def update(self, change):
        """Runs change(run) under this review's lock and saves. Every holder keeps the lock for a moment only."""
        with self.store.locked():
            run = self.store.load()
            out = change(run)
            self.store.save(run)
        return out


class Repo:
    """The repo being reviewed, and its folder of reviews: ~/.review/<owner>__<name>/."""

    def __init__(self, cwd: str):
        self.checkout = main_checkout(top_level(cwd))
        self.id = repo_id(self.checkout)
        self.dir = os.path.join(review_home(), self.id.replace("/", "__"))

    def reviews(self) -> list:
        """Every review of this repo, oldest first, as (Review, state)."""
        found = []
        for path in glob.glob(os.path.join(self.dir, "*", "state.json")):
            review = Review(os.path.dirname(path))
            try:
                found.append((review, review.read()))
            except ReviewError:
                continue  # not a review this version reads
        return sorted(found, key=lambda pair: (pair[1]["created"], _made_at(pair[0].dir)))

    def find(self, handle: str) -> Review:
        """The review a handle names: its folder name, or the PR number of its one open review."""
        name = str(handle).strip().lstrip("#")
        found = self.reviews()
        for review, _ in found:
            if review.name == name:
                return review
        of_pr = [(review, run) for review, run in found if str(run["target"].get("pr")) == name]
        still_open = [review for review, run in of_pr if not run.get("finished")]
        if len(still_open) > 1:
            raise ReviewError(f"PR {name} has {len(still_open)} open reviews ({', '.join(r.name for r in still_open)}); "
                              "name the one you mean")
        if of_pr:
            return still_open[0] if still_open else of_pr[-1][0]
        opened = [review.name for review, run in found if not run.get("finished")]
        raise ReviewError(f"no review {name!r} of {self.id}." + (f" Open reviews: {', '.join(opened)}." if opened else "")
                          + " Start one with `review start <pr number or commit>`.")


def _say(line: str) -> None:
    print(line, flush=True)


def _env(run: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env.update(REVIEW_HEAD=run["head_wt"], REVIEW_BASE=run["base_wt"], REVIEW_SCRATCH=os.path.join(run["dir"], "scratch"))
    # The runner's own variables, such as who owns its machines: the hard checks and the agent's
    # `review run` commands then share each worktree's remote machine and its build output.
    name = os.path.basename(run["dir"].rstrip("/"))
    for key, value in (_runner().get("env") or {}).items():
        env[str(key)] = str(value).replace("{review}", name)
    return env


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (TypeError, ValueError, ProcessLookupError, PermissionError):
        return False


# ---------------------------------------------------------------- start


def _resolve(repo: Repo, target: str, base_ref, head_ref) -> dict:
    info = {"pr": None, "title": "", "body": "", "labels": []}
    if re.fullmatch(r"#?[0-9]+", target):
        number = target.lstrip("#")
        if not shutil.which("gh"):
            raise ReviewError("reviewing a pull request by number needs the GitHub CLI (gh); give a commit instead")
        code, out = run_cmd(["gh", "pr", "view", number, "--json", "headRefOid,baseRefName,labels,title,body,state,mergeCommit"],
                            cwd=repo.checkout, check=False)
        if code != 0:
            raise ReviewError(f"gh pr view {number} failed: {out.strip()}")
        pr = json.loads(out)
        git(repo.checkout, "fetch", "-q", "origin", f"pull/{number}/head", pr["baseRefName"], timeout=900)
        info.update(pr=int(number), title=pr.get("title", ""), body=pr.get("body") or "",
                    labels=[l["name"] for l in pr.get("labels", [])])
        head = pr["headRefOid"]
        if head_ref:  # an earlier head of the pull request, recorded before it moved
            if run_cmd(["git", "-C", repo.checkout, "cat-file", "-e", head_ref + "^{commit}"], check=False)[0] != 0:
                git(repo.checkout, "fetch", "-q", "origin", head_ref, timeout=900)
            head = rev_parse(repo.checkout, head_ref)
        base_branch = f"origin/{pr['baseRefName']}"
        merged = (pr.get("mergeCommit") or {}).get("oid") if pr.get("state") == "MERGED" else None
        if merged:  # after the merge the PR is part of its base branch: compare with the branch as it was before
            if run_cmd(["git", "-C", repo.checkout, "cat-file", "-e", merged + "^{commit}"], check=False)[0] != 0:
                git(repo.checkout, "fetch", "-q", "origin", merged, timeout=900)
            base_branch = merged + "^1"
    else:
        head = rev_parse(repo.checkout, head_ref or target)
        base_branch = default_branch(repo.checkout)
        log = git(repo.checkout, "log", "-1", "--format=%s%n%n%b", head)
        info["title"], _, info["body"] = log.partition("\n\n")
    base = rev_parse(repo.checkout, base_ref) if base_ref else git(repo.checkout, "merge-base", base_branch, head).strip()
    info["head_sha"], info["base_sha"] = head, base
    info["commits"] = [c for c in git(repo.checkout, "log", "--format=%B%x00", f"{base}..{head}").split("\x00") if c.strip()]
    return info


def _saved_items(q: dict) -> dict:
    """The items an open list question already holds, from partial answers or carried from an earlier review."""
    if q["status"] != OPEN or "answer" not in q:
        return {}
    return q["answer"].get("items", {})


def _with_saved(q: dict, ans):
    """A cover_all answer joined to the items saved before it, so the checks see the whole list."""
    if not (q.get("cover_all") and isinstance(ans, dict) and isinstance(ans.get("items", {}), dict)):
        return ans
    return dict(ans, items={**_saved_items(q), **ans.get("items", {})})


def _blob(checkout: str, sha: str, path: str) -> str:
    return git(checkout, "rev-parse", "--verify", "-q", f"{sha}:{path}", check=False)


def _unchanged(checkout: str, path: str, old: dict, new: dict) -> bool:
    """True when path is the same at main and at the PR's head as in the earlier review; missing on both counts as the same."""
    return all(_blob(checkout, old[side], path) == _blob(checkout, new[side], path) for side in ("base_sha", "head_sha"))


def _earlier(repo: Repo, from_, pr):
    """The review to carry answers from: the one named, else the newest other review of the same PR, else none."""
    if from_:
        return repo.find(from_).read()
    same_pr = [run for _, run in repo.reviews() if pr is not None and run["target"]["pr"] == pr]
    return same_pr[-1] if same_pr else None


def _carry(run: dict, earlier: dict, checkout: str) -> None:
    """Copies the earlier review's list items for files that did not change into the open list questions."""
    for q in run["questions"]:
        if q["status"] != OPEN or not (q.get("cover_all") and q.get("list")):
            continue
        listed = _lists(run).get(q["list"], [])
        before = next((x for x in earlier["questions"] if x["id"] == q["id"]), {})
        saved = before.get("answer", {}).get("items", {})
        kept = {k: v for k, v in saved.items() if k in listed and _unchanged(checkout, k, earlier["target"], run["target"])}
        if not kept:
            continue
        q["answer"] = {"partial": True, "reason": f"carried from review {earlier['id']}; the files are the same at base and head",
                       "items": kept}
        run["notes"].append(f"{q['id']}: carried {len(kept)} of {len(listed)} items from review {earlier['id']} "
                            "(the files are the same at base and head)")


def run_limits() -> dict:
    """Runs per PR for each model family, in the file's order; empty when the person set no limits."""
    path = os.path.join(review_home(), RUN_LIMITS_FILE)
    if not os.path.exists(path):
        return {}
    shape = f'{path} must hold {{"runs_per_pr": {{"<model family>": <runs>, ...}}}}'
    try:
        data = json.loads(read_text(path))
    except ValueError as err:
        raise ReviewError(f"{shape}; it is not JSON: {err}") from err
    limits = data.get("runs_per_pr") if isinstance(data, dict) else None
    if not isinstance(limits, dict) or not limits or not all(
            isinstance(k, str) and k.strip() and isinstance(v, int) and not isinstance(v, bool) and v >= 0
            for k, v in limits.items()):
        raise ReviewError(shape)
    return {k.strip().lower(): v for k, v in limits.items()}


def model_family(name, limits: dict) -> str:
    """The first family in the limits whose name is part of the model's name, or ''."""
    low = str(name or "").lower()
    return next((family for family in limits if family in low), "")


def _made_at(path: str) -> float:
    """When a review's folder was made, finer than its whole-second `created`, so runs of one second keep their order."""
    try:
        info = os.stat(path)
    except OSError:
        return 0.0
    return getattr(info, "st_birthtime", info.st_ctime)


def _abandoned(run: dict) -> bool:
    return str(run.get("verdict") or "").startswith("ABANDONED")


def _run_family(run: dict, limits: dict) -> str:
    """The run's family under the current limits: from its model's name, else the family it recorded."""
    return model_family(run.get("model"), limits) or run.get("model_family") or ""


def _empty_run(run: dict) -> bool:
    """A run whose base and head are the same commit read no change, such as a merged PR compared with its own merge."""
    target = run.get("target") or {}
    return bool(target.get("head_sha")) and target.get("base_sha") == target.get("head_sha")


def _stray_fix_check(run: dict, by_id: dict, limits: dict) -> bool:
    """A fix check of an abandoned run or of another family's run: it checked a review that was not its own."""
    prior = by_id.get(run.get("fix_check_of"))
    return prior is not None and (_abandoned(prior) or _run_family(prior, limits) != _run_family(run, limits))


def _runs_used(pr_runs: list, limits: dict) -> dict:
    """Runs of one PR for each family. A run that recorded no family counts against the first one.
    A stray fix check does not count: the run it checked was abandoned or used another model."""
    used = {family: 0 for family in limits}
    first = next(iter(limits))
    by_id = {run["id"]: run for run in pr_runs}
    for run in pr_runs:
        if _stray_fix_check(run, by_id, limits) or _empty_run(run):
            continue
        family = _run_family(run, limits)
        used[family if family in used else first] += 1
    return used


def _prior_review(pr_runs: list, family: str, limits: dict):
    """The finished run a new run checks the fixes of: not abandoned, not a stray fix check, and on the same
    family when limits are set. Without one, the new run is a full review."""
    by_id = {run["id"]: run for run in pr_runs}
    for run in reversed(pr_runs):
        if not run.get("finished") or _abandoned(run) or _empty_run(run):
            continue
        if family and (_run_family(run, limits) != family or _stray_fix_check(run, by_id, limits)):
            continue
        return run
    return None


def _budget_line(pr, used: dict, limits: dict) -> str:
    return f"review runs of PR #{pr}: " + ", ".join(f"{f} {used[f]} of {limits[f]}" for f in limits)


LEFT_BEHIND_SECONDS = 3600


def _left_behind(run: dict) -> bool:
    """An open run whose session ended: no process of it alive, and no change to its state for an hour."""
    pids = [run.get("hard_pid")] + [r.get("pid") for r in run.get("records", []) if r.get("state") == "running"]
    if any(pid and _alive(pid) for pid in pids):
        return False
    try:
        idle = time.time() - os.path.getmtime(os.path.join(run["dir"], "state.json"))
    except OSError:
        return True
    return idle > LEFT_BEHIND_SECONDS


def _check_budget(pr, model, pr_runs: list, limits: dict):
    """Refuses a run while another run of the PR is open, or past the PR's limit for the model's family.

    Returns (family, runs used before this one), or ("", None) when the person set no limits."""
    still_open = [run["id"] for run in pr_runs if not run.get("finished") and not _left_behind(run)]
    if still_open:
        raise Refused(f"review {still_open[0]} of PR #{pr} is still open. Finish it with `review next {still_open[0]}`: "
                      "a new commit does not need a new review, and the fix check runs after it finishes. "
                      "A stopped run still counts against the PR's runs.")
    if not limits:
        return "", None
    names = ", ".join(f"{f} {n}" for f, n in limits.items())
    if not model:
        raise Refused(f"name the model you run on: `review start {pr} --model <model>`. Runs per PR on this machine: {names}.")
    family = model_family(model, limits)
    if not family:
        raise Refused(f"no run limit names the model {model!r}; the limits name: {names} "
                      f"({os.path.join(review_home(), RUN_LIMITS_FILE)})")
    used = _runs_used(pr_runs, limits)
    if used[family] >= limits[family]:
        raise Refused(f"PR #{pr} has used its {family} review runs ({used[family]} of {limits[family]}). "
                      "No more runs on this model: check later fixes by running them, and write what is left "
                      "in the PR text or a ticket.")
    return family, used


def _fix_check(listed: list, prior: dict) -> int:
    """Turns a review into a fix check of the prior finished run; returns the number of sub-topics still asked."""
    was = {q["id"] for q in prior["questions"] if q["status"] == "problem"}
    why = (f"fix check after review {prior['id']}: only its blocking problems, the bug pass of the files "
           "that changed since, and the hard checks are asked")
    for q in listed:
        if q["status"] != OPEN or q.get("script") or q["id"] in FIX_CHECK_KEEP or (q["id"] in was and q["blocking"]):
            continue
        q.update(status=NA, why=why)
    return len([q for q in listed if q["status"] == OPEN and not q.get("script")])


def start(cwd: str, target: str, base_ref=None, head_ref=None, background=True, with_=(), from_=None, model=None) -> str:
    repo = Repo(cwd)
    chosen = custom.for_repo(repo.id, with_)  # an unknown --with stops here, before anything is made
    info = _resolve(repo, target, base_ref, head_ref)
    earlier = _earlier(repo, from_, info["pr"])  # a name that is not a review stops here, before anything is made
    for review, run in repo.reviews():
        if not run.get("finished") and (run["target"]["pr"], run["target"]["head_sha"]) == (info["pr"], info["head_sha"]):
            raise Refused(f"review {review.name} of this change is still open: continue it with `review next {review.name}`, "
                          f"or stop it with `review abandon {review.name} --reason \"...\"`")
    model = model or os.environ.get("REVIEW_MODEL") or None
    limits = run_limits()  # a broken limits file stops here, before anything is made
    pr_runs = [run for _, run in repo.reviews() if info["pr"] is not None and run["target"]["pr"] == info["pr"]]
    family, used = _check_budget(info["pr"], model, pr_runs, limits) if info["pr"] is not None else ("", None)
    prior = _prior_review(pr_runs, family, limits)
    all_packs = packs.load_all(MACHINE_DIR)
    qs, notes = custom.apply(questions.load(MACHINE_DIR), chosen)  # a broken core file stops here
    stem = f"{info['pr']}-{info['head_sha'][:8]}" if info["pr"] else f"commit-{info['head_sha'][:8]}"
    name, n = stem, 1
    while True:  # a fresh folder, even when two sessions start the same review at the same moment
        try:
            os.makedirs(os.path.join(repo.dir, name))
            break
        except FileExistsError:
            n += 1
            name = f"{stem}-{n}"
    review = Review(os.path.join(repo.dir, name))
    run_dir = review.dir
    for sub in ("answers", "logs", "scratch"):
        os.makedirs(os.path.join(run_dir, sub), exist_ok=True)
    head_wt = os.path.join(repo.dir, "worktrees", name + "-head")
    base_wt = os.path.join(repo.dir, "worktrees", name + "-base")
    made = []
    try:
        for wt, sha in ((head_wt, info["head_sha"]), (base_wt, info["base_sha"])):
            git(repo.checkout, "worktree", "add", "-q", "--detach", wt, sha, timeout=900)
            made.append(wt)
        names = git(repo.checkout, "diff", "--name-only", info["base_sha"], info["head_sha"]).split()
        active = packs.detect(all_packs, head_wt, names)
        change = facts.Change(repo.checkout, info["base_sha"], info["head_sha"], head_wt, base_wt, info, active)
        found, lists = facts.compute(change)
    except Exception:
        for wt in made:
            git(repo.checkout, "worktree", "remove", "--force", wt, check=False)
        shutil.rmtree(run_dir, ignore_errors=True)
        raise
    commands = packs.commands(active, head_wt)
    listed = []
    for q in qs:
        entry = dict(q, status=OPEN)
        blocking = q.get("blocking", False)
        entry["blocking"] = bool(found["bug_fix"]) if blocking == "bug_fix" else bool(blocking)
        if not any(found.get(f) for f in q["applies"]):
            entry.update(status=NA, why="the change has none of: " + ", ".join(q["applies"]))
        elif q.get("commands") and not any(commands.get(r) for r in q["commands"]):
            entry.update(status=UNCHECKED, why="no " + " or ".join(q["commands"]) + " command was found for this repo")
        listed.append(entry)
    asked_in_fix_check = _fix_check(listed, prior) if prior else None
    # The hard checks: every command the repo has, on both sides. They start now and run while the agent reads.
    records = []
    needed = any(q.get("script") and q["status"] == OPEN for q in listed)  # nothing to settle, nothing to run
    for side in (("head", "base") if needed else ()):
        for role in packs.ROLES:
            if commands.get(role):
                records.append({"id": len(records) + 1, "q": HARD, "role": role, "on": side, "cmd": commands[role],
                                "state": "pending", "log": os.path.join(run_dir, "logs", f"r{len(records) + 1}.log"),
                                "exit": None, "seconds": None, "timed_out": False, "sha256": "", "pid": None})
    pr_text = "\n\n".join([info["title"], info["body"]] + info["commits"])
    atomic_write(os.path.join(run_dir, "pr.txt"), pr_text + "\n")
    atomic_write(os.path.join(run_dir, "facts.json"), json.dumps({"facts": found, "lists": lists}, indent=2) + "\n")
    count_pack = next((p["name"] for p in active if any(c.get("run") == commands.get("test") for c in p["commands"])),
                      next((p["name"] for p in active if p["skipped"]), None))
    run = {
        "version": STATE_VERSION, "id": name, "repo": repo.id, "created": now_iso(), "dir": run_dir, "checkout": repo.checkout,
        "head_wt": head_wt, "base_wt": base_wt, "target": {k: info[k] for k in ("pr", "title", "labels", "head_sha", "base_sha")},
        "packs": [p["name"] for p in active], "count_pack": count_pack, "commands": commands, "facts": found, "lists": lists,
        "questions": listed, "records": records, "checkout_status": _status(repo.checkout), "finished": False, "hard_pid": None,
        "custom": chosen, "notes": notes, "model": model, "model_family": family or None, "fix_check_of": prior["id"] if prior else None,
    }
    if earlier:
        _carry(run, earlier, repo.checkout)
    with review.store.locked():
        review.store.save(run)
    if records and background:
        log = open(os.path.join(run_dir, "hard-checks.log"), "ab")
        child = subprocess.Popen([sys.executable, os.path.join(MACHINE_DIR, "bin", "review"), "_hard", name], cwd=repo.checkout,
                                 stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=_env(run),
                                 start_new_session=True)
        log.close()
        review.update(lambda r: r.update(hard_pid=child.pid))
    asked = [q for q in listed if q["status"] == OPEN]
    out = [f"review {name} started: {('PR #' + str(info['pr'])) if info['pr'] else 'commit'} {info['head_sha'][:12]} against {info['base_sha'][:12]}",
           f"  every command for this review names it: review next {name}, review run {name} ..., review answer {name} ...",
           f"  its files: {run_dir}",
           f"  {len(names)} changed files; language packs: {', '.join(run['packs']) or 'none'}",
           "  hard checks, running now on both sides: " + (", ".join(f"{k}: {v}" for k, v in commands.items()) or "none found"),
           "  custom setups: " + (", ".join(f"{n} ({custom.folder(n)})" for n in chosen) or "none, so the core sub-topics only"),
           f"  {len(asked)} of {len(listed)} sub-topics apply to this change; the rest are not asked, and the report says why"]
    if used is not None:
        used[family] += 1
        out.append(f"  {_budget_line(info['pr'], used, limits)} (this run: {family})")
    if prior:
        out.append(f"  fix check of review {prior['id']}: {asked_in_fix_check} sub-topics asked, only its blocking problems "
                   "and the bug pass of files that changed since; report nothing new outside them")
    out += [f"  note: {n}" for n in notes] + ["", _show(run)]
    return "\n".join(out)


def _status(path: str) -> str:
    return git(path, "status", "--porcelain", "--untracked-files=no", check=False)


# ---------------------------------------------------------------- the hard checks


def _sha(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _log_ok(rec: dict) -> bool:
    return os.path.isfile(rec["log"]) and _sha(rec["log"]) == rec["sha256"]


def _staged_command(cmd: str, scratch: str, staged: str) -> str:
    return cmd.replace(scratch, staged)


def _copy_scratch(scratch: str, staged: str) -> None:
    shutil.copytree(scratch, staged, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))


def _execute(review: Review, run: dict, rec_id: int, timeout: int) -> dict:
    """Runs one recorded command and saves its result. The lock is never held while it runs."""
    rec = next(r for r in run["records"] if r["id"] == rec_id)
    wt = run["head_wt"] if rec["on"] == "head" else run["base_wt"]
    cmd = rec["cmd"]
    runner = _runner()
    if runner:
        scratch = os.path.join(run["dir"], "scratch")
        staged = os.path.join(wt, RUNNER_SCRATCH)
        if scratch in cmd:
            _copy_scratch(scratch, staged)  # the runner copies only the worktree, so the scratch folder goes into it
            cmd = _staged_command(cmd, scratch, staged)
        cmd = shlex.join(str(a) for a in runner["prefix"]) + " " + shlex.quote(cmd)
    code, seconds, timed_out = proc.run(cmd, cwd=wt, timeout=timeout, output_path=rec["log"], env=_env(run))
    digest = _sha(rec["log"])

    def save(current):
        for r in current["records"]:
            if r["id"] == rec_id:
                r.update(state="done", exit=code, seconds=seconds, timed_out=timed_out, sha256=digest, ended=now_iso())
                return dict(r)
    return review.update(save)




def _test_turn():
    """Test suites share the machine (ports, temp files, the keychain), so every review's suites take turns."""
    return file_lock(os.path.join(review_home(), "test-suites.lock"))


_NO_LOCK = contextlib.nullcontext()


def hard_checks(cwd: str, handle: str) -> str:
    """Runs every pending hard check: builds and other quick checks on both sides at once, test suites one at a time.

    A test failure on the PR alone is run once more, by itself, before it counts. Safe to run again after a crash.
    """
    review = Repo(cwd).find(handle)

    def claim(run):
        for r in run["records"]:
            if r["q"] == HARD and (r["state"] == "pending" or (r["state"] == "running" and not _alive(r.get("pid")))):
                r.update(state="pending")
        run["hard_pid"] = os.getpid()
        return json.loads(json.dumps(run))
    run = review.update(claim)

    def side(name):
        for rec in [r for r in run["records"] if r["q"] == HARD and r["on"] == name and r["state"] == "pending"]:
            try:
                # Suites take turns only on this machine; a remote runner gives each its own.
                with (_test_turn() if rec["role"] == "test" and not _runner() else _NO_LOCK):
                    review.update(lambda cur: next(r for r in cur["records"] if r["id"] == rec["id"]).update(
                        state="running", pid=os.getpid(), started=now_iso()))
                    done = _execute(review, run, rec["id"], DEFAULT_TIMEOUT)
                _say(f"r{done['id']} {done['role']} on {SIDES[name]}: exit {done['exit']} after {done['seconds']} s")
            except Exception as err:  # a check that cannot run is recorded as failed, so nothing waits on it forever
                atomic_write(rec["log"], f"the review could not run this check: {err}\n")
                digest = _sha(rec["log"])
                review.update(lambda cur: next(r for r in cur["records"] if r["id"] == rec["id"]).update(
                    state="done", exit=-1, seconds=0, sha256=digest, ended=now_iso()))
                _say(f"r{rec['id']} {rec['role']} on {SIDES[name]} could not run: {err}")
    threads = [threading.Thread(target=side, args=(name,)) for name in ("head", "base")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    def confirm(cur):
        tests = {r["on"]: r for r in _hard(cur) if r["role"] == "test" and not r.get("confirm")}
        head, base = tests.get("head"), tests.get("base")
        if not (head and base and not answers.passed(head) and answers.passed(base)):
            return None
        if any(r.get("confirm") for r in _hard(cur)):
            return None
        n = len(cur["records"]) + 1
        rec = dict(head, id=n, state="running", pid=os.getpid(), started=now_iso(), confirm=True,
                   log=os.path.join(cur["dir"], "logs", f"r{n}.log"), exit=None, seconds=None, sha256="")
        cur["records"].append(rec)
        return json.loads(json.dumps(cur)), n
    again = review.update(confirm)
    if again:  # the PR failed and main passed: run the PR's tests once more, alone, before blaming the PR
        done = _execute(review, again[0], again[1], DEFAULT_TIMEOUT)
        _say(f"r{done['id']} test on the PR, run again alone: exit {done['exit']} after {done['seconds']} s")
    return "hard checks done"


def _hard(run: dict) -> list:
    return [r for r in run["records"] if r["q"] == HARD]


def _wait_hard(review: Review, sides=("head", "base"), roles=None) -> dict:
    """Waits until the hard checks for these sides (and roles) are done, and restarts them if their runner died."""
    said = set()
    while True:
        run = review.read()
        left = [r for r in _hard(run) if r["on"] in sides and (roles is None or r["role"] in roles) and r["state"] != "done"]
        if not left:
            return run
        if not _alive(run.get("hard_pid")):
            _say("the hard-check runner stopped; running the rest here")
            hard_checks(run["checkout"], run["id"])
            continue
        for r in left:
            if r["state"] == "running" and r["id"] not in said:
                said.add(r["id"])
                _say(f"waiting: the script's {r['role']} on {SIDES[r['on']]} is running (r{r['id']})")
        time.sleep(2)


def _answer_script(run: dict) -> list:
    """Answers the questions the hard checks settle. A failure counts against the PR only when main passes."""
    if any(r["state"] != "done" for r in _hard(run)):
        return []
    pack = next((p for p in packs.load_all(MACHINE_DIR) if p["name"] == run.get("count_pack")), None)
    lines = []
    for q in run["questions"]:
        if not (q.get("script") and q["status"] == OPEN):
            continue
        broke, before, notes, used, unclear = [], [], [], [], []
        for role in q.get("commands", []):
            pair = {r["on"]: r for r in _hard(run) if r["role"] == role and not r.get("confirm")}
            if "head" not in pair:
                continue
            head, base = pair["head"], pair.get("base")
            again = next((r for r in _hard(run) if r["role"] == role and r.get("confirm")), None)
            used += [f"r{head['id']}"] + ([f"r{base['id']}"] if base else []) + ([f"r{again['id']}"] if again else [])
            ok = lambda r: bool(r) and answers.passed(r)
            notes.append(f"`{head['cmd']}` exits {head['exit']} on the PR (r{head['id']}, {head['seconds']} s)"
                         + (f" and {base['exit']} on main (r{base['id']})" if base else ""))
            if again:
                notes.append(f"run again alone on the PR, it exits {again['exit']} (r{again['id']})"
                             + ("; the first failure did not repeat, so it is reported as flaky, not as the PR's" if ok(again) else ""))
                if ok(again):
                    head = again
            if not ok(head) and base and ok(base):
                broke.append(role)
            elif not ok(head):
                before.append(role)
            if role == "test" and pack and base:
                count_notes, count_broke, count_unclear = packs.compare_test_counts(pack, read_text(head["log"]), read_text(base["log"]))
                notes += count_notes
                broke += count_broke
                unclear += count_unclear
        # Counts that cannot be compared are not a pass either: the script cannot tell, so it says so.
        verdict = "problem" if broke or unclear else "fine"
        reason = "; ".join(notes) + "." + (f" The PR breaks: {', '.join(broke)}." if broke else "") + \
            (f" Cannot be compared: {', '.join(unclear)}." if unclear else "") + \
            (f" Already failing on main too, so not the PR's: {', '.join(before)}." if before else "")
        answer = {"verdict": verdict, "reason": reason, "runs": used, "by": "script"}
        if broke:
            answer["fix"] = f"Make {', '.join(broke)} pass on the PR as on main; the logs are {', '.join(used)}."
        elif unclear:
            answer["fix"] = f"Run the test command again on both sides with no reused results, and compare; the logs are {', '.join(used)}."
        q.update(status=verdict, answer=answer, answered=now_iso())
        lines.append(f"  {q['id']} {verdict} (answered by the script): {reason}")
    return lines


# ---------------------------------------------------------------- areas


def _group(run: dict) -> list:
    """The agent's open sub-topics in the first area that still has one, in order.

    Sub-topics the script answers from the hard checks are never handed out, so the agent never waits on them.
    """
    first = next((q for q in run["questions"] if q["status"] == OPEN and not q.get("script")), None)
    return [q for q in run["questions"] if first and q["group"] == first["group"] and q["status"] == OPEN and not q.get("script")]


def _script_open(run: dict) -> bool:
    return any(q.get("script") and q["status"] == OPEN for q in run["questions"])


def _lists(run: dict) -> dict:
    return run["lists"]


def _proof_lines(q: dict, run: dict) -> list:
    words = {
        "quote": "quotes: exact words from the PR's title, description, or commit messages",
        "cite": f"cites: file:line on the PR, or base:file:line on main (at least {q.get('min_cites', 1)})",
        "run": f"runs: run ids from `review run {run['id']} {q['id']} --on head|base -- <command>`",
        "search": f"a search: `review run {run['id']} {q['id']} -- rg -n ...` (rg, grep, git grep, find), then its run id in runs",
        "list": "items: a verdict for every list item below, as {\"item\": \"verdict and why\"}",
        "steps": "steps: the exact steps and the result that shows it is done",
        "link": "links: an https:// link to the project or standard",
    }
    want = {"pass": "must pass", "fail": "must fail", "any": "any result", "finished": "any result, but it must finish, not be cut off",
            "pass_unless_base_fails": "must pass, unless it fails on main too"}
    out = [f"  - {words[k]}" for k in q.get("proof", [])]
    if q.get("any_of"):
        out.append("  - at least one of: " + "; ".join(words[k].split(":")[0] for k in q["any_of"]))
    for s, w in q.get("runs", {}).items():
        out.append(f"  - a run on {SIDES[s]} (--on {s}): {w if w not in want else want[w]}")
    if q.get("repeat", 1) > 1:
        out.append(f"  - at least {q['repeat']} runs on the PR")
    if q.get("max_seconds"):
        out.append(f"  - each run is cut off after {q['max_seconds']} s; a run that is cut off shows nothing")
    if q.get("item_ref") == "search":
        out.append("  - each item's verdict names the search run (rN) that looked for code like it")
    if q.get("item_ref") == "any":
        out.append("  - each item names what covers it: a file:line or a run id")
    if q.get("none_ok"):
        out.append("  - if there is nothing to give, set \"none\": true and say so in reason")
    if q.get("agent_na"):
        out.append("  - if it does not fit this change, verdict \"not_applicable\" with a cite that shows why")
    if q.get("mermaid") and run["facts"].get("structural_change"):
        out.append("  - this change moves code between places: the description must hold a before and an after ```mermaid diagram")
    return out


def _show(run: dict, preface=()) -> str:
    if run.get("finished"):
        return f"review {run['id']} is finished: {run.get('verdict')}. Report: {os.path.join(run['dir'], 'report.md')}"
    preface = list(preface) + _answer_script(run)
    group = _group(run)
    if not group and _script_open(run):
        return "\n".join(preface + ["Every sub-topic of yours is answered. The script is still running its hard checks; "
                                     "run `review next`, which waits for them and then writes the verdict."])
    if not group:
        return "\n".join(preface + [finish(run)])
    groups = list(dict.fromkeys(q["group"] for q in run["questions"] if q["status"] not in (NA, UNCHECKED)))
    asked = [q for q in run["questions"] if q["status"] not in (NA, UNCHECKED)]
    lines = list(preface) + [f"Area {groups.index(group[0]['group']) + 1} of {len(groups)}: {group[0]['group']} "
                             f"({len(group)} open sub-topic{'s' if len(group) > 1 else ''}; {len([q for q in asked if q['status'] in ANSWERED])} of {len(asked)} answered so far)", ""]
    for q in group:
        lines += [f"## {q['id']} · {'blocking' if q['blocking'] else 'not blocking'}" + (f" · from {q['source']}" if q.get("source", "core") != "core" else ""),
                  q["ask"]]
        lines += ["A \"fine\" answer needs:"] + _proof_lines(q, run)
        if q.get("enough"):
            lines.append(f"Enough: {q['enough']}")
        lists = _lists(run)
        if q.get("shows"):
            lines += [f"For help, {q['shows'].replace('_', ' ')}:"] + [f"  {x}" for x in lists.get(q["shows"], [])] + \
                (["  (none found)"] if not lists.get(q["shows"]) else [])
        if q.get("list"):
            items = lists.get(q["list"], [])
            saved = _saved_items(q)
            left = [item for item in items if item not in saved]
            if saved:
                lines += [f"{len(saved)} of {len(items)} items saved; the items left:"]
            else:
                lines += [f"The list ({len(items)} items; use each exactly as written, as a key in items):"]
            lines += [f"  {item}" for item in left] or ["  (the script found nothing to list)" if not items else "  (none left)"]
        lines.append("")
    path = os.path.join(run["dir"], "answers", f"area-{groups.index(group[0]['group']) + 1}.json")
    lines += [f"Answer every sub-topic as one JSON object keyed by its id, written to {path}, then run: review answer {run['id']} {path}",
              '  {"' + group[0]["id"] + '": {"verdict": "fine" | "problem", "reason": "...", "fix": "...", "quotes": [], "cites": [], '
              '"runs": [], "reused": [], "links": [], "items": {}}, ...}',
              "A problem needs a reason, the smallest fix, and at least one quote, cite, run, or link that shows what is wrong.",
              "To rely on a run started for an answered sub-topic or by the hard checks, list it in reused.",
              f"Helper scripts go in {os.path.join(run['dir'], 'scratch')}; never edit the PR's or main's worktree."]
    return "\n".join(lines)


def next_question(cwd: str, handle: str) -> str:
    review = Repo(cwd).find(handle)
    run = review.read()
    if not _group(run) and _script_open(run):
        _wait_hard(review)  # nothing left for the agent: wait for the script's own checks, then the verdict
    return review.update(_show)


# ---------------------------------------------------------------- runs


def run_command(cwd: str, handle: str, qid: str, on: str, cmd: str, timeout: int = DEFAULT_TIMEOUT, reason: str = "") -> str:
    """Runs cmd in the PR's or main's worktree for an open sub-topic in the current area, and records it."""
    if not cmd.strip():
        raise Refused("give the command after --, for example: review run <review> 3a --on head -- make test")
    runner = _runner()
    if runner and _names_runner(cmd, runner["prefix"]):
        raise Refused(f"runs already go through the runner ({shlex.join(runner['prefix'])}); give the command without it")
    if on not in ("head", "base"):
        raise Refused("--on must be head (the PR) or base (main)")
    review = Repo(cwd).find(handle)
    if any(r["role"] == "build" for r in _hard(review.read())):
        _wait_hard(review, sides=(on,), roles=("build",))  # the program on that side is built before anything uses it

    def add(run):
        open_ids = [q["id"] for q in _group(run)]
        if qid not in open_ids:
            raise Refused(f"runs belong to an open sub-topic in the current area ({', '.join(open_ids) or 'none'})")
        q = next(q for q in run["questions"] if q["id"] == qid)
        busy = [r for r in run["records"] if r["q"] != HARD and r["state"] == "running" and _alive(r.get("pid"))]
        if busy:  # runs that share the machine slow each other down and can fail for that reason alone
            raise Refused(f"r{busy[0]['id']} is still running; wait for it to finish. Run one command at a time.")
        used = len([r for r in run["records"] if r["q"] == qid])
        cap = q.get("max_runs", MAX_RUNS)
        if used >= cap and len(reason.strip()) < 20:
            raise Refused(f"sub-topic {qid} has used its {cap} runs. {q.get('enough', '')} If you truly need another, "
                          "give --reason \"why\" (at least 20 characters); the report shows it.")
        n = len(run["records"]) + 1
        rec = {"id": n, "q": qid, "on": on, "cmd": cmd, "state": "running", "started": now_iso(),
               "log": os.path.join(run["dir"], "logs", f"r{n}.log"), "exit": None, "seconds": None,
               "timed_out": False, "sha256": "", "pid": os.getpid()}
        if used >= cap:
            rec["reason"] = reason.strip()
        run["records"].append(rec)
        limit = q.get("max_seconds")  # a ceiling only the repo's own setup can raise, never the agent
        return json.loads(json.dumps(run)), n, min(timeout, limit) if limit else timeout
    run, n, timeout = review.update(add)
    _say(f"r{n} started on {SIDES[on]}: {cmd}" + (f" (cut off after {timeout} s, the limit for {qid})"
                                                   if timeout < DEFAULT_TIMEOUT else ""))
    rec = _execute(review, run, n, timeout)
    tail = read_text(rec["log"]).splitlines()[-40:]
    kind = "search" if answers.is_search(cmd) else "run"
    result = "timed out" if rec["timed_out"] else ("passed" if rec["exit"] == 0 else "failed")
    return "\n".join([f"r{n} {result}: exit {rec['exit']} after {rec['seconds']} s ({kind}). Full output: {rec['log']}",
                      "--- last lines ---"] + [line[:300] for line in tail])


# ---------------------------------------------------------------- answers


def answer(cwd: str, handle: str, path: str) -> str:
    try:
        given = json.loads(sys.stdin.read() if path == "-" else read_text(path))
    except (OSError, json.JSONDecodeError) as err:
        raise Refused(f"cannot read the answers as JSON: {err}") from err
    if not isinstance(given, dict) or not given:
        raise Refused("the answers must be a JSON object keyed by sub-topic id, such as {\"4a\": {...}}")
    review = Repo(cwd).find(handle)

    def hand_in(run):
        open_ids = [q["id"] for q in _group(run)]
        pr_text = read_text(os.path.join(run["dir"], "pr.txt"))
        accepted, refused, saved = [], [], []
        for qid, ans in given.items():
            if qid not in open_ids:
                refused.append(f"{qid}: not an open sub-topic of the current area ({', '.join(open_ids) or 'none'})")
                continue
            q = next(q for q in run["questions"] if q["id"] == qid)
            done = [x["id"] for x in run["questions"] if x["status"] in ANSWERED]
            ctx = answers.Context(run["records"], pr_text, run["head_wt"], run["base_wt"], _lists(run), run["facts"],
                                  run["commands"], _log_ok, done)
            ans = _with_saved(q, ans)
            problems = answers.check(q, ans, ctx)
            if problems:
                refused.append(f"{qid}:\n" + "\n".join(f"  - {p}" for p in problems))
            elif ans.get("partial"):
                q["answer"] = {"partial": True, "reason": ans["reason"], "items": ans["items"]}
                saved.append(f"saved {len(ans['items'])} of {len(_lists(run)[q['list']])} items for {qid}")
            else:
                q.update(status=ans["verdict"], answer=ans, answered=now_iso())
                accepted.append(qid)
        text = "".join(f"{line}\n" for line in saved) + \
            (f"accepted: {', '.join(accepted)}\n" if accepted else "") + \
            ("refused:\n" + "\n".join(refused) + "\nFix those and hand them in again; accepted answers stay." if refused else "")
        return text, bool(refused), _show(run) if not refused else ""
    text, refused, nxt = review.update(hand_in)
    if refused:
        raise Refused(text)
    return text + "\n" + nxt


# ---------------------------------------------------------------- report


def _verdict(run: dict) -> tuple:
    changed = [f"r{r['id']}" for r in run["records"] if r["state"] == "done" and not _log_ok(r)]
    failed = [q for q in run["questions"] if q["blocking"] and q["status"] == "problem"]
    unchecked = [q for q in run["questions"] if q["blocking"] and q["status"] == UNCHECKED]
    if changed:
        return "INVALID: run output changed after it ran (" + ", ".join(changed) + ")", changed
    if failed:
        return "DOES NOT DELIVER", changed
    # A sub-topic with no command to run is not the change's fault, but the verdict says what it could not check.
    return "DELIVERS" + (" (not checked: " + ", ".join(q["id"] for q in unchecked) + ")" if unchecked else ""), changed


def _cell(value: str) -> str:
    return (value or "").replace("|", "\\|").replace("\n", " ")


def finish(run: dict) -> str:
    """Writes report.md once every sub-topic has an answer, and returns the verdict."""
    verdict, _ = _verdict(run)
    qs, t = run["questions"], run["target"]
    found = [q for q in qs if q["status"] == "problem"]
    notes = list(run.get("notes", []))
    if _status(run["checkout"]) != run["checkout_status"]:
        notes.append("the repo's own checkout changed during the review; the review never edits it, so check what did")
    for side in ("head_wt", "base_wt"):
        if os.path.isdir(run[side]) and _status(run[side]).strip():
            notes.append(f"tracked files in the {'PR' if side == 'head_wt' else 'main'} worktree were edited during the review")
    notes += [f"r{r['id']} for {r['q']} went past a limit: {r['reason']}" for r in run["records"] if r.get("reason")]
    notes += _drop_worktrees(run)
    label = f"PR #{t['pr']}" if t["pr"] else "commit"
    lines = [f"# Review of {label}: {t['title']}", "", f"**Verdict: {verdict}**", "",
             f"PR {t['head_sha'][:12]} against main {t['base_sha'][:12]}. "
             f"{len([q for q in qs if q['status'] not in (NA, UNCHECKED)])} sub-topics checked, {len(found)} problems. "
             f"Custom setups: {', '.join(run.get('custom') or []) or 'none'}.", ""]
    if found:
        lines += ["## Problems", "", "| Sub-topic | Blocking | Why | Smallest fix | Proof |", "|---|---|---|---|---|"]
        for q in sorted(found, key=lambda q: not q["blocking"]):
            a = q["answer"]
            proof = ", ".join(a.get("cites", []) + a.get("runs", []) + a.get("reused", []) + a.get("links", []))
            lines.append(f"| {q['id']} {_cell(q['ask'].split('. ')[0][:80])} | {'yes' if q['blocking'] else 'no'} | "
                         f"{_cell(a.get('reason', ''))} | {_cell(a.get('fix', ''))} | {_cell(proof)} |")
        lines.append("")
    lines += ["## Every sub-topic", "", "| Area | Sub-topic | Result | Blocking | Reused runs | Reason |", "|---|---|---|---|---|---|"]
    for q in qs:
        a = q.get("answer") or {}
        reason = q.get("why") or a.get("reason", "")
        by = " (script)" if a.get("by") == "script" else ""
        lines.append(f"| {_cell(q['group'])} | {q['id']} {_cell(q['ask'].split('. ')[0][:70])} | {q['status']}{by} | {'yes' if q['blocking'] else 'no'} | "
                     f"{', '.join(a.get('reused', []))} | {_cell(reason[:200])} |")
    lines += ["", "## Runs", "", "| Run | Question | On | Result | Seconds | Command |", "|---|---|---|---|---|---|"]
    for r in run["records"]:
        result = "running" if r["state"] != "done" else ("timed out" if r["timed_out"] else f"exit {r['exit']}")
        who = f"hard checks ({r['role']})" if r["q"] == HARD else r["q"]
        lines.append(f"| r{r['id']} | {who} | {'PR' if r['on'] == 'head' else 'main'} | {result} | {r['seconds']} | `{_cell(r['cmd'][:120])}` |")
    if notes:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in notes]
    path = os.path.join(run["dir"], "report.md")
    atomic_write(path, "\n".join(lines) + "\n")
    run.update(finished=True, verdict=verdict, finished_at=now_iso())
    return f"Every sub-topic is answered. Verdict: {verdict}\nReport: {path}"


# ---------------------------------------------------------------- the rest


def _drop_worktrees(run: dict) -> list:
    """Removes a finished review's worktrees, which are full checkouts with build output. Returns notes on any left."""
    left = []
    for side in ("head_wt", "base_wt"):
        done = _runner().get("done")
        if os.path.isdir(run[side]) and isinstance(done, list) and done:
            # Release the worktree's remote machine first. Best effort: the runner ends idle ones too.
            try:
                subprocess.run([str(a) for a in done], cwd=run[side], env=_env(run), capture_output=True, timeout=120)
            except (OSError, subprocess.SubprocessError):
                pass
        if os.path.isdir(run[side]):
            code, out = run_cmd(["git", "-C", run["checkout"], "worktree", "remove", "--force", run[side]], check=False, timeout=600)
            if code != 0:
                left.append(f"could not remove the worktree {run[side]}: {out.strip()[:200]}")
    return left


def _one_line(run: dict) -> str:
    done = len([q for q in run["questions"] if q["status"] in ANSWERED])
    asked = len([q for q in run["questions"] if q["status"] not in (NA, UNCHECKED)])
    group = _group(run)
    where = f"now at area {group[0]['group']} ({', '.join(q['id'] for q in group)})" if group else run.get("verdict") or "the hard checks are finishing"
    return f"review {run['id']}: {done} of {asked} sub-topics answered; {where}"


def status(cwd: str, handle: str = "") -> str:
    """One review in detail, or every review of this repo: the open ones, then the last few finished."""
    repo = Repo(cwd)
    if handle:
        run = repo.find(handle).read()
        lines = [_one_line(run)]
        hard = _hard(run)
        if hard:
            lines.append(f"  hard checks: {len([r for r in hard if r['state'] == 'done'])} of {len(hard)} done")
        for r in run["records"]:
            if r["state"] == "running":
                lines.append(f"  r{r['id']} ({r['q']}) " + ("is running: " if _alive(r.get("pid")) else "stopped without finishing: ") + r["cmd"])
        lines.append(f"  files: {run['dir']}")
        return "\n".join(lines)
    found = [run for _, run in repo.reviews()]
    if not found:
        return f"no reviews of {repo.id} yet. Start one with `review start <pr number or commit>`."
    still_open = [run for run in found if not run.get("finished")]
    lines = [f"reviews of {repo.id}, in {repo.dir}:"] + ([f"  {_one_line(run)}" for run in still_open] or ["  none open"])
    finished = [run for run in found if run.get("finished")][-5:]
    if finished:
        lines += ["finished:"] + [f"  review {run['id']}: {run.get('verdict')}" for run in finished]
    return "\n".join(lines)


def abandon(cwd: str, handle: str, reason: str) -> str:
    if len((reason or "").strip()) < 10:
        raise Refused(f"give a reason of at least 10 characters: review abandon {handle} --reason \"...\"")
    review = Repo(cwd).find(handle)

    def stop(run):
        run.update(finished=True, verdict="ABANDONED: " + reason.strip(), finished_at=now_iso())
        return _drop_worktrees(run)
    left = review.update(stop)
    return f"review {review.name} abandoned and its worktrees removed; its notes stay in {review.dir}." + \
        "".join(f"\n  {note}" for note in left)


def doctor(cwd: str) -> tuple:
    lines, ok = [], True

    def line(good, text):
        nonlocal ok
        ok = ok and good
        lines.append(("ok    " if good else "FAIL  ") + text)

    line(sys.version_info >= (3, 11), f"python {sys.version.split()[0]} (3.11 or newer reads the question file)")
    line(bool(shutil.which("git")), "git is installed")
    lines.append(("ok    " if shutil.which("gh") else "note  ") + "gh is installed (needed to review a PR by number)")
    try:
        repo = Repo(cwd)
    except ReviewError as err:
        line(False, str(err))
        return "\n".join(lines), ok
    line(True, f"repo {repo.id} at {repo.checkout}")
    try:
        qs = questions.load(MACHINE_DIR)
        line(True, f"{len(qs)} sub-topics in {len(dict.fromkeys(q['group'] for q in qs))} areas load")
    except (ReviewError, ValueError) as err:
        line(False, f"questions: {err}")
    try:
        chosen = custom.for_repo(repo.id)
        lines.append(f"note  custom setups for this repo: {', '.join(chosen) or 'none, so the core sub-topics only'}")
        for name in chosen:
            for problem in custom.check(name, MACHINE_DIR):
                line(False, f"custom-to-{name}: {problem}")
    except ReviewError as err:
        line(False, str(err))
    active = packs.detect(packs.load_all(MACHINE_DIR), repo.checkout, [])
    cmds = packs.commands(active, repo.checkout)
    lines.append(f"note  language packs: {', '.join(p['name'] for p in active) or 'none'}; commands: "
                 + (", ".join(f"{k}: {v}" for k, v in cmds.items()) or "none found"))
    try:
        os.makedirs(repo.dir, exist_ok=True)
        line(os.access(repo.dir, os.W_OK), f"reviews go to {repo.dir}")
    except OSError as err:
        line(False, f"cannot make {repo.dir}: {err}")
    return "\n".join(lines), ok
