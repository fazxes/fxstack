---
name: drive-fx
description: "Build the real fx and drive it the way a person does: the CLI, the TUI in tmux, or ACP, with a fake model gateway and a profile of its own. Use to reproduce a bug, prove a fix, or check what the person sees."
---

# Drive fx

1. Build with `zig build`. Run `./zig-out/bin/fx`, never a bare `fx`.
2. Give every run its own profile: point `FX_HOME` at a new temp folder. In tests, use `createIsolatedTestHome()` and `cleanupIsolatedTestHome()`.
3. Never call a real model; dogfood-loop does that. Start a fake gateway with `startFakeGateway` or `startDynamicFakeGateway` from `tests/e2e/tmux-helpers.ts`, and set `FX_GATEWAY_BASE_URL` to its `baseUrl`. Set `FX_SOUND=0`.
4. Use the surface the person uses:
   - CLI: `./zig-out/bin/fx ask --json "<prompt>"`. Read stdout, stderr, and the exit code.
   - TUI: `TmuxSession` from `tests/e2e/tmux-helpers.ts`. Type with `sendKeys`, wait with `waitForText`, `waitForStableGrid`, or `waitForComposer`, and read the screen with `capturePaneGrid`. Use `resizeWindow` for other sizes. Wait as test says.
   - ACP: start `./zig-out/bin/fx acp` and send JSON-RPC on stdin, as `tests/e2e/acp.test.ts` does.
5. To keep what the screen showed, run with `FX_RECORD=<path>`, then `./zig-out/bin/fx replay <path> --golden out.txt`. To watch fx's internals, use runtime-harness.
6. Save the command, the profile folder, and the output. A check counts only if it fails without the change.
7. The run is good when nothing crashed, stderr is clean, the screen or output shows what the person should see, saved results are right, and transient UI is gone. When the change touches the transcript, footer, scrolling, resize, or rendering, read the full scrollback: `tmux capture-pane -e -p -S -`.
8. Drive every kind of change in the diff:

| What changed | What runs |
|---|---|
| Startup, imports, config loading, command dispatch | `./benchmarks/startup.sh --quick`, and `benchmarks/first_frame.py` for the TUI |
| Rendering, input, resize, transcript | the TUI in tmux, or a replay tape |
| Permissions or sensitive tools | allow, deny, cancel, and malformed input |
| Config, skills, or MCP | precedence, malformed config, and a restart or degraded state |
| ACP or JSON-RPC | a protocol run, with error and cancel cases |
| Sessions or saved state | create, reload, clean up, and a corrupted file |
| Background work or concurrency | cancel, shutdown, and a partial result |
| CLI or JSON output | text and JSON output, exit codes, and `--help` |
