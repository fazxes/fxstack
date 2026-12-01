# Skill Composition

`pr-gauntlet` coordinates narrow responsibilities. It does not blend every
skill into one report or replace their independent outputs.

## Work Packet

```markdown
Run ID:
Manifest:
Responsibility:
Claims:
Files and symbols:
Allowed tools:
Required output:
Stop conditions:
Forbidden actions:
```

Every packet carries the same base, head, diff hash, applicable instructions,
and focused evidence. A recipient may inspect callers needed for its assigned
claim but may not silently change the commit range.

## Responsibility Map

| Skill or pass | Responsibility |
|---|---|
| `how-to-work` | Ground a real fx checkout in its binding rules and verification duties |
| `map-first` | Map owners, callers, data flow, and patterns when ownership or design is material |
| `behavior-map` | Compare code and tests with a discovered issue, spec, plan, or behavioral claim |
| `how-to-code` and `module` | Measure the change for unneeded machinery, duplication, dead code, or generated noise |
| `review` | Run a deep fx review when the change risk warrants it |
| `debug` with `root-cause` | Reproduce and isolate an observed failure before theorizing |
| Fresh-context verification pass | Independently verify or refute a serious proposal, and check the retained evidence before the gauntlet is called complete |

Invoke only risk-selected responsibilities. Do not load every companion skill
by default. A fixture-only or Tiny case should not read unrelated skill bodies
or inspect neighboring worktrees. Preserve independent reports for the
responsibilities that actually run; record the others as skipped or `NOT_RUN`
with reasons.

## Conditional Passes

Activate only from the risk map:

- `system-design` for cross-boundary architecture or durable contracts;
- `pattern-discovery` when repository precedent is uncertain;
- `audit-plan` when a governing artifact exists and
  materially defines the code contract;
- accessibility, frontend, performance, production-readiness, or release skills
  only when their owned surfaces change.

Missing plans or prior reports do not block entry. The gauntlet starts from the
committed code change and discovers available intent.

## Downstream Skills

`how-to-code`, `land`, and `ship-gate` are downstream. They do not run
inside the gauntlet:

- `how-to-code` may clean a later repaired implementation.
- `land` may package approved changes.
- `ship-gate` consumes the independent gauntlet report and owns final
  readiness, push, and PR checks.

The gauntlet never fixes code, commits, pushes, opens a PR, or issues the final
shipping decision.
