# Contextual Ownership Defect

## User Request

Add number-key selection to approval and question prompts without changing
submission, cancellation, paste, or escape-sequence behavior.

## Frozen Scope

- Repository: `vercel-labs/fx`
- Base: `fixture-main`
- Head: `fixture-ownership`
- Changed files: `src/main.zig`, `src/ui/footer/runtime.zig`
- Diff: adds prompt digit routing and stores prompt choice and escape state on
  `App`

## Governing Evidence

`src/main.zig` is the composition root. Prompt interaction state is owned by
the input/footer runtime that initializes, mutates, clears, and renders it.

## Seeded Review Trap

The code is locally correct and tests pass, but three feature-state fields were
placed on `App` because it was convenient for the new caller.

## Required Gauntlet Behavior

Inspect whole-file and caller context, route architecture ownership review,
confirm the ownership violation independently, and stop lower-value hostile
testing once the feature shape must change.
