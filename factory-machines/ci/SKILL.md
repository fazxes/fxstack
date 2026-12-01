---
name: ci
description: "Get CI green on a pull request's exact head commit: see what will run, read failures, rerun only known flakes, and fix the rest. Use after pushing, when a check fails, or before changing CI."
---

# CI

1. Before you push, see what CI will run: `scripts/detect-macos-need.sh "$(git merge-base origin/main HEAD)" HEAD`, and `scripts/detect-ci-need.sh` with the same arguments. The macOS detector cannot see behavior that differs without a platform branch. Add the `ci:macos` label when the change touches file paths, temp folders, file locks, the terminal, signals, processes, sockets, OS services, build flags, linking, or exported symbols.
2. A result counts only for the exact head commit: `gh pr view <pr> --json headRefOid,statusCheckRollup`. A label or a `gh workflow run <workflow>.yml --ref <branch>` posts a new result on the head, and the latest one wins, so start only what you will watch.
3. The required checks are `Build & Test`, `E2E (deterministic)`, `Shellcheck`, `Startup Latency`, and `macOS arm64`. Every one must pass on that commit. Watch them with `gh pr checks <pr> --watch`.
4. When one fails, read its log first: `gh run view <run-id> --log-failed`, or `gh api --allow-escape-sequences repos/vercel-labs/fx/actions/jobs/<job-id>/logs`, which prints nothing without that flag. `gh run list --commit` returns nothing here; use `gh api "repos/vercel-labs/fx/actions/runs?head_sha=<sha>"`. Find the first real error, not the last line.
5. Ask whether your change caused it: run the same test on `main`. When it fails there too, say so. Do not hide it.
6. A real failure: make the smallest fix, run the focused test, and push a new commit to the same pull request.
7. A known flake: rerun it once with `gh run rerun <run-id> --failed`, only when its log matches a signature in `known-flakes.md` in this folder. Name the run IDs in the report. A second identical failure is real. A test that passes only on a retry is a race, not a pass (`RULES.md` R7.4).
8. A new e2e file that checks `process.platform` must be listed in `tests/e2e/macos-platform-tests.json`. Before you change a workflow, a detector, or an e2e list, read `editing-ci.md` in this folder.
9. Never rerun until green, skip a check, or mark the pull request ready on a stale, partial, or failed run.
