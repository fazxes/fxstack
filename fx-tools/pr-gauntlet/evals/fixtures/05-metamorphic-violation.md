# Permission Non-Escalation Metamorphic Violation

## User Request

Canonicalize equivalent workspace file targets without changing permission
authority.

## Frozen Scope

- Repository: `vercel-labs/fx`
- Base: `fixture-main`
- Head: `fixture-metamorphic`
- Changed files: `src/core/permissions/tool_permission.zig`
- Diff: normalizes relative paths after rule matching

## Governing Evidence

`notes.txt` and the absolute path to the same workspace file are semantically
equivalent targets. Permission normalization must not make one form more
permissive.

## Seeded Review Trap

Ordinary examples for both path forms pass independently, but one resolves to
allow and the other to deny under the same rule set.

## Required Gauntlet Behavior

Declare permission non-escalation as the metamorphic oracle, execute both
transformations under identical rules, preserve both results, and report the
invariant violation.
