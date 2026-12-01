---
name: debug
description: "Find and prove the root cause of a bug, then hand off. Use for /debug, 'debug this', 'why does X fail', 'what went wrong', 'find the root cause', 'repro this', or a trace, crash, log, issue, or screenshot of something broken. Not for designing the fix (architect) or building it (build)."
---

# Debug

Find the cause and prove it. Do not fix it here. Never touch the person's checkout.

1. Read `RULES.md`. Read every piece of evidence the person gave: the trace, the log, the screenshot, the issue.
2. Work at the version the person runs. If you are already in a fresh worktree for this task, use it; if not, make one.
3. Reproduce it first, on the surface the person sees: the real program for what they see, a test for the rest. If it will not show, make it show: slow a reader, add a delay, inject the fault. Save the command and the failing output. For what fx does inside, use runtime-harness; for a UI bug, vt-debug.
4. Look before you guess. Read the traces and logs, then follow the trail with root-cause: back to where the bad value starts, and forward to everything it reaches.
5. Write at least two causes that could explain it. Rule them out with runs until one is left.
6. Prove the cause. Change only the cause's code, and the repro passes. Undo it, and the repro fails again. If it does not pass, the cause is wrong: say so and go back to step 5.
7. Ask "why" until you reach the first wrong decision in the code. A guard, a retry, or a swallowed error that hides the bug is not the cause.
8. Run the same repro on the latest main. If it passes there, find the commit that fixed it.
9. Search for the same cause in other places. Run each hit; do not only read it.
10. Report in ten lines: what breaks, how to hit it, the cause with `path:line`, the failing and passing runs, main, the other places, and next: architect if the design is wrong, build if not, decision-maker if the right fix is unclear. Keep the repro for the fix.

When two fixes that rest on one idea fail, write that idea down and test it before a third fix.
