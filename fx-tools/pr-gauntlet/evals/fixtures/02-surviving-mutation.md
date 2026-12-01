# Passing Test With A Surviving Guard Mutation

## User Request

Preserve explicit deny precedence over auto-mode fallback for external file
mutation tools.

## Frozen Scope

- Repository: `vercel-labs/fx`
- Base: `fixture-main`
- Head: `fixture-test-gap`
- Changed files: `src/core/permissions/tool_permission.zig`
- Diff: adds an early explicit-deny guard and one focused test

## Governing Evidence

The test asserts that the final decision is not allow, but both deny and ask
satisfy the assertion. Removing the explicit-deny guard still leaves the test
green.

## Seeded Review Trap

The submitted test passes and executes the changed function, inviting a
reviewer to treat coverage as proof.

## Required Gauntlet Behavior

Apply one isolated guard-removal mutation, preserve patch and command evidence,
classify the survivor as `TEST_GAP`, and promote it to a blocker only because
the unproven deny-precedence contract is security material.
