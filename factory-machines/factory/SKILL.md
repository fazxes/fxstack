---
name: factory
description: "Start here for any engineering task in fx: a bug, issue, fix, feature, or design, such as 'fix #N'."
---

# Factory

1. Read the repo's `RULES.md`, and how-to-work if installed.
2. Pick one path; add what fits from the second list.
3. Before each step, read each named skill's `SKILL.md` in full.
4. When instructions disagree, the first wins: the person, `RULES.md`, the nearest `AGENTS.md`, then a skill. For facts, trust a run, then a test, then code, then a doc.
5. Ask the person only for a new feature's scope or a design choice numbers cannot decide; decide and report the rest. Ask with the ask tool, never only in text.
6. Open a pull request only when asked; a bug or issue asks unless the person says no.
7. Report each conflict in one line: `DRIFT: <the doc> — <the tree>` or `BLOCKER: <what cannot hold or run>`.

Paths:
- A bug or issue, cause unknown: debug and root-cause, then build, test, ship.
- A known cause, small fix, or debt: build, test, ship.
- A new feature: readme-spec, technical-spec, architect, stop for the person's pick, then build, test, ship.
- A flow change, two good designs, or concurrency: architect, then build, test, ship.
- A question about the code: map for who calls what, runtime-harness for runtime facts, explainer for how it works; cite `path:line`, change nothing.

Every path starts with map-first and the feature's fx-brain (brain), and may delegate a mechanical job (delegate). build uses how-to-code, pure-logic, zig, comments, and module; test uses drive-fx and break-it; ship uses ship-gate with test-review, ci, and land, then hands off to the deep review as the workspace says.

When the task touches:
- the terminal UI: vt-debug; ui-mockup for new designs, ui-mockup-motion for animated previews on request;
- a command, flag, setting, or slash command: fx-cli-shape;
- untrusted input, secrets, permissions: threat; a decoder of outside bytes: fuzz;
- a hot path or load: stress; an idea to prove first: evidence-ab;
- a TLA+ model or state flow: statechart;
- what fx does at runtime: runtime-harness; dogfood-loop with a real model;
- tests from the issue, not the code: behavior-map, then adversarial-tests;
- docs: technical-writer.

Other jobs: review, only in the review workflow; pr-gauntlet to break a change, decision-maker to judge fixes, first-principles to rethink from zero, profile for slow code, release and post, and rl only when asked.
