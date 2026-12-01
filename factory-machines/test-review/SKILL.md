---
name: test-review
description: "Prove a change by running its new tests and the whole feature live, not by reading its code. ship-gate runs it on a build agent's draft pull request."
---

# Test review

`test` writes the repo's tests; this skill runs them and the whole feature end to end, with evidence, and never reads the code for review.

1. **Understand briefly:** read the diff and task only to learn what changes and where.
2. **Write the expected behavior first,** numbered. Each names its source: the person's spec, the ticket, the docs, or fx-brain (brain); with none, a behavior map (behavior-map). Under each, its tests from every step below that applies.
3. **Build the real fx,** run the change's new tests, and drive the feature as drive-fx says. Run heavy commands by the workspace's sandbox rule.
4. **Network code:** a local fake or proxy in front of fx, never a real outside account unless the spec needs one. review's `tools/` has `bad_http_server.py`, `delay_proxy.py`, and `timeout.py`. Cover slow, dropped, wrong status, bad JSON, timeouts, and retries.
5. **Model calls:** drive-fx's fake gateway when a scripted answer is enough; for a real model, a script that drives the real fx, as dogfood-loop does, on the test lane (such as `aig test --fx-home`). No fixed cost cap, but rerun only for a reason.
6. **Specified behavior,** such as hooks, permissions, the TUI, and ACP: run it end to end, in tmux or over ACP, against each item.
7. **Edge and extreme cases:** empty, huge, Unicode, concurrent, cancel midway, restart, each new limit and one past it, and load at 100x and 1000x (adversarial-tests, break-it, stress).
8. **Common issues with the approach:** list how this kind of change usually fails (races, leaks, retry storms, stale state, partial writes), and test each that can happen here.
9. **Speed and performance:** measure the changed path, memory, and startup on the base and the change, as stress says. Slower or bigger than the base fails unless the spec accepts it.
10. **Evidence:** for each test, the command, the real output, short, and PASS or FAIL; an untested item says why.
11. **Clean up** every sandbox, tmux server, and scratch profile you started. Stop only processes you started.

Only build agents use it, through ship-gate: report PASS or FAIL per item to the gate; the agent fixes each FAIL. The deep review uses review instead.
