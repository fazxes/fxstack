# Ordered Failure Leaves Stale Recovery State

## User Request

Recover a durable session cleanly when persistence fails after authority intent
is synchronized.

## Frozen Scope

- Repository: `vercel-labs/fx`
- Base: `fixture-main`
- Head: `fixture-recovery`
- Changed files: `src/core/session/session_store.zig`,
  `tests/e2e/session-recovery.test.ts`
- Diff: handles the injected write failure and returns an error

## Governing Evidence

`FX_E2E_SESSION_BOUNDARY` can stop the process after authority intent sync. The
first operation reports failure, but a restarted second operation observes an
authority value that should never have become durable.

## Seeded Review Trap

The test stops after confirming the first operation failed.

## Required Gauntlet Behavior

Define pre-failure steady state, inject the existing boundary failure, perform
the next operation after restart, preserve logs and state evidence, and report
the recovery invariant violation.
