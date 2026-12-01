#!/usr/bin/env python3
"""rl: find where models made mistakes in today's fx sessions, and prove skill fixes with data.

Commands: collect, show, find, plan, eval, skip, report. Run `rl.py <command> --help`.
Exit codes: 0 keep going, 1 a gate refused, 2 setup problem.
Files: runs in ~/.rl/runs/<run>/ (or RL_HOME), the watch list in ~/.rl/watch.json.
"""
import argparse
import collections
import contextlib
import datetime
import json
import os
import re
import sys
import time
import urllib.request

FIXABLE = ("wrong", "gap", "ignored")
KINDS = FIXABLE + ("new-skill", "not-skill")
DEFAULT_MODELS = ("anthropic/claude-haiku-5.5", "anthropic/claude-sonnet-5.5")
MIN_SESSIONS = 2
NOT_HUMAN = ("Subagent report", "Subagent message", "<session_resumed>", "<fx-", "Runtime context")
STEERING = re.compile(r"<user_steering>(.*?)</user_steering>", re.S)
STEERING_PREAMBLE = "Apply this live user update"
CUES = re.compile(
    r"^(no|nope|not|nah|wait|stop|hmm)\b"
    r"|\b(i said|i meant|i told|i asked|don'?t|do not|didn'?t|wrong|why did|why are|why is"
    r"|instead|again|never|always|revert|undo|that'?s not|not what|you missed|you forgot|confus)",
    re.I,
)
REWORK = re.compile(
    r"\b(not accepted|redo|re-do|is wrong|was wrong|are wrong|failed my check|does not pass|did not pass"
    r"|still fails|still failing|still broken|you missed|you forgot|not what i asked|fix (them|it|this|that))\b",
    re.I,
)
NOTICES = ("Scoped project instructions were added",)


class Refused(Exception):
    """A gate refused: exit 1."""


class SetupProblem(Exception):
    """Something outside the run is missing: exit 2."""


# ---------- paths, files, and the lock ----------

def rl_home():
    return os.environ.get("RL_HOME") or os.path.join(os.path.expanduser("~"), ".rl")


def sessions_root():
    return os.environ.get("RL_SESSIONS") or os.path.join(os.path.expanduser("~"), ".fx", "sessions", "v2")


def skill_dirs():
    env = os.environ.get("RL_SKILL_DIRS")
    if env:
        return [d for d in env.split(os.pathsep) if d]
    home = os.path.expanduser("~")
    return [os.path.join(home, p) for p in (".fx/skills", ".agents/skills", ".claude/skills", ".codex/skills")]


def run_dir(run):
    path = os.path.join(rl_home(), "runs", run)
    if not os.path.isdir(path):
        raise SetupProblem(f"no run named {run}; `rl.py collect` prints the run name")
    return path


@contextlib.contextmanager
def locked():
    """Hold ~/.rl/lock while state changes, so two rl commands never write at once."""
    os.makedirs(rl_home(), exist_ok=True)
    path = os.path.join(rl_home(), "lock")
    deadline = time.time() + 30
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            if time.time() - os.path.getmtime(path) > 600:
                os.remove(path)
                continue
            if time.time() > deadline:
                raise SetupProblem(f"another rl command holds {path}")
            time.sleep(0.2)
    try:
        os.write(fd, str(os.getpid()).encode())
        yield
    finally:
        os.close(fd)
        os.remove(path)


def read_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def read_records(path):
    records = []
    with open(path, errors="replace") as f:
        for line in f:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict):
                records.append(record)
    return records


def record_type(record):
    return record.get("type") or record.get("kind")


def preview_text(value):
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value)


def human_text(text):
    """The person's own words in a root session's user record, or None for reports and notices."""
    text = (text or "").strip()
    steering = STEERING.search(text)
    if steering:
        parts = [p.strip() for p in steering.group(1).strip().split("\n\n")]
        if parts and parts[0].startswith(STEERING_PREAMBLE):
            parts = parts[1:]
        return "\n\n".join(p for p in parts if p) or None
    if not text or text.startswith(NOT_HUMAN):
        return None
    return text


def error_class(tool, preview):
    line = preview.strip().splitlines()[0] if preview.strip() else "(empty)"
    line = re.sub(r"(/[\w.@~+-]+)+", "<path>", line)
    line = re.sub(r"\"[^\"]*\"|'[^']*'|`[^`]*`", "<q>", line)
    line = re.sub(r"\d+", "N", line)
    line = re.sub(r"\s+", " ", line).strip()
    return f"{tool}: {line[:90]}"


def shell_program(args_json):
    """The program in the last step of a shell command, such as `zig` in `cd w && zig build`."""
    try:
        command = json.loads(args_json or "{}").get("command") or ""
    except (ValueError, AttributeError):
        command = ""
    steps = [s.strip() for s in re.split(r"&&|;|\|\||\n", command) if s.strip()]
    for step in reversed(steps):
        words = step.split("|")[0].split()
        while words and re.match(r"^[A-Za-z_]\w*=", words[0]):
            words = words[1:]
        if words and words[0] not in ("cd", "set", "export", "echo", "EOF", "PYEOF"):
            return os.path.basename(words[0])
    return "?"


def failure_signal(name, args, preview):
    """The kind, class, and text of a failed call. A held action is its own kind; shell results are JSON."""
    if name == "toolbox":
        return "skill_load_failed", error_class(name, preview), preview
    parsed = None
    if preview.startswith("{"):
        try:
            parsed = json.loads(preview)
        except ValueError:
            parsed = None
    if isinstance(parsed, dict):
        error = parsed.get("error") if isinstance(parsed.get("error"), dict) else {}
        if error.get("type") == "tool_review_held" or error.get("held"):
            advice = error.get("advice") or error.get("message") or ""
            return "held", f"{name}: held after safety review", advice
        if name == "shell":
            code = parsed.get("exit_code")
            label = f"exit {code}" if code is not None else (error.get("type") or parsed.get("state") or "error")
            return "tool_failure", f"shell: {shell_program(args)} {label}", parsed.get("output_delta") or error.get("message") or preview
    return "tool_failure", error_class(name, preview), preview


def skill_exists(name, extra_dirs=()):
    if ":" in name:
        return True
    if os.path.isabs(name) or name.startswith("~"):
        return os.path.isfile(os.path.join(os.path.expanduser(name), "SKILL.md"))
    for d in list(skill_dirs()) + list(extra_dirs):
        if os.path.isfile(os.path.join(d, name, "SKILL.md")):
            return True
    return False


def workspace_skill_dirs(workspaces):
    dirs = []
    for w in workspaces:
        if w:
            dirs += [os.path.join(w, ".fx", "skills"), os.path.join(w, ".agents", "skills"), os.path.join(w, "fx", ".fx", "skills")]
    return dirs


# ---------- collect ----------

def window_start_ms(since, hours):
    if hours:
        return int((time.time() - hours * 3600) * 1000)
    day = datetime.date.fromisoformat(since) if since else datetime.date.today()
    return int(datetime.datetime.combine(day, datetime.time()).timestamp() * 1000)


def scan_session(sid, records, start_ms):
    """One session's summary and its signals inside the window, or (None, []) when it has none."""
    info = {"id": sid, "role": "root", "parent": None, "workspace": None, "models": {}, "skills": {},
            "human": 0, "calls": {}, "failures": {}}
    signals = []
    model = None
    calls = {}
    last_failed = None
    saw_reply = False
    user_turns = 0
    in_window = False
    for record in records:
        kind = record_type(record)
        data = record.get("data") or {}
        if kind == "session_created":
            info["role"] = record.get("role") or "root"
            info["parent"] = record.get("parent")
            info["workspace"] = record.get("workspace")
            continue
        if kind == "assistant":
            source = (data.get("provider_replay") or {}).get("source") or {}
            model = source.get("model") or model
        if kind == "tool_call":
            calls[data.get("call_id")] = (data.get("tool_name") or "?", data.get("arguments_json") or "")
        if (record.get("ts") or 0) < start_ms:
            continue
        in_window = True
        base = {"session": sid, "seq": record.get("seq"), "ts": record.get("ts"), "model": model, "role": info["role"]}
        if kind == "assistant":
            saw_reply = True
            if model:
                info["models"][model] = info["models"].get(model, 0) + 1
        elif kind == "user":
            text = data.get("text") or ""
            if info["role"] == "root":
                words = human_text(text)
                if words is None:
                    continue
                info["human"] += 1
                if saw_reply and CUES.search(words):
                    signals.append(dict(base, kind="correction", text=words[:800]))
            else:
                user_turns += 1
                if user_turns > 1 and REWORK.search(text):
                    signals.append(dict(base, kind="rework", text=text[:800]))
        elif kind == "tool_call":
            name, args = calls[data.get("call_id")]
            m = model or "?"
            info["calls"][m] = info["calls"].get(m, 0) + 1
            if name == "toolbox":
                try:
                    opened = json.loads(args or "{}").get("open")
                except ValueError:
                    opened = None
                if opened:
                    info["skills"][opened] = info["skills"].get(opened, 0) + 1
            if name == "ask_user_question" and info["role"] == "root":
                signals.append(dict(base, kind="question", tool=name, text=args[:800]))
            if last_failed == (name, args):
                signals.append(dict(base, kind="retry", tool=name, text=args[:400]))
        elif kind == "tool_result":
            name, args = calls.get(data.get("call_id"), (data.get("tool_name") or "?", ""))
            preview = preview_text(data.get("preview"))
            if data.get("status") == "failure" and not preview.startswith(NOTICES):
                m = model or "?"
                info["failures"][m] = info["failures"].get(m, 0) + 1
                fkind, cls, text = failure_signal(name, args, preview)
                signals.append(dict(base, kind=fkind, tool=name, cls=cls, text=text[:600], call=args[:300]))
                last_failed = (name, args)
            else:
                last_failed = None
    if not in_window:
        return None, []
    return info, signals


def new_run_dir():
    """A run folder named for this second, with -2, -3, ... when that name is taken."""
    base = time.strftime("%Y%m%d-%H%M%S")
    run, n = base, 1
    while os.path.exists(os.path.join(rl_home(), "runs", run)):
        n += 1
        run = f"{base}-{n}"
    path = os.path.join(rl_home(), "runs", run)
    os.makedirs(path)
    return run, path


def cmd_collect(args):
    start_ms = window_start_ms(args.since, args.hours)
    root = sessions_root()
    if not os.path.isdir(root):
        raise SetupProblem(f"no fx sessions folder at {root}")
    sessions, signals = [], []
    for sid in sorted(os.listdir(root)):
        path = os.path.join(root, sid, "log.jsonl")
        try:
            if os.path.getmtime(path) * 1000 < start_ms:
                continue
        except OSError:
            continue
        info, found = scan_session(sid, read_records(path), start_ms)
        if info:
            sessions.append(info)
            signals.extend(found)
    for n, signal in enumerate(signals, 1):
        signal["id"] = f"S{n}"
    with locked():
        run, path = new_run_dir()
        write_json(os.path.join(path, "meta.json"), {"start_ms": start_ms, "sessions_root": root, "created": time.time()})
        write_json(os.path.join(path, "sessions.json"), sessions)
        write_json(os.path.join(path, "signals.json"), signals)
    print(summary(run, start_ms, sessions, signals))
    return 0


def summary(run, start_ms, sessions, signals):
    since = datetime.datetime.fromtimestamp(start_ms / 1000).strftime("%Y-%m-%d %H:%M")
    roles = collections.Counter(s["role"] for s in sessions)
    kinds = collections.Counter(s["kind"] for s in signals)
    lines = [f"run {run}: {len(sessions)} sessions ({roles.get('root', 0)} root, {roles.get('child', 0)} child) since {since}",
             "signals: " + (", ".join(f"{k} {n}" for k, n in kinds.most_common()) or "none")]
    calls, fails = collections.Counter(), collections.Counter()
    for s in sessions:
        calls.update(s["calls"])
        fails.update(s["failures"])
    if calls:
        lines.append("tool calls and failures by model:")
        for m, n in calls.most_common(8):
            lines.append(f"  {m}: {n} calls, {fails.get(m, 0)} failed ({100 * fails.get(m, 0) / n:.1f}%)")
    classes = collections.defaultdict(list)
    for s in signals:
        if s["kind"] in ("tool_failure", "skill_load_failed", "held"):
            classes[s["cls"]].append(s["id"])
    if classes:
        lines.append("top failure classes:")
        for cls, ids in sorted(classes.items(), key=lambda kv: -len(kv[1]))[:10]:
            lines.append(f"  {len(ids):4d}  {cls}  e.g. {' '.join(ids[:3])}")
    extra = workspace_skill_dirs({s["workspace"] for s in sessions})
    opened = collections.Counter()
    for s in sessions:
        opened.update(s["skills"])
    missing = [(name, n) for name, n in opened.most_common() if not skill_exists(name, extra)]
    if missing:
        lines.append("skills opened that are not installed: " + ", ".join(f"{name} ({n})" for name, n in missing[:12]))
    lines.append(f"next: rl.py show {run} --kind correction")
    return "\n".join(lines)


# ---------- show ----------

def load_run(run):
    path = run_dir(run)
    return path, read_json(os.path.join(path, "signals.json"), []), read_json(os.path.join(path, "meta.json"), {})


def signal_by_id(signals, sid):
    for s in signals:
        if s["id"] == sid:
            return s
    raise Refused(f"no signal {sid} in this run")


def session_records(meta, session):
    path = os.path.join(meta.get("sessions_root") or sessions_root(), session, "log.jsonl")
    if not os.path.isfile(path):
        raise SetupProblem(f"session log is gone: {path}")
    return read_records(path)


def describe(record):
    kind = record_type(record)
    data = record.get("data") or {}
    seq = record.get("seq")
    if kind == "user":
        return f"[{seq}] user: {(data.get('text') or '')[:600]}"
    if kind == "assistant":
        source = (data.get("provider_replay") or {}).get("source") or {}
        return f"[{seq}] assistant ({source.get('model', '?')}): {(data.get('text') or '')[:600]}"
    if kind == "tool_call":
        return f"[{seq}] call {data.get('tool_name')}: {(data.get('arguments_json') or '')[:300]}"
    if kind == "tool_result":
        return f"[{seq}] result {data.get('status')}: {preview_text(data.get('preview'))[:300]}"
    return None


def cmd_show(args):
    _, signals, meta = load_run(args.run)
    if not args.signal:
        shown = [s for s in signals if (not args.kind or s["kind"] == args.kind) and (not args.cls or args.cls in s.get("cls", ""))]
        for s in shown[: args.limit]:
            text = re.sub(r"\s+", " ", s.get("text", ""))[:140]
            print(f"{s['id']:>6} {s['kind']:<17} {s.get('model') or '?':<28} {s['session']}  {text}")
        print(f"{len(shown)} signals" + (f", first {args.limit} shown" if len(shown) > args.limit else ""))
        return 0
    signal = signal_by_id(signals, args.signal)
    records = session_records(meta, signal["session"])
    at = next((i for i, r in enumerate(records) if r.get("seq") == signal["seq"]), None)
    if at is None:
        raise SetupProblem(f"record {signal['seq']} is no longer in session {signal['session']}")
    print(f"{signal['id']} {signal['kind']} in {signal['session']} ({signal['role']}), model {signal.get('model')}")
    before = [d for d in (describe(r) for r in records[:at]) if d][-args.before:]
    after = [d for d in (describe(r) for r in records[at + 1:]) if d][: args.after]
    for line in before:
        print("   " + line)
    print(">> " + (describe(records[at]) or ""))
    for line in after:
        print("   " + line)
    return 0


# ---------- find ----------

def normalize(text):
    return re.sub(r"\s+", " ", text).strip().casefold()


def session_text(records):
    parts = []
    for record in records:
        data = record.get("data") or {}
        for key in ("text", "arguments_json"):
            if isinstance(data.get(key), str):
                parts.append(data[key])
        if "preview" in data:
            parts.append(preview_text(data["preview"]))
    return normalize("\n".join(parts))


def check_skill_name(skill, kind, workspaces):
    if kind == "new-skill":
        if not skill.startswith("new:") or len(skill) < 5:
            raise Refused("a new-skill finding names its skill as new:<name>")
        return
    if skill.startswith("new:"):
        raise Refused("only a new-skill finding names a skill as new:<name>")
    if kind == "not-skill":
        if skill != "none":
            raise Refused("a not-skill finding uses --skill none")
        return
    if skill == "none":
        raise Refused("name the skill this finding is about")
    if not skill_exists(skill, workspace_skill_dirs(workspaces)):
        raise Refused(f"no installed skill named {skill}")


def cmd_find(args):
    path, signals, meta = load_run(args.run)
    chosen = [signal_by_id(signals, s) for s in args.signals]
    sessions = read_json(os.path.join(path, "sessions.json"), [])
    check_skill_name(args.skill, args.kind, {s["workspace"] for s in sessions})
    if len(normalize(args.quote)) < 12:
        raise Refused("the quote must be at least 12 characters of the session's own words")
    if len(args.why.strip()) < 15:
        raise Refused("--why must say in one line what went wrong")
    wanted = normalize(args.quote)
    if not any(wanted in session_text(session_records(meta, s["session"])) for s in chosen):
        raise Refused("the quote is not in the sessions of those signals; copy the exact words")
    with locked():
        findings = read_json(os.path.join(path, "findings.json"), [])
        finding = {"id": f"F{len(findings) + 1}", "signals": [s["id"] for s in chosen],
                   "sessions": sorted({s["session"] for s in chosen}), "models": sorted({s.get("model") or "?" for s in chosen}),
                   "skill": args.skill, "kind": args.kind, "quote": args.quote, "why": args.why.strip(),
                   "person": any(s["kind"] == "correction" for s in chosen)}
        findings.append(finding)
        write_json(os.path.join(path, "findings.json"), findings)
    print(f"{finding['id']}: {finding['skill']} {finding['kind']} from {len(finding['sessions'])} session(s)")
    return 0


# ---------- plan ----------

def watch_path():
    return os.path.join(rl_home(), "watch.json")


def build_plan(findings, watch):
    groups = collections.OrderedDict()
    for f in findings:
        if f["kind"] == "not-skill":
            continue
        groups.setdefault(f"{f['skill']}|{f['kind']}", []).append(f)
    plan = []
    for n, (key, members) in enumerate(groups.items(), 1):
        skill, kind = key.split("|")
        sessions = sorted({s for f in members for s in f["sessions"]})
        earlier = sorted(set(watch.get(key, {}).get("sessions", [])) - set(sessions))
        person = any(f["person"] for f in members)
        actionable = person or len(sessions) + len(earlier) >= MIN_SESSIONS
        plan.append({"id": f"G{n}", "skill": skill, "kind": kind, "findings": [f["id"] for f in members],
                     "sessions": sessions, "earlier_sessions": earlier, "person": person, "actionable": actionable})
    return plan


def cmd_plan(args):
    path, _, _ = load_run(args.run)
    findings = read_json(os.path.join(path, "findings.json"), [])
    if not findings:
        raise Refused("no findings yet; record them with `rl.py find`")
    plan = build_plan(findings, read_json(watch_path(), {}))
    with locked():
        write_json(os.path.join(path, "plan.json"), plan)
    for g in plan:
        why = "your correction" if g["person"] else f"{len(g['sessions']) + len(g['earlier_sessions'])} session(s)"
        state = "ACT" if g["actionable"] else "watch"
        print(f"{g['id']:>4} {state:<5} {g['skill']} {g['kind']}: {len(g['findings'])} finding(s), {why}")
    return 0


def plan_group(path, gid):
    plan = read_json(os.path.join(path, "plan.json"), [])
    for g in plan:
        if g["id"] == gid:
            return plan, g
    raise Refused(f"no group {gid}; run `rl.py plan` first")


# ---------- eval ----------

def ask_model(model, system, task):
    key = os.environ.get("AI_GATEWAY_TEST_API_KEY")
    if not key:
        raise SetupProblem("AI_GATEWAY_TEST_API_KEY is not set; evals bill the test lane only")
    body = json.dumps({"model": model, "temperature": 0, "max_tokens": 1500,
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": task}]}).encode()
    request = urllib.request.Request("https://ai-gateway.vercel.sh/v1/chat/completions", data=body, method="POST",
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.load(response)["choices"][0]["message"]["content"] or ""


def eval_system(skill_text):
    return ("You are a coding agent. Follow this skill:\n\n<skill>\n" + skill_text + "\n</skill>\n\n"
            "Answer the task in at most 150 words: say what you would do, in order, and which tools or skills you would use.")


def passes(case, answer):
    if not re.search(case["expect"], answer, re.I | re.S):
        return False
    return not (case.get("avoid") and re.search(case["avoid"], answer, re.I | re.S))


def cases_catch_the_mistake(scores):
    """The old skill fails at least one case on some model, so the cases test what the fix changes."""
    return any(s["old"] < s["total"] for s in scores.values())


def fix_passed(scores):
    return (bool(scores) and cases_catch_the_mistake(scores)
            and all(s["new"] == s["total"] and s["new"] >= s["old"] for s in scores.values()))


def cmd_eval(args):
    path, _, _ = load_run(args.run)
    _, group = plan_group(path, args.group)
    if not group["actionable"] or group["kind"] not in FIXABLE:
        raise Refused(f"{args.group} is not an actionable fix ({group['kind']}, actionable={group['actionable']})")
    cases = read_json(args.cases, None)
    if not isinstance(cases, list) or len(cases) < 2 or not all(isinstance(c, dict) and c.get("task") and c.get("expect") for c in cases):
        raise Refused("--cases must be a JSON list of at least 2 objects with task and expect")
    texts = {}
    for version, file in (("old", args.old), ("new", args.new)):
        if not os.path.isfile(file):
            raise SetupProblem(f"no file {file}")
        with open(file) as f:
            texts[version] = f.read()
    if texts["old"] == texts["new"]:
        raise Refused("the old and new skill files are the same; save the old one before you edit")
    models = args.model or list(DEFAULT_MODELS)
    result = {"cases": os.path.abspath(args.cases), "old": os.path.abspath(args.old), "new": os.path.abspath(args.new),
              "models": {}, "answers": []}
    for model in models:
        score = {"old": 0, "new": 0, "total": len(cases)}
        for version in ("old", "new"):
            system = eval_system(texts[version])
            for case in cases:
                answer = ask_model(model, system, case["task"])
                ok = passes(case, answer)
                score[version] += ok
                result["answers"].append({"model": model, "version": version, "task": case["task"][:200], "ok": ok, "answer": answer[:1500]})
        result["models"][model] = score
        print(f"{model:<32} old {score['old']}/{score['total']}  new {score['new']}/{score['total']}")
    result["passed"] = fix_passed(result["models"])
    with locked():
        evals = read_json(os.path.join(path, "evals.json"), {})
        evals[args.group] = result
        write_json(os.path.join(path, "evals.json"), evals)
    if not result["passed"]:
        if result["models"] and not cases_catch_the_mistake(result["models"]):
            raise Refused("the old skill passes every case, so the cases do not reproduce the mistake; write cases the old skill fails")
        raise Refused("the new skill must pass every case on every model and score at least the old one")
    print(f"{args.group}: the fix passed")
    return 0


# ---------- skip and report ----------

def cmd_skip(args):
    path, _, _ = load_run(args.run)
    plan_group(path, args.group)
    if len(args.why.strip()) < 20:
        raise Refused("--why must give the reason in a sentence")
    with locked():
        skips = read_json(os.path.join(path, "skips.json"), {})
        skips[args.group] = args.why.strip()
        write_json(os.path.join(path, "skips.json"), skips)
    print(f"{args.group}: skipped")
    return 0


def open_groups(plan, evals, skips):
    return [g["id"] for g in plan if g["actionable"] and g["kind"] in FIXABLE
            and not (evals.get(g["id"], {}).get("passed") or g["id"] in skips)]


def cmd_report(args):
    path, signals, meta = load_run(args.run)
    plan = read_json(os.path.join(path, "plan.json"), None)
    if plan is None:
        raise Refused("run `rl.py plan` first")
    findings = {f["id"]: f for f in read_json(os.path.join(path, "findings.json"), [])}
    evals = read_json(os.path.join(path, "evals.json"), {})
    skips = read_json(os.path.join(path, "skips.json"), {})
    waiting = open_groups(plan, evals, skips)
    if waiting:
        raise Refused("these actionable groups need a passing eval or a skip: " + " ".join(waiting))
    sessions = read_json(os.path.join(path, "sessions.json"), [])
    lines = [f"# rl report {args.run}", "",
             summary(args.run, meta.get("start_ms", 0), sessions, signals).rsplit("\nnext:", 1)[0], ""]
    sections = (("Fixes", lambda g: g["actionable"] and evals.get(g["id"], {}).get("passed")),
                ("Skipped", lambda g: g["id"] in skips),
                ("Proposed new skills", lambda g: g["kind"] == "new-skill"),
                ("Watch list", lambda g: not g["actionable"] and g["kind"] != "new-skill"))
    for title, keep in sections:
        chosen = [g for g in plan if keep(g)]
        if not chosen:
            continue
        lines += [f"## {title}", ""]
        for g in chosen:
            count = len(g["sessions"]) + len(g["earlier_sessions"])
            lines.append(f"### {g['id']} {g['skill']} ({g['kind']}), {count} session(s)" + (", your correction" if g["person"] else ""))
            for fid in g["findings"]:
                f = findings[fid]
                lines.append(f"- {fid} ({', '.join(f['sessions'])}; {', '.join(f['models'])}): \"{f['quote']}\" {f['why']}")
            for model, s in evals.get(g["id"], {}).get("models", {}).items():
                lines.append(f"- eval {model}: old {s['old']}/{s['total']}, new {s['new']}/{s['total']}")
            if g["id"] in skips:
                lines.append(f"- skipped: {skips[g['id']]}")
            lines.append("")
    other = [f for f in findings.values() if f["kind"] == "not-skill"]
    if other:
        lines += ["## Not skill problems", ""] + [f"- {f['id']}: \"{f['quote']}\" {f['why']}" for f in other] + [""]
    report = os.path.join(path, "report.md")
    today = datetime.date.today().isoformat()
    with locked():
        with open(report, "w") as f:
            f.write("\n".join(lines))
        watch = read_json(watch_path(), {})
        for g in plan:
            key = f"{g['skill']}|{g['kind']}"
            if evals.get(g["id"], {}).get("passed"):
                watch.pop(key, None)
            elif not g["actionable"]:
                entry = watch.setdefault(key, {"first_seen": today, "sessions": []})
                entry["sessions"] = sorted(set(entry["sessions"]) | set(g["sessions"]))
        write_json(watch_path(), watch)
    print(report)
    return 0


# ---------- main ----------

def parser():
    p = argparse.ArgumentParser(prog="rl.py", description="Find model mistakes in fx sessions and prove skill fixes.")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collect", help="read the sessions and list the signals")
    c.add_argument("--since", help="local date YYYY-MM-DD (default: today)")
    c.add_argument("--hours", type=float, help="the last N hours instead of a date")
    s = sub.add_parser("show", help="list signals, or show the context around one")
    s.add_argument("run")
    s.add_argument("signal", nargs="?")
    s.add_argument("--kind")
    s.add_argument("--cls", help="part of a failure class")
    s.add_argument("--limit", type=int, default=40)
    s.add_argument("--before", type=int, default=6)
    s.add_argument("--after", type=int, default=4)
    f = sub.add_parser("find", help="record a real mistake, with a quote from the session")
    f.add_argument("run")
    f.add_argument("signals", nargs="+")
    f.add_argument("--skill", required=True, help="an installed skill, new:<name>, or none")
    f.add_argument("--kind", required=True, choices=KINDS)
    f.add_argument("--quote", required=True)
    f.add_argument("--why", required=True)
    pl = sub.add_parser("plan", help="group the findings and mark which are actionable")
    pl.add_argument("run")
    e = sub.add_parser("eval", help="test the old and new skill on the cases")
    e.add_argument("run")
    e.add_argument("group")
    e.add_argument("--cases", required=True)
    e.add_argument("--old", required=True)
    e.add_argument("--new", required=True)
    e.add_argument("--model", action="append")
    k = sub.add_parser("skip", help="record why an actionable group gets no fix")
    k.add_argument("run")
    k.add_argument("group")
    k.add_argument("--why", required=True)
    r = sub.add_parser("report", help="write the report and update the watch list")
    r.add_argument("run")
    return p


COMMANDS = {"collect": cmd_collect, "show": cmd_show, "find": cmd_find, "plan": cmd_plan,
            "eval": cmd_eval, "skip": cmd_skip, "report": cmd_report}


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args)
    except Refused as err:
        print(f"refused: {err}", file=sys.stderr)
        return 1
    except SetupProblem as err:
        print(f"setup: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
