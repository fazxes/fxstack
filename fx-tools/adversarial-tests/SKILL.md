---
name: adversarial-tests
description: "Build, run, profile, and iterate adversarial tests for a vercel-labs/fx change from a behavior-map artifact. Use when asked to stress-test, load-test, thrash, profile, soak, find edge cases, reproduce real-session lag, or optionally fix failures after baseline evidence. Supports explicit tests-only and test-and-fix modes; never commits or pushes unless separately requested."
---

# Adversarial tests

Turn a behavior map into durable tests and hostile runtime evidence. Try to break the intended contract under real use, scale, repeated transitions, and overlapping actors; one green run proves nothing.

1. **Check the map.** Require a current map from `behavior-map`. With no map, run it first if the person asked for the whole pipeline; otherwise ask for its path. Its repo, head and base SHAs, and diff hash must still match the change, or it is `STALE` and must be rebuilt. Run `python3 <behavior-map-skill-dir>/scripts/validate_behavior_map.py <map-path>`, and never guess around an error.
2. **Read it by class.** Only `P#` rows set expected results. `V#` rows set workloads and measurements; a missing one makes the evidence incomplete, not the product wrong. `X#` rows are observe-only. A `BLOCKS_ORACLE` question bans assertions for its claims. Work through `E0`, `E1`, then `E2`. Read the code to find seams, never to make an oracle, and send missed surfaces back to the map.
3. **Pick the mode** before you edit: `tests-only`, the default, adds tests and test-only harnesses and changes no product code; `test-and-fix` is only for when the person asks for fixes. Neither allows a commit, a push, a PR, or changes to the active worktree.
4. **Prepare checkouts.** Read `AGENTS.md` and `CONTRIBUTING.md`. Use an isolated worktree at the PR head and a clean `main` worktree with the same toolchain, build mode, environment, terminal size, and fixtures. A feature test that cannot exist on `main` is `NOT_APPLICABLE`.
5. **Cover each unblocked `P#`** with normal, negative, boundary, error, cancel, and state-sequence cases, at the lowest real layer as `test` says, plus one e2e flow on `./zig-out/bin/fx` for each visible feature. Test unchanged consumers of a changed shared contract. Add each flag's battery only on a product surface that carries it:

   | Flag | Evidence |
   |---|---|
   | `scale-performance` | size sweep, latency and throughput, CPU profile, head against `main` |
   | `memory-lifecycle` | soak, memory and handle slope, peak and settled memory, cleanup proof |
   | `concurrency-race` | overlapping actors, fast alternation, cancel races, repeated seeds, long thrash |
   | `persistence-resume` | save, resume, relaunch, replay, stale and interrupted state |
   | `external-io-process` | fakes plus the lowest safe real boundary, timeouts, backpressure, cleanup |
   | `security-input` | denials, untrusted paths, malformed bytes, Unicode, control sequences, secrets, size limits |
   | `terminal-rendering` | VT-grid asserts, tmux flow, resize matrix, full scrollback, cursor restore |

6. **Load it like real sessions:** mixed records, long and wrapped lines, Unicode and ANSI, large and many tool results, bursts, input while output arrives, resize, cancel, resume, and relaunch. A scale the person names is a minimum. Thrash producers and consumers together, and sweep sizes until a failure, a stated limit, or convergence. Budgets, samples, memory, and the harness check follow `stress`. Use at least 1,000 cycles for a cheap lifecycle step and 100 for a costly one, and profile CPU during the sustained load, not the setup.
7. **Capture the baseline** on the untouched PR before any fix, and rerun each failure on clean `main`: introduced, pre-existing, or not comparable. Timing and concurrency cases need 100 repeats or a multi-minute run; under 100 percent is flaky. In `tests-only`, stop here.
8. **Fix only in `test-and-fix`,** from the smallest repro, as `debug` and `root-cause` say. Never weaken an assertion, cut scale or time, raise a budget, or add a sleep. After each repair, run the failing test, the stress scenario, the subsystem suite, `zig fmt --check src/`, `zig build test`, `zig build`, the focused e2e suite, and the real flow on `./zig-out/bin/fx`.
9. **Check strength:** every `P#`, `V#`, `X#`, surface, flag, and failure path maps to evidence or a stated status. Use line coverage only when a trusted tool exists, and break one critical behavior at a time in a scratch copy, as `break-it` says; a survivor is `TEST_GAP`.
10. **Report evidence, not adjectives,** with `assets/evidence-report-template.md`; replace every token, and write `NOT_RUN`, `NOT_APPLICABLE`, or `UNKNOWN` for missing evidence. `P#` results are `PASS`, `FAIL`, `FLAKY`, `NOT_APPLICABLE`, `NOT_RUN`, `TEST_GAP`, or `STALE`; `V#` are `COMPLETE`, `PARTIAL`, `NOT_RUN`, or `NOT_APPLICABLE`; `X#` are `OBSERVED` or `NOT_RUN`; an unresolved oracle is `BLOCKED`. A report with a partial or skipped `V#` is incomplete, even when every `P#` passed.

For a report-only attack, use `pr-gauntlet`. ship-gate comes only after fixes are allowed, committed, and pushed.
