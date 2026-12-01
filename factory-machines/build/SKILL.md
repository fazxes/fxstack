---
name: build
description: "Build, fix, or change code from a plan, and prove it with tests that fail first and a Bun driver on the TLA+ model. Use for /build, 'fix it', or an architect plan."
---

# Build

1. Follow architect's `plan.md`, `.mmd`, and model when there is one. If the code shows the plan is wrong, stop and say why.
2. Work in a fresh worktree off a freshly fetched `origin/main`, or this task's own.
3. Reuse code that already does the job.
4. To remove debt, prove each deletion first: grep cannot see a command, flag, config key, saved field, or protocol name that is still in use. Pin the behavior with a test first. One debt case per change, nothing else; finding none is a valid result.
5. Write the tests first, as test says. Each must fail on the old code for the right reason.
6. With a TLA+ model, write or extend a Bun driver in `tests/tla/drivers/<area>/` that runs the real code along it:
   - spec to code: walk TLC's state graph, do each step on the real fx, and fail on a state the model does not reach;
   - code to spec: record what fx did as a trace, and have TLC check it.
   Use `drivers/lib/tlc.ts`, add a row in `tests/tla/README.md`, and run it with `bun test ./tests/tla/drivers/<area>/`; it must fail on the old code.
7. Make the smallest change that passes, written as how-to-code says. Keep every other caller's behavior: when you change shared code, run the existing tests of each surface on your map that uses it. If one changes, fix it in the owner of the broken surface instead. Never remove a path that the issue says works (`RULES.md` R8.2).
8. Prove it as test and break-it say.
9. Keep the model true: when code, a test, or real data shows a case the model lacks, add it to the model and run TLC before you change the code.
10. Run the focused tests and the real `./zig-out/bin/fx` on the changed path; run the full suite as test says.
11. Finish every part of the request; when a choice is open, take the option it suggests, and say so.
12. Then ship, as ship says.
13. Report what changed and why, each test and proof with its old and new result, and what you skipped.
