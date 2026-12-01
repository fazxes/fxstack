# Fx Dogfood Operator Protocol

Use this protocol after reading the `dogfood-loop` skill and its references. It
adds session continuity and finding adjudication; it does not replace the
engine.

## 1. Resolve The Current Order

The newest user message controls the cycle:

- **Broad latest-main dogfood:** hunt across UI, agent runtime, and CLI/DX.
- **Release dogfood:** compare the previous release tag to the candidate head,
  map merged PRs, and try to falsify each changed behavior.
- **Targeted hunt:** keep most effort on the named subsystem while retaining
  one control lane for unrelated Fx failures.
- **Continue after a finding:** exclude the accepted fingerprint and start a
  fresh cycle.

Record whether the cycle should stop on the first confirmed issue, report and
continue automatically, or run until explicitly stopped. If unspecified, stop
the lanes and report the first confirmed issue.

## 2. Prepare A Fresh Cycle

1. Confirm the repo is `vercel-labs/fx` and read its current `AGENTS.md` and
   `CONTRIBUTING.md`.
2. Preserve the user's dirty checkout. Fetch in the source repo, then let
   `<skill-dir>/scripts/new-run.zsh` create an
   isolated worktree.
3. Record the fetched head SHA before prompts are generated.
4. Build with `zig build`.
5. Initialize `<run-root>/operator-state.md` from the asset in this skill.
6. Carry accepted skips forward as precise fingerprints, not broad feature
   exclusions.
7. Copy assets/scenario-book.md into the run root. Freeze the exact driver,
   driver SHA-256, provider/model, credential preflight, evidence paths,
   correlated oracle, and cleanup owner for every P0 row before launching a
   lane. The operator launches each driver directly and waits for its process
   result. Re-hash the driver after execution; changed driver bytes invalidate
   the evidence.

An accepted fingerprint contains the visible symptom, minimum trigger, affected
surface, and head where it was seen. For example, skip "Ctrl-O return clears
inline transcript after an approval at 80x24", not "transcript bugs".

If the user asks for the cheapest model, inspect locally available models and
choose the cheapest one that can operate tools. Do not claim a globally
cheapest model from memory. Otherwise preserve the user's explicit model and
reasoning choice; use the `dogfood-loop` defaults only when none was given.

## 3. Choose Complementary Lanes

Use up to three lanes:

| Lane | Main pressure |
| --- | --- |
| UI/terminal | Composer, transcript, full scrollback, viewer, approvals, interrupts, alternate/inline transitions, and resizes |
| Agent/runtime | Multi-turn work, tool calls, command duration, auto mode, model changes, resume, cancellation, errors, and loops |
| CLI/core/DX | Commands, JSON output, sessions, permissions, isolated HOME, invalid input, background work, and filesystem state |

For release-delta work, replace a broad lane with a targeted PR-claim lane when
that gives better coverage. Prompts should ask the lane to use Fx, preserve
artifacts, and return structured status. They should not ask it to inspect
source and guess.

The generated run-lane.zsh is an analysis boundary. A lane never calls it,
loop-lanes.zsh, codex, codex exec, or a frozen driver. If a scenario needs a
helper, the operator writes, hashes, launches, and awaits it before starting an
analysis lane. The lane receives completed immutable evidence only.

Rotate task shape across cycles:

- many short turns, then a long composer message;
- short, long, failing, and interrupted tool calls;
- clean session, resumed session, and stale/error state;
- large, normal, small, and moderately constrained terminals;
- keyboard navigation, slash commands, approvals, and transcript/viewer modes;
- real coding work that reads, edits, and validates files.

Avoid repeatedly driving an already accepted failure just because it is easy to
reproduce.

## 4. Monitor Live Work

Maintain a table in `operator-state.md` with lane, process/session identifier,
tmux session, artifact root, and status. About every 30 seconds:

1. Check whether each lane and tmux session is alive.
2. Capture the current viewport for orientation.
3. Periodically capture full plain and ANSI scrollback.
4. Inspect trace and stderr growth for panic, invariant, fatal, overflow,
   assertion, stuck-turn, permission, or rendering signals.
5. Read lane progress without relying on the lane's final classification.
6. Restart a lane that completed harmlessly if the stop condition still calls
   for continued dogfood.

Do not wait on a dead process. Do not leave an unresolved running command at the
end of a task.

## 5. Adjudicate Findings

### Artifact test

The report needs either a deterministic command or a replayable bundle. For an
interactive UI issue, expect:

- `.fxtape` with input recording enabled;
- trace log and stderr/stdout when available;
- viewport capture;
- complete plain and ANSI scrollback;
- terminal dimensions and exact input sequence;
- repo, head SHA, run root, worktree, and tmux session.

Missing one source does not automatically reject the candidate if the remaining
evidence is decisive, but disclose the gap.

### Product attribution test

Ask:

1. Did Fx produce the wrong state, or did the model merely say something wrong?
2. Does the persisted transcript contain the content while the renderer hides
   it, or was the content never stored?
3. Is the observed terminal state caused by tmux capture semantics rather than
   Fx?
4. Does the behavior survive a fresh session and an independent reproduction?
5. Is it already an exact accepted skip?

Classify the first divergence before reporting:

- fx: accepted input, execution, checkpoint, rendering, or cleanup differs from
  its contract;
- model: the provider generated wrong arguments, skipped work, or emitted a new
  duplicate call while fx recorded it faithfully;
- environment: credentials, provider availability, host dependencies, or
  external limits prevented the trial;
- harness: the driver, oracle, isolation, timing, or capture procedure changed
  or misread the flow;
- unknown: evidence is insufficient, so reproduce before reporting.

Only fx-attributed, independently reproduced behavior becomes a confirmed
product finding.

### Current-head test

Run `git fetch` and compare the candidate SHA with current `origin/main`.
Reproduce on current main when:

- main moved after the cycle began;
- a matching fix merged;
- the failure is timing-sensitive and the initial evidence is ambiguous.

Keep the original evidence even when current main no longer reproduces.

### PR and issue test

Search GitHub by:

- exact invariant or error string;
- user-visible symptom;
- subsystem and command name;
- relevant merged PR title or changed behavior.

Report `matching open PR`, `matching merged PR`, `matching issue`, or `no
matching PR/issue found`. Include links or numbers when available. Do not
silently suppress an issue merely because a PR may address it; state whether
the candidate head contains that PR.

### Distinctness test

Treat a candidate as distinct when it has a different user-visible impact,
minimum trigger, state transition, or owning subsystem. A new stack trace alone
does not make the same visible bug distinct. Conversely, a shared rendering
area does not make data loss and harmless spacing the same issue.

## 6. Handoff And Continue

For a confirmed issue:

1. Capture all owned interactive sessions.
2. Preserve the run root and evidence checkout.
3. Stop other owned dogfood lanes if the configured stop condition is
   first-issue.
4. Fill the finding report asset without speculative fixes.
5. Wait for the user's next command unless report-and-continue was explicit.

When the user accepts the issue and says to move on:

1. Add the exact fingerprint to the accepted-skip table.
2. Keep the old run untouched for replay.
3. Fetch the requested ref.
4. Create a new run and worktree.
5. Carry the accepted fingerprints into the new run's `known-skips.md`.
6. Start fresh complementary lanes.
7. Continue monitoring until the next distinct confirmed issue.

If a fix later lands, preserve the skip in historical state but disable it for
the targeted verification cycle. A recurrence on the fixed head is reportable.

## 7. Failure Handling

- **Lane crashes without Fx evidence:** classify the lane as incomplete,
  restart it, and do not report an Fx issue.
- **Recording fails:** preserve other evidence, repair the launch procedure,
  and rerun before reporting a replay-dependent UI issue.
- **Only a viewport exists:** capture full scrollback before cleanup or rerun.
- **Auth or gateway outage:** separate environment failure from Fx handling;
  report Fx only if its response is itself broken.
- **Main changes repeatedly:** pin and report the exact tested SHA; recheck once
  on the newest fetched SHA before claiming a current-main blocker.
- **Known issue dominates every lane:** narrow the skip fingerprint and change
  prompts, dimensions, and feature surfaces instead of ending the cycle.
