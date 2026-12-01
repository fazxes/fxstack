"""Contract tests for the profile machine. Every check has a case it must pass and one it must refuse.

Run: python3 -m unittest discover -s factory-machines/profile/tests
"""

import contextlib
import http.server
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(MACHINE_DIR, "lib"))

from profiling import base, capture, catalog, cli, engine, plan, questions, setup, stats  # noqa: E402
from shlex import quote as shlex_quote  # noqa: E402

QUIET = {"ms": [1.0] * 10, "variation": 0.01, "load": [1.0, 1.0, 1.0]}
NOISY = {"ms": [1.0] * 10, "variation": 0.30, "load": [20.0, 20.0, 20.0]}


def rounds(target="cli", trigger="true", symptoms=("slow",), question="numbers", base_ref="none", start="unknown",
           concurrency="none", may_sudo=False, grows="no"):
    u = 'user: "profile it"'
    return [
        {"target": {"value": target, "source": u}, "trigger": {"value": trigger, "source": u},
         "platforms": {"value": ["macos"], "source": u}},
        {"symptoms": {"value": list(symptoms), "source": u}, "question": {"value": question, "source": u},
         "compare_base": {"value": base_ref, "source": u}},
        {"start_state": ({"value": start, "source": u} if start != "unknown" else {"value": "unknown", "source": "unknown"}),
         "scale": {"value": "none", "source": u}, "grows_with_data": {"value": grows, "source": u},
         "concurrency": {"value": concurrency, "source": u},
         "build_mode": {"value": "release", "source": "repo: README.md"}, "target_number": {"value": "none", "source": u}},
        {"may_install": {"value": False, "source": u}, "may_sudo": {"value": may_sudo, "source": u},
         "may_instrument": {"value": True, "source": u}, "time_budget_minutes": {"value": 30, "source": u}},
    ]


def merged(**kw):
    out = {}
    for r in rounds(**kw):
        out.update(r)
    return out


class StatsTests(unittest.TestCase):
    def test_min_samples_match_the_binomial_rule(self):
        self.assertEqual({q: stats.min_samples(q) for q in (0.5, 0.9, 0.95, 0.99)}, {0.5: 6, 0.9: 36, 0.95: 72, 0.99: 368})

    def test_a_tail_percentile_from_too_few_samples_has_no_interval(self):
        self.assertIsNone(stats.interval(list(range(100)), 0.99))
        self.assertIsNotNone(stats.interval(list(range(368)), 0.99))
        low, high = stats.interval(list(range(1, 101)), 0.5)
        self.assertLessEqual(low, 50)
        self.assertGreaterEqual(high, 50)

    def test_percentile_is_the_nearest_rank(self):
        self.assertEqual(stats.percentile(list(range(1, 11)), 0.9), 9)
        self.assertEqual(stats.percentile(list(range(1, 11)), 0.95), 10)

    def test_the_median_difference_has_a_verdict(self):
        base_ = [10.0 + (i % 5) * 0.1 for i in range(60)]
        self.assertEqual(stats.median_difference(base_, [x - 2 for x in base_])["verdict"], "faster")
        self.assertEqual(stats.median_difference(base_, [x + 2 for x in base_])["verdict"], "slower")
        self.assertEqual(stats.median_difference(base_, list(reversed(base_)))["verdict"], "no clear difference")

    def test_one_interrupted_run_doesnt_make_a_quiet_machine_noisy(self):
        quiet = [5.0 + (i % 3) * 0.01 for i in range(29)] + [9.0]
        self.assertGreater(stats.variation(quiet), 0.05)
        self.assertLess(stats.trimmed_variation(quiet), 0.05)
        noisy = [5.0 + (i % 6) * 0.4 for i in range(30)]
        self.assertGreater(stats.trimmed_variation(noisy), 0.05)

    def test_growth_is_a_least_squares_slope(self):
        g = stats.growth(list(range(10)), [2 * x + 1 for x in range(10)])
        self.assertAlmostEqual(g["slope"], 2.0)
        self.assertAlmostEqual(g["r2"], 1.0)


class QuestionTests(unittest.TestCase):
    def test_a_complete_round_is_accepted(self):
        for i, r in enumerate(rounds()):
            self.assertEqual(questions.check(i, r), [], i)

    def refused(self, index, change, word):
        r = json.loads(json.dumps(rounds()[index]))
        change(r)
        problems = questions.check(index, r)
        self.assertTrue(any(word in p for p in problems), problems)

    def test_each_bad_answer_is_refused(self):
        self.refused(0, lambda r: r.pop("trigger"), "missing")
        self.refused(0, lambda r: r["target"].update(source="I think so"), "source")
        self.refused(0, lambda r: r["target"].update(value="unknown"), "unknown value")
        self.refused(0, lambda r: r["target"].update(source="unknown"), "needs its source")
        self.refused(0, lambda r: r["target"].update(value="daemon"), "not one of")
        self.refused(0, lambda r: r["platforms"].update(value="macos"), "list")
        self.refused(3, lambda r: r["may_sudo"].update(value="yes"), "true, false")
        self.refused(3, lambda r: r["time_budget_minutes"].update(value=0), "positive")
        self.refused(0, lambda r: r.update(extra={"value": 1, "source": "unknown"}), "not a question")


class PlanTests(unittest.TestCase):
    def build(self, request="profile it, p50 p90 p95", **kw):
        return plan.build(request, merged(**kw), "darwin", 30)

    def extras(self, **kw):
        return [e["id"] for e in self.build(**kw)["extras"]]

    def test_the_request_names_the_percentiles_and_nothing_else(self):
        asked = plan.parse_asked("profile fx startup, give me p50 p90 p95")
        self.assertEqual(asked["percentiles"], [0.5, 0.9, 0.95])
        self.assertEqual(asked["kinds"], [])
        self.assertEqual([i["kind"] for i in self.build("profile startup, p50 p90 p95")["asked"]], ["latency"])
        self.assertEqual(plan.parse_asked("is my branch faster than main")["kinds"], ["before_after"])

    def test_each_rule_adds_its_extra_with_a_reason(self):
        self.assertIn("cold_warm", self.extras())
        self.assertNotIn("cold_warm", self.extras(start="warm"))
        self.assertIn("tail", self.extras(symptoms=("spiky",)))
        self.assertTrue({"memory", "resources", "scale"} <= set(self.extras(symptoms=("slower_over_time",))))
        self.assertIn("before_after", self.extras(request="check its memory", question="compare"))
        self.assertEqual([i["id"] for i in self.build(question="compare")["asked"]], ["before_after"])
        self.assertIn("cpu", self.extras(question="why_slow", start="warm") + self.extras(symptoms=("high_cpu",)))
        self.assertIn("offcpu", self.extras(symptoms=("hangs",)))
        self.assertIn("io", self.extras(symptoms=("heavy_io",)))
        self.assertIn("load", self.extras(target="server", concurrency="200 per second"))
        self.assertIn("tail", self.extras(request="profile GET /api/items under load, p50 p95"))

    def test_a_why_question_times_the_median_and_skips_the_spread_extras(self):
        why = self.build("why is it so slow? profile it", question="why_slow")
        self.assertEqual(why["percentiles"], [0.5])
        self.assertIn("cpu", [i["kind"] for i in why["asked"]])
        self.assertNotIn("cold_warm", [e["id"] for e in why["extras"]])
        self.assertEqual(self.build("why is it slow, p95", question="why_slow")["percentiles"], [0.95])
        self.assertEqual(self.build("profile it")["percentiles"], plan.DEFAULT_PERCENTILES)
        self.assertNotIn("tail", self.extras())
        self.assertIn("scale", self.extras(grows="yes"))
        self.assertNotIn("scale", self.extras())
        self.assertNotIn("load", self.extras(target="server"))
        self.assertIn("frames", self.extras(target="ui"))
        self.assertTrue(all(len(e["why"]) > 20 for e in self.build(symptoms=("spiky", "hangs"))["extras"]))

    def test_an_asked_kind_is_not_offered_again(self):
        built = self.build("check its memory", symptoms=("memory_grows",))
        self.assertIn("memory", [i["id"] for i in built["asked"]])
        self.assertNotIn("memory", [e["id"] for e in built["extras"]])

    def test_runs_come_from_the_highest_percentile_and_the_floor(self):
        self.assertEqual(self.build()["runs"], 72)
        self.assertEqual(self.build("profile it, p50")["runs"], 30)
        self.assertEqual(self.build("profile it, p99")["runs"], 368)

    def test_the_message_asks_the_one_question(self):
        built = self.build(symptoms=("spiky",))
        text = plan.message(built, "true")
        self.assertIn("You asked for: latency spread (p50, p90, p95) of `true`, 72 runs each.", text)
        self.assertIn("tail (368 runs)", text)
        self.assertIn("Should I do them too, or stick with what you asked?", text)

    def test_lock_takes_all_asked_or_named_extras(self):
        built = self.build(symptoms=("spiky",))
        self.assertEqual([i["id"] for i in plan.lock(built, "asked")], ["latency"])
        items = plan.lock(built, "tail")
        self.assertEqual(items[0]["percentiles"], [0.5, 0.9, 0.95, 0.99])
        self.assertEqual(items[0]["runs"], 368)
        self.assertEqual({i["id"] for i in plan.lock(built, "all")}, {"latency", "cold_warm"})
        with self.assertRaises(ValueError):
            plan.lock(built, "memory")

    def test_a_level_that_needs_permission_is_named_unless_sudo_is_allowed(self):
        self.assertTrue(any("offcpu" in p for p in self.build(symptoms=("hangs",))["permissions"]))
        self.assertEqual(self.build(symptoms=("hangs",), may_sudo=True)["permissions"], [])


class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="profile-test-")
        self.env = unittest.mock.patch.dict(os.environ, {"PROFILING_HOME": os.path.join(self.tmp, "home")})
        self.env.start()
        self.repo = os.path.join(self.tmp, "app")
        os.makedirs(self.repo)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        subprocess.run(["git", "-C", self.repo, "remote", "add", "origin", "https://github.com/acme/app.git"], check=True)
        folder = os.path.join(self.tmp, "home", "custom-to-acme")
        os.makedirs(folder)
        with open(os.path.join(folder, "config.toml"), "w") as handle:
            handle.write('repos = ["acme/app"]\nmin_runs = 5\nwarmups = 0\n')
        with open(os.path.join(folder, "notes.md"), "w") as handle:
            handle.write("# notes\n")
        self.probe = unittest.mock.patch.object(capture, "probe", return_value=QUIET)
        self.probe.start()

    def tearDown(self):
        self.probe.stop()
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def answered(self, request="profile it, p50", **kw):
        out = engine.start(self.repo, request)
        run_id = re.search(r"run (\S+) for", out).group(1)
        for n, r in enumerate(rounds(**kw), 1):
            path = os.path.join(self.tmp, f"round-{n}.json")
            with open(path, "w") as handle:
                json.dump(r, handle)
            engine.answer(self.repo, run_id, path)
        return run_id

    def confirmed(self, request="profile it, p50", take="asked", **kw):
        run_id = self.answered(request, **kw)
        self.assertEqual(engine.make_plan(self.repo, run_id)[0], base.WAIT)
        engine.confirm(self.repo, run_id, take, "stick with what I asked")
        return run_id

    def state(self, run_id):
        return engine.open_run(self.repo, run_id).state


class EngineTests(Home):
    def test_a_full_run_ends_in_a_report(self):
        run_id = self.confirmed(start="warm")
        engine.qualify(self.repo, run_id, "true")
        code, out = engine.capture_item(self.repo, run_id, "latency", cmd="true")
        self.assertEqual(code, base.OK, out)
        self.assertEqual(self.state(run_id)["captures"]["latency"][0]["n"], 6)  # p50 needs 6; the test floor is 5
        engine.analyze(self.repo, run_id)
        path = engine.report(self.repo, run_id).split("report: ")[1]
        text = open(path).read()
        self.assertIn('The person: "stick with what I asked"', text)
        self.assertIn("p50:", text)
        self.assertEqual(self.state(run_id)["stage"], "done")

    def test_a_bad_round_is_refused_and_the_round_stays(self):
        engine.start(self.repo, "profile it, p50")
        run_id = engine.open_run(self.repo).state["id"]
        bad = rounds()[0]
        bad.pop("trigger")
        path = os.path.join(self.tmp, "bad.json")
        with open(path, "w") as handle:
            json.dump(bad, handle)
        with self.assertRaises(base.ProfileError):
            engine.answer(self.repo, run_id, path)
        self.assertEqual(self.state(run_id)["round"], 0)
        with self.assertRaises(base.ProfileError):
            engine.make_plan(self.repo, run_id)

    def test_start_makes_the_answers_folder_and_a_refusal_says_it_once(self):
        run_id = re.search(r"run (\S+) for", engine.start(self.repo, "profile it, p50")).group(1)
        folder = engine.open_run(self.repo, run_id).folder
        self.assertTrue(os.path.isdir(os.path.join(folder, "answers")))
        bad = os.path.join(self.tmp, "bad.json")
        with open(bad, "w") as handle:
            json.dump({"target": {"value": "cli", "source": "a guess"}}, handle)
        with self.assertRaises(base.ProfileError) as err:
            engine.answer(self.repo, run_id, bad)
        self.assertNotIn("REFUSED", str(err.exception))  # the command line adds it once

    def test_confirm_needs_the_plan_and_the_persons_words(self):
        run_id = self.answered()
        with self.assertRaises(base.ProfileError):
            engine.confirm(self.repo, run_id, "asked", "ok")  # no plan shown yet
        code, text = engine.make_plan(self.repo, run_id)
        self.assertIn(engine.LINE, text)
        self.assertIn("Should I do them too", text.split(engine.LINE)[1])
        with self.assertRaises(base.ProfileError):
            engine.confirm(self.repo, run_id, "asked", "")
        with self.assertRaises(base.ProfileError):
            engine.capture_item(self.repo, run_id, "latency", cmd="true")  # not confirmed

    def test_timing_needs_the_harness_measured_first(self):
        run_id = self.confirmed(start="warm")
        with self.assertRaises(base.ProfileError) as caught:
            engine.capture_item(self.repo, run_id, "latency", cmd="true")
        self.assertIn("qualify", str(caught.exception))

    def test_a_noisy_machine_waits_for_the_person(self):
        run_id = self.confirmed(start="warm")
        engine.qualify(self.repo, run_id, "true")
        with unittest.mock.patch.object(capture, "probe", return_value=NOISY):
            code, text = engine.capture_item(self.repo, run_id, "latency", cmd="true")
            self.assertEqual(code, base.WAIT)
            self.assertIn("VM, or sandbox", text)
            self.assertNotIn("latency", self.state(run_id)["captures"])
            engine.machine(self.repo, run_id, "go ahead anyway")
            code, _ = engine.capture_item(self.repo, run_id, "latency", cmd="true")
        self.assertEqual(code, base.OK)
        self.assertTrue(self.state(run_id)["captures"]["latency"][0]["busy"])
        engine.analyze(self.repo, run_id)
        self.assertIn("BUSY", self.state(run_id)["analysis"]["results"]["latency"]["flags"])

    def test_the_report_marks_busy_on_the_size_that_was_noisy_not_the_others(self):
        run_id = self.confirmed(take="scale", grows="yes", start="warm")
        engine.qualify(self.repo, run_id, "true")
        engine.machine(self.repo, run_id, "continue anyway")
        with unittest.mock.patch.object(capture, "probe", return_value=NOISY):
            engine.capture_item(self.repo, run_id, "scale", cmd="true", label="big")
        engine.capture_item(self.repo, run_id, "scale", cmd="true", label="small")
        engine.capture_item(self.repo, run_id, "latency", cmd="true")
        engine.analyze(self.repo, run_id)
        parts = {p["label"]: p["flags"] for p in self.state(run_id)["analysis"]["results"]["scale"]["parts"]}
        self.assertIn("BUSY", parts["big"])
        self.assertNotIn("BUSY", parts["small"])
        path = engine.report(self.repo, run_id).split("report: ")[1]
        text = open(path).read()
        self.assertRegex(text, r"- `big` \([^)]*BUSY[^)]*\): ")
        self.assertNotRegex(text, r"- `small` \([^)]*BUSY")
        self.assertIn("only where marked below", text)

    def test_a_level_that_needs_permission_waits_for_the_persons_ok(self):
        run_id = self.confirmed("profile it, p50", take="io", symptoms=("heavy_io",), start="warm")
        rel = engine.open_run(self.repo, run_id)
        rel.state["os"] = "darwin"
        rel.save()
        artifact = os.path.join(self.tmp, "trace.txt")
        with open(artifact, "w") as handle:
            handle.write("trace\n")
        code, text = engine.record(self.repo, run_id, "io", "sudo fs_usage -w -f filesys 123", file=artifact)
        self.assertEqual(code, base.WAIT)
        self.assertIn("GOING DEEPER", text)
        with self.assertRaises(base.ProfileError):
            engine.deeper(self.repo, run_id, 5, "short", "yes")
        engine.deeper(self.repo, run_id, 5, "wall time can't show which reads are slow", "yes, use sudo")
        code, _ = engine.record(self.repo, run_id, "io", "sudo fs_usage -w -f filesys 123", file=artifact)
        self.assertEqual(code, base.OK)

    def test_load_needs_enough_requests_and_times_each_from_its_intended_send(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            run_id = self.confirmed("p50 under load", target="server", concurrency="50 per second")
            url = f"http://127.0.0.1:{server.server_address[1]}/"
            with self.assertRaises(base.ProfileError):
                engine.capture_item(self.repo, run_id, "load", url=url, rate=2, seconds=1)
            code, out = engine.capture_item(self.repo, run_id, "load", url=url, rate=40, seconds=1)
            self.assertEqual(code, base.OK, out)
            rows = capture.read_jsonl(self.state(run_id)["captures"]["load"][0]["file"])
            self.assertEqual(len(rows), 40)
            self.assertTrue(all(r["ms"] >= r["service_ms"] - 0.5 for r in rows))
        finally:
            server.shutdown()

    def test_before_after_runs_interleaved_and_gets_a_verdict(self):
        run_id = self.confirmed("is head faster than base? p50", question="compare", base_ref="main", start="warm")
        engine.qualify(self.repo, run_id, "true")
        with self.assertRaises(base.ProfileError):
            engine.capture_item(self.repo, run_id, "before_after", base="true")
        code, _ = engine.capture_item(self.repo, run_id, "before_after", base="sleep 0.03", head="true")
        self.assertEqual(code, base.OK)
        rows = capture.read_jsonl(self.state(run_id)["captures"]["before_after"][0]["file"])
        self.assertEqual([r["side"] for r in rows[:4]], ["base", "head", "head", "base"])
        engine.analyze(self.repo, run_id)
        part = self.state(run_id)["analysis"]["results"]["before_after"]["parts"][0]
        self.assertEqual(part["difference"]["verdict"], "faster")

    def test_cold_warm_and_scale_need_labels(self):
        run_id = self.confirmed(take="all")  # cold_warm is an extra for a cli with no start state
        engine.qualify(self.repo, run_id, "true")
        with self.assertRaises(base.ProfileError):
            engine.capture_item(self.repo, run_id, "cold_warm", cmd="true")
        code, _ = engine.capture_item(self.repo, run_id, "cold_warm", cmd="true", label="cold")
        self.assertEqual(code, base.OK)

    def test_record_needs_how_and_exactly_one_source(self):
        run_id = self.confirmed(take="frames", target="ui", start="warm")
        samples = os.path.join(self.tmp, "s.txt")
        with open(samples, "w") as handle:
            handle.write("1.0\n2.0\n")
        with self.assertRaises(base.ProfileError):
            engine.record(self.repo, run_id, "frames", "x", samples=samples)
        with self.assertRaises(base.ProfileError):
            engine.record(self.repo, run_id, "frames", "my harness --frames", samples=samples, file=samples)
        with open(samples, "w") as handle:
            handle.write("1.0\nfast\n")
        with self.assertRaises(base.ProfileError):
            engine.record(self.repo, run_id, "frames", "my harness --frames", samples=samples)

    def test_timing_the_script_takes_itself_cant_be_handed_in(self):
        run_id = self.confirmed(start="warm")
        samples = os.path.join(self.tmp, "s.txt")
        with open(samples, "w") as handle:
            handle.write("1.0\n2.0\n")
        with self.assertRaises(base.ProfileError) as caught:
            engine.record(self.repo, run_id, "latency", "my own timing loop", samples=samples)
        self.assertIn("use `profile capture", str(caught.exception))

    def test_recorded_frame_times_get_the_noise_check(self):
        run_id = self.confirmed(take="frames", target="ui", start="warm")
        samples = os.path.join(self.tmp, "s.txt")
        with open(samples, "w") as handle:
            handle.write("1.0\n2.0\n")
        with unittest.mock.patch.object(capture, "probe", return_value=NOISY):
            code, text = engine.record(self.repo, run_id, "frames", "my harness --frames", samples=samples)
        self.assertEqual(code, base.WAIT)
        self.assertIn("MACHINE BUSY", text)

    def test_a_percentile_without_enough_samples_is_not_reported(self):
        run_id = self.confirmed("frame times, p95", target="ui", start="warm")
        samples = os.path.join(self.tmp, "s.txt")
        with open(samples, "w") as handle:
            handle.write("\n".join(str(1 + i / 10) for i in range(20)))
        engine.record(self.repo, run_id, "frames", "my harness --frames", samples=samples)
        engine.analyze(self.repo, run_id)
        text = open(engine.report(self.repo, run_id).split("report: ")[1]).read()
        self.assertIn("p95: not reported: 20 samples, and it needs 72", text)

    def test_notrun_needs_a_status_and_a_reason(self):
        run_id = self.confirmed(start="warm")
        with self.assertRaises(base.ProfileError):
            engine.notrun(self.repo, run_id, "latency", "SKIPPED", "the tool is not installed here")
        with self.assertRaises(base.ProfileError):
            engine.notrun(self.repo, run_id, "latency", "NOT_RUN", "no")
        engine.notrun(self.repo, run_id, "latency", "NOT_RUN", "the tool is not installed here")

    def test_analysis_needs_every_item_and_the_report_needs_a_fresh_analysis(self):
        run_id = self.confirmed(start="warm")
        with self.assertRaises(base.ProfileError):
            engine.analyze(self.repo, run_id)
        engine.qualify(self.repo, run_id, "true")
        engine.capture_item(self.repo, run_id, "latency", cmd="true")
        engine.analyze(self.repo, run_id)
        engine.capture_item(self.repo, run_id, "latency", cmd="true")
        with self.assertRaises(base.ProfileError):
            engine.report(self.repo, run_id)

    def test_a_harness_as_slow_as_the_target_is_flagged(self):
        run_id = self.confirmed(start="warm")
        engine.qualify(self.repo, run_id, "true")
        engine.capture_item(self.repo, run_id, "latency", cmd="true")
        engine.analyze(self.repo, run_id)
        self.assertIn("HARNESS_LIMITED", self.state(run_id)["analysis"]["results"]["latency"]["flags"])


class SleepTests(Home):
    def test_a_gap_between_wall_and_run_clocks_counts_as_sleep_and_drift_does_not(self):
        self.assertEqual(engine._slept((0.0, 0.0), (100.0, 99.5)), 0.0)
        self.assertEqual(engine._slept((0.0, 0.0), (1000.0, 995.0)), 0.0)
        self.assertGreater(engine._slept((0.0, 0.0), (1320.0, 164.0)), 1000)

    def test_a_capture_that_spans_a_sleep_is_refused_and_saves_nothing(self):
        run_id = self.confirmed(start="warm")
        engine.qualify(self.repo, run_id, "true")
        readings = iter([(0.0, 0.0), (1320.0, 164.0)])
        with unittest.mock.patch.object(engine, "_clocks", lambda: next(readings)):
            code, msg = engine.capture_item(self.repo, run_id, "latency", cmd="true")
        self.assertEqual(code, base.GATE)
        self.assertIn("slept", msg)
        self.assertEqual(self.state(run_id)["captures"], {})
        code, _ = engine.capture_item(self.repo, run_id, "latency", cmd="true")  # awake: saved
        self.assertEqual(code, base.OK)


class LaunchTests(unittest.TestCase):
    def test_a_plain_command_runs_without_a_shell_and_shell_syntax_keeps_one(self):
        self.assertEqual(capture.argv_for("./app --flag 'x y'"), ["./app", "--flag", "x y"])
        for cmd in ("a | b", "a > out", "echo $HOME", "ls *.txt", "X=1 app", "a && b"):
            self.assertIsNone(capture.argv_for(cmd), cmd)

    def test_a_run_past_its_timeout_is_killed_and_kept_as_a_timeout(self):
        row = capture._one("sleep 5", MACHINE_DIR, timeout=0.2)
        self.assertEqual(row["exit"], "timeout")
        self.assertLess(row["ms"], 2000)

    def test_env_reaches_the_command_without_a_wrapper(self):
        check = f"{shlex_quote(sys.executable)} -c \"import os,sys; sys.exit(0 if os.environ.get('PROFILE_T')=='1' else 3)\""
        rows = capture.timed(check, MACHINE_DIR, runs=2, warmups=0, env=dict(os.environ, PROFILE_T="1"))
        self.assertEqual([r["exit"] for r in rows], [0, 0])
        with self.assertRaises(base.ProfileError):
            engine._env(["NOEQUALS"])


class LoadTests(unittest.TestCase):
    def test_a_slow_reply_shows_in_the_requests_queued_behind_it(self):
        """With one worker and one slow reply, later requests go out late; timed from their intended send, they
        show the wait. Timed from the actual send, they wouldn't (coordinated omission)."""
        state = {"first": True}

        class Slow(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if state["first"]:
                    state["first"] = False
                    import time as _t
                    _t.sleep(0.3)
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            rows = capture.load(f"http://127.0.0.1:{server.server_address[1]}/", rate=20, seconds=1, workers=1)
        finally:
            server.shutdown()
        self.assertEqual(len(rows), 20)
        self.assertGreater(max(r["ms"] - r["service_ms"] for r in rows), 100)
        self.assertGreater(max(r["lag_ms"] for r in rows), 100)  # the queued requests went out late

    def test_the_send_wait_lands_on_time_when_long_sleeps_wake_late(self):
        """Models macOS timer coalescing: a sleep of 20 ms or more wakes 10 ms late, a short one 0.5 ms late."""
        clock = [0.0]

        def fake_sleep(x):
            clock[0] += x + (0.010 if x >= 0.02 else 0.0005)

        with unittest.mock.patch.object(capture.time, "perf_counter", lambda: clock[0]), \
                unittest.mock.patch.object(capture.time, "sleep", fake_sleep):
            capture.wait_until(0.3)
        self.assertLess(clock[0] - 0.3, 0.002)

    def test_a_late_client_is_flagged_and_an_on_time_one_is_not(self):
        on_time = [{"lag_ms": 0.2, "service_ms": 0.5} for _ in range(100)]
        late = [{"lag_ms": 8.0, "service_ms": 0.5} for _ in range(100)]
        slow_server = [{"lag_ms": 2.0, "service_ms": 200.0} for _ in range(100)]
        self.assertIsNone(capture.client_lag(on_time))
        self.assertEqual(capture.client_lag(late), (8.0, 0.5))
        self.assertIsNone(capture.client_lag(slow_server))  # 2 ms late against a 200 ms reply doesn't matter


class SetupTests(Home):
    def test_new_check_and_choose(self):
        setup.new("web", "acme/web")
        self.assertEqual(setup.check("web"), [])
        self.assertEqual(setup.choose("acme/web")[0], "web")
        self.assertEqual(setup.choose("acme/other")[0], None)

    def test_check_refuses_a_broken_setup(self):
        folder = setup.folder("acme")
        with open(os.path.join(folder, "config.toml"), "w") as handle:
            handle.write('repos = ["nope"]\nnoise_max = 2\nshiny = 1\n')
        os.remove(os.path.join(folder, "notes.md"))
        problems = "\n".join(setup.check("acme"))
        for word in ("unknown key", "repos", "noise_max", "notes.md"):
            self.assertIn(word, problems)

    def test_two_setups_for_one_repo_or_an_unknown_name_is_a_setup_problem(self):
        setup.new("dup", "acme/app")
        with self.assertRaises(base.SetupProblem):
            setup.choose("acme/app")
        with self.assertRaises(base.SetupProblem):
            setup.choose("acme/app", "missing")


class CliTests(Home):
    def test_samples_prints_the_minimum_runs(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["samples", "p99"]), base.OK)
        self.assertIn("368", out.getvalue())

    def test_options_before_the_double_dash_and_the_command_after_it_stay_apart(self):
        own, command = cli.split_command(["capture", "R", "latency", "--label", "cold", "--prep", "rm -f c", "--",
                                          "./app", "--flag", "x y"])
        args = cli._parser().parse_args(own)
        self.assertEqual((args.label, args.prep), ("cold", "rm -f c"))
        self.assertEqual(command, "./app --flag 'x y'")
        self.assertEqual(cli.split_command(["capture", "R", "latency"]), (["capture", "R", "latency"], ""))

    def test_the_launcher_runs(self):
        proc = subprocess.run([os.path.join(MACHINE_DIR, "bin", "profile"), "samples", "p95"], capture_output=True,
                              text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("72", proc.stdout)


class NameTests(unittest.TestCase):
    FORBIDDEN = re.compile(r"vercel|pranit|rauch|custom-to-fx|aig test|zig build|\bfx\b|libfx|fazxes|notion|\bzig\b",
                           re.I)

    def test_the_machine_names_no_repo_team_or_person(self):
        hits = []
        for root, dirs, files in os.walk(MACHINE_DIR):
            dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__")]
            for name in files:
                path = os.path.join(root, name)
                with open(path, encoding="utf-8", errors="replace") as handle:
                    for n, line in enumerate(handle, 1):
                        if self.FORBIDDEN.search(line):
                            hits.append(f"{os.path.relpath(path, MACHINE_DIR)}:{n}: {line.strip()[:80]}")
        self.assertEqual(hits, [])

    def test_the_names_check_finds_a_name(self):
        self.assertTrue(self.FORBIDDEN.search("see custom-to-fx/profile"))


if __name__ == "__main__":
    unittest.main()
