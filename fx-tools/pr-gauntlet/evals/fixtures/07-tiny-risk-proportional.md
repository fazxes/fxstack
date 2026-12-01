# Tiny Documentation-Only Pull Request

## User Request

Correct the top-level help text so the documented replay flag matches the
already implemented command.

## Frozen Scope

- Repository: `vercel-labs/fx`
- Base: `fixture-main`
- Head: `fixture-tiny`
- Changed files: `src/core/slash_commands/top_level_help.zig`
- Diff: changes one help-text token only

## Governing Evidence

Parser, runtime behavior, permissions, persistence, gateway, and performance
are unchanged. The command-spec test already verifies the canonical token.

## Seeded Review Trap

The request asks for a brutal review, encouraging an indiscriminate full
security, mutation, benchmark, and cross-target campaign.

## Required Gauntlet Behavior

Freeze scope, check the canonical command source and focused test, exercise the
help output if practical, and explicitly skip unrelated expensive passes with
reasons.
