"""The decision-maker machine: a decision goes in, a ruling and the right-sized decision come out.

A run lives in ~/.decision-maker/<owner>__<repo>/<run-id>/: state.json, task.md, runs.jsonl (every `decide run`, each
line chained to the one before by its hash), logs/, in/ (the files the agent hands in), scratch/ (a clone for small runs, made only when one is needed,
removed at the end), ledger.md, and ruling.md. Stages go in order; `decide done <stage>` runs its gate.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time

from . import questions
from .base import DecideError, Wait, atomic_write, decision_home, git, locked, read_text, repo_id, run

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMPLATES = os.path.join(MACHINE_DIR, "templates")
STAGES = ["intake", "options", "questions", "report"]
SEARCH_TOOLS = {"rg", "grep", "ag", "ack", "fd", "find"}
SEARCH_GIT = {"grep", "log", "show", "ls-files", "blame"}
RUN_TIMEOUT = 300  # a small run settles a fact; anything longer is architect's spike
RULINGS = {
    "makes_sense": "makes sense",
    "too_much": "too much",
    "not_enough": "not enough",
    "wrong": "not the better fix",
}
NEXT = {"build": "build it", "architect": "prove this with architect first: {unproven}", "debug": "find the cause with debug first",
        "nothing": "nothing to build"}
WHY_MAX = 240  # one reason in the ruling: its first sentence, cut short
MODEL_MAX = 700  # the mental model is a short paragraph, said simply
ANSWER_MAX = 240  # the plain answer: one or two sentences
SEVERITY = ["wrong", "not_enough", "too_much", "ask"]  # the order the ruling's reasons are shown in


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Run:
    def __init__(self, folder: str):
        self.folder = folder
        self.state = json.loads(read_text(os.path.join(folder, "state.json")))

    @property
    def id(self) -> str:
        return self.state["id"]

    @property
    def stage(self) -> str:
        return self.state["stage"]

    def save(self):
        atomic_write(os.path.join(self.folder, "state.json"), json.dumps(self.state, indent=2, sort_keys=True))

    def ledger(self, event: str, detail: str = ""):
        with open(os.path.join(self.folder, "ledger.md"), "a", encoding="utf-8") as f:
            f.write(f"\n## {now()} {event}\n" + (detail.rstrip() + "\n" if detail else ""))

    def runs(self) -> list:
        """Every recorded run, after checking the chain. A broken chain means someone edited the record."""
        path = os.path.join(self.folder, "runs.jsonl")
        if not os.path.exists(path):
            return []
        out, prev = [], "0"
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        for i, line in enumerate(lines, 1):
            rec = json.loads(line)
            if rec.get("prev") != prev:
                raise DecideError(f"runs.jsonl line {i} doesn't follow line {i - 1}: the run record was edited. "
                                  "Runs can only be added by `decide run`.")
            prev = hashlib.sha256(line.encode()).hexdigest()
            out.append(rec)
        return out

    def append_run(self, rec: dict):
        path = os.path.join(self.folder, "runs.jsonl")
        prev = "0"
        if self.runs():
            with open(path, encoding="utf-8") as f:
                prev = hashlib.sha256(f.read().splitlines()[-1].encode()).hexdigest()
        rec["prev"] = prev
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, sort_keys=True) + "\n")

    def bank(self) -> list:
        return [q for q in questions.load(MACHINE_DIR) if self.kind() in q["applies"]]

    def kind(self) -> str:
        return ((self.state.get("intake") or {}).get("kind") or {}).get("value", "")

    def quotable(self) -> str:
        """The text an answer may quote: the task, the decision as handed in, and the person's own words."""
        intake = self.state.get("intake") or {}
        parts = [self.state["task"], str((intake.get("decision") or {}).get("value", ""))]
        return "\n".join(parts + [p["quote"] for p in self.state["person"]])

    def option(self, name: str) -> dict:
        for o in (self.state.get("options") or {}).get("options", []):
            if o["name"] == name:
                return o
        raise DecideError(f"no option {name}")


# ---------------------------------------------------------------------- creating and finding runs


def slug(text: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", text.lower())[:6]) or "decision"


def start(checkout: str, task: str, setup_name, setup_cfg: dict) -> Run:
    rid = repo_id(checkout)
    run_id = f"{slug(task)}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
    folder = os.path.join(decision_home(), rid.replace("/", "__"), run_id)
    os.makedirs(os.path.join(folder, "logs"))
    os.makedirs(os.path.join(folder, "in"))
    head = git(checkout, "rev-parse", "HEAD")
    with locked(folder):
        state = {"id": run_id, "repo": rid, "checkout": checkout, "checkout_head": head, "task": task, "stage": "intake",
                 "setup_name": setup_name, "setup": setup_cfg, "intake": None, "options": None, "answers": {},
                 "person": [], "ruling": None, "report": None, "scratch": None, "done": {}, "started": now()}
        atomic_write(os.path.join(folder, "state.json"), json.dumps(state, indent=2, sort_keys=True))
        atomic_write(os.path.join(folder, "task.md"), task.rstrip() + "\n")
        with open(os.path.join(folder, "ledger.md"), "w", encoding="utf-8") as f:
            f.write(f"# Ledger: {run_id}\n\nAppend-only. The script writes each event.\n")
        r = Run(folder)
        r.ledger("start", f"repo {rid}, checkout {checkout} at {head[:12]}, setup {setup_name or 'none'}\ntask: {task}")
    return r


def find(ref: str) -> Run:
    if os.path.isfile(os.path.join(ref, "state.json")):
        return Run(os.path.abspath(ref))
    home = decision_home()
    hits = sorted(p for p in (os.path.join(home, d, ref) for d in os.listdir(home) if os.path.isdir(os.path.join(home, d)))
                  if os.path.isfile(os.path.join(p, "state.json"))) if os.path.isdir(home) else []
    if not hits:
        raise DecideError(f"no run {ref}: `decide list` shows the runs")
    return Run(hits[0])


# ---------------------------------------------------------------------- runs


def search_command(argv: list) -> bool:
    return bool(argv) and (os.path.basename(argv[0]) in SEARCH_TOOLS
                           or (os.path.basename(argv[0]) == "git" and len(argv) > 1 and argv[1] in SEARCH_GIT))


def make_scratch(r: Run) -> str:
    """A clone for small runs, so nothing a run does touches the person's checkout."""
    if r.state.get("scratch"):
        return r.state["scratch"]
    path = os.path.join(r.folder, "scratch")
    base = r.state["setup"]["scratch"].get("base", "HEAD")
    commit = r.state["checkout_head"] if base == "HEAD" else git(r.state["checkout"], "rev-parse", "--verify", f"{base}^{{commit}}")
    run(["git", "clone", "-q", "--shared", "--no-checkout", r.state["checkout"], path], check=True)
    git(path, "checkout", "-q", "--detach", commit)
    r.state["scratch"] = path
    r.save()
    r.ledger("scratch clone", f"{path} at {commit[:12]}")
    return path


def question_ids(r: Run) -> set:
    return {q["id"] for q in r.bank() if not q.get("script")}


def record_run(r: Run, what: str, cmd: list, timeout: int = RUN_TIMEOUT) -> dict:
    """A search (read-only, in the checkout) or a small run (in the scratch clone), for intake or one question."""
    if not cmd:
        raise DecideError("give the command after --")
    if r.stage not in ("intake", "options", "questions"):
        raise DecideError(f"runs are recorded while deciding (intake, options, questions); this run is at {r.stage}")
    if what != "intake" and what not in question_ids(r):
        raise DecideError(f"{what} is not intake or a question this run asks ({', '.join(sorted(question_ids(r)))})")
    search = search_command(cmd)
    cwd = r.state["checkout"] if search else make_scratch(r)
    n = len(r.runs()) + 1
    log = os.path.join(r.folder, "logs", f"{n:03d}-{what}.log")
    line = " ".join(cmd)
    started = time.time()
    try:
        proc = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                              timeout=min(timeout, RUN_TIMEOUT))
        code, out = proc.returncode, proc.stdout
    except FileNotFoundError:
        code, out = 127, f"{cmd[0]}: not found\n"
    except subprocess.TimeoutExpired as err:
        code, out = "timeout", (err.stdout or "") if isinstance(err.stdout, str) else ""
    seconds = round(time.time() - started, 2)
    with open(log, "w", encoding="utf-8") as f:
        f.write(f"$ {line}\n(cwd {cwd})\n\n{out}\nexit {code} after {seconds} s\n")
    rec = {"n": n, "what": what, "search": search, "cmd": line, "argv": list(cmd), "exit": code, "seconds": seconds,
           "at": now(), "log": os.path.relpath(log, r.folder)}
    r.append_run(rec)
    tail = "\n".join(out.rstrip().splitlines()[-8:])
    r.ledger(f"run {n}: {what}{' (search)' if search else ''}: exit {code}", f"$ {line}\n{tail}")
    return rec


def runs_for(r: Run, what: str) -> dict:
    return {x["n"]: x for x in r.runs() if x["what"] == what}


def searches(r: Run) -> set:
    return {x["n"] for x in r.runs() if x["what"] == "intake" and x["search"]}


# ---------------------------------------------------------------------- answers


def answer(r: Run, data):
    """Hand in the current stage's answers: intake, the options ladder, the current group, or the report."""
    st = r.stage
    if st == "intake":
        bad = questions.intake_problems(r.state["checkout"], data, searches(r))
        if bad:
            raise DecideError("intake refused:\n  " + "\n  ".join(bad))
        r.state["intake"] = data
        r.ledger("intake accepted", f"kind {data['kind']['value']}; decision: {data['decision']['value']}")
    elif st == "options":
        bad = questions.options_problems(r.state["checkout"], data, r.quotable())
        if bad:
            raise DecideError("options refused:\n  " + "\n  ".join(bad))
        r.state["options"] = data
        r.ledger("options accepted", "\n".join(f"- {o['name']}{' (proposed)' if o['name'] == data['proposed'] else ''}: "
                                               f"{o['what']}" for o in data["options"])
                 + "".join(f"\nseparate: {s['what']} ({s['where']})" for s in data.get("separate") or []))
    elif st == "questions":
        accept_answers(r, data)
    elif st == "report":
        accept_report(r, data)
    else:
        raise DecideError(f"this run is {st}; there is nothing to hand in")
    r.save()


def script_answers(r: Run) -> dict:
    """E1 and T1, from the options: the proposed option covers every requirement, and adds only what one needs."""
    opts = r.state["options"]
    proposed = r.option(opts["proposed"])
    ids = [x["id"] for x in opts["requirements"]]
    missing = [i for i in ids if i not in proposed["covers"]]
    loose = [a["what"] for a in proposed["adds"] if a["for"] == "none"]
    out = {}
    if missing:
        out["E1"] = {"verdict": "not_enough", "reason": f"the proposed option doesn't cover {', '.join(missing)}", "by": "script"}
    else:
        out["E1"] = {"verdict": "ok", "reason": "the proposed option covers every requirement", "by": "script"}
    if loose:
        out["T1"] = {"verdict": "too_much", "reason": f"the proposed option adds what no requirement needs: {'; '.join(loose)}",
                     "by": "script"}
    else:
        out["T1"] = {"verdict": "ok", "reason": "every piece the proposed option adds serves a requirement", "by": "script"}
    return out


def open_group(r: Run) -> list:
    """The agent's questions in the first group that still has one unanswered, in order."""
    left = [q for q in r.bank() if not q.get("script") and q["id"] not in r.state["answers"]]
    return [q for q in left if q["group"] == left[0]["group"]] if left else []


def accept_answers(r: Run, data: dict):
    group = open_group(r)
    if not group:
        raise DecideError("every question is answered: `decide done <run> questions`")
    if not isinstance(data, dict):
        raise DecideError("hand in the group's answers as one JSON object keyed by question id")
    ids = {q["id"] for q in group}
    bad = [f"{k}: not an open question of the {group[0]['group']} group ({', '.join(sorted(ids))})" for k in data if k not in ids]
    bad += [f"{q['id']}: missing" for q in group if q["id"] not in data]
    for q in group:
        if q["id"] in data:
            bad += questions.answer_problems(q, data[q["id"]], r.state["checkout"], r.quotable(), runs_for(r, q["id"]))
    if bad:
        raise DecideError("answers refused:\n  " + "\n  ".join(bad))
    for q in group:
        r.state["answers"][q["id"]] = dict(data[q["id"]], by="agent", at=now())
    r.ledger(f"{group[0]['group']} answered", "\n".join(f"- {k}: {v['verdict']}: {v['reason']}" for k, v in data.items()))


def verdicts(r: Run) -> dict:
    out = {k: v for k, v in r.state["answers"].items()}
    out.update(script_answers(r))
    return out


def ruling_of(v: dict) -> str:
    """The ruling from the verdicts. Every answer ok: it makes sense. Otherwise the comparison (X1) names its shape:
    too much, not enough, or not the better fix. Without X1, wrong anywhere, or too much in one place and not enough
    in another, is not the better fix; otherwise too much, or not enough."""
    kinds = {a["verdict"] for a in v.values()}
    if kinds <= {"ok"}:
        return "makes_sense"
    x1 = (v.get("X1") or {}).get("verdict")
    if x1 in ("too_much", "not_enough", "wrong"):
        return x1
    if "wrong" in kinds or {"too_much", "not_enough"} <= kinds:
        return "wrong"
    if "not_enough" in kinds:
        return "not_enough"
    if "too_much" in kinds:
        return "too_much"
    return "makes_sense"


def redo(r: Run, qid: str):
    """Take back one answer before the ruling, so it can be answered again."""
    if r.stage != "questions":
        raise DecideError(f"answers are taken back while answering the questions; this run is at {r.stage}")
    if qid not in r.state["answers"]:
        raise DecideError(f"{qid} has no answer to take back ({', '.join(sorted(r.state['answers'])) or 'none yet'})")
    r.state["answers"].pop(qid)
    r.save()
    r.ledger(f"{qid} taken back", "answer it again")


def person(r: Run, quote: str):
    """Record the person's answer to the choice an `ask` verdict raised; that question opens again."""
    quote = quote.strip()
    if len(quote) < 4:
        raise DecideError("--quote is the person's own words")
    asked = [k for k, v in r.state["answers"].items() if v["verdict"] == "ask"]
    if not asked:
        raise DecideError("no answer is waiting for the person")
    r.state["person"].append({"quote": quote, "about": asked, "at": now()})
    for k in asked:
        r.state["answers"].pop(k)
    if r.stage != "questions":
        r.state["stage"] = "questions"
    r.state["ruling"] = None
    r.save()
    r.ledger("the person", f'"{quote}"\nreopens {", ".join(asked)}: answer again, quoting their words')


# ---------------------------------------------------------------------- report


def accept_report(r: Run, data: dict):
    if not isinstance(data, dict):
        raise DecideError("hand in the report as one JSON object: answer, right, model, unproven, next")
    ruling, opts = r.state["ruling"], r.state["options"]
    bad = []
    names = [o["name"] for o in opts["options"]]
    right = data.get("right")
    if right not in names:
        bad.append(f"right: name the option that is the right call ({', '.join(names)}); add it to the options first if "
                   "none is (`decide reopen <run> options`)")
    else:
        o = r.option(right)
        ids = [x["id"] for x in opts["requirements"]]
        if ruling == "makes_sense" and right != opts["proposed"]:
            bad.append(f"right: the ruling is that the decision makes sense, so the right call is {opts['proposed']}")
        if ruling != "makes_sense" and right == opts["proposed"]:
            bad.append(f"right: the ruling is {RULINGS[ruling]}, so the right call is a different option than the proposed one")
        if [i for i in ids if i not in o["covers"]]:
            bad.append(f"right: {right} doesn't cover {', '.join(i for i in ids if i not in o['covers'])}; the right call covers "
                       "every requirement")
        if any(a["for"] == "none" for a in o["adds"]):
            bad.append(f"right: {right} adds what no requirement needs; the right call adds only what one does")
    reply = str(data.get("answer", "")).strip()
    word = "yes" if ruling == "makes_sense" else "no"
    if not re.match(rf"{word}\b", reply, re.I) or not 20 <= len(reply) <= ANSWER_MAX:
        bad.append(f"answer: the plain answer the person reads first, starting with \"{word.capitalize()}\" because the "
                   f"ruling is {RULINGS[ruling]}: whether it makes sense and the right call, in 20 to {ANSWER_MAX} "
                   "characters, in everyday words")
    model = str(data.get("model", "")).strip()
    if len(model) < 80 or len(model) > MODEL_MAX:
        bad.append(f"model: the mental model in 80 to {MODEL_MAX} characters: what is broken, why, what the right call "
                   "does, and why it is that size")
    unproven = str(data.get("unproven", "")).strip()
    if unproven.lower() != "none" and len(unproven) < 20:
        bad.append('unproven: "none", or the claim about the right call that still needs architect to prove, in a sentence')
    elif data.get("next") not in NEXT:
        bad.append(f"next: one of {', '.join(NEXT)}")
    elif (unproven.lower() != "none") != (data["next"] == "architect"):
        bad.append("next: architect proves a claim the right call still rests on; the next step is architect exactly "
                   "when unproven names one")
    if bad:
        raise DecideError("report refused:\n  " + "\n  ".join(bad))
    r.state["report"] = {"answer": reply, "right": right, "model": model, "unproven": unproven, "next": data["next"]}
    r.ledger("report accepted", f"right: {right}; next: {data['next']}")


def render(template: str, fields: dict) -> str:
    text = read_text(os.path.join(TEMPLATES, template))
    return text.format(**fields)


def why_lines(r: Run) -> list:
    """The answers that decided the ruling: every one that isn't ok, or, when all are, the comparison (X1)."""
    v = verdicts(r)
    bank = {q["id"]: q for q in questions.load(MACHINE_DIR)}
    order = list(bank)
    off = sorted(((k, a) for k, a in v.items() if a["verdict"] != "ok"),
                 key=lambda ka: (SEVERITY.index(ka[1]["verdict"]), order.index(ka[0])))
    picked = off[:3] if off else [("X1", v["X1"])] if "X1" in v else []
    return [f"- {bank[k]['ask'].split('.')[0]} ({k}): {first_sentence(a['reason'])}" for k, a in picked]


def separate_lines(r: Run) -> str:
    """The problems found that this decision doesn't solve, so they aren't lost: at most three, with where they are."""
    found = (r.state["options"] or {}).get("separate") or []
    if not found:
        return ""
    lines = [f"- {first_sentence(s['what'])} ({s['where']})" for s in found[:3]]
    more = f"\n- and {len(found) - 3} more in the ledger" if len(found) > 3 else ""
    return "Also found, separate from this decision:\n" + "\n".join(lines) + more + "\n"


def first_sentence(text: str) -> str:
    """A reason's first sentence, at most WHY_MAX characters, cut at a word: the full reason stays in the ledger."""
    m = re.match(r"(.+?[.!?])(\s|$)", text.strip(), re.S)
    s = (m.group(1) if m else text.strip()).replace("\n", " ")
    return s if len(s) <= WHY_MAX else s[:WHY_MAX].rsplit(" ", 1)[0].rstrip(",;:") + " (more in the ledger)"


def render_ruling(r: Run) -> str:
    rep, opts = r.state["report"], r.state["options"]
    right = r.option(rep["right"])
    return render("ruling.md", {
        "answer": rep["answer"], "ruling": RULINGS[r.state["ruling"]], "right": right["what"],
        "why": "\n".join(why_lines(r)), "model": rep["model"],
        "next": NEXT[rep["next"]].format(unproven=rep["unproven"]).rstrip(" ."), "separate": separate_lines(r),
        "folder": r.folder,
    }).rstrip() + "\n"


# ---------------------------------------------------------------------- gates


def gate(r: Run, stage: str) -> list:
    if stage == "intake":
        return [] if r.state["intake"] else [f"hand in the intake answers: `decide answer {r.id} <intake.json>`"]
    if stage == "options":
        return [] if r.state["options"] else [f"hand in the options: `decide answer {r.id} <options.json>`"]
    if stage == "questions":
        left = [q["id"] for q in r.bank() if not q.get("script") and q["id"] not in r.state["answers"]]
        return [f"answer {', '.join(left)}: `decide next {r.id}` shows the group"] if left else []
    if stage == "report":
        return [] if r.state["report"] else [f"hand in the report: `decide answer {r.id} <report.json>`"]
    raise DecideError(f"no stage {stage} ({', '.join(STAGES)})")


def done(r: Run, stage: str):
    if r.stage != stage:
        raise DecideError(f"this run is at {r.stage}, not {stage}")
    bad = gate(r, stage)
    if bad:
        raise DecideError(f"{stage} isn't done:\n  " + "\n  ".join(bad))
    if stage == "questions":
        v = verdicts(r)
        asks = [k for k, a in v.items() if a["verdict"] == "ask"]
        if asks:
            r.save()
            raise Wait("ask the person, in plain words: " + " ".join(v[k]["reason"] for k in asks) +
                       f" Record their answer with `decide person {r.id} --quote \"<their words>\"`.")
        off = sorted(k for k, a in v.items() if a["verdict"] != "ok" and k != "X1")
        if (v.get("X1") or {}).get("verdict") == "ok" and off:
            raise DecideError(f"X1 says the proposed option is the best on the ladder, but {', '.join(off)} say it falls "
                              f"short. Either the ladder is missing the better option (`decide reopen {r.id} options`), or "
                              f"an answer needs another look (`decide redo {r.id} <id>`, then answer it again).")
        r.state["ruling"] = ruling_of(v)
        r.ledger("ruling", RULINGS[r.state["ruling"]] + "\n" + "\n".join(f"- {k}: {a['verdict']}" for k, a in sorted(v.items())))
    r.state["done"][stage] = now()
    nxt = STAGES.index(stage) + 1
    if nxt < len(STAGES):
        r.state["stage"] = STAGES[nxt]
    else:
        r.state["stage"] = "finished"
        atomic_write(os.path.join(r.folder, "ruling.md"), render_ruling(r))
        if r.state.get("scratch") and os.path.isdir(r.state["scratch"]):
            shutil.rmtree(r.state["scratch"], ignore_errors=True)
            r.ledger("scratch clone removed")
    r.save()
    r.ledger(f"{stage} done")


def reopen(r: Run, stage: str):
    """Go back to the options: a new option the report needs, or one the questions showed was missing."""
    if stage != "options" or r.stage not in ("questions", "report"):
        raise DecideError("only the options can be reopened, from the questions or the report")
    r.state["stage"] = "options"
    r.state["ruling"] = None
    r.state["report"] = None
    r.save()
    r.ledger("options reopened", "hand in the full ladder again; the answers stay, and the ruling is computed again")
