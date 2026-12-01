# Fx Test Mechanisms

Select the lowest real boundary that can prove the changed claim. Tests are
necessary but not sufficient when the assembled runtime exposes the behavior.

| Surface | Preferred mechanism | Retained evidence |
|---|---|---|
| Zig logic | Inline `test "..."` blocks; `zig build test` | Command, output, changed test, mutation result |
| Formatting and compile | `zig fmt --check src/`; `zig build` | Full command and exit status |
| User-visible binary | `./zig-out/bin/fx` or an absolute path, never bare `fx` | Transcript, stderr, trace, exact binary path |
| CLI/ACP/browser/persistence | Bun suites from `tests/e2e` | Test name, command, logs, fixture state |
| TTY, signal, interrupt, resize | `tmux` E2E against the freshly built binary | Pane capture, trace, process status |
| Terminal replay | `FX_RECORD` and `fx replay` | Tape, replay command, frames or JSON |
| Intermediate data flow | `FX_TRACE_LOG=<path>` on the real binary, optionally narrowed with `FX_TRACE_SCOPES=<scope,...>` | Trace lines at each claim boundary, scope list, log path |
| Base differential | `scripts/run-base-differential.sh` in the isolated worktree | `summary.txt`, per-side command, stdout, stderr, exit status, binary hash |
| Rendering | Render Lab | Tape, trace, witness, first failing frame, HTML/report, `repro.sh` |
| Durable session state | `FX_E2E_SESSION_BOUNDARY`, ready signal | Boundary, temp HOME, pre/post state, restart result |
| Durable mutation failure | `FX_TEST_FAIL_ON_DURABLE_MUTATION` | Error, no-partial-write proof, subsequent operation |
| Gateway chat | `FX_TEST_GATEWAY_CHAT_URL` | Controlled server input, response, trace |
| Gateway models | `FX_TEST_GATEWAY_MODELS_URL` | Redirect/status/payload/fallback evidence |
| Startup-sensitive path | startup benchmark via `benchmarks/startup.sh` | Tool version, samples, measured budget |
| Portability/release | current CI-equivalent cross-target compile | Target matrix and outputs |
| Hostile dynamic runs | workspace pipeline-harness: `bun pipeline-harness/run.ts run --worktree <isolated-worktree> --suite <area>` | Harness run dir: `manifest.json` (commit, binary and source hashes), `summary.md`, `results.json`, per-case artifacts |
| Real-gateway adverse network | `retry-sim` scripted scenario on a human-started lane | Scenario result, proxy and fault log, pane capture or tape |

## Rules

- Zig unit tests live inline in the source files they cover.
- Run E2E commands from `tests/e2e`.
- Build first, then exercise the changed behavior through
  `./zig-out/bin/fx`; never let an older PATH-installed binary stand in.
- Prefer existing deterministic `FX_E2E_*` hooks over arbitrary process kills
  or production hooks.
- Use temp `HOME`, workspace, ports, and run-owned worktrees.
- Preserve traces, tapes, render artifacts, benchmark output, random seeds,
  environment deltas, timeout, exit status, and exact commands.
- A mock must name the unavailable real dependency and cannot prove integration.
- Missing credentials, platform, network permission, or hardware is `NOT_RUN`,
  never a pass.
- Relevant startup changes require the startup benchmark; unrelated changes do
  not.
- Cross-target compile is selected for portability, shared contracts, release,
  or high-blast-radius risk.

## Workspace Tooling

- When `~/Developer/Fx/pipeline-harness` is present, prefer it over
  hand-rolled drivers. What is always reused is the engine: runner, isolation,
  target adapter, fault helpers, and evidence staging. A PR whose surface has
  no existing suite needs a new focused `cases/<area>/` file per its
  `AGENTS.md`; existing suites are rerun only as regression controls when the
  PR touches an already-covered area, never force-fit onto new claims. Its
  runner rejects the canonical `fx/` checkout; point `--worktree` at the
  gauntlet's isolated worktree so the pinned head is what gets built and
  tested.
- Record the harness run directory and its `manifest.json` path in the
  gauntlet report under Experiments And Artifacts. Harness failure
  classification (product, harness, environment, unresolved oracle) is input
  to the finding gate, never a final finding status.
- `retry-sim` covers real-Gateway adverse-network behavior that loopback
  fakes cannot prove. Its lanes must be started by the human in their own
  terminal — agent-spawned lanes are reaped on this machine. If no lane is
  running, record `NOT_RUN` for the real-network claim and emit a
  ready-to-paste `sim start fx` handoff; do not block the run, and do not
  present loopback evidence as real-network evidence.
