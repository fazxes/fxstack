"""Tests for the review machine. Every check has a case it must pass and one it must refuse.

Run: python3 -m unittest discover -s factory-machines/review/tests
"""

import contextlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(MACHINE_DIR, "lib"))

from review import answers, base, cli, custom, engine, facts, packs, questions  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def write(root, files):
    for path, body in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as handle:
            handle.write(body)


def make_repo(tmp, before, after, message, deleted=()):
    """A repo with one commit for main and one for the change. Returns (path, base, head)."""
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "main")
    for key, value in (("user.email", "t@example.com"), ("user.name", "t"), ("commit.gpgsign", "false")):
        git(repo, "config", key, value)
    write(repo, before)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "main")
    base = git(repo, "rev-parse", "HEAD")
    write(repo, after)
    for path in deleted:
        os.unlink(os.path.join(repo, path))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)
    return repo, base, git(repo, "rev-parse", "HEAD")


class Home(unittest.TestCase):
    """A throwaway REVIEW_HOME, so reviews never land in the real ~/.review."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="review-test-")
        self.home = os.path.join(self.tmp, "home")
        self.old_env = dict(os.environ)
        os.environ["REVIEW_HOME"] = self.home

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)
        subprocess.run(["chmod", "-R", "u+w", self.tmp], capture_output=True)
        shutil.rmtree(self.tmp, ignore_errors=True)


# ---------------------------------------------------------------- the question file


class QuestionFileTests(Home):
    def test_core_sub_topics_load_in_order_in_thirteen_areas(self):
        qs = questions.load(MACHINE_DIR)
        ids = [q["id"] for q in qs]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual((ids[0], ids[-1], len(ids)), ("0a", "12a", 49))
        self.assertEqual(len(dict.fromkeys(q["group"] for q in qs)), 13)

    def test_a_bug_pass_opens_the_review_and_blocks_and_a_last_look_closes_it_as_advice(self):
        qs = {q["id"]: q for q in questions.load(MACHINE_DIR)}
        self.assertEqual((list(qs)[0], list(qs)[-1]), ("0a", "12a"))
        self.assertEqual((qs["0a"]["list"], qs["0a"]["cover_all"], qs["0a"]["blocking"]), ("prod_files", True, True))
        # Only real bugs block: the same mistake elsewhere and the last look are advice.
        self.assertEqual((qs["0b"]["proof"], qs["0b"]["blocking"]), (["search"], False))
        self.assertFalse(qs["12a"]["blocking"])
        self.assertTrue(qs["6d"]["blocking"] and qs["7b"]["blocking"])  # a wrong number and unbounded growth are bugs

    def test_cover_all_needs_a_list_the_script_makes(self):
        bad = {"id": "X", "ask": "Any bugs in the change?", "cover_all": True, "applies": ["always"]}
        self.assertIn("cover_all needs a list the script makes", questions.problems(bad, questions.FACTS))
        self.assertEqual(questions.problems(dict(bad, list="prod_files"), questions.FACTS), [])

    def test_a_question_with_an_unknown_proof_kind_is_refused(self):
        bad = {"id": "X", "ask": "Is it good enough?", "proof": ["vibes"], "applies": ["always"]}
        self.assertTrue(questions.problems(bad, questions.FACTS))
        good = dict(bad, proof=["cite"])
        self.assertEqual(questions.problems(good, questions.FACTS), [])

    def test_the_skill_installs_alone(self):
        """A copy of just this folder works: no factory checkout, no setup, and it writes only to REVIEW_HOME."""
        skill = os.path.join(self.tmp, "skills", "review")
        shutil.copytree(MACHINE_DIR, skill, ignore=shutil.ignore_patterns("__pycache__", "tests"))
        before = sorted(os.path.relpath(os.path.join(d, f), skill) for d, _, fs in os.walk(skill) for f in fs)
        repo, _, _ = make_repo(self.tmp, {"a.py": "x = 1\n"}, {"a.py": "x = 2\n"}, "c")
        env = {k: v for k, v in os.environ.items() if k != "FX_FACTORY_HOME"}
        outs = {}
        for args in (["doctor"], ["status"]):
            out = subprocess.run([sys.executable, os.path.join(skill, "bin", "review"), *args], cwd=repo, env=env,
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            outs[args[0]] = out.stdout
        self.assertIn(os.path.join(self.home, "local__repo"), outs["doctor"])
        after = sorted(os.path.relpath(os.path.join(d, f), skill) for d, _, fs in os.walk(skill) for f in fs
                       if "__pycache__" not in d)
        self.assertEqual(before, after)  # nothing is written into the skill's own folder


# ---------------------------------------------------------------- custom setups


class CustomTests(Home):
    def setup_file(self, name, questions_toml, repos=()):
        write(custom.folder(name), {"questions.toml": questions_toml,
                                    "config.toml": "repos = [" + ", ".join(f'"{r}"' for r in repos) + "]\n"})

    def test_a_setup_adds_tightens_and_turns_off(self):
        self.setup_file("proj", """
[[question]]
id = "P-1"
group = "Does it work"
ask = "Does every new screen have a keyboard shortcut listed in help?"
any_of = ["cite"]
applies = ["always"]
blocking = true
after = "3e"

[[question]]
id = "P-2"
ask = "Broken: no applies field here at all."
proof = ["cite"]

[[tighten]]
id = "10c"
blocking = true

[[off]]
id = "10d"
reason = "This repo has no screens; it is a library."

[[off]]
id = "10e"
reason = "short"
""")
        qs, notes = custom.apply(questions.load(MACHINE_DIR), ["proj"])
        ids = [q["id"] for q in qs]
        self.assertEqual(ids[ids.index("3e") + 1], "P-1")
        self.assertEqual(next(q for q in qs if q["id"] == "P-1")["source"], "custom-to-proj")
        self.assertNotIn("P-2", ids)                       # broken: skipped, and the notes say so
        self.assertTrue(any("P-2" in n and n.endswith("skipped") for n in notes))
        self.assertTrue(next(q for q in qs if q["id"] == "10c")["blocking"])
        self.assertNotIn("10d", ids)                       # off with a reason
        self.assertIn("10e", ids)                          # off with too short a reason stays on
        self.assertEqual(len(questions.load(MACHINE_DIR)), 49)  # the core itself never changes

    def test_setups_apply_by_repo_or_by_name(self):
        self.setup_file("a", "", repos=["owner/x"])
        self.setup_file("b", "")
        self.assertEqual(custom.for_repo("owner/x"), ["a"])
        self.assertEqual(custom.for_repo("owner/x", ["b"]), ["a", "b"])
        self.assertEqual(custom.for_repo("owner/y"), [])
        with self.assertRaises(base.ReviewError):
            custom.for_repo("owner/y", ["nope"])

    def test_new_makes_a_usable_setup_and_check_refuses_broken_entries(self):
        path = custom.new("proj", ["owner/x"])
        self.assertEqual(custom.repos("proj"), ["owner/x"])
        self.assertEqual(custom.check("proj", MACHINE_DIR), [])  # the template alone is usable
        for bad in (lambda: custom.new("proj"), lambda: custom.new("Bad Name"), lambda: custom.new("ok", ["not-a-repo"])):
            with self.assertRaises(base.ReviewError):
                bad()
        with open(os.path.join(path, "questions.toml"), "a") as handle:
            handle.write('\n[[question]]\nid = "P-9"\nask = "A sub-topic with no applies field."\nany_of = ["cite"]\n')
        self.assertTrue(custom.check("proj", MACHINE_DIR))
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(cli.main(["custom", "check", "proj"]), base.GATE)
            self.assertEqual(cli.main(["custom", "list"]), base.OK)
        self.assertIn("P-9", said.getvalue())

    def test_a_review_uses_the_setups_for_its_repo(self):
        repo, base_sha, head = make_calc_repo(self.tmp, "def add(a, b):\n    return a + b\n")
        self.setup_file("proj", '[[question]]\nid = "P-1"\ngroup = "Claim"\nafter = "1b"\n'
                                'ask = "Does the commit say which issue it closes?"\nany_of = ["quote"]\n'
                                'applies = ["always"]\nblocking = false\n', repos=["local/repo"])
        with self.assertRaises(base.ReviewError):  # an unknown --with stops before anything is made
            engine.start(repo, head, base_sha, background=False, with_=["nope"])
        self.assertEqual(engine.Repo(repo).reviews(), [])
        with contextlib.redirect_stdout(io.StringIO()):
            out = engine.start(repo, head, base_sha, background=False)
        self.assertIn("custom setups: proj", out)
        r, run = engine.Repo(repo).reviews()[-1]
        r.update(lambda run: [q.update(status="fine") for q in run["questions"] if q["group"] == "Bugs"])
        self.assertIn("P-1 · not blocking · from custom-to-proj", engine.next_question(repo, r.name))
        self.assertEqual(run["custom"], ["proj"])

# ---------------------------------------------------------------- answer checks


class AnswerTests(Home):
    def setUp(self):
        super().setUp()
        self.head = os.path.join(self.tmp, "head")
        self.base = os.path.join(self.tmp, "base")
        write(self.head, {"src/a.py": "one\ntwo\nthree\n"})
        write(self.base, {"src/a.py": "one\n"})
        self.records = []
        self.tampered = set()

    def rec(self, q, on, cmd, exit_code=0):
        n = len(self.records) + 1
        self.records.append({"id": n, "q": q, "on": on, "cmd": cmd, "exit": exit_code, "timed_out": False,
                             "state": "done", "log": f"r{n}", "sha256": "x"})
        return f"r{n}"

    def ctx(self, lists=None, facts_=None, commands=None, answered=()):
        return answers.Context(self.records, "Fix the parser so empty input is an error\n\nIt returned null before.",
                               self.head, self.base, lists or {}, facts_ or {}, commands or {},
                               lambda r: r["log"] not in self.tampered, answered)

    REASON = "The cited line shows the change does exactly what the description promises."

    def check(self, q, ans, **kw):
        q = dict({"id": "Q", "ask": "Question?", "applies": ["always"]}, **q)
        return answers.check(q, dict({"verdict": "fine", "reason": self.REASON}, **ans), self.ctx(**kw))

    def test_quote_must_be_in_the_pr_text(self):
        self.assertEqual(self.check({"proof": ["quote"]}, {"quotes": ["empty input is an error"]}), [])
        self.assertTrue(self.check({"proof": ["quote"]}, {"quotes": ["makes it twice as fast"]}))

    def test_a_bug_found_in_one_file_does_not_end_the_reading(self):
        q = {"proof": ["list"], "list": "prod_files", "item_ref": "any", "cover_all": True}
        lists = {"prod_files": ["src/a.py", "src/b.py"]}
        bug = {"verdict": "problem", "cites": ["src/a.py:2"], "fix": "Check for empty input before reading the second line."}
        self.assertTrue(self.check(q, bug, lists=lists))  # one bug filed, the other file never read
        whole = dict(bug, items={"src/a.py": "problem: empty input breaks src/a.py:2",
                                 "src/b.py": "fine: its one call into src/a.py:3 is right"})
        self.assertEqual(self.check(q, whole, lists=lists), [])
        other = {k: v for k, v in q.items() if k != "cover_all"}
        self.assertEqual(self.check(other, bug, lists=lists), [])  # other list questions keep the old rule


    def test_cite_must_point_at_a_real_line(self):
        self.assertEqual(self.check({"proof": ["cite"]}, {"cites": ["src/a.py:3"]}), [])
        self.assertTrue(self.check({"proof": ["cite"]}, {"cites": ["src/a.py:9"]}))
        self.assertTrue(self.check({"proof": ["cite"]}, {"cites": ["base:src/a.py:3"]}))  # main has one line
        self.assertTrue(self.check({"proof": ["cite"]}, {"cites": ["../../etc/passwd:1"]}))

    def test_min_cites(self):
        q = {"proof": ["cite"], "min_cites": 2}
        self.assertTrue(self.check(q, {"cites": ["src/a.py:1"]}))
        self.assertEqual(self.check(q, {"cites": ["src/a.py:1", "src/a.py:2"]}), [])

    def test_acceptance_run_must_pass_on_the_pr_and_fail_on_main(self):
        q = {"proof": ["run"], "runs": {"head": "pass", "base": "fail"}}
        good = [self.rec("Q", "head", "make check", 0), self.rec("Q", "base", "make check", 1)]
        self.assertEqual(self.check(q, {"runs": good}), [])
        both_pass = [self.rec("Q", "head", "make check", 0), self.rec("Q", "base", "make check", 0)]
        self.assertTrue(self.check(q, {"runs": both_pass}))
        head_fails = [self.rec("Q", "head", "make check", 1), self.rec("Q", "base", "make check", 1)]
        self.assertTrue(self.check(q, {"runs": head_fails}))

    def test_a_failure_that_main_shares_is_not_the_prs(self):
        q = {"proof": ["run"], "runs": {"head": "pass_unless_base_fails"}, "commands": ["test"]}
        cmds = {"test": "make test"}
        shared = [self.rec("Q", "head", "make test", 1), self.rec("Q", "base", "make test", 1)]
        self.assertEqual(self.check(q, {"runs": shared}, commands=cmds), [])
        broke = [self.rec("Q", "head", "make test", 1), self.rec("Q", "base", "make test", 0)]
        self.assertTrue(self.check(q, {"runs": broke}, commands=cmds))

    def test_the_repos_command_must_be_run_exactly(self):
        q = {"proof": ["run"], "runs": {"head": "pass_unless_base_fails"}, "commands": ["test"]}
        cmds = {"test": "make test"}
        self.assertTrue(self.check(q, {"runs": [self.rec("Q", "head", "make test-quick", 0)]}, commands=cmds))
        self.assertEqual(self.check(q, {"runs": [self.rec("Q", "head", "make test", 0)]}, commands=cmds), [])

    def test_search_must_be_a_search_command(self):
        q = {"proof": ["search"]}
        self.assertEqual(self.check(q, {"runs": [self.rec("Q", "head", "rg -n parse src")]}), [])
        self.assertTrue(self.check(q, {"runs": [self.rec("Q", "head", "cat src/a.py")]}))

    def test_a_run_from_another_question_counts_only_when_declared_reused(self):
        q = {"proof": ["run"]}
        other = self.rec("3a", "head", "make check")
        self.assertTrue(self.check(q, {"runs": [other]}, answered={"3a"}))         # not declared
        self.assertEqual(self.check(q, {"reused": [other]}, answered={"3a"}), [])  # declared, from an answered sub-topic
        self.assertTrue(self.check(q, {"reused": [other]}, answered=set()))         # its question is not answered yet
        hard = self.rec(answers.HARD, "head", "make test")
        self.assertEqual(self.check(q, {"reused": [hard]}), [])                     # the hard checks can always be reused
        self.assertTrue(self.check(q, {"runs": ["r99"]}))

    def test_a_run_whose_output_changed_is_refused(self):
        ref = self.rec("Q", "head", "make")
        self.assertEqual(self.check({"proof": ["run"]}, {"runs": [ref]}), [])
        self.tampered.add(ref)
        self.assertTrue(self.check({"proof": ["run"]}, {"runs": [ref]}))

    def test_every_list_item_needs_a_verdict(self):
        q = {"proof": ["list"], "list": "new_units"}
        lists = {"new_units": ["src/a.py: parse (used in 2 other files)", "src/a.py: Helper (used in 0 other files)"]}
        full = {k: "needed: the parser is the change itself" for k in lists["new_units"]}
        self.assertEqual(self.check(q, {"items": full}, lists=lists), [])
        partial = dict(list(full.items())[:1])
        self.assertTrue(self.check(q, {"items": partial}, lists=lists))
        extra = dict(full, **{"something else": "fine: not on the list at all"})
        self.assertTrue(self.check(q, {"items": extra}, lists=lists))

    def test_reuse_items_must_name_a_search_run(self):
        q = {"proof": ["list", "search"], "list": "new_units", "item_ref": "search"}
        lists = {"new_units": ["src/a.py: parse (used in 2 other files)"]}
        search = self.rec("Q", "head", "rg -n 'def parse' .")
        good = {"items": {lists["new_units"][0]: f"keep: nothing like it exists, see {search}"}, "runs": [search]}
        self.assertEqual(self.check(q, good, lists=lists), [])
        bad = {"items": {lists["new_units"][0]: "keep: nothing like it exists here"}, "runs": [search]}
        self.assertTrue(self.check(q, bad, lists=lists))

    def test_vague_or_short_reasons_are_refused(self):
        self.assertTrue(self.check({"proof": ["cite"]}, {"cites": ["src/a.py:1"], "reason": "too short"}))
        self.assertTrue(self.check({"proof": ["cite"]}, {"cites": ["src/a.py:1"],
                                                         "reason": "This should work because the code looks fine to me overall."}))

    def test_a_problem_needs_proof_and_a_fix(self):
        fix = "Return an error for empty input instead of null."
        self.assertTrue(self.check({"proof": ["cite"]}, {"verdict": "problem", "fix": fix}))               # no proof
        self.assertTrue(self.check({"proof": ["cite"]}, {"verdict": "problem", "cites": ["src/a.py:2"]}))  # no fix
        self.assertEqual(self.check({"proof": ["cite"]}, {"verdict": "problem", "cites": ["src/a.py:2"], "fix": fix}), [])

    def test_a_light_fine_answer_needs_one_of_its_kinds(self):
        q = {"any_of": ["cite", "run"]}
        self.assertTrue(self.check(q, {}))                                             # a reason alone is not enough
        self.assertTrue(self.check(q, {"quotes": ["empty input is an error"]}))        # proof, but not a kind it names
        self.assertEqual(self.check(q, {"cites": ["src/a.py:1"]}), [])

    def test_key_sub_topics_keep_their_full_proof(self):
        core = {q["id"]: q for q in questions.load(MACHINE_DIR)}
        self.assertTrue(self.check(core["3a"], {"cites": ["src/a.py:1"]}))  # the acceptance check needs its runs
        runs = [self.rec("3a", "head", "make check", 0), self.rec("3a", "base", "make check", 1)]
        self.assertEqual(self.check(core["3a"], {"runs": runs}), [])
        self.assertEqual(self.check(core["3b"], {"cites": ["src/a.py:1"]}), [])  # a light one takes one cite

    def test_only_some_questions_allow_not_applicable(self):
        self.assertTrue(self.check({"proof": ["cite"]}, {"verdict": "not_applicable", "cites": ["src/a.py:1"]}))
        self.assertEqual(self.check({"proof": ["cite"], "agent_na": True}, {"verdict": "not_applicable", "cites": ["src/a.py:1"]}), [])
        self.assertTrue(self.check({"proof": ["cite"], "agent_na": True}, {"verdict": "not_applicable"}))

    def test_structural_change_needs_two_mermaid_diagrams(self):
        q = {"proof": ["quote"], "mermaid": True}
        ans = {"quotes": ["empty input is an error"]}
        self.assertTrue(self.check(q, ans, facts_={"structural_change": True, "mermaid_blocks": 0}))
        self.assertEqual(self.check(q, ans, facts_={"structural_change": True, "mermaid_blocks": 2}), [])
        self.assertEqual(self.check(q, ans, facts_={"structural_change": False, "mermaid_blocks": 0}), [])

    def test_a_run_that_was_cut_off_shows_nothing(self):
        q = {"proof": ["run"], "runs": {"head": "finished"}}
        self.assertEqual(self.check(q, {"runs": [self.rec("Q", "head", "make e2e", 1)]}), [])  # finished, any result
        cut = self.rec("Q", "head", "make e2e", -9)
        self.records[-1]["timed_out"] = True
        self.assertTrue(self.check(q, {"runs": [cut]}))

    def test_hostile_input_and_hangs_need_a_try_on_the_pr(self):
        core = {q["id"]: q for q in questions.load(MACHINE_DIR)}
        for qid in ("6a", "6c"):
            self.assertTrue(self.check(core[qid], {"cites": ["src/a.py:1"]}), qid)  # reading the code is not enough
            self.assertTrue(self.check(core[qid], {"runs": [self.rec(qid, "base", "./probe", 0)]}), qid)  # main is not the PR
            self.assertEqual(self.check(core[qid], {"runs": [self.rec(qid, "head", "./probe", 1)]}), [], qid)  # a probe that shows a bug counts

    def test_repeat_needs_enough_runs(self):
        q = {"proof": ["run"], "runs": {"head": "any"}, "repeat": 2}
        self.assertTrue(self.check(q, {"runs": [self.rec("Q", "head", "make test")]}))
        self.assertEqual(self.check(q, {"runs": [self.rec("Q", "head", "make test"), self.rec("Q", "head", "make test")]}), [])

    def test_unknown_fields_are_refused(self):
        self.assertTrue(self.check({"proof": ["cite"]}, {"cites": ["src/a.py:1"], "confidence": "high"}))


# ---------------------------------------------------------------- facts


class FactTests(Home):
    def compute(self, before, after, message="change", deleted=(), body=""):
        repo, base, head = make_repo(self.tmp, before, after, message, deleted)
        active = packs.detect(packs.load_all(MACHINE_DIR), repo, list(before) + list(after))
        pr = {"title": message, "body": body, "labels": [], "commits": [message]}
        change = facts.Change(repo, base, head, repo, repo, pr, active)
        return facts.compute(change)

    def test_docs_only_is_not_a_code_change(self):
        found, _ = self.compute({"README.md": "a\n"}, {"README.md": "b\n"})
        self.assertFalse(found["code_changed"])

    def test_code_change_and_fix(self):
        found, lists = self.compute({"calc.py": "def add(a, b):\n    return a - b\n"},
                                    {"calc.py": "def add(a, b):\n    return a + b\n"}, message="fix: add sums")
        self.assertTrue(found["code_changed"])
        self.assertTrue(found["bug_fix"])
        self.assertEqual(lists["changed_files"], ["calc.py (M)"])
        self.assertEqual(lists["prod_files"], ["calc.py"])

    def test_the_bug_pass_lists_product_files_only(self):
        _, lists = self.compute({"a.py": "x = 1\n", "tests/test_a.py": "x\n"}, {"a.py": "x = 2\n", "tests/test_a.py": "y\n"})
        self.assertEqual(lists["prod_files"], ["a.py"])
        self.assertEqual(len(lists["changed_files"]), 2)

    def test_removing_a_lock_is_a_concurrency_change(self):
        found, _ = self.compute({"s.py": "def stop(s):\n    s.mutex.acquire()\n    running = s.running\n    s.mutex.release()\n"
                                         "    return running\n"},
                                {"s.py": "def stop(s):\n    return s.running\n"})
        self.assertTrue(found["concurrency"])

    def test_code_next_to_a_lock_is_concurrent_code(self):
        locked = "import threading\nmutex = threading.Lock()\n\ndef bump(state):\n    with mutex:\n        state.n += 1\n"
        found, _ = self.compute({"s.py": locked}, {"s.py": locked + "\ndef read(state):\n    return state.n\n"})
        self.assertTrue(found["concurrency"])

    def test_code_far_from_any_lock_is_not_concurrent_code(self):
        locked = "import threading\nmutex = threading.Lock()\n\ndef bump(state):\n    with mutex:\n        state.n += 1\n"
        far = locked + "".join(f"\nv{i} = {i}" for i in range(40))  # the same change, 40 lines from the lock
        found, _ = self.compute({"s.py": far}, {"s.py": far + "\ndef read(state):\n    return state.n\n"})
        self.assertFalse(found["concurrency"])

    def test_a_feature_is_not_a_fix(self):
        found, _ = self.compute({"calc.py": "x = 1\n"}, {"calc.py": "x = 1\ny = 2\n"}, message="Add y")
        self.assertFalse(found["bug_fix"])

    def test_new_units_and_their_uses(self):
        found, lists = self.compute(
            {"app.py": "def main():\n    return 1\n"},
            {"app.py": "from util_mod import parse_input\n\ndef main():\n    return parse_input('x')\n",
             "util_mod.py": "def parse_input(text):\n    return text\n"})
        self.assertTrue(found["new_units"])
        self.assertTrue(found["parser"])
        self.assertIn("util_mod.py (new file)", lists["new_units"])
        self.assertIn("util_mod.py: parse_input (used in 1 other files)", lists["new_units"])

    def test_callers_of_a_changed_shared_function_leave_out_tests(self):
        found, lists = self.compute(
            {"lib.py": "def area(w, h):\n    return w * h\n", "use.py": "from lib import area\nprint(area(1, 2))\n",
             "tests/test_lib.py": "from lib import area\n"},
            {"lib.py": "def area(w, h):\n    return abs(w * h)\n"})
        self.assertTrue(found["shared_function_changed"])
        self.assertTrue(any(c.startswith("area <- use.py:") for c in lists["callers"]))
        self.assertFalse(any("tests/" in c for c in lists["callers"]))

    def test_dependency_and_claim_and_secret(self):
        found, lists = self.compute({"package.json": "{}\n", "a.js": "x\n"},
                                    {"package.json": '{"dependencies": {"left-pad": "1.0.0"}}\n',
                                     "a.js": 'const api_key = "abcd1234efgh5678";\n'},
                                    body="This makes startup 30% faster.")
        self.assertTrue(found["deps_changed"])
        self.assertTrue(found["claim_in_description"])
        self.assertEqual(lists["secret_like"], ["a.js:1"])

    def test_no_claim_without_claim_words(self):
        found, lists = self.compute({"a.py": "x = 1\n"}, {"a.py": "x = 2\n"}, body="Rename a variable.")
        self.assertFalse(found["claim_in_description"])
        self.assertEqual(lists["secret_like"], [])

    def test_practice_flags(self):
        _, lists = self.compute({"a.py": "x = 1\n"},
                                {"a.py": "x = 1\n\ndef wait(fast: bool):\n    # TODO make this better\n    return 3000\n"})
        flags = "\n".join(lists["practice_flags"])
        self.assertIn("GP-6", flags)    # 3000 written into the code
        self.assertIn("GP-16", flags)   # a true/false argument
        self.assertIn("GP-17", flags)   # a TODO with no owner

    def test_no_practice_flags_for_clean_code(self):
        _, lists = self.compute({"a.py": "x = 1\n", "b.py": "from a import double\n"},
                                {"a.py": "x = 1\n\ndef double(value):\n    return value * 2\n"})
        self.assertFalse([f for f in lists["practice_flags"] if not f.startswith("GP-6")])

    def test_structural_change_by_new_folder(self):
        found, _ = self.compute({"a.py": "x = 1\n"}, {"engine/core.py": "def run():\n    return 1\n"})
        self.assertTrue(found["structural_change"])

    def test_new_folder_of_tests_only_is_not_structural(self):
        found, _ = self.compute({"a.py": "x = 1\n"}, {"a.py": "x = 2\n", "tests/models/check_a.py": "assert True\n"})
        self.assertFalse(found["structural_change"])

    def test_size_over_the_limit_adds_an_item(self):
        _, lists = self.compute({"a.py": "x = 1\n"}, {"a.py": "".join(f"v{i} = {i}\n" for i in range(450))})
        self.assertTrue(any(item.startswith("(size)") for item in lists["scope_files"]))


class SmallFactTests(Home):
    def test_small_change_has_no_size_item(self):
        repo, base, head = make_repo(self.tmp, {"a.py": "x = 1\n"}, {"a.py": "x = 2\n"}, "change")
        change = facts.Change(repo, base, head, repo, repo, {"title": "", "body": "", "commits": []},
                              packs.detect(packs.load_all(MACHINE_DIR), repo, ["a.py"]))
        _, lists = facts.compute(change)
        self.assertFalse(any(item.startswith("(size)") for item in lists["scope_files"]))

    def test_python_without_pytest_uses_unittest(self):
        root = os.path.join(self.tmp, "r")
        write(root, {"pyproject.toml": "[project]\nname = 'x'\n"})
        active = packs.detect(packs.load_all(MACHINE_DIR), root, [])
        self.assertEqual(packs.commands(active, root)["test"], "python3 -m unittest discover -q")
        write(root, {"pyproject.toml": "[tool.pytest.ini_options]\n"})
        self.assertEqual(packs.commands(active, root)["test"], "python3 -m pytest -q")

    def test_the_repos_own_language_picks_the_commands(self):
        root = os.path.join(self.tmp, "z")
        write(root, {"build.zig": "// build\n", "scripts/tool.py": "print(1)\n"})
        active = packs.detect(packs.load_all(MACHINE_DIR), root, ["scripts/tool.py"])  # the change touches Python only
        self.assertIn("zig build test --summary all", packs.commands(active, root)["test"])
        bare = os.path.join(self.tmp, "p")
        write(bare, {"tool.py": "print(1)\n"})  # no marker at all: the touched language is all there is
        self.assertEqual(packs.commands(packs.detect(packs.load_all(MACHINE_DIR), bare, ["tool.py"]), bare)["test"],
                         "python3 -m unittest discover -q")


# ---------------------------------------------------------------- full runs


CALC = "def add(a, b):\n    return a - b\n"
TEST = ("import unittest\nfrom calc import add\n\n\nclass AddTests(unittest.TestCase):\n"
        "    def test_add_sums(self):\n        self.assertEqual(add(2, 3), 5)\n")
CHECK = "python3 -c 'from calc import add; assert add(2, 3) == 5 and add(-2, -3) == -5'"


class Agent:
    """A scripted agent: it answers each area with the proof each sub-topic asks for."""

    def __init__(self, test, repo, ans_dir, name):
        self.t, self.repo, self.ans_dir, self.name = test, repo, ans_dir, name

    def run(self, qid, on, cmd):
        out = engine.run_command(self.repo, self.name, qid, on, cmd)
        return re.match(r"r(\d+)", out).group(0), "passed" in out.split("\n")[0]

    def state(self):
        return engine.Repo(self.repo).find(self.name).read()

    def build(self, run, q):
        qid = q["id"]
        ans = {"verdict": "fine", "reason": "Checked directly against the code and the recorded runs for this sub-topic."}
        kinds = set(q.get("proof", [])) | set(q.get("any_of", []))
        with open(os.path.join(run["dir"], "pr.txt")) as handle:
            pr = handle.read()
        if "quote" in kinds:
            ans["quotes"] = [pr.split("\n")[0][:30]]
        if "cite" in kinds:
            ans["cites"] = ["calc.py:1", "calc.py:2"]
        if "steps" in kinds:
            ans["steps"] = "Run the check that adds 2 and 3 and also -2 and -3; both sums must be right."
        if "link" in kinds:
            ans["links"] = ["https://docs.python.org/3/library/operator.html"]
        runs, search = [], None
        if "search" in kinds or q.get("item_ref") == "search":
            search, _ = self.run(qid, "head", "grep -rn add .")
            runs.append(search)
        want = q.get("runs", {})
        if "run" in kinds or want:
            cmd = CHECK if want.get("base") == "fail" else "python3 -c 'import calc'"
            ref, ok = self.run(qid, "head", cmd)
            runs.append(ref)
            if "base" in want or not ok:
                runs.append(self.run(qid, "base", cmd)[0])
            for _ in range(q.get("repeat", 1) - 1):
                runs.append(self.run(qid, "head", cmd)[0])
        if runs:
            ans["runs"] = runs
        if q.get("list"):
            items = engine._lists(run).get(q["list"], [])
            ans["items"] = {i: f"fine: checked at calc.py:1 {search or ''}".strip() for i in items}
        elif q.get("agent_list"):
            ans["items"] = {"negative numbers": "covered by the acceptance check at calc.py:2"}
        if q.get("agent_na") and "cite" in kinds:
            ans["cites"] = ["calc.py:1"]
        return ans

    def hand_in(self, answers_):
        path = os.path.join(self.ans_dir, f"a{len(os.listdir(self.ans_dir))}.json")
        with open(path, "w") as handle:
            json.dump(answers_, handle)
        return engine.answer(self.repo, self.name, path)

    def group(self):
        """Answers the current area. Returns the text after it, or None when the review is over."""
        run = self.state()
        group = engine._group(run)
        if not group:
            # Only the script's own checks are left: `next` waits for them and writes the verdict.
            return engine.next_question(self.repo, self.name) if engine._script_open(run) else None
        given = {q["id"]: self.build(run, q) for q in group}
        try:
            return self.hand_in(given)
        except engine.Refused as err:
            # A "fine" the proof does not hold up is refused; say what is true instead.
            refused = re.findall(r"^(\d+[a-z]):", str(err), re.M)
            fixed = {qid: dict(given[qid], verdict="problem",
                               reason="The recorded runs show this is not true for the PR, so it is a problem here.",
                               fix="Make add return the sum for every input, negative numbers too.")
                     for qid in refused}
            return self.hand_in(fixed)


def make_calc_repo(tmp, fixed_calc, test_after=TEST):
    return make_repo(tmp, {"calc.py": CALC, "tests/__init__.py": "", "tests/test_calc.py": TEST.replace("5)", "-1)")},
                     {"calc.py": fixed_calc, "tests/test_calc.py": test_after}, "Fix add so it returns the sum")


class FullRunTests(Home):
    def run_review(self, fixed_calc, test_after=TEST):
        repo, base, head = make_calc_repo(self.tmp, fixed_calc, test_after)
        with contextlib.redirect_stdout(io.StringIO()):
            out = engine.start(repo, head, base, background=False)
        name = re.match(r"review (\S+) started", out).group(1)
        ans_dir = os.path.join(self.tmp, "answers")
        os.makedirs(ans_dir)
        agent, last = Agent(self, repo, ans_dir, name), ""
        with contextlib.redirect_stdout(io.StringIO()):
            for _ in range(40):
                text = agent.group()
                if text is None:
                    break
                last = text
        return repo, last, engine.Repo(repo).find(name).read()

    def status(self, run, qid):
        return next(q["status"] for q in run["questions"] if q["id"] == qid)

    def test_a_real_fix_delivers(self):
        repo, last, run = self.run_review("def add(a, b):\n    return a + b\n")
        self.assertIn("Verdict: DELIVERS (not checked: 2a)", last)
        self.assertTrue(os.path.isfile(os.path.join(run["dir"], "report.md")))
        self.assertTrue(run["dir"].startswith(self.home))  # the review's files are in REVIEW_HOME
        self.assertFalse(os.path.isdir(run["head_wt"]) or os.path.isdir(run["base_wt"]))  # its worktrees are gone
        self.assertEqual(self.status(run, "3a"), "fine")
        self.assertEqual(run["questions"][[q["id"] for q in run["questions"]].index("2b")]["answer"]["by"], "script")

    def test_a_planted_bug_is_found_by_running_the_check(self):
        # Correct for 2 + 3, wrong for negative numbers: the PR's own test passes, the acceptance check does not.
        repo, last, run = self.run_review("def add(a, b):\n    return abs(a) + abs(b)\n")
        self.assertIn("Verdict: DOES NOT DELIVER", last)
        self.assertEqual(self.status(run, "3a"), "problem")
        with open(os.path.join(run["dir"], "report.md")) as handle:
            self.assertIn("Make add return the sum for every input", handle.read())  # the fix reaches the report

    def test_a_test_the_pr_breaks_fails_the_hard_checks(self):
        broken = TEST.replace("5)", "6)")  # main's test passes, the PR's fails
        repo, last, run = self.run_review("def add(a, b):\n    return a + b\n", broken)
        self.assertEqual(self.status(run, "2b"), "problem")
        self.assertIn("Verdict: DOES NOT DELIVER", last)

    def test_a_newly_skipped_test_fails_the_hard_checks(self):
        skipped = TEST.replace("    def test_add_sums", "    @unittest.skip('later')\n    def test_add_sums")
        repo, last, run = self.run_review("def add(a, b):\n    return a + b\n", skipped)
        self.assertEqual(self.status(run, "2b"), "problem")
        self.assertIn("newly skipped", run["questions"][[q["id"] for q in run["questions"]].index("2b")]["answer"]["reason"])

    def test_areas_order_caps_tamper_and_abandon(self):
        repo, base, head = make_calc_repo(self.tmp, "def add(a, b):\n    return a + b\n")
        with contextlib.redirect_stdout(io.StringIO()):
            engine.start(repo, head, base, background=False)
        r = engine.Repo(repo).reviews()[-1][0]
        good = {"verdict": "fine", "reason": "The commit message says add must return the sum of its inputs.",
                "quotes": ["Fix add so it returns the sum"]}
        path = os.path.join(self.tmp, "a.json")
        with contextlib.redirect_stdout(io.StringIO()):
            search = re.match(r"r\d+", engine.run_command(repo, r.name, "0b", "head", "grep -rn 'a - b' .")).group(0)
        with open(path, "w") as handle:  # the bug pass comes first, and a sub-topic of a later area waits for it
            json.dump({"0a": {"verdict": "fine", "reason": "Read the whole change to add and found nothing wrong in it.",
                              "items": {"calc.py": "fine: the sum at calc.py:2 is right for every input"}},
                       "0b": {"verdict": "fine", "reason": "Searched for the old subtraction; no other place still has it.",
                              "runs": [search]},
                       "1a": good}, handle)
        with self.assertRaises(engine.Refused) as refused:
            engine.answer(repo, r.name, path)
        self.assertIn("1a: not an open sub-topic of the current area", str(refused.exception))
        self.assertEqual([q["status"] for q in r.read()["questions"] if q["group"] == "Bugs"], ["fine", "fine"])
        with open(path, "w") as handle:  # a good answer for 1a, and one for a sub-topic of a later area
            json.dump({"1a": good, "3b": dict(good, cites=["calc.py:1", "calc.py:2"])}, handle)
        with self.assertRaises(engine.Refused) as refused:
            engine.answer(repo, r.name, path)
        self.assertIn("3b: not an open sub-topic of the current area", str(refused.exception))
        statuses = {q["id"]: q["status"] for q in r.read()["questions"]}
        self.assertEqual(statuses["1a"], "fine")      # the accepted answer stays
        self.assertEqual(statuses["8d"], engine.NA)   # no dependency file changed, so it is not asked
        with self.assertRaises(engine.Refused):       # runs only for an open sub-topic of the current area
            engine.run_command(repo, r.name, "3a", "head", "true")
        with self.assertRaises(engine.Refused):       # the same change cannot be opened twice
            engine.start(repo, head, base, background=False)
        os.environ["TMUX"] = "/tmp/tmux-test,1,0"     # a run must not reach the agent's terminal session
        with contextlib.redirect_stdout(io.StringIO()):
            outs = [engine.run_command(repo, r.name, "1b", "head", "env") for _ in range(engine.MAX_RUNS)]
        with open(re.search(r"Full output: (\S+)", outs[0]).group(1)) as handle:
            self.assertNotIn("TMUX=", handle.read())
        with self.assertRaises(engine.Refused):       # past the cap without a reason
            engine.run_command(repo, r.name, "1b", "head", "true")
        with contextlib.redirect_stdout(io.StringIO()):
            engine.run_command(repo, r.name, "1b", "head", "true", reason="the first runs used the wrong folder")
        run = r.read()
        self.assertEqual(run["records"][-1]["reason"], "the first runs used the wrong folder")
        with open(next(x for x in run["records"] if x["q"] == "1b")["log"], "a") as handle:
            handle.write("edited\n")
        self.assertTrue(engine._verdict(r.read())[0].startswith("INVALID"))
        self.assertIn("worktrees removed", engine.abandon(repo, r.name, "test is done with it"))
        self.assertFalse(os.path.isdir(run["head_wt"]))
        self.assertIn("ABANDONED", engine.status(repo))

    def test_two_reviews_run_side_by_side(self):
        repo, base, head = make_calc_repo(self.tmp, "def add(a, b):\n    return a + b\n")
        write(repo, {"calc.py": "def add(a, b):\n    return b + a\n"})
        git(repo, "commit", "-qam", "Fix add so it returns the sum, the other way round")
        other = git(repo, "rev-parse", "HEAD")
        with contextlib.redirect_stdout(io.StringIO()):
            engine.start(repo, head, base, background=False)
            engine.start(repo, other, base, background=False)
        one, two = [review for review, _ in engine.Repo(repo).reviews()]
        self.assertNotEqual(one.name, two.name)
        one.update(lambda run: [q.update(status="fine") for q in run["questions"] if q["group"] in ("Bugs", "Claim")])
        self.assertIn("Area 1 of", engine.next_question(repo, two.name))  # the other review is where it was
        self.assertNotIn("Area 1 of", engine.next_question(repo, one.name))
        listed = engine.status(repo)
        self.assertIn(one.name, listed)
        self.assertIn(two.name, listed)
        with self.assertRaises(engine.ReviewError):  # a name that is not a review
            engine.next_question(repo, "nope")

    def start_calc(self, fixed="def add(a, b):\n    return a + b\n", test_after=TEST):
        repo, base, head = make_calc_repo(self.tmp, fixed, test_after)
        with contextlib.redirect_stdout(io.StringIO()):
            engine.start(repo, head, base, background=False)
        return repo, engine.Repo(repo).reviews()[-1][0]

    def answer_all_but_the_script(self, r):
        r.update(lambda run: [q.update(status="fine", answer={"reason": "set by the test"})
                                 for q in run["questions"] if q["status"] == engine.OPEN and not q.get("script")])

    def test_a_slow_run_is_cut_off_at_the_sub_topics_limit(self):
        repo, r = self.start_calc()
        r.update(lambda run: [q.update(status="fine") for q in run["questions"] if q["group"] in ("Bugs", "Claim")])
        r.update(lambda run: [q.update(max_seconds=1) for q in run["questions"] if q["id"] == "3d"])
        with contextlib.redirect_stdout(io.StringIO()) as said:
            engine.run_command(repo, r.name, "3d", "head", "sleep 3")
        self.assertIn("cut off after 1 s", said.getvalue())
        self.assertTrue(r.read()["records"][-1]["timed_out"])
        with contextlib.redirect_stdout(io.StringIO()):
            engine.run_command(repo, r.name, "3d", "head", "sleep 3", reason="this suite is the only one that reaches the change")
        self.assertTrue(r.read()["records"][-1]["timed_out"])  # the agent's reason does not lift it

    def test_one_run_at_a_time(self):
        repo, r = self.start_calc()
        r.update(lambda run: [q.update(status="fine") for q in run["questions"] if q["group"] in ("Bugs", "Claim")])
        r.update(lambda run: run["records"].append({"id": len(run["records"]) + 1, "q": "3a", "on": "head", "cmd": "sleep 99",
                                                       "state": "running", "pid": os.getpid(), "log": "", "exit": None,
                                                       "seconds": None, "timed_out": False, "sha256": ""}))
        with self.assertRaises(engine.Refused):  # a run of the agent's is still going
            engine.run_command(repo, r.name, "3d", "head", "true")
        r.update(lambda run: run["records"][-1].update(pid=2 ** 22 + 7))  # its process is gone
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIn("passed", engine.run_command(repo, r.name, "3d", "head", "true"))

    def test_the_agent_does_not_wait_on_the_hard_checks(self):
        repo, r = self.start_calc()
        r.update(lambda run: [q.update(status="fine") for q in run["questions"] if q["group"] in ("Bugs", "Claim")])
        run = r.read()
        self.assertEqual(engine._group(run)[0]["group"], "Does it work")  # the hard checks are still pending
        self.assertTrue(all(x["state"] == "pending" for x in engine._hard(run)))

    def test_test_suites_take_turns(self):
        slow = TEST.replace("    def test_add_sums(self):\n", "    def test_add_sums(self):\n        import time; time.sleep(1.5)\n")
        repo, base, head = make_repo(self.tmp, {"calc.py": CALC, "tests/__init__.py": "", "tests/test_calc.py": slow.replace("add(2, 3), 5)", "add(2, 3), -1)")},
                                     {"calc.py": "def add(a, b):\n    return a + b\n", "tests/test_calc.py": slow},
                                     "Fix add so it returns the sum")  # both sides' suites take over a second
        with contextlib.redirect_stdout(io.StringIO()):
            engine.start(repo, head, base, background=False)
        r = engine.Repo(repo).reviews()[-1][0]
        with contextlib.redirect_stdout(io.StringIO()):
            engine.hard_checks(repo, r.name)
        tests = [x for x in engine._hard(r.read()) if x["role"] == "test"]
        self.assertEqual(len(tests), 2)
        # Whichever ran first, the later one began after the earlier one ended (times are to the second).
        self.assertGreaterEqual(max(x["started"] for x in tests), min(x["ended"] for x in tests))
        self.assertTrue(all(x["exit"] == 0 for x in tests), tests)  # both suites really ran their slow test

    def write_runner(self, runner):
        os.makedirs(self.home, exist_ok=True)
        with open(os.path.join(self.home, "runner.json"), "w") as handle:
            json.dump(runner, handle)

    def test_a_remote_runner_runs_the_hard_checks(self):
        released = os.path.join(self.tmp, "released")
        # A runner that marks its output with its owner variable, then runs the check it was given.
        self.write_runner({"prefix": ["sh", "-c", 'echo via-runner owner=$RUNNER_OWNER; exec sh -c "$1"', "runner"],
                           "done": ["sh", "-c", "echo released >> " + shlex.quote(released)],
                           "env": {"RUNNER_OWNER": "review-{review}"}})
        repo, last, run = self.run_review("def add(a, b):\n    return a + b\n")
        self.assertIn("Verdict: DELIVERS", last)
        hard = [x for x in run["records"] if x["q"] == answers.HARD]
        self.assertTrue(hard and all(x["exit"] == 0 for x in hard), hard)
        for rec in hard:
            with open(rec["log"]) as handle:
                self.assertIn("via-runner owner=review-" + os.path.basename(run["dir"]), handle.read())
        with open(released) as handle:
            self.assertEqual(handle.read().count("released"), 2)  # each worktree, before it is removed

    def test_a_runner_without_a_prefix_is_ignored(self):
        self.write_runner({"done": ["false"]})
        self.assertEqual(engine._runner(), {})
        self.write_runner({"prefix": ["sh", "-c", 'exec sh -c "$1"', "runner"]})
        os.environ["REVIEW_LOCAL"] = "1"
        try:
            self.assertEqual(engine._runner(), {})  # REVIEW_LOCAL=1 runs the checks here
        finally:
            del os.environ["REVIEW_LOCAL"]

    def test_an_agent_run_keeps_its_quotes_and_goes_to_the_runner(self):
        repo, r = self.start_calc()
        head_wt = r.read()["head_wt"]
        log = os.path.join(self.tmp, "runner-argv.log")
        open(log, "w").close()
        self.write_runner({"prefix": ["sh", "-c", 'for a in "$@"; do printf "<%s>\\n" "$a"; done >> "$0"', log]})
        old = os.getcwd()
        os.chdir(repo)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                cli.main(["run", r.name, "0b", "--on", "head", "--", "sh", "-c", "echo built && touch local-marker"])
        finally:
            os.chdir(old)
        self.assertFalse(os.path.exists(os.path.join(head_wt, "local-marker")))
        with open(log) as handle:
            self.assertIn("<sh -c 'echo built && touch local-marker'>", handle.read().splitlines())
        self.assertEqual(r.read()["records"][-1]["cmd"], shlex.join(["sh", "-c", "echo built && touch local-marker"]))

    def test_a_multi_line_run_goes_to_the_runner_whole(self):
        repo, r = self.start_calc()
        head_wt = r.read()["head_wt"]
        log = os.path.join(self.tmp, "runner-argv.log")
        open(log, "w").close()
        self.write_runner({"prefix": ["sh", "-c", 'for a in "$@"; do printf "<%s>\\n" "$a"; done >> "$0"', log]})
        with contextlib.redirect_stdout(io.StringIO()):
            engine.run_command(repo, r.name, "0b", "head", "true\ntouch local-marker")
        self.assertFalse(os.path.exists(os.path.join(head_wt, "local-marker")))
        with open(log) as handle:
            self.assertIn("<true\ntouch local-marker>\n", handle.read())

    def test_a_run_that_names_the_runner_itself_is_refused(self):
        repo, r = self.start_calc()
        fake = os.path.join(self.tmp, "fake-cloud")
        log = os.path.join(self.tmp, "fake-cloud.log")
        with open(fake, "w") as handle:
            handle.write("#!/bin/sh\necho \"$@\" >> " + shlex.quote(log) + "\n")
        os.chmod(fake, 0o755)
        self.write_runner({"prefix": [fake, "run"]})
        for cmd in (fake + " run echo x", "fake-cloud run echo x"):
            with self.subTest(cmd=cmd), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(engine.Refused) as refused:
                    engine.run_command(repo, r.name, "0b", "head", cmd)
                self.assertIn("runs already go through the runner", str(refused.exception))
        self.assertFalse(os.path.exists(log), "a refused run must not run")

    def test_a_scratch_script_is_staged_in_the_worktree_for_the_runner(self):
        repo, r = self.start_calc()
        run = r.read()
        head_wt = run["head_wt"]
        scratch_script = os.path.join(run["dir"], "scratch", "check.sh")
        with open(scratch_script, "w") as handle:
            handle.write("echo staged-ok\n")
        log = os.path.join(self.tmp, "runner-argv.log")
        open(log, "w").close()
        # A runner that logs its one argument, then really runs it in the worktree.
        self.write_runner({"prefix": ["sh", "-c", 'printf "<%s>\\n" "$1" >> "$0"; exec sh -c "$1"', log]})
        with contextlib.redirect_stdout(io.StringIO()):
            engine.run_command(repo, r.name, "0b", "head", "sh " + scratch_script)
        staged = os.path.join(head_wt, ".review-scratch", "check.sh")
        with open(log) as handle:
            self.assertIn("<sh " + staged + ">", handle.read().splitlines())
        self.assertTrue(os.path.isfile(staged))
        rec = r.read()["records"][-1]
        with open(rec["log"]) as handle:
            self.assertIn("staged-ok", handle.read())
        self.assertEqual(rec["cmd"], "sh " + scratch_script)

    def test_without_a_runner_quotes_are_kept_here_too(self):
        repo, r = self.start_calc()
        old = os.getcwd()
        os.chdir(repo)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                cli.main(["run", r.name, "0b", "--on", "head", "--", "sh", "-c", "echo one && echo two"])
        finally:
            os.chdir(old)
        with open(r.read()["records"][-1]["log"]) as handle:
            lines = handle.read().splitlines()
        self.assertIn("one", lines)
        self.assertIn("two", lines)

    def test_a_failure_that_does_not_repeat_is_flaky_not_the_prs(self):
        once = TEST.replace("    def test_add_sums(self):\n",
                            "    def test_add_sums(self):\n        import os\n"
                            "        marker = os.path.join(os.environ['REVIEW_SCRATCH'], 'ran-once')\n"
                            "        if not os.path.exists(marker):\n            open(marker, 'w').close()\n"
                            "            self.fail('fails the first time only')\n")
        repo, r = self.start_calc(test_after=once)
        self.answer_all_but_the_script(r)
        with contextlib.redirect_stdout(io.StringIO()):
            engine.next_question(repo, r.name)
        q = next(q for q in r.read()["questions"] if q["id"] == "2b")
        self.assertEqual(q["status"], "fine")
        self.assertIn("flaky", q["answer"]["reason"])

    def test_a_check_that_cannot_run_does_not_leave_the_review_waiting(self):
        import threading
        repo, r = self.start_calc()
        self.answer_all_but_the_script(r)
        real = engine._execute
        engine._execute = lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
        try:
            done = []
            t = threading.Thread(target=lambda: done.append(engine.next_question(repo, r.name)), daemon=True)
            with contextlib.redirect_stdout(io.StringIO()):
                t.start()
                t.join(30)
        finally:
            engine._execute = real
        self.assertTrue(done, "review next kept waiting on a check that could not run")
        self.assertTrue(all(x["exit"] == -1 for x in r.read()["records"] if x["q"] == answers.HARD))

    def test_doctor(self):
        repo, _, _ = make_repo(self.tmp, {"a.py": "x = 1\n"}, {"a.py": "x = 2\n"}, "c")
        text, ok = engine.doctor(repo)
        self.assertTrue(ok, text)
        self.assertIn("49 sub-topics in 13 areas load", text)


MODULES = [f"m{n}.py" for n in range(1, 7)]
ITEM_TEXT = {
    "m1.py": "fine: read the change at m1.py:2; the new value is right",
    "m2.py": "fine: read m2.py:2; the sum it returns is right for every input",
    "m3.py": "fine: read m3.py:1 and its caller; the constant is used only there",
    "m4.py": "fine: read m4.py:2; the branch covers the empty case",
    "m5.py": "fine: read m5.py:1; no state is shared, so no lock is needed",
    "m6.py": "fine: read m6.py:2; the error path returns the same value as before",
}
PARTIAL_REASON = "Read m1 to m3 so far, with the code each one calls; no bug in them."
FINAL_REASON = "Read m4 to m6 too; with the first three, every changed hunk has been read."


class BigBugPassTests(Home):
    """The bug pass (0a) covers every item on its list, and a stopped review keeps the part it read."""

    def six_module_review(self):
        repo, main, head = make_repo(self.tmp, {path: "x = 1\n" for path in MODULES},
                                     {path: "x = 2\ny = 3\n" for path in MODULES}, "Change six modules")
        with contextlib.redirect_stdout(io.StringIO()):
            engine.start(repo, head, main, background=False)
        review = engine.Repo(repo).reviews()[-1][0]
        self.assertEqual(sorted(engine._lists(review.read())["prod_files"]), MODULES)
        return repo, main, head, review

    def hand_in(self, repo, name, answer):
        path = os.path.join(self.tmp, "answer.json")
        with open(path, "w") as handle:
            json.dump(answer, handle)
        return engine.answer(repo, name, path)

    def bug_pass(self, review):
        return next(q for q in review.read()["questions"] if q["id"] == "0a")

    def test_part_of_the_bug_pass_is_saved_and_the_rest_finishes_it(self):
        repo, _, _, review = self.six_module_review()
        partial = {"verdict": "fine", "partial": True, "reason": PARTIAL_REASON,
                   "items": {m: ITEM_TEXT[m] for m in MODULES[:3]}}
        out = self.hand_in(repo, review.name, {"0a": partial})
        self.assertIn("saved 3 of 6 items for 0a", out)
        self.assertEqual(self.bug_pass(review)["status"], "open")
        left = engine.next_question(repo, review.name)
        self.assertIn("3 of 6 items saved", left)
        self.assertIn("m4.py", left)
        self.assertNotIn("m1.py", left)
        final = {"verdict": "fine", "reason": FINAL_REASON,
                 "items": {m: ITEM_TEXT[m] for m in MODULES[3:]}}
        self.hand_in(repo, review.name, {"0a": final})
        q = self.bug_pass(review)
        self.assertEqual(q["status"], "fine")
        self.assertEqual(sorted(q["answer"]["items"]), MODULES)

    def test_a_saved_part_is_still_checked(self):
        repo, _, _, review = self.six_module_review()
        bad = {"verdict": "fine", "partial": True, "reason": PARTIAL_REASON,
               "items": {"m1.py": "fine: read the change at m1.py:99; the new value is right"}}
        with self.assertRaises(engine.Refused) as refused:
            self.hand_in(repo, review.name, {"0a": bad})
        self.assertIn("m1.py:99", str(refused.exception))
        self.assertNotIn("items", self.bug_pass(review).get("answer", {}))
        good = {"verdict": "fine", "partial": True, "reason": PARTIAL_REASON, "items": {"m2.py": ITEM_TEXT["m2.py"]}}
        self.assertIn("saved 1 of 6 items for 0a", self.hand_in(repo, review.name, {"0a": good}))

    def test_many_items_with_the_same_text_are_refused(self):
        repo, _, _, review = self.six_module_review()
        same = {m: f"fine: read every changed hunk at {m}:1 with the code it calls; no bug" for m in MODULES}
        with self.assertRaises(engine.Refused) as refused:
            self.hand_in(repo, review.name, {"0a": {"verdict": "fine", "reason": FINAL_REASON, "items": same}})
        self.assertIn("the same text", str(refused.exception))
        same["m6.py"] = ITEM_TEXT["m6.py"]
        self.hand_in(repo, review.name, {"0a": {"verdict": "fine", "reason": FINAL_REASON, "items": same}})
        self.assertEqual(self.bug_pass(review)["status"], "fine")
        # A list question that is not cover_all is not held to the same-text limit: a direct call to answers.check.
        callers = {"id": "9c", "list": "callers", "proof": ["list"]}
        ctx = answers.Context([], "", "/nonexistent", "/nonexistent", {"callers": MODULES}, {}, {}, lambda rec: True)
        repeated = {m: "fine: every caller of it still gets the same result" for m in MODULES}
        ans = {"verdict": "fine", "reason": FINAL_REASON, "items": repeated}
        self.assertEqual(answers.check(callers, ans, ctx), [])

    def test_a_new_review_carries_answers_for_unchanged_files(self):
        repo, main, _, review1 = self.six_module_review()
        partial = {"verdict": "fine", "partial": True, "reason": PARTIAL_REASON,
                   "items": {m: ITEM_TEXT[m] for m in MODULES[:3]}}
        self.hand_in(repo, review1.name, {"0a": partial})
        write(repo, {"m2.py": "x = 2\ny = 3\nz = 4\n"})
        git(repo, "commit", "-qam", "Add a line to m2")
        head2 = git(repo, "rev-parse", "HEAD")
        engine.abandon(repo, review1.name, reason="a new commit on the change")
        with contextlib.redirect_stdout(io.StringIO()):
            engine.start(repo, head2, main, background=False, from_=review1.name)
        review2 = engine.Repo(repo).reviews()[-1][0]
        q = self.bug_pass(review2)
        self.assertEqual(q["status"], "open")
        carried = q["answer"]["items"]
        self.assertEqual(carried["m1.py"], ITEM_TEXT["m1.py"])
        self.assertEqual(carried["m3.py"], ITEM_TEXT["m3.py"])
        self.assertNotIn("m2.py", carried)
        notes = str(review2.read()["notes"])
        for part in ("0a", "2 of 6", review1.name):
            self.assertIn(part, notes)
        self.assertIn("2 of 6 items saved", engine.next_question(repo, review2.name))

    def test_a_new_review_does_not_carry_without_a_match(self):
        repo, main, head, review = self.six_module_review()
        engine.abandon(repo, review.name, reason="the test is done with it")
        with self.assertRaises(base.ReviewError) as missing:
            engine.start(repo, head, main, background=False, from_="no-such-review")
        self.assertIn("no-such-review", str(missing.exception))

    def test_a_carried_item_is_dropped_when_main_changed_its_file(self):
        repo, main, head, review1 = self.six_module_review()
        partial = {"verdict": "fine", "partial": True, "reason": PARTIAL_REASON,
                   "items": {m: ITEM_TEXT[m] for m in MODULES[:3]}}
        self.hand_in(repo, review1.name, {"0a": partial})
        engine.abandon(repo, review1.name, reason="main moved under the change")
        git(repo, "checkout", "-q", "-b", "other", main)
        write(repo, {"m3.py": "x = 9\n"})
        git(repo, "commit", "-qam", "Change m3 on main")
        other = git(repo, "rev-parse", "HEAD")
        with contextlib.redirect_stdout(io.StringIO()):
            engine.start(repo, head, other, background=False, from_=review1.name)
        review2 = engine.Repo(repo).reviews()[-1][0]
        self.assertEqual(sorted(self.bug_pass(review2)["answer"]["items"]), ["m1.py", "m2.py"])


class RunLimitTests(Home):
    """Runs per PR for each model family come from run-limits.json; a run after a finished one is a fix check."""

    def setUp(self):
        super().setUp()
        real = self.real_resolve = engine._resolve

        def as_pr(repo, target, base_ref, head_ref):
            info = real(repo, target, base_ref, head_ref)
            info["pr"] = 7
            return info

        patches = [mock.patch.object(engine, "_resolve", as_pr), mock.patch.dict(os.environ)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("REVIEW_MODEL", None)
        self.set_limits({"runs_per_pr": {"haiku": 2, "opus": 1}})
        self.repo, self.main, self.head = make_repo(self.tmp, {path: "x = 1\n" for path in MODULES},
                                                    {path: "x = 2\ny = 3\n" for path in MODULES}, "Change six modules")

    def set_limits(self, data):
        os.makedirs(self.home, exist_ok=True)
        with open(os.path.join(self.home, engine.RUN_LIMITS_FILE), "w") as handle:
            handle.write(data if isinstance(data, str) else json.dumps(data))

    def start(self, model, head=None):
        with contextlib.redirect_stdout(io.StringIO()):
            out = engine.start(self.repo, head or self.head, self.main, background=False, model=model)
        return out, engine.Repo(self.repo).reviews()[-1][0]

    def finish_as(self, review, problems=()):
        def done(run):
            for q in run["questions"]:
                if q["id"] in problems:
                    q.update(status="problem", answer={"verdict": "problem", "reason": "seen in the test"})
            run.update(finished=True, verdict="DO NOT SHIP")
        review.update(done)

    def new_commit(self, n):
        write(self.repo, {"m2.py": f"x = 2\ny = {n}\n"})
        git(self.repo, "commit", "-qam", f"Fix {n}")
        return git(self.repo, "rev-parse", "HEAD")

    def test_a_pr_review_needs_the_model(self):
        with self.assertRaises(engine.Refused) as refused:
            self.start(None)
        self.assertIn("--model <model>", str(refused.exception))
        self.assertIn("haiku 2, opus 1", str(refused.exception))
        self.assertEqual(engine.Repo(self.repo).reviews(), [])

    def test_two_haiku_runs_then_refused(self):
        out, first = self.start("anthropic/claude-haiku-5.5")
        self.assertIn("review runs of PR #7: haiku 1 of 2, opus 0 of 1", out)
        self.finish_as(first)
        out, second = self.start("haiku", head=self.new_commit(4))
        self.assertIn("haiku 2 of 2", out)
        self.finish_as(second)
        with self.assertRaises(engine.Refused) as refused:
            self.start("haiku", head=self.new_commit(5))
        self.assertIn("used its haiku review runs (2 of 2)", str(refused.exception))
        self.assertEqual(len(engine.Repo(self.repo).reviews()), 2)

    def test_one_opus_run_then_refused(self):
        _, first = self.start("anthropic/claude-opus-5.5")
        self.finish_as(first)
        with self.assertRaises(engine.Refused) as refused:
            self.start("opus", head=self.new_commit(4))
        self.assertIn("used its opus review runs (1 of 1)", str(refused.exception))
        out, _ = self.start("haiku", head=self.new_commit(5))  # Haiku runs are counted apart
        self.assertIn("haiku 1 of 2, opus 1 of 1", out)

    def test_a_stopped_run_counts_and_an_open_run_blocks(self):
        _, first = self.start("haiku")
        with self.assertRaises(engine.Refused) as refused:
            self.start("haiku", head=self.new_commit(4))
        self.assertIn(f"review {first.name} of PR #7 is still open", str(refused.exception))
        engine.abandon(self.repo, first.name, reason="the test stops it")
        self.start("haiku", head=self.new_commit(5))
        engine.abandon(self.repo, engine.Repo(self.repo).reviews()[-1][0].name, reason="the test stops it")
        with self.assertRaises(engine.Refused):
            self.start("haiku", head=self.new_commit(6))

    def test_an_open_run_left_behind_counts_but_does_not_block(self):
        _, first = self.start("haiku")
        old = time.time() - engine.LEFT_BEHIND_SECONDS - 60
        os.utime(os.path.join(first.dir, "state.json"), (old, old))
        out, _ = self.start("haiku", head=self.new_commit(4))
        self.assertIn("haiku 2 of 2", out)

    def test_a_run_without_a_recorded_model_counts_as_haiku(self):
        _, first = self.start("haiku")
        self.finish_as(first)
        first.update(lambda run: run.pop("model_family"))
        _, second = self.start("haiku", head=self.new_commit(4))
        self.finish_as(second)
        with self.assertRaises(engine.Refused):
            self.start("haiku", head=self.new_commit(5))

    def test_a_run_from_before_limits_counts_against_the_first_family(self):
        _, first = self.start("haiku")
        self.finish_as(first)
        first.update(lambda run: run.update(model=None, model_family=None))
        out, second = self.start("haiku", head=self.new_commit(4))
        self.assertIn("haiku 2 of 2", out)
        self.finish_as(second)
        with self.assertRaises(engine.Refused):
            self.start("haiku", head=self.new_commit(5))

    def test_the_run_after_a_finished_one_is_a_fix_check(self):
        _, first = self.start("haiku")
        asked = [q for q in first.read()["questions"] if q["status"] == "open" and not q.get("script") and q["id"] != "0a"]
        blocking = next(q["id"] for q in asked if q["blocking"])
        advisory = next(q["id"] for q in asked if not q["blocking"])
        self.finish_as(first, problems=(blocking, advisory))
        out, second = self.start("haiku", head=self.new_commit(4))
        self.assertIn(f"fix check of review {first.name}: 2 sub-topics asked", out)
        run = second.read()
        self.assertEqual(run["fix_check_of"], first.name)
        status = {q["id"]: q for q in run["questions"]}
        self.assertEqual(status["0a"]["status"], "open")
        self.assertEqual(status[blocking]["status"], "open")
        self.assertEqual(status[advisory]["status"], "not asked")
        self.assertIn("fix check", status[advisory]["why"])
        for q in asked:
            if q["id"] not in (blocking,):
                self.assertEqual(status[q["id"]]["status"], "not asked", q["id"])
        for q in first.read()["questions"]:
            if q.get("script"):
                self.assertEqual(status[q["id"]]["status"], q["status"], q["id"])

    def test_after_an_abandoned_run_the_next_run_is_a_full_review(self):
        _, first = self.start("haiku")
        engine.abandon(self.repo, first.name, reason="the test stops it")
        out, second = self.start("haiku", head=self.new_commit(4))
        self.assertNotIn("fix check", out)
        self.assertIsNone(second.read()["fix_check_of"])

    def test_after_another_familys_run_the_next_run_is_a_full_review(self):
        _, first = self.start("haiku")
        self.finish_as(first)
        out, second = self.start("opus", head=self.new_commit(4))
        self.assertNotIn("fix check", out)
        self.assertIsNone(second.read()["fix_check_of"])
        self.finish_as(second)
        out, third = self.start("haiku", head=self.new_commit(5))
        self.assertEqual(third.read()["fix_check_of"], first.name)

    def test_a_stray_fix_check_does_not_count_or_become_the_prior(self):
        _, first = self.start("haiku")
        self.finish_as(first)
        _, stray = self.start("opus", head=self.new_commit(4))
        stray.update(lambda run: run.update(fix_check_of=first.name))  # as the old rule made it
        engine.abandon(self.repo, stray.name, reason="the test stops it")
        out, full = self.start("opus", head=self.new_commit(5))
        self.assertIn("opus 1 of 1", out)
        self.assertIsNone(full.read()["fix_check_of"])

    def test_an_empty_run_does_not_count_or_become_the_prior(self):
        _, empty = self.start("opus")
        empty.update(lambda run: run["target"].update(base_sha=run["target"]["head_sha"]))  # a merged PR's old view
        self.finish_as(empty)
        out, full = self.start("opus", head=self.new_commit(4))
        self.assertIn("opus 1 of 1", out)
        self.assertIsNone(full.read()["fix_check_of"])

    def test_a_commit_review_has_no_limit(self):
        for _ in range(3):
            with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(engine, "_resolve", self.real_resolve):
                engine.start(self.repo, self.head, self.main, background=False)
            engine.abandon(self.repo, engine.Repo(self.repo).reviews()[-1][0].name, reason="the test stops it")

    def test_a_model_no_limit_names_is_refused(self):
        with self.assertRaises(engine.Refused) as refused:
            self.start("some-other-model")
        self.assertIn("no run limit names the model 'some-other-model'", str(refused.exception))

    def test_without_limits_a_pr_needs_no_model_but_one_open_run_still_blocks(self):
        os.unlink(os.path.join(self.home, engine.RUN_LIMITS_FILE))
        out, first = self.start(None)
        self.assertNotIn("review runs of PR", out)
        with self.assertRaises(engine.Refused):
            self.start(None, head=self.new_commit(4))
        self.finish_as(first)
        for n in (5, 6, 7):
            _, review = self.start(None, head=self.new_commit(n))
            self.finish_as(review)

    def test_a_broken_limits_file_is_a_setup_problem(self):
        for bad in ("{not json", {"runs_per_pr": {}}, {"runs_per_pr": {"haiku": -1}}, {"runs_per_pr": {"haiku": True}},
                    {"limits": {"haiku": 2}}, ["haiku"]):
            self.set_limits(bad)
            with self.assertRaises(base.ReviewError) as broken:
                self.start("haiku")
            self.assertIn("runs_per_pr", str(broken.exception))
        self.assertEqual(engine.Repo(self.repo).reviews(), [])

    def test_only_real_bug_sub_topics_block(self):
        qs = {q["id"]: q for q in questions.load(MACHINE_DIR)}
        for advisory in ("0b", "4b", "11a", "12a", "9e"):
            self.assertFalse(qs[advisory].get("blocking"), advisory)
        for bug in ("0a", "2a", "2b", "3b", "6c", "8a"):
            self.assertTrue(qs[bug].get("blocking"), bug)


ZIG_BEFORE = "pub fn main() void {}\n"
ZIG_AFTER = ("pub fn main() void {\n    _ = route(1);\n}\n\nfn route(n: u8) u8 {\n    return n + 1;\n}\n\n"
             "const FuzzDraws = struct {\n    seed: u8,\n    fn below(self: FuzzDraws) u8 {\n        return self.seed;\n    }\n};\n\n"
             "test \"route adds one\" {\n    const d = FuzzDraws{ .seed = 2 };\n    _ = d.below();\n    try expect(route(1) == 2);\n}\n")


class FactListTests(Home):
    def test_helpers_only_tests_use_are_not_new_product_code(self):
        repo, base, head = make_repo(self.tmp, {"build.zig": "", "src/main.zig": ZIG_BEFORE}, {"src/main.zig": ZIG_AFTER}, "Add route")
        active = packs.detect(packs.load_all(MACHINE_DIR), repo, ["src/main.zig"])
        change = facts.Change(repo, base, head, repo, repo, {"title": "", "body": "", "commits": []}, active)
        units = facts.new_units(change)
        self.assertTrue(any(": route " in u for u in units))          # product code is listed
        self.assertFalse(any("FuzzDraws" in u or ": below " in u for u in units))  # the test helper and its method are not

    def test_nearby_tests(self):
        repo, base, head = make_calc_repo(self.tmp, "def add(a, b):\n    return a + b\n")
        change = facts.Change(repo, base, head, repo, repo, {"title": "", "body": "", "commits": []},
                              packs.detect(packs.load_all(MACHINE_DIR), repo, ["calc.py"]))
        self.assertEqual(facts.nearby_tests(change), ["tests/test_calc.py"])


# The Build Summary and run steps of `zig build test --summary all` in the review of vercel-labs/fx#4912: the PR ran
# every test step, and main ran six of them from an earlier run, so its totals left 135 passed and 3 skipped out.
ZIG_PR_LOG = """Build Summary: 24/28 steps succeeded (3 failed); 20803/20878 tests passed (62 skipped, 12 failed, 1 crashed)
+- run test 20118 pass, 46 skip, 4 fail, 1 crash (20169 total); 2 leaks
+- run test 248 pass, 13 skip, 4 fail (265 total); 3 leaks
+- run test 302 pass, 4 fail (306 total); 3 leaks
+- run test 1 pass (1 total) 8ms MaxRSS:7M
+- run test 11 pass (11 total) 5ms MaxRSS:7M
+- run test 1 pass (1 total) 5ms MaxRSS:7M
+- run test 116 pass, 3 skip (119 total) 26s MaxRSS:11M
+- run test 4 pass (4 total) 1s MaxRSS:11M
+- run test 2 pass (2 total) 37ms MaxRSS:10M
"""
ZIG_MAIN_CACHED_LOG = """Build Summary: 24/28 steps succeeded (3 failed); 20668/20740 tests passed (59 skipped, 12 failed, 1 crashed)
+- run test 20118 pass, 46 skip, 4 fail, 1 crash (20169 total); 2 leaks
+- run test 248 pass, 13 skip, 4 fail (265 total); 3 leaks
+- run test 302 pass, 4 fail (306 total); 3 leaks
+- run test cached
+- run test cached
+- run test cached
+- run test cached
+- run test cached
+- run test cached
"""


def zig_pack() -> dict:
    return next(p for p in packs.load_all(MACHINE_DIR) if p["name"] == "zig")


class TestCountTests(unittest.TestCase):
    def test_a_step_main_ran_from_cache_is_not_a_newly_skipped_test(self):
        notes, broke, unclear = packs.compare_test_counts(zig_pack(), ZIG_PR_LOG, ZIG_MAIN_CACHED_LOG)
        self.assertEqual(broke, [])  # the 3 skips main's cached step hid are not the PR's
        self.assertTrue(unclear)     # nor a pass: the totals do not count the same tests
        self.assertIn("PR 0, main 6", notes[-1])

    def test_a_real_newly_skipped_test_is_still_found(self):
        main = ZIG_PR_LOG.replace("116 pass, 3 skip (119 total)", "117 pass, 2 skip (119 total)").replace(
            "20803/20878 tests passed (62 skipped", "20804/20878 tests passed (61 skipped")
        notes, broke, unclear = packs.compare_test_counts(zig_pack(), ZIG_PR_LOG, main)
        self.assertEqual(broke, ["1 newly skipped tests"])
        self.assertEqual(unclear, [])

    def test_a_cached_step_never_hides_a_real_new_skip(self):
        # The PR skips one more test, and main ran a step from cache: the script cannot tell, so it does not pass.
        pr = ZIG_PR_LOG.replace("(62 skipped", "(63 skipped")
        notes, broke, unclear = packs.compare_test_counts(zig_pack(), pr, ZIG_MAIN_CACHED_LOG)
        self.assertTrue(unclear)

    def answer_2b(self, head_log: str, base_log: str) -> dict:
        tmp = tempfile.mkdtemp(prefix="review-2b-")
        self.addCleanup(shutil.rmtree, tmp, True)
        records = []
        for n, (side, text) in enumerate((("head", head_log), ("base", base_log)), 1):
            log = os.path.join(tmp, f"r{n}.log")
            with open(log, "w") as handle:
                handle.write(text)
            records.append({"id": n, "q": engine.HARD, "role": "test", "on": side, "state": "done", "exit": 1,
                            "cmd": "zig build test --summary all", "seconds": 1, "log": log})
        run = {"records": records, "count_pack": "zig",
               "questions": [{"id": "2b", "script": True, "status": engine.OPEN, "commands": ["test"]}]}
        engine._answer_script(run)
        return run["questions"][0]

    def test_the_review_reports_counts_it_cannot_compare_and_no_newly_skipped_test(self):
        q = self.answer_2b(ZIG_PR_LOG, ZIG_MAIN_CACHED_LOG)
        self.assertEqual(q["status"], "problem")
        self.assertNotIn("newly skipped", q["answer"]["reason"])
        self.assertIn("Cannot be compared", q["answer"]["reason"])

    def test_the_review_still_fails_a_real_newly_skipped_test(self):
        main = ZIG_PR_LOG.replace("(62 skipped", "(61 skipped")
        q = self.answer_2b(ZIG_PR_LOG, main)
        self.assertEqual(q["status"], "problem")
        self.assertIn("1 newly skipped tests", q["answer"]["reason"])

    def test_the_review_passes_equal_counts(self):
        self.assertEqual(self.answer_2b(ZIG_PR_LOG, ZIG_PR_LOG)["status"], "fine")

    @unittest.skipUnless(shutil.which("zig"), "needs zig")
    def test_the_zig_test_command_runs_every_step_again(self):
        # Run twice in one checkout, as the review's own runs share a worktree: the second run reuses nothing.
        root = tempfile.mkdtemp(prefix="review-zig-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "build.zig"), "w") as handle:
            handle.write("const std = @import(\"std\");\npub fn build(b: *std.Build) void {\n"
                         "    const tests = b.addTest(.{ .root_module = b.createModule(.{ .root_source_file = b.path(\"t.zig\"),"
                         " .target = b.graph.host }) });\n"
                         "    b.step(\"test\", \"\").dependOn(&b.addRunArtifact(tests).step);\n}\n")
        with open(os.path.join(root, "t.zig"), "w") as handle:
            handle.write("test \"one\" {}\ntest \"two\" { return error.SkipZigTest; }\n")
        command = packs.commands([zig_pack()], root)["test"]
        logs = []
        for _ in range(2):
            out = subprocess.run(command, shell=True, cwd=root, capture_output=True, text=True, timeout=600)
            logs.append(out.stdout + out.stderr)
        pack = zig_pack()
        self.assertEqual([packs.count(pack["cached"], log) for log in logs], [0, 0], logs[1])
        self.assertEqual([packs.count(pack["skipped"], log) for log in logs], [1, 1], logs[1])
        self.assertFalse(os.path.isdir(os.path.join(root, ".zig-cache")))  # nothing was cached in the checkout


class StoreTests(unittest.TestCase):
    def test_holders_take_turns(self):
        import threading
        tmp = tempfile.mkdtemp(prefix="review-store-")
        try:
            store = base.Store(tmp, 1)
            with store.locked():
                store.save({"version": 1, "n": 0})
            errors = []

            def bump():
                try:
                    for _ in range(20):
                        with store.locked():
                            data = store.load()
                            data["n"] += 1
                            store.save(data)
                except Exception as err:  # a busy lock must wait, never fail
                    errors.append(err)
            threads = [threading.Thread(target=bump) for _ in range(4)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
            self.assertEqual(errors, [])
            self.assertEqual(store.load()["n"], 80)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_the_lock_holds_across_processes(self):
        """Reviews run in separate processes, so another process must wait while one holds the lock."""
        import time
        tmp = tempfile.mkdtemp(prefix="review-lock-")
        try:
            path = os.path.join(tmp, "x.lock")
            code = ("import sys, time; sys.path.insert(0, sys.argv[1]); from review.base import file_lock\n"
                    "with file_lock(sys.argv[2]):\n    print('held', flush=True)\n    time.sleep(1)\n")
            other = subprocess.Popen([sys.executable, "-c", code, os.path.join(MACHINE_DIR, "lib"), path],
                                     stdout=subprocess.PIPE, text=True)
            self.assertEqual(other.stdout.readline().strip(), "held")
            began = time.monotonic()
            with base.file_lock(path):
                waited = time.monotonic() - began
            other.wait()
            other.stdout.close()
            self.assertGreater(waited, 0.5)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- names


class NameTests(unittest.TestCase):
    FORBIDDEN = re.compile(r"vercel|pranit|rauch|custom-to-fx|aig test|zig build|\bfx\b", re.I)

    def test_the_machine_names_no_repo_team_or_person(self):
        hits = []
        for root, dirs, files in os.walk(MACHINE_DIR):
            dirs[:] = [d for d in dirs if d not in ("tests", "packs", "__pycache__")]
            for name in files:
                path = os.path.join(root, name)
                with open(path, encoding="utf-8", errors="replace") as handle:
                    for n, line in enumerate(handle, 1):
                        if self.FORBIDDEN.search(line):
                            hits.append(f"{os.path.relpath(path, MACHINE_DIR)}:{n}: {line.strip()[:80]}")
        self.assertEqual(hits, [])

    def test_the_names_check_finds_a_name(self):
        self.assertTrue(self.FORBIDDEN.search("see custom-to-fx/review"))


if __name__ == "__main__":
    unittest.main()
