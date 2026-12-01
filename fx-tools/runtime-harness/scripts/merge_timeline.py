#!/usr/bin/env python3
"""Merge standardized harness events and Fx trace logs into one timeline."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys
from typing import Any

from _runlib import HarnessDataError, SCHEMA_VERSION, parse_event, write_json


FX_TRACE_PATTERN = re.compile(r"^(-?\d+) \[([^\]]+)\] (.*)$")
EVENT_PATTERN = re.compile(r"(?:^|\s)event=([^\s]+)")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Merge Fx runtime-harness event streams.")
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--events", type=Path, action="append", default=[])
    parser.add_argument("--fx-trace", type=Path, action="append", default=[])
    return parser.parse_args()


def load_ndjson(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        origin = f"{path}:{line_number}"
        try:
            value = json.loads(line)
        except json.JSONDecodeError as error:
            raise HarnessDataError(f"{origin}: invalid JSON: {error}") from error
        event = parse_event(value, origin)
        event["origin"] = origin
        events.append(event)
    return events


def load_fx_trace(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    sequences: Counter[str] = Counter()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        match = FX_TRACE_PATTERN.match(line)
        if not match:
            continue
        timestamp_ms, scope, message = match.groups()
        source = f"fx:{path.stem}:{scope}"
        sequences[source] += 1
        event_match = EVENT_PATTERN.search(message)
        events.append(
            {
                "schema_version": SCHEMA_VERSION,
                "ts_unix_ns": int(timestamp_ms) * 1_000_000,
                "source": source,
                "seq": sequences[source],
                "event": event_match.group(1) if event_match else "log",
                "phase": "fx-trace",
                "data": {"message": message},
                "origin": f"{path}:{line_number}",
            }
        )
    return events


def tsv_text(value: Any) -> str:
    return str(value).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def main() -> int:
    args = parse_args()
    run_dir = args.run_dir.expanduser().resolve()
    event_paths = [path.expanduser().resolve() for path in args.events]
    if not event_paths:
        event_paths = sorted((run_dir / "events").glob("*.ndjson"))
    trace_paths = [path.expanduser().resolve() for path in args.fx_trace]

    events: list[dict[str, Any]] = []
    for path in event_paths:
        events.extend(load_ndjson(path))
    for path in trace_paths:
        events.extend(load_fx_trace(path))
    if not events:
        raise HarnessDataError("no runtime events were found")

    warnings: list[str] = []
    by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        by_source[event["source"]].append(event)
    for source, source_events in by_source.items():
        seen_sequences: set[int] = set()
        for event in sorted(source_events, key=lambda item: item["seq"]):
            sequence = event["seq"]
            if sequence in seen_sequences:
                raise HarnessDataError(f"duplicate sequence for {source}: {sequence}")
            seen_sequences.add(sequence)
        ordered = sorted(source_events, key=lambda item: item["seq"])
        for previous, current in zip(ordered, ordered[1:]):
            if current["ts_unix_ns"] < previous["ts_unix_ns"]:
                warnings.append(
                    f"{source}: timestamp regressed between seq {previous['seq']} and {current['seq']}"
                )

    events.sort(key=lambda item: (item["ts_unix_ns"], item["source"], item["seq"]))
    tied_timestamps: dict[int, set[str]] = defaultdict(set)
    for event in events:
        tied_timestamps[event["ts_unix_ns"]].add(event["source"])
    ambiguous_timestamps = {
        timestamp for timestamp, sources in tied_timestamps.items() if len(sources) > 1
    }
    if ambiguous_timestamps:
        warnings.append(
            f"{len(ambiguous_timestamps)} cross-source timestamp ties require causal IDs or explicit edges"
        )
    origin_ns = events[0]["ts_unix_ns"]
    timeline: list[dict[str, Any]] = []
    for rank, event in enumerate(events, 1):
        entry = dict(event)
        entry["rank"] = rank
        entry["relative_ms"] = round((event["ts_unix_ns"] - origin_ns) / 1_000_000, 3)
        entry["cross_source_timestamp_tie"] = event["ts_unix_ns"] in ambiguous_timestamps
        entry["ts_unix_ns"] = str(event["ts_unix_ns"])
        timeline.append(entry)

    jsonl_path = run_dir / "timeline.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as handle:
        for entry in timeline:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")

    columns = (
        "rank",
        "relative_ms",
        "ts_unix_ns",
        "source",
        "seq",
        "event",
        "phase",
        "operation_id",
        "parent_id",
        "cross_source_timestamp_tie",
        "data",
        "origin",
    )
    with (run_dir / "timeline.tsv").open("w", encoding="utf-8") as handle:
        handle.write("\t".join(columns) + "\n")
        for entry in timeline:
            row = []
            for column in columns:
                value = entry.get(column, "")
                if column == "data":
                    value = json.dumps(value, sort_keys=True)
                row.append(tsv_text(value))
            handle.write("\t".join(row) + "\n")

    write_json(
        run_dir / "timeline-summary.json",
        {
            "schema_version": SCHEMA_VERSION,
            "event_count": len(timeline),
            "source_counts": dict(sorted(Counter(item["source"] for item in events).items())),
            "first_ts_unix_ns": str(events[0]["ts_unix_ns"]),
            "last_ts_unix_ns": str(events[-1]["ts_unix_ns"]),
            "duration_ms": round((events[-1]["ts_unix_ns"] - origin_ns) / 1_000_000, 3),
            "event_files": [str(path) for path in event_paths],
            "fx_trace_files": [str(path) for path in trace_paths],
            "warnings": warnings,
        },
    )
    print(f"merged {len(timeline)} events from {len(by_source)} sources")
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (HarnessDataError, FileNotFoundError) as error:
        print(f"merge_timeline: {error}", file=sys.stderr)
        raise SystemExit(1) from error
