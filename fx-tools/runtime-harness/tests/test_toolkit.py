from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"


class ToolkitTest(unittest.TestCase):
    def run_script(self, name: str, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPTS / name), *args],
            check=check,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def make_repo(self, root: Path) -> Path:
        repo = root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "marker.txt").write_text("baseline\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "marker.txt"], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "user.name=Runtime Harness Test",
                "-c",
                "user.email=runtime-harness@example.invalid",
                "commit",
                "-q",
                "-m",
                "baseline",
            ],
            check=True,
        )
        return repo

    def test_init_creates_disposable_worktree_and_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = self.make_repo(root)
            result = self.run_script(
                "init_run.py",
                "--slug",
                "agent-loop-order",
                "--kind",
                "bug",
                "--repo",
                str(repo),
                "--root",
                str(root / "runs-root"),
            )
            run_dir = Path(result.stdout.strip())
            manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(Path(manifest["worktree"]).is_dir())
            self.assertTrue(manifest["disposable_worktree"])
            self.assertTrue((run_dir / "harness.ts").is_file())
            self.assertTrue((run_dir / "instrumentation" / "manifest.json").is_file())

    def test_merge_orders_standard_events_and_fx_trace(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp)
            events_dir = run_dir / "events"
            events_dir.mkdir()
            (events_dir / "harness.ndjson").write_text(
                "\n".join(
                    [
                        json.dumps(
                            {
                                "schema_version": 1,
                                "ts_unix_ns": "2000000000",
                                "source": "harness",
                                "seq": 1,
                                "event": "submitted",
                                "data": {},
                            }
                        ),
                        json.dumps(
                            {
                                "schema_version": 1,
                                "ts_unix_ns": "4000000000",
                                "source": "harness",
                                "seq": 2,
                                "event": "visible",
                                "data": {},
                            }
                        ),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            trace = run_dir / "fx-trace.log"
            trace.write_text("3000 [agent] event=tool_call id=call-1\n", encoding="utf-8")
            self.run_script(
                "merge_timeline.py",
                "--run-dir",
                str(run_dir),
                "--fx-trace",
                str(trace),
            )
            timeline = [
                json.loads(line)
                for line in (run_dir / "timeline.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(["submitted", "tool_call", "visible"], [item["event"] for item in timeline])
            self.assertEqual([1, 2, 3], [item["rank"] for item in timeline])

    def test_merge_marks_cross_source_timestamp_ties_ambiguous(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            run_dir = Path(temp)
            events_dir = run_dir / "events"
            events_dir.mkdir()
            records = [
                {
                    "schema_version": 1,
                    "ts_unix_ns": "2000000000",
                    "source": source,
                    "seq": 1,
                    "event": "observed",
                    "data": {},
                }
                for source in ("gateway", "worker")
            ]
            (events_dir / "ties.ndjson").write_text(
                "".join(json.dumps(record) + "\n" for record in records),
                encoding="utf-8",
            )
            result = self.run_script("merge_timeline.py", "--run-dir", str(run_dir))
            timeline = [
                json.loads(line)
                for line in (run_dir / "timeline.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertTrue(all(item["cross_source_timestamp_tie"] for item in timeline))
            self.assertIn("cross-source timestamp ties", result.stderr)

    def test_complete_validation_rejects_unimplemented_scaffold(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = self.make_repo(root)
            result = self.run_script(
                "init_run.py",
                "--slug",
                "render-order",
                "--kind",
                "feature",
                "--repo",
                str(repo),
                "--root",
                str(root / "runs-root"),
                "--no-worktree",
            )
            run_dir = Path(result.stdout.strip())
            validation = self.run_script(
                "validate_run.py",
                "--run-dir",
                str(run_dir),
                check=False,
            )
            self.assertNotEqual(0, validation.returncode)
            self.assertIn("unimplemented scenario marker", validation.stderr)

    @unittest.skipUnless(shutil.which("bun"), "Bun is required to execute the generated harness")
    def test_generated_harness_fails_when_cleanup_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = self.make_repo(root)
            result = self.run_script(
                "init_run.py",
                "--slug",
                "cleanup-contract",
                "--kind",
                "bug",
                "--repo",
                str(repo),
                "--root",
                str(root / "runs-root"),
                "--no-worktree",
            )
            run_dir = Path(result.stdout.strip())
            harness_path = run_dir / "harness.ts"
            harness_path.write_text(
                harness_path.read_text(encoding="utf-8").replace(
                    'record("harness", "scenario_not_implemented", {\n'
                    '    phase: "setup",\n'
                    '    data: { marker: "SCENARIO_IMPLEMENTATION_REQUIRED" },\n'
                    '  });\n'
                    '  throw new Error("SCENARIO_IMPLEMENTATION_REQUIRED: replace runScenario with the task-specific driver");',
                    'registerCleanup("failing fixture", () => { throw new Error("cleanup fixture failed"); });',
                ),
                encoding="utf-8",
            )
            execution = subprocess.run(
                ["bun", str(harness_path)],
                env={
                    **dict(os.environ),
                    "FX_RUNTIME_RUN_DIR": str(run_dir),
                    "FX_RUNTIME_WORKTREE": str(repo),
                },
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertNotEqual(0, execution.returncode)
            events = [
                json.loads(line)
                for line in (run_dir / "events" / "harness.ndjson").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(
                ["run_start", "cleanup_start", "cleanup_error", "run_cleanup_failed"],
                [event["event"] for event in events],
            )

    def test_complete_feature_run_validates_with_runtime_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = self.make_repo(root)
            result = self.run_script(
                "init_run.py",
                "--slug",
                "agent-feature-seam",
                "--kind",
                "feature",
                "--repo",
                str(repo),
                "--root",
                str(root / "runs-root"),
                "--no-worktree",
            )
            run_dir = Path(result.stdout.strip())

            harness_path = run_dir / "harness.ts"
            harness_path.write_text(
                harness_path.read_text(encoding="utf-8").replace(
                    'record("harness", "scenario_not_implemented", {\n'
                    '    phase: "setup",\n'
                    '    data: { marker: "SCENARIO_IMPLEMENTATION_REQUIRED" },\n'
                    '  });\n'
                    '  throw new Error("SCENARIO_IMPLEMENTATION_REQUIRED: replace runScenario with the task-specific driver");',
                    'record("harness", "feature_boundary_observed", { phase: "observe" });',
                ),
                encoding="utf-8",
            )
            request_path = run_dir / "request.md"
            request_path.write_text(
                request_path.read_text(encoding="utf-8")
                .replace("{{DESCRIBE_THE_BUG_OR_FEATURE}}", "Observe the current agent-loop extension seam.")
                .replace("{{EXACT_INPUT_ACTIONS_AND_ENVIRONMENT}}", "Submit one deterministic fake-Gateway turn.")
                .replace("{{EXPECTED_USER_VISIBLE_AND_INTERNAL_CONTRACT}}", "The turn finalizes after the callback.")
                .replace("{{QUESTION_STATIC_SOURCE_CANNOT_ANSWER}}", "Which callback runs first?")
                .replace("{{EVENT_OR_STATE_THAT_ANSWERS_THE_QUESTION}}", "Correlated callback entry and exit events."),
                encoding="utf-8",
            )
            report_path = run_dir / "report.md"
            report_text = report_path.read_text(encoding="utf-8")
            for marker in set(part for part in report_text.split("{{")[1:] if "}}" in part):
                token = "{{" + marker.split("}}", 1)[0] + "}}"
                report_text = report_text.replace(token, "Observed deterministic fixture evidence.")
            report_path.write_text(report_text, encoding="utf-8")

            (run_dir / "events" / "harness.ndjson").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "ts_unix_ns": "2000000000",
                        "source": "harness",
                        "seq": 1,
                        "event": "feature_boundary_observed",
                        "operation_id": "turn-1",
                        "data": {},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            self.run_script("merge_timeline.py", "--run-dir", str(run_dir))
            for name, content in {
                "commands.txt": "zig build\n./zig-out/bin/fx\n",
                "binary.sha256": "0" * 64 + "  ./zig-out/bin/fx\n",
                "baseline.txt": "The existing extension seam was observed.\n",
                "cleanup.txt": "No child processes or tmux sessions remain.\n",
            }.items():
                (run_dir / "artifacts" / name).write_text(content, encoding="utf-8")
            instrumentation_path = run_dir / "instrumentation" / "manifest.json"
            instrumentation = json.loads(instrumentation_path.read_text(encoding="utf-8"))
            instrumentation.update(
                {
                    "applied": False,
                    "reason": "Existing traces exposed the required boundary.",
                    "observer_effect": "not-assessed",
                }
            )
            instrumentation_path.write_text(
                json.dumps(instrumentation, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )

            validation = self.run_script(
                "validate_run.py",
                "--run-dir",
                str(run_dir),
                check=False,
            )
            self.assertEqual(0, validation.returncode, validation.stderr)


if __name__ == "__main__":
    unittest.main()
