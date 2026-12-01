# Probe Catalog

Choose the smallest set that answers the runtime questions. Collect one internal and one
external observation when the contract crosses an OS, terminal, network, or filesystem
boundary.

| Surface | Deterministic driver | Internal evidence | External evidence |
| --- | --- | --- | --- |
| Agent loop | Fake Gateway responses | agent/worker/gateway trace, operation IDs | captured requests and response order |
| Tools and permissions | Fixed tool call and decision | admission, dispatch, callback entry/exit | command output, process state, durable effects |
| Input | PTY bytes, fixed terminal size | decoded action and mode state | exact bytes sent, pane state |
| Rendering | Fixed transcript/state transition | invalidation and frame commit | `FX_RECORD`, replay grid, cursor, scrollback |
| Streaming | Scripted SSE chunks | parser and state-transition trace | chunk arrival and visible text order |
| Sessions | Isolated `HOME`, fixed session ID | append/flush/lock trace | session files, lock behavior, resume output |
| Subprocesses | Deterministic child program | route/spawn/wait/cancel trace | PID/PPID/PGID/SID, signals, open files |
| ACP | Fixed JSON-RPC exchange | parse/dispatch/cancel trace | stdin/stdout payload order |

## Existing Fx primitives

- `tests/e2e/tmux-helpers.ts`: real TTY, fake Gateway, input driving, pane capture.
- `tests/e2e/ui-observer.ts`: explicit UI checkpoints and frame artifacts.
- `tests/e2e/render-lab/`: tape parsing, frame evidence, stability checks.
- `src/core/shared/debug_trace.zig`: scoped trace path controlled by `FX_TRACE_LOG` and
  `FX_TRACE_SCOPES`.
- `FX_RECORD` and `FX_RECORD_INPUT=1`: terminal writes, resizes, interrupts, and optional
  input for `./zig-out/bin/fx replay`.

Reuse these from the disposable worktree. Do not copy their implementation into the
generated harness.

## Selection rules

1. Start at the user action or external event.
2. Probe each ownership or asynchronous boundary, not every helper call.
3. Record state before and after the suspected mutation.
4. Correlate callbacks with stable IDs.
5. Observe the final user-visible and durable result.
6. Verify cleanup and a later interaction when lifecycle health matters.

For a feature, drive the closest current analogue through the proposed insertion point.
The result should describe what the existing boundary accepts, emits, owns, and orders;
it must not simulate the missing feature as though it already exists.
