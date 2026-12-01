"""Breaks each check in a copy of the machine and confirms the tests fail. A mutation that survives is a check no test holds.

Each mutation runs only the test class that holds its check, so the whole run stays short.
Run: python3 factory-machines/profile/tests/mutations.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ST, QU, PL, EN, CA, SE, CL = ("lib/profiling/stats.py", "lib/profiling/questions.py", "lib/profiling/plan.py",
                              "lib/profiling/engine.py", "lib/profiling/capture.py", "lib/profiling/setup.py",
                              "lib/profiling/cli.py")
S, Q, P, E, L, U, C = "StatsTests", "QuestionTests", "PlanTests", "EngineTests", "LoadTests", "SetupTests", "CliTests"

# (file, exact text, replacement, what breaks, test class)
MUTATIONS = [
    (ST, "    return max(math.ceil(math.log(alpha / 2) / math.log(q)), math.ceil(math.log(alpha / 2) / math.log1p(-q)), 1)",
     "    return 1", "any percentile takes one sample", S),
    (ST, "    highs = [k for k in range(1, n + 1) if 1.0 - below(k) <= alpha / 2]", "    highs = [n]",
     "a tail interval exists at any sample size", S),
    (ST, "    rank = max(1, math.ceil(q * len(ordered)))", "    rank = max(1, int(q * len(ordered)))",
     "percentiles aren't the nearest rank", S),
    (ST, "    k = int(len(ordered) * trim)", "    k = 0", "one interrupted run makes the machine noisy", S),
    (ST, "    if low > 0:\n        verdict = \"slower\"", "    if False:\n        verdict = \"slower\"",
     "a slower head isn't called slower", S),
    (QU, "        if not SOURCE.match(source):", "        if False:", "an answer without a source is accepted", Q),
    (QU, "            if source != \"unknown\":", "            if False:", "an unknown value with a source is accepted", Q),
    (QU, "        if source == \"unknown\":", "        if False:", "a known value without a source is accepted", Q),
    (QU, "        if q[\"type\"] == \"choice\" and value not in q[\"choices\"]:", "        if False:",
     "any choice is accepted", Q),
    (QU, "        if qid not in wanted:", "        if False:", "an answer to no question is accepted", Q),
    (PL, "    if \"spiky\" in symptoms:", "    if False:", "spikes don't add the tail", P),
    (PL, "    if symptoms & {\"slower_over_time\", \"memory_grows\"}:", "    if False:", "growth adds no memory tracking", P),
    (PL, "    if question == \"compare\":", "    if False:", "a comparison question adds no before_after", P),
    (PL, "    if question == \"why_slow\" or \"high_cpu\" in symptoms:", "    if False:", "why-slow adds no CPU profile", P),
    (PL, "    if \"hangs\" in symptoms:", "    if False:", "a hang adds no off-CPU capture", P),
    (PL, "    if \"heavy_io\" in symptoms:", "    if False:", "heavy I/O adds no I/O capture", P),
    (PL, "    if target in (\"cli\", \"process\") and start == \"unknown\" and", "    if False and", "a CLI gets no cold_warm", P),
    (PL, "    if target == \"server\" and (question == \"capacity\" or concurrency not in (\"none\", \"unknown\", \"1\", \"\")):",
     "    if target == \"server\":", "load is added for a server with no load", P),
    (PL, "    if target == \"ui\":", "    if False:", "a screen gets no frame timing", P),
    (PL, "        if extra_id not in taken and extra_id not in {e[0] for e in out}:",
     "        if extra_id not in {e[0] for e in out}:", "an asked kind is offered again as an extra", P),
    (PL, "    return max([floor] + [stats.min_samples(q) for q in percentiles])", "    return floor",
     "runs ignore the percentiles", P),
    (PL, "        if unknown:\n            raise ValueError", "        if False:\n            raise ValueError",
     "an unknown extra is accepted", P),
    (PL, "    percentiles = sorted(set(plan[\"percentiles\"]) | ({0.99} if tail else set()))",
     "    percentiles = sorted(set(plan[\"percentiles\"]))", "taking the tail adds no p99", P),
    (PL, "        if need and not may_sudo:", "        if need:", "allowed sudo still asks", P),
    (PL, "        lines.append(\"Should I do them too, or stick with what you asked?\")",
     "        lines.append(\"Doing all of them.\")", "the plan doesn't ask the person", P),
    (EN, "    if problems:\n        raise ProfileError(\"fix and hand in again:",
     "    if False:\n        raise ProfileError(\"fix and hand in again:", "a bad round is accepted", E),
    (EN, "    if rel.state[\"stage\"] != \"plan\":\n        raise ProfileError(\"finish the questionnaire first\"",
     "    if False:\n        raise ProfileError(\"finish the questionnaire first\"", "a plan is built mid-questionnaire", E),
    (EN, "        raise ProfileError(\"record the person's answer word for word with --quote\")", "        pass",
     "a plan is confirmed without the person's words", E),
    (EN, "            if not rel.state[\"qualify\"]:", "            if False:", "timing runs without measuring the harness", E),
    (EN, "    if noisy and not rel.state[\"machine\"]:", "    if False:", "a noisy machine doesn't stop", E),
    (EN, "            entry.update(busy=busy, noise=got[\"variation\"])\n        if kind[\"capture\"] == \"timed\":",
     "            entry.update(noise=got[\"variation\"])\n        if kind[\"capture\"] == \"timed\":",
     "a busy capture isn't marked", E),
    (EN, "            flags = [\"BUSY\"] if entry.get(\"busy\") else []", "            flags = []",
     "the analysis drops the BUSY flag", E),
    (EN, "    if str(level) in rel.state[\"deeper\"]:\n        return", "    if True:\n        return",
     "a level needing permission doesn't wait", E),
    (EN, "    if len((why or \"\").strip()) < 12:", "    if False:", "a deeper level needs no reason", E),
    (EN, "            if rate * seconds < item[\"runs\"]:", "            if False:", "load with too few requests is accepted", E),
    (CA, "        order = [(\"base\", base), (\"head\", head)] if i % 2 == 0 else [(\"head\", head), (\"base\", base)]",
     "        order = [(\"base\", base), (\"head\", head)]", "before/after always runs base first", E),
    (CA, "    if killed:\n", "    if False:\n", "a killed run isn't marked as a timeout", "LaunchTests"),
    (PL, "    if \"load\" in taken:\n", "    if False:\n", "latency under load isn't offered its tail", P),
    (EN, "            part[\"flags\"] = flags", "            part[\"flags\"] = []",
     "a noisy size's BUSY flag isn't on its own line", E),
    (EN, "        if len(timed) > 1 and any(", "        if False and any(",
     "the heading doesn't say the flags cover only some sizes", E),
    (PL, "    if questions.value(answers, \"grows_with_data\") == \"yes\":", "    if False:",
     "work that grows with the data isn't offered scale", P),
    (EN, "    os.makedirs(os.path.join(folder, \"answers\"), exist_ok=True)", "    pass",
     "the answers folder the questionnaire names doesn't exist", E),
    (CA, "        time.sleep(left - 0.015 if left > 0.02 else min(left, 0.001))", "        time.sleep(left)",
     "a long send wait wakes late and the client lags", L),
    (PL, "([0.5] if question == \"why_slow\" else DEFAULT_PERCENTILES)", "DEFAULT_PERCENTILES",
     "a why question times the full spread", P),
    (PL, " and question != \"why_slow\":  #", ":  #", "a why question is offered cold vs warm", P),
    (CA, "    return (lag, median) if lag > max(1.0, 0.1 * median) else None",
     "    return (lag, median) if lag > 1.0 else None", "a client 2 ms late against a 200 ms reply is flagged", L),
    (CA, "                                \"lag_ms\": (sent - intended) * 1000, \"status\": status})",
     "                                \"lag_ms\": 0.0, \"status\": status})", "the client's lateness isn't kept", L),
    (EN, "    if slept:\n        return GATE", "    if False:\n        return GATE", "a capture across a sleep is saved",
     "SleepTests"),
    (CA, "    if any(ch in SHELL_SYNTAX for ch in cmd):\n        return None", "    if False:\n        return None",
     "shell syntax runs without a shell", "LaunchTests"),
    (CA, "                samples.append({\"i\": i, \"ms\": (done - intended) * 1000,",
     "                samples.append({\"i\": i, \"ms\": (done - sent) * 1000,", "load hides queued waits", L),
    (EN, "            if item[\"kind\"] == \"cold_warm\" and label not in (\"cold\", \"warm\"):", "            if False:",
     "cold_warm runs without a label", E),
    (EN, "    if len((how or \"\").strip()) < 8:", "    if False:", "a record without how it was made is accepted", E),
    (EN, "    if bool(file) == bool(samples):", "    if False:", "a record with two sources is accepted", E),
    (EN, "    if samples and kind[\"capture\"] in (\"timed\", \"compared\", \"load\"):", "    if False:",
     "timing the script should take is handed in past the noise check", E),
    (EN, "        if samples:  # timing from a harness the script can't drive still gets the noise check", "        if False:",
     "recorded frame times skip the noise check", E),
    (EN, "                except ValueError as err:\n                    raise ProfileError(f\"{samples}:{n} is not a number",
     "                except ValueError:\n                    continue\n                    raise ProfileError(f\"{samples}:{n} is not a number",
     "a sample that isn't a number is skipped", E),
    (EN, "    if status not in STATUSES:", "    if False:", "any not-run status is accepted", E),
    (EN, "        raise ProfileError(\"give the reason: what was missing or what got in the way\")", "        pass",
     "a not-run item needs no reason", E),
    (EN, "    if missing:\n        raise ProfileError(f\"not captured yet", "    if False:\n        raise ProfileError(f\"not captured yet",
     "analysis runs with items missing", E),
    (EN, "        fresh.state[\"analysis\"] = None\n        fresh.save()\n    return OK, f\"captured",
     "        fresh.save()\n    return OK, f\"captured", "a new capture leaves the old analysis standing", E),
    (EN, "\"interval\": list(ci) if ci else None,", "\"interval\": list(ci) if ci else [0, 0],",
     "a percentile with too few samples is reported", E),
    (EN, "                if kind[\"capture\"] == \"timed\" and harness is not None and part[\"median\"] > 0 and harness / part[\"median\"] > 0.5:",
     "                if False:", "a harness as slow as the target isn't flagged", E),
    (CL, "    if \"--\" in argv:", "    if False:", "the command after -- is parsed as profile's own options", C),
    (SE, "    out = [f\"config.toml: unknown key {k!r}\" for k in raw if k not in DEFAULTS]", "    out = []",
     "unknown setup keys are accepted", U),
    (SE, "    if not isinstance(conf[\"noise_max\"], (int, float)) or not 0 < conf[\"noise_max\"] < 1:", "    if False:",
     "any noise limit is accepted", U),
    (SE, "    if len(matching) > 1:", "    if False:", "two setups for one repo are accepted", U),
    (SE, "    if not os.path.isfile(os.path.join(folder(name), \"notes.md\")):", "    if False:",
     "a setup without notes is accepted", U),
]


def main() -> int:
    survivors = 0
    for path, old, new, what, target in MUTATIONS:
        tmp = tempfile.mkdtemp(prefix="profile-mutant-")
        try:
            copy = os.path.join(tmp, "profile")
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
            proc = subprocess.run([sys.executable, "-m", "unittest", f"test_profile.{target}"],
                                  cwd=os.path.join(copy, "tests"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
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
