"""A profiling run, from the request to the report. Every step is a command with a gate; the agent never edits the
run's state, samples, or report."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import sys
import time

from .base import (OK, GATE, WAIT, ProfileError, atomic_write, have, locked, profiling_home, read_text, repo_id,
                   run, top_level)
from . import capture, catalog, plan, questions, setup, stats

LINE = "─" * 60
STATUSES = ("NOT_RUN", "PARTIAL", "HARNESS_LIMITED", "BLOCKED")
TOOLS = ["hyperfine", "sample", "spindump", "xctrace", "fs_usage", "leaks", "heap", "vmmap", "footprint", "perf",
         "strace", "bpftrace", "heaptrack", "valgrind", "py-spy", "ab"]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _sha(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _os_name() -> str:
    return "darwin" if sys.platform == "darwin" else "linux" if sys.platform.startswith("linux") else sys.platform


class Run:
    def __init__(self, folder: str, state: dict):
        self.folder, self.state = folder, state

    def path(self, *parts: str) -> str:
        return os.path.join(self.folder, *parts)

    def save(self) -> None:
        atomic_write(self.path("state.json"), json.dumps(self.state, indent=2, sort_keys=True) + "\n")

    @property
    def conf(self) -> dict:
        return self.state["conf"]

    @classmethod
    def load(cls, folder: str) -> "Run":
        return cls(folder, json.loads(read_text(os.path.join(folder, "state.json"))))


def _root(repo: str) -> str:
    return os.path.join(profiling_home(), repo.replace("/", "__"))


def _environment(checkout) -> dict:
    env = {"os": platform.platform(), "machine": platform.machine(), "cores": os.cpu_count(),
           "python": sys.version.split()[0], "load": list(os.getloadavg()) if hasattr(os, "getloadavg") else [],
           "tools": {t: ("present" if have(t) else "absent") for t in TOOLS}, "at": _now()}
    if sys.platform == "darwin":
        env["cpu"] = run(["sysctl", "-n", "machdep.cpu.brand_string"]).stdout.strip()
        env["memory_gb"] = round(int(run(["sysctl", "-n", "hw.memsize"]).stdout.strip() or 0) / 2**30, 1)
        sip = run(["csrutil", "status"]).stdout.strip() if have("csrutil") else ""
        env["sip"] = "enabled" if "enabled" in sip else "disabled" if "disabled" in sip else "unknown"
    elif os.path.exists("/proc/cpuinfo"):
        names = re.findall(r"model name\s*:\s*(.+)", read_text("/proc/cpuinfo"))
        env["cpu"] = names[0].strip() if names else "unknown"
    if checkout:
        head = run(["git", "rev-parse", "HEAD"], cwd=checkout)
        env["commit"] = head.stdout.strip() if head.returncode == 0 else ""
        env["uncommitted_files"] = len(run(["git", "status", "--short"], cwd=checkout).stdout.splitlines())
    return env


def _slug(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())[:4]
    return "-".join(words) or "run"


def start(cwd: str, request: str, with_setup=None) -> str:
    if len(request.strip()) < 3:
        raise ProfileError("give the request in the person's words, such as \"profile the startup, p50 p90 p95\"")
    checkout = top_level(cwd)
    repo = repo_id(checkout)
    name, conf = setup.choose(repo, with_setup)
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{_slug(request)}"
    folder = os.path.join(_root(repo), run_id)
    if os.path.exists(folder):
        raise ProfileError(f"{folder} already exists; wait a second and start again")
    state = {"id": run_id, "repo": repo, "checkout": checkout, "cwd": cwd, "request": request.strip(),
             "created": _now(), "setup": name, "conf": conf, "env": _environment(checkout), "os": _os_name(),
             "stage": "questions", "round": 0, "answers": {}, "plan": None, "items": [], "confirmed": None,
             "machine": None, "probes": [], "qualify": None, "captures": {}, "notrun": {}, "deeper": {},
             "analysis": None}
    with locked(folder):
        Run(folder, state).save()
    os.makedirs(os.path.join(folder, "answers"), exist_ok=True)  # where the questionnaire's answers go
    env = state["env"]
    return (f"run {run_id} for {repo}{', setup ' + name if name else ', no setup (defaults)'}.\n"
            f"  machine: {env.get('cpu', env['machine'])}, {env['cores']} cores, {env['os']}\n"
            f"  folder: {folder}\n"
            f"Next: `profile next {run_id}`, and answer the questionnaire from the request and the repo.")


def open_run(cwd: str, run_id=None) -> Run:
    root = _root(repo_id(top_level(cwd)))
    if run_id:
        folder = os.path.join(root, run_id)
        if not os.path.isfile(os.path.join(folder, "state.json")):
            raise ProfileError(f"no run {run_id} here; `profile status` lists this repo's runs")
        return Run.load(folder)
    open_runs = [e for e in sorted(os.listdir(root)) if os.path.isfile(os.path.join(root, e, "state.json"))
                 and Run.load(os.path.join(root, e)).state["stage"] != "done"] if os.path.isdir(root) else []
    if len(open_runs) != 1:
        raise ProfileError("name the run: " + (", ".join(open_runs) if open_runs else "no open runs; `profile start`"))
    return Run.load(os.path.join(root, open_runs[0]))


def _item(rel: Run, item_id: str) -> dict:
    for item in rel.state["items"]:
        if item["id"] == item_id:
            return item
    raise ProfileError(f"{item_id} isn't in this run's plan: {', '.join(i['id'] for i in rel.state['items'])}")


def next_step(cwd: str, run_id=None):
    rel = open_run(cwd, run_id)
    st = rel.state
    if st["stage"] == "questions":
        rnd = questions.ROUNDS[st["round"]]
        lines = [f"Round {st['round'] + 1} of {len(questions.ROUNDS)}: {rnd['name']}. Answer each from the request "
                 f"(\"{st['request']}\") and the repo; ask nothing yet."]
        for q in rnd["questions"]:
            choices = f" One of: {', '.join(q['choices'])}." if "choices" in q else ""
            lines.append(f"- {q['id']} ({q['type']}): {q['ask']}{choices} {q['help']}")
        path = rel.path("answers", f"round-{st['round'] + 1}.json")
        lines.append(f'Write {{"<id>": {{"value": ..., "source": ...}}}} to {path}; source is user: "<their words>", '
                     f"repo: <file>, measured: <what you ran>, or unknown. Then `profile answer {st['id']} {path}`.")
        return OK, "\n".join(lines)
    if st["stage"] == "plan":
        return OK, f"The questionnaire is done. Run `profile plan {st['id']}`."
    if st["stage"] == "capture":
        return OK, _capture_todo(rel)
    return OK, f"Run {st['id']} is {st['stage']}. `profile status {st['id']}`."


def answer(cwd: str, run_id, path: str) -> str:
    rel = open_run(cwd, run_id)
    if rel.state["stage"] != "questions":
        raise ProfileError(f"the questionnaire is finished; the run is at {rel.state['stage']}")
    try:
        data = json.loads(read_text(path))
    except json.JSONDecodeError as err:
        raise ProfileError(f"{path} is not valid JSON: {err}") from err
    problems = questions.check(rel.state["round"], data)
    if problems:
        raise ProfileError("fix and hand in again:\n" + "\n".join(f"  - {p}" for p in problems))
    with locked(rel.folder):
        rel.state["answers"].update(data)
        rel.state["round"] += 1
        if rel.state["round"] >= len(questions.ROUNDS):
            rel.state["stage"] = "plan"
        rel.save()
    return next_step(cwd, rel.state["id"])[1]


def make_plan(cwd: str, run_id=None):
    rel = open_run(cwd, run_id)
    if rel.state["stage"] != "plan":
        raise ProfileError("finish the questionnaire first" if rel.state["stage"] == "questions"
                           else "the plan is already confirmed")
    built = plan.build(rel.state["request"], rel.state["answers"], rel.state["os"], rel.conf["min_runs"])
    trigger = questions.value(rel.state["answers"], "trigger", rel.state["request"])
    with locked(rel.folder):
        rel.state["plan"] = built
        rel.save()
    return WAIT, ("PLAN READY. Ask the person exactly what is between the lines (with your ask tool, if you have "
                  "one: do them all, stick with what was asked, or pick some), and wait.\n" + LINE + "\n"
                  + plan.message(built, trigger) + "\n" + LINE + "\n"
                  f"Then: `profile confirm {rel.state['id']} --take all|asked|<extra,extra> --quote \"<their words>\"`.")


def confirm(cwd: str, run_id, take: str, quote: str) -> str:
    rel = open_run(cwd, run_id)
    if rel.state["stage"] != "plan" or not rel.state["plan"]:
        raise ProfileError("run `profile plan` and show it to the person first")
    if len((quote or "").strip()) < 2:
        raise ProfileError("record the person's answer word for word with --quote")
    try:
        items = plan.lock(rel.state["plan"], take)
    except ValueError as err:
        raise ProfileError(str(err)) from err
    ids = [e["id"] for e in rel.state["plan"]["extras"]]
    chosen = ids if take == "all" else [] if take == "asked" else [i for i in ids if i in take.split(",")]
    with locked(rel.folder):
        rel.state.update(items=items, stage="capture",
                         confirmed={"take": take, "extras": chosen, "quote": quote.strip(), "at": _now()})
        rel.save()
    return "Locked:\n" + _capture_todo(rel)


def _capture_todo(rel: Run) -> str:
    lines = []
    for item in rel.state["items"]:
        kind = catalog.KINDS[item["kind"]]
        done = rel.state["captures"].get(item["id"]) or rel.state["notrun"].get(item["id"])
        mark = "done" if done else "todo"
        how = {"timed": f"profile capture {rel.state['id']} {item['id']} -- <command>  ({item.get('runs')} runs"
                        + (", --label cold|warm" if item["kind"] == "cold_warm" else "")
                        + (", --label <size>, at three sizes" if item["id"] == "scale" else "") + ")",
               "compared": f"profile capture {rel.state['id']} {item['id']} --base \"<cmd>\" --head \"<cmd>\"  "
                           f"({item.get('runs')} runs each, interleaved)",
               "load": f"profile capture {rel.state['id']} {item['id']} --url <url> --rate <per second> --seconds <s>  "
                       f"(at least {item.get('runs')} requests)",
               "series": f"profile capture {rel.state['id']} {item['id']} --pid <pid> --seconds <s>  "
                         "(while the workload runs)",
               "tool": f"profile capture {rel.state['id']} {item['id']} --pid <pid> --seconds <s>",
               "record": f"profile record {rel.state['id']} {item['id']} --file <artifact> | --samples <file> "
                         "--how \"<command that made it>\""}[kind["capture"]]
        lines.append(f"- [{mark}] {item['id']} ({kind['name']}, level {kind['level']}): {how}")
    if not rel.state["qualify"] and any(catalog.KINDS[i["kind"]]["capture"] in ("timed", "compared")
                                        for i in rel.state["items"]):
        lines.insert(0, f"First: `profile qualify {rel.state['id']} -- <a no-op command>` to measure the harness.")
    lines.append(f"Can't capture one? `profile notrun {rel.state['id']} <item> --status NOT_RUN|PARTIAL|"
                 "HARNESS_LIMITED|BLOCKED --reason \"...\"`. When all are done: `profile analyze`, then `profile report`.")
    return "\n".join(lines)


def _noise_gate(rel: Run):
    """Probes the machine; returns (busy, probe), or raises the WAIT text when it's noisy and the person hasn't
    chosen to continue."""
    got = capture.probe()
    rel.state["probes"].append({"variation": got["variation"], "load": got["load"], "at": _now()})
    noisy = got["variation"] > rel.conf["noise_max"]
    if noisy and not rel.state["machine"]:
        raise Wait(
            f"MACHINE BUSY: a fixed workload varied {got['variation']:.1%} between runs (limit "
            f"{rel.conf['noise_max']:.0%}), load {', '.join(f'{x:.1f}' for x in got['load'])}. Ask the person:\n"
            f"  1. wait for the machine to quiet down, then capture again;\n"
            f"  2. run on a quieter machine, VM, or sandbox, with the same build and workload, if one is available;\n"
            f"  3. continue here anyway: `profile machine {rel.state['id']} --continue --quote \"<their words>\"`; "
            f"the results are marked BUSY and can't back a claim of a gain.")
    return noisy, got


class Wait(Exception):
    """Stop and hand the decision to the person."""


def _level_gate(rel: Run, item: dict) -> None:
    level = catalog.KINDS[item["kind"]]["level"]
    need = catalog.permission(level, rel.state["os"])
    if not need or questions.value(rel.state["answers"], "may_sudo", False) is True:
        return
    if str(level) in rel.state["deeper"]:
        return
    raise Wait(f"GOING DEEPER: {item['id']} is level {level} ({catalog.LEVELS[level]}), which here needs: {need}. Ask the "
               f"person, then `profile deeper {rel.state['id']} {level} --why \"<why this level>\" --quote \"<their "
               f"words>\"`.")


def deeper(cwd: str, run_id, level: int, why: str, quote: str) -> str:
    rel = open_run(cwd, run_id)
    if level not in catalog.LEVELS:
        raise ProfileError(f"levels are 1 to {max(catalog.LEVELS)}")
    if len((why or "").strip()) < 12:
        raise ProfileError("say why this level is needed: what the level above couldn't explain")
    if len((quote or "").strip()) < 2:
        raise ProfileError("record the person's OK word for word with --quote")
    with locked(rel.folder):
        rel.state["deeper"][str(level)] = {"why": why.strip(), "quote": quote.strip(), "at": _now()}
        rel.save()
    return f"level {level} ({catalog.LEVELS[level]}) allowed for run {rel.state['id']}."


def machine(cwd: str, run_id, quote: str) -> str:
    rel = open_run(cwd, run_id)
    if len((quote or "").strip()) < 2:
        raise ProfileError("record the person's choice word for word with --quote")
    with locked(rel.folder):
        rel.state["machine"] = {"decision": "continue", "quote": quote.strip(), "at": _now()}
        rel.save()
    return "continuing on this machine; timing results will be marked BUSY when the probe is noisy."


def probe_now(cwd: str, run_id=None):
    rel = open_run(cwd, run_id)
    with locked(rel.folder):
        try:
            noisy, got = _noise_gate(rel)
        except Wait as wait:
            rel.save()
            return WAIT, str(wait)
        rel.save()
    return OK, f"noise {got['variation']:.1%} (limit {rel.conf['noise_max']:.0%}){': BUSY, continuing as the person chose' if noisy else ': quiet enough'}."


def _env(pairs) -> dict:
    """The environment for timed runs: this one, plus each KEY=VALUE given with --env."""
    env = dict(os.environ)
    for pair in pairs or []:
        key, sep, value = pair.partition("=")
        if not sep or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
            raise ProfileError(f"--env takes KEY=VALUE, got {pair!r}")
        env[key] = value
    return env


def _clocks() -> tuple:
    """Wall clock and run clock. The run clock stops while the machine sleeps; the wall clock doesn't."""
    return time.time(), time.monotonic()


def _slept(before: tuple, after: tuple) -> float:
    """Seconds the machine was asleep (or the clock jumped) between two _clocks() readings; 0 when neither."""
    wall, run = after[0] - before[0], after[1] - before[1]
    gap = wall - run
    return gap if abs(gap) > 2.0 + 0.01 * max(run, 0.0) else 0.0


def qualify(cwd: str, run_id, cmd: str, env_pairs=None) -> str:
    rel = open_run(cwd, run_id)
    if rel.state["stage"] != "capture":
        raise ProfileError("confirm the plan with the person first")
    if not cmd.strip():
        raise ProfileError("give a no-op command that goes through the same harness, such as `true`")
    samples = capture.timed(cmd, cwd, runs=20, warmups=2, env=_env(env_pairs))
    path = rel.path("samples", "qualify.jsonl")
    capture.write_jsonl(path, samples)
    values = [s["ms"] for s in samples]
    with locked(rel.folder):
        rel.state["qualify"] = {"cmd": cmd, "env": list(env_pairs or []), "direct": capture.argv_for(cmd) is not None,
                                "median_ms": stats.percentile(values, 0.5), "p95_ms": stats.percentile(values, 0.95),
                                "file": path, "sha256": _sha(path), "at": _now()}
        rel.save()
    return f"harness overhead: median {rel.state['qualify']['median_ms']:.2f} ms over 20 runs of `{cmd}`."


def capture_item(cwd: str, run_id, item_id: str, cmd: str = "", label: str = "", prep: str = "", base: str = "",
                 head: str = "", url: str = "", rate: float = 0.0, seconds: float = 0.0, pid: int = 0,
                 every: float = 1.0, env_pairs=None):
    rel = open_run(cwd, run_id)
    if rel.state["stage"] != "capture":
        raise ProfileError("confirm the plan with the person first")
    item = _item(rel, item_id)
    kind = catalog.KINDS[item["kind"]]
    began = _clocks()
    try:
        _level_gate(rel, item)
        entry = {"at": _now()}
        if kind["capture"] in ("timed", "compared"):
            if not rel.state["qualify"]:
                raise ProfileError(f"measure the harness first: `profile qualify {rel.state['id']} -- <no-op command>`")
            busy, got = _noise_gate(rel)
            entry.update(busy=busy, noise=got["variation"])
        if kind["capture"] == "timed":
            if not cmd:
                raise ProfileError("give the command after --")
            if item["kind"] == "cold_warm" and label not in ("cold", "warm"):
                raise ProfileError("cold_warm needs --label cold or --label warm (and --prep to reset caches for cold)")
            if item["id"] == "scale" and not label:
                raise ProfileError("scale needs --label <size>, such as --label 1000-sessions, once per size")
            label = label or "main"
            samples = capture.timed(cmd, cwd, item["runs"], 0 if label == "cold" else rel.conf["warmups"], prep,
                                    env=_env(env_pairs))
            name = f"{item_id}-{re.sub(r'[^a-z0-9-]+', '-', label.lower())}"
            entry.update(cmd=cmd, label=label, prep=prep, env=list(env_pairs or []), direct=capture.argv_for(cmd) is not None)
        elif kind["capture"] == "compared":
            if not base or not head:
                raise ProfileError("before_after needs --base \"<cmd>\" and --head \"<cmd>\", built the same way")
            samples = capture.compared(base, head, cwd, item["runs"], rel.conf["warmups"], env=_env(env_pairs))
            name = item_id
            entry.update(base=base, head=head, env=list(env_pairs or []))
        elif kind["capture"] == "load":
            if rate * seconds < item["runs"]:
                raise ProfileError(f"{rate:g}/s for {seconds:g} s sends {int(rate * seconds)} requests; this plan needs at "
                                   f"least {item['runs']}: raise --rate or --seconds")
            busy, got = _noise_gate(rel)
            samples = capture.load(url, rate, seconds)
            name = item_id
            entry.update(url=url, rate=rate, seconds=seconds, busy=busy, noise=got["variation"])
        elif kind["capture"] == "series":
            samples = capture.series(pid, seconds or 60, every)
            name = item_id
            entry.update(pid=pid, seconds=seconds, every=every)
        elif kind["capture"] == "tool":
            out = rel.path("artifacts", f"{item_id}.txt")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            entry.update(how=capture.tool(item["kind"], pid, int(seconds or 30), out), file=out, sha256=_sha(out))
            samples = None
        else:
            raise ProfileError(f"{item_id} is captured with `profile record`: run the tool yourself and hand in its output")
    except Wait as wait:
        with locked(rel.folder):
            fresh = Run.load(rel.folder)
            fresh.state["probes"] = rel.state["probes"]
            fresh.save()
        return WAIT, str(wait)
    slept = _slept(began, _clocks())
    if slept:
        return GATE, (f"REFUSED: the machine slept or its clock jumped during this capture (the wall clock moved "
                      f"{slept:+.0f} s against the run clock), so its timings are invalid. Nothing was saved. Keep the "
                      f"machine awake for the whole capture (macOS: `caffeinate -is <command>`; Linux: "
                      f"`systemd-inhibit <command>`) and capture {item_id} again.")
    if samples is not None:
        path = rel.path("samples", f"{name}.jsonl")
        capture.write_jsonl(path, samples)
        entry.update(file=path, sha256=_sha(path), n=len(samples))
    with locked(rel.folder):
        fresh = Run.load(rel.folder)
        fresh.state["probes"] = rel.state["probes"]
        fresh.state["captures"].setdefault(item_id, []).append(entry)
        fresh.state["analysis"] = None
        fresh.save()
    return OK, f"captured {item_id}" + (f": {entry.get('n')} samples" if samples is not None else "") + \
        (" (BUSY machine)" if entry.get("busy") else "") + f" -> {entry['file']}"


def record(cwd: str, run_id, item_id: str, how: str, file: str = "", samples: str = "", label: str = "main"):
    rel = open_run(cwd, run_id)
    if rel.state["stage"] != "capture":
        raise ProfileError("confirm the plan with the person first")
    item = _item(rel, item_id)
    if len((how or "").strip()) < 8:
        raise ProfileError("say exactly how it was made with --how \"<the command>\"")
    if bool(file) == bool(samples):
        raise ProfileError("give either --file <artifact> or --samples <file with one number in ms per line>")
    kind = catalog.KINDS[item["kind"]]
    if samples and kind["capture"] in ("timed", "compared", "load"):
        raise ProfileError(f"the script times {item_id} itself, after the noise check: use `profile capture "
                           f"{rel.state['id']} {item_id}`")
    entry = {"at": _now(), "how": how.strip(), "label": label}
    try:
        _level_gate(rel, item)
        if samples:  # timing from a harness the script can't drive still gets the noise check
            busy, got = _noise_gate(rel)
            entry.update(busy=busy, noise=got["variation"])
    except Wait as wait:
        with locked(rel.folder):
            fresh = Run.load(rel.folder)
            fresh.state["probes"] = rel.state["probes"]
            fresh.save()
        return WAIT, str(wait)
    if file:
        if not os.path.isfile(file):
            raise ProfileError(f"{file} doesn't exist")
        dest = rel.path("artifacts", f"{item_id}-{os.path.basename(file)}")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(file, dest)
        entry.update(file=dest, sha256=_sha(dest))
    else:
        values = []
        for n, line in enumerate(read_text(samples).splitlines(), 1):
            if line.strip():
                try:
                    values.append(float(line.strip()))
                except ValueError as err:
                    raise ProfileError(f"{samples}:{n} is not a number: {line.strip()[:40]!r}") from err
        if not values:
            raise ProfileError(f"{samples} has no samples")
        dest = rel.path("samples", f"{item_id}-{re.sub(r'[^a-z0-9-]+', '-', label.lower())}.jsonl")
        capture.write_jsonl(dest, [{"i": i, "ms": v} for i, v in enumerate(values)])
        entry.update(file=dest, sha256=_sha(dest), n=len(values), source=samples)
    with locked(rel.folder):
        fresh = Run.load(rel.folder)
        fresh.state["probes"] = rel.state["probes"]
        fresh.state["captures"].setdefault(item_id, []).append(entry)
        fresh.state["analysis"] = None
        fresh.save()
    return OK, f"recorded {item_id} -> {entry['file']}"


def notrun(cwd: str, run_id, item_id: str, status: str, reason: str) -> str:
    rel = open_run(cwd, run_id)
    _item(rel, item_id)
    if status not in STATUSES:
        raise ProfileError(f"status is one of {', '.join(STATUSES)}")
    if len((reason or "").strip()) < 12:
        raise ProfileError("give the reason: what was missing or what got in the way")
    with locked(rel.folder):
        rel.state["notrun"][item_id] = {"status": status, "reason": reason.strip(), "at": _now()}
        rel.state["analysis"] = None
        rel.save()
    return f"{item_id}: {status}."


def _timing(values: list, item: dict) -> dict:
    out = {"n": len(values), "median": stats.percentile(values, 0.5), "min": min(values), "max": max(values),
           "percentiles": {}}
    for q in item.get("percentiles", []):
        ci = stats.interval(values, q)
        out["percentiles"][f"p{q * 100:g}"] = {"value": stats.percentile(values, q), "interval": list(ci) if ci else None,
                                               "needs": stats.min_samples(q)}
    return out


def analyze(cwd: str, run_id=None) -> str:
    rel = open_run(cwd, run_id)
    st = rel.state
    missing = [i["id"] for i in st["items"] if i["id"] not in st["captures"] and i["id"] not in st["notrun"]]
    if missing:
        raise ProfileError(f"not captured yet: {', '.join(missing)}. Capture each, or mark it with `profile notrun`.")
    harness = st["qualify"]["median_ms"] if st["qualify"] else None
    results = {}
    for item in st["items"]:
        kind = catalog.KINDS[item["kind"]]
        entries = st["captures"].get(item["id"], [])
        res = {"kind": item["kind"], "flags": [], "parts": []}
        for entry in entries:
            if "n" not in entry:
                if entry.get("busy"):
                    res["flags"].append("BUSY")
                res["parts"].append({"artifact": entry["file"], "sha256": entry["sha256"], "how": entry.get("how", "")})
                continue
            flags = ["BUSY"] if entry.get("busy") else []  # this capture's own flags, shown on its own line
            rows = capture.read_jsonl(entry["file"])
            failed = sum(1 for r in rows if r.get("exit", 0) not in (0, None) or r.get("status") not in (None, 200)
                         and "status" in r)
            if kind["capture"] == "compared":
                base = [r["ms"] for r in rows if r["side"] == "base"]
                head = [r["ms"] for r in rows if r["side"] == "head"]
                part = {"label": "before_after", "base": _timing(base, item), "head": _timing(head, item),
                        "difference": stats.median_difference(base, head), "failed": failed}
            elif kind["capture"] == "series":
                ts = [r["t"] / 60 for r in rows]
                part = {"label": "series", "n": len(rows), "failed": 0,
                        "growth_per_minute": {k: stats.growth(ts, [r[k] for r in rows]) for k in ("rss_kb", "threads", "files")
                                              if all(k in r for r in rows)},
                        "start": rows[0], "end": rows[-1], "peak_rss_kb": max(r["rss_kb"] for r in rows)}
            else:
                values = [r["ms"] for r in rows]
                part = dict(_timing(values, item), label=entry.get("label", "main"), failed=failed)
                late = capture.client_lag(rows) if kind["capture"] == "load" else None
                if late:
                    part["client_lag"] = {"p95_ms": late[0], "service_median_ms": late[1]}
                    flags.append("CLIENT_LIMITED")
                if kind["capture"] == "timed" and harness is not None and part["median"] > 0 and harness / part["median"] > 0.5:
                    flags.append("HARNESS_LIMITED")
            if failed:
                flags.append(f"{failed} failed runs kept in the data")
            part["flags"] = flags
            res["flags"] += flags
            res["parts"].append(part)
        if item["id"] in st["notrun"]:
            res["flags"].append(st["notrun"][item["id"]]["status"])
        res["flags"] = sorted(set(res["flags"]))
        results[item["id"]] = res
    with locked(rel.folder):
        st["analysis"] = {"at": _now(), "results": results}
        rel.save()
    return f"analyzed {len(results)} items. Next: `profile report {st['id']}`."


def _fmt_ms(v) -> str:
    return f"{v:.3f} ms" if v < 10 else f"{v:.1f} ms"


def report(cwd: str, run_id=None) -> str:
    rel = open_run(cwd, run_id)
    st = rel.state
    if not st["analysis"]:  # every capture, record, and notrun clears it, so it's never stale
        raise ProfileError(f"run `profile analyze {st['id']}` first; captures changed since the last analysis")
    env = st["env"]
    p = st["plan"]
    lines = [f"# Profile: {st['request']}", "",
             f"Run `{st['id']}` on {st['repo']}" + (f" at {env['commit'][:12]}" if env.get("commit") else "")
             + (f", setup `{st['setup']}`" if st["setup"] else "") + f". Started {st['created']}.", "",
             "## Plan", "",
             "- Asked: " + ", ".join(i["id"] for i in p["asked"]) + ".",
             "- Extras taken: " + (", ".join(st["confirmed"]["extras"]) or "none") + ".",
             "- Extras declined: " + (", ".join(e["id"] for e in p["extras"] if e["id"] not in st["confirmed"]["extras"])
                                     or "none") + ".",
             f"- The person: \"{st['confirmed']['quote']}\"", "",
             "## Machine", "",
             f"- {env.get('cpu', env['machine'])}, {env['cores']} cores" + (f", {env['memory_gb']} GB" if env.get("memory_gb") else "")
             + f"; {env['os']}; Python {env['python']}" + (f"; SIP {env['sip']}" if env.get("sip") else "") + ".",
             f"- Load at start: {', '.join(f'{x:.1f}' for x in env['load'])}.",
             "- Noise probes: " + (", ".join(f"{pr['variation']:.1%}" for pr in st["probes"]) or "none")
             + f" (limit {st['conf']['noise_max']:.0%})."]
    if st["machine"]:
        lines.append(f"- Ran on a busy machine by the person's choice: \"{st['machine']['quote']}\". Results marked BUSY "
                     "can't back a claim of a gain.")
    if st["qualify"]:
        lines.append(f"- Harness: `{st['qualify']['cmd']}` takes a median {_fmt_ms(st['qualify']['median_ms'])}.")
    for level, d in sorted(st["deeper"].items()):
        lines.append(f"- Level {level} ({catalog.LEVELS[int(level)]}) allowed: \"{d['quote']}\"; why: {d['why']}.")
    lines += ["", "## Results", ""]
    for item in st["items"]:
        res = st["analysis"]["results"][item["id"]]
        status = ", ".join(res["flags"]) or "DONE"
        timed = [p for p in res["parts"] if "flags" in p]
        if len(timed) > 1 and any(sorted(p["flags"]) != sorted(timed[0]["flags"]) for p in timed):
            status += " (only where marked below)"
        lines.append(f"### {item['id']} ({catalog.KINDS[item['kind']]['name']}): {status}")
        lines.append("")
        if item["id"] in st["notrun"]:
            lines.append(f"Not captured: {st['notrun'][item['id']]['reason']}")
        for part in res["parts"]:
            lines += _report_part(part, item)
        lines.append("")
    lines += ["## Raw data", ""]
    for item_id, entries in st["captures"].items():
        for entry in entries:
            lines.append(f"- {item_id}: `{entry['file']}` (sha256 {entry['sha256'][:12]})"
                         + (f", made with `{entry['how']}`" if entry.get("how") else "")
                         + (f", command `{entry['cmd']}`" if entry.get("cmd") else ""))
    out = rel.path("report.md")
    atomic_write(out, "\n".join(lines) + "\n")
    with locked(rel.folder):
        st["stage"] = "done"
        rel.save()
    return f"report: {out}"


def _marks(part: dict) -> str:
    """This part's own flags, such as " (BUSY)", for its line in the report."""
    return f" ({', '.join(part['flags'])})" if part.get("flags") else ""


def _report_part(part: dict, item: dict) -> list:
    if "artifact" in part:
        return [f"- Artifact: `{part['artifact']}`, made with `{part['how']}`."]
    if part.get("label") == "series":
        g = part["growth_per_minute"]
        return [f"- {part['n']} samples; peak RSS {part['peak_rss_kb']} KB; growth per minute: "
                + ", ".join(f"{k} {v['slope']:+.1f} (r² {v['r2']:.2f})" for k, v in g.items()) + "."]
    if part.get("label") == "before_after":
        d = part["difference"]
        return ([f"- Base median {_fmt_ms(d['base_median'])}, head median {_fmt_ms(d['head_median'])}: {d['verdict']} "
                 f"({d['relative']:+.1%}; 95% interval of the difference {d['interval'][0]:+.3f} to "
                 f"{d['interval'][1]:+.3f} ms){_marks(part)}."]
                + _pct_table("base", part["base"]) + _pct_table("head", part["head"]))
    rows = _pct_table(part.get("label", "main"), part, item.get("max"), _marks(part))
    if part.get("client_lag"):
        late = part["client_lag"]
        rows.append(f"  - CLIENT_LIMITED: the load client sent requests late (p95 {_fmt_ms(late['p95_ms'])} after their "
                    f"scheduled time; the server's own median was {_fmt_ms(late['service_median_ms'])}), so this "
                    f"latency includes the client's delay. Lower the rate, or use a dedicated load tool.")
    return rows


def _pct_table(label: str, t: dict, show_max: bool = True, marks: str = "") -> list:
    rows = [f"- `{label}`{marks}: {t['n']} samples, median {_fmt_ms(t['median'])}" + (f", max {_fmt_ms(t['max'])}" if show_max else "")
            + "."]
    for name, v in t["percentiles"].items():
        if v["interval"]:
            rows.append(f"  - {name}: {_fmt_ms(v['value'])} (95% interval {_fmt_ms(v['interval'][0])} to "
                        f"{_fmt_ms(v['interval'][1])})")
        else:
            rows.append(f"  - {name}: not reported: {t['n']} samples, and it needs {v['needs']} for an interval")
    return rows


def status(cwd: str, run_id=None) -> str:
    root = _root(repo_id(top_level(cwd)))
    if run_id:
        rel = open_run(cwd, run_id)
        return f"run {rel.state['id']}: {rel.state['stage']}\n" + next_step(cwd, run_id)[1]
    if not os.path.isdir(root):
        return "no runs for this repo yet; `profile start \"<the request>\"`"
    runs = [e for e in sorted(os.listdir(root)) if os.path.isfile(os.path.join(root, e, "state.json"))]
    return "\n".join(f"{e}: {Run.load(os.path.join(root, e)).state['stage']}" for e in runs) or "no runs yet"
