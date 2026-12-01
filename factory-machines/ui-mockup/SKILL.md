---
name: ui-mockup
description: "Make a safe, standalone shell preview of a terminal, CLI, or TUI screen before it is built, so people can judge the design. Use to sketch, prototype, preview, or share how a screen, menu, wizard, or settings view will look, and when architect shows the person each design of a feature that changes what they see."
---

# UI mockup

Turn a UI idea or an existing terminal screen into one shell file that prints its states and exits. It imports no product code and does nothing.

The file must:

- run with POSIX `sh` and `printf`, with no install;
- print the main view with no arguments, each state by name, every state with `all`, and help with `--help`, and exit 2 on an unknown view;
- never read input, prompt, use the network, write files, clear the screen, or change terminal modes; controls are labels only;
- use color only on a TTY with `NO_COLOR` unset, so plain or piped output has no escape bytes;
- follow `COLUMNS`, kept between 48 and 120, and clip long values instead of overflowing;
- show realistic content in `all`, so people can judge hierarchy, spacing, alignment, warnings, empty states, and controls.

1. Start from the real screen when one exists, and read its render code. For a new idea, pick a small set of states, unless a missing decision changes the design.
2. Put the file outside the product: `docs/<feature>-ui-preview.sh` in the workspace, or architect's scratch folder for a design.
3. Make a new file with `<skill folder>/scripts/new-mockup.sh <file.sh>`; it never overwrites one. Replace its views and data, and keep its width, style, layout, routing, and error helpers.
4. Check it with `<skill folder>/scripts/verify-mockup.sh <file.sh> <view> [<view> ...]`, naming every view.
5. Look at `all` at a normal and a narrow width yourself; the check cannot judge hierarchy or taste.
6. Hand off the file path and the exact commands for `all` and each view.

Keep the product's look in static data. Prefer white space to boxes, align repeated fields, put controls below a divider, and use one visual style across related screens, so `all` shows any drift. Include only states that answer a design question, with plausible data and one long value when clipping matters. Avoid `echo -e`, Bash-only syntax, `read`, `clear`, and `stty`: they break the file on other machines or fake a TUI.
