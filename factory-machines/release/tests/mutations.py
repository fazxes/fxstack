"""Breaks each check in a copy of the machine and confirms the tests fail. A mutation that survives is a check no test holds.

Each mutation runs only the test class that holds its check, so the whole run stays short.
Run: python3 factory-machines/release/tests/mutations.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CL, NUM, ENG, SET = "lib/release/changelog.py", "lib/release/numbers.py", "lib/release/engine.py", "lib/release/setup.py"
C, F, R, W, V, S = ("ChangelogTests", "FileEditTests", "RepoTests", "WatchTests", "VerifyAndTaskTests", "SetupTests")

# (file, exact text, replacement, what breaks, test class)
MUTATIONS = [
    (CL, 'if not lines or lines[0].strip() != f"## {version}":', "if False:", "any heading is accepted", C),
    (CL, "        if marker in entry:", "        if False:", "release markers in the entry are accepted", C),
    (CL, 'if len(summary) > conf["summary_max"]:', "if False:", "a long summary is accepted", C),
    (CL, '        problems.append("the summary must be one bold paragraph right after the heading, as **...**")',
     "        pass", "a missing bold summary is accepted", C),
    (CL, "if _gains(bullets) and not _gains(summary):", "if False:", "a summary without the measured gain is accepted", C),
    (CL, 'if name not in conf["sections"]:', "if False:", "any section heading is accepted", C),
    (CL, "        if name in seen:", "        if False:", "a section used twice is accepted", C),
    (CL, "        if not bullets:", "        if False:", "an empty section is accepted", C),
    (CL, 'if bullet.startswith("**"):', "if False:", "a bold name in front of a bullet is accepted", C),
    (CL, "if not bullet.rstrip(\")\\\"'`\").endswith(\".\"):", "if False:", "a bullet without a period is accepted", C),
    (CL, 'if len(bullet) > conf["bullet_max"]:', "if False:", "a long bullet is accepted", C),
    (CL, '            problems.append(f"\\"{text[:40]}\\" is neither a ### section nor a - bullet; after the summary, write only those")',
     "            pass", "loose text after the summary is accepted", C),
    (CL, '(PR_REF, "no PR or issue numbers in public copy"), ', "", "PR numbers are accepted", C),
    (CL, '(HASH, "no commit hashes in public copy"),', "", "commit hashes are accepted", C),
    (CL, '(MENTION, "no mentions or contributor names in public copy")', "", "mentions are accepted", C),
    (CL, '        problems.append(f"\\"{found}\\": nothing in public copy credits AI or a tool")', "        pass",
     "credit to AI is accepted", C),
    (CL, "            if found != product:", "            if False:", "a misspelled product name is accepted", C),
    (CL, "if phrase and re.search(", "if False and re.search(", "a banned phrase is accepted", C),
    (CL, 'problems += numbers.check("\\n".join(lines[1:]), evidence)', "pass", "numbers go unchecked", C),
    (NUM, "if (unit and key not in with_unit) or (not unit and number not in plain):", "if False:",
     "a number that is not in the evidence is accepted", C),
    (NUM, "if not (occurrences and all(qualifiers) and not _qualified_in_clause(text, start)):", "if True:",
     "a dropped \"up to\" is accepted", C),
    (CL, 'value = str(coverage.get(key, "")).strip()', 'value = str(coverage.get(key, "in")).strip()',
     "a PR missing from coverage counts as in", C),
    (CL, "if len(reason) < REASON_MIN:", "if False:", "an out without a reason is accepted", C),
    (CL, "if str(key) not in numbers_:", "if False:", "coverage of a PR outside the release is accepted", C),
    (CL, "if numbers_ and not included:", "if False:", "a changelog with every PR left out is accepted", C),
    (CL, "if len(matches) != 1:", "if not matches:", "a version pattern matching twice is accepted", F),
    (CL, "kept = [line for line in text.splitlines() if line.strip() not in (start, end)]", "kept = text.splitlines()",
     "older entries keep their markers", F),
    (ENG, "    if left_out:\n", "    if False:\n", "the reply hides the PRs left out", R),
    (ENG, "        if len(text) > NOTE_MAX:", "        if False:", "a long note is accepted", R),
    (ENG, '        elif re.search(r"[.!?]\\s+\\S", text):', "        elif False:", "a note of several sentences is accepted", R),
    (ENG, "    if len(notes) > NOTES_MAX:", "    if False:", "any number of notes is accepted", R),
    (ENG, 'if git(checkout, "tag", "--list", tag).strip():', "if False:", "a version that is already tagged starts", R),
    (ENG, '    if os.path.isfile(os.path.join(folder, "state.json")):', "    if False:", "a release starts twice", R),
    (ENG, 'if not rel.state.get("checked") or rel.state["checked"] != _entry_hash(rel):', "if False:",
     "an unchecked or changed changelog can be approved", R),
    (ENG, "        if hashlib.sha256(text.encode()).hexdigest() != digest:", "        if False:",
     "evidence edited after it was recorded counts", R),
    (ENG, "        texts.append(text)\n", "        texts.append(text)\n        texts += [read_text(os.path.join(d, f)) "
     "for d, _, fs in os.walk(rel.path(\"evidence\")) for f in fs]\n", "hand-written evidence counts", R),
    (ENG, 'rel.state.update(until_sha=head, approved=None, checked=None, stage="changelog")',
     "rel.state.update(until_sha=head)", "late PRs keep the old approval", R),
    (ENG, 'if state["stage"] != "cut" or not state.get("approved"):', "if False:", "an unapproved changelog is cut", R),
    (ENG, 'if state["approved"]["hash"] != _entry_hash(rel):', "if False:", "a changelog edited after approval is cut", R),
    (ENG, "        if have_ != want:", "        if False:", "the wrong git identity commits the release", R),
    (ENG, "    if new:\n", "    if False:\n", "PRs merged after the approval are left out of the cut", R),
    (ENG, 'if git(checkout, "branch", "--list", branch).strip() or git(checkout, "ls-remote", "--heads", "origin", branch).strip():',
     "if False:", "an existing release branch is reused", R),
    (ENG, '    if dry_run:\n        return f"dry run: committed', '    if False:\n        return f"dry run: committed',
     "a dry run pushes", R),
    (ENG, '"--match-head-commit", state["pr"]["head"]])', "])", "the merge doesn't pin the head", R),
    (ENG, 'if view.get("headRefOid") != state["pr"]["head"]:', "if False:", "a PR whose head moved is merged", R),
    (ENG, 'if name in conf["approve"] and name not in conf["final"]:', 'if name in conf["approve"] or name in conf["final"]:',
     "the gate that publishes is approved", W),
    (ENG, 'if name in conf["approve"] and name not in conf["final"]:', 'if name not in conf["final"]:',
     "a gate the setup doesn't name is approved", W),
    (ENG, "        if once and rel.done(key):\n            return", "        if False:\n            return",
     "a standing action runs twice", W),
    (ENG, '"-f", "comment=Approved by the release script, as the setup allows"], once=False)',
     '"-f", "comment=Approved by the release script, as the setup allows"])', "signing is approved only once a run", W),
    (ENG, 'r.get("conclusion") not in ("skipped", "cancelled")', "True",
     "a skipped publish run counts as the one that publishes", W),
    (ENG, 'own + ([min(started, key=lambda r: r["createdAt"])] if started else [])', "own",
     "the publish run the release run started is never watched", W),
    (ENG, "any(0 <= _seconds(r[\"createdAt\"]) - end <= FOLLOW_WINDOW for end in ends)", "True",
     "a publish run made before the release run completed counts", W),
    (ENG, 'if pr_head and r.get("headSha") == pr_head and r.get("status") != "completed":', "if False:",
     "the superseded run on the PR head is left running", W),
    (ENG, 'if r.get("headSha") != merge_sha and r.get("status") in WAITING and r.get("createdAt", "") < first:', "if False:",
     "an older waiting run keeps blocking", W),
    (ENG, 'allowed = failed and all(any(fnmatch.fnmatch(n, p) for p in conf["rerun_once"]) for n in failed)',
     "allowed = bool(failed)", "any failure is rerun", W),
    (ENG, 'expected = conf["expect_runs"] or conf["workflows"]', 'expected = conf["workflows"][:1]',
     "watching ends before every expected run succeeds", W),
    (ENG, '        if observe:\n            did.append("would " + what)', '        if False:\n            did.append("would " + what)',
     "observing takes actions", W),
    (ENG, 'if latest != state["version"]:', "if False:", "a stale npm latest passes verify", V),
    (ENG, "            if want not in got:", "            if False:", "a stale download pointer passes verify", V),
    (ENG, "    if why:\n        raise ReleaseError", "    if False:\n        raise ReleaseError", "a task is done before its time", V),
    (ENG, '        if merged != "MERGED":', "        if False:", "an open PR counts as a done task", V),
    (ENG, 'if len((evidence or "").strip()) < 12:', "if False:", "a note task is done with no evidence", V),
    (SET, "    for env in both:", "    for env in []:", "a gate in both approve and final is accepted", S),
    (SET, 'out = [f"config.toml: unknown key {k!r}" for k in raw if k not in DEFAULTS]', "out = []",
     "unknown setup keys are accepted", S),
    (SET, 'if task.get("when") not in WHEN:', "if False:", "a task with a bad when is accepted", S),
    (SET, 'if "version" not in re.compile(conf["version_pattern"]).groupindex:', "if False:",
     "a version pattern without its group is accepted", S),
]


def main() -> int:
    survivors = 0
    for path, old, new, what, target in MUTATIONS:
        tmp = tempfile.mkdtemp(prefix="release-mutant-")
        try:
            copy = os.path.join(tmp, "release")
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
            proc = subprocess.run([sys.executable, "-m", "unittest", f"test_release.{target}"], cwd=os.path.join(copy, "tests"),
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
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
