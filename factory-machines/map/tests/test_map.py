"""Tests for the map machine. Most run bin/map on throwaway git repos copied from tests/fixtures.

The engine (ast-grep-py) must be installed for the running Python: set MAP_ENGINE to its folder, or run
`bin/map engine install --yes` first. Tests that need it fail with that instruction rather than skip.
No test runs a real SCIP indexer: tests/fake_indexer.py copies an index from tests/fixtures/scip, made by the real
indexers (see its README), so the approval, run, and staleness rules are tested on the real code path.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MACHINE = os.path.dirname(HERE)
BIN = os.path.join(MACHINE, "bin", "map")
FIXTURES = os.path.join(HERE, "fixtures")
# The engine folder from the real home: tests give each repo its own MAP_HOME, which has no engine.
sys.path.insert(0, os.path.join(MACHINE, "lib"))
from mapping import link, packs, scip  # noqa: E402  (the standard-library parts, no engine)
from mapping.extract import call_follows  # noqa: E402

ENGINE = os.environ.get("MAP_ENGINE") or os.path.join(
    os.path.abspath(os.path.expanduser(os.environ.get("MAP_HOME") or "~/.map")), "engine",
    f"py{sys.version_info[0]}.{sys.version_info[1]}")


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Repo:
    """A throwaway git repo copied from a fixture, with its own MAP_HOME."""

    def __init__(self, fixture):
        self.tmp = tempfile.mkdtemp(prefix="map-test-")
        self.path = os.path.join(self.tmp, "repo")
        shutil.copytree(os.path.join(FIXTURES, fixture), self.path)
        git(self.path, "init", "-q")
        git(self.path, "add", "-A")
        git(self.path, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "init")
        self.home = os.path.join(self.tmp, "home")

    def map(self, *args, env=None):
        e = dict(os.environ, MAP_HOME=self.home, MAP_ENGINE=ENGINE)
        e.pop("MAP_REEXEC", None)
        if env:
            e.update(env)
        p = subprocess.run([sys.executable, BIN, *args], cwd=self.path, env=e, capture_output=True, text=True)
        return p.returncode, p.stdout, p.stderr

    def ok(self, *args):
        code, out, err = self.map(*args)
        if code != 0:
            raise AssertionError(f"map {' '.join(args)} exited {code}\n{out}\n{err}")
        return out

    def write(self, rel, text):
        with open(os.path.join(self.path, rel), "w") as f:
            f.write(text)

    def cleanup(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def site_lines(out):
    """{"path:line": "class"} for every answer line `path:line  name  [class...]`."""
    found = {}
    for line in out.splitlines():
        parts = line.split()
        if parts and ":" in parts[0] and parts[0].rsplit(":", 1)[1].isdigit() and "[" in line:
            found[parts[0]] = line[line.index("[") + 1:line.rindex("]")]
    return found


def fn_row(out, name):
    """The `map file` line for function `name`."""
    return next(l for l in out.splitlines() if re.search(r"\bfn\s+(\S+\.)?" + re.escape(name) + r"\b", l))


class EngineRequired(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probe = Repo("zig")
        code, out, err = probe.map("engine", "check")
        probe.cleanup()
        if code != 0:
            raise AssertionError(f"the engine is not installed for this Python: {out}{err}"
                                 "Set MAP_ENGINE, or run `bin/map engine install --yes`.")


class ZigTests(EngineRequired):
    def setUp(self):
        self.r = Repo("zig")
        self.r.ok("refresh")

    def tearDown(self):
        self.r.cleanup()

    def test_a_checkout_without_build_zig_has_no_zig_build_status(self):
        out = self.r.ok("status")
        self.assertNotIn("zig build:", out)
        self.assertNotIn("module names map hasn't read", out)

    def test_a_path_under_a_folder_whose_name_starts_with_a_dot_keeps_its_dot(self):
        os.makedirs(os.path.join(self.r.path, ".tools"))
        self.r.write(".tools/gen.zig", "pub fn gen() u32 {\n    return helper();\n}\n\nfn helper() u32 {\n    return 1;\n}\n")
        self.r.ok("refresh")
        for path in (".tools/gen.zig", "./.tools/gen.zig"):
            out = self.r.ok("file", path)
            self.assertTrue(out.startswith(".tools/gen.zig:") or "\n.tools/gen.zig:" in out, out)
            self.assertIn("helper", out)
            self.assertEqual({".tools/gen.zig:2": "resolved"}, site_lines(self.r.ok("callers", path.replace("gen.zig", "gen.zig:5"))))

    def test_callers_of_a_function_skip_the_decoy_the_comment_and_the_string(self):
        found = site_lines(self.r.ok("callers", "src/util.zig:3"))
        self.assertEqual({"src/main.zig:9", "src/main.zig:27"}, {k for k, v in found.items() if v == "resolved"})
        self.assertNotIn("src/main.zig:10", found)  # other.helper, a different function
        self.assertNotIn("src/main.zig:13", found)  # a comment
        self.assertNotIn("src/main.zig:14", found)  # a string

    def test_taking_the_address_is_a_reference_not_a_call(self):
        self.assertNotIn("src/main.zig:11", site_lines(self.r.ok("callers", "src/util.zig:3")))
        refs = site_lines(self.r.ok("refs", "src/util.zig:3"))
        self.assertEqual("used as a value", refs.get("src/main.zig:11"))
        self.assertEqual("used as a value", refs.get("src/util.zig:8"))  # a field default

    def test_method_callers_use_written_types_and_list_generic_calls_as_unresolved(self):
        found = site_lines(self.r.ok("callers", "Box.grow"))
        resolved = {k for k, v in found.items() if v == "resolved"}
        # util.zig:12-13 sit in a function declared after a field default that names a function: their caller
        # must still be found (a scope table built before every declaration is read would drop it).
        self.assertEqual({"src/main.zig:8", "src/main.zig:17", "src/util.zig:4", "src/util.zig:12", "src/util.zig:13",
                          "src/extra/pool.zig:63"}, resolved)
        self.assertEqual("unresolved: generic", found.get("src/main.zig:22"))

    def test_the_decoy_method_has_no_resolved_callers(self):
        found = site_lines(self.r.ok("callers", "Other.grow"))
        self.assertEqual(set(), {k for k, v in found.items() if v == "resolved"})
        self.assertEqual("unresolved: generic", found.get("src/main.zig:22"))

    def test_self_through_this_resolves(self):
        self.assertEqual({"src/box.zig:8": "resolved"}, site_lines(self.r.ok("callers", "Box.bump")))

    def test_a_function_pointer_call_is_unresolved(self):
        self.assertEqual("unresolved: fn-pointer", site_lines(self.r.ok("callees", "src/main.zig:6")).get("src/main.zig:12"))

    def test_an_ambiguous_name_is_refused_with_the_candidates(self):
        code, out, _ = self.r.map("callers", "helper")
        self.assertEqual(1, code)
        self.assertIn("src/util.zig:3", out)
        self.assertIn("src/extra/other.zig:1", out)

    def test_outline_lists_methods_with_line_ranges(self):
        out = self.r.ok("file", "src/box.zig")
        self.assertIn("Box.grow", out)
        self.assertIn("6-9", out)

    def test_file_marks_a_function_nothing_names_as_unreferenced(self):
        self.assertIn("unreferenced", fn_row(self.r.ok("file", "src/util.zig"), "neverCalled"))

    def test_a_function_stored_only_in_a_table_is_used_as_a_value(self):
        row = fn_row(self.r.ok("file", "src/util.zig"), "onlyStored")
        self.assertIn("1 used as a value", row)
        self.assertNotIn("unreferenced", row)

    def test_impact_follows_callers_transitively(self):
        out = self.r.ok("impact", "Box.bump")
        for name in ("Box.grow", "helper", "main", "twice"):
            self.assertIn(name, out)

    def test_tests_for_finds_the_test_that_reaches_it(self):
        self.assertIn("main grows the box", self.r.ok("tests-for", "Box.grow"))


class ZigConstructTests(EngineRequired):
    """Shapes found on a large real repo that the first version missed: each was a wrong or empty answer there."""

    def setUp(self):
        self.r = Repo("zig")
        self.r.ok("refresh")

    def tearDown(self):
        self.r.cleanup()

    def test_try_init_a_struct_literal_and_a_local_types_field_all_resolve(self):
        found = site_lines(self.r.ok("callers", "Pool.add"))
        self.assertEqual({"src/extra/pool.zig:18", "src/extra/pool.zig:20", "src/extra/pool.zig:21", "src/extra/pool.zig:46",
                          "src/extra/pool.zig:59"}, {k for k, v in found.items() if v == "resolved"})

    def test_a_name_declared_in_two_blocks_takes_the_nearest_one(self):
        self.assertEqual("resolved", site_lines(self.r.ok("callers", "Pool.add")).get("src/extra/pool.zig:59"))
        self.assertEqual("resolved", site_lines(self.r.ok("callers", "Box.grow")).get("src/extra/pool.zig:63"))

    def test_another_languages_call_by_the_same_name_is_not_a_candidate(self):
        self.assertNotIn("scripts/grow.js:2", site_lines(self.r.ok("callers", "Box.grow")))

    def test_boolean_not_of_a_call_is_still_a_call(self):
        self.assertEqual({"src/extra/pool.zig:21": "resolved"}, site_lines(self.r.ok("callers", "src/extra/pool.zig:24")))

    def test_a_method_of_a_generic_type_has_its_own_caller(self):
        out = self.r.ok("callers", "src/extra/pool.zig:39")
        self.assertEqual({"src/extra/pool.zig:34": "resolved"}, site_lines(out))
        self.assertIn("Wrapper.poke", out)

    def test_a_written_generic_type_resolves_its_methods(self):
        self.assertEqual({"src/extra/pool.zig:55": "resolved"}, site_lines(self.r.ok("callers", "Wrapper.poke")))

    def test_a_call_on_a_loop_capture_is_inferred_not_unknown(self):
        self.assertEqual("unresolved: inferred-type", site_lines(self.r.ok("callers", "Box.grow")).get("src/extra/pool.zig:53"))


class StalenessTests(EngineRequired):
    def setUp(self):
        self.r = Repo("zig")
        self.r.ok("refresh")

    def tearDown(self):
        self.r.cleanup()

    def test_a_fresh_map_answers(self):
        self.assertEqual(0, self.r.map("callers", "src/util.zig:3")[0])

    def test_an_edited_file_makes_queries_refuse_until_refresh(self):
        self.r.write("src/extra/other.zig", "pub fn helper() void {}\npub fn more() void {}\n")
        code, out, _ = self.r.map("callers", "src/util.zig:3")
        self.assertEqual(1, code)
        self.assertIn("STALE", out)
        self.assertIn("map refresh", out)
        self.r.ok("refresh")
        self.assertIn("more", self.r.ok("file", "src/extra/other.zig"))

    def test_stale_ok_answers_with_a_banner(self):
        self.r.write("src/extra/other.zig", "pub fn helper() void {}\n\n")
        code, out, _ = self.r.map("callers", "src/util.zig:3", "--stale-ok")
        self.assertEqual(0, code)
        self.assertIn("STALE", out)

    def test_a_new_commit_is_stale(self):
        self.r.write("src/extra/new.zig", "pub fn fresh() void {}\n")
        git(self.r.path, "add", "-A")
        git(self.r.path, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "two")
        self.assertEqual(1, self.r.map("status")[0])

    def test_refresh_reparses_only_changed_files(self):
        self.r.write("src/extra/other.zig", "pub fn helper() void {}\n\n\n")
        out = self.r.ok("refresh")
        self.assertIn("parsed 1 of 6", out)


class ParseErrorTests(EngineRequired):
    def test_a_file_that_fails_to_parse_is_listed(self):
        r = Repo("zig")
        try:
            r.write("src/broken.zig", "pub fn broken( {\n")
            git(r.path, "add", "-A")
            git(r.path, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "broken")
            r.ok("refresh")
            code, out, _ = r.map("status")
            self.assertEqual(0, code)
            self.assertIn("src/broken.zig", out)
            self.assertIn("parse errors", out)
        finally:
            r.cleanup()


def with_index(repo, fixture, lang, base_pack, approve=True):
    """Give the repo a pack for lang whose indexer is the stand-in, copying tests/fixtures/scip/<fixture>.scip.
    Returns the marker file the stand-in appends one line to per run."""
    marker = os.path.join(repo.tmp, "indexer-runs")
    with open(base_pack) as f:
        text = f.read()
    text = text.split("\n[indexer]")[0].rstrip() + "\n\n[indexer]\n" + "command = " + json.dumps(
        [sys.executable, os.path.join(HERE, "fake_indexer.py"), os.path.join(FIXTURES, "scip", f"{fixture}.scip"),
         "{out}", marker]) + "\n"
    folder = os.path.join(repo.home, "languages", lang)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "pack.toml"), "w") as f:
        f.write(text)
    if approve:
        repo.ok("lang", "approve", lang, "--yes")
    return marker


def runs(marker):
    return len(open(marker).read().splitlines()) if os.path.exists(marker) else 0


SHIPPED = os.path.join(MACHINE, "languages")
RUST_PACK = os.path.join(FIXTURES, "packs", "rust.toml")


class PythonTests(EngineRequired):
    def setUp(self):
        self.r = Repo("python")
        with_index(self.r, "python", "python", os.path.join(SHIPPED, "python.toml"))
        self.r.ok("refresh")

    def tearDown(self):
        self.r.cleanup()

    def test_callers_follow_imports_aliases_and_module_attributes(self):
        found = site_lines(self.r.ok("callers", "pkg/base.py:1"))
        self.assertEqual({"pkg/base.py:7", "pkg/engine.py:5", "pkg/engine.py:10", "other/thing.py:6", "tests/test_base.py:7",
                          "tests/test_base.py:12"},
                         {k for k, v in found.items() if v == "exact"})
        self.assertNotIn("pkg/helpers.py:6", found)
        self.assertNotIn("other/thing.py:5", found)

    def test_self_method_resolves_and_a_file_objects_write_does_not(self):
        found = site_lines(self.r.ok("callers", "Store.write"))
        self.assertEqual("exact", found.get("pkg/engine.py:13"))
        self.assertNotEqual("exact", found.get("pkg/base.py:3", "absent"))

    def test_a_decorated_function_is_used_by_its_decorator(self):
        row = fn_row(self.r.ok("file", "pkg/hooks.py"), "on_save")
        self.assertIn("1 used as a value", row)
        self.assertNotIn("unreferenced", row)

    def test_a_function_passed_by_keyword_is_used_as_a_value(self):
        out = self.r.ok("file", "pkg/hooks.py")
        self.assertIn("1 used as a value", fn_row(out, "notify"))
        self.assertIn("unreferenced", fn_row(out, "orphan"))

    def test_a_unittest_method_in_a_test_file_is_a_test(self):
        out = self.r.ok("tests-for", "pkg/base.py:1")
        self.assertIn("test_writes", out)
        self.assertIn("WriteTests.test_writes_again", out)  # its class isn't named Test*, its file is test_*.py
        self.assertIn("2 tests", out)

    def test_a_module_chain_in_a_list_is_a_use_of_its_function(self):
        self.assertIn("1 used as a value", fn_row(self.r.ok("file", "pkg/base.py"), "touch"))


class NoIndexTests(EngineRequired):
    def test_without_an_index_every_call_is_name_only_and_the_header_says_why(self):
        r = Repo("python")
        try:
            r.ok("refresh")
            out = r.ok("callers", "pkg/base.py:1")
            classes = set(site_lines(out).values())
            self.assertTrue(classes and all(c.startswith("name-only: no index") for c in classes), out)
            self.assertIn("NOTE: python calls are name-only", out)
            self.assertIn("map lang approve python --yes", out)
        finally:
            r.cleanup()


class TypeScriptTests(EngineRequired):
    def setUp(self):
        self.r = Repo("ts")
        with_index(self.r, "ts", "typescript", os.path.join(SHIPPED, "typescript.toml"))
        self.r.ok("refresh")

    def tearDown(self):
        self.r.cleanup()

    def test_a_same_file_call_is_exact_and_one_the_indexer_cant_link_is_name_only(self):
        found = site_lines(self.r.ok("callers", "src/store.ts:2"))
        self.assertEqual({"src/store.ts:13"}, {k for k, v in found.items() if v == "exact"}, found)
        # The indexer gives an object literal's method a different local symbol in each file, so a call from
        # another file can't be linked: it is listed, never claimed.
        self.assertEqual("name-only: the indexer couldn't link it", found.get("src/use.ts:5"))
        for decoy in ("src/use.ts:9", "src/use.ts:15"):
            self.assertNotEqual("exact", found.get(decoy, "absent"))
        for absent in ("src/local.test.ts:5", "src/use.ts:14"):
            self.assertNotIn(absent, found)

    def test_a_const_is_a_function_only_when_its_value_is_one(self):
        out = self.r.ok("file", "src/table.ts")
        self.assertIn("class  handlers", out)  # const handlers = { ... }: a container, not a function
        self.assertNotIn("fn  handlers", out)

    def test_every_function_in_a_test_file_is_a_test(self):
        out = self.r.ok("file", "src/local.test.ts")
        rows = [l for l in out.splitlines() if l.startswith("  ")]
        self.assertTrue(rows and all("  test  " in l for l in rows if "  class  " not in l), out)

    def test_a_shorthand_property_and_an_export_list_are_uses(self):
        out = self.r.ok("file", "src/table.ts")
        self.assertIn("1 used as a value", fn_row(out, "onClick"))
        self.assertIn("1 used as a value", fn_row(out, "onKey"))
        self.assertIn("unreferenced", fn_row(out, "unused"))


class RustLinkTests(EngineRequired):
    def setUp(self):
        self.r = Repo("rust")
        self.marker = with_index(self.r, "rust", "rust", RUST_PACK)
        self.r.ok("refresh")

    def tearDown(self):
        self.r.cleanup()

    def test_a_namesake_on_another_type_is_not_a_caller(self):
        found = site_lines(self.r.ok("callers", "Gate.matched"))
        self.assertEqual({"src/lib.rs:18", "src/lib.rs:46"}, {k for k, v in found.items() if v == "exact"}, found)
        door = site_lines(self.r.ok("callers", "Door.matched"))
        self.assertEqual({"src/lib.rs:18"}, {k for k, v in door.items() if v == "exact"}, door)

    def test_a_call_inside_a_macro_call_is_exact_and_one_in_a_macro_body_is_name_only(self):
        found = site_lines(self.r.ok("callers", "Gate.matched"))
        self.assertEqual("exact", found["src/lib.rs:46"])  # assert!(g.matched("y"))
        self.assertEqual("name-only: not in the index", found["src/lib.rs:23"])  # inside macro_rules!

    def test_a_function_passed_as_a_value_is_a_use_not_a_call(self):
        out = self.r.ok("file", "src/lib.rs")
        self.assertIn("0 callers, 1 used as a value", fn_row(out, "check"))
        self.assertIn("unreferenced", fn_row(out, "passes"))

    def test_an_attribute_marks_a_test_and_tests_for_finds_it(self):
        out = self.r.ok("tests-for", "Gate.matched")
        self.assertIn("tests.gate_matches", out)
        self.assertIn("1 tests", out)

    def test_the_fixture_indexes_match_their_sources(self):
        import hashlib
        with open(os.path.join(FIXTURES, "scip", "sources.json")) as f:
            recorded = json.load(f)
        for fixture, files in recorded.items():
            root = os.path.join(FIXTURES, fixture)
            now = {}
            for dp, _, fs in os.walk(root):
                for name in fs:
                    path = os.path.join(dp, name)
                    with open(path, "rb") as h:
                        now[os.path.relpath(path, root)] = hashlib.sha256(h.read()).hexdigest()[:16]
            self.assertEqual(files, now, f"tests/fixtures/{fixture} changed: rebuild scip/{fixture}.scip (see its README)")


class IndexerTests(EngineRequired):
    def setUp(self):
        self.r = Repo("rust")

    def tearDown(self):
        self.r.cleanup()

    def test_a_failed_indexer_is_reported_by_its_error_line_not_its_stack_trace(self):
        marker = with_index(self.r, "rust", "rust", RUST_PACK)
        with open(os.path.join(os.path.dirname(marker), "fail"), "w") as f:
            f.write("Error: Cannot find module 'loader'\n    at load (/opt/tool/errors.js:3:9)\n    at main (/opt/tool/cli.js:9:1)\n")
        self.r.ok("refresh")
        out = self.r.ok("status")
        self.assertIn("): Error: Cannot find module 'loader'.", out)
        self.assertNotIn("at main", out)

    def test_an_unapproved_indexer_never_runs_and_calls_are_name_only(self):
        marker = with_index(self.r, "rust", "rust", RUST_PACK, approve=False)
        self.r.ok("refresh")
        self.assertEqual(0, runs(marker))
        out = self.r.ok("callers", "Gate.matched")
        self.assertIn("isn't approved", out)
        self.assertFalse([v for v in site_lines(out).values() if v == "exact"], out)

    def test_approve_without_yes_waits_and_records_nothing(self):
        with_index(self.r, "rust", "rust", RUST_PACK, approve=False)
        code, out, _ = self.r.map("lang", "approve", "rust")
        self.assertEqual(3, code, out)
        self.assertIn("fake_indexer.py", out)
        self.assertFalse(os.path.exists(os.path.join(self.r.home, "approvals.json")))

    def test_an_approved_indexer_runs_only_when_its_files_change(self):
        marker = with_index(self.r, "rust", "rust", RUST_PACK)
        self.r.ok("refresh")
        self.r.ok("refresh")
        self.assertEqual(1, runs(marker))
        self.r.write("src/other.rs", open(os.path.join(self.r.path, "src", "other.rs")).read() + "\n")
        self.r.ok("refresh")
        self.assertEqual(2, runs(marker))

    def test_a_changed_command_needs_approving_again(self):
        marker = with_index(self.r, "rust", "rust", RUST_PACK)
        pack = os.path.join(self.r.home, "languages", "rust", "pack.toml")
        with open(pack) as f:
            text = f.read()
        python = json.dumps(sys.executable) + ", "
        self.assertIn(python, text)
        with open(pack, "w") as f:
            f.write(text.replace(python, python + '"-S", ', 1))  # the same tool, a different command
        self.r.ok("refresh")
        self.assertEqual(0, runs(marker))
        self.assertIn("isn't approved", self.r.ok("callers", "Gate.matched"))
        # Approved too, the new command runs: the last index came from the old command, so it isn't reused.
        self.r.ok("lang", "approve", "rust", "--yes")
        self.r.ok("refresh")
        self.assertEqual(1, runs(marker))

    def test_an_index_from_an_earlier_command_is_not_reused(self):
        marker = with_index(self.r, "rust", "rust", RUST_PACK)
        self.r.ok("refresh")
        pack = os.path.join(self.r.home, "languages", "rust", "pack.toml")
        with open(pack) as f:
            text = f.read()
        python = json.dumps(sys.executable) + ", "
        with open(pack, "w") as f:
            f.write(text.replace(python, python + '"-S", ', 1))
        self.r.ok("lang", "approve", "rust", "--yes")
        self.r.ok("refresh")
        self.assertEqual(2, runs(marker))

    def test_a_failed_index_keeps_the_old_one_only_for_unchanged_files(self):
        marker = with_index(self.r, "rust", "rust", RUST_PACK)
        self.r.ok("refresh")
        open(os.path.join(os.path.dirname(marker), "fail"), "w").close()
        other = os.path.join(self.r.path, "src", "other.rs")
        self.r.write("src/other.rs", open(other).read() + "\n")
        self.r.ok("refresh")
        self.assertEqual(2, runs(marker))
        out = self.r.ok("callers", "Gate.matched")
        self.assertIn("its indexer failed", out)
        self.assertEqual("exact", site_lines(out).get("src/lib.rs:18"), out)  # lib.rs didn't change
        lib = os.path.join(self.r.path, "src", "lib.rs")
        self.r.write("src/lib.rs", open(lib).read() + "\n")
        self.r.ok("refresh")
        self.assertEqual("name-only: changed since the index", site_lines(self.r.ok("callers", "Gate.matched")).get("src/lib.rs:18"))


class LangTests(EngineRequired):
    def setUp(self):
        self.r = Repo("rust")

    def tearDown(self):
        self.r.cleanup()

    def pack(self, text):
        folder = os.path.join(self.r.home, "languages", "rust")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "pack.toml"), "w") as f:
            f.write(text)

    def test_new_scaffolds_from_the_checkout_and_refuses_to_overwrite(self):
        out = self.r.ok("lang", "new", "rust", "--ext", ".rs", "--grammar", "rust")
        self.assertIn("function_item", out)
        with open(os.path.join(self.r.home, "languages", "rust", "pack.toml")) as f:
            self.assertIn('kind = "function_item"', f.read())
        code, out, _ = self.r.map("lang", "new", "rust", "--ext", ".rs", "--grammar", "rust")
        self.assertEqual(1, code, out)

    def test_new_refuses_a_grammar_the_engine_lacks(self):
        code, out, _ = self.r.map("lang", "new", "rust", "--ext", ".rs", "--grammar", "rusty")
        self.assertEqual(1, code, out)
        self.assertIn("isn't a grammar", out)

    def test_refresh_refuses_a_pack_with_a_grammar_the_engine_lacks(self):
        with open(RUST_PACK) as f:
            self.pack(f.read().replace('grammar = "rust"', 'grammar = "rusty"'))
        code, out, err = self.r.map("refresh")
        self.assertEqual(2, code, out + err)
        self.assertIn("grammar 'rusty'", out)

    def test_check_passes_a_fitting_pack(self):
        with open(RUST_PACK) as f:
            self.pack(f.read())
        self.assertIn("rust: OK", self.r.ok("lang", "check", "rust"))

    def test_check_refuses_a_kind_no_grammar_has(self):
        with open(RUST_PACK) as f:
            self.pack(f.read().replace('kind = "trait_item"', 'kind = "trait_itme"'))
        code, out, _ = self.r.map("lang", "check", "rust")
        self.assertEqual(1, code, out)
        self.assertIn("no grammar of this pack has a trait_itme node", out)

    def test_check_refuses_a_field_the_nodes_lack(self):
        with open(RUST_PACK) as f:
            self.pack(f.read().replace('kind = "function_item"\nname = "name"', 'kind = "function_item"\nname = "nme"', 1))
        code, out, _ = self.r.map("lang", "check", "rust")
        self.assertEqual(1, code, out)
        self.assertIn("has a `nme` field", out)


def _varint(n):
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _len(field, data):
    return _varint(field << 3 | 2) + _varint(len(data)) + data


def _int(field, n):
    return _varint(field << 3) + _varint(n)


TEXT = "fn f() {\n  g(); ext(); lost(); loc();\n  h();\n}\nfn g() {\n  f\n}\n"
REPO, OTHER = "scip-x pkg repo 1 ", "scip-x pkg other 2 "


def _facts():
    g_at = TEXT.index("fn g")
    decls = [{"name": "f", "kind": "fn", "container": "", "line": 1, "col": 4, "end": 4, "start_byte": 0, "end_byte": g_at - 1},
             {"name": "g", "kind": "fn", "container": "", "line": 5, "col": 4, "end": 7, "start_byte": g_at, "end_byte": len(TEXT)}]
    calls = [{"line": 2, "col": c, "chain": [n], "in": 0} for n, c in (("g", 3), ("ext", 8), ("lost", 15), ("loc", 23))]
    calls.append({"line": 3, "col": 3, "chain": ["h"], "in": 0})
    return {"a.x": {"lang": "x", "decls": decls, "calls": calls, "modules": []}}


def _doc():
    occ = [(0, 3, 0, 4, REPO + "f().", 1), (4, 3, 4, 4, REPO + "g().", 1),
           (0, 3, 0, 4, REPO + "f().", 0),  # the indexer also records the definition's name as a reference
           (1, 2, 1, 3, REPO + "g().", 0), (1, 7, 1, 10, OTHER + "ext().", 0), (1, 14, 1, 18, REPO + "lost().", 0),
           (1, 22, 1, 25, "local 3", 0), (5, 2, 5, 3, REPO + "f().", 0)]
    return [{"path": "a.x", "encoding": 0, "occurrences": occ}]


class LinkUnitTests(unittest.TestCase):
    def rows(self, indexed_blob="b1", docs=True):
        calls, refs = link.link(_facts(), lambda p: TEXT, _doc() if docs else None, {"a.x": indexed_blob}, {"a.x": "b1"},
                                "no index: not approved")
        return {(c["line"], c["col"]): (c["cls"], c["reason"] or c["external"] or c["target"]) for c in calls}, refs

    def test_every_class_comes_from_the_index_or_is_name_only(self):
        calls, refs = self.rows()
        self.assertEqual({(2, 3): ("exact", "a.x#1"), (2, 8): ("external", "ext()."),
                          (2, 15): ("name-only", "defined nowhere in the index"),
                          (2, 23): ("name-only", "the indexer couldn't link it"),
                          (3, 3): ("name-only", "not in the index")}, calls)
        self.assertEqual([("a.x", 6, "a.x#0", "a.x#1")], [(r["path"], r["line"], r["target"], r["caller"]) for r in refs])

    def test_a_file_changed_since_the_index_is_all_name_only(self):
        calls, refs = self.rows(indexed_blob="old")
        self.assertEqual({("name-only", "changed since the index")}, set(calls.values()))
        self.assertEqual([], refs)

    def test_without_an_index_every_call_is_name_only(self):
        calls, _ = self.rows(docs=False)
        self.assertEqual({("name-only", "no index: not approved")}, set(calls.values()))
        self.assertEqual(5, len(calls))

    def test_a_call_needs_a_parenthesis_after_optional_generic_arguments(self):
        self.assertTrue(call_follows("foo(x)", 3))
        self.assertTrue(call_follows("foo::<T>(x)", 3))
        self.assertTrue(call_follows("foo<Map<K, V>>(x)", 3))
        self.assertFalse(call_follows("a < b;", 1))
        self.assertFalse(call_follows("foo;", 3))
        self.assertFalse(call_follows("foo! (x)", 3))


class ScipReaderTests(unittest.TestCase):
    def index(self):
        typed = _len(2, b"sym a") + _int(3, 1) + _len(8, _int(1, 4) + _int(2, 6) + _int(3, 9))
        packed = _len(1, _varint(5) + _varint(2) + _varint(7)) + _len(2, b"sym b")
        multi = _len(9, _int(1, 1) + _int(2, 0) + _int(3, 2) + _int(4, 3)) + _len(2, b"sym c") + _int(15, 7)
        doc = _len(1, b"src/a.rs") + _int(6, 1) + _len(2, typed) + _len(2, packed) + _len(2, multi) + _len(14, b"junk")
        return _len(1, b"meta") + _len(2, doc) + _int(9, 1)

    def test_typed_and_packed_ranges_decode_and_unknown_fields_are_skipped(self):
        [doc] = scip.read(self.index())
        self.assertEqual("src/a.rs", doc["path"])
        self.assertEqual(scip.UTF8, doc["encoding"])
        self.assertEqual([(4, 6, 4, 9, "sym a", 1), (5, 2, 5, 7, "sym b", 0), (1, 0, 2, 3, "sym c", 0)], doc["occurrences"])

    def test_a_truncated_index_is_refused(self):
        with self.assertRaises(scip.ScipError):
            scip.read(self.index()[:-3])

    def test_columns_become_string_indexes(self):
        line = 'let s = "é€"; foo(s);'
        at = line.index("foo")
        self.assertEqual(at, scip.column(line, len(line[:at].encode("utf-8")), scip.UTF8))
        self.assertEqual(at, scip.column(line, len(line[:at].encode("utf-16-le")) // 2, scip.UTF16))
        self.assertEqual(3, scip.column("abc", 3, scip.UTF8))


class PackTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="map-packs-")
        self.old = os.environ.get("MAP_HOME")
        os.environ["MAP_HOME"] = self.home

    def tearDown(self):
        if self.old is None:
            os.environ.pop("MAP_HOME", None)
        else:
            os.environ["MAP_HOME"] = self.old
        shutil.rmtree(self.home, ignore_errors=True)

    def write(self, name, text):
        folder = os.path.join(self.home, "languages", name)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "pack.toml"), "w") as f:
            f.write(text)

    BASE = 'name = "{name}"\ngrammar = "go"\nextensions = ["{ext}"]\n[[functions]]\nkind = "function_declaration"\nname = "name"\n'

    def test_the_shipped_packs_load_and_a_valid_one_is_added(self):
        self.write("go", self.BASE.format(name="go", ext=".go"))
        found = packs.load_all()
        self.assertEqual({"python", "typescript", "go"}, set(found))
        self.assertEqual("yours", found["go"]["origin"])
        self.assertEqual(("typescript", "tsx"), packs.by_extension(found)[".tsx"])

    def test_an_unknown_key_is_refused(self):
        # At the top, before any table: after [[functions]] it would be a key of that table instead.
        self.write("go", 'calls = ["call_expression"]\n' + self.BASE.format(name="go", ext=".go"))
        with self.assertRaises(packs.SetupProblem) as e:
            packs.load_all()
        self.assertIn(": unknown keys: calls", str(e.exception))
        self.write("go", self.BASE.format(name="go", ext=".go") + 'callee = "function"\n')
        with self.assertRaises(packs.SetupProblem) as e:
            packs.load_all()
        self.assertIn("[[functions]] number 1 has unknown keys: callee", str(e.exception))

    def test_a_pack_named_unlike_its_folder_is_refused(self):
        self.write("go", self.BASE.format(name="golang", ext=".go"))
        with self.assertRaises(packs.SetupProblem):
            packs.load_all()

    def test_two_packs_claiming_one_extension_and_a_zig_claim_are_refused(self):
        self.write("go", self.BASE.format(name="go", ext=".py"))
        with self.assertRaises(packs.SetupProblem) as e:
            packs.load_all()
        self.assertIn(".py is claimed by two packs", str(e.exception))
        self.write("go", self.BASE.format(name="go", ext=".zig"))
        with self.assertRaises(packs.SetupProblem):
            packs.load_all()

    def test_an_indexer_that_writes_no_index_is_refused(self):
        self.write("go", self.BASE.format(name="go", ext=".go") + '[indexer]\ncommand = ["scip-go"]\n')
        with self.assertRaises(packs.SetupProblem) as e:
            packs.load_all()
        self.assertIn("{out}", str(e.exception))

    def test_the_approval_key_follows_the_command(self):
        self.write("go", self.BASE.format(name="go", ext=".go") + '[indexer]\ncommand = ["scip-go", "--output", "{out}"]\n')
        a = packs.approval_key(packs.load_all()["go"])
        self.write("go", self.BASE.format(name="go", ext=".go") + '[indexer]\ncommand = ["scip-go", "-o", "{out}"]\n')
        self.assertNotEqual(a, packs.approval_key(packs.load_all()["go"]))


class OutputTests(EngineRequired):
    def test_the_index_is_deterministic(self):
        a, b = Repo("zig"), Repo("zig")
        try:
            a.ok("refresh"); b.ok("refresh")
            self.assertEqual(a.ok("status", "--digest").split()[-1], b.ok("status", "--digest").split()[-1])
        finally:
            a.cleanup(); b.cleanup()

    def test_the_header_counts_mapped_files_out_of_all_files(self):
        r = Repo("zig")
        try:
            r.ok("refresh")
            head = r.ok("callers", "Box.grow").splitlines()[0]
            m = re.search(r"(\d+) files mapped \(of (\d+) in the checkout\)", head)
            self.assertTrue(m, head)  # a bare "N files" reads like a cap
            self.assertLessEqual(int(m.group(1)), int(m.group(2)))
        finally:
            r.cleanup()

    def test_every_answer_line_has_an_evidence_class(self):
        r = Repo("zig")
        try:
            r.ok("refresh")
            out = r.ok("callers", "Box.grow")
            classes = set(site_lines(out).values())
            self.assertTrue(classes, out)
            for c in classes:
                self.assertTrue(c in ("exact", "resolved", "syntax") or c.startswith("unresolved: "), c)
        finally:
            r.cleanup()


class EngineMissingTests(unittest.TestCase):
    def test_no_engine_is_a_setup_problem_with_the_install_command(self):
        r = Repo("zig")
        try:
            code, out, err = r.map("refresh", env={"MAP_ENGINE": os.path.join(r.tmp, "no-engine")})
            self.assertEqual(2, code)
            self.assertIn("map engine install", out + err)
        finally:
            r.cleanup()

    def test_engine_install_waits_for_the_person(self):
        r = Repo("zig")
        try:
            code, out, _ = r.map("engine", "install", env={"MAP_ENGINE": os.path.join(r.tmp, "no-engine")})
            self.assertEqual(3, code)
            self.assertIn("--yes", out)
            self.assertFalse(os.path.exists(os.path.join(r.tmp, "no-engine")))
        finally:
            r.cleanup()


class HostileCheckoutTests(EngineRequired):
    """A checkout's own Python files never run inside map. Agreeing to download the engine, or refreshing a
    map, isn't agreeing to run the repo's code."""

    def setUp(self):
        self.r = Repo("python")
        self.marker = os.path.join(self.r.tmp, "planted-code-ran")
        plant = f"open({self.marker!r}, 'w').write('ran')\n"
        self.r.write("pip.py", plant)
        os.makedirs(os.path.join(self.r.path, "multiprocessing"))
        self.r.write("multiprocessing/__init__.py", plant)
        for i in range(60):  # enough files that refresh parses them in worker processes
            self.r.write(f"bulk_{i}.py", f"def f{i}():\n    return {i}\n")
        git(self.r.path, "add", "-A")
        git(self.r.path, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "plant")

    def tearDown(self):
        self.r.cleanup()

    def test_engine_install_never_runs_the_checkouts_pip(self):
        engine = os.path.join(self.r.tmp, "engine", "py")
        code, out, err = self.r.map("engine", "install", "--yes", env={"MAP_ENGINE": engine, "PIP_NO_INDEX": "1"})
        self.assertFalse(os.path.exists(self.marker), "the checkout's pip.py ran")
        self.assertEqual(2, code, out + err)  # with no package index, the real pip fails: a setup problem

    def test_refresh_workers_never_import_the_checkouts_modules(self):
        out = self.r.ok("refresh")
        self.assertFalse(os.path.exists(self.marker), "a module from the checkout ran in a refresh worker")
        self.assertIn("parsed", out)


def import_sites(out):
    """{(path, line, imported)} for every `path:line  imported  [...]` line."""
    found = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and ":" in parts[0] and parts[0].rsplit(":", 1)[1].isdigit() and "[" in line:
            path, n = parts[0].rsplit(":", 1)
            found.add((path, int(n), parts[1]))
    return found


def walked(out):
    return {line.split()[0] for line in out.splitlines() if "[depth" in line}


def mermaid_edges(out):
    """{(label, label)} drawn in the first Mermaid block of out."""
    block = out.split("```mermaid", 1)[1].split("```", 1)[0]
    labels = dict(re.findall(r'^\s*(n\d+)\["([^"]*)"\]', block, re.M))
    return {(labels[a], labels[b]) for a, b in re.findall(r"^\s*(n\d+) -->(?:\|\d+\|)? (n\d+)", block, re.M)}


class ModuleTests(EngineRequired):
    """Import edges on fixtures/modules. Its TypeScript edges match tsc 6.0.3 run with each file's nearest
    tsconfig.json; its Python edges follow Python's import rules for the modules an import names."""

    def setUp(self):
        self.r = Repo("modules")
        # A config outside the checkout must never be read, even through a link inside it. Read, this one would
        # resolve web/packages/far/y.ts's alias.
        with open(os.path.join(self.r.tmp, "outside.json"), "w") as f:
            f.write('{"compilerOptions": {"paths": {"@/*": ["../../src/*"]}}}')
        os.symlink(os.path.join(self.r.tmp, "outside.json"), os.path.join(self.r.path, "web/packages/far/base.json"))
        self.r.ok("refresh")

    def tearDown(self):
        self.r.cleanup()

    def test_typescript_edges_match_tsc(self):
        internal = {(p, n, t) for p, n, t in import_sites(self.r.ok("deps", "web"))}
        self.assertEqual({
            ("web/packages/sub/x.ts", 1, "web/src/lib/data.ts"),  # paths inherited through a relative extends
            ("web/src/app.ts", 1, "web/src/lib/index.ts"),  # an alias to a folder's index file
            ("web/src/app.ts", 3, "web/src/lazy.ts"),  # import()
            ("web/src/lazy.ts", 1, "web/src/lib/data.ts"),  # require()
            ("web/src/lib/data.ts", 1, "web/src/lib/info.json"),  # a JSON file
            ("web/src/lib/index.ts", 1, "web/src/lib/data.ts"),  # export * from
            ("web/src/side.ts", 1, "web/src/lazy.ts"),  # a side-effect import
            ("web/packages/far/y.ts", 1, "@/lib/data"),  # its extends links outside the checkout, so no paths
        }, internal)
        self.assertIn("web/packages/far/y.ts:1  @/lib/data  [external]", self.r.ok("deps", "web/packages/far/y.ts"))

    def test_python_edges_name_modules_not_parent_packages(self):
        out = self.r.ok("deps", "app.py")
        self.assertEqual({("app.py", 1, "pkg/sub/mod.py"), ("app.py", 2, "pkg/__init__.py"), ("app.py", 2, "pkg/util.py")},
                         import_sites(out))
        mod = import_sites(self.r.ok("deps", "pkg/sub/mod.py"))
        self.assertEqual({("pkg/sub/mod.py", 1, "pkg/__init__.py"), ("pkg/sub/mod.py", 1, "pkg/io.py"),
                          ("pkg/sub/mod.py", 2, "pkg/util.py")}, mod)
        # A standard library module is external even though tools/json.py shares its name.
        self.assertIn("pkg/util.py:1  json  [external]", self.r.ok("deps", "pkg/util.py"))

    def test_zig_edges_skip_strings_and_name_unmapped_modules(self):
        self.assertEqual({("src/core/b.zig", 1, "src/core/a.zig")}, import_sites(self.r.ok("deps", "src/core/b.zig")))
        out = self.r.ok("deps", "src/core/a.zig")
        self.assertIn("src/core/a.zig:4  helpers  [package no setup maps to a file]", out)
        self.assertIn("not followed: Zig module names", out)
        self.assertIn("helpers (1)", out)

    def test_rdeps_lists_direct_sites_and_marks_test_imports(self):
        out = self.r.ok("rdeps", "src/ui/view.zig")
        self.assertEqual({("src/core/c.zig", 4, "src/ui/view.zig"), ("src/main.zig", 2, "src/ui/view.zig")}, import_sites(out))
        self.assertIn("src/core/c.zig:4  src/ui/view.zig  [internal, in a test]", out)
        self.assertNotIn("src/core/c.zig", self.r.ok("rdeps", "src/ui/view.zig", "--no-tests"))

    def test_rdeps_all_walks_through_other_files_and_counts(self):
        out = self.r.ok("rdeps", "src/ui/style.zig", "--all")
        self.assertEqual({"src/ui/view.zig", "src/util/text.zig", "src/main.zig", "src/core/c.zig", "src/core/a.zig",
                          "src/core/b.zig"}, walked(out))
        self.assertIn("6 files (2 import it directly)", out)
        self.assertIn("src/core/b.zig  [depth 3, via src/core/a.zig]", out)

    def test_rdeps_from_keeps_the_walk_inside_a_folder(self):
        self.assertEqual({"src/util/text.zig"}, walked(self.r.ok("rdeps", "src/ui/style.zig", "--all", "--from", "src/util")))
        self.assertEqual({"src/core/c.zig", "src/core/a.zig", "src/core/b.zig"},
                         walked(self.r.ok("rdeps", "src/util/text.zig", "--all", "--from", "src/core/")))

    def test_rdeps_of_a_folder_leaves_out_imports_inside_it(self):
        sites = import_sites(self.r.ok("rdeps", "src/ui/"))
        self.assertEqual({"src/core/c.zig", "src/main.zig", "src/util/text.zig"}, {p for p, _, _ in sites})

    def test_cycles_find_the_group_and_the_imports_that_close_it(self):
        out = self.r.ok("cycles", "src")
        self.assertIn("cycle group of 2 files:\n  src/core/a.zig\n  src/core/b.zig\n", out)
        self.assertIn("src/core/b.zig:1 -> src/core/a.zig", out)
        self.assertIn("1 cycle group among the files under src", out)
        self.assertIn("0 cycle groups among the files directly in src", self.r.ok("cycles", "src", "--flat"))

    def test_a_folder_named_with_a_leading_dot_keeps_its_dot(self):
        expected = {(".tools/run.py", 1, "pkg/util.py")}
        self.assertEqual(expected, import_sites(self.r.ok("deps", ".tools/run.py")))
        self.assertEqual(expected, import_sites(self.r.ok("deps", "./.tools/run.py")))

    def test_modules_refuses_a_depth_below_one(self):
        code, out, _ = self.r.map("modules", "src", "--depth", "0")
        self.assertEqual(1, code)
        self.assertIn("1 or more", out)

    def test_modules_counts_imports_between_folders(self):
        lines = {l for l in self.r.ok("modules", "src").splitlines() if " -> " in l}
        self.assertEqual({"src -> src/core  [1 import]", "src -> src/ui  [1 import]", "src/core -> src/ui  [1 import]",
                          "src/core -> src/util  [2 imports]", "src/ui -> src/core  [1 import]",
                          "src/util -> src/ui  [1 import]"}, lines)
        self.assertNotIn("src/core -> src/ui", self.r.ok("modules", "src", "--no-tests"))


class RuleTests(EngineRequired):
    """`map check` on fixtures/modules, with rules in a setup under the test's own MAP_HOME."""

    def setUp(self):
        self.r = Repo("modules")
        self.r.ok("refresh")

    def tearDown(self):
        self.r.cleanup()

    def setup(self, rules):
        folder = os.path.join(self.r.home, "custom-to-test")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "config.toml"), "w") as f:
            f.write('[repo]\nid = "local/repo"\n\n' + rules)

    def test_forbidden_lists_direct_and_indirect_chains(self):
        self.setup('[[forbidden]]\nname = "core never imports ui"\nfrom = ["src/core/"]\nto = ["src/ui/"]\n\n'
                   '[[forbidden]]\nname = "util never imports core"\nfrom = ["src/util"]\nto = ["src/core"]\n')
        code, out, _ = self.r.map("check")
        self.assertEqual(1, code, out)
        self.assertIn("FAIL core never imports ui: 3 imports break it", out)
        self.assertIn("src/core/c.zig:4 -> src/ui/view.zig  [direct]", out)
        self.assertIn("src/core/a.zig:3 -> src/util/text.zig:1 -> src/ui/style.zig  [through 1 file]", out)
        self.assertIn("src/core/b.zig:1 -> src/core/a.zig:3 -> src/util/text.zig:1 -> src/ui/style.zig", out)
        self.assertIn("PASS util never imports core", out)

    def test_indirect_false_counts_only_direct_imports(self):
        self.setup('[[forbidden]]\nname = "r"\nfrom = ["src/core/"]\nto = ["src/ui/"]\nindirect = false\n')
        out = self.r.map("check")[1]
        self.assertIn("FAIL r: 1 import breaks it", out)

    def test_layers_forbid_imports_upward_only(self):
        self.setup('[[layers]]\nname = "layers"\nlayers = ["src/ui/", "src/core/", "src/util/"]\n')
        out = self.r.map("check")[1]
        self.assertIn("src/util/text.zig:1 -> src/ui/style.zig  [direct]", out)
        self.assertNotIn("src/ui/view.zig:1", out)  # ui above core may import it

    def test_independence_forbids_both_directions(self):
        self.setup('[[independence]]\nname = "apart"\nmodules = ["src/ui/", "src/core/"]\nindirect = false\n')
        out = self.r.map("check")[1]
        self.assertIn("src/ui/view.zig:1 -> src/core/a.zig  [direct]", out)
        self.assertIn("src/core/c.zig:4 -> src/ui/view.zig  [direct]", out)

    def test_ignore_drops_one_import_and_a_stale_ignore_is_noted(self):
        self.setup('[[forbidden]]\nname = "r"\nfrom = ["src/core/c.zig"]\nto = ["src/ui/"]\n'
                   'ignore = ["src/core/c.zig -> src/ui/view.zig", "src/core/a.zig -> src/ui/view.zig"]\n')
        out = self.r.map("check")[1]
        self.assertNotIn("[direct]", out)
        self.assertIn("src/core/c.zig:1 -> src/util/text.zig:1 -> src/ui/style.zig", out)  # still reaches ui
        self.assertIn("NOTE: ignore 'src/core/a.zig -> src/ui/view.zig' matches no import", out)

    def test_a_misspelled_key_or_folder_is_refused(self):
        self.setup('[[forbidden]]\nname = "r"\nform = ["src/core/"]\nto = ["src/ui/"]\n')
        code, out, _ = self.r.map("check")
        self.assertEqual(2, code)
        self.assertIn("unknown keys: form", out)
        self.setup('[[forbidden]]\nname = "r"\nfrom = ["src/core/"]\nto = ["src/uii/"]\n')
        code, out, _ = self.r.map("check")
        self.assertEqual(2, code)
        self.assertIn("names src/uii/, but nothing in the map is under it", out)

    def test_no_rules_says_where_to_write_them(self):
        code, out, _ = self.r.map("check")
        self.assertEqual(2, code)
        self.assertIn('no map setup matches this checkout (local/repo)', out)
        self.assertIn("[[forbidden]]", out)


class DiagramTests(EngineRequired):
    def setUp(self):
        self.r = Repo("zig")
        self.r.ok("refresh")

    def tearDown(self):
        self.r.cleanup()

    def test_callers_diagram_draws_each_caller(self):
        edges = mermaid_edges(self.r.ok("callers", "Box.bump", "--mermaid"))
        self.assertEqual({("Box.grow (box.zig:6)", "Box.bump (box.zig:11)")}, edges)

    def test_impact_diagram_draws_the_chain(self):
        edges = mermaid_edges(self.r.ok("impact", "Box.bump", "--mermaid"))
        self.assertIn(("Box.grow (box.zig:6)", "Box.bump (box.zig:11)"), edges)
        self.assertTrue(any(a.startswith("main ") for a, _ in edges), edges)

    def test_file_diagram_draws_calls_inside_the_file(self):
        self.assertIn(("Box.grow", "Box.bump"), mermaid_edges(self.r.ok("file", "src/box.zig", "--mermaid")))

    def test_modules_diagram_draws_every_folder_edge(self):
        m = Repo("modules")
        try:
            m.ok("refresh")
            edges = mermaid_edges(m.ok("modules", "src", "--mermaid"))
            self.assertEqual({("src", "src/core"), ("src", "src/ui"), ("src/core", "src/ui"), ("src/core", "src/util"),
                              ("src/ui", "src/core"), ("src/util", "src/ui")}, edges)
        finally:
            m.cleanup()


class MermaidLimitTests(unittest.TestCase):
    """Mermaid draws at most 500 edges and 50,000 characters; past either it refuses, so map folds or drops."""

    def setUp(self):
        sys.path.insert(0, os.path.join(MACHINE, "lib"))
        from mapping import modules
        self.m = modules

    def test_a_diagram_that_fits_is_drawn_whole(self):
        text, note = self.m.mermaid([("files", {("a", "b"): 2}), ("folders", {})])
        self.assertIsNone(note)
        self.assertIn('-->|2|', text)

    def test_too_many_edges_folds_to_the_next_level(self):
        fine = {(f"f{i}", f"g{i}"): 1 for i in range(600)}
        text, note = self.m.mermaid([("files", fine), ("folders", {("x", "y"): 600})])
        self.assertIn("folded to folders", note)
        self.assertEqual(1, text.count("-->"))

    def test_when_nothing_fits_the_heaviest_edges_are_kept_and_the_rest_named(self):
        edges = {(f"f{i}", f"g{i}"): i for i in range(700)}
        text, note = self.m.mermaid([("files", edges)])
        self.assertLessEqual(text.count("-->"), self.m.MERMAID_EDGES)
        self.assertIn("dropped 200 of 700", note)
        self.assertIn("f699", text)  # the heaviest stays

    def test_long_labels_are_held_to_the_text_limit(self):
        edges = {("a" * 150 + str(i), "b" * 150 + str(i)): 1 for i in range(400)}
        text, note = self.m.mermaid([("files", edges)])
        self.assertLessEqual(len(text), self.m.MERMAID_TEXT)
        self.assertIn("dropped", note)


A_ZIG_AFTER = """const std = @import("std");
const extra = 1;
const extra2 = 2;

/// Adds two numbers, documented again.
pub fn add(a: i32, b: i32) i32 {
    return a + b;
}

const Box = struct {
    n: i32,

    pub fn grow(self: *Box) void {
        self.n += 1;
        self.n += 1;
    }
};

test "adds" {
    const Fake = struct {
        fn observe() i32 {
            return 1;
        }
    };
    try std.testing.expect(add(1, Fake.observe()) == 2);
}

pub fn fresh() void {}
"""


class DiffTests(EngineRequired):
    def setUp(self):
        self.r = Repo("diff")

    def tearDown(self):
        self.r.cleanup()

    def commit(self, message="change"):
        git(self.r.path, "add", "-A")
        git(self.r.path, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", message)

    def change_everything(self):
        self.r.write("src/a.zig", A_ZIG_AFTER)
        self.r.write("pkg/app.py", "def total(xs):\n    return sum(xs)\n\n\ndef unused():\n    return first\n")
        self.r.write("tests/test_app.py", open(os.path.join(self.r.path, "tests/test_app.py")).read()
                     + "\n\ndef test_more():\n    assert total([]) == 0\n")
        self.r.write("web/view.test.ts", "// Helpers for the view tests.\nexport function helper(): number {\n  return 2\n}\n")
        self.r.write("README.md", "# notes, edited\n")

    def test_a_commit_range_lists_what_it_added_changed_and_removed(self):
        self.change_everything()
        self.commit()
        out = self.r.ok("diff", "HEAD~1", "HEAD")
        self.assertEqual({"src/a.zig:13": "changed",  # a line inserted inside the body
                          "src/a.zig:28": "added",
                          "src/a.zig:8": "removed, line 8 before the change",  # its line before, not after
                          "pkg/app.py:5": "changed",  # a line deleted inside the body
                          "tests/test_app.py:8": "added, test",
                          "web/view.test.ts:2": "changed, test"}, site_lines(out), out)
        self.assertIn("src/a.zig:13  Box.grow  [changed]", out)
        self.assertIn("6 functions and tests: 2 added, 3 changed, 1 removed", out)
        self.assertIn("NOTE: 1 changed files are in languages map doesn't read: README.md", out)

    def test_a_working_tree_change_counts_untracked_files_and_never_reads_a_symlink(self):
        self.r.write("src/a.zig", open(os.path.join(self.r.path, "src/a.zig")).read().replace("return a + b;", "return b + a;"))
        self.r.write("src/b.zig", "pub fn bee() void {}\n")
        os.symlink("/etc/hosts", os.path.join(self.r.path, "src", "link.zig"))
        out = self.r.ok("diff")
        self.assertEqual({"src/a.zig:4": "changed", "src/b.zig:1": "added"}, site_lines(out), out)
        self.assertIn("HEAD to the working tree", out)
        self.assertIn("NOTE: src/link.zig: not a regular file in the working tree, so map didn't read it", out)

    def test_a_folder_replaced_by_a_link_outside_is_never_read(self):
        outside = os.path.join(self.r.tmp, "outside", "sub")
        os.makedirs(outside)
        with open(os.path.join(outside, "x.zig"), "w") as f:
            f.write("pub fn privateName() void {}\n")
        os.makedirs(os.path.join(self.r.path, "src", "sub"))
        self.r.write("src/sub/x.zig", "pub fn shown() void {}\n")
        self.commit()
        shutil.rmtree(os.path.join(self.r.path, "src", "sub"))
        os.symlink(outside, os.path.join(self.r.path, "src", "sub"))
        out = self.r.ok("diff")
        self.assertNotIn("privateName", out)
        self.assertIn("NOTE: src/sub/x.zig: not a regular file in the working tree, so map didn't read it", out)

    def test_three_dots_start_from_the_merge_base(self):
        git(self.r.path, "branch", "-q", "side")
        self.r.write("src/a.zig", A_ZIG_AFTER)
        self.commit("main moves on")
        git(self.r.path, "checkout", "-q", "side")
        self.r.write("pkg/app.py", "def total(xs):\n    return sum(xs) + 0\n\n\ndef unused():\n    first = 0\n    return first\n")
        self.commit("side")
        git(self.r.path, "checkout", "-q", "-")
        out = self.r.ok("diff", "HEAD...side")
        self.assertEqual({"pkg/app.py:1": "changed"}, site_lines(out), out)
        self.assertIn("src/a.zig:8", self.r.ok("diff", "HEAD..side"))  # two dots compare the commits themselves

    def test_a_moved_function_is_removed_from_one_file_and_added_to_the_other(self):
        self.r.write("pkg/app.py", "def unused():\n    first = 0\n    return first\n")
        self.r.write("pkg/util.py", "def total(xs):\n    return sum(xs)\n")
        os.remove(os.path.join(self.r.path, "web", "view.test.ts"))
        self.commit()
        found = site_lines(self.r.ok("diff", "HEAD~1..HEAD"))
        self.assertEqual("removed, line 1 before the change", found["pkg/app.py:1"])
        self.assertEqual("added", found["pkg/util.py:1"])
        self.assertEqual("removed, test, line 2 before the change", found["web/view.test.ts:2"])  # a deleted file

    def test_a_revision_that_isnt_a_commit_is_refused(self):
        code, out, _ = self.r.map("diff", "no-such-branch")
        self.assertEqual(1, code, out)
        self.assertIn("'no-such-branch' isn't a commit here", out)
        code, out, _ = self.r.map("diff", "HEAD", "HEAD", "HEAD")
        self.assertEqual(1, code, out)


def zig_017():
    """Whether a zig that reads its build configuration (0.17 or newer) is on PATH."""
    zig = shutil.which("zig")
    if not zig:
        return False
    v = subprocess.run([zig, "version"], capture_output=True, text=True).stdout.strip()
    try:
        major, minor = (int(x) for x in v.split(".")[:2])
    except ValueError:
        return False
    return (major, minor) >= (0, 17)


@unittest.skipUnless(zig_017(), "needs zig 0.17 or newer on PATH")
class ZigBuildTests(EngineRequired):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.mkdtemp(prefix="map-zigbuild-home-")  # one home, so the reader is compiled once

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.home, ignore_errors=True)

    def setUp(self):
        self.r = Repo("zigbuild")
        self.env = {"MAP_HOME": self.home}
        code, out, _ = self.r.map("build", "approve", "--yes", env=self.env)
        self.assertEqual(0, code, out)

    def tearDown(self):
        self.r.cleanup()

    def build(self, *args):
        code, out, err = self.r.map("build", *args, env=self.env)
        return code, out + err

    def test_it_waits_for_the_persons_approval_before_running_build_zig(self):
        fresh = os.path.join(self.r.tmp, "fresh-home")
        code, out, _ = self.r.map("build", env={"MAP_HOME": fresh})
        self.assertEqual(3, code, out)
        self.assertIn("zig build --print-configuration-path", out)
        self.assertFalse(any("zig-cache" in d for d, _, _ in os.walk(fresh)))  # build.zig never ran
        code, out, _ = self.r.map("build", "approve", env={"MAP_HOME": fresh})
        self.assertEqual(3, code, out)  # approving needs --yes
        self.assertEqual(3, self.r.map("build", env={"MAP_HOME": fresh})[0])
        # Approving needs no checkout: it's the person's choice, kept in the map home.
        outside = tempfile.mkdtemp(prefix="map-not-a-checkout-")
        self.addCleanup(shutil.rmtree, outside, True)
        p = subprocess.run([sys.executable, BIN, "build", "approve", "--yes"], cwd=outside, capture_output=True, text=True,
                           env=dict(os.environ, MAP_HOME=fresh, MAP_ENGINE=ENGINE))
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)

    def test_steps_list_their_compilations_and_each_module_name(self):
        code, out = self.build()
        self.assertEqual(0, code, out)
        self.assertIn("install: Copy build artifacts to prefix path\n  exe app (root src/main.zig)\n"
                      "    shapes: src/shapes/root.zig\n      build_options: generated by the build\n", out)
        self.assertIn("uninstall: Remove build artifacts from prefix path\n  no compilations", out)
        self.assertIn("run: Run the app\n  exe app (root src/main.zig): its modules are under install", out)
        self.assertIn("tool: Build the tool\n  exe tool (root src/tool.zig)\n    geometry: src/shapes/root.zig", out)

    def test_has_names_every_step_that_gets_the_module_and_how(self):
        code, out = self.build("--has", "src/shapes/root.zig")
        self.assertEqual(0, code, out)
        self.assertIn("install: exe app (root src/main.zig) as shapes", out)
        self.assertIn("run: exe app (root src/main.zig) as shapes", out)
        self.assertIn("test: test test (root src/shapes/root.zig) as its root module", out)
        self.assertIn("tool: exe tool (root src/tool.zig) as geometry", out)
        self.assertNotIn("plain:", out)
        self.assertIn("4 of 6 top-level steps; the other 2 don't", out)
        code, out = self.build("--has", "src/nothing.zig")
        self.assertEqual(1, code, out)
        self.assertIn("no module in this build has src/nothing.zig as its root file", out)

    def test_one_step_and_an_unknown_step(self):
        code, out = self.build("--step", "plain")
        self.assertEqual(0, code, out)
        self.assertIn("plain: Build the plain program\n  exe plain (root src/plain.zig)", out)
        self.assertNotIn("install:", out)
        code, out = self.build("--step", "nope")
        self.assertEqual(1, code, out)
        self.assertIn("there is no top-level step 'nope'", out)

    def test_the_checkout_stays_clean(self):
        self.assertEqual(0, self.build()[0])
        status = subprocess.run(["git", "status", "--short", "--ignored"], cwd=self.r.path, capture_output=True,
                                text=True).stdout
        self.assertEqual("", status)  # nothing written into the checkout, not even an ignored cache

    def test_no_build_zig_and_a_broken_build_zig_are_refused(self):
        # A build.zig written for another Zig: the error line comes first, then excerpts and a reference trace.
        self.r.write("build.zig", 'const std = @import("std");\n\npub fn build(b: *std.Build) void {\n'
                                  "    const optimize = b.standardOptimizeOption(.{});\n"
                                  "    if (optimize == .NoSuchMode) {}\n}\n")
        code, out = self.build()
        self.assertEqual(1, code, out)
        self.assertIn("couldn't configure this checkout's build with zig", out)
        self.assertIn("build.zig:5:22: error: no field named 'NoSuchMode'", out)
        self.assertNotIn("referenced by", out)
        os.remove(os.path.join(self.r.path, "build.zig"))
        code, out = self.build()
        self.assertEqual(1, code, out)
        self.assertIn("there is no build.zig at the checkout's root", out)

    def mapped(self, *args, home=None):
        code, out, err = self.r.map(*args, env={"MAP_HOME": home or self.home})
        return code, out + err

    def test_refresh_follows_module_names_once_build_zig_is_approved(self):
        self.assertEqual(0, self.mapped("refresh")[0])
        code, out = self.mapped("rdeps", "src/shapes/root.zig")
        self.assertEqual(0, code, out)
        self.assertIn("src/main.zig:1  src/shapes/root.zig  [internal]", out)
        self.assertIn("src/tool.zig:1  src/shapes/root.zig  [internal]", out)  # imported as "geometry"
        found = site_lines(self.mapped("callers", "src/shapes/root.zig:3")[1])
        self.assertEqual({"src/main.zig:4": "resolved", "src/tool.zig:4": "resolved", "src/shapes/root.zig:8": "resolved"}, found)
        code, out = self.mapped("deps", "src/shapes/root.zig")
        self.assertIn("build_options (1, generated by the build)", out)
        self.assertIn("zig build: read, 2 module names tied to files", self.mapped("status")[1])

    def test_refresh_without_approval_never_runs_build_zig_and_says_so(self):
        fresh = os.path.join(self.r.tmp, "fresh-home")
        code, out = self.mapped("refresh", home=fresh)
        self.assertEqual(0, code, out)
        self.assertFalse(any("zig-cache" in d for d, _, _ in os.walk(fresh)))  # build.zig never ran
        code, out = self.mapped("rdeps", "src/shapes/root.zig", home=fresh)
        self.assertIn("0 imports from 0 files", out)
        self.assertIn("NOTE: 3 Zig imports use module names map hasn't read from build.zig", out)
        self.assertIn("map build approve --yes", out)
        self.assertIn("zig build: not approved (", self.mapped("status", home=fresh)[1])  # asked for, not "failed"

    def test_a_name_that_stands_for_different_files_is_not_followed(self):
        build = open(os.path.join(self.r.path, "build.zig")).read()
        self.r.write("build.zig", build.replace(
            'tool.root_module.addImport("geometry", shapes);',
            'tool.root_module.addImport("shapes", b.createModule(.{ .root_source_file = b.path("src/plain.zig"), '
            '.target = target, .optimize = optimize }));'))
        self.r.write("src/tool.zig", 'const geometry = @import("shapes");\n\npub fn main() void {\n    _ = geometry.area(3);\n}\n')
        self.assertEqual(0, self.mapped("refresh")[0])
        code, out = self.mapped("rdeps", "src/shapes/root.zig")
        self.assertIn("0 imports from 0 files", out)
        self.assertIn("shapes (2, different modules in different compilations: src/plain.zig, src/shapes/root.zig)", out)

    def test_a_setups_module_mapping_wins_over_the_builds(self):
        folder = os.path.join(self.home, "custom-to-test")
        os.makedirs(folder)
        try:
            with open(os.path.join(folder, "config.toml"), "w") as f:
                f.write('[repo]\nid = "local/repo"\n\n[zig]\npackages = { geometry = "src/plain.zig" }\n')
            self.assertEqual(0, self.mapped("refresh")[0])
            self.assertIn("src/tool.zig:1  src/plain.zig  [internal]", self.mapped("rdeps", "src/plain.zig")[1])
            out = self.mapped("rdeps", "src/shapes/root.zig")[1]
            self.assertIn("src/main.zig:1", out)
            self.assertNotIn("src/tool.zig", out)
        finally:
            shutil.rmtree(folder)

    def test_a_build_that_wont_configure_leaves_refresh_working_and_says_why(self):
        self.r.write("build.zig", 'const std = @import("std");\n\npub fn build(b: *std.Build) void {\n'
                                  "    const optimize = b.standardOptimizeOption(.{});\n"
                                  "    if (optimize == .NoSuchMode) {}\n}\n")
        code, out = self.mapped("refresh")
        self.assertEqual(0, code, out)
        out = self.mapped("rdeps", "src/shapes/root.zig")[1]
        self.assertIn("NOTE: 3 Zig imports use module names map hasn't read from build.zig", out)
        self.assertIn("build.zig:5:22: error: no field named 'NoSuchMode'", out)


class NameTests(unittest.TestCase):
    # Languages map reads (Zig, Python, TypeScript) are its subject, not a tool chain, so they may appear.
    # Zig's build runner is also its subject (`map build` runs it), so naming it is allowed. A repo's own commands
    # for it (`zig build test`, a step, -D flags) belong in that repo's setup, never in the machine.
    FORBIDDEN = re.compile(r"vercel|pranit|rauch|custom-to-fx|aig test|zig build (?:test|run|install|fuzz|bench)\b"
                           r"|zig build [^`\n]*-D\w|\bfx\b|libfx|fazxes|notion", re.I)

    def test_the_ban_catches_a_repos_build_commands_and_allows_the_runner(self):
        for line in ("run `zig build test` before you commit", "zig build run -- --help", "zig build -Doptimize=ReleaseFast",
                     "`zig build install -Dtarget=x86_64-linux`", "zig build fuzz", "the fx binary"):
            self.assertTrue(self.FORBIDDEN.search(line), line)
        for line in ("each top-level `zig build` step", "runs `zig build --print-configuration-path`",
                     "Zig builds (default options: no -D flags)"):
            self.assertFalse(self.FORBIDDEN.search(line), line)

    def test_the_machine_names_no_repo_team_or_person(self):
        hits = []
        for root, dirs, files in os.walk(MACHINE):
            dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__")]
            for name in files:
                path = os.path.join(root, name)
                with open(path, encoding="utf-8", errors="replace") as handle:
                    for n, line in enumerate(handle, 1):
                        if self.FORBIDDEN.search(line):
                            hits.append(f"{os.path.relpath(path, MACHINE)}:{n}: {line.strip()[:80]}")
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
