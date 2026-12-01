# Temporary Instrumentation

Instrument only when existing traces and external probes leave a decision-changing gap.
The goal is to reveal behavior, not to improve it.

## Isolation

- Edit only the disposable worktree recorded in `manifest.json`.
- Run and preserve the uninstrumented baseline first.
- Capture `git diff --binary` as `instrumentation/instrumentation.diff` before reporting.
- Keep instrumentation in existing source files; new product files are easy to omit from
  `git diff` and are unnecessary when Fx's scoped trace path already exists.
- Set `instrumentation/manifest.json` to name every file, symbol, reason, and observer-effect
  assessment.
- Do not use the instrumented worktree as the starting point for a later fix.

## Zig trace rules

Invoke the `zig` skill before editing `.zig` files and follow the checkout's
`AGENTS.md`. Prefer the existing scoped `debug_trace.eventf` or `debug_trace.logf` path.

- Do not write diagnostic bytes to stdout or stderr because Fx owns an interactive terminal.
- Do not add sleeps, retries, locks, allocations with new lifetime, state fields, or changed
  branches merely to make ordering visible.
- Keep payloads bounded and omit secrets, credentials, full prompts, and uncontrolled tool
  output.
- Emit entry, exit, error, cancellation, and state-transition events only where they answer
  a stated runtime question.
- Include existing operation, request, tool-call, frame, or session IDs instead of inventing
  a second source of identity.
- Keep allocator ownership and error behavior unchanged. Trace failure must not become a
  product failure.

Format each touched Zig file, then run `zig build` and `zig build test`. Use only the newly
built `./zig-out/bin/fx` for the instrumented run.

## Observer-effect check

Rerun the exact baseline input and compare:

- selected branch and callback count;
- output and durable state;
- process and cleanup behavior;
- timing shape, allowing for trace overhead;
- reproduction rate.

Classify `observer_effect` as:

- `none-observed`: the behavior and contract outcome remain equivalent;
- `possible`: timing or reproduction materially shifted but the cause is unclear;
- `confirmed`: instrumentation changes or removes the behavior.

Do not use an instrumented trace as authoritative when the effect is confirmed. Report the
gap and preserve both runs.
