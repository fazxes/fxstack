# Attack Catalog

Every attack case must state: applicability, hypothesis or invariant, smallest
realistic perturbation, oracle, timeout or resource bound, required artifact,
cleanup, reproduction command, and disqualifying conditions. An open-ended
"stress it" instruction is not an attack plan.

## Common Case Schema

```text
ID:
Claim IDs:
Class:
Applicable because:
Invariant:
Perturbation:
Command and environment delta:
Timeout/resource bound:
Repeat count and passes:
Oracle:
Fired evidence:
Base result:
Required artifacts:
Cleanup:
Reproduction command:
Disqualifying conditions:
```

## Classes

| Class | When applicable | Smallest realistic perturbation | Required oracle and artifact |
|---|---|---|---|
| Boundary | Length, width, count, path, enum, or state edge changed | Empty, one-before, exact, one-after, maximum practical | Contract assertion plus exact input and output |
| Malformed input | Parser, terminal, JSON, ACP, gateway, config, path | One truncated, reordered, duplicated, invalid, or unknown field/sequence | No crash, no authority escalation, defined error; retain seed and stderr |
| Mutation | Changed conditional, guard, mapping, cleanup, serializer, authority decision | One plausible bounded patch | Relevant test must fail; retain patch, hash, command, exit status |
| Metamorphic | Exact output is hard but equivalent representations exist | Relative/absolute path, replay, repeated operation, semantic-preserving encoding | Declared relation and paired outcomes |
| Ordered failure | Multi-step state, persistence, process, stream | Inject one named failure after a known boundary | Pre-state, failure result, post-state, logs |
| Recovery | Restart, retry, resume, subsequent operation | Restart immediately after the injected boundary | Durable invariant after restart and subsequent operation |
| Cancellation | Worker, command, stream, input, child process | Cancel at one observable in-flight point | Prompt return, child cleanup, no late output or stale state |
| Real binary | User-visible or assembled runtime behavior | Exercise the focused path through `./zig-out/bin/fx` | Transcript, trace, tape, or deterministic output |
| Timeout | Blocking I/O, gateway, subprocess, lock, cleanup | Delay one controlled dependency beyond a bounded limit | Defined timeout, cleanup, no leaked process |
| Resource pressure | Buffer, queue, rendering, stream, startup | Small bounded burst or enforced benchmark | Measured result against a relevant budget |

## Proof The Perturbation Fired

A fault, hook, stub, malformed input, or mutant that never reaches the changed
code produces a green result that looks exactly like a real pass. Before
judging any outcome, retain positive evidence that the perturbation took effect
at the intended boundary:

- hook or boundary failure: its ready signal or trace line;
- stub server or fake dependency: its request log showing the call arrived;
- malformed input: the decoder or parser trace that received it;
- cancellation or timeout: the observed signal, exit status, or timer event;
- mutation: the applied patch in the isolated worktree and a rebuild of that
  tree before the test ran.

Without that evidence, record the case `NOT_RUN` with the reason. It is neither
a pass nor a refutation.

## Base Differential

Run every new or changed test cited as proof, and every real-binary scenario,
against the base commit as well as the head. A test meant to pin new behavior
must fail on base, or the scenario must behave observably differently there. A
test that passes on both does not pin the change; classify it `TEST_GAP`.
Refactors and characterization tests are expected to pass on both; record that
as the declared relation instead of a gap.

Use the run-owned helper. It runs the same command at head, then at base,
inside the isolated worktree, and restores a clean head checkout even when the
command fails, times out, or is interrupted:

```bash
scripts/run-base-differential.sh RUN_DIR LABEL [--timeout SECONDS] \
  [--carry PATH]... [--patch FILE] -- COMMAND [ARG...]
```

COMMAND runs from the worktree root and must include the build, for example
`bash -c 'zig build && cd tests/e2e && bun test foo.test.ts'`. On this Mac, make
it run in a sandbox: `fx-cloud run 'zig build && cd tests/e2e && bun test foo.test.ts'`.
Use `--carry`
for head-only test files such as E2E tests. Fx Zig tests are inline, so the
helper refuses to carry `src/*.zig`: carrying the file would carry the change.
Port only the test block with `--patch`. If that block calls symbols the PR
introduced, it will not compile on base; that failure proves nothing either
way, so use the real-binary scenario or a mutation for the claim.

The summary reports `relation` from exit codes (`pins-change`,
`passes-on-both`, `head-fails`, or `timeout`) and `stdout_same` for output
oracles. When `binary_note` says both sides ran the same `zig-out/bin/fx`, the
base build never happened and the base result is not evidence. Afterward
`zig-out/bin/fx` holds the base build; rebuild before further head experiments.

## Repeat Runs

Run every timing-sensitive case 10 times on the same build with the same
command: cancellation, timeout, concurrency, streaming, process lifecycle, and
terminal input races. Any failure counts, so 9 of 10 is a failure, not a pass.
Record the pass count and keep artifacts for every failing run. Deterministic
cases run once. When a failure appears only under repetition, repeat the same
count on base to tell a race the PR introduced from one that already existed.

## Data-Flow Evidence

A correct final result does not prove the changed code produced it. Code
reading predicts the path; only runtime evidence shows the runtime took it.
For each material claim, name the boundaries where its data changes hands, such
as input decode, parse, permission decision, persistence, protocol message, and
render. Capture the value at each one with traces, persisted state, protocol
transcripts, or stub logs. A right output reached through a bypassed,
duplicated, or fallback path is a finding. `references/fx-test-mechanisms.md`
lists the Fx trace hooks.

## Mutation Policy

Run mutation only in an isolated worktree. Mutate each critical changed
decision at least once, because a single mutant only qualifies the test that
covers that one decision. Each mutant is one plausible patch such as removing a
new guard, inverting a changed condition, changing one enum mapping, skipping
one reset, replacing one error with fallback, or omitting one output field.
Apply and revert mutants one at a time, because stacked patches can mask each
other. Scale the count with the risk tier instead of mutating every changed
line. Record original head, each mutation patch SHA-256, exact test command,
timeout, and result. Revert or remove the disposable worktree through the
run-owned cleanup helper.

A meaningful surviving mutation proves `TEST_GAP`: the cited test does not
distinguish required behavior from the weakened implementation. It does not
automatically prove the unmutated product is defective. Equivalent, uncompiling,
out-of-scope, or unrealistic mutants are disqualified and recorded.

## Metamorphic Relations

Prefer a relation when one exact expected output is unavailable:

- semantic-equivalent paths preserve permission authority;
- replay of the same tape is deterministic;
- retry after a failed durable mutation does not expose attempted state;
- repeated cancellation is idempotent;
- adding irrelevant JSON fields does not alter supported fields;
- text and structured output preserve the same semantic result;
- a subset operation cannot increase authority.

Retain both inputs, both outputs, and the relation assertion.

## Failure And Recovery Discipline

Define steady state first. Prefer existing deterministic hooks over arbitrary
process killing. Check the immediate error, cleanup, restart, retry, and next
operation. Ordered failure tests must preserve boundary name, ready signal,
environment delta, state directory, trace, stdout, stderr, and exit status.

## Reproducer Discipline

Every dynamic failure needs:

- immutable base/head and diff hash;
- exact command, working directory, environment deltas, seed, and timeout;
- stdout, stderr, exit status, trace/tape/render artifacts;
- proof the perturbation fired;
- expected and observed invariant;
- minimized reproducer when practical;
- one-command replay;
- cleanup status.

Without these, classify the lead `RISK_UNVERIFIED`; do not promote it.
