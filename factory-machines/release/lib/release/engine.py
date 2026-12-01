"""The release stages: start, changelog check, approve, refresh, cut, merge, watch, verify, follow-up tasks.

One release is one folder, ~/.release/<owner>__<repo>/v<version>/, holding state.json, the PR evidence, and the
changelog the agent writes. Every stage checks what the one before it left, and only then moves on.
"""

from __future__ import annotations

import calendar
import fnmatch
import hashlib
import json
import os
import re
import shlex
import subprocess
import time

from . import base, changelog, setup
from .base import OK, GATE, WAIT, ReleaseError, atomic_write, git, have, locked, read_text, release_home, \
    repo_id, run, top_level

STAGES = ("changelog", "cut", "merge", "watch", "verify", "followups", "done")
LINE = "─" * 60
NOTE_MAX, NOTES_MAX = 160, 2


def _note_problems(notes) -> list:
    problems = []
    if len(notes) > NOTES_MAX:
        problems.append(f"give at most {NOTES_MAX} notes; the entry itself says the rest")
    for note in notes:
        text = note.strip()
        if len(text) > NOTE_MAX:
            problems.append(f"a note is {len(text)} characters; keep each to one sentence of {NOTE_MAX}")
        elif re.search(r"[.!?]\s+\S", text):
            problems.append(f"\"{text[:40]}...\" is more than one sentence; a note is one sentence")
    return problems
MERGE_PR = re.compile(r"^Merge pull request #(\d+) from ")
WAITING = ("waiting", "queued", "pending", "requested")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Release:
    def __init__(self, folder: str, state: dict, conf: dict):
        self.folder, self.state, self.conf = folder, state, conf

    @classmethod
    def load(cls, folder: str, conf=None):
        path = os.path.join(folder, "state.json")
        if not os.path.isfile(path):
            raise ReleaseError(f"no release in {folder}")
        with open(path, encoding="utf-8") as handle:
            state = json.load(handle)
        return cls(folder, state, conf if conf is not None else setup.load(state.get("setup")))

    def save(self):
        atomic_write(os.path.join(self.folder, "state.json"), json.dumps(self.state, indent=2, sort_keys=True) + "\n")

    def path(self, *parts) -> str:
        return os.path.join(self.folder, *parts)

    @property
    def tag(self) -> str:
        return self.conf["tag_prefix"] + self.state["version"]

    def done(self, key: str) -> bool:
        return any(a["key"] == key for a in self.state.setdefault("actions", []))

    def record(self, key: str, what: str):
        self.state.setdefault("actions", []).append({"key": key, "what": what, "at": _now()})


def _gh_json(*args):
    out = run(["gh", *args])
    return json.loads(out) if out.strip() else None


def _repo_folder(repo: str) -> str:
    return os.path.join(release_home(), repo.replace("/", "__"))


def open_release(cwd: str, version=None) -> Release:
    checkout = top_level(cwd)
    repo = repo_id(checkout) or f"local/{os.path.basename(checkout)}"
    root = _repo_folder(repo)
    if version:
        return Release.load(os.path.join(root, "v" + version.lstrip("v")))
    open_ = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        if os.path.isfile(os.path.join(root, name, "state.json")):
            rel = Release.load(os.path.join(root, name))
            if rel.state["stage"] != "done":
                open_.append(rel)
    if not open_:
        raise ReleaseError(f"no release in progress for {repo}; run `release start`")
    if len(open_) > 1:
        raise ReleaseError(f"several releases are in progress for {repo} ({', '.join(r.state['version'] for r in open_)}); "
                           "pass --version")
    return open_[0]


# ---------------------------------------------------------------- start and the PR list


def _list_prs(checkout: str, previous: str, until_sha: str) -> list:
    out = git(checkout, "log", "--first-parent", "--merges", "--format=%H%x1f%s%x1f%b%x1e", f"{previous}..{until_sha}")
    prs = []
    for record in out.split("\x1e"):
        parts = record.strip("\n").split("\x1f")
        if len(parts) < 3:
            continue
        match = MERGE_PR.match(parts[1])
        if match:
            body = next((line.strip() for line in parts[2].splitlines() if line.strip()), "")
            prs.append({"number": int(match.group(1)), "title": body or parts[1], "merge": parts[0]})
    return list(reversed(prs))


def _record_evidence(rel: Release, relpath: str, text: str):
    """Writes an evidence file and records its hash; only recorded, unedited files count as evidence."""
    atomic_write(rel.path("evidence", relpath), text)
    rel.state.setdefault("evidence", {})[relpath] = hashlib.sha256(text.encode()).hexdigest()


def _write_evidence(rel: Release, prs: list) -> str:
    """Appends each PR's title and description to evidence/prs.md; returns a note when descriptions couldn't be fetched."""
    path = rel.path("evidence", "prs.md")
    text = read_text(path) if os.path.isfile(path) else "# Merged pull requests\n\n"
    fetched = have("gh")
    for pr in prs:
        body = ""
        if fetched:
            try:
                data = _gh_json("pr", "view", str(pr["number"]), "--repo", rel.state["repo"], "--json", "number,title,body")
                pr["title"], body = data.get("title") or pr["title"], data.get("body") or ""
            except (ReleaseError, ValueError):
                fetched = False
        text += f"## PR {pr['number']}: {pr['title']}\n\n{body.strip()}\n\n"
    _record_evidence(rel, "prs.md", text)
    return "" if fetched else ("PR descriptions weren't fetched (no working gh); only titles are in evidence/prs.md. "
                               "Record what the PRs say with `release measure prs -- <command that prints them>`.")


def _latest_tag(checkout: str, until: str, prefix: str) -> str:
    try:
        return git(checkout, "describe", "--tags", "--abbrev=0", "--match", f"{prefix}[0-9]*", until).strip()
    except ReleaseError as err:
        raise ReleaseError(f"no {prefix}<version> tag before {until}; pass --since <tag>") from err


def _next_patch(version: str) -> str:
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)$", version)
    if not match:
        raise ReleaseError(f"can't work out the next version after {version!r}; pass the version")
    return f"{match.group(1)}.{match.group(2)}.{int(match.group(3)) + 1}"


def start(cwd: str, version=None, since=None, until="origin/main", setup_name=None):
    checkout = top_level(cwd)
    repo = repo_id(checkout) or f"local/{os.path.basename(checkout)}"
    name = setup.choose(repo, setup_name)
    conf = setup.load(name)
    prefix = conf["tag_prefix"]
    try:
        git(checkout, "fetch", "-q", "--tags", "origin")
    except ReleaseError:
        pass  # offline: the local refs are what we have
    previous = since or _latest_tag(checkout, until, prefix)
    version = version.lstrip("v") if version else _next_patch(previous[len(prefix):])
    tag = prefix + version
    if git(checkout, "tag", "--list", tag).strip():
        raise ReleaseError(f"tag {tag} already exists; this version is released. Pass the next version.")
    folder = os.path.join(_repo_folder(repo), "v" + version)
    if os.path.isfile(os.path.join(folder, "state.json")):
        raise ReleaseError(f"release {version} is already started; run `release status`")
    until_sha = git(checkout, "rev-parse", until).strip()
    prs = _list_prs(checkout, previous, until_sha)
    with locked(folder):
        rel = Release(folder, {"version": version, "previous": previous, "repo": repo, "checkout": checkout,
                               "setup": name, "until_sha": until_sha, "stage": "changelog", "prs": prs,
                               "actions": [], "tasks": {}, "started_at": _now()}, conf)
        os.makedirs(rel.path("evidence"), exist_ok=True)
        note = _write_evidence(rel, prs)
        rel.save()
    lines = [f"release {version}: {len(prs)} merged PRs since {previous}, setup {name or 'none (defaults)'}.",
             f"  folder: {folder}"]
    if note:
        lines.append("  " + note)
    lines += ["Next: read evidence/prs.md, then write changelog.md and coverage.json in that folder, and run "
              "`release changelog check`."]
    return folder, "\n".join(lines)


# ---------------------------------------------------------------- the changelog, approval, late PRs


def _entry_hash(rel: Release) -> str:
    entry = read_text(rel.path("changelog.md")) if os.path.isfile(rel.path("changelog.md")) else ""
    cover = read_text(rel.path("coverage.json")) if os.path.isfile(rel.path("coverage.json")) else ""
    return hashlib.sha256((entry + "\0" + cover).encode()).hexdigest()


def _evidence(rel: Release):
    """The text every number must come from, and a problem for each recorded file edited since."""
    texts, problems = [], []
    for relpath, digest in sorted(rel.state.get("evidence", {}).items()):
        path = rel.path("evidence", relpath)
        text = read_text(path) if os.path.isfile(path) else ""
        if hashlib.sha256(text.encode()).hexdigest() != digest:
            problems.append(f"evidence/{relpath} changed after release recorded it; record it again with `release measure`")
            continue
        texts.append(text)
    return "\n".join(texts + [p["title"] for p in rel.state["prs"]]), problems


LABEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def measure(cwd: str, label: str, command: list, version=None) -> str:
    """Runs a command, saves its output as evidence, and records it. Numbers in the changelog come from here or the PRs."""
    rel = open_release(cwd, version)
    if not LABEL.match(label or ""):
        raise ReleaseError(f"{label!r} is not a label: use lowercase letters, digits, and '-', such as binary-size")
    if not command:
        raise ReleaseError("give the command after --, such as `release measure binary-size -- stat -f %z zig-out/bin/app`")
    try:
        proc = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              errors="replace", timeout=3600)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise ReleaseError(f"couldn't run {' '.join(command)}: {err}") from err
    output = proc.stdout[-200_000:]
    text = f"command: {shlex.join(command)}\nfolder: {cwd}\nexit: {proc.returncode}\nat: {_now()}\n\n{output}"
    with locked(rel.folder):
        _record_evidence(rel, f"measured/{label}.txt", text)
        rel.save()
    tail = output.strip().splitlines()[-5:]
    return (f"recorded evidence/measured/{label}.txt (exit {proc.returncode}):\n" + "\n".join("  " + line for line in tail))


def check_changelog(cwd: str, version=None, notes=()):
    rel = open_release(cwd, version)
    if rel.state["stage"] not in ("changelog", "cut"):
        raise ReleaseError(f"the changelog is fixed once the release PR is open (stage: {rel.state['stage']})")
    if not os.path.isfile(rel.path("changelog.md")):
        raise ReleaseError(f"write {rel.path('changelog.md')} and {rel.path('coverage.json')} first")
    entry = read_text(rel.path("changelog.md"))
    try:
        coverage = json.loads(read_text(rel.path("coverage.json"))) if os.path.isfile(rel.path("coverage.json")) else {}
    except ValueError as err:
        raise ReleaseError(f"coverage.json is not valid JSON: {err}") from err
    evidence, problems = _evidence(rel)
    problems += _note_problems(notes)
    problems += changelog.check(entry, rel.state["version"], rel.conf, evidence, rel.state["prs"], coverage)
    with locked(rel.folder):
        if problems:
            rel.state["checked"] = None
            rel.save()
            return GATE, "REFUSED: fix these, then run `release changelog check` again:\n" + \
                "\n".join(f"  - {p}" for p in problems)
        digest = _entry_hash(rel)
        if rel.state.get("approved") and rel.state["approved"]["hash"] != digest:
            rel.state["approved"], rel.state["stage"] = None, "changelog"
        rel.state["checked"] = digest
        rel.save()
    titles = {str(p["number"]): p["title"] for p in rel.state["prs"]}
    left_out = [f"- PR {k}, {titles.get(str(k), '')[:70]}: {str(v)[3:].lstrip(':').strip()}"
                for k, v in coverage.items() if str(v).startswith("out")]
    reply = entry.strip("\n")
    if left_out:
        reply += f"\n\nLeft out ({len(left_out)} of {len(rel.state['prs'])} PRs):\n" + "\n".join(left_out)
    if notes:
        reply += "\n\n" + "\n".join(f"Note: {n.strip()}" for n in notes)
    return WAIT, ("CHANGELOG READY. Reply to the person with exactly what is between the two lines, and nothing else. "
                  "Then wait.\n" + LINE + "\n" + reply + "\n" + LINE + "\n"
                  "Only when their own message approves it, run `release approve --quote \"<their words>\"`.")


def approve(cwd: str, quote: str, version=None) -> str:
    rel = open_release(cwd, version)
    if rel.state["stage"] not in ("changelog", "cut"):
        raise ReleaseError(f"nothing to approve at stage {rel.state['stage']}")
    if not rel.state.get("checked") or rel.state["checked"] != _entry_hash(rel):
        raise ReleaseError("the changelog changed since its last passing check (or never passed one); run "
                           "`release changelog check` and show the person the result")
    if len((quote or "").strip()) < 2:
        raise ReleaseError("pass the person's approval in their words: --quote \"...\"")
    with locked(rel.folder):
        rel.state["approved"] = {"hash": rel.state["checked"], "quote": quote.strip(), "at": _now()}
        rel.state["stage"] = "cut"
        rel.save()
    return f"approved: \"{quote.strip()}\". Next: `release cut`."


def _new_prs(rel: Release):
    checkout = rel.state["checkout"]
    git(checkout, "fetch", "-q", "origin")
    head = git(checkout, "rev-parse", f"origin/{rel.conf['base']}").strip()
    known = {p["number"] for p in rel.state["prs"]}
    return head, [p for p in _list_prs(checkout, rel.state["previous"], head) if p["number"] not in known]


def refresh(cwd: str, version=None) -> str:
    rel = open_release(cwd, version)
    if rel.state.get("pr"):
        raise ReleaseError("the release PR is already open; PRs merged now go in the next release")
    head, new = _new_prs(rel)
    if not new:
        return f"no new PRs since the changelog; {rel.state['version']} still covers {len(rel.state['prs'])} PRs."
    with locked(rel.folder):
        note = _write_evidence(rel, new)
        rel.state["prs"] += new
        rel.state.update(until_sha=head, approved=None, checked=None, stage="changelog")
        rel.save()
    listed = "\n".join(f"  - PR {p['number']}: {p['title']}" for p in new)
    return (f"{len(new)} new PRs merged since the changelog:\n{listed}\n" + (f"{note}\n" if note else "") +
            "Add them to changelog.md and coverage.json, run `release changelog check`, and get approval again.")


# ---------------------------------------------------------------- the cut and the merge


def _worktree_root(rel: Release) -> str:
    root = rel.conf["worktree_root"]
    if root:
        return os.path.normpath(os.path.join(rel.state["checkout"], os.path.expanduser(root)))
    return os.path.join(release_home(), "worktrees")


def cut(cwd: str, version=None, dry_run=False) -> str:
    rel = open_release(cwd, version)
    conf, state, checkout = rel.conf, rel.state, rel.state["checkout"]
    if state["stage"] != "cut" or not state.get("approved"):
        raise ReleaseError("the person hasn't approved this changelog; run `release changelog check`, show it, and "
                           "`release approve --quote ...`")
    if state["approved"]["hash"] != _entry_hash(rel):
        raise ReleaseError("the changelog changed after the person approved it; check it and get approval again")
    missing = [k for k in ("version_file", "version_pattern", "changelog_file") if not conf[k]]
    if missing:
        raise ReleaseError(f"the setup must set {', '.join(missing)} before a cut")
    for key, want in conf["identity"].items():
        have_ = git(checkout, "config", f"user.{key}").strip()
        if have_ != want:
            raise ReleaseError(f"git user.{key} is {have_!r} in {checkout}; the setup requires {want!r}. Fix the git "
                               "config, then cut again.")
    head, new = _new_prs(rel)
    if new:
        raise ReleaseError(f"{len(new)} PRs merged since the changelog ({', '.join(str(p['number']) for p in new)}); "
                           "run `release refresh`, add them, and get approval again")
    branch = conf["branch"].format(version=state["version"])
    if git(checkout, "branch", "--list", branch).strip() or git(checkout, "ls-remote", "--heads", "origin", branch).strip():
        raise ReleaseError(f"branch {branch} already exists; ask the person before replacing it")
    path = os.path.join(_worktree_root(rel), f"{branch}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}")
    git(checkout, "worktree", "add", "-q", "-b", branch, path, head)
    version_path = os.path.join(path, conf["version_file"])
    changelog_path = os.path.join(path, conf["changelog_file"])
    atomic_write(version_path, changelog.bump(read_text(version_path), conf["version_pattern"], state["version"]))
    atomic_write(changelog_path, changelog.insert(read_text(changelog_path), read_text(rel.path("changelog.md")),
                                                  conf["markers"]))
    for command in conf["checks"]:
        run(["sh", "-c", command], cwd=path, timeout=3600)
    title = conf["title"].format(version=state["version"])
    git(path, "add", conf["version_file"], conf["changelog_file"])
    git(path, "commit", "-q", *(["-S"] if conf["sign"] else []), "-m", title)
    commit = git(path, "rev-parse", "HEAD").strip()
    with locked(rel.folder):
        state.update(worktree=path, branch=branch, commit=commit)
        rel.save()
    if dry_run:
        return f"dry run: committed {commit[:9]} \"{title}\" in {path}; nothing pushed, no PR opened."
    git(path, "push", "-q", "-u", "origin", branch)
    args = ["pr", "create", "--repo", state["repo"], "--base", conf["base"], "--head", branch, "--title", title]
    for label in conf["labels"]:
        args += ["--label", label]
    args += ["--body", conf["body"].format(version=state["version"]) or title]
    url = run(["gh", *args]).strip().splitlines()[-1]
    match = re.search(r"/pull/(\d+)", url)
    if not match:
        raise ReleaseError(f"gh pr create didn't return a PR link: {url[:200]}")
    with locked(rel.folder):
        state["pr"] = {"number": int(match.group(1)), "url": url, "head": commit}
        state["stage"] = "merge"
        rel.save()
    return f"opened {url} from {branch} at {commit[:9]}. Next: `release merge`."


def merge(cwd: str, version=None, dry_run=False) -> str:
    rel = open_release(cwd, version)
    state = rel.state
    if state["stage"] != "merge" or not state.get("pr"):
        raise ReleaseError(f"there is no release PR to merge (stage: {state['stage']})")
    number, repo = str(state["pr"]["number"]), state["repo"]
    view = _gh_json("pr", "view", number, "--repo", repo, "--json", "headRefOid,state")
    if view.get("state") != "OPEN":
        raise ReleaseError(f"PR {number} is {view.get('state')}, not open")
    if view.get("headRefOid") != state["pr"]["head"]:
        raise ReleaseError(f"PR {number}'s head moved to {str(view.get('headRefOid'))[:9]} since the cut; ask the person")
    if dry_run:
        return f"dry run: would merge PR {number} at {state['pr']['head'][:9]}."
    run(["gh", "pr", "merge", number, "--repo", repo, f"--{rel.conf['merge']}", "--match-head-commit", state["pr"]["head"]])
    merged = _gh_json("pr", "view", number, "--repo", repo, "--json", "mergeCommit")
    with locked(rel.folder):
        state["merge_sha"] = (merged.get("mergeCommit") or {}).get("oid", "")
        state["stage"] = "watch"
        rel.save()
    return (f"merged PR {number} as {state['merge_sha'][:9]}. Next: ask the person once whether to watch the "
            "release CI; then run `release watch` until it says to verify.")


# ---------------------------------------------------------------- watching the release CI


def _latest(runs):
    return max(runs, key=lambda r: r.get("createdAt", "")) if runs else None


FOLLOW_WINDOW = 600  # seconds after a release run completes in which the workflow_run run it starts appears


def _seconds(stamp: str):
    try:
        return calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return None


def _mine(all_runs, merge_sha, completions):
    """The runs of one workflow that belong to the release: its own runs on the merge commit, and the run a
    workflow_run trigger started when a release run completed. That run's head is whatever main was by then, so it
    is matched by when it was made, not by its head. A skipped or cancelled one is not the run that publishes."""
    own = [r for r in all_runs if r.get("event") != "workflow_run" and r.get("headSha") == merge_sha]
    ends = [s for s in map(_seconds, completions) if s is not None]
    started = [r for r in all_runs if r.get("event") == "workflow_run" and r.get("conclusion") not in ("skipped", "cancelled")
               and _seconds(r.get("createdAt", "")) is not None
               and any(0 <= _seconds(r["createdAt"]) - end <= FOLLOW_WINDOW for end in ends)]
    return own + ([min(started, key=lambda r: r["createdAt"])] if started else [])


def watch_release(rel: Release, observe=False):
    """One pass over the release CI: take the allowed actions once each, and report what waits for the person."""
    conf, state, repo = rel.conf, rel.state, rel.state["repo"]
    if state["stage"] != "watch":
        raise ReleaseError(f"nothing to watch at stage {state['stage']}")
    merge_sha, pr_head = state.get("merge_sha", ""), (state.get("pr") or {}).get("head", "")
    did, waiting, failures, lines = [], [], [], []

    def act(key, what, args, once=True):
        if once and rel.done(key):
            return
        if observe:
            did.append("would " + what)
            return
        run(["gh", *args])
        rel.record(key, what)
        did.append(what)

    expected = conf["expect_runs"] or conf["workflows"]
    runs = {}
    for workflow in conf["workflows"]:
        runs[workflow] = _gh_json("run", "list", "--workflow", workflow, "--repo", repo, "--json",
                                  "databaseId,headSha,status,conclusion,createdAt,updatedAt,url,event,attempt",
                                  "--limit", "30") or []
    completions = [r.get("updatedAt", "") for w in expected for r in runs.get(w, [])
                   if r.get("event") != "workflow_run" and r.get("headSha") == merge_sha and r.get("status") == "completed"]
    release_runs = {w: _mine(all_runs, merge_sha, completions) for w, all_runs in runs.items()}
    for workflow, all_runs in runs.items():
        mine = release_runs[workflow]
        if workflow in conf["cancel_superseded"]:
            for r in all_runs:
                if pr_head and r.get("headSha") == pr_head and r.get("status") != "completed":
                    act(f"cancel:{r['databaseId']}", f"cancel superseded {workflow} run {r['databaseId']}",
                        ["run", "cancel", str(r["databaseId"]), "--repo", repo])
        if workflow in conf["cancel_older_waiting"] and mine:
            first = min(r.get("createdAt", "") for r in mine)
            for r in all_runs:
                if r.get("headSha") != merge_sha and r.get("status") in WAITING and r.get("createdAt", "") < first:
                    act(f"cancel:{r['databaseId']}", f"cancel older waiting {workflow} run {r['databaseId']}",
                        ["run", "cancel", str(r["databaseId"]), "--repo", repo])
        for r in mine:
            rid = str(r["databaseId"])
            if r.get("status") == "waiting":
                for item in _gh_json("api", f"repos/{repo}/actions/runs/{rid}/pending_deployments") or []:
                    env = item.get("environment") or {}
                    name, env_id = env.get("name", ""), str(env.get("id", ""))
                    if name in conf["approve"] and name not in conf["final"]:  # each job and attempt waits anew
                        attempt = r.get("attempt") or 1
                        act(f"approve:{rid}:{env_id}:{attempt}", f"approve {name} for run {rid} (attempt {attempt})",
                            ["api", "-X", "POST", f"repos/{repo}/actions/runs/{rid}/pending_deployments",
                             "-F", f"environment_ids[]={env_id}", "-f", "state=approved",
                             "-f", "comment=Approved by the release script, as the setup allows"], once=False)
                    elif name in conf["final"]:
                        waiting.append(f"{name} on {workflow}: the person approves this one ({r.get('url', '')})")
                    else:
                        waiting.append(f"{name} on {workflow}: not in the setup's approve or final list; ask the person")
            elif r.get("status") == "completed" and r.get("conclusion") not in ("success", "skipped"):
                jobs = (_gh_json("run", "view", rid, "--repo", repo, "--json", "jobs") or {}).get("jobs", [])
                failed = [j.get("name", "") for j in jobs if j.get("conclusion") == "failure"]
                allowed = failed and all(any(fnmatch.fnmatch(n, p) for p in conf["rerun_once"]) for n in failed)
                if allowed and not rel.done(f"rerun:{rid}"):
                    act(f"rerun:{rid}", f"rerun the failed jobs of {workflow} run {rid} ({', '.join(failed)})",
                        ["run", "rerun", rid, "--repo", repo, "--failed"])
                elif r is _latest(mine):
                    failures.append(f"{workflow} run {rid} failed: {', '.join(failed) or r.get('conclusion')} "
                                    f"({r.get('url', '')})")
        latest = _latest(mine)
        if latest or workflow in expected:  # a workflow that only runs before the merge isn't news after it
            lines.append(f"  {workflow}: " + (f"{latest['status']} {latest.get('conclusion') or ''} "
                                              f"{latest.get('url', '')}".rstrip() if latest else "not started for the merge yet"))
    finished = all((lambda r: r and r.get("status") == "completed" and r.get("conclusion") == "success")
                   (_latest(release_runs.get(w, []))) for w in expected)
    with locked(rel.folder):
        if finished and not failures and not waiting and not observe:
            state["stage"] = "verify"
        rel.save()
    out = ["release CI for " + merge_sha[:9] + ":"] + lines
    out += [f"done: {d}" for d in did]
    out += [f"WAITING FOR THE PERSON: {w}" for w in waiting]
    out += [f"FAILED: {f}" for f in failures]
    if failures:
        out.append("Tell the person what failed; don't rerun it unless they say so.")
        return GATE, "\n".join(out)
    if waiting:
        out.append("Tell the person which gates are theirs, then run `release watch` again after they approve.")
        return WAIT, "\n".join(out)
    out.append("release CI finished: run `release verify`." if state["stage"] == "verify" else
               "still running: wait a few minutes and run `release watch` again.")
    return OK, "\n".join(out)


def watch(cwd: str, version=None, observe=False):
    return watch_release(open_release(cwd, version), observe)


# ---------------------------------------------------------------- verify and follow-up tasks


def verify_release(rel: Release):
    conf, state, repo = rel.conf, rel.state, rel.state["repo"]
    if state["stage"] != "verify":
        raise ReleaseError(f"nothing to verify at stage {state['stage']}")
    problems = []
    try:
        _gh_json("api", f"repos/{repo}/git/ref/tags/{rel.tag}")
    except (ReleaseError, ValueError):
        problems.append(f"tag {rel.tag} is not on GitHub")
    if conf["release_assets_min"]:
        try:
            assets = (_gh_json("release", "view", rel.tag, "--repo", repo, "--json", "assets") or {}).get("assets", [])
            if len(assets) < conf["release_assets_min"]:
                problems.append(f"the GitHub release has {len(assets)} files; expected {conf['release_assets_min']}")
        except (ReleaseError, ValueError):
            problems.append(f"there is no GitHub release for {rel.tag}")
    if conf["verify_url"]:
        want = conf["verify_expect"].format(version=state["version"])
        try:
            got = base.http_get(conf["verify_url"]).strip()
            if want not in got:
                problems.append(f"{conf['verify_url']} says {got[:60]!r}; expected {want!r}")
        except Exception as err:  # noqa: BLE001 - any network failure is a refusal to report
            problems.append(f"couldn't read {conf['verify_url']}: {err}")
    if conf["npm_package"]:
        try:
            data = json.loads(base.http_get(f"https://registry.npmjs.org/{conf['npm_package']}"))
            if state["version"] not in data.get("versions", {}):
                problems.append(f"npm has no {conf['npm_package']}@{state['version']}")
            latest = data.get("dist-tags", {}).get("latest")
            if latest != state["version"]:
                problems.append(f"npm's latest tag for {conf['npm_package']} is {latest}, not {state['version']}")
        except Exception as err:  # noqa: BLE001
            problems.append(f"couldn't read npm for {conf['npm_package']}: {err}")
    if problems:
        return GATE, "NOT PUBLIC YET:\n" + "\n".join(f"  - {p}" for p in problems)
    with locked(rel.folder):
        state["stage"] = "followups" if conf["tasks"] else "done"
        state["verified_at"] = _now()
        rel.save()
    return OK, f"{rel.tag} is public: tag, release files, download, and npm agree." + \
        (" Next: `release tasks`." if conf["tasks"] else " The release is done.")


def verify(cwd: str, version=None):
    return verify_release(open_release(cwd, version))


def _allowed(rel: Release, when: str) -> str:
    stage = STAGES.index(rel.state["stage"])
    if when == "after-approve" and not rel.state.get("approved") and stage < STAGES.index("merge"):
        return "only after the person approves the changelog"
    if when == "during-ci" and stage < STAGES.index("watch"):
        return "only once the release PR is merged"
    if when == "after-public" and stage < STAGES.index("followups"):
        return "only once `release verify` says the release is public"
    return ""


def task_done(rel: Release, task_id: str, pr=None, evidence=None) -> str:
    task = next((t for t in rel.conf["tasks"] if t["id"] == task_id), None)
    if task is None:
        raise ReleaseError(f"the setup has no task {task_id!r}; see `release tasks`")
    why = _allowed(rel, task["when"])
    if why:
        raise ReleaseError(f"{task['title']} can be marked done {why}")
    if task["kind"] == "pr":
        if not pr:
            raise ReleaseError(f"{task['title']} is a pull request: pass --pr <link>")
        merged = (_gh_json("pr", "view", pr, "--json", "state") or {}).get("state")
        if merged != "MERGED":
            raise ReleaseError(f"{pr} is {merged}; {task['title']} is done once it merges")
        proof = pr
    else:
        if len((evidence or "").strip()) < 12:
            raise ReleaseError(f"say what was done for {task['title']}, with a link if there is one: --evidence \"...\"")
        proof = evidence.strip()
    with locked(rel.folder):
        rel.state.setdefault("tasks", {})[task_id] = {"done": True, "proof": proof, "at": _now()}
        if rel.state["stage"] == "followups" and all(rel.state["tasks"].get(t["id"], {}).get("done")
                                                     for t in rel.conf["tasks"]):
            rel.state["stage"] = "done"
        rel.save()
    return f"{task['title']}: done ({proof[:80]})." + (" Every task is done; the release is finished."
                                                        if rel.state["stage"] == "done" else "")


def tasks(rel: Release) -> str:
    if not rel.conf["tasks"]:
        return "the setup has no follow-up tasks."
    lines = []
    for task in rel.conf["tasks"]:
        record = rel.state.get("tasks", {}).get(task["id"])
        why = _allowed(rel, task["when"])
        status = "done" if record else (f"not yet: {why}" if why else "to do now")
        lines.append(f"  {task['id']}: {task['title']} ({task['kind']}, {task['when']}) - {status}")
    return "follow-up tasks (how to do each is in the setup's tasks.md):\n" + "\n".join(lines)


def status(rel: Release) -> str:
    s = rel.state
    lines = [f"release {s['version']} of {s['repo']} (since {s['previous']}), stage: {s['stage']}",
             f"  PRs: {len(s['prs'])}; setup: {s.get('setup') or 'none'}; folder: {rel.folder}"]
    if s.get("approved"):
        lines.append(f"  approved: \"{s['approved']['quote']}\" at {s['approved']['at']}")
    if s.get("pr"):
        lines.append(f"  release PR: {s['pr']['url']}")
    if s.get("merge_sha"):
        lines.append(f"  merged as {s['merge_sha'][:9]}")
    lines += [f"  {a['at']} {a['what']}" for a in s.get("actions", [])]
    return "\n".join(lines)
