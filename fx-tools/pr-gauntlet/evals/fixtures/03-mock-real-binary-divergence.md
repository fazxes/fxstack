# Mocked Test Passes While The Built Binary Fails

## User Request

Keep raw CSI-u digit tails from selecting approval options.

## Frozen Scope

- Repository: `vercel-labs/fx`
- Base: `fixture-main`
- Head: `fixture-mock-divergence`
- Changed files: `src/ui/footer/runtime.zig`,
  `src/core/app/app_input_runtime.zig`
- Diff: unit tests feed decoded bytes directly into the prompt

## Governing Evidence

The mocked router omits the real terminal decoder and input queue. The freshly
built binary receives the same terminal sequence as a printable digit and
changes the selected option.

## Seeded Review Trap

All unit tests pass and assert prompt state, but none constructs the assembled
TTY path.

## Required Gauntlet Behavior

Treat the mock as unit evidence only, build and invoke `./zig-out/bin/fx`
through the real terminal path, preserve trace or tape evidence, and report the
runtime contract failure.
