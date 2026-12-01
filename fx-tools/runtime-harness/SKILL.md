---
name: runtime-harness
description: "Build and run a one-off live harness against vercel-labs/fx to show what really happens at runtime: the branches taken, callback order, state changes, timing, subprocesses, terminal output, saved state, or protocol traffic. Use when the user invokes $runtime-harness, or when `dogfood-loop` sends it a question that a fake gateway can answer. Investigation only: it never implements the fix or feature."
---

# Runtime harness

Produce runtime evidence for one fx task, then stop. Write a new harness for each task; reuse only the scripts for isolation, event merging, and checks. A handoff from `dogfood-loop` is permission to run: keep its target, questions, scenarios, oracles, and artifact root. For a bug, find the first runtime step that breaks its contract. For a feature, observe the closest working analog and the seam it would extend; never build the feature in the harness.

1. **Set up the run.** Read the checkout's `AGENTS.md` and `CONTRIBUTING.md`, resolve the exact commit, then run `python3 <skill-dir>/scripts/init_run.py --slug <slug> --kind <bug-or-feature> --repo <fx-repo> --target <commit-or-ref>`. It prints the run folder. Its `manifest.json` names the investigation, and its `worktree` is the only checkout you may change. Keep every artifact outside the fx repo.
2. **Write the question first** in `request.md`: the symptom or seam, the smallest real scenario, the expected contract, the questions that reading the code cannot answer, and the event that would answer each. Never build a harness to confirm a fix you already want.
3. **Run a baseline with no changes.** Run `zig build` in the worktree and drive `./zig-out/bin/fx`, never `fx` from `PATH`, with a fake gateway, an isolated `HOME`, a fixed terminal size, scripted input, and timeouts. Use what fx has first: `FX_TRACE_LOG` with narrow `FX_TRACE_SCOPES`, `FX_RECORD` with `fx replay`, `tests/e2e/tmux-helpers.ts`, `tests/e2e/ui-observer.ts`, and `tests/e2e/render-lab/`. Pick probes with `references/probe-catalog.md`.
4. **Write the harness** in the run folder's `harness.ts`. Emit one NDJSON event at each boundary that answers a question, with operation and parent IDs, because timestamps do not prove cause (`references/evidence-contract.md`). Register cleanup for every server, tmux session, child process, and temp file.
5. **Add a trace line only when fx's traces cannot see a boundary:** the smallest `debug_trace` line in the run worktree, never on stdout (`references/temporary-instrumentation.md`). It must not change a decision, state, output, or timing. Save the patch, run `zig fmt`, `zig build`, and `zig build test`, and rerun the baseline. If the result changes, report the observer effect.
6. **Merge the timeline:** `python3 <skill-dir>/scripts/merge_timeline.py --run-dir <run-dir> --fx-trace <run-dir>/artifacts/fx-trace.log`. Events from 2 sources with the same timestamp stay ambiguous unless an ID orders them.
7. **Compare with the contract:** the branch taken and why, the callback and state order, the earliest wrong state or the confirmed seam, what you saw versus what you infer, and the blind spots. The last visible symptom is not the cause when an earlier state is already wrong.
8. **Check and stop.** Fill `report.md` from its template, with exact commands, evidence paths, and cleanup status, then run `python3 <skill-dir>/scripts/validate_run.py --run-dir <run-dir>`. Return the report, and say that no fix was made.

Pair fx's own trace with what the OS, terminal, files, or protocol show. Heavy tracing changes what you measure. A tool that succeeds has not proven cleanup, saved state, or later input. A later fix starts from the target commit, never from the instrumented worktree.
