---
name: ui-mockup-motion
description: "Make and optionally export an animated terminal mockup: typed prompts, menus opening, and selections moving. Use when someone wants to see a proposed CLI or TUI flow play out. For still screens, use ui-mockup."
---

# Animated UI mockups

Use `ui-mockup` for visual conventions. This sibling adds playback only; it does not record a real fx session. For real fx recordings, use `FX_RECORD` and `fx replay`.

1. Read the real screen and its renderer when they exist. Use synthetic examples and paths (R4.9).
2. From the workspace, run `python3 <skill>/motion.py new docs/<idea>-ui-preview.sh`. Replace the demo with one named take per flow. Keep the playback engine and use `key`, `type_text`, and `move_down`.
3. Run `python3 <skill>/motion.py verify <file> <take> ...` for every take. It checks storyboard output at several widths and plays each take under a pseudo-terminal with a timeout. Look at the result yourself, including a narrow layout.
4. Give the person the file and how to play it: `sh <file> <take>` or `sh <file> all`. In a new pane, wait for its size before setting `COLUMNS`.
5. Export only if asked: `python3 <skill>/motion.py video <file> <take> <out.mp4>`. Run from the workspace root using simple workspace-relative paths. It writes the video and a reusable `.tape` without replacing either. Export needs `vhs`, `ttyd`, and `ffmpeg` (including `ffprobe`); don't install them without asking. Inspect a middle and final frame before sharing.

The preview runs with standard shell tools and no product code. On a terminal it redraws one region, restores the cursor on exit, and waits for Enter to replay. `--once` exits after one take. Piped or with `--no-delay`, it prints escape-free key frames and never waits. It accepts `--help` and exits 2 on unknown views. It reads only the replay key and never writes files, uses the network, or changes terminal modes. Keep synthetic typed text ASCII, fit frames at 48–120 columns, and mark selections without relying on color. Verification and export use Python 3, with no Python packages to install.
