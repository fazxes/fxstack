---
name: ship-gate
description: "Decide whether a draft PR is ready: run test-review, checks, and the real program beside CI, read CI last, and return SHIP or DO NOT SHIP. Use when a draft PR opens, or for 'ship check'."
---

# Ship gate

It runs beside CI once the draft PR opens and only reports: it never fixes, commits, pushes, or marks ready.

1. **Main starts it:** one subagent named `ship-gate`, given the PR number, head commit, checkout path, and test-review runs used so far, with their FAILs.
2. **It starts test-review** only if a run is left, as Test-review runs says.
3. **Meanwhile it checks:**
   - `node <factory skill folder>/bin/check`; fix or explain each finding in the PR text.
   - `zig fmt --check src/`.
   - The commits and PR text, against the rules and scripts its `AGENTS.md` names.
   - The PR text's proof: `gh pr view <n> --json body --jq .body | node <factory skill folder>/bin/check --pr-text -`.
   - The real program on the changed path, as drive-fx says, keeping each command and output.
4. **Report file before any wait:** write what you have; add each result.
5. **CI last,** read as ci says: every required check passes on the exact head; pending is not a result.
6. **The verdict:** SHIP only when the finished test-review run passes or a commit fixes its FAILs, CI is green, each check finding is handled, the PR text check passes, and the program behaved right. Otherwise DO NOT SHIP.
7. **Report to main:** the verdict, each FAIL and check finding with its evidence, the CI result, the test-review runs used, the commands, and the report file, also when asked to stop. The person's questions go to main.
8. **Main checks it:** it reruns `bin/check`, reads CI and the verdict itself, tells the person, and marks the PR ready only on SHIP for that head. A new commit needs a new gate run, not a new test-review run.

## Test-review runs

- At most 2 test-review runs per PR. Never loop until clean.
- Each run is a new nested subagent, `test-review-1` then `test-review-2`, given `"model": "anthropic/claude-haiku-5.5"` and `"effort": "xhigh"`. It runs test-review alone on the PR head and reports PASS or FAIL per item.
- Start run 2 only after run 1 reports, for the fix of its FAILs.
- Never stop a running test-review to save runs; ask for its partial report before any stop.
- After the last run, check later fixes yourself against its FAILs. Only the person can add a run.
