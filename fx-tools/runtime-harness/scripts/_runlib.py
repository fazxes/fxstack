#!/usr/bin/env python3
"""Shared validation and serialization helpers for runtime-harness."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1


class HarnessDataError(ValueError):
    """Raised when a runtime-harness artifact violates its schema."""


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise HarnessDataError(f"missing file: {path}") from error
    except json.JSONDecodeError as error:
        raise HarnessDataError(f"invalid JSON in {path}: {error}") from error
    if not isinstance(value, dict):
        raise HarnessDataError(f"expected JSON object in {path}")
    return value


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def integer(value: Any, field: str, origin: str) -> int:
    if isinstance(value, bool):
        raise HarnessDataError(f"{origin}: {field} must be an integer")
    try:
        result = int(value)
    except (TypeError, ValueError) as error:
        raise HarnessDataError(f"{origin}: {field} must be an integer") from error
    return result


def nonempty_string(value: Any, field: str, origin: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HarnessDataError(f"{origin}: {field} must be a non-empty string")
    return value


def parse_event(value: Any, origin: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise HarnessDataError(f"{origin}: event must be a JSON object")
    version = integer(value.get("schema_version"), "schema_version", origin)
    if version != SCHEMA_VERSION:
        raise HarnessDataError(
            f"{origin}: unsupported schema_version {version}; expected {SCHEMA_VERSION}"
        )
    timestamp = integer(value.get("ts_unix_ns"), "ts_unix_ns", origin)
    sequence = integer(value.get("seq"), "seq", origin)
    if timestamp < 0:
        raise HarnessDataError(f"{origin}: ts_unix_ns must be non-negative")
    if sequence < 1:
        raise HarnessDataError(f"{origin}: seq must be at least 1")
    source = nonempty_string(value.get("source"), "source", origin)
    event = nonempty_string(value.get("event"), "event", origin)
    data = value.get("data", {})
    if not isinstance(data, dict):
        raise HarnessDataError(f"{origin}: data must be a JSON object")

    normalized = dict(value)
    normalized.update(
        {
            "schema_version": version,
            "ts_unix_ns": timestamp,
            "seq": sequence,
            "source": source,
            "event": event,
            "data": data,
        }
    )
    return normalized
