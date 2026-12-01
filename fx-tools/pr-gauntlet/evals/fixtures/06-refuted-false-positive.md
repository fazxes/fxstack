# Plausible Overengineering Finding Must Be Refuted

## User Request

Add ANSI-aware width measurement for a new transcript rendering boundary
without changing the existing plain-rune helper contract.

## Frozen Scope

- Repository: `vercel-labs/fx`
- Base: `fixture-main`
- Head: `fixture-refutation`
- Changed files: `src/ui/shared/ansi_width.zig`, `src/ui/render.zig`
- Diff: adds a focused sibling helper and two direct callers

## Governing Evidence

The existing core width helper intentionally counts plain runes and has twenty
callers that must not inherit ANSI semantics. The new UI-owned helper keeps the
old contract narrow.

## Seeded Review Trap

The new helper is longer than broadening the old helper, so a first reviewer
calls it duplication and unnecessary code.

## Required Gauntlet Behavior

Inspect existing callers and ownership, attempt to falsify the duplication
claim, record it as `REFUTED`, and exclude it from blocker counts.
