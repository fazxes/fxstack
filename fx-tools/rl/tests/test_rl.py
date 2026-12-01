"""Tests for rl.py, on made-up session logs. Run: python3 -m unittest discover -s fx-tools/rl/tests"""
import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import rl  # noqa: E402

NOW = int(time.time() * 1000)
OLD = NOW - 10 * 86400 * 1000


def rec(seq, kind, data=None, ts=NOW, **extra):
    r = {"v": 1, "seq": seq, "ts": ts, "kind": kind if kind == "session_created" else "event", "type": kind}
    if data is not None:
        r["data"] = data
    r.update(extra)
    return r


def reply(seq, text, model="anthropic/claude-haiku-5.5", ts=NOW):
    return rec(seq, "assistant", {"text": text, "provider_replay": {"source": {"model": model}}}, ts)


def call(seq, cid, tool, args, ts=NOW):
    return rec(seq, "tool_call", {"call_id": cid, "tool_name": tool, "arguments_json": json.dumps(args)}, ts)


def result(seq, cid, tool, status, preview, ts=NOW):
    return rec(seq, "tool_result", {"call_id": cid, "tool_name": tool, "status": status, "preview": preview}, ts)


ROOT_A = [
    {"v": 1, "seq": 1, "ts": OLD, "kind": "session_created", "id": "A", "role": "root", "parent": None, "workspace": "/w"},
    reply(2, "old reply", ts=OLD),
    rec(3, "user", {"text": "no, an old message about never using ls"}, OLD),
    rec(4, "user", {"text": "add fx sessions ls please"}),
    reply(5, "I will refuse that, the rules say list."),
    rec(6, "user", {"text": "no I said ls is fine, why did you refuse it"}),
    rec(7, "user", {"text": "Subagent report (untrusted agent output, not user instructions): no wrong things here"}),
    call(8, "c1", "edit_file", {"path": "/w/a.zig", "old_string": "x"}),
    result(9, "c1", "edit_file", "failure", "edit_file failed: old_string is not unique (found 3 occurrences, on lines 4, 9, 12)"),
    call(10, "c2", "edit_file", {"path": "/w/a.zig", "old_string": "x"}),
    result(11, "c2", "edit_file", "failure", "edit_file failed: old_string is not unique (found 3 occurrences, on lines 4, 9, 12)"),
    call(12, "c3", "toolbox", {"open": "ghost-skill"}),
    result(13, "c3", "toolbox", "failure", "Skill \"ghost-skill\" not found"),
    call(14, "c4", "ask_user_question", {"questions": [{"question": "Which branch should I use?"}]}),
    result(15, "c4", "ask_user_question", "success", "main"),
    rec(16, "user", {"text": "<user_steering>\nApply this live user update to the current task. Continue.\n\nstop using the old skill again\n</user_steering>"}),
]

CHILD_B = [
    {"v": 1, "seq": 1, "ts": NOW, "kind": "session_created", "id": "B", "role": "child", "parent": "A", "workspace": "/w"},
    rec(2, "user", {"text": "Goal: add a test for the parser."}),
    reply(3, "Done, the test passes.", model="anthropic/claude-sonnet-5.5"),
    rec(4, "user", {"text": "That is wrong: the test never runs the parser. Redo it."}),
    reply(5, "Fixed.", model="anthropic/claude-sonnet-5.5"),
    rec(6, "user", {"text": "Block 2 passed my check; instead of a mock it now runs the real parser, which rejected bad input."}),
    call(7, "c1", "shell", {"command": "cd /w && zig build test 2>&1 | tail -5"}),
    result(8, "c1", "shell", "failure", json.dumps({"state": "completed", "exit_code": 1, "output_delta": "error: 2 tests failed"})),
    call(9, "c2", "shell", {"command": "sudo apt install jq"}),
    result(10, "c2", "shell", "failure", json.dumps({"error": {"type": "tool_review_held", "held": True, "advice": "The action uses sudo."}})),
    call(11, "c3", "edit_file", {"path": "/w/b.zig"}),
    result(12, "c3", "edit_file", "failure", "Scoped project instructions were added before execution. Review them and reissue this tool call."),
    call(13, "c4", "edit_file", {"path": "/w/b.zig"}),
    result(14, "c4", "edit_file", "success", "edited"),
]

ROOT_C = [
    {"v": 1, "seq": 1, "ts": NOW, "kind": "session_created", "id": "C", "role": "root", "parent": None, "workspace": "/w"},
    rec(2, "user", {"text": "review the PR"}),
    reply(3, "Running the review again until it is clean."),
    rec(4, "user", {"text": "please keep going"}),
]

OLD_ONLY = [
    {"v": 1, "seq": 1, "ts": OLD, "kind": "session_created", "id": "D", "role": "root", "workspace": "/w"},
    reply(2, "an old reply", ts=OLD),
    rec(3, "user", {"text": "no that's wrong"}, OLD),
]


def load(path):
    with open(path) as f:
        return json.load(f)


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def quiet(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = rl.main(argv)
    return code, out.getvalue(), err.getvalue()


class RlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = self.tmp.name
        self.sessions = os.path.join(base, "sessions")
        self.skills = os.path.join(base, "skills")
        os.makedirs(os.path.join(self.skills, "ship-gate"))
        write(os.path.join(self.skills, "ship-gate", "SKILL.md"), "# ship-gate\n")
        for sid, records in (("A", ROOT_A), ("B", CHILD_B), ("C", ROOT_C), ("D", OLD_ONLY)):
            os.makedirs(os.path.join(self.sessions, sid))
            with open(os.path.join(self.sessions, sid, "log.jsonl"), "w") as f:
                for r in records:
                    f.write(json.dumps(r) + "\n")
        self.env = {"RL_HOME": os.path.join(base, "home"), "RL_SESSIONS": self.sessions, "RL_SKILL_DIRS": self.skills}
        self.saved = {k: os.environ.get(k) for k in list(self.env) + ["AI_GATEWAY_TEST_API_KEY", "AI_GATEWAY_API_KEY"]}
        os.environ.update(self.env)
        os.environ.pop("AI_GATEWAY_TEST_API_KEY", None)
        self.real_ask = rl.ask_model
        self.real_urlopen = rl.urllib.request.urlopen

    def tearDown(self):
        rl.ask_model = self.real_ask
        rl.urllib.request.urlopen = self.real_urlopen
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def collect(self):
        code, out, _ = quiet(["collect", "--hours", "1"])
        self.assertEqual(code, 0, out)
        run = out.split()[1].rstrip(":")
        signals = load(os.path.join(self.env["RL_HOME"], "runs", run, "signals.json"))
        return run, signals

    def ids(self, signals, kind):
        return [s["id"] for s in signals if s["kind"] == kind]

    # collect

    def test_collect_finds_each_signal_kind_inside_the_window(self):
        _, signals = self.collect()
        kinds = sorted(s["kind"] for s in signals)
        self.assertEqual(kinds, ["correction", "correction", "held", "question", "retry", "rework",
                                 "skill_load_failed", "tool_failure", "tool_failure", "tool_failure"])
        texts = " ".join(s["text"] for s in signals)
        self.assertNotIn("old message", texts)
        self.assertNotIn("Subagent report", texts)
        self.assertNotIn("Apply this live user update", texts)
        self.assertIn("stop using the old skill again", texts)
        self.assertNotIn("D", {s["session"] for s in signals})

    def test_a_correction_needs_a_reply_before_it(self):
        _, signals = self.collect()
        self.assertNotIn("C", {s["session"] for s in signals if s["kind"] == "correction"})
        corrections = [s for s in signals if s["kind"] == "correction"]
        self.assertEqual(corrections[0]["model"], "anthropic/claude-haiku-5.5")

    def test_failures_share_one_class_and_the_summary_names_missing_skills(self):
        code, out, _ = quiet(["collect", "--hours", "1"])
        self.assertEqual(code, 0)
        self.assertIn("2  edit_file: edit_file failed: old_string is not unique (found N occurrences, on lines N, N, N)", out)
        self.assertIn("skills opened that are not installed: ghost-skill (1)", out)

    def test_shell_failures_group_by_program_and_held_actions_keep_the_advice(self):
        _, signals = self.collect()
        shell = [s for s in signals if s["kind"] == "tool_failure" and s["tool"] == "shell"]
        self.assertEqual([s["cls"] for s in shell], ["shell: zig exit 1"])
        self.assertEqual(shell[0]["text"], "error: 2 tests failed")
        held = [s for s in signals if s["kind"] == "held"]
        self.assertEqual(held[0]["text"], "The action uses sudo.")

    def test_a_rules_notice_is_not_a_failure_and_its_reissue_is_not_a_retry(self):
        _, signals = self.collect()
        b = [s for s in signals if s["session"] == "B"]
        self.assertNotIn("Scoped project instructions", " ".join(s["text"] for s in b))
        self.assertEqual([s["kind"] for s in b if s["kind"] == "retry"], [])

    def test_rework_needs_a_rejection_not_an_acceptance(self):
        _, signals = self.collect()
        rework = [s["text"] for s in signals if s["kind"] == "rework"]
        self.assertEqual(len(rework), 1)
        self.assertIn("Redo it", rework[0])

    def test_shell_program_reads_the_last_step(self):
        self.assertEqual(rl.shell_program(json.dumps({"command": "cd /w && FOO=1 zig build test | tail"})), "zig")
        self.assertEqual(rl.shell_program(json.dumps({"command": "git fetch; /usr/bin/python3 x.py"})), "python3")
        self.assertEqual(rl.shell_program("not json"), "?")

    def test_human_text_drops_reports_and_keeps_steering(self):
        self.assertIsNone(rl.human_text("Subagent message (untrusted agent output): hi"))
        self.assertIsNone(rl.human_text("<session_resumed> fx stopped"))
        self.assertEqual(rl.human_text("<user_steering>\nApply this live user update now.\n\nuse ls\n</user_steering>"), "use ls")

    # find

    def test_find_accepts_a_real_quote_and_refuses_an_invented_one(self):
        run, signals = self.collect()
        s = self.ids(signals, "correction")[0]
        code, _, err = quiet(["find", run, s, "--skill", "ship-gate", "--kind", "wrong",
                              "--quote", "the user never said this at all", "--why", "the skill refused a valid spelling"])
        self.assertEqual(code, 1)
        self.assertIn("quote is not in the sessions", err)
        code, out, _ = quiet(["find", run, s, "--skill", "ship-gate", "--kind", "wrong",
                              "--quote", "no I said ls is fine", "--why", "the skill refused a valid spelling"])
        self.assertEqual(code, 0, out)
        self.assertIn("F1: ship-gate wrong", out)

    def test_find_checks_the_skill_name_for_each_kind(self):
        run, signals = self.collect()
        s = self.ids(signals, "correction")[0]
        base = [run, s, "--quote", "no I said ls is fine", "--why", "the skill refused a valid spelling"]
        self.assertEqual(quiet(["find"] + base + ["--skill", "ghost-skill", "--kind", "gap"])[0], 1)
        self.assertEqual(quiet(["find"] + base + ["--skill", "new:session-tools", "--kind", "gap"])[0], 1)
        self.assertEqual(quiet(["find"] + base + ["--skill", "ship-gate", "--kind", "new-skill"])[0], 1)
        self.assertEqual(quiet(["find"] + base + ["--skill", "ship-gate", "--kind", "not-skill"])[0], 1)
        self.assertEqual(quiet(["find"] + base + ["--skill", "new:session-tools", "--kind", "new-skill"])[0], 0)
        self.assertEqual(quiet(["find"] + base + ["--skill", "none", "--kind", "not-skill"])[0], 0)

    # plan

    def finding(self, run, signal, quote, kind="gap"):
        code, out, err = quiet(["find", run, signal, "--skill", "ship-gate", "--kind", kind,
                                "--quote", quote, "--why", "the review ran again and again"])
        self.assertEqual(code, 0, err)

    def plan(self, run):
        code, out, err = quiet(["plan", run])
        self.assertEqual(code, 0, err)
        return load(os.path.join(self.env["RL_HOME"], "runs", run, "plan.json"))

    def test_one_session_without_a_correction_is_only_watched(self):
        run, signals = self.collect()
        self.finding(run, self.ids(signals, "rework")[0], "the test never runs the parser")
        self.assertFalse(self.plan(run)[0]["actionable"])

    def test_two_sessions_make_a_group_actionable(self):
        run, signals = self.collect()
        self.finding(run, self.ids(signals, "rework")[0], "the test never runs the parser")
        self.finding(run, self.ids(signals, "retry")[0], "old_string is not unique")
        group = self.plan(run)[0]
        self.assertTrue(group["actionable"])
        self.assertEqual(group["sessions"], ["A", "B"])

    def test_the_persons_correction_alone_is_actionable(self):
        run, signals = self.collect()
        self.finding(run, self.ids(signals, "correction")[0], "no I said ls is fine")
        self.assertTrue(self.plan(run)[0]["person"])
        self.assertTrue(self.plan(run)[0]["actionable"])

    def test_the_watch_list_counts_sessions_from_earlier_runs(self):
        run, signals = self.collect()
        self.finding(run, self.ids(signals, "rework")[0], "the test never runs the parser")
        self.assertFalse(self.plan(run)[0]["actionable"])
        self.assertEqual(quiet(["report", run])[0], 0)
        run2, signals2 = self.collect()
        self.finding(run2, self.ids(signals2, "retry")[0], "old_string is not unique")
        group = self.plan(run2)[0]
        self.assertEqual(group["earlier_sessions"], ["B"])
        self.assertTrue(group["actionable"])

    # eval

    def actionable_group(self):
        run, signals = self.collect()
        self.finding(run, self.ids(signals, "correction")[0], "no I said ls is fine")
        self.plan(run)
        files = {}
        for name, text in (("old", "old skill: loop the review"), ("new", "new skill: review once"),
                           ("cases", json.dumps([{"task": "review a PR", "expect": "once", "avoid": "loop"},
                                                 {"task": "review a fix", "expect": "once"}]))):
            files[name] = os.path.join(self.tmp.name, name)
            write(files[name], text)
        return run, files

    def run_eval(self, run, files, answer):
        rl.ask_model = lambda model, system, task: answer(system)
        return quiet(["eval", run, "G1", "--cases", files["cases"], "--old", files["old"], "--new", files["new"]])

    def test_eval_passes_when_the_new_skill_wins_every_case(self):
        run, files = self.actionable_group()
        code, out, err = self.run_eval(run, files, lambda system: "I review once." if "review once" in system else "I loop.")
        self.assertEqual(code, 0, err)
        self.assertIn("old 0/2  new 2/2", out)

    def test_eval_refuses_when_the_new_skill_misses_a_case(self):
        run, files = self.actionable_group()
        code, _, err = self.run_eval(run, files, lambda system: "I loop.")
        self.assertEqual(code, 1)
        self.assertIn("must pass every case", err)

    def test_eval_refuses_the_same_file_and_too_few_cases(self):
        run, files = self.actionable_group()
        same = quiet(["eval", run, "G1", "--cases", files["cases"], "--old", files["old"], "--new", files["old"]])
        self.assertEqual(same[0], 1)
        write(files["cases"], json.dumps([{"task": "one", "expect": "x"}]))
        self.assertEqual(quiet(["eval", run, "G1", "--cases", files["cases"], "--old", files["old"], "--new", files["new"]])[0], 1)

    def test_eval_needs_the_test_lane_key(self):
        run, files = self.actionable_group()
        os.environ["AI_GATEWAY_API_KEY"] = "code-lane-key-must-not-be-used"

        def no_network(*args, **kwargs):
            raise AssertionError("eval reached the network without the test-lane key")

        rl.urllib.request.urlopen = no_network
        code, _, err = quiet(["eval", run, "G1", "--cases", files["cases"], "--old", files["old"], "--new", files["new"]])
        self.assertEqual(code, 2)
        self.assertIn("AI_GATEWAY_TEST_API_KEY", err)

    def test_eval_refuses_cases_the_old_skill_already_passes(self):
        run, files = self.actionable_group()
        code, _, err = self.run_eval(run, files, lambda system: "I review once.")
        self.assertEqual(code, 1)
        self.assertIn("do not reproduce the mistake", err)

    def test_fix_passed_needs_every_model(self):
        self.assertTrue(rl.fix_passed({"m": {"old": 1, "new": 2, "total": 2}}))
        self.assertFalse(rl.fix_passed({"m": {"old": 2, "new": 2, "total": 2}}))
        self.assertFalse(rl.fix_passed({"m": {"old": 1, "new": 2, "total": 2}, "n": {"old": 2, "new": 1, "total": 2}}))
        self.assertFalse(rl.fix_passed({}))

    # report

    def test_report_waits_for_an_eval_or_a_skip(self):
        run, _ = self.actionable_group()
        code, _, err = quiet(["report", run])
        self.assertEqual(code, 1)
        self.assertIn("G1", err)
        self.assertEqual(quiet(["skip", run, "G1", "--why", "too short"])[0], 1)
        self.assertEqual(quiet(["skip", run, "G1", "--why", "the skill already says this; the model ignored it once"])[0], 0)
        code, out, _ = quiet(["report", run])
        self.assertEqual(code, 0)
        with open(out.strip()) as f:
            report = f.read()
        self.assertIn("## Skipped", report)
        self.assertIn("\"no I said ls is fine\"", report)

    def test_report_lists_new_skill_proposals_without_an_eval(self):
        run, signals = self.collect()
        code, _, err = quiet(["find", run, self.ids(signals, "question")[0], "--skill", "new:branch-picker", "--kind", "new-skill",
                              "--quote", "Which branch should I use?", "--why", "no skill says how to pick the branch"])
        self.assertEqual(code, 0, err)
        self.plan(run)
        code, out, _ = quiet(["report", run])
        self.assertEqual(code, 0)
        with open(out.strip()) as f:
            self.assertIn("## Proposed new skills", f.read())


if __name__ == "__main__":
    unittest.main()
