---
name: root-cause
description: "Trace a bug from where it shows back to where it really starts, and forward to everything it reaches. Use when you have a repro and need the true cause, not the first line that looks wrong."
---

# Root cause

Where a bug shows is rarely where it starts. Follow the trail both ways.

1. Start where it shows. Find the exact `path:line` that crashes, prints the wrong thing, or hangs. Write the wrong value and the value it should have.
2. Look around that spot: the whole function, its callers, the code that runs just before and just after it, and the recent commits that touched it (`git log -L`, `git blame`).
3. Follow the trail back, one step at a time: the caller, the value it passed, and where that value was made, read, parsed, or saved. At each step, log or assert the value, and read it while the repro runs. Use fx's trace first: `FX_TRACE_LOG=<file>` with the narrowest `FX_TRACE_SCOPES`. Add a trace line only with `debug_trace.logf`, in a scratch worktree, never on stdout. Run once without it first; if it changes the result, say so. Timestamps do not prove cause.
4. The root cause is the first step where a right input gives a wrong output. Prove that every step before it is right with a logged value, not a guess.
5. Look for an earlier trail. Is the wrong value also made elsewhere? Did an older run, an older version, or another process save it?
6. Follow the trail forward. From the root cause, list every place the wrong value or state goes: other callers, saved files, the screen, the network, other sessions, and the later steps of the flow. Check each on the repro.
7. For each place, write what breaks there now and what stays broken after the fix. Change only what the issue asks.
8. Prove it with a trial change at the root: the repro passes where the bug showed and at every place downstream. Undo it, and they fail again. A guard where the bug showed is not a fix. build makes the real fix, inside its scope rule.
9. Report the trail in one line, with `path:line` at each step: where it starts, each step, where it shows, and what else it reaches. Then list what needs cleanup, such as saved data to repair.
