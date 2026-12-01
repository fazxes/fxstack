# Known Gotchas

## Do Not Lose Artifacts

If Fx exits, capture the tmux pane before killing the session. If the tape exists
but input frames look incomplete, keep the tape anyway and pair it with full
scrollback plus trace logs.

## Skip Discipline

Only skip issues that the user accepted for this run. A previous run's known bug
is a hint, not authority. Copy it into `known-skips.md` with the user's wording
before excluding it.

## UI Evidence

Transcript and scrollback bugs often sit above the visible tmux pane. Treat "I
looked at the viewport" as insufficient. Use `capture-tmux.zsh` and inspect the
`full-scrollback` files.

## Model And Cost

Use the user-specified model and reasoning first. If they ask for the cheapest
model, use the cheapest locally available Codex model that can run tools, and
set reasoning low. Do not claim a current global cheapest model from memory.

Cheaper-model mistakes are not automatically fx findings. Compare the model's
exact issued arguments with fx's accepted call, execution record, checkpoint,
and physical effects. A wrong path or a newly emitted duplicate call is model
behavior unless fx altered, lost, or replayed the request.

## Frozen Drivers

Do not ask a lane agent to create its own harness for a frozen scenario. In one
observed failure, lanes recursively launched run-lane.zsh, copied the wrong
credential, and replaced the intended provider without noticing. The operator
freezes the executable driver, credential source, output paths, and oracle
before launch.

## Oracle Binding

Do not accept prompt-visible sentinel text as proof the assistant completed.
Pair it with prompt_finish or stream_complete for the correct turn and with the
expected tool-call count. Do not require the sentinel to occupy its own line
unless line placement is the behavior under test.

## Provider Credentials

- Gateway: AI_GATEWAY_API_KEY on the test lane. Launch runs with `~/.local/bin/aig test`, and add `--fx-home` when launching fx directly, because the real `~/.fx` profile pins fx login.
- Codex subscription: ~/.fx/chatgpt-auth.json
- Grok subscription: ~/.fx/grok-auth.json

Run scripts/provider-preflight.zsh before an expensive lane. Treat missing
credentials as an environment block. Credential copies belong in ephemeral
homes outside the retained artifact tree and are removed during cleanup.

## Stop Semantics

The user's wording controls the loop:

- "stop when you find an issue" means stop on the first confirmed issue;
- "report and continue" means preserve artifacts, give the repro prompt, and
  start another cycle;
- "keep monitoring" means inspect active sessions and full scrollback
  periodically, then continue without a final verdict.
