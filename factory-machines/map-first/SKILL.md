---
name: map-first
description: "Before you change or explain code, map everything around it: callers and callees, the data in and out, the full flow, every fx surface, the same logic elsewhere, and what pins the behavior. Use for every fix, feature, change, and question about code."
---

# Map first

Whenever you look at code, for any reason, do not stop at the line that looks wrong. Dig until you know the area, everything around it, and the full path of the data from input to effect. Only then decide what must change, or what the issue is.

1. Start from the whole repo: run `bin/map modules --depth 2` with the map skill, or list the folders under `src/` and their imports. Mark every part the task touches.
2. Find the spot in each part: the function or file where the work happens, with `path:line`.
3. Map who calls it and what it calls, two levels each way, with what goes in and out of each: arguments, results, errors, and state. Use `map callers` and `map impact` from the map skill, or search for every name.
4. Map every fx surface, and mark whether it reaches the spot:
   - the TUI and its slash commands (`src/ui/`, `src/main.zig`);
   - the CLI (`src/core/cli/cli_surface.zig`) and headless `fx ask` (`src/core/cli/cli_ask.zig`), in text and in JSON;
   - ACP for editors (`src/acp/`);
   - fx as an MCP server (`src/mcp/server.zig`);
   - libfx (`src/napi_core_main.zig`, `src/wasm_core_main.zig`, `src/wasm_term_main.zig`);
   - subagents (`src/core/subagent/`) and background work;
   - the native host and the JS host (`src/core/hosts/`).
5. Map the same logic in other places: copies, parallel lists, and other code that makes the same decision. A fix in one copy and not the others is a new bug.
6. Map the data: the settings, env vars, saved files, and sessions that the code reads or writes, including old saved data.
7. Map what pins the behavior: tests, TLA+ models in `tests/tla/`, `--help`, `sdk/README.md`, and docs. A new control gets its name on every surface; use fx-cli-shape.
8. Write the map as a short table: each item, its `path:line`, and whether the change must touch it, with the reason.
9. Read the map before you plan. When an item is unclear, read that code now.
10. After the change, walk the map again, and test each surface that reaches it.
11. Put the map in the report; to explain it, use explainer.
