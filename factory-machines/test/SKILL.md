---
name: test
description: "Choose and write the repo tests that prove a change; test-review runs the real feature. Use to pick or write tests."
---

# Test

A test counts only if it can fail.

1. Write the behavior to prove in one sentence: what the person does and sees. Take it from the issue, the person, or the docs, never the code. Each case the issue names gets a test. A code-only edge fails only when it breaks one of them or `RULES.md`.
2. Pick the lowest layer that shows it: a Zig test next to the code; a runtime test with a fake gateway at the owner, for the agent loop, hooks, tools, and cancellation; an e2e test in `tests/e2e/`; an SDK test in `sdk/tests/`; or a TLA+ model. Extend existing files first.
3. Prove it can fail: it fails on the old code for the right reason and passes on the new.
4. Assert directly, never behind an `if`, a `catch`, or a loop that can run zero times. For an error, assert which one.
5. Wait on a signal, never on a sleep: `waitForText`, `waitForStableGrid`, a request count, or a written file. For a real timer, use an `FX_TEST_*_MS` hook or a `*_HELD` and `*_RELEASE` pair.
6. Each new feature the person sees gets one e2e flow test, as drive-fx says. Cover edge and failure cases at the lowest layer; break-it lists attacks, behavior-map and adversarial-tests go deeper. No e2e test for a refactor, a parser edge, a terminal case the VT grid covers, covered behavior, or model variance.
7. Never delete, skip, or loosen an existing test or assertion (`RULES.md` R7.4). Change one only when the issue changes what it pins; report why.
8. One behavior per test, named for it. Keep it stable: its own profile (`createIsolatedTestHome()`), a fake gateway, no live network or model (real-model quality: `tests/evals/`). Run a new e2e test 3 times; one failure is a bug.
9. Work around long suites:
   - One e2e test: `bun test <file> -t "<name>"`.
   - One Zig test: in a scratch copy of the checkout, without `.git`, `.zig-cache`, and `zig-out`, add `.filters = &.{"<name>"}` to `exe_tests` in `build.zig`, and run `zig build test`. Never change the real `build.zig`.
   - Run the full `zig build test` in the background; compare failures with the base's.
10. Report each new test's old and new result.
