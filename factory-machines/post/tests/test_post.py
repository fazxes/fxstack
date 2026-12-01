"""Contract tests for the post machine. Every check has a case it must pass and one it must refuse.

Run: python3 -m unittest discover -s factory-machines/post/tests
"""

import contextlib
import io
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
sys.path.insert(0, os.path.join(MACHINE_DIR, "lib"))

from post import base, check, cli, credits, setup  # noqa: E402

SOURCE = textwrap.dedent("""\
    ## 0.0.16 (draft)

    **acme uses 41% fewer tokens. The CLI is 3.3% smaller. Downloads are about 60% smaller. Edit files up to 4x larger, now up to 16 MiB.**

    ### Improvements

    - Installing the package downloads about 60% less than 0.0.15. On Apple Silicon, the download drops from 19.08 MB to 7.35 MB.
    - Caching scenarios used 41% fewer uncached input tokens than 0.0.15.
    - The WebAssembly core is 12.8% smaller, and the terminal is 20.2% smaller.
    - Launch is up to 23× faster in matched benchmarks.
    - `edit_file` handles files up to 16 MiB, up from 4 MiB.
    - Prompt caching reuses shared instructions across workspaces and worktrees.
    """)

POST = textwrap.dedent("""\
    acme v0.0.16

    Better prompt caching. Smaller downloads & binaries.

    • 41% fewer uncached input tokens in caching benchmarks
    • About 60% smaller npm downloads
    • 3.3% smaller CLI binary
    • Up to 20.2% smaller WebAssembly binaries
    • Edit files up to 4× larger (16 MiB)
    • Launch up to 23× faster
    • Multiple bug fixes & security improvements

    https://acme.dev/changelog#v0.0.16
    """)

SETUP = dict(setup.DEFAULTS, product="acme", link="https://acme.dev/changelog#v{version}",
             closing="Multiple bug fixes & security improvements", bullets=[5, 8], bullet_max=58, tagline_max=62,
             length_max=450, banned=[{"phrase": "menu", "use": "TUI or UI"}])


def problems(post=POST, source=SOURCE, conf=None, kind=None):
    return check.check(post, source, conf or SETUP, kind)


class Home(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="post-test-")
        self.old_home = os.environ.get("POST_HOME")
        os.environ["POST_HOME"] = os.path.join(self.tmp, "home")

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("POST_HOME", None)
        else:
            os.environ["POST_HOME"] = self.old_home
        shutil.rmtree(self.tmp, ignore_errors=True)


# ---------------------------------------------------------------- release shape


class ShapeTests(unittest.TestCase):
    def test_the_accepted_post_passes(self):
        self.assertEqual(problems(), [])

    def test_the_title_must_name_the_product_and_the_source_version(self):
        self.assertTrue(any("first line" in p for p in problems(POST.replace("acme v0.0.16", "acme 0.0.16 is out:"),
                                                                 kind="release")))
        self.assertTrue(any("0.0.16" in p for p in problems(POST.replace("acme v0.0.16", "acme v0.0.15"))))

    def test_a_tagline_is_required_and_short(self):
        no_tagline = POST.replace("Better prompt caching. Smaller downloads & binaries.\n\n", "")
        self.assertTrue(any("tagline" in p for p in problems(no_tagline)))
        long_tagline = POST.replace("Better prompt caching.", "Better prompt caching across every workspace and worktree.")
        self.assertTrue(any("tagline" in p for p in problems(long_tagline)))

    def test_bullet_count_is_bounded(self):
        few = "\n".join(l for l in POST.splitlines() if not l.startswith("• ") or "bug fixes" in l or "41%" in l)
        self.assertTrue(any("bullets" in p for p in problems(few)))
        many = POST.replace("• Launch up to 23× faster\n", "• Launch up to 23× faster\n• Shared caching across worktrees\n"
                                                            "• Smaller WebAssembly core\n")
        self.assertTrue(any("bullets" in p for p in problems(many)))

    def test_a_bullet_must_be_short(self):
        long = POST.replace("• 3.3% smaller CLI binary", "• 3.3% smaller CLI binary, which makes installs and updates quicker")
        self.assertTrue(any("58" in p for p in problems(long)))

    def test_only_the_setups_bullet_glyph_is_used(self):
        self.assertTrue(any("glyph" in p for p in problems(POST.replace("• 3.3%", "- 3.3%"))))
        self.assertTrue(any("glyph" in p for p in problems(POST.replace("• 3.3%", "▪ 3.3%"))))

    def test_the_last_bullet_is_the_closing_line(self):
        moved = POST.replace("• Multiple bug fixes & security improvements\n", "").replace(
            "• 41%", "• Multiple bug fixes & security improvements\n• 41%")
        self.assertTrue(any("last bullet" in p for p in problems(moved)))

    def test_the_post_ends_with_the_raw_changelog_link(self):
        self.assertTrue(any("link" in p for p in problems(POST.replace("https://acme.dev/changelog#v0.0.16\n", ""))))
        md = POST.replace("https://acme.dev/changelog#v0.0.16",
                          "[https://acme.dev/changelog#v0.0.16](https://acme.dev/changelog#v0.0.16)")
        self.assertTrue(any("Markdown" in p for p in problems(md)))

    def test_the_post_fits_the_length_limit_with_links_counted_as_23(self):
        self.assertEqual(check.x_length("see https://example.com/a/very/long/path/that/is/long"), 4 + 23)
        tight = dict(SETUP, length_max=300)
        self.assertTrue(any("characters" in p for p in problems(conf=tight)))

    def test_emoji_and_hashtags_are_refused_in_a_release_post(self):
        self.assertTrue(any("emoji" in p for p in problems(POST.replace("Better prompt caching.", "Better prompt caching 🚀."))))
        self.assertTrue(any("hashtag" in p for p in problems(POST.replace("• Launch up to 23× faster", "• Launch up to 23× faster #ai"))))


# ---------------------------------------------------------------- numbers and words


class NumberTests(unittest.TestCase):
    def test_every_number_must_come_from_the_source(self):
        bad = POST.replace("3.3% smaller CLI binary", "5% smaller CLI binary")
        self.assertTrue(any("5%" in p and "source" in p for p in problems(bad)))

    def test_units_count_and_x_matches_the_times_sign(self):
        self.assertEqual(problems(POST.replace("Edit files up to 4× larger", "Edit files up to 4x larger")), [])
        self.assertTrue(any("16 MB" in p for p in problems(POST.replace("(16 MiB)", "(16 MB)"))))

    def test_a_qualifier_in_the_source_must_stay(self):
        self.assertTrue(any("up to" in p for p in problems(POST.replace("• Launch up to 23× faster", "• Launch 23× faster"))))
        self.assertTrue(any("about" in p for p in problems(POST.replace("About 60% smaller", "60% smaller"))))

    def test_a_qualifier_the_source_does_not_need_may_be_added(self):
        self.assertEqual(problems(POST.replace("• 3.3% smaller", "• Up to 3.3% smaller")), [])

    def test_numbers_without_a_source_are_refused(self):
        self.assertTrue(any("--source" in p for p in check.check("Launch is 23× faster.", None, SETUP, "other")))
        self.assertEqual(check.check("Claude Opus 5.1 just dropped.", "Claude Opus 5.1 just dropped.", SETUP, "other"), [])

    def test_banned_phrases_name_the_replacement(self):
        found = check.check("The menu opens faster.", "", SETUP, "other")
        self.assertTrue(any("menu" in p and "TUI or UI" in p for p in found))
        self.assertEqual(check.check("The TUI opens faster.", "", SETUP, "other"), [])

    def test_hashtags_are_refused_in_any_post(self):
        self.assertTrue(any("hashtag" in p for p in check.check("New model in acme #ai", "", SETUP, "other")))
        self.assertEqual(check.check("See https://acme.dev/x#v1 now", "", SETUP, "other"), [])

    def test_the_kind_is_read_from_the_first_line(self):
        self.assertEqual(check.kind_of(POST), "release")
        self.assertEqual(check.kind_of("Claude Opus 5.1 just dropped.\n\nIt's now in acme."), "other")


# ---------------------------------------------------------------- strict rules


class StrictTests(unittest.TestCase):
    def test_a_gain_word_needs_its_number(self):
        self.assertTrue(any("no number" in p for p in problems(POST.replace("• Launch up to 23× faster", "• Faster launch"))))
        self.assertEqual(problems(POST), [])  # "4× larger" and "23× faster" carry their numbers

    def test_a_bullet_has_no_internals(self):
        for line, what in (("• Set `cache = on` for caching", "code"), ("• Start with --fast for speed", "flag"),
                           ("• Reads CACHE_DIR on startup", "environment"), ("• Call prompt() from the browser", "function")):
            found = problems(POST.replace("• Launch up to 23× faster", line))
            self.assertTrue(any(what in p for p in found), (line, found))

    def test_the_tagline_ends_with_a_period(self):
        found = problems(POST.replace("Smaller downloads & binaries.", "Smaller downloads & binaries"))
        self.assertTrue(any("period" in p for p in found))

    def test_a_tagline_gain_needs_a_measured_bullet(self):
        plain = textwrap.dedent("""\
            acme v0.0.16

            Faster everything.

            • Shared caching across workspaces
            • Custom providers & local models
            • More control over each session
            • TypeScript types for the public APIs
            • Multiple bug fixes & security improvements

            https://acme.dev/changelog#v0.0.16
            """)
        found = problems(plain, source="## 0.0.16\n- Shared caching across workspaces.\n")
        self.assertTrue(any("tagline claims a gain" in p for p in found))

    def test_measured_gains_in_the_source_must_lead(self):
        plain = POST.replace("• 41% fewer uncached input tokens in caching benchmarks\n", "• Shared caching across worktrees\n")
        for n in ("• About 60% smaller npm downloads\n", "• 3.3% smaller CLI binary\n",
                  "• Up to 20.2% smaller WebAssembly binaries\n", "• Edit files up to 4× larger (16 MiB)\n",
                  "• Launch up to 23× faster\n"):
            plain = plain.replace(n, "• Custom providers & local models\n", 1)
        plain = plain.replace("Smaller downloads & binaries.", "More providers.")
        self.assertTrue(any("measures gains" in p for p in problems(plain)))
        self.assertFalse(any("measures gains" in p for p in problems(plain, source="## 0.0.16\nNo numbers here.\n")))

    def test_a_banned_phrase_can_apply_to_release_posts_only(self):
        conf = dict(SETUP, banned=[{"phrase": "and", "use": "&", "release_only": True}])
        self.assertTrue(any("\"and\"" in p for p in problems(POST.replace("downloads & binaries", "downloads and binaries"),
                                                             conf=conf)))
        self.assertEqual(check.check("Search and sync got better.", "", conf, "other"), [])

    def test_a_note_is_one_short_sentence(self):
        self.assertEqual(check.check_note("The changelog has no speed numbers to quote."), [])
        self.assertTrue(check.check_note("One thing. Another thing."))
        self.assertTrue(check.check_note("x" * 161))
        self.assertTrue(check.check_note("line one\nline two"))

    def test_the_reply_is_the_post_then_the_note(self):
        out = check.reply(POST, "The changelog has no speed numbers to quote.")
        self.assertTrue(out.startswith("```text\nacme v0.0.16\n"))
        self.assertTrue(out.endswith("```\n\nThe changelog has no speed numbers to quote."))
        self.assertTrue(check.reply(POST, None).endswith("```"))


# ---------------------------------------------------------------- credits


class CreditTests(Home):
    def stub(self, name, script):
        bindir = os.path.join(self.tmp, "bin")
        os.makedirs(bindir, exist_ok=True)
        path = os.path.join(bindir, name)
        with open(path, "w") as handle:
            handle.write("#!/bin/sh\n" + script)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        return bindir

    def with_stubs(self):
        self.stub("git", 'case "$*" in *log*) printf "Merge pull request #11 from a/x\\nMerge pull request #12 from b/y\\n'
                         'Merge pull request #13 from c/z\\nMerge pull request #14 from d/w\\nFix typo\\n";; esac\n')
        bindir = self.stub("gh", textwrap.dedent("""\
            case "$*" in
              *"pr view 11"*) echo owner-me;;
              *"pr view 12"*) echo alice;;
              *"pr view 13"*) echo "dependabot[bot]";;
              *"pr view 14"*) echo bob;;
              *"users/alice"*) echo alice_x;;
              *"users/bob"*) echo "";;
            esac
            """))
        return {"PATH": bindir + os.pathsep + os.environ["PATH"]}

    def test_outside_contributors_are_thanked_with_x_handles(self):
        with unittest.mock.patch.dict(os.environ, self.with_stubs()):
            line = credits.thanks(self.tmp, "v0.0.15", "HEAD", ["Owner-Me"])
        self.assertEqual(line, "Thanks to @alice_x & bob")

    def test_no_outside_contributors_gives_no_line(self):
        self.stub("git", 'echo "Merge pull request #11 from a/x"\n')
        bindir = self.stub("gh", 'echo owner-me\n')
        with unittest.mock.patch.dict(os.environ, {"PATH": bindir + os.pathsep + os.environ["PATH"]}):
            self.assertEqual(credits.thanks(self.tmp, "v0.0.15", "HEAD", ["owner-me"]), "")

    def test_credits_need_gh(self):
        bindir = self.stub("git", 'echo "Merge pull request #11 from a/x"\n')
        with unittest.mock.patch.dict(os.environ, {"PATH": bindir}):
            with self.assertRaises(base.PostError):
                credits.thanks(self.tmp, "v0.0.15", "HEAD", [])


# ---------------------------------------------------------------- setups


class SetupTests(Home):
    def test_new_makes_a_usable_setup(self):
        setup.new("acme", ["acme/app"])
        self.assertEqual(setup.check("acme"), [])
        conf = setup.load("acme")
        self.assertEqual(conf["repos"], ["acme/app"])
        self.assertEqual(conf["glyph"], "•")
        with self.assertRaises(base.PostError):
            setup.new("acme", [])
        with self.assertRaises(base.PostError):
            setup.new("Bad Name", [])

    def test_check_refuses_a_broken_setup(self):
        setup.new("acme", [])
        path = os.path.join(setup.folder("acme"), "config.toml")
        with open(path, "a") as handle:
            handle.write('link = "https://acme.dev/changelog"\nbullets = [9, 2]\ncolour = "blue"\n\n[[banned]]\nphrase = "menu"\n')
        found = setup.check("acme")
        self.assertTrue(any("{version}" in p for p in found))
        self.assertTrue(any("bullets" in p for p in found))
        self.assertTrue(any("colour" in p for p in found))
        self.assertTrue(any("use" in p for p in found))

    def test_a_setup_applies_to_its_repos_or_by_name(self):
        setup.new("acme", ["acme/app"])
        setup.new("other", [])
        self.assertEqual(setup.choose("acme/app", None), "acme")
        self.assertEqual(setup.choose("acme/app", "other"), "other")
        self.assertIsNone(setup.choose("someone/else", None))
        with self.assertRaises(base.PostError):
            setup.choose("acme/app", "nope")

# ---------------------------------------------------------------- the command line


class CliTests(Home):
    def run_cli(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(list(argv))
        return code, out.getvalue()

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as handle:
            handle.write(text)
        return path

    def test_check_passes_and_refuses_with_exit_codes(self):
        setup.new("acme", [])
        with open(os.path.join(setup.folder("acme"), "config.toml"), "a") as handle:
            handle.write('product = "acme"\nlink = "https://acme.dev/changelog#v{version}"\n'
                         'closing = "Multiple bug fixes & security improvements"\nlength_max = 450\n')
        draft, src = self.write("draft.txt", POST), self.write("source.md", SOURCE)
        self.assertEqual(self.run_cli("check", draft, "--source", src, "--setup", "acme")[0], base.OK)
        bad = self.write("bad.txt", POST.replace("3.3%", "5%"))
        code, out = self.run_cli("check", bad, "--source", src, "--setup", "acme")
        self.assertEqual(code, base.GATE)
        self.assertIn("REFUSED", out)
        code, out = self.run_cli("check", draft, "--source", src, "--setup", "acme", "--note", "One. Two.")
        self.assertEqual(code, base.GATE)
        code, out = self.run_cli("check", draft, "--source", src, "--setup", "acme", "--note", "Checked against the changelog.")
        self.assertEqual(code, base.OK)
        self.assertIn("```text\nacme v0.0.16", out)
        self.assertIn("Checked against the changelog.", out)

    def test_an_unknown_setup_is_a_setup_problem(self):
        draft = self.write("draft.txt", POST)
        self.assertEqual(self.run_cli("check", draft, "--setup", "nope")[0], base.SETUP)

    def test_setup_list_and_check(self):
        self.assertEqual(self.run_cli("setup", "list")[0], base.OK)
        setup.new("acme", ["acme/app"])
        code, out = self.run_cli("setup", "list")
        self.assertIn("acme", out)
        self.assertEqual(self.run_cli("setup", "check", "acme")[0], base.OK)


class InstallTests(unittest.TestCase):
    def test_a_copy_of_only_this_folder_runs(self):
        tmp = tempfile.mkdtemp(prefix="post-install-")
        try:
            copy = os.path.join(tmp, "post")
            shutil.copytree(MACHINE_DIR, copy, ignore=shutil.ignore_patterns("__pycache__", "tests"))
            env = dict(os.environ, POST_HOME=os.path.join(tmp, "home"))
            proc = subprocess.run([sys.executable, os.path.join(copy, "bin", "post"), "setup", "list"], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=tmp)
            self.assertEqual(proc.returncode, 0, proc.stdout)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    OLD = "/usr/bin/python3"

    def old_python(self):
        if not os.access(self.OLD, os.X_OK):
            self.skipTest("no system python3 to test with")
        code = subprocess.run([self.OLD, "-c", "import sys; sys.exit(sys.version_info >= (3, 11))"]).returncode
        if code != 0:
            self.skipTest("the system python3 already reads TOML")

    def run_old(self, path_env):
        tmp = tempfile.mkdtemp(prefix="post-old-")
        self.addCleanup(shutil.rmtree, tmp, True)
        home = os.path.join(tmp, "home")
        os.makedirs(os.path.join(home, "custom-to-acme"))
        with open(os.path.join(home, "custom-to-acme", "config.toml"), "w") as handle:
            handle.write("repos = []\n")
        draft = os.path.join(tmp, "draft.txt")
        with open(draft, "w") as handle:
            handle.write("Hello.\n")
        env = {"PATH": path_env, "POST_HOME": home, "HOME": tmp}
        return subprocess.run([self.OLD, os.path.join(MACHINE_DIR, "bin", "post"), "check", draft, "--setup", "acme"],
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=tmp)

    def test_an_old_python_runs_with_a_newer_one_on_path(self):
        self.old_python()
        newer = os.path.dirname(os.path.realpath(sys.executable))
        if sys.version_info < (3, 11):
            self.skipTest("the test runner itself is older than 3.11")
        proc = self.run_old("/usr/bin" + os.pathsep + newer)
        self.assertEqual(proc.returncode, base.OK, proc.stdout)

    def test_an_old_python_with_no_newer_one_says_why(self):
        self.old_python()
        proc = self.run_old("/usr/bin")
        self.assertEqual(proc.returncode, base.SETUP, proc.stdout)
        self.assertIn("3.11", proc.stdout)


class NameTests(unittest.TestCase):
    FORBIDDEN = re.compile(r"vercel|pranit|rauch|custom-to-fx|aig test|zig build|\bfx\b|libfx|fazxes", re.I)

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
        self.assertTrue(self.FORBIDDEN.search("see custom-to-fx/post"))


if __name__ == "__main__":
    unittest.main()
