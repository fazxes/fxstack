#!/usr/bin/env python3
"""Initialize an isolated, task-specific Fx runtime-harness run."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from _runlib import SCHEMA_VERSION, write_json


SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


def git(repo: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *arguments],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


def render_asset(source: Path, destination: Path, replacements: dict[str, str]) -> None:
    text = source.read_text(encoding="utf-8")
    for key, value in replacements.items():
        text = text.replace("{{" + key + "}}", value)
    destination.write_text(text, encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a runtime-harness evidence directory and disposable worktree."
    )
    parser.add_argument("--slug", required=True, help="lowercase task slug")
    parser.add_argument("--kind", required=True, choices=("bug", "feature"))
    parser.add_argument("--repo", required=True, type=Path, help="Fx Git checkout")
    parser.add_argument("--target", default="HEAD", help="commit or ref to observe")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("/tmp/fx-runtime-harness"),
        help="parent for run artifacts and worktrees",
    )
    parser.add_argument(
        "--no-worktree",
        action="store_true",
        help="reuse --repo read-only; temporary instrumentation is then forbidden",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not SLUG_PATTERN.fullmatch(args.slug):
        raise SystemExit("--slug must match [a-z0-9][a-z0-9-]{0,62}")

    repo = args.repo.expanduser().resolve()
    top_level = Path(git(repo, "rev-parse", "--show-toplevel")).resolve()
    if top_level != repo:
        raise SystemExit(f"--repo must be the Git root: {top_level}")
    target_head = git(repo, "rev-parse", "--verify", f"{args.target}^{{commit}}")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{args.slug}-{timestamp}-{target_head[:8]}-{os.getpid()}"
    root = args.root.expanduser().resolve()
    run_dir = root / "runs" / run_id
    worktree = repo if args.no_worktree else root / "worktrees" / run_id
    if run_dir.exists() or (not args.no_worktree and worktree.exists()):
        raise SystemExit(f"run already exists: {run_id}")

    skill_root = Path(__file__).resolve().parent.parent
    assets = skill_root / "assets"
    run_dir.mkdir(parents=True)
    (run_dir / "events").mkdir()
    (run_dir / "artifacts").mkdir()
    (run_dir / "instrumentation").mkdir()

    worktree_created = False
    try:
        if not args.no_worktree:
            worktree.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "worktree",
                    "add",
                    "--detach",
                    str(worktree),
                    target_head,
                ],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            worktree_created = True

        replacements = {
            "RUN_ID": run_id,
            "KIND": args.kind,
            "TARGET_HEAD": target_head,
            "TARGET_REF": args.target,
            "WORKTREE": str(worktree),
        }
        render_asset(assets / "harness.ts", run_dir / "harness.ts", replacements)
        render_asset(assets / "request-template.md", run_dir / "request.md", replacements)
        render_asset(assets / "report-template.md", run_dir / "report.md", replacements)
        write_json(
            run_dir / "instrumentation" / "manifest.json",
            {
                "schema_version": SCHEMA_VERSION,
                "applied": None,
                "reason": "",
                "files": [],
                "symbols": [],
                "observer_effect": "not-assessed",
            },
        )
        write_json(
            run_dir / "manifest.json",
            {
                "schema_version": SCHEMA_VERSION,
                "run_id": run_id,
                "kind": args.kind,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "repo_root": str(repo),
                "target_ref": args.target,
                "target_head": target_head,
                "worktree": str(worktree),
                "disposable_worktree": not args.no_worktree,
                "fx_binary": str(worktree / "zig-out" / "bin" / "fx"),
            },
        )
    except Exception:
        if worktree_created:
            subprocess.run(
                ["git", "-C", str(repo), "worktree", "remove", "--force", str(worktree)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        shutil.rmtree(run_dir, ignore_errors=True)
        raise

    print(run_dir)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        message = error.stderr.strip() if error.stderr else str(error)
        print(f"init_run: {message}", file=sys.stderr)
        raise SystemExit(1) from error
