---
name: architect
description: "Design a change and prove it before any code: simulate the two best designs in TLA+ and in the real program, run every edge case, and pick by evidence. Use for a new feature, a flow change, or a fix with two good ways."
---

# Architect

Design only, in a scratch worktree.

1. Write what the person sees now and what they should see after. For a feature, start from the person's spec, and list each choice it leaves open.
2. Draw the map as map-first says. Save the repo as `repo.mmd` and the area as `current.mmd`, with `path:line` where the flow breaks.
3. Find the two best designs; draw each as `design-a.mmd` and `design-b.mmd`. If only one makes sense, say why the other fails.
4. List the edge cases: empty, the limit and one past it, 1000x the size, bad bytes, two at once, out of order, a slow or dead peer, a crash midway, a full disk, and cancel at every step.
5. Simulate in TLA+, in `tests/tla/<area>/`. Extend one in `tests/tla/` when it exists. Write each requirement as an invariant, and each edge case as an action or config; statechart draws its states. In `check.sh`, as `tests/tla/cli/check.sh` does, add:
   - `current-<name> <Invariant>`: today's code, which must break the bug's rule;
   - `design-a -` and `design-b -`: each design, which must pass;
   - `mutant-<name> <Invariant>`: a design with one guard removed, which must fail;
   - `simulate-ideal simulate` and `simulate-nonideal simulate`, with `-simulate num=20000 -depth 20 -seed 1`.
6. Simulate in the real program: spike each design and run the edge cases with drive-fx and stress, or evidence-ab for a strict A/B.
7. Score both designs in one table: invariants held, edge cases passed, the numbers, new states and public API, lines changed, and the `RULES.md`, how-to-code, and module rules each touches.
8. Pick the design that passes everything; when both do, the simpler one. For a feature, stop: show the person the table, both charts, and, when what they see changes, a ui-mockup of each design; wait for their pick. For a fix, pick it and record why.
9. Hand off to build: `plan.md` with the design, the table, the places to change (`path:line`), and the edge cases, plus the winning `.mmd` and model.

A change inside one function with no state: skip step 5, and make step 6 one focused edge-case test.
