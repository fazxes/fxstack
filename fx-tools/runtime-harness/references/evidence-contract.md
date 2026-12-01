# Evidence Contract

## Event schema

Write one JSON object per line under `events/*.ndjson`:

```json
{
  "schema_version": 1,
  "ts_unix_ns": "1783805747481000000",
  "source": "gateway",
  "seq": 3,
  "event": "tool_response_sent",
  "phase": "agent-step",
  "operation_id": "turn-1",
  "parent_id": "request-1",
  "pid": 1234,
  "data": { "tool": "run_command" }
}
```

Required fields are `schema_version`, `ts_unix_ns`, `source`, `seq`, `event`, and
object-valued `data`. Encode nanoseconds as a decimal string because JSON numbers cannot
represent them safely. Increase `seq` independently for each source, and give concurrent
producers distinct source names across the entire run.

Use `window_start_ns` and `window_end_ns` when sampling is not instantaneous. A sample
inside a time window proves that the state existed during that observation, not at one
exact nanosecond.

## Ordering claims

Use evidence in this order:

1. Per-source sequence proves local observation order.
2. Operation and parent IDs prove producer-consumer relationships.
3. Request IDs, PIDs, tool-call IDs, frame IDs, and session IDs correlate systems.
4. Cross-source timestamps approximate global order.

Do not infer causality from timestamps alone. When events tie or sampling windows overlap,
label their order ambiguous. The merger sets `cross_source_timestamp_tie=true` on tied
events; this is a warning, not an ordering decision.

## Required run artifacts

```text
manifest.json
request.md
harness.ts
events/*.ndjson
timeline.jsonl
timeline.tsv
timeline-summary.json
report.md
artifacts/commands.txt
artifacts/binary.sha256
artifacts/baseline.txt
artifacts/cleanup.txt
instrumentation/manifest.json
```

When temporary instrumentation is used, also retain
`instrumentation/instrumentation.diff` and `artifacts/instrumented.txt`.

`commands.txt` contains exact commands and inputs. `binary.sha256` identifies the built
binary. `cleanup.txt` states which processes, tmux sessions, servers, and worktrees remain.

## Evidence labels

- **Observed:** directly present in an event, screen, process sample, payload, or file.
- **Source-supported inference:** source plus runtime evidence establishes the conclusion.
- **Hypothesis:** plausible but not proven; name the missing probe.

Do not promote a hypothesis to root cause or extension contract.
