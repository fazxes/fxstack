"""Tests for the decision-maker machine: every gate has a case it must pass and one it must refuse.

Run: python3 -m unittest discover -s factory-machines/decision-maker/tests
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

MACHINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(MACHINE, "lib"))

from deciding import cli, engine, questions, setup  # noqa: E402
from deciding.base import DecideError, SetupProblem, Wait  # noqa: E402

TASK = ("Plan: wrap save() in a retry loop with 3 attempts and a 100ms sleep, because saving sometimes leaves a "
        "half-written file when the process is killed.")
STORE = 'def save(items, path):\n    with open(path, "w") as f:\n        f.write("\\n".join(items))\n\n\ndef load(path):\n' \
        '    with open(path) as f:\n        return f.read().split("\\n")\n'


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def intake(**over):
    d = {
        "kind": {"value": "fix", "source": 'user: "saving sometimes leaves a half-written file"'},
        "decision": {"value": "wrap save() in a retry loop with 3 attempts and a 100ms sleep",
                     "source": 'user: "wrap save() in a retry loop"'},
        "problem": {"value": "When the process is killed mid-save, load() returns a truncated list.",
                    "source": 'user: "half-written file when the process is killed"'},
        "cause": {"value": "save() writes the target in place, so a kill mid-write leaves a partial file.",
                  "source": "repo: store.py:2"},
        "scope": {"value": ["store.py:1"], "source": "repo: store.py:1"},
        "existing": {"value": "No atomic write helper exists; the search found no os.replace.", "source": "run: 1"},
    }
    d.update(over)
    return d


def options(**over):
    d = {
        "requirements": [{"id": "r1", "text": "A kill at any point of save() never leaves a partial file.",
                          "from": "half-written file when the process is killed"},
                         {"id": "r2", "text": "Files saved before the change still load the same way.",
                          "from": "saving sometimes leaves"}],
        "proposed": "retry",
        "options": [
            {"name": "leave", "what": "Leave save() as it is and document the risk.", "changes": [], "covers": ["r2"],
             "adds": [], "cost": "nothing to build"},
            {"name": "retry", "what": "Wrap save() in a retry loop with 3 attempts and a sleep.", "changes": ["store.py:1"],
             "covers": ["r2"], "adds": [{"what": "a retry loop", "for": "none"}, {"what": "a sleep", "for": "none"}],
             "cost": "a loop and a sleep on every failed save"},
            {"name": "atomic", "what": "Write a temp file next to the target, then rename it over the target.",
             "changes": ["store.py:2"], "covers": ["r1", "r2"], "adds": [{"what": "a temp file", "for": "r1"}],
             "cost": "one extra file during a save"},
        ],
    }
    d.update(over)
    return d


def good(q, verdict="ok", **over):
    """An answer that passes q's proof rule: a cite, unless only a search or a quote will do."""
    a = {"verdict": verdict, "reason": f"Checked for {q['id']} against store.py: the cited line settles it either way."}
    if "cite" in q["any_of"]:
        a["cites"] = ["store.py:2"]
    elif "quote" in q["any_of"]:
        a["quotes"] = ["half-written file"]
    a.update(over)
    return a


TEMPLATE = {}


def template_repo() -> str:
    """One small repo, built once; each test copies it."""
    if not TEMPLATE:
        root = tempfile.mkdtemp(prefix="decide-template-")
        repo = os.path.join(root, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q")
        git(repo, "remote", "add", "origin", "https://github.com/acme/widget.git")
        with open(os.path.join(repo, "store.py"), "w") as f:
            f.write(STORE)
        git(repo, "add", ".")
        git(repo, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "init")
        TEMPLATE["root"], TEMPLATE["repo"] = root, repo
    return TEMPLATE["repo"]


def tearDownModule():
    if TEMPLATE:
        shutil.rmtree(TEMPLATE["root"], ignore_errors=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="decide-test-")
        os.environ["DECISION_HOME"] = os.path.join(self.tmp, "home")
        self.repo = os.path.join(self.tmp, "repo")
        shutil.copytree(template_repo(), self.repo, symlinks=True)
        self.r = engine.start(self.repo, TASK, None, setup.fill({}))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        os.environ.pop("DECISION_HOME", None)

    def search(self, what="intake", cmd=("rg", "-n", "def save", ".")):
        return engine.record_run(self.r, what, list(cmd))

    def to(self, stage, opts=None):
        """Move the run to a stage with good answers."""
        if stage == "intake":
            return self.r
        self.search()
        engine.answer(self.r, intake())
        engine.done(self.r, "intake")
        if stage == "options":
            return self.r
        engine.answer(self.r, opts or options())
        engine.done(self.r, "options")
        return self.r

    def answer_all(self, special=None):
        """Answer every open group: ok, unless special gives a verdict or a whole answer."""
        special = special or {}
        while engine.open_group(self.r):
            group = engine.open_group(self.r)
            data = {}
            for q in group:
                s = special.get(q["id"], "ok")
                if isinstance(s, dict):
                    data[q["id"]] = s
                    continue
                a = good(q, s)
                if q["any_of"] == ["search"]:
                    a = dict(a, runs=[str(self.search(q["id"])["n"])])
                data[q["id"]] = a
            engine.answer(self.r, data)

    def refused(self, fn, text):
        with self.assertRaises(DecideError) as cm:
            fn()
        self.assertIn(text, str(cm.exception))


class BankTests(unittest.TestCase):
    def test_bank_loads_in_group_order(self):
        qs = questions.load(MACHINE)
        groups = list(dict.fromkeys(q["group"] for q in qs))
        self.assertEqual(groups, ["Problem", "Enough", "Too much", "Proper", "Decision"])
        self.assertEqual({q["id"] for q in qs if q.get("script")}, {"E1", "T1"})
        self.assertEqual(len(qs), 20)

    def test_a_broken_entry_stops_the_machine(self):
        d = tempfile.mkdtemp()
        try:
            with open(os.path.join(d, "questions.toml"), "w") as f:
                f.write('[[question]]\nid = "Z"\ngroup = "G"\nask = "?"\nverdicts = ["ok", "maybe"]\nany_of = ["cite"]\n'
                        'applies = ["fix"]\n')
            with self.assertRaises(ValueError):
                questions.load(d)
        finally:
            shutil.rmtree(d)

    def test_every_question_can_say_ok_and_needs_proof(self):
        for q in questions.load(MACHINE):
            self.assertIn("ok", q["verdicts"])
            self.assertTrue(q.get("script") or q["any_of"], q["id"])


class IntakeTests(Base):
    def setUp(self):
        super().setUp()
        self.search()

    def test_good_intake_is_accepted(self):
        engine.answer(self.r, intake())
        self.assertEqual(self.r.kind(), "fix")

    def test_missing_answer(self):
        d = intake()
        del d["cause"]
        self.refused(lambda: engine.answer(self.r, d), "cause: missing")
        d = intake(cause={"value": "save() writes the target in place, so a kill leaves a partial file."})
        self.refused(lambda: engine.answer(self.r, d), "cause: missing")

    def test_source_must_be_a_known_kind(self):
        self.refused(lambda: engine.answer(self.r, intake(problem={"value": "x" * 20, "source": "I think so"})), "the source must be")

    def test_a_cited_line_must_exist(self):
        self.refused(lambda: engine.answer(self.r, intake(cause={"value": "x" * 20, "source": "repo: store.py:99"})),
                     "line 99 doesn't exist")

    def test_scope_places_must_exist(self):
        self.refused(lambda: engine.answer(self.r, intake(scope={"value": ["nope.py:1"], "source": "repo: store.py:1"})),
                     "nope.py is not a file")

    def test_existing_needs_a_recorded_search(self):
        self.refused(lambda: engine.answer(self.r, intake(existing={"value": "nothing like it exists here", "source": "repo: store.py:1"})),
                     "cite the search you recorded")
        self.refused(lambda: engine.answer(self.r, intake(existing={"value": "nothing like it exists here", "source": "run: 7"})),
                     "not a search this run recorded")

    def test_a_fix_needs_its_cause(self):
        self.refused(lambda: engine.answer(self.r, intake(cause={"value": "none: not known yet, still looking", "source": 'user: "x"'})),
                     "waits for debug")

    def test_only_a_process_decision_changes_nothing(self):
        self.refused(lambda: engine.answer(self.r, intake(scope={"value": [], "source": "repo: store.py:1"})), "at least one place")
        engine.answer(self.r, intake(kind={"value": "process", "source": 'user: "x"'}, scope={"value": [], "source": "repo: store.py:1"}))

    def test_vague_values_are_refused(self):
        self.refused(lambda: engine.answer(self.r, intake(problem={"value": "looks good", "source": 'user: "x"'})), "say it in a sentence")


class OptionsTests(Base):
    def setUp(self):
        super().setUp()
        self.to("options")

    def test_a_good_ladder_is_accepted(self):
        engine.answer(self.r, options())

    def test_three_options_at_least(self):
        d = options()
        d["options"] = d["options"][1:]
        self.refused(lambda: engine.answer(self.r, d), "at least 3")

    def test_the_proposed_option_is_on_the_ladder(self):
        self.refused(lambda: engine.answer(self.r, options(proposed="other")), "proposed: name the option")

    def test_every_requirement_is_covered_by_some_option(self):
        d = options()
        d["options"][2]["covers"] = ["r2"]
        self.refused(lambda: engine.answer(self.r, d), "no option covers r1")

    def test_options_differ(self):
        d = options()
        d["options"][0] = dict(d["options"][2], name="atomic2")
        self.refused(lambda: engine.answer(self.r, d), "the same changes")

    def test_one_option_is_as_small_as_the_proposed(self):
        d = options(proposed="leave")
        d["options"][0]["changes"] = ["store.py:1"]
        d["options"][0]["covers"] = ["r1", "r2"]
        d["options"][1]["changes"] = ["store.py:1", "store.py:2"]
        self.refused(lambda: engine.answer(self.r, d), "none is as small")

    def test_an_addition_names_a_requirement(self):
        d = options()
        d["options"][2]["adds"] = [{"what": "a temp file", "for": "r9"}]
        self.refused(lambda: engine.answer(self.r, d), "adds:")

    def test_a_requirement_quotes_the_reported_problem(self):
        d = options()
        del d["requirements"][1]["from"]
        self.refused(lambda: engine.answer(self.r, d), "r2: from:")
        d["requirements"][1]["from"] = "VPA counts rows from the screen top"
        self.refused(lambda: engine.answer(self.r, d), "goes on the separate list")

    def test_separate_problems_are_real_places(self):
        d = options(separate=[{"what": "load() splits on a trailing newline and returns an empty last item.", "where": "store.py:99"}])
        self.refused(lambda: engine.answer(self.r, d), "separate: store.py has")
        d["separate"][0]["where"] = "store.py:8"
        engine.answer(self.r, d)
        self.refused(lambda: engine.answer(self.r, options(separate=[{"what": "x"}])), "separate: a list")

    def test_an_option_is_said_in_a_sentence_or_two(self):
        d = options()
        d["options"][2]["what"] = "Write a temp file and rename it. " * 12
        self.refused(lambda: engine.answer(self.r, d), "20 to 300 characters")

    def test_changes_are_real_places(self):
        d = options()
        d["options"][2]["changes"] = ["store.py:50"]
        self.refused(lambda: engine.answer(self.r, d), "line 50 doesn't exist")


class AnswerTests(Base):
    def setUp(self):
        super().setUp()
        self.to("questions")
        self.group = engine.open_group(self.r)
        self.by = {q["id"]: q for q in self.group}

    def data(self, **over):
        d = {q["id"]: good(q) for q in self.group}
        d.update(over)
        return d

    def test_the_first_group_is_problem(self):
        self.assertEqual([q["id"] for q in self.group], ["P1", "P2", "P3"])
        engine.answer(self.r, self.data())
        self.assertEqual(engine.open_group(self.r)[0]["group"], "Enough")

    def test_a_verdict_the_question_cant_give(self):
        self.refused(lambda: engine.answer(self.r, self.data(P1=good(self.by["P1"], "too_much"))), "verdict is one of")

    def test_a_vague_reason(self):
        self.refused(lambda: engine.answer(self.r, self.data(P1=good(self.by["P1"], reason="fine"))), "reason:")

    def test_a_quote_must_be_in_the_task(self):
        self.refused(lambda: engine.answer(self.r, self.data(P1={"verdict": "ok", "reason": "x" * 50, "quotes": ["words nobody said here"]})),
                     "is not in the task")

    def test_proof_is_needed_whatever_the_verdict(self):
        self.refused(lambda: engine.answer(self.r, self.data(P2={"verdict": "wrong", "reason": "x" * 50})), "needs at least one of")

    def test_a_search_question_needs_its_own_search(self):
        engine.answer(self.r, self.data())
        group = engine.open_group(self.r)
        e2 = next(q for q in group if q["id"] == "E2")
        other = self.search("E3")
        d = {q["id"]: good(q) for q in group}
        d["E2"] = good(e2, cites=["store.py:2"])
        self.refused(lambda: engine.answer(self.r, d), "E2: an answer needs at least one of: search")
        d["E2"] = good(e2, runs=[str(other["n"])])
        self.refused(lambda: engine.answer(self.r, d), "is not a run recorded for E2")
        d["E2"] = good(e2, runs=[str(self.search("E2")["n"])])
        engine.answer(self.r, d)

    def test_only_the_open_group_is_answered(self):
        self.refused(lambda: engine.answer(self.r, self.data(X1=good(self.by["P1"]))), "not an open question")

    def test_every_question_in_the_group_is_answered(self):
        d = self.data()
        del d["P3"]
        self.refused(lambda: engine.answer(self.r, d), "P3: missing")


class RulingTests(Base):
    def test_the_table(self):
        v = lambda *xs: {str(i): {"verdict": x} for i, x in enumerate(xs)}  # noqa: E731
        self.assertEqual(engine.ruling_of(v("ok", "ok")), "makes_sense")
        self.assertEqual(engine.ruling_of(v("ok", "too_much")), "too_much")
        self.assertEqual(engine.ruling_of(v("not_enough", "ok")), "not_enough")
        self.assertEqual(engine.ruling_of(v("too_much", "not_enough")), "wrong")
        self.assertEqual(engine.ruling_of(v("ok", "wrong", "too_much")), "wrong")

    def test_the_script_answers_coverage_and_additions(self):
        self.to("questions")
        s = engine.script_answers(self.r)
        self.assertEqual(s["E1"]["verdict"], "not_enough")
        self.assertIn("r1", s["E1"]["reason"])
        self.assertEqual(s["T1"]["verdict"], "too_much")
        self.r.state["options"]["proposed"] = "atomic"
        s = engine.script_answers(self.r)
        self.assertEqual((s["E1"]["verdict"], s["T1"]["verdict"]), ("ok", "ok"))

    def test_the_script_overrules_an_all_ok_agent(self):
        self.to("questions")
        self.answer_all()
        self.refused(lambda: engine.done(self.r, "questions"), "X1 says the proposed option is the best")
        self.assertIsNone(self.r.state["ruling"])
        engine.redo(self.r, "X1")
        x1 = next(q for q in questions.load(MACHINE) if q["id"] == "X1")
        engine.answer(self.r, {"X1": good(x1, "wrong", reason="The atomic option covers both requirements; the retry covers one.")})
        engine.done(self.r, "questions")
        self.assertEqual(self.r.state["ruling"], "wrong")

    def test_the_comparison_names_the_shape(self):
        v = {"R1": {"verdict": "wrong"}, "E2": {"verdict": "not_enough"}, "X1": {"verdict": "too_much"}}
        self.assertEqual(engine.ruling_of(v), "too_much")
        v["X1"] = {"verdict": "not_enough"}
        self.assertEqual(engine.ruling_of(v), "not_enough")
        self.assertEqual(engine.ruling_of({"X1": {"verdict": "ok"}, "P1": {"verdict": "ok"}}), "makes_sense")

    def test_redo_takes_back_one_answer(self):
        self.to("questions")
        self.refused(lambda: engine.redo(self.r, "P1"), "no answer to take back")
        self.answer_all()
        engine.redo(self.r, "P2")
        self.assertEqual([q["id"] for q in engine.open_group(self.r)], ["P2"])

    def test_a_right_sized_decision_makes_sense(self):
        self.to("questions", options(proposed="atomic"))
        self.answer_all()
        engine.done(self.r, "questions")
        self.assertEqual(self.r.state["ruling"], "makes_sense")

    def test_ask_waits_for_the_person(self):
        self.to("questions", options(proposed="atomic"))
        x3 = next(q for q in questions.load(MACHINE) if q["id"] == "X3")
        self.answer_all({"X3": good(x3, "ask", reason="Keep the old files readable, or migrate them once? I'd keep them readable.")})
        with self.assertRaises(Wait):
            engine.done(self.r, "questions")
        self.assertIsNone(self.r.state["ruling"])
        engine.person(self.r, "keep them readable, no migration")
        self.assertEqual([q["id"] for q in engine.open_group(self.r)], ["X3"])
        engine.answer(self.r, {"X3": {"verdict": "ok", "reason": "The person chose to keep old files readable with no migration.",
                                      "quotes": ["keep them readable, no migration"]}})
        engine.done(self.r, "questions")
        self.assertEqual(self.r.state["ruling"], "makes_sense")

    def test_person_needs_a_waiting_ask(self):
        self.to("questions")
        self.refused(lambda: engine.person(self.r, "do it"), "no answer is waiting")

    def test_questions_arent_done_until_all_are_answered(self):
        self.to("questions")
        self.refused(lambda: engine.done(self.r, "questions"), "answer P1")


class ReportTests(Base):
    MODEL = ("save() writes in place, so a kill leaves half a file. Retrying repeats the unsafe write. A temp file renamed "
             "over the target makes each save all or nothing.")

    def ruled(self, proposed="retry", special=None):
        special = dict(special or {})
        if proposed == "retry":  # the script rules the retry short, so the comparison can't call it the best
            special.setdefault("X1", "wrong")
        self.to("questions", options(proposed=proposed))
        self.answer_all(special)
        engine.done(self.r, "questions")

    def rep(self, right, nxt="build", model=None, unproven="none", answer=None):
        word = "Yes" if self.r.state["ruling"] == "makes_sense" else "No"
        return {"answer": answer or f"{word}: write a temp file and rename it over the target, nothing more.",
                "right": right, "model": model or self.MODEL, "unproven": unproven, "next": nxt}

    def test_a_wrong_decision_names_a_different_option(self):
        self.ruled()
        self.refused(lambda: engine.answer(self.r, self.rep("retry")), "a different option")

    def test_the_right_call_covers_every_requirement(self):
        self.ruled()
        self.refused(lambda: engine.answer(self.r, self.rep("leave")), "leave doesn't cover r1")

    def test_the_right_call_adds_nothing_extra(self):
        opts = options()
        opts["options"][2]["adds"].append({"what": "a settings flag", "for": "none"})
        opts["options"].append({"name": "atomic-lean", "what": "Write a temp file, then rename it over the target, lean.",
                                "changes": ["store.py:3"], "covers": ["r1", "r2"], "adds": [{"what": "a temp file", "for": "r1"}],
                                "cost": "one extra file"})
        self.to("questions", opts)
        self.answer_all({"X1": "wrong"})
        engine.done(self.r, "questions")
        self.refused(lambda: engine.answer(self.r, self.rep("atomic")), "adds what no requirement needs")
        engine.answer(self.r, self.rep("atomic-lean"))

    def test_makes_sense_keeps_the_decision(self):
        self.ruled("atomic")
        self.refused(lambda: engine.answer(self.r, self.rep("leave")), "the right call is atomic")
        engine.answer(self.r, self.rep("atomic"))

    def test_the_model_is_short_and_says_something(self):
        self.ruled()
        self.refused(lambda: engine.answer(self.r, self.rep("atomic", model="it is broken")), "model:")
        self.refused(lambda: engine.answer(self.r, self.rep("atomic", model="x " * 400)), "model:")

    def test_an_unproven_claim_goes_to_architect(self):
        self.ruled()
        claim = "the rename is atomic on the network drive the files live on"
        self.refused(lambda: engine.answer(self.r, self.rep("atomic", "build", unproven=claim)), "exactly when unproven")
        self.refused(lambda: engine.answer(self.r, self.rep("atomic", "architect")), "exactly when unproven")
        self.refused(lambda: engine.answer(self.r, self.rep("atomic", "architect", unproven="maybe")), "unproven:")
        engine.answer(self.r, self.rep("atomic", "architect", unproven=claim))
        engine.done(self.r, "report")
        text = open(os.path.join(self.r.folder, "ruling.md")).read()
        self.assertIn(f"Next: prove this with architect first: {claim}.\n", text)

    def test_a_claim_ending_in_a_period_gets_one(self):
        self.ruled()
        claim = "the rename is atomic on the network drive the files live on."
        engine.answer(self.r, self.rep("atomic", "architect", unproven=claim))
        engine.done(self.r, "report")
        self.assertIn("files live on.\n", open(os.path.join(self.r.folder, "ruling.md")).read())

    def test_separate_problems_are_reported_and_dont_count(self):
        sep = [{"what": "load() splits on a trailing newline and returns an empty last item.", "where": "store.py:8"}]
        self.to("questions", options(proposed="atomic", separate=sep))
        self.answer_all()
        engine.done(self.r, "questions")
        self.assertEqual(self.r.state["ruling"], "makes_sense")
        engine.answer(self.r, self.rep("atomic"))
        engine.done(self.r, "report")
        text = open(os.path.join(self.r.folder, "ruling.md")).read()
        self.assertIn("Also found, separate from this decision:\n- load() splits on a trailing newline", text)
        self.assertIn("(store.py:8)", text)

    def test_a_long_reason_shows_its_first_sentence(self):
        self.assertEqual(engine.first_sentence("Clamping hides it. The rest is detail."), "Clamping hides it.")
        long = "word " * 80
        cut = engine.first_sentence(long)
        self.assertLessEqual(len(cut), engine.WHY_MAX + len(" (more in the ledger)"))
        self.assertTrue(cut.endswith("(more in the ledger)"))

    def test_the_ruling_file(self):
        self.ruled()
        engine.answer(self.r, self.rep("atomic"))
        engine.done(self.r, "report")
        text = open(os.path.join(self.r.folder, "ruling.md")).read()
        self.assertTrue(text.startswith("No: write a temp file and rename it over the target, nothing more.\n\nRuling: not "
                                        "the better fix\n"))
        self.assertIn("Right call: Write a temp file", text)
        self.assertLessEqual(len(text.splitlines()), 13)
        self.assertEqual(self.r.stage, "finished")

    def test_the_answer_says_yes_or_no_plainly(self):
        self.ruled()
        self.refused(lambda: engine.answer(self.r, self.rep("atomic", answer="Yes, it makes sense to change save().")), 'starting with "No"')
        self.refused(lambda: engine.answer(self.r, self.rep("atomic", answer="No.")), "answer:")
        self.refused(lambda: engine.answer(self.r, self.rep("atomic", answer="No, " + "very " * 80)), "answer:")
        engine.answer(self.r, self.rep("atomic"))

    def test_reasons_go_most_serious_first(self):
        r1 = next(q for q in questions.load(MACHINE) if q["id"] == "R1")
        self.ruled(special={"R1": good(r1, "wrong", reason="A retry hides the failure: a kill mid-write still leaves the partial file.")})
        lines = engine.why_lines(self.r)
        self.assertIn("(R1)", lines[0])  # after E1 and T1 in question order, first by severity
        self.assertIn("(X1)", lines[1])
        self.assertIn("(E1)", lines[2])

    def test_reopen_adds_an_option(self):
        self.ruled()
        engine.reopen(self.r, "options")
        self.assertEqual((self.r.stage, self.r.state["ruling"]), ("options", None))
        engine.answer(self.r, options())
        engine.done(self.r, "options")
        engine.done(self.r, "questions")
        self.assertEqual(self.r.state["ruling"], "wrong")
        self.refused(lambda: engine.reopen(self.r, "intake"), "only the options")


class RunTests(Base):
    def test_hand_in_files_have_a_folder(self):
        self.assertTrue(os.path.isdir(os.path.join(self.r.folder, "in")))

    def test_a_search_runs_in_the_checkout(self):
        rec = self.search()
        self.assertTrue(rec["search"])
        self.assertIsNone(self.r.state["scratch"])

    def test_a_small_run_stays_out_of_the_checkout(self):
        self.to("questions")
        rec = engine.record_run(self.r, "X2", ["sh", "-c", "echo changed > store.py && echo made > new.txt"])
        self.assertFalse(rec["search"])
        self.assertEqual(open(os.path.join(self.repo, "store.py")).read(), STORE)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "new.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.r.state["scratch"], "new.txt")))

    def test_the_scratch_clone_is_removed_at_the_end(self):
        self.to("questions", options(proposed="atomic"))
        engine.record_run(self.r, "X2", ["true"])
        scratch = self.r.state["scratch"]
        self.answer_all()
        engine.done(self.r, "questions")
        engine.answer(self.r, {"answer": "Yes: writing a temp file and renaming it is the right size.", "right": "atomic",
                               "model": ReportTests.MODEL, "unproven": "none", "next": "build"})
        engine.done(self.r, "report")
        self.assertFalse(os.path.exists(scratch))

    def test_runs_belong_to_intake_or_an_asked_question(self):
        self.refused(lambda: engine.record_run(self.r, "Q9", ["rg", "x", "."]), "not intake or a question")

    def test_no_runs_after_the_ruling(self):
        self.to("questions")
        self.answer_all({"X1": "wrong"})
        engine.done(self.r, "questions")
        self.refused(lambda: engine.record_run(self.r, "X2", ["true"]), "while deciding")

    def test_an_edited_run_record_is_caught(self):
        self.search()
        self.search()
        path = os.path.join(self.r.folder, "runs.jsonl")
        lines = open(path).read().splitlines()
        rec = json.loads(lines[0])
        rec["exit"] = 0 if rec["exit"] else 1
        lines[0] = json.dumps(rec, sort_keys=True)
        open(path, "w").write("\n".join(lines) + "\n")
        self.refused(self.r.runs, "was edited")


class CliTests(Base):
    def test_exit_codes(self):
        cwd = os.getcwd()
        try:
            os.chdir(self.repo)
            self.assertEqual(cli.main(["next", self.r.id]), 0)
            bad = os.path.join(self.tmp, "bad.json")
            open(bad, "w").write("{}")
            self.assertEqual(cli.main(["answer", self.r.id, bad]), 1)
            self.assertEqual(cli.main(["start", "Use a temp file and rename it over the target in save()."]), 0)
        finally:
            os.chdir(cwd)


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["DECISION_HOME"] = self.tmp

    def tearDown(self):
        shutil.rmtree(self.tmp)
        os.environ.pop("DECISION_HOME", None)

    def test_new_check_and_find(self):
        setup.new("widget", "acme/widget")
        self.assertEqual(setup.check("widget"), [])
        name, cfg, _ = setup.find("acme/widget")
        self.assertEqual((name, cfg["scratch"]["base"]), ("widget", "HEAD"))
        self.assertEqual(setup.find("acme/other")[0], None)

    def test_a_bad_setup_is_refused(self):
        folder = setup.new("widget", "acme/widget")
        with open(os.path.join(folder, "config.toml"), "a") as f:
            f.write('\n[harness]\nx = "y"\n')
        self.assertTrue(setup.check("widget"))
        with self.assertRaises(SetupProblem):
            setup.find("acme/widget")


class GenericTests(unittest.TestCase):
    FORBIDDEN = re.compile(r"vercel|pranit|rauch|custom-to-fx|aig test|zig build|\bfx\b|libfx|fazxes|vt_emulator|\bzig\b", re.I)

    def test_generic(self):
        hits = []
        for root, _, names in os.walk(MACHINE):
            if "__pycache__" in root:
                continue
            for name in names:
                path = os.path.join(root, name)
                if path == os.path.abspath(__file__):
                    continue
                with open(path, encoding="utf-8", errors="replace") as f:
                    for i, line in enumerate(f, 1):
                        if self.FORBIDDEN.search(line):
                            hits.append(f"{os.path.relpath(path, MACHINE)}:{i}: {line.strip()[:80]}")
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
