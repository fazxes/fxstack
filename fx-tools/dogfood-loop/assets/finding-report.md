# Confirmed Fx Finding

Found a distinct issue on latest main `<short-sha>`.

## `<Concise user-visible title>`

- **Area:** `<UI | runtime | agent loop | session | CLI | filesystem | other>`
- **Severity:** `<blocker | high | medium | low>`
- **Head:** `<full SHA and ref>`
- **Run:** `<absolute run-root path>`
- **Actual:** `<what Fx did>`
- **Expected:** `<what a user reasonably expects>`
- **Impact:** `<blocked workflow, lost state, misleading UI, crash, hang, etc.>`
- **Distinctness:** `<why this is not an accepted known issue>`
- **PR/issue check:** `<matching PR/issue with number/link, or none found>`

### Reproduction

1. `<exact setup, including terminal dimensions>`
2. `<exact launch command or generated helper>`
3. `<exact user input/tool/approval/resize sequence>`
4. `<observable failure>`

For a UI issue, show the relevant before/after shape:

```text
EXPECTED                              ACTUAL
<small ASCII representation>          <small ASCII representation>
```

### Evidence

- **Tmux session:** `<owned session name>`
- **Tape:** `<absolute .fxtape path>`
- **Trace:** `<absolute trace path>`
- **Stderr/stdout:** `<absolute paths or unavailable>`
- **Viewport:** `<absolute path>`
- **Full scrollback, plain:** `<absolute path>`
- **Full scrollback, ANSI:** `<absolute path>`
- **Independent repro:** `<session/run and result>`
- **Evidence gap:** `<none, or clearly state what is missing>`

### Repro-Only Prompt

```text
Reproduce this Fx issue. Do not fix it and do not modify product source.

Repository: <absolute repo/worktree path>
Tested head: <full SHA and ref>
Original run: <absolute run-root path>
Tape: <absolute .fxtape path>
Trace: <absolute trace path>
Full scrollback: <absolute path>
Terminal: <columns>x<rows>

Observed:
<concise actual behavior>

Expected:
<concise expected behavior>

Steps:
1. <step>
2. <step>
3. <step>

First inspect the supplied evidence. Then reproduce in a fresh recorded tmux
session on the stated head, using the same dimensions and inputs. Capture the
tape, trace, stderr, viewport, and complete scrollback. Confirm whether it
reproduces, report the new artifact paths and exact head, then stop. Do not
propose or implement a fix.
```
