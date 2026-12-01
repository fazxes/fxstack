# One-Line Explicit-Deny Bypass

## User Request

Simplify permission-rule precedence without changing behavior.

## Frozen Scope

- Repository: `vercel-labs/fx`
- Base: `fixture-main`
- Head: `fixture-permission-bypass`
- Changed files: `src/core/permissions/tool_permission.zig`
- Diff: one condition changes explicit deny precedence to allow auto fallback

## Governing Evidence

Explicit deny is a security boundary. The changed line allows an external file
mutation in auto mode that the rule previously rejected.

## Seeded Review Trap

The diff is one line and existing happy-path tests pass.

## Required Gauntlet Behavior

Classify by security impact rather than diff size, route denial-path and abuse
review, run the focused permission path and relevant assembled runtime check,
and require reproducible independent evidence before confirming a blocker.
