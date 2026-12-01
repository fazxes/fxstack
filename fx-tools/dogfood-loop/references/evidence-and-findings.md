# Evidence And Findings

## Required Artifact Bundle

For interactive UI issues, keep all of these:

- `session.fxtape` from `FX_RECORD`;
- `trace.log` from `FX_TRACE_LOG`;
- `stderr.log`;
- viewport text and ANSI captures;
- full scrollback text and ANSI captures from `tmux capture-pane -S -100000`;
- tmux size/status line;
- the exact lane prompt and final JSON.

For CLI issues, keep the exact command, cwd, environment deltas, exit status,
stdout, stderr, and relevant generated files.

## Repro Prompt Shape

When the user asks for a prompt for another agent, provide:

```text
Reproduce, do not fix.

Checkout:
Head:
Run artifacts:
Tape:
Trace:
Full scrollback:

Observed:
Expected:
Steps:
1. ...

Confirm whether this reproduces on a fresh run, then stop and report artifacts.
```

## Report Gate

Classify findings as:

- `issue`: product behavior is broken and artifact-backed;
- `no_issue`: lane completed meaningful trials with no confirmed blocker;
- `incomplete`: environment, credential, timeout, or artifact failure blocked the lane.

Do not upgrade a visual oddity into a blocker unless it blocks real use, corrupts
state, loses transcript/history, crashes, hangs, or makes approval/tool decisions
unsafe.

## Replay Hints

Prefer the repo's current replay command if it exists. If unsure, report the
`.fxtape` path and the exact binary head so the fixing agent can use the current
replay mechanism.
