#!/usr/bin/env python3
"""Validate that an Fx runtime-harness run contains decision-grade evidence."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

from _runlib import HarnessDataError, SCHEMA_VERSION, read_json


REPORT_HEADINGS = (
    "# Fx Runtime Harness Report",
    "## Intent",
    "## Target And Scenario",
    "## Uninstrumented Baseline",
    "## Runtime Timeline",
    "## Callback And State Order",
    "## First Divergence Or Extension Boundary",
    "## Temporary Instrumentation",
    "## Evidence And Confidence",
    "## Limits And Blind Spots",
    "## Cleanup",
    "## Stop Point",
)
SHA256_PATTERN = re.compile(r"^[0-9a-fA-F]{64}(?:\s+.+)?$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate an Fx runtime-harness run.")
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument(
        "--stage",
        choices=("initialized", "evidence", "complete"),
        default="complete",
    )
    return parser.parse_args()


def require_file(path: Path, errors: list[str], nonempty: bool = True) -> None:
    if not path.is_file():
        errors.append(f"missing file: {path}")
    elif nonempty and path.stat().st_size == 0:
        errors.append(f"empty file: {path}")


def read_text_if_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


def main() -> int:
    args = parse_args()
    run_dir = args.run_dir.expanduser().resolve()
    errors: list[str] = []

    try:
        manifest = read_json(run_dir / "manifest.json")
    except HarnessDataError as error:
        print(f"validate_run: {error}", file=sys.stderr)
        return 1

    for field in (
        "schema_version",
        "run_id",
        "kind",
        "repo_root",
        "target_head",
        "worktree",
        "fx_binary",
    ):
        if field not in manifest:
            errors.append(f"manifest.json missing field: {field}")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"manifest.json schema_version must be {SCHEMA_VERSION}")
    if manifest.get("kind") not in ("bug", "feature"):
        errors.append("manifest.json kind must be bug or feature")

    for relative in ("harness.ts", "request.md", "report.md", "instrumentation/manifest.json"):
        require_file(run_dir / relative, errors)
    for relative in ("events", "artifacts", "instrumentation"):
        if not (run_dir / relative).is_dir():
            errors.append(f"missing directory: {run_dir / relative}")

    if args.stage in ("evidence", "complete"):
        for relative in ("timeline.jsonl", "timeline.tsv", "timeline-summary.json"):
            require_file(run_dir / relative, errors)
        try:
            summary = read_json(run_dir / "timeline-summary.json")
            if not isinstance(summary.get("event_count"), int) or summary["event_count"] < 1:
                errors.append("timeline-summary.json event_count must be positive")
        except HarnessDataError as error:
            errors.append(str(error))
        if not list((run_dir / "events").glob("*.ndjson")):
            errors.append("events/ contains no NDJSON event streams")

    if args.stage == "complete":
        for relative in (
            "artifacts/commands.txt",
            "artifacts/binary.sha256",
            "artifacts/baseline.txt",
            "artifacts/cleanup.txt",
        ):
            require_file(run_dir / relative, errors)

        request_text = read_text_if_file(run_dir / "request.md")
        report_text = read_text_if_file(run_dir / "report.md")
        harness_text = read_text_if_file(run_dir / "harness.ts")
        if (request_text is not None and "{{" in request_text) or (
            report_text is not None and "{{" in report_text
        ):
            errors.append("request.md or report.md still contains template placeholders")
        if harness_text is not None and "SCENARIO_IMPLEMENTATION_REQUIRED" in harness_text:
            errors.append("harness.ts still contains the unimplemented scenario marker")
        if report_text is not None:
            for heading in REPORT_HEADINGS:
                if heading not in report_text:
                    errors.append(f"report.md missing heading: {heading}")

        digest_text = read_text_if_file(run_dir / "artifacts" / "binary.sha256")
        if digest_text is not None and not SHA256_PATTERN.fullmatch(digest_text.strip()):
            errors.append("artifacts/binary.sha256 must contain a 64-character SHA-256 digest")
        commands_text = read_text_if_file(run_dir / "artifacts" / "commands.txt")
        if commands_text is not None:
            for line_number, line in enumerate(commands_text.splitlines(), 1):
                command = line.strip()
                if re.match(r"^(?:env\s+[^ ]+\s+)*fx(?:\s|$)", command):
                    errors.append(
                        f"artifacts/commands.txt:{line_number} invokes bare fx instead of ./zig-out/bin/fx"
                    )

        try:
            instrumentation = read_json(run_dir / "instrumentation" / "manifest.json")
            if instrumentation.get("schema_version") != SCHEMA_VERSION:
                errors.append(f"instrumentation manifest schema_version must be {SCHEMA_VERSION}")
            if instrumentation.get("applied") not in (True, False):
                errors.append("instrumentation manifest must set applied to true or false")
            if not isinstance(instrumentation.get("reason"), str) or not instrumentation["reason"].strip():
                errors.append("instrumentation manifest must explain why instrumentation was or was not used")
            if not isinstance(instrumentation.get("files"), list):
                errors.append("instrumentation manifest files must be an array")
            if not isinstance(instrumentation.get("symbols"), list):
                errors.append("instrumentation manifest symbols must be an array")
            if instrumentation.get("applied") is True:
                require_file(run_dir / "instrumentation" / "instrumentation.diff", errors)
                require_file(run_dir / "artifacts" / "instrumented.txt", errors)
                if instrumentation.get("observer_effect") not in (
                    "none-observed",
                    "possible",
                    "confirmed",
                ):
                    errors.append("instrumentation manifest has invalid observer_effect")
        except HarnessDataError as error:
            errors.append(str(error))

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"valid {args.stage} runtime-harness run: {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
