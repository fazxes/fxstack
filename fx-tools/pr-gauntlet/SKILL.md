---
name: pr-gauntlet
description: "Use when the user asks for a brutal review, adversarial falsification, hostile runtime testing, fault injection, or an attempt to break a committed vercel-labs/fx branch or pull request, including a review that questions whether its tests prove anything."
---

# PR gauntlet

Try to prove a committed fx pull request or branch wrong. The gauntlet starts from the committed code change; an issue, plan, or earlier report helps but is never required. It only reports: it does not fix, does not commit, does not push, does not open a PR, and does not make the ship verdict, which ship-gate owns. Cost follows risk: a Tiny run takes minutes, a Large one can take over an hour.

1. **Freeze one immutable scope.** Find the checkout with `git rev-parse --show-toplevel`; its origin must be `vercel-labs/fx`. Fetch the base and the PR head, then run `scripts/create-run-dir.sh`, `scripts/collect-scope.sh REPO_PATH BASE_REF RUN_DIR`, and `scripts/verify-scope.sh RUN_DIR`. From then on, never fetch, reset, stash, or clean the active worktree. Read `AGENTS.md`, the whole diff, the changed files, their callers, and their tests.
2. **Risk routing.** With `references/risk-router.md`, map each claim to its owner, data flow, and failure modes. Pick Tiny, Small, Medium, or Large, and list each skipped pass with its reason. Risk beats diff size: a one-line permission change can be Large. A Tiny change takes the fast path: scope, owner, focused review, one small test or real-binary smoke, and the report.
3. **Plan the attacks** with `references/attack-catalog.md`. For each claim, ask what smallest evidence would prove it wrong, and check values where they change hands, not only the end result. Qualify each test you use as proof: it must fail on the base or on a weakened copy. Mutate each critical changed decision once, one at a time; a survivor is `TEST_GAP`.
4. **Split the work** into focused specialist packets with `references/skill-composition.md`. Do not load every companion skill; pick them by risk.
5. **Run the experiments** with `references/fx-test-mechanisms.md`. Mutations, faults, and destructive probes run only in the isolated worktree that `scripts/prepare-isolated-worktree.sh RUN_DIR` makes. Drive the real binary, `./zig-out/bin/fx`, never a bare `fx`. Each case has a timeout and keeps its command, output, seed, and trace. A case counts only when its evidence shows the fault fired; otherwise it is `NOT_RUN`. Run new tests on the base too with `scripts/run-base-differential.sh`, and repeat timing cases 10 times. Then run `scripts/cleanup-isolated-worktree.sh RUN_DIR`, and report a failed cleanup.
6. **Verify each finding** with `references/finding-gate.md`, through a fresh verifier. Same-reviewer textual re-derivation is not verification, and secondary fixture claims cannot confirm a blocker. The statuses are `BLOCKER_CONFIRMED`, `NONBLOCKER_CONFIRMED`, `REFUTED`, `TEST_GAP`, and `RISK_UNVERIFIED`.
7. **Recheck scope and report.** Run `scripts/verify-scope.sh RUN_DIR` again; any drift makes the evidence `STALE`. Fill `assets/report-template.md`; every required report field and section remains present. The report status is `CONFIRMED BLOCKERS`, `NO CONFIRMED BLOCKERS`, `INCOMPLETE`, or `STALE`.

Stop and report, never improvise, when the scope is stale, the target is unsafe, blocker evidence is missing, a step would need unapproved external transmission, a mutation would touch the active worktree, or cleanup uncertainty remains. Use `NOT_RUN` exactly for a check that could not run; it is never a pass.
