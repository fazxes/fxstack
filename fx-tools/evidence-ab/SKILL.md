---
name: evidence-ab
description: "Run evidence-first, disposable A/B experiments on a vercel-labs/fx architecture or behavior idea before any product build. Use when asked to compare an old and a new design, prototype an approach, or prove that a treatment is better before building it."
---

# Evidence A/B

Decide whether one fx idea deserves to be built. Freeze one commit, change one idea in a throwaway B copy, and compare A and B on the same workloads. Measure only: never commit, push, change a PR, or start the product build. If B wins, the real build starts from a fresh design, not from the prototype.

1. **Ground and map.** Resolve the repo, the base and head SHAs, the claim, the treatment, and the stop condition. Run `behavior-map`; its validated map is the only source of expected results. With no independent intent, stop with `INCOMPLETE`.
2. **Freeze the contract before you build B.** In a run folder outside the checkout, fill `assets/experiment-contract.json` and run `python3 <skill-dir>/scripts/validate_experiment.py contract <contract>`. A is the untouched SHA. B starts from it with one named treatment. Toolchain, build mode, fixtures, environment, terminal size, model fixtures, warm-ups, samples, timeouts, and stop rules match. Hard gates cover correctness, safety, and liveness, and each metric names its budget source. Hash the contract; any later change is a new experiment.
3. **Build only the treatment** in B, outside the active worktree, and record each changed path and the diff hash. When B changes state or decisions, use `pure-logic` first, so effects stay in the harness. If B needs several unrelated changes, narrow the idea or stop with `INCOMPLETE`.
4. **Run the deterministic A/B** with `adversarial-tests` in `tests-only` mode: give it the map, both identities, the treatment diff, the contract hash, the scales, the gates, and the artifact root. For each scenario, record the decision, the effect that really happened, and liveness, each on its own; a returned status is not an effect. Run A and B on the same frozen workload, keep every raw sample and failure, and never cut scale, add sleeps, or drop a run to favor B.
5. **Add only evidence that can change the verdict:** `profile` when a gate involves performance or resources, and `dogfood-loop` only for a live-model or user-like claim that fakes cannot decide. Keep deterministic and live results apart.
6. **Analyze without averaging.** Class each anomaly as product, harness, environment, transport, model, or unresolved. Apply the gates in order: an unsafe effect or authority break, then a runaway loop or forced stop, means B cannot win; missing evidence means `INCOMPLETE`; only then compare latency, memory, sends, bytes, and cost.
7. **Decide and stop.** Fill `assets/decision.json` and run `python3 <skill-dir>/scripts/validate_experiment.py decision <decision> --contract <contract>`. The verdict is `B_WINS`, `A_WINS`, `NEITHER`, or `INCOMPLETE`. Report the SHAs, the contract and treatment hashes, the raw artifact paths, both results, the failure classes, what did not run, the residual risk, and the next step. Say "no failures in this matrix", never "100 percent reliable".
