"""Breaks each check in a copy of the machine and confirms the tests fail. A mutation that survives is a check no test holds.

Run: python3 factory-machines/review/tests/mutations.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (file, exact text, replacement, what breaks)
MUTATIONS = [
    ("lib/review/answers.py", "elif _norm(quote) not in ctx.pr_text:", "elif False:", "quotes are not checked against the PR"),
    ("lib/review/answers.py", "err = refs.check_cite(cite, ctx.head_wt, ctx.base_wt)\n        problems.append(err) if err",
     "err = None\n        problems.append(err) if err", "cites are not checked"),
    ("lib/review/answers.py", "elif expect == \"fail\" and all(passed(r) for r in side_runs):", "elif False:",
     "a check that passes on main is accepted"),
    ("lib/review/answers.py", "elif expect == \"pass_unless_base_fails\" and not any(passed(r) for r in side_runs):",
     "elif False:", "a failure the PR caused is accepted"),
    ("lib/review/answers.py", "if expect == \"pass\" and not any(passed(r) for r in side_runs):", "if False:",
     "a failing run on the PR is accepted"),
    ("lib/review/answers.py", "groups = [[r for r in runs if r[\"cmd\"] == c] for c in commands] if commands else [runs]",
     "groups = [runs for c in commands] if commands else [runs]", "the repo's own command need not be run exactly"),
    ("lib/review/answers.py", "\"search\": bool(searches),", "\"search\": True,", "a search need not be run"),
    ("lib/review/answers.py", "elif rec[\"q\"] != qid and ref not in reused:", "elif False:", "another sub-topic's run counts without being declared"),
    ("lib/review/answers.py", "elif rec[\"q\"] != qid and rec[\"q\"] not in ctx.answered and rec[\"q\"] != HARD:", "elif False:",
     "a run from an unanswered sub-topic can be reused"),
    ("lib/review/answers.py", "elif not ctx.log_ok(rec):", "elif False:", "a changed run log is accepted"),
    ("lib/review/answers.py", "missing = [i for i in expected if i not in items]", "missing = []",
     "list items can be skipped"),
    ("lib/review/answers.py", "text.check_text(\"reason\", ans.get(\"reason\"), 40, problems)", "pass",
     "vague or empty reasons are accepted"),
    ("lib/review/answers.py", "if not (quotes or cites or records or links", "if False and not (quotes or cites or records or links",
     "a problem needs no proof"),
    ("lib/review/answers.py", "text.check_text(\"fix\", ans.get(\"fix\"), 20, problems)", "pass", "a problem needs no fix"),
    ("lib/review/answers.py", "if q.get(\"any_of\") and not any(have[k] for k in q[\"any_of\"]):", "if False:",
     "a light fine answer needs no proof"),
    ("lib/review/answers.py", "allowed = [\"fine\", \"problem\"] + ([\"not_applicable\"] if q.get(\"agent_na\") else [])",
     "allowed = [\"fine\", \"problem\", \"not_applicable\"]", "any sub-topic can be called not applicable"),
    ("lib/review/answers.py", "and ctx.facts.get(\"mermaid_blocks\", 0) < 2", "and False", "the before and after diagrams are not required"),
    ("lib/review/answers.py", "if q.get(\"item_ref\") == \"search\" and not any(", "if False and not any(",
     "reuse items need not name a search"),
    ("lib/review/engine.py", "            if qid not in open_ids:\n                refused.append(", "            if False:\n                refused.append(",
     "sub-topics of a later area can be answered"),
    ("lib/review/engine.py", "if not ok(head) and base and ok(base):", "if False:", "a test the PR breaks passes the hard checks"),
    ("lib/review/packs.py", "and counts[\"head\"][1] > counts[\"base\"][1]:", "and False:", "newly skipped tests pass the hard checks"),
    ("lib/review/packs.py", "    if cached[\"head\"] or cached[\"base\"]:", "    if False:",
     "a test step that reused an earlier run counts as a newly skipped test"),
    ("lib/review/engine.py", "verdict = \"problem\" if broke or unclear else \"fine\"", "verdict = \"problem\" if broke else \"fine\"",
     "test counts that cannot be compared pass the hard checks"),
    ("lib/review/engine.py", "if used >= cap and len(reason.strip()) < 20:", "if False:", "the run cap needs no reason"),
    ("lib/review/facts.py", "            if name and (line - 1) in test_lines:\n                continue\n", "",
     "test helpers count as new product code"),
    ("lib/review/engine.py", "state=\"done\", exit=-1, seconds=0, sha256=digest", "state=\"running\", exit=-1, seconds=0, sha256=digest",
     "a check that cannot run leaves the review waiting"),
    ("lib/review/engine.py", "return file_lock(os.path.join(review_home(), \"test-suites.lock\"))", "return contextlib.nullcontext()",
     "test suites run at the same time"),
    ("lib/review/base.py", "fcntl.flock(handle, fcntl.LOCK_EX)", "pass", "another process can take the lock while one holds it"),
    ("lib/review/engine.py", "            if review.name == name:\n                return review",
     "            if True:\n                return review", "a command can act on another session's review"),
    ("lib/review/engine.py", "if not run.get(\"finished\") and (run[\"target\"][\"pr\"], run[\"target\"][\"head_sha\"]) == (info[\"pr\"], info[\"head_sha\"]):",
     "if False:", "the same change can be opened twice"),
    ("lib/review/engine.py", "    notes += _drop_worktrees(run)\n", "    notes += []\n", "a finished review leaves its worktrees behind"),
    ("lib/review/custom.py", "elif len(reason) < 20:", "elif False:", "a custom setup can turn a sub-topic off with no reason"),
    ("lib/review/custom.py", "chosen = [n for n in names() if repo_id in repos(n)]", "chosen = []",
     "a setup that lists the repo is not used"),
    ("lib/review/custom.py", "        if not os.path.isdir(folder(n)):", "        if False:", "an unknown --with is ignored"),
    ("lib/review/custom.py", "    if os.path.exists(path):\n        raise", "    if False:\n        raise", "a setup can be made over another"),
    ("lib/review/cli.py", "return GATE\n            out = f\"custom-to-", "return OK\n            out = f\"custom-to-",
     "custom check passes a broken setup"),
    ("lib/review/engine.py", "if not (head and base and not answers.passed(head) and answers.passed(base)):\n            return None",
     "if True:\n            return None", "a failure on the PR alone is not run again before it counts"),
    ("lib/review/engine.py", "if q[\"status\"] == OPEN and not q.get(\"script\")), None)", "if q[\"status\"] == OPEN), None)",
     "the agent waits on the hard checks"),
    ("lib/review/engine.py", "if not any(found.get(f) for f in q[\"applies\"]):", "if False:", "every sub-topic is asked whatever the change"),
    ("lib/review/engine.py", "if failed:\n        return \"DOES NOT DELIVER\", changed", "if False:\n        return \"DOES NOT DELIVER\", changed",
     "a blocking failure does not change the verdict"),
    ("lib/review/engine.py", "if changed:\n        return", "if False:\n        return", "a changed run log does not change the verdict"),
    ("lib/review/engine.py", "if k not in (\"TMUX\", \"TMUX_PANE\")", "if True", "runs can reach the agent's terminal session"),
    ("lib/review/facts.py", "\"code_changed\": any(not change.is_doc(p) for p in files),", "\"code_changed\": True,",
     "a docs-only change counts as code"),
    ("lib/review/facts.py", "and not change.is_test(r.split(\":\", 1)[0])]", "]", "tests count as callers"),
    ("lib/review/facts.py", "if name and name not in old and name not in seen:", "if False:", "new functions are not listed"),
    ("lib/review/answers.py", "elif expect == \"finished\" and all(r.get(\"timed_out\") for r in side_runs):", "elif False:",
     "a run that was cut off counts as proof"),
    ("lib/review/engine.py", "min(timeout, limit) if limit else timeout", "timeout", "the time limit is not applied"),
    ("lib/review/engine.py", "        if busy:  #", "        if False:  #", "the agent's runs can share the machine"),
    ("lib/review/packs.py", "return marked + touched", "return [p for p in packs if p in marked or p in touched]",
     "a language the change only touches picks the commands"),
    ('lib/review/answers.py', '        if q.get("cover_all"):\n            problems += _list_problems(q, items, ctx, False)',
     '        if False:\n            problems += _list_problems(q, items, ctx, False)', 'a bug found in one file ends the reading'),
    ('lib/review/questions.py', 'if q.get("cover_all") and not q.get("list"):',
     'if False:', 'cover_all without a list is accepted'),
    ('lib/review/facts.py', ' or any(rx.search(text) for text in d.get("removed", []))',
     '', 'a removed lock is not a concurrency change'),
    ("lib/review/facts.py", "        if near:\n",
     "        if False:\n", "code next to a lock is not concurrent code"),
    ("lib/review/facts.py", "for i in range(max(0, n - 1 - near), min(len(lines), n + near))",
     "for i in range(len(lines))", "a lock anywhere in the file makes the change concurrent"),
    ("lib/review/facts.py", "[Mm]utex",
     "Mutex", "a lowercase mutex is not seen"),
    ('lib/review/facts.py', '"prod_files": list(prod)',
     '"prod_files": list(change.status)', 'the bug pass lists test files'),
    ('questions.toml', 'proof = ["search"]\napplies = ["code_changed"]\nblocking = false\nenough = "One search for each fix',
     'proof = ["search"]\napplies = ["code_changed"]\nblocking = true\nenough = "One search for each fix', 'the same mistake elsewhere blocks'),
    ('questions.toml', 'cover_all = true\napplies = ["code_changed"]\nblocking = true',
     'cover_all = true\napplies = ["code_changed"]\nblocking = false', 'the bug pass does not block'),
    ('questions.toml', 'applies = ["code_changed"]\nblocking = false\nenough = "One check of the riskiest',
     'applies = ["code_changed"]\nblocking = true\nenough = "One check of the riskiest', 'the last look blocks'),
    ('questions.toml', 'or cut text in the middle of a character?"\nany_of = ["cite"]\napplies = ["code_changed"]\nblocking = true',
     'or cut text in the middle of a character?"\nany_of = ["cite"]\napplies = ["code_changed"]\nblocking = false', 'a wrong number or unit does not block'),
    ("lib/review/cli.py", "shlex.join(rest)", '" ".join(rest)', "an agent run loses its quotes"),
    ("lib/review/engine.py", "    if runner:\n", '    if rec["q"] == HARD and runner:\n', "agent runs skip the runner"),
    ("lib/review/engine.py", 'if runner and _names_runner(cmd, runner["prefix"]):', "if False:", "a run can name the runner itself"),
    ("lib/review/engine.py", "            cmd = _staged_command(cmd, scratch, staged)", "            pass",
     "a scratch script is not staged for the runner"),
    ("lib/review/engine.py", 'q["answer"] = {"partial": True, "reason": ans["reason"], "items": ans["items"]}', "pass",
     "partial answers are not saved"),
    ("lib/review/answers.py", "SAME_TEXT_MAX = 5", "SAME_TEXT_MAX = 99", "the same-text limit is off"),
    ("lib/review/engine.py", '("base_sha", "head_sha")', '("head_sha",)', "a carried item is taken without the base check"),
    ("lib/review/engine.py", '("base_sha", "head_sha")', '("base_sha",)', "a carried item is taken without the head check"),
    ("lib/review/answers.py", '    if q.get("cover_all"):\n        problems += _same_text_problems(items)', '    if True:\n        problems += _same_text_problems(items)',
     "the same-text limit applies to every list"),
    ("lib/review/engine.py", "    if still_open:\n        raise Refused(", "    if False:\n        raise Refused(",
     "a second run of a PR can start while one is open"),
    ("lib/review/engine.py", "    if used[family] >= limits[family]:", "    if False:", "a PR can go past its runs for a model"),
    ("lib/review/engine.py", "    if not model:\n        raise Refused(", "    if False:\n        raise Refused(",
     "a PR run with limits set needs no model"),
    ("lib/review/engine.py", "    if not family:\n        raise Refused(", "    if False:\n        raise Refused(",
     "a model no limit names is accepted"),
    ("lib/review/engine.py", "used[family if family in used else first] += 1", "used[family] = used.get(family, 0) + 1",
     "a run that recorded no family is not counted"),
    ("lib/review/engine.py", "isinstance(v, int) and not isinstance(v, bool) and v >= 0", "isinstance(v, int)",
     "a negative or true/false limit is accepted"),
    ("lib/review/engine.py", "    return idle > LEFT_BEHIND_SECONDS", "    return False",
     "a run whose session ended blocks its PR for ever"),
    ("lib/review/engine.py", "        q.update(status=NA, why=why)", "        pass", "the run after a finished one asks everything again"),
    ("lib/review/engine.py", ' or (q["id"] in was and q["blocking"]):', ":",
     "a fix check does not ask the earlier blocking problems"),
]


def run_tests(machine: str) -> bool:
    env = dict(os.environ)
    env.pop("FX_FACTORY_HOME", None)
    try:
        proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", os.path.join(machine, "tests")],
                              capture_output=True, text=True, env=env, timeout=300)
    except subprocess.TimeoutExpired:
        return False  # a hang is a failing test run, so the mutation is caught
    return proc.returncode == 0


def main() -> int:
    survived = []
    for path, old, new, what in MUTATIONS:
        tmp = tempfile.mkdtemp(prefix="review-mut-")
        try:
            machine = os.path.join(tmp, "factory-machines", "review")
            shutil.copytree(MACHINE_DIR, machine, ignore=shutil.ignore_patterns("__pycache__"))
            target = os.path.join(machine, path)
            with open(target) as handle:
                text = handle.read()
            if text.count(old) != 1:
                print(f"STALE   {path}: the text to break is not there exactly once: {old[:60]!r}")
                survived.append(what)
                continue
            with open(target, "w") as handle:
                handle.write(text.replace(old, new))
            if run_tests(machine):
                print(f"SURVIVED  {what}")
                survived.append(what)
            else:
                print(f"caught    {what}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(MUTATIONS) - len(survived)}/{len(MUTATIONS)} mutations caught")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
