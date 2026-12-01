---
name: vt-debug
description: "Debug and prove any fix to the TUI, terminal output, or CLI screen with fx's VT emulator, and trace the fault through every layer from state to cells. Use for anything a person sees wrong on screen: layout, wrapping, colors, cursor, flicker, resize, or text."
---

# VT debug

What the screen shows is the last layer. Check every layer above it before you decide where the bug is.

1. Reproduce it on the VT grid, not by eye. Replay the output through `vt_emulator.Grid` (`src/core/terminal/engine.zig`), as `src/ui/resize_tests.zig` does, and read rows with `rowText` or `rowTextTrimmed`. For the real binary, record with `FX_RECORD=<path>` and run `./zig-out/bin/fx replay <path> --golden out.txt`, or read the tmux grid with `capturePaneGrid`.
2. Write the cells you see and the cells you expect, row by row, at the terminal size where it fails.
3. Map the layers of this screen, from the top:
   1. state: the runtime in `src/core/` that owns the data;
   2. presentation: the `*_presentation.zig` code that turns state into rows;
   3. paint plan: what to draw and where, such as `src/ui/footer/paint_plan.zig` and `src/ui/render_request.zig`;
   4. render: `src/ui/render_engine.zig` and the terminal diff in `src/ui/render_engine/`;
   5. bytes: the escape sequences written to the terminal;
   6. cells: the VT grid.
   For an input bug, map the way in too: the bytes, `src/ui/input/`, `src/ui/event_loop.zig`, and the runtime.
4. Check each layer from the top. Log or assert its output on the repro, and find the first layer whose output is wrong. A wrong row in layer 3 that comes from a wrong value in layer 1 is a layer 1 bug.
5. Fix the first wrong layer, not the layer where the bug shows.
6. Prove the fix on the grid with a VT test. It reads the cells at the failing size, and at narrow, normal, and wide sizes, with wide and combining characters. It fails on the old code and passes on the new.
7. After the fix, resize, scroll, and redraw, and check that the cells stay right after each one.
8. Run the real binary once in tmux at the failing size, and read the grid.
9. Report the layer trail: where it showed, where it started, and the cells before and after the fix.
