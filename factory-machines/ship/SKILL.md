---
name: ship
description: "Finish a change: run the check script, then, when the task asks for it, open a draft pull request, run ship-gate while CI runs, get CI green on the exact commit, and hand the ready pull request to the deep review. Use after build and test, or for 'ship it'."
---

# Ship

1. Start only when the change is done and its tests pass.
2. Run `node <factory skill folder>/bin/check` from the checkout. Fix each finding, or name it in the report with the reason.
3. When the task asks for a pull request: commit on a new branch, push it, and open a draft pull request. Its text says what changed and why. Every PR should ship with its proof: what checks ran, what they cover, and what they don't. Write it under `## Proof` as `What checks ran:`, `What they cover:`, and `What they don't:`. Check the live text with `gh pr view <n> --json body --jq .body | node <factory skill folder>/bin/check --pr-text -`, and fix it until the check passes. When an `AGENTS.md` names its own commit and ship flow, use it, such as land.
4. As soon as the draft pull request opens, start ship-gate as it says. It runs test-review while CI runs.
5. Get CI green as ci says: every required check, on the exact head commit. Each fix is a new commit, so it gets a new ship-gate run, which starts a new test-review run only if ship-gate's runs allow one. Fix only blocking problems; write the others in the PR text as known limits or in a Linear ticket.
6. Mark the pull request ready only when ship-gate says SHIP for that exact head. Then hand it to the deep review as the workspace says. Fix what it sends back, with a new ship-gate run on each new head: at most 3 rounds, then the person decides. Never merge.
7. When the ready pull request adds a feature, or fixes one that fx-brain records, update fx-brain as brain says.
8. Report the pull request, the fx-brain pull request, the CI result for the head commit, the gate's verdict, each deep review round and its result, each check finding and what you did about it, and every decision you took alone.
