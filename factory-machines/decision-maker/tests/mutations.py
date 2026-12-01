"""Breaks each check in a copy of the machine and confirms the tests fail. A mutation that survives is a check no test holds.

Each mutation runs only the test class that holds its check, so the whole run stays short.
Run: python3 factory-machines/decision-maker/tests/mutations.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
Q, EN, SE = "lib/deciding/questions.py", "lib/deciding/engine.py", "lib/deciding/setup.py"
B, I, O, A, R, RP, RU, ST = ("BankTests", "IntakeTests", "OptionsTests", "AnswerTests", "RulingTests", "ReportTests", "RunTests",
                             "SetupTests")

# (file, exact text, replacement, what breaks, test class)
MUTATIONS = [
    # the question bank
    (Q, '        if not set(q.get("verdicts") or []) <= VERDICTS or "ok" not in (q.get("verdicts") or []):', "        if False:",
     "a verdict the machine doesn't know loads", B),
    # intake
    (Q, '    return "" if 1 <= line <= count else f"{path} has {count} lines; line {line} doesn\'t exist"', '    return ""',
     "a citation to a missing line passes", I),
    (Q, "    if not full.startswith(os.path.realpath(checkout) + os.sep) or not os.path.isfile(full):", "    if False:",
     "a citation to a missing file passes", I),
    (Q, "    if not SOURCE.match(source):", "    if False:", "a made-up source passes", I),
    (Q, '    if source.startswith("run: ") and int(source[5:]) not in searches:', "    if False:",
     "a search that was never recorded passes", I),
    (Q, '        if not isinstance(a, dict) or "value" not in a or "source" not in a:', "        if not isinstance(a, dict):",
     "a missing intake answer passes", I),
    (Q, "        elif not isinstance(value, str) or len(value.strip()) < 12 or VAGUE.match(value):", "        elif False:",
     "a vague intake answer passes", I),
    (Q, '                out += [f"scope: {b}" for b in (cite_ok(checkout, x) for x in value) if b]', "                pass",
     "a scope place that doesn't exist passes", I),
    (Q, '    if kind in ("fix", "performance") and cause.startswith("none"):', "    if False:", "a fix with no cause passes", I),
    (Q, '    if not answers["scope"]["value"] and kind != "process":', "    if False:", "a code decision that changes nothing passes", I),
    (Q, '    if not str(answers["existing"]["source"]).startswith("run: "):', "    if False:",
     "\"nothing exists\" passes without a search", I),
    # the options ladder
    (Q, '        if not 20 <= len(str(o.get("what", "")).strip()) <= WHAT_MAX:', '        if len(str(o.get("what", "")).strip()) < 20:',
     "an option described at length passes", O),
    (Q, "    if not isinstance(options, list) or len(options) < 3:", "    if not isinstance(options, list):",
     "a ladder of two options passes", O),
    (Q, '    if data.get("proposed") not in names:', "    if False:", "a proposed option that isn't on the ladder passes", O),
    (Q, '    out += [f"requirements: no option covers {r}; the ladder is missing the option that does" for r in ids if r not in covered]',
     "    pass", "a requirement no option covers passes", O),
    (Q, "        if shape in shapes:", "        if False:", "two identical options pass", O),
    (Q, '    if not any(len(o["changes"]) + len(o["adds"]) <= size for o in options if o is not proposed):', "    if False:",
     "a ladder with nothing as small as the proposed option passes", O),
    (Q, '                                                 and a.get("for") in ids + ["none"] for a in adds):',
     "                                                 for a in adds):", "an addition for an unknown requirement passes", O),
    (Q, '        out += [f"{n}: changes: {b}" for b in (cite_ok(checkout, c) for c in changes) if b]', "        pass",
     "an option changing a place that doesn't exist passes", O),
    (Q, "        if len(quote) < 8 or quote not in norm(quotable):", "        if False:",
     "a requirement the person never reported passes", O),
    (Q, '        out += [f"separate: {b}" for b in (cite_ok(checkout, s.get("where", "")) for s in separate) if b]', "        pass",
     "a separate problem at a place that doesn't exist passes", O),
    # answers
    (Q, '    if ans.get("verdict") not in q["verdicts"]:', "    if False:", "a verdict the question can't give passes", A),
    (Q, "    if len(reason) < 40 or VAGUE.match(reason):", "    if False:", "a vague reason passes", A),
    (Q, "        if len(norm(quote)) < 8 or norm(quote) not in norm(quotable):", "        if False:",
     "a quote nobody said passes", A),
    (Q, "        rec = runs.get(int(m.group(1))) if m else None", '        rec = {"search": True} if m else None',
     "a run recorded for another question passes", A),
    (Q, '    if not have & set(q["any_of"]):', "    if False:", "an answer with no proof passes", A),
    (EN, '    return [q for q in left if q["group"] == left[0]["group"]] if left else []', "    return left",
     "a later group can be answered early", A),
    (EN, '    bad += [f"{q[\'id\']}: missing" for q in group if q["id"] not in data]', "    pass",
     "a group with a question left out passes", A),
    # the script's answers and the ruling
    (EN, '    missing = [i for i in ids if i not in proposed["covers"]]', "    missing = []",
     "a proposal missing a requirement is enough", R),
    (EN, '    loose = [a["what"] for a in proposed["adds"] if a["for"] == "none"]', "    loose = []",
     "a proposal adding what nothing needs isn't too much", R),
    (EN, '    if "wrong" in kinds or {"too_much", "not_enough"} <= kinds:', '    if "wrong" in kinds:',
     "too much and not enough together isn't ruled the wrong fix", R),
    (EN, '    if x1 in ("too_much", "not_enough", "wrong"):', "    if False:", "the comparison doesn't name the shape", R),
    (EN, '        if (v.get("X1") or {}).get("verdict") == "ok" and off:', "        if False:",
     "the comparison can call the decision best while answers say it falls short", R),
    (EN, '    r.state["answers"].pop(qid)', "    pass", "redo doesn't take the answer back", R),
    (EN, '    if "not_enough" in kinds:', "    if False:", "not enough is never ruled", R),
    (EN, '    if "too_much" in kinds:', "    if False:", "too much is never ruled", R),
    (EN, "        if asks:", "        if False:", "an ask doesn't wait for the person", R),
    (EN, '        r.state["answers"].pop(k)', "        pass", "the person's answer doesn't reopen the question", R),
    (EN, "    if not asked:", "    if False:", "the person can answer when nothing was asked", R),
    (EN, '        return [f"answer {\', \'.join(left)}: `decide next {r.id}` shows the group"] if left else []', "        return []",
     "questions finish with some unanswered", R),
    # the report
    (EN, '        if ruling == "makes_sense" and right != opts["proposed"]:', "        if False:",
     "a decision that makes sense can be swapped for another", RP),
    (EN, '        if ruling != "makes_sense" and right == opts["proposed"]:', "        if False:",
     "a wrong decision can be named the right call", RP),
    (EN, '        if [i for i in ids if i not in o["covers"]]:', "        if False:",
     "a right call that misses a requirement passes", RP),
    (EN, '        if any(a["for"] == "none" for a in o["adds"]):', "        if False:", "a right call that adds extra passes", RP),
    (EN, "    if len(model) < 80 or len(model) > MODEL_MAX:", "    if False:", "an empty or rambling mental model passes", RP),
    (EN, '    if not re.match(rf"{word}\\b", reply, re.I) or not 20 <= len(reply) <= ANSWER_MAX:', "    if False:",
     "the plain answer can contradict the ruling", RP),
    (EN, '    elif (unproven.lower() != "none") != (data["next"] == "architect"):', "    elif False:",
     "an unproven claim goes straight to build", RP),
    (EN, '    if unproven.lower() != "none" and len(unproven) < 20:', "    if False:", "an unnamed unproven claim passes", RP),
    (EN, '    return s if len(s) <= WHY_MAX else s[:WHY_MAX].rsplit(" ", 1)[0].rstrip(",;:") + " (more in the ledger)"',
     "    return s", "a long reason fills the ruling", RP),
    (EN, '                 key=lambda ka: (SEVERITY.index(ka[1]["verdict"]), order.index(ka[0])))',
     "                 key=lambda ka: order.index(ka[0]))", "the reasons ignore severity", RP),
    (EN, '    if stage != "options" or r.stage not in ("questions", "report"):', "    if False:", "any stage can be reopened", RP),
    (EN, '    found = (r.state["options"] or {}).get("separate") or []', "    found = []", "separate problems are lost", RP),
    (EN, '        "next": NEXT[rep["next"]].format(unproven=rep["unproven"]).rstrip(" ."),',
     '        "next": NEXT[rep["next"]].format(unproven=rep["unproven"]),', "the next step ends in two periods", RP),
    # runs
    (EN, '    cwd = r.state["checkout"] if search else make_scratch(r)', '    cwd = r.state["checkout"]',
     "a small run changes the person's checkout", RU),
    (EN, '    if what != "intake" and what not in question_ids(r):', "    if False:", "a run for no question is recorded", RU),
    (EN, '    if r.stage not in ("intake", "options", "questions"):', "    if False:", "runs are recorded after the ruling", RU),
    (EN, '            if rec.get("prev") != prev:', "            if False:", "an edited run record passes", RU),
    (EN, '            shutil.rmtree(r.state["scratch"], ignore_errors=True)', "            pass", "the scratch clone is left behind", RU),
    # setups
    (SE, "        if section not in KNOWN:", "        if False:", "an unknown setup section passes", ST),
]


def main() -> int:
    survivors = 0
    for path, old, new, what, target in MUTATIONS:
        tmp = tempfile.mkdtemp(prefix="decide-mutant-")
        try:
            copy = os.path.join(tmp, "decision-maker")
            shutil.copytree(MACHINE_DIR, copy, ignore=shutil.ignore_patterns("__pycache__"))
            file = os.path.join(copy, path)
            with open(file, encoding="utf-8") as handle:
                text = handle.read()
            if text.count(old) != 1:
                print(f"BROKEN MUTATION ({text.count(old)} matches): {what}")
                survivors += 1
                continue
            with open(file, "w", encoding="utf-8") as handle:
                handle.write(text.replace(old, new))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            proc = subprocess.run([sys.executable, "-m", "unittest", f"test_decide.{target}"], cwd=os.path.join(copy, "tests"),
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, stdin=subprocess.DEVNULL)
            if proc.returncode == 0:
                print(f"SURVIVED: {what}")
                survivors += 1
            else:
                print(f"caught: {what}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(MUTATIONS) - survivors} of {len(MUTATIONS)} mutations caught")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
