"""What the agent hands in, and the checks every piece must pass: intake, the options ladder, and the answers.

The question bank is questions.toml. Each entry:
  id, group, ask   what is asked, and the group it is asked with
  verdicts         the verdicts an answer may give: ok, too_much, not_enough, wrong, ask
  any_of           proof kinds an answer needs at least one of: quote, cite, search, run
  applies          the kinds of decision it is asked for
  script           the script answers it from the options; the agent never does
"""

from __future__ import annotations

import os
import re

from .base import load_toml

KINDS = {
    "fix": "a bug whose cause is known",
    "feature": "new behavior",
    "change": "existing behavior changes",
    "refactor": "structure changes, behavior doesn't",
    "performance": "faster or smaller",
    "process": "how the work is done: a check, a gate, a workflow, a tool to run",
}
VERDICTS = {"ok", "too_much", "not_enough", "wrong", "ask"}
PROOF = {"quote", "cite", "search", "run"}
FIELDS = {"id", "group", "ask", "verdicts", "any_of", "applies", "script"}
SOURCE = re.compile(r'^(user: ".+"|evidence: \S.*|repo: \S.*|run: \d+)$', re.S)
CITE = re.compile(r"^([^\s:]+):(\d+)(?:-(\d+))?$")
WHAT_MAX = 300  # an option is said in a sentence or two
VAGUE = re.compile(r"^\W*(n/?a|none|nothing|tbd|todo|same|unknown|ok|fine|looks good|lgtm|makes sense|works)\W*$", re.I)

INTAKE = [
    {"id": "kind", "ask": "What kind of decision is it?", "help": "; ".join(f"{k}: {v}" for k, v in KINDS.items()) + "."},
    {"id": "decision", "ask": "What is the decision under review? Quote it.",
     "help": 'The decision as it was made, in its own words, with source user: "...", evidence: <file>, or repo: path:line.'},
    {"id": "problem", "ask": "What problem does it answer, from the user's side?",
     "help": "What the user does and what goes wrong, or what they can't do yet, without naming the solution."},
    {"id": "cause", "ask": "What causes the problem, and what owns that code?",
     "help": "With source repo: path:line or evidence: <the cause from debug's report>. For a feature or a process decision: \"none: <why>\"."},
    {"id": "scope", "ask": "Which places does the decision change?",
     "help": "A list of path:line places in the checkout. [] only for a process decision that changes no code."},
    {"id": "existing", "ask": "What already does this, or something close?",
     "help": "What the search found, with source run: <n>, a search recorded with `decide run <run> intake -- rg ...`."},
]


def load(machine_dir: str) -> list:
    """The question bank in order. A broken entry is a bug in this skill: stop rather than guess."""
    qs = load_toml(os.path.join(machine_dir, "questions.toml")).get("question", [])
    seen = set()
    for q in qs:
        bad = [f"unknown field {k}" for k in q if k not in FIELDS]
        if not q.get("id") or q["id"] in seen:
            bad.append("a missing or repeated id")
        if not set(q.get("verdicts") or []) <= VERDICTS or "ok" not in (q.get("verdicts") or []):
            bad.append(f"verdicts must include ok and come from {sorted(VERDICTS)}")
        if not q.get("script") and (not q.get("any_of") or not set(q["any_of"]) <= PROOF):
            bad.append(f"any_of must name proof kinds from {sorted(PROOF)}")
        if not q.get("applies") or not set(q["applies"]) <= set(KINDS):
            bad.append(f"applies must name kinds from {sorted(KINDS)}")
        if bad:
            raise ValueError(f"questions.toml {q.get('id')}: {'; '.join(bad)}")
        seen.add(q["id"])
    return qs


def norm(text) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`*_]", "", str(text or ""))).strip().lower()


def cite_ok(checkout: str, cite: str) -> str:
    """Why a path:line citation is bad, or "" when the line exists in the checkout. A range cites its last line."""
    m = CITE.match(str(cite).strip().rstrip(".,;"))
    if not m:
        return f"{cite!r} is not path:line"
    path, line = m.group(1), int(m.group(3) or m.group(2))
    full = os.path.realpath(os.path.join(checkout, path))
    if not full.startswith(os.path.realpath(checkout) + os.sep) or not os.path.isfile(full):
        return f"{path} is not a file in the checkout"
    with open(full, encoding="utf-8", errors="replace") as handle:
        count = sum(1 for _ in handle)
    return "" if 1 <= line <= count else f"{path} has {count} lines; line {line} doesn't exist"


def source_problem(checkout: str, source: str, searches: set) -> str:
    if not SOURCE.match(source):
        return 'the source must be user: "<their words>", evidence: <file or link>, repo: <path:line>, or run: <n>'
    if source.startswith("repo: "):
        bad = [b for b in (cite_ok(checkout, c) for c in re.split(r"[,\s]+", source[6:].strip()) if c) if b]
        return bad[0] if bad else ""
    if source.startswith("evidence: ") and not re.match(r"^https?://", source[10:].strip()):
        where = os.path.expanduser(source[10:].strip())
        where = where if os.path.isabs(where) else os.path.join(checkout, where)
        return "" if os.path.isfile(where) else f"{source[10:].strip()} is not a file (an evidence source is a file or a link)"
    if source.startswith("run: ") and int(source[5:]) not in searches:
        return f"run {source[5:]} is not a search this run recorded"
    return ""


def intake_problems(checkout: str, answers: dict, searches: set) -> list:
    if not isinstance(answers, dict):
        return ["the intake answers must be one JSON object keyed by question id"]
    wanted = {q["id"] for q in INTAKE}
    out = [f"{k}: not an intake question ({', '.join(sorted(wanted))})" for k in answers if k not in wanted]
    for q in INTAKE:
        a = answers.get(q["id"])
        if not isinstance(a, dict) or "value" not in a or "source" not in a:
            out.append(f"{q['id']}: missing; give {{\"value\": ..., \"source\": ...}}")
            continue
        bad = source_problem(checkout, str(a["source"]).strip(), searches)
        if bad:
            out.append(f"{q['id']}: source: {bad}")
            continue
        value = a["value"]
        if q["id"] == "kind":
            if value not in KINDS:
                out.append(f"kind: {value!r} is not one of {sorted(KINDS)}")
        elif q["id"] == "scope":
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                out.append("scope: give a list of path:line places")
            else:
                out += [f"scope: {b}" for b in (cite_ok(checkout, x) for x in value) if b]
        elif not isinstance(value, str) or len(value.strip()) < 12 or VAGUE.match(value):
            out.append(f"{q['id']}: say it in a sentence, not {str(value).strip()!r}")
    if out:
        return out
    kind, cause = answers["kind"]["value"], answers["cause"]["value"].strip().lower()
    if kind in ("fix", "performance") and cause.startswith("none"):
        out.append("cause: a fix needs its cause; when it isn't known, the decision waits for debug")
    if not answers["scope"]["value"] and kind != "process":
        out.append("scope: a code decision changes at least one place; give its path:line")
    if not str(answers["existing"]["source"]).startswith("run: "):
        out.append("existing: cite the search you recorded (run: <n>); \"nothing exists\" needs the search that looked")
    return out


def options_problems(checkout: str, data: dict, quotable: str = "") -> list:
    """The ladder: the requirements the reported problem sets, three or more ways to meet them with the proposed one
    among them, and the problems found along the way that are separate from this decision."""
    if not isinstance(data, dict):
        return ["the options must be one JSON object: requirements, options, proposed, separate"]
    out = []
    reqs = data.get("requirements")
    if not isinstance(reqs, list) or not reqs:
        return ["requirements: list what must hold, as {\"id\", \"text\", \"from\"}: every failure the user hits, from the "
                "problem as reported"]
    ids = []
    for r in reqs:
        if not isinstance(r, dict) or not str(r.get("id", "")).strip() or len(str(r.get("text", "")).strip()) < 12:
            out.append("requirements: each is {\"id\", \"text\", \"from\"}, the text a sentence")
            continue
        ids.append(r["id"])
        quote = norm(r.get("from"))
        if len(quote) < 8 or quote not in norm(quotable):
            out.append(f"requirements: {r['id']}: from: quote the words of the problem or the decision it comes from. A "
                       "problem the person didn't report goes on the separate list, not here")
    separate = data.get("separate", [])
    if not isinstance(separate, list) or not all(isinstance(s, dict) and len(str(s.get("what", "")).strip()) >= 12
                                                 for s in separate):
        out.append("separate: a list of {\"what\", \"where\"}: real problems found that this decision doesn't need to solve")
    else:
        out += [f"separate: {b}" for b in (cite_ok(checkout, s.get("where", "")) for s in separate) if b]
    if len(set(ids)) != len(ids):
        out.append("requirements: ids repeat")
    options = data.get("options")
    if not isinstance(options, list) or len(options) < 3:
        return out + ["options: give at least 3: the proposed one, a smaller one, and a different or bigger one"]
    names = [o.get("name") for o in options if isinstance(o, dict)]
    if len(names) != len(options) or len(set(names)) != len(names) or not all(names):
        return out + ["options: each is an object with a unique name"]
    if data.get("proposed") not in names:
        out.append(f"proposed: name the option that is the decision under review ({', '.join(names)})")
    shapes = set()
    for o in options:
        n = o["name"]
        if not 20 <= len(str(o.get("what", "")).strip()) <= WHAT_MAX:
            out.append(f"{n}: what: say what the option does in one or two sentences, 20 to {WHAT_MAX} characters; the "
                       "places go in changes")
        changes = o.get("changes")
        if not isinstance(changes, list) or not all(isinstance(c, str) for c in changes):
            out.append(f"{n}: changes: a list of path:line places it changes ([] for leaving the code as it is)")
            changes = []
        out += [f"{n}: changes: {b}" for b in (cite_ok(checkout, c) for c in changes) if b]
        covers = o.get("covers")
        if not isinstance(covers, list) or any(c not in ids for c in covers):
            out.append(f"{n}: covers: a list of requirement ids ({', '.join(ids)})")
            covers = []
        adds = o.get("adds")
        if not isinstance(adds, list) or not all(isinstance(a, dict) and len(str(a.get("what", "")).strip()) >= 4
                                                 and a.get("for") in ids + ["none"] for a in adds):
            out.append(f"{n}: adds: a list of {{\"what\", \"for\"}}: each new piece and the requirement it serves, "
                       "or \"none\" when it serves none")
            adds = []
        if len(str(o.get("cost", "")).strip()) < 8:
            out.append(f"{n}: cost: what it costs to build and keep (code, moving parts, runtime)")
        shape = (frozenset(changes), frozenset(norm(a.get("what")) for a in adds), frozenset(covers))
        if shape in shapes:
            out.append(f"{n}: the same changes, additions, and coverage as another option; make each one different")
        shapes.add(shape)
    covered = {c for o in options for c in (o.get("covers") or []) if c in ids}
    out += [f"requirements: no option covers {r}; the ladder is missing the option that does" for r in ids if r not in covered]
    if out:
        return out
    proposed = next(o for o in options if o["name"] == data["proposed"])
    size = len(proposed["changes"]) + len(proposed["adds"])
    if not any(len(o["changes"]) + len(o["adds"]) <= size for o in options if o is not proposed):
        out.append("options: none is as small as the proposed one; add the least change that could stop the problem")
    return out


def answer_problems(q: dict, ans, checkout: str, quotable: str, runs: dict) -> list:
    """Everything wrong with one answer. runs: {n: record} of runs recorded for this question."""
    if not isinstance(ans, dict):
        return [f"{q['id']}: the answer must be an object: verdict, reason, and its proof"]
    qid = q["id"]
    out = [f"{qid}: unknown field {k!r}" for k in ans if k not in ("verdict", "reason", "quotes", "cites", "runs")]
    if ans.get("verdict") not in q["verdicts"]:
        out.append(f"{qid}: verdict is one of {q['verdicts']}")
    reason = str(ans.get("reason", "")).strip()
    if len(reason) < 40 or VAGUE.match(reason):
        out.append(f"{qid}: reason: what is true and how you know, in a sentence or two")
    have = set()
    for quote in ans.get("quotes") or []:
        if len(norm(quote)) < 8 or norm(quote) not in norm(quotable):
            out.append(f"{qid}: quote {str(quote)[:60]!r} is not in the task, the decision, or the person's words")
        else:
            have.add("quote")
    for cite in ans.get("cites") or []:
        bad = cite_ok(checkout, cite)
        out.append(f"{qid}: {bad}") if bad else have.add("cite")
    for ref in ans.get("runs") or []:
        m = re.fullmatch(r"r?(\d+)", str(ref).strip())
        rec = runs.get(int(m.group(1))) if m else None
        if rec is None:
            out.append(f"{qid}: {ref} is not a run recorded for {qid}: `decide run <run> {qid} -- <command>`")
        else:
            have.add("search" if rec["search"] else "run")
    if not have & set(q["any_of"]):
        out.append(f"{qid}: an answer needs at least one of: {', '.join(q['any_of'])}, whatever its verdict")
    return out
