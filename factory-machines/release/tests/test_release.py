"""Contract tests for the release machine. Every check has a case it must pass and one it must refuse.

Run: python3 -m unittest discover -s factory-machines/release/tests
"""

import contextlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock

MACHINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(MACHINE_DIR, "lib"))

from release import base, changelog, cli, engine, setup  # noqa: E402

ENTRY = textwrap.dedent("""\
    ## 0.2.0

    **Search is up to 12× faster. The binary is 8.5% smaller.**

    ### Improvements

    - Search is up to 12× faster in a 10,000-file workspace.
    - The binary is 8.5% smaller than in the previous release.

    ### Bug Fixes

    - Pasting a long prompt no longer drops its last line.
    """)
EVIDENCE = ("## #11 Faster search\n\nSearch is up to 12× faster in a 10,000-file workspace.\n\n"
            "## #12 Smaller binary\n\nThe binary is 8.5% smaller.\n\n## #13 Fix paste\n")
PRS = [{"number": 11, "title": "Faster search"}, {"number": 12, "title": "Smaller binary"},
       {"number": 13, "title": "Fix paste"}]
COVERAGE = {"11": "in", "12": "in", "13": "in"}
CONF = dict(setup.DEFAULTS, product="acme", banned=[{"phrase": "OpenRouter", "use": "nothing; never name a competitor"}])


MEASURE = [sys.executable, "-c", "print('Search is up to 12× faster in a 10,000-file workspace. The binary is 8.5% smaller.')"]


def problems(entry=ENTRY, version="0.2.0", conf=None, evidence=EVIDENCE, prs=PRS, coverage=None):
    return changelog.check(entry, version, conf or CONF, evidence, prs, COVERAGE if coverage is None else coverage)


def has(found, *words):
    return any(all(w in p for w in words) for p in found)


class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="release-test-")
        self.env = unittest.mock.patch.dict(os.environ, {"RELEASE_HOME": os.path.join(self.tmp, "home")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fake_gh(self, responses):
        """Puts the fake gh first on PATH, answering with responses; returns the calls log path."""
        folder = os.path.join(self.tmp, "gh")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "responses.json"), "w") as handle:
            json.dump(responses, handle)
        open(os.path.join(folder, "calls.log"), "w").close()
        bindir = os.path.join(folder, "bin")
        os.makedirs(bindir, exist_ok=True)
        target = os.path.join(bindir, "gh")
        with open(target, "w") as handle:
            handle.write(f"#!/bin/sh\nexec {sys.executable} {os.path.join(TESTS_DIR, 'fake_gh.py')} \"$@\"\n")
        os.chmod(target, os.stat(target).st_mode | stat.S_IEXEC)
        os.environ["FAKE_GH_DIR"] = folder
        os.environ["PATH"] = bindir + os.pathsep + os.environ["PATH"]
        return os.path.join(folder, "calls.log")

    def calls(self):
        with open(os.path.join(self.tmp, "gh", "calls.log")) as handle:
            return handle.read().splitlines()


# ---------------------------------------------------------------- the changelog check


class ChangelogTests(unittest.TestCase):
    def test_the_accepted_entry_passes(self):
        self.assertEqual(problems(), [])

    def test_the_heading_names_the_version(self):
        self.assertTrue(has(problems(version="0.3.0"), "## 0.3.0"))

    def test_markers_are_left_to_the_cut(self):
        self.assertTrue(has(problems(ENTRY.replace("### Improvements", "<!-- release:start -->\n\n### Improvements")),
                            "marker"))

    def test_the_summary_is_one_bold_paragraph_within_its_limit(self):
        self.assertTrue(has(problems(ENTRY.replace("**Search is up to 12× faster. The binary is 8.5% smaller.**",
                                                   "Search is up to 12× faster.")), "summary", "bold paragraph"))
        self.assertTrue(has(problems(conf=dict(CONF, summary_max=30)), "summary", "30"))

    def test_the_summary_carries_a_measured_gain_when_the_bullets_do(self):
        found = problems(ENTRY.replace("**Search is up to 12× faster. The binary is 8.5% smaller.**",
                                       "**Search is faster. The binary is smaller.**"))
        self.assertTrue(has(found, "summary", "number"))

    def test_sections_come_from_the_setup_once_each_and_not_empty(self):
        self.assertTrue(has(problems(ENTRY.replace("### Bug Fixes", "### Misc")), "Misc"))
        self.assertTrue(has(problems(ENTRY.replace("### Bug Fixes", "### Improvements")), "twice"))
        self.assertTrue(has(problems(ENTRY + "\n### Security\n"), "Security", "empty"))

    def test_a_bullet_is_a_plain_sentence(self):
        found = problems(ENTRY.replace("- Search is up to", "- **Search:** Search is up to"))
        self.assertTrue(has(found, "plain sentence"))
        self.assertTrue(has(problems(ENTRY.replace("drops its last line.", "drops its last line")), "period"))
        self.assertTrue(has(problems(conf=dict(CONF, bullet_max=40)), "40"))

    def test_nothing_but_headings_and_bullets_follows_the_summary(self):
        found = problems(ENTRY.replace("### Bug Fixes", "Some loose text.\n\n### Bug Fixes"))
        self.assertTrue(has(found, "Some loose text"))

    def test_no_pr_numbers_hashes_or_mentions(self):
        self.assertTrue(has(problems(ENTRY.replace("last line.", "last line (#13).")), "#13"))
        self.assertTrue(has(problems(ENTRY.replace("last line.", "last line in 1a070af32.")), "1a070af32"))
        self.assertTrue(has(problems(ENTRY.replace("last line.", "last line, thanks @alice.")), "@alice"))

    def test_nothing_credits_ai(self):
        self.assertTrue(has(problems(ENTRY.replace("last line.", "last line. Generated with Claude.")), "credits AI"))
        self.assertTrue(has(problems(ENTRY.replace("last line.", "last line. Co-authored-by: a bot.")), "credits AI"))
        self.assertEqual(problems(ENTRY.replace("Pasting a long prompt", "Claude Opus is the default model, and pasting a "
                                                                        "long prompt")), [])

    def test_the_product_keeps_its_spelling(self):
        self.assertTrue(has(problems(ENTRY.replace("The binary", "The ACME binary")), "ACME", "acme"))

    def test_banned_phrases_name_the_replacement(self):
        found = problems(ENTRY.replace("previous release.", "previous release and OpenRouter."))
        self.assertTrue(has(found, "OpenRouter", "competitor"))

    def test_every_number_comes_from_the_evidence(self):
        self.assertTrue(has(problems(ENTRY.replace("up to 12× faster in", "up to 15× faster in")), "15×", "evidence"))
        self.assertTrue(has(problems(ENTRY.replace("Search is up to 12× faster in", "Search is 12× faster in")), "up to"))

    def test_every_merged_pr_is_covered(self):
        self.assertTrue(has(problems(coverage={"11": "in", "12": "in"}), "13"))
        self.assertTrue(has(problems(coverage={"11": "in", "12": "in", "13": "out: test"}), "13", "reason"))
        self.assertTrue(has(problems(coverage=dict(COVERAGE, **{"99": "in"})), "99"))
        self.assertTrue(has(problems(coverage={"11": "out: only changes tests", "12": "out: only changes tests",
                                               "13": "out: only changes tests"}), "at least one"))
        self.assertEqual(problems(coverage=dict(COVERAGE, **{"13": "out: only changes the test fixtures"})), [])


class FileEditTests(unittest.TestCase):
    MARKERS = ["<!-- release:start -->", "<!-- release:end -->"]

    def test_the_version_bump_replaces_exactly_one_match(self):
        pattern = r'version = "(?P<version>[0-9.]+)"'
        self.assertEqual(changelog.bump('x\nversion = "0.1.0"\n', pattern, "0.1.1"), 'x\nversion = "0.1.1"\n')
        for text in ("nothing here\n", 'version = "0.1.0"\nversion = "0.1.0"\n'):
            with self.assertRaises(base.ReleaseError):
                changelog.bump(text, pattern, "0.1.1")

    def test_the_entry_goes_first_and_takes_the_markers(self):
        old = "# acme\n\n## 0.1.0\n\n<!-- release:start -->\n\n**First.**\n\n### Improvements\n\n- First.\n\n<!-- release:end -->\n"
        new = changelog.insert(old, ENTRY, self.MARKERS)
        self.assertTrue(new.startswith("# acme\n\n## 0.2.0\n\n<!-- release:start -->\n\n**Search"))
        self.assertEqual(new.count("<!-- release:start -->"), 1)
        self.assertEqual(new.count("<!-- release:end -->"), 1)
        self.assertLess(new.index("<!-- release:end -->"), new.index("## 0.1.0"))
        self.assertIn("## 0.1.0\n\n**First.**", new)


# ---------------------------------------------------------------- a real repo: start, approve, refresh, cut, merge


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True).stdout


def _merge_pr(work, number, title):
    git(work, "checkout", "-q", "-b", f"pr{number}")
    with open(os.path.join(work, f"f{number}.txt"), "w") as handle:
        handle.write(title + "\n")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", title)
    git(work, "checkout", "-q", "main")
    git(work, "merge", "-q", "--no-ff", f"pr{number}", "-m", f"Merge pull request #{number} from acme/pr{number}", "-m", title)


class RepoTests(Home):
    @classmethod
    def setUpClass(cls):
        """Builds the repo once; each test gets a copy, since git is slow on a busy machine."""
        cls.template = tempfile.mkdtemp(prefix="release-repo-")
        origin, work = os.path.join(cls.template, "acme", "app.git"), os.path.join(cls.template, "work")
        os.makedirs(origin)
        git(origin, "init", "-q", "--bare", "-b", "main")
        subprocess.run(["git", "clone", "-q", origin, work], check=True, capture_output=True)
        git(work, "config", "user.name", "Test")
        git(work, "config", "user.email", "test@example.com")
        git(work, "config", "commit.gpgsign", "false")
        os.makedirs(os.path.join(work, "src"))
        with open(os.path.join(work, "src", "version.txt"), "w") as handle:
            handle.write('version = "0.1.0"\n')
        with open(os.path.join(work, "CHANGELOG.md"), "w") as handle:
            handle.write("# acme\n\n## 0.1.0\n\n<!-- release:start -->\n\n**First.**\n\n### Improvements\n\n- First.\n\n"
                         "<!-- release:end -->\n")
        git(work, "add", "-A")
        git(work, "commit", "-q", "-m", "First")
        git(work, "tag", "v0.1.0")
        for number, title in ((11, "Faster search"), (12, "Smaller binary")):
            _merge_pr(work, number, title)
        git(work, "push", "-q", "origin", "main", "--tags")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.template, ignore_errors=True)

    def setUp(self):
        super().setUp()
        shutil.copytree(os.path.join(self.template, "acme"), os.path.join(self.tmp, "acme"))
        shutil.copytree(os.path.join(self.template, "work"), os.path.join(self.tmp, "work"))
        self.origin, self.work = os.path.join(self.tmp, "acme", "app.git"), os.path.join(self.tmp, "work")
        git(self.work, "remote", "set-url", "origin", self.origin)
        self.setup_dir = os.path.join(self.tmp, "home", "custom-to-acme")
        os.makedirs(self.setup_dir)
        with open(os.path.join(self.setup_dir, "config.toml"), "w") as handle:
            handle.write(textwrap.dedent("""\
                repos = ["acme/app"]
                product = "acme"
                version_file = "src/version.txt"
                version_pattern = 'version = "(?P<version>[0-9.]+)"'
                identity = { name = "Test", email = "test@example.com" }
                sign = false
                labels = ["type: release"]
                worktree_root = "../worktrees"
                """))

    def write(self, path, text):
        with open(os.path.join(self.work, path), "w") as handle:
            handle.write(text)

    def merge_pr(self, number, title):
        _merge_pr(self.work, number, title)

    def offline(self):
        """No gh on PATH: a folder holding only git, then the system folders."""
        bindir = os.path.join(self.tmp, "only-git")
        if not os.path.isdir(bindir):
            os.makedirs(bindir)
            os.symlink(shutil.which("git"), os.path.join(bindir, "git"))
        os.environ["PATH"] = os.pathsep.join((bindir, "/usr/bin", "/bin"))
        self.assertIsNone(shutil.which("gh"), "a real gh is on the offline PATH")

    def start(self, **kw):
        self.offline()
        folder, _ = engine.start(self.work, **kw)
        return folder

    def write_changelog(self, folder, entry=None, coverage=None):
        version = engine.Release.load(folder).state["version"]
        text = entry or ENTRY.replace("## 0.2.0", f"## {version}").replace("\n### Bug Fixes\n\n- Pasting a long prompt no "
                                                                            "longer drops its last line.\n", "")
        with open(os.path.join(folder, "changelog.md"), "w") as handle:
            handle.write(text)
        with open(os.path.join(folder, "coverage.json"), "w") as handle:
            json.dump(coverage or {"11": "in", "12": "in"}, handle)
        engine.measure(self.work, "bench", MEASURE)

    def approved(self):
        folder = self.start()
        self.write_changelog(folder)
        code, _ = engine.check_changelog(self.work)
        self.assertEqual(code, base.WAIT)
        engine.approve(self.work, "yes, ship it")
        return folder

    def test_start_lists_merged_prs_and_infers_the_next_version(self):
        folder = self.start()
        state = engine.Release.load(folder).state
        self.assertEqual((state["version"], state["previous"]), ("0.1.1", "v0.1.0"))
        self.assertEqual([p["number"] for p in state["prs"]], [11, 12])
        self.assertEqual(state["prs"][0]["title"], "Faster search")
        self.assertEqual(state["stage"], "changelog")

    def test_start_refuses_an_existing_tag_and_a_second_start(self):
        with self.assertRaises(base.ReleaseError):
            self.start(version="0.1.0")
        self.start()
        with self.assertRaises(base.ReleaseError):
            self.start()

    def test_start_fetches_pr_descriptions_when_gh_is_there(self):
        self.offline()
        self.fake_gh([["pr view 11", json.dumps({"number": 11, "title": "Faster search", "body": "Up to 12× faster."}), 0],
                      ["pr view 12", json.dumps({"number": 12, "title": "Smaller binary", "body": "8.5% smaller."}), 0]])
        folder, _ = engine.start(self.work)
        with open(os.path.join(folder, "evidence", "prs.md")) as handle:
            self.assertIn("Up to 12× faster.", handle.read())

    def test_check_waits_for_the_person_and_approve_needs_an_unchanged_checked_entry(self):
        folder = self.start()
        with self.assertRaises(base.ReleaseError):  # nothing checked yet
            engine.approve(self.work, "yes")
        self.write_changelog(folder)
        code, out = engine.check_changelog(self.work)
        self.assertEqual(code, base.WAIT)
        reply = out.split(engine.LINE)[1]  # the exact reply sits between the two lines
        self.assertTrue(reply.strip().startswith("## 0.1.1"))
        self.assertNotIn("Left out", reply)
        with open(os.path.join(folder, "changelog.md"), "a") as handle:
            handle.write("- One more thing.\n")
        with self.assertRaises(base.ReleaseError):  # changed after the check
            engine.approve(self.work, "yes")

    def test_numbers_come_only_from_recorded_evidence(self):
        folder = self.start()
        self.write_changelog(folder)
        os.remove(os.path.join(folder, "evidence", "measured", "bench.txt"))
        engine.Release.load(folder).state  # the record is still there, so the missing file is refused
        code, out = engine.check_changelog(self.work)
        self.assertEqual(code, base.GATE)
        self.assertIn("changed after release recorded it", out)
        with open(os.path.join(folder, "evidence", "notes.md"), "w") as handle:  # written by hand: never counts
            handle.write("Search is up to 12× faster in a 10,000-file workspace. The binary is 8.5% smaller.\n")
        rel = engine.Release.load(folder)
        rel.state["evidence"].pop("measured/bench.txt")
        rel.save()
        code, out = engine.check_changelog(self.work)
        self.assertEqual(code, base.GATE)
        self.assertIn("12×", out)
        engine.measure(self.work, "bench", MEASURE)
        self.assertEqual(engine.check_changelog(self.work)[0], base.WAIT)

    def test_an_edited_measurement_is_refused_and_a_measurement_records_its_command(self):
        folder = self.start()
        self.write_changelog(folder)
        path = os.path.join(folder, "evidence", "measured", "bench.txt")
        with open(path) as handle:
            text = handle.read()
        self.assertIn("command: ", text)
        self.assertIn("exit: 0", text)
        with open(path, "w") as handle:
            handle.write(text.replace("12×", "15×"))
        code, out = engine.check_changelog(self.work)
        self.assertEqual(code, base.GATE)
        self.assertIn("bench.txt changed", out)
        with self.assertRaises(base.ReleaseError):
            engine.measure(self.work, "Bad Label", MEASURE)

    def test_the_reply_lists_what_was_left_out_and_why(self):
        folder = self.start()
        self.write_changelog(folder, coverage={"11": "in", "12": "out: only changes the build scripts"})
        code, out = engine.check_changelog(self.work)
        self.assertEqual(code, base.WAIT)
        reply = out.split(engine.LINE)[1]
        self.assertIn("Left out (1 of 2 PRs):", reply)
        self.assertIn("- PR 12, Smaller binary: only changes the build scripts", reply)

    def test_notes_go_in_the_reply_and_stay_short(self):
        folder = self.start()
        self.write_changelog(folder)
        code, out = engine.check_changelog(self.work, notes=["The binary grew 2%, so there is no smaller size to quote."])
        self.assertEqual(code, base.WAIT)
        self.assertIn("Note: The binary grew 2%, so there is no smaller size to quote.", out.split(engine.LINE)[1])
        for notes in (["x" * 161], ["One sentence. And another one."], ["One.", "Two.", "Three."]):
            code, out = engine.check_changelog(self.work, notes=notes)
            self.assertEqual(code, base.GATE, notes)
            self.assertNotIn(engine.LINE, out)

    def test_a_refused_changelog_is_not_shown_to_the_person(self):
        folder = self.start()
        self.write_changelog(folder, coverage={"11": "in"})
        code, out = engine.check_changelog(self.work)
        self.assertEqual(code, base.GATE)
        self.assertIn("12", out)

    def test_refresh_adds_late_prs_and_resets_approval(self):
        folder = self.approved()
        self.merge_pr(13, "Fix paste")
        git(self.work, "push", "-q", "origin", "main")
        self.offline()
        out = engine.refresh(self.work)
        state = engine.Release.load(folder).state
        self.assertIn("13", out)
        self.assertEqual([p["number"] for p in state["prs"]], [11, 12, 13])
        self.assertIsNone(state.get("approved"))
        self.assertEqual(state["stage"], "changelog")

    def test_cut_refuses_without_an_approval_or_after_late_prs(self):
        folder = self.start()
        self.write_changelog(folder)
        with self.assertRaises(base.ReleaseError):
            engine.cut(self.work, dry_run=True)
        engine.check_changelog(self.work)
        engine.approve(self.work, "approved")
        self.merge_pr(13, "Fix paste")
        git(self.work, "push", "-q", "origin", "main")
        with self.assertRaises(base.ReleaseError) as caught:
            engine.cut(self.work, dry_run=True)
        self.assertIn("refresh", str(caught.exception))

    def test_cut_refuses_a_changelog_edited_after_approval(self):
        folder = self.approved()
        with open(os.path.join(folder, "changelog.md"), "a") as handle:
            handle.write("- One more thing.\n")
        with self.assertRaises(base.ReleaseError) as caught:
            engine.cut(self.work, dry_run=True)
        self.assertIn("after the person approved", str(caught.exception))

    def test_cut_refuses_an_existing_branch(self):
        self.approved()
        git(self.work, "push", "-q", "origin", "main:refs/heads/prepare-v0.1.1")  # only on origin: git alone wouldn't stop it
        with self.assertRaises(base.ReleaseError) as caught:
            engine.cut(self.work, dry_run=True)
        self.assertIn("ask the person", str(caught.exception))

    def test_cut_refuses_the_wrong_identity(self):
        self.approved()
        git(self.work, "config", "user.email", "someone@example.com")
        with self.assertRaises(base.ReleaseError) as caught:
            engine.cut(self.work, dry_run=True)
        self.assertIn("test@example.com", str(caught.exception))

    def test_a_dry_run_cut_commits_the_bump_and_entry_without_pushing(self):
        folder = self.approved()
        engine.cut(self.work, dry_run=True)
        state = engine.Release.load(folder).state
        wt = state["worktree"]
        with open(os.path.join(wt, "src", "version.txt")) as handle:
            self.assertEqual(handle.read(), 'version = "0.1.1"\n')
        with open(os.path.join(wt, "CHANGELOG.md")) as handle:
            text = handle.read()
        self.assertTrue(text.startswith("# acme\n\n## 0.1.1\n\n<!-- release:start -->"))
        self.assertEqual(text.count("<!-- release:start -->"), 1)
        self.assertEqual(git(wt, "log", "-1", "--format=%s|%an <%ae>").strip(), "Prepare v0.1.1 release|Test <test@example.com>")
        self.assertEqual(git(self.origin, "branch", "--list", "prepare-v0.1.1").strip(), "")
        self.assertEqual(state["stage"], "cut")  # a dry run doesn't move on

    def test_cut_pushes_and_opens_the_pr(self):
        folder = self.approved()
        self.fake_gh([["pr create", "https://github.com/acme/app/pull/14\n", 0]])
        engine.cut(self.work)
        state = engine.Release.load(folder).state
        self.assertEqual(state["pr"]["number"], 14)
        self.assertEqual(state["stage"], "merge")
        self.assertIn("prepare-v0.1.1", git(self.origin, "branch", "--list", "prepare-v0.1.1"))
        create = [c for c in self.calls() if c.startswith("pr create")][0]
        self.assertIn("--title Prepare v0.1.1 release", create)
        self.assertIn("--label type: release", create)

    def test_merge_merges_the_exact_head_and_records_the_merge(self):
        folder = self.approved()
        self.fake_gh([["pr create", "https://github.com/acme/app/pull/14\n", 0]])
        engine.cut(self.work)
        head = engine.Release.load(folder).state["pr"]["head"]
        self.fake_gh([["pr view 14 --repo acme/app --json headRefOid,state", json.dumps({"headRefOid": head, "state": "OPEN"}), 0],
                      ["pr merge 14", "", 0],
                      ["pr view 14 --repo acme/app --json mergeCommit", json.dumps({"mergeCommit": {"oid": "m" * 40}}), 0]])
        engine.merge(self.work)
        state = engine.Release.load(folder).state
        self.assertEqual((state["merge_sha"], state["stage"]), ("m" * 40, "watch"))
        self.assertIn(f"pr merge 14 --repo acme/app --merge --match-head-commit {head}", self.calls())

    def test_merge_refuses_a_moved_head(self):
        folder = self.approved()
        self.fake_gh([["pr create", "https://github.com/acme/app/pull/14\n", 0]])
        engine.cut(self.work)
        self.fake_gh([["pr view 14 --repo acme/app --json headRefOid,state", json.dumps({"headRefOid": "z" * 40, "state": "OPEN"}), 0]])
        with self.assertRaises(base.ReleaseError):
            engine.merge(self.work)
        self.assertFalse(any(c.startswith("pr merge") for c in self.calls()))


# ---------------------------------------------------------------- watching the release CI


MERGE, HEAD, OLD = "m" * 40, "h" * 40, "o" * 40
WATCH_CONF = dict(setup.DEFAULTS, workflows=["release.yml", "publish.yml", "pgso.yml"], expect_runs=["release.yml", "publish.yml"],
                  approve=["apple-signing"], final=["release", "npm"], cancel_superseded=["pgso.yml"],
                  cancel_older_waiting=["publish.yml"], rerun_once=["Verify registry*"])


def run(id_, sha, status, conclusion="", created="2026-10-01T10:00:00Z", event="push", updated=None):
    return {"databaseId": id_, "headSha": sha, "status": status, "conclusion": conclusion, "createdAt": created,
            "updatedAt": updated or created, "url": f"https://github.com/acme/app/actions/runs/{id_}", "event": event}


class WatchTests(Home):
    def release(self, conf=None):
        folder = os.path.join(self.tmp, "state")
        os.makedirs(folder, exist_ok=True)
        rel = engine.Release(folder, {"version": "0.2.0", "repo": "acme/app", "stage": "watch", "merge_sha": MERGE,
                                      "pr": {"number": 14, "head": HEAD}, "actions": []}, conf or WATCH_CONF)
        rel.save()
        return rel

    def responses(self, release_run, publish_runs, jobs=None, pending=None):
        return [
            ["-X POST", "[]", 0],
            ["run list --workflow release.yml", json.dumps([release_run]), 0],
            ["run list --workflow publish.yml", json.dumps(publish_runs), 0],
            ["run list --workflow pgso.yml", json.dumps([run(3, HEAD, "in_progress")]), 0],
            ["pending_deployments", json.dumps(pending if pending is not None else
                                               [{"environment": {"id": 101, "name": "apple-signing"}},
                                                {"environment": {"id": 102, "name": "release"}}]), 0],
            ["run view", json.dumps({"jobs": jobs or []}), 0],
            ["run cancel", "", 0],
            ["run rerun", "", 0],
        ]

    def test_watch_approves_signing_never_the_final_gates_and_cancels_what_is_superseded(self):
        rel = self.release()
        self.fake_gh(self.responses(run(1, MERGE, "waiting"), [run(2, MERGE, "in_progress"),
                                                                run(9, OLD, "waiting", created="2026-09-01T10:00:00Z")]))
        code, out = engine.watch_release(rel)
        posts = [c for c in self.calls() if "-X POST" in c]
        self.assertEqual(len(posts), 1)
        self.assertIn("environment_ids[]=101", posts[0])
        self.assertFalse(any("=102" in c for c in self.calls()))
        self.assertIn("run cancel 3 --repo acme/app", self.calls())
        self.assertIn("run cancel 9 --repo acme/app", self.calls())
        self.assertEqual(code, base.WAIT)
        self.assertIn("release", out)

    def test_each_standing_action_runs_once(self):
        rel = self.release()
        self.fake_gh(self.responses(run(1, MERGE, "waiting"), [run(2, MERGE, "in_progress"),
                                                                run(9, OLD, "waiting", created="2026-09-01T10:00:00Z")]))
        engine.watch_release(rel)
        engine.watch_release(engine.Release.load(rel.folder, WATCH_CONF))
        calls = self.calls()
        self.assertEqual(calls.count("run cancel 3 --repo acme/app"), 1)
        self.assertEqual(calls.count("run cancel 9 --repo acme/app"), 1)

    def test_signing_is_approved_each_time_it_is_pending(self):
        # Each macOS build job waits on apple-signing in turn, and a rerun attempt waits again: one run, three approvals.
        rel = self.release()
        self.fake_gh(self.responses(run(1, MERGE, "waiting"), [run(2, MERGE, "in_progress")]))
        for _ in range(3):
            engine.watch_release(engine.Release.load(rel.folder, WATCH_CONF))
        posts = [c for c in self.calls() if "-X POST" in c]
        self.assertEqual(len(posts), 3)
        self.assertTrue(all("runs/1/pending_deployments" in c and "environment_ids[]=101" in c for c in posts))
        self.assertFalse(any("=102" in c for c in self.calls()))
        actions = engine.Release.load(rel.folder, WATCH_CONF).state["actions"]
        self.assertEqual(sum(a["key"].startswith("approve:1:101") for a in actions), 3)

    def test_the_publish_run_is_the_one_the_release_run_started(self):
        # publish runs on workflow_run: its head is whatever main was when the release run completed, not the merge.
        done = "2026-10-01T12:00:00Z"
        release_run = run(1, MERGE, "completed", "success", updated=done)
        ci_started = run(2, MERGE, "completed", "skipped", event="workflow_run")
        skipped = run(4, OLD, "completed", "skipped", created="2026-10-01T12:00:02Z", event="workflow_run")
        real = run(5, OLD, "waiting", created="2026-10-01T12:00:09Z", event="workflow_run")
        later_dev = run(6, OLD, "completed", "success", created="2026-10-01T12:03:00Z", event="workflow_run")
        self.fake_gh(self.responses(release_run, [ci_started, skipped, real, later_dev],
                                    pending=[{"environment": {"id": 102, "name": "npm"}}]))
        rel = self.release()
        code, out = engine.watch_release(rel)
        self.assertEqual(code, base.WAIT)
        self.assertIn("npm on publish.yml", out)
        self.assertIn("runs/5", out)
        self.assertFalse(any("-X POST" in c for c in self.calls()))
        real.update(status="completed", conclusion="success")
        self.fake_gh(self.responses(release_run, [ci_started, skipped, real, later_dev]))
        code, out = engine.watch_release(engine.Release.load(rel.folder, WATCH_CONF))
        self.assertEqual(code, base.OK)
        self.assertEqual(engine.Release.load(rel.folder, WATCH_CONF).state["stage"], "verify")

    def test_a_skipped_or_cancelled_publish_run_is_not_the_publishing_one(self):
        done = "2026-10-01T12:00:00Z"
        self.fake_gh(self.responses(run(1, MERGE, "completed", "success", updated=done),
                                    [run(4, OLD, "completed", "skipped", created="2026-10-01T12:00:02Z", event="workflow_run"),
                                     run(5, OLD, "completed", "cancelled", created="2026-10-01T12:00:09Z", event="workflow_run"),
                                     run(7, OLD, "completed", "success", created="2026-10-01T11:59:00Z", event="workflow_run")]))
        rel = self.release()
        code, out = engine.watch_release(rel)
        self.assertEqual(code, base.OK)
        self.assertIn("publish.yml: not started", out)
        self.assertEqual(engine.Release.load(rel.folder, WATCH_CONF).state["stage"], "watch")

    def test_an_unknown_gate_waits_for_the_person(self):
        rel = self.release()
        self.fake_gh(self.responses(run(1, MERGE, "waiting"), [run(2, MERGE, "in_progress")],
                                    pending=[{"environment": {"id": 103, "name": "staging"}}]))
        code, out = engine.watch_release(rel)
        self.assertEqual(code, base.WAIT)
        self.assertIn("staging", out)
        self.assertFalse(any("-X POST" in c for c in self.calls()))

    def test_an_allowed_failure_is_rerun_once(self):
        rel = self.release()
        failed = run(1, MERGE, "completed", "failure")
        self.fake_gh(self.responses(failed, [run(2, MERGE, "completed", "success")],
                                    jobs=[{"name": "Verify registry download", "conclusion": "failure", "databaseId": 7}]))
        code, _ = engine.watch_release(rel)
        self.assertEqual(code, base.OK)
        self.assertIn("run rerun 1 --repo acme/app --failed", self.calls())
        code, out = engine.watch_release(engine.Release.load(rel.folder, WATCH_CONF))
        self.assertEqual(code, base.GATE)
        self.assertEqual(self.calls().count("run rerun 1 --repo acme/app --failed"), 1)
        self.assertIn("Verify registry download", out)

    def test_another_failure_is_reported_not_rerun(self):
        rel = self.release()
        self.fake_gh(self.responses(run(1, MERGE, "completed", "failure"), [run(2, MERGE, "completed", "success")],
                                    jobs=[{"name": "Build linux", "conclusion": "failure", "databaseId": 8}]))
        code, out = engine.watch_release(rel)
        self.assertEqual(code, base.GATE)
        self.assertFalse(any(c.startswith("run rerun") for c in self.calls()))
        self.assertIn("Build linux", out)

    def test_watch_finishes_only_when_every_expected_run_succeeds(self):
        rel = self.release()
        self.fake_gh(self.responses(run(1, MERGE, "completed", "success"), []))
        engine.watch_release(rel)
        self.assertEqual(engine.Release.load(rel.folder, WATCH_CONF).state["stage"], "watch")  # publish hasn't run
        self.fake_gh(self.responses(run(1, MERGE, "completed", "success"), [run(2, MERGE, "completed", "success")]))
        code, _ = engine.watch_release(engine.Release.load(rel.folder, WATCH_CONF))
        self.assertEqual(code, base.OK)
        self.assertEqual(engine.Release.load(rel.folder, WATCH_CONF).state["stage"], "verify")

    def test_observing_takes_no_action(self):
        rel = self.release()
        self.fake_gh(self.responses(run(1, MERGE, "waiting"), [run(2, MERGE, "in_progress"),
                                                                run(9, OLD, "waiting", created="2026-09-01T10:00:00Z")]))
        _, out = engine.watch_release(rel, observe=True)
        self.assertFalse(any("-X POST" in c or c.startswith("run cancel") or c.startswith("run rerun") for c in self.calls()))
        self.assertIn("would approve apple-signing", out)


# ---------------------------------------------------------------- verify and follow-up tasks


class VerifyAndTaskTests(Home):
    CONF = dict(setup.DEFAULTS, release_assets_min=2, verify_url="https://cdn.example/latest.txt", verify_expect="v{version}",
                npm_package="acme", tasks=[{"id": "notion", "title": "Notion page", "when": "after-approve", "kind": "note"},
                                           {"id": "site", "title": "Website PR", "when": "after-public", "kind": "pr"}])

    def release(self, stage="verify", approved=True):
        folder = os.path.join(self.tmp, "state")
        os.makedirs(folder, exist_ok=True)
        state = {"version": "0.2.0", "repo": "acme/app", "stage": stage, "actions": [], "tasks": {}}
        if approved:
            state["approved"] = {"hash": "x", "quote": "yes"}
        rel = engine.Release(folder, state, self.CONF)
        rel.save()
        return rel

    def fakes(self, latest="0.2.0", cdn="v0.2.0\n"):
        self.fake_gh([["api repos/acme/app/git/ref/tags/v0.2.0", json.dumps({"ref": "refs/tags/v0.2.0"}), 0],
                      ["release view v0.2.0", json.dumps({"assets": [{"name": "a"}, {"name": "b"}]}), 0],
                      ["pr view https://github.com/acme/site/pull/5", json.dumps({"state": "MERGED"}), 0],
                      ["pr view https://github.com/acme/site/pull/6", json.dumps({"state": "OPEN"}), 0]])
        pages = {"https://cdn.example/latest.txt": cdn,
                 "https://registry.npmjs.org/acme": json.dumps({"versions": {"0.2.0": {}}, "dist-tags": {"latest": latest}})}
        return unittest.mock.patch.object(base, "http_get", side_effect=lambda url: pages[url])

    def test_verify_passes_when_everything_public_agrees(self):
        rel = self.release()
        with self.fakes():
            code, _ = engine.verify_release(rel)
        self.assertEqual(code, base.OK)
        self.assertEqual(engine.Release.load(rel.folder, self.CONF).state["stage"], "followups")

    def test_verify_refuses_a_stale_npm_latest_or_cdn(self):
        rel = self.release()
        with self.fakes(latest="0.1.9"):
            code, out = engine.verify_release(rel)
        self.assertEqual(code, base.GATE)
        self.assertIn("latest", out)
        with self.fakes(cdn="v0.1.9\n"):
            code, out = engine.verify_release(engine.Release.load(rel.folder, self.CONF))
        self.assertEqual(code, base.GATE)

    def test_a_note_task_needs_approval_and_real_evidence(self):
        rel = self.release(stage="changelog", approved=False)
        with self.assertRaises(base.ReleaseError):
            engine.task_done(rel, "notion", evidence="https://notion.so/page")
        rel = self.release(stage="cut")
        with self.assertRaises(base.ReleaseError):
            engine.task_done(rel, "notion", evidence="ok")
        engine.task_done(rel, "notion", evidence="https://notion.so/page")
        self.assertTrue(engine.Release.load(rel.folder, self.CONF).state["tasks"]["notion"]["done"])

    def test_a_pr_task_waits_for_the_public_release_and_a_merged_pr(self):
        rel = self.release(stage="watch")
        with self.fakes(), self.assertRaises(base.ReleaseError):
            engine.task_done(rel, "site", pr="https://github.com/acme/site/pull/5")
        rel = self.release(stage="followups")
        with self.fakes():
            with self.assertRaises(base.ReleaseError):
                engine.task_done(rel, "site", pr="https://github.com/acme/site/pull/6")
            engine.task_done(rel, "site", pr="https://github.com/acme/site/pull/5")
            engine.task_done(engine.Release.load(rel.folder, self.CONF), "notion", evidence="https://notion.so/page")
        self.assertEqual(engine.Release.load(rel.folder, self.CONF).state["stage"], "done")


# ---------------------------------------------------------------- setups, the command line, install


class SetupTests(Home):
    def test_new_makes_a_usable_setup_and_choose_finds_it(self):
        setup.new("acme", ["acme/app"])
        self.assertEqual(setup.check("acme"), [])
        self.assertEqual(setup.choose("acme/app", None), "acme")
        self.assertIsNone(setup.choose("other/repo", None))
        with self.assertRaises(base.ReleaseError):
            setup.new("acme", [])
        with self.assertRaises(base.ReleaseError):
            setup.choose("acme/app", "nope")

    def test_check_refuses_a_broken_setup(self):
        setup.new("acme", [])
        with open(os.path.join(setup.folder("acme"), "config.toml"), "w") as handle:
            handle.write(textwrap.dedent("""\
                approve = ["apple-signing", "release"]
                final = ["release"]
                version_pattern = 'version = "([0-9.]+)"'
                colour = "blue"

                [[tasks]]
                id = "site"
                title = "Website"
                when = "someday"
                kind = "pr"
                """))
        found = setup.check("acme")
        self.assertTrue(has(found, "release", "both"))
        self.assertTrue(has(found, "version_pattern"))
        self.assertTrue(has(found, "colour"))
        self.assertTrue(has(found, "someday"))

class CliTests(RepoTests):
    def run_cli(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            old = os.getcwd()
            os.chdir(self.work)
            try:
                code = cli.main(list(argv))
            finally:
                os.chdir(old)
        return code, out.getvalue()

    def test_the_changelog_check_exit_codes(self):
        folder = self.start()
        self.write_changelog(folder, coverage={"11": "in"})
        self.assertEqual(self.run_cli("changelog", "check")[0], base.GATE)
        self.write_changelog(folder)
        code, out = self.run_cli("changelog", "check")
        self.assertEqual(code, base.WAIT)
        self.assertIn("## 0.1.1", out)
        self.assertEqual(self.run_cli("status")[0], base.OK)


class InstallTests(unittest.TestCase):
    def test_a_copy_of_only_this_folder_runs(self):
        tmp = tempfile.mkdtemp(prefix="release-install-")
        try:
            copy = os.path.join(tmp, "release")
            shutil.copytree(MACHINE_DIR, copy, ignore=shutil.ignore_patterns("__pycache__", "tests"))
            env = dict(os.environ, RELEASE_HOME=os.path.join(tmp, "home"))
            proc = subprocess.run([sys.executable, os.path.join(copy, "bin", "release"), "setup", "list"], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=tmp)
            self.assertEqual(proc.returncode, 0, proc.stdout)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class NameTests(unittest.TestCase):
    FORBIDDEN = re.compile(r"vercel|pranit|rauch|custom-to-fx|aig test|zig build|\bfx\b|libfx|fazxes|apple-signing|notion",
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
        self.assertTrue(self.FORBIDDEN.search("see custom-to-fx/release"))


if __name__ == "__main__":
    unittest.main()
