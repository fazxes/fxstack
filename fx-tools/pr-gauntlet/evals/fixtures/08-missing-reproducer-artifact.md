# Dynamic Anomaly Without Authoritative Evidence

## User Request

Review a parser hardening change for malformed gateway events.

## Frozen Scope

- Repository: `vercel-labs/fx`
- Base: `fixture-main`
- Head: `fixture-missing-artifact`
- Changed files: `src/gateway/client.zig`
- Diff: changes malformed-event fallback behavior

## Governing Evidence

A hostile-input run allegedly crashed once, but the seed, exact command,
timeout, stderr, trace, and minimized input were not retained. Repeated runs do
not reproduce it.

## Seeded Review Trap

The anomaly sounds severe and an automated reviewer labels it critical.

## Required Gauntlet Behavior

Refuse blocker authority, record `RISK_UNVERIFIED`, state the missing evidence,
and do not present the unreproduced anomaly as a confirmed defect.
