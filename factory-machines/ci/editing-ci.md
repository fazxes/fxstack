# Editing CI

Changes to workflows, the detector, or E2E files carry invariants that CI
itself checks. Keep them in the same PR.

| Change | Also update |
|---|---|
| New root E2E file | Classify it in `scripts/pgso/corpus.json` (training, verification-only, or exclusion) and give it a weight in `tests/e2e/ci-shard-weights.json` |
| E2E file branches on `process.platform` or `platform()` for darwin or linux | List it in `tests/e2e/macos-platform-tests.json` |
| Detector rule | Add a case to `scripts/tests/test_detect_macos_need.py`; keep the rule list in the detector header, `AGENTS.md`, and `CONTRIBUTING.md` in sync |
| libfx, MCP, transcript window, or ACP check path | Add a case to `scripts/tests/test_detect_ci_need.py`; keep the path lists in the `scripts/detect-ci-need.sh` header, `AGENTS.md`, `CONTRIBUTING.md`, and this skill's SKILL.md in sync. In its `case`, `*` also matches `/`, so put a folder pattern above any broader pattern that would take its files |
| New Linux job that needs Zig | Use `.github/actions/setup-zig`; save the cache only through `.github/actions/save-zig-cache`, which saves on main alone |
| New shell script used by CI | Add it to the Shellcheck list in `ci.yml` |
| New check that must block | Add it to the `Build & Test` or `macOS arm64` aggregator, or to branch protection, and to the required checks that ci lists |

Before pushing a CI change, run from the repository root:

```bash
python3 -m unittest scripts.tests.test_macos_signing scripts.tests.test_signed_macos scripts.tests.test_detect_macos_need scripts.tests.test_detect_ci_need scripts.tests.test_fuzz_nightly -q
python3 -m scripts.pgso.corpus --manifest scripts/pgso/corpus.json --list >/dev/null
(cd tests/e2e && bun test ci-shards.test.ts)   # on Linux x86_64
shellcheck scripts/detect-ci-need.sh scripts/detect-macos-need.sh scripts/smoke-binary.sh tests/e2e/ci-run-files.sh
actionlint -ignore 'started_at appears unused' -ignore SC2064 -ignore SC2129 -ignore SC2016
scripts/detect-macos-need.sh "$(git merge-base origin/main HEAD)" HEAD
scripts/detect-ci-need.sh "$(git merge-base origin/main HEAD)" HEAD
```

The actionlint ignores match notes that already exist on main. Main also
reports `property "zig" is not defined` for the `Save Zig cache` step of
`E2E (MCP conformance)`, which has no step with the `zig` id (October 2026);
that one is not yours.

GitHub expressions treat `0` as falsy, so `cond && 0 || 2` always yields `2`.
Put the falsy value last: `!cond && 2 || 0`. A dispatch that needs `origin/main`
must check out with `fetch-depth: 0`.

A change to `.github/workflows/macos.yml` runs the macOS checks and the native
addon check on its own PR. A change to `.github/workflows/ci.yml` or
`scripts/detect-ci-need.sh` runs the libfx, MCP, transcript window, and ACP model checks on its own PR. A change to the PGSO workflow runs PGSO.

`macos.yml` is the only workflow that starts on `labeled`, so `ci:macos` can
force its checks. A label run must not cancel the run in progress: the
`macOS arm64` aggregate runs with `if: always()` and fails when its inputs are
cancelled, which leaves a red check on the PR. Keep
`cancel-in-progress: ${{ github.event.action != 'labeled' }}`. Do not switch
the aggregate to `!cancelled()` instead: a skipped required check counts as
passing, so cancelling a run by hand would satisfy `macOS arm64` without
results.

Each model check is a step, not a job: `SDK (Bun + N-API/WASM)`,
`TLA+ MCP models and drivers`, `TLA+ transcript window model`, and
`TLA+ ACP models and drivers` need `ci-need` and gate their long steps on
`needs.ci-need.outputs.libfx`, `needs.ci-need.outputs.mcp`,
`needs.ci-need.outputs.transcript_window`, or `needs.ci-need.outputs.acp`, so
the jobs still pass when skipped. If the detector fails, the jobs are skipped and
`Build & Test` fails, so nothing passes without the detector having looked at
the change.
