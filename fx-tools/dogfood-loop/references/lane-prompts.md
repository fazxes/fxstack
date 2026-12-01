# Lane Prompts

Use lanes as independent pressure surfaces. Keep prompts short enough that the
subagent actually runs the product instead of writing a plan.

## UI Terminal Lane

Focus on transcript, scrollback, render, resize, slash menus, skills/model
pickers, approval modals, interrupts, clear/redraw, and replay. Always inspect
the full scrollback capture as well as the viewport.

Minimum variation:

- sizes around `160x48`, `120x36`, `88x24`, `72x16`, `60x12`, and one narrow
  size if the user has not excluded narrow-terminal issues;
- short prompts, long streamed output, pasted multi-line input;
- `/models`, `/skills`, slash picker open/dismiss/select;
- approval shown, resized while shown, accepted and rejected;
- Ctrl+C, Escape, PageUp/PageDown, Ctrl+L.

## Agent Loop Lane

Focus on real coding-agent behavior:

- read/search files, edit a temp file, decline and approve commands;
- trigger short and long tool calls;
- interrupt while streaming or while a tool is pending;
- run session resume and bad-model/credential recovery when safe;
- verify file changes match approved user intent.

## CLI Core DX Lane

Focus on command contracts:

- `help`, `status`, `doctor`, `models`, `sessions`, `background`, `tasks`,
  `permissions`;
- JSON output and redirected stdout/stderr;
- no-key and env-key behavior with isolated `HOME`;
- invalid args and workspace boundary errors;
- release/PR delta behavior from generated `scope/` files.

## PR Or Release Delta Bias

When `scope/merge-prs-since-base.txt` exists, map each merged PR or first-parent
commit into a claim, then bias at least one trial toward falsifying that claim.
Still report unrelated blockers because users care about release stability, not
only the diff's intent.
