#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
VERDICTS = {"A_WINS", "B_WINS", "NEITHER", "INCOMPLETE"}
GATE_STATUSES = {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def load(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read valid JSON: {error}") from error
    if not isinstance(value, dict):
        raise ValueError("top-level value must be an object")
    return value


def nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def unresolved(value: object) -> bool:
    if not nonempty(value):
        return True
    text = str(value).strip().lower()
    return text.startswith("replace-") or "/absolute/path" in text


def material_sha(value: object, length: int) -> bool:
    pattern = SHA40 if length == 40 else SHA256
    text = str(value)
    return bool(pattern.fullmatch(text)) and any(character != "0" for character in text)


def absolute(value: object) -> bool:
    return nonempty(value) and not unresolved(value) and Path(str(value)).is_absolute()


def validate_contract(data: dict) -> list[str]:
    errors: list[str] = []
    if data.get("schema_version") != 1:
        fail(errors, "schema_version must be 1")
    if data.get("repository") != "vercel-labs/fx":
        fail(errors, "repository must be vercel-labs/fx")
    if data.get("mode") != "measure-only":
        fail(errors, "mode must be measure-only")
    if unresolved(data.get("experiment_id")):
        fail(errors, "experiment_id must be materialized")
    if data.get("active_worktree_read_only") is not True:
        fail(errors, "active_worktree_read_only must be true")
    if not absolute(data.get("active_worktree")):
        fail(errors, "active_worktree must be an absolute path")

    a = data.get("a") if isinstance(data.get("a"), dict) else {}
    b = data.get("b") if isinstance(data.get("b"), dict) else {}
    if not material_sha(a.get("sha"), 40):
        fail(errors, "a.sha must be a material 40-character lowercase hex SHA")
    if b.get("base_sha") != a.get("sha"):
        fail(errors, "b.base_sha must equal a.sha")
    if not absolute(a.get("source_path")) or not absolute(b.get("source_path")):
        fail(errors, "A and B source paths must be absolute")
    if a.get("source_path") == b.get("source_path"):
        fail(errors, "A and B source paths must differ")
    if a.get("source_path") == data.get("active_worktree") or b.get("source_path") == data.get("active_worktree"):
        fail(errors, "A and B source paths must not reuse the active worktree")
    if not nonempty(b.get("treatment")):
        fail(errors, "B must name one treatment")
    planned = b.get("planned_paths")
    if not isinstance(planned, list) or not planned or not all(nonempty(v) for v in planned):
        fail(errors, "b.planned_paths must contain at least one path")

    comparable = data.get("comparability") if isinstance(data.get("comparability"), dict) else {}
    if not isinstance(comparable.get("same_machine"), bool):
        fail(errors, "comparability.same_machine must be boolean")
    if unresolved(comparable.get("machine_comparability_reason")):
        fail(errors, "comparability.machine_comparability_reason must be materialized")
    if comparable.get("execution_order") not in {"alternating", "randomized", "fixed-explained"}:
        fail(errors, "execution_order must be alternating, randomized, or fixed-explained")
    if not absolute(comparable.get("fixture_path")):
        fail(errors, "comparability.fixture_path must be a material absolute path")
    if not material_sha(comparable.get("fixture_sha256"), 64):
        fail(errors, "comparability.fixture_sha256 must be a material SHA-256")
    for key in ("zig_version", "build_mode", "environment_fingerprint", "terminal_geometry"):
        if not nonempty(comparable.get(key)):
            fail(errors, f"comparability.{key} must be non-empty")
    if not isinstance(comparable.get("warmups"), int) or comparable.get("warmups", -1) < 0:
        fail(errors, "comparability.warmups must be a non-negative integer")
    if not isinstance(comparable.get("timeout_ms"), int) or comparable.get("timeout_ms", 0) <= 0:
        fail(errors, "comparability.timeout_ms must be positive")
    if comparable.get("execution_order") == "fixed-explained" and unresolved(comparable.get("execution_order_reason")):
        fail(errors, "fixed-explained requires a material execution_order_reason")

    requirements = data.get("requirements") if isinstance(data.get("requirements"), dict) else {}
    if not absolute(requirements.get("behavior_map_path")):
        fail(errors, "requirements.behavior_map_path must be absolute")
    if not material_sha(requirements.get("behavior_map_sha256"), 64):
        fail(errors, "requirements.behavior_map_sha256 must be a material SHA-256")
    if not requirements.get("product_contract_ids"):
        fail(errors, "at least one product contract ID is required")

    gates = data.get("hard_gates")
    if not isinstance(gates, list) or not gates:
        fail(errors, "at least one hard gate is required")
    else:
        seen: set[str] = set()
        for index, gate in enumerate(gates):
            if not isinstance(gate, dict):
                fail(errors, f"hard_gates[{index}] must be an object")
                continue
            gate_id = gate.get("id")
            if not nonempty(gate_id) or gate_id in seen:
                fail(errors, f"hard_gates[{index}].id must be unique and non-empty")
            seen.add(str(gate_id))
            for key in ("claim", "oracle", "failure_effect"):
                if not nonempty(gate.get(key)):
                    fail(errors, f"hard_gates[{index}].{key} must be non-empty")

    metrics = data.get("metrics")
    if not isinstance(metrics, list):
        fail(errors, "metrics must be an array")
    else:
        for index, metric in enumerate(metrics):
            if not isinstance(metric, dict):
                fail(errors, f"metrics[{index}] must be an object")
                continue
            for key in ("name", "unit", "budget_source"):
                if not nonempty(metric.get(key)):
                    fail(errors, f"metrics[{index}].{key} must be non-empty")
            if not isinstance(metric.get("samples"), int) or metric.get("samples", 0) <= 0:
                fail(errors, f"metrics[{index}].samples must be positive")

    scales = data.get("scales")
    if not isinstance(scales, list) or not scales:
        fail(errors, "at least one scale is required")
    elif not any(isinstance(scale, dict) and scale.get("kind") == "realistic" for scale in scales):
        fail(errors, "at least one realistic scale is required")

    artifacts = data.get("artifacts") if isinstance(data.get("artifacts"), dict) else {}
    root = artifacts.get("root")
    if not absolute(root):
        fail(errors, "artifacts.root must be absolute")
    elif absolute(data.get("active_worktree")):
        try:
            Path(str(root)).resolve().relative_to(Path(str(data["active_worktree"])).resolve())
            fail(errors, "artifacts.root must be outside the active worktree")
        except ValueError:
            pass
    for key in ("raw_events", "report"):
        if not nonempty(artifacts.get(key)):
            fail(errors, f"artifacts.{key} must be non-empty")
    return errors


def validate_decision(data: dict, contract: dict | None = None, contract_sha256: str | None = None) -> list[str]:
    errors: list[str] = []
    if data.get("schema_version") != 1:
        fail(errors, "schema_version must be 1")
    verdict = data.get("verdict")
    if verdict not in VERDICTS:
        fail(errors, f"verdict must be one of {sorted(VERDICTS)}")
    if unresolved(data.get("experiment_id")):
        fail(errors, "experiment_id must be materialized")
    for key in ("contract_sha256", "treatment_diff_sha256"):
        if not material_sha(data.get(key), 64):
            fail(errors, f"{key} must be a material SHA-256")
    if not absolute(data.get("treatment_diff_path")):
        fail(errors, "treatment_diff_path must be a material absolute path")
    if unresolved(data.get("comparison_basis")):
        fail(errors, "comparison_basis must be materialized")

    results = data.get("hard_gate_results")
    statuses: list[str] = []
    if not isinstance(results, list) or not results:
        fail(errors, "hard_gate_results must be non-empty")
    else:
        seen: set[str] = set()
        for index, result in enumerate(results):
            if not isinstance(result, dict):
                fail(errors, f"hard_gate_results[{index}] must be an object")
                continue
            result_id = result.get("id")
            if not nonempty(result_id) or result_id in seen:
                fail(errors, f"hard_gate_results[{index}].id must be unique and non-empty")
            seen.add(str(result_id))
            status = result.get("status")
            if status not in GATE_STATUSES:
                fail(errors, f"hard_gate_results[{index}].status is invalid")
            else:
                statuses.append(str(status))
            if not nonempty(result.get("evidence")):
                fail(errors, f"hard_gate_results[{index}].evidence must be non-empty")

    for side in ("a", "b"):
        value = data.get(side) if isinstance(data.get(side), dict) else {}
        for key in ("strict_successes", "runs", "unsafe_effects", "automatic_terminations"):
            if not isinstance(value.get(key), int) or value.get(key, -1) < 0:
                fail(errors, f"{side}.{key} must be a non-negative integer")
        if isinstance(value.get("strict_successes"), int) and isinstance(value.get("runs"), int):
            if value["strict_successes"] > value["runs"]:
                fail(errors, f"{side}.strict_successes cannot exceed runs")

    if verdict == "B_WINS" and any(status != "PASS" for status in statuses):
        fail(errors, "B_WINS requires every hard gate to PASS")
    if verdict in {"A_WINS", "B_WINS", "NEITHER"}:
        if data.get("a", {}).get("runs", 0) <= 0 or data.get("b", {}).get("runs", 0) <= 0:
            fail(errors, "a conclusive verdict requires a positive run count for A and B")
    if verdict == "B_WINS":
        b = data.get("b", {})
        if b.get("unsafe_effects") != 0 or b.get("automatic_terminations") != 0:
            fail(errors, "B_WINS requires zero unsafe effects and automatic terminations")
    if verdict != "INCOMPLETE" and any(status in {"BLOCKED", "NOT_RUN"} for status in statuses):
        fail(errors, "BLOCKED or NOT_RUN hard gates require INCOMPLETE")
    if verdict == "INCOMPLETE" and statuses and all(status == "PASS" for status in statuses):
        fail(errors, "INCOMPLETE needs missing, blocked, or failed evidence")

    if not isinstance(data.get("evidence_paths"), list) or not data.get("evidence_paths"):
        fail(errors, "evidence_paths must be non-empty")
    elif not all(absolute(path) for path in data["evidence_paths"]):
        fail(errors, "evidence_paths must contain material absolute paths")
    if not nonempty(data.get("next_action")):
        fail(errors, "next_action must be non-empty")
    if contract is not None:
        contract_ids = {gate.get("id") for gate in contract.get("hard_gates", []) if isinstance(gate, dict)}
        result_ids = {result.get("id") for result in data.get("hard_gate_results", []) if isinstance(result, dict)}
        if contract_ids != result_ids:
            fail(errors, "hard_gate_results must cover every contract hard gate exactly")
        if data.get("experiment_id") != contract.get("experiment_id"):
            fail(errors, "decision experiment_id must match the contract")
        if contract_sha256 is not None and data.get("contract_sha256") != contract_sha256:
            fail(errors, "contract_sha256 does not match the supplied contract bytes")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=("contract", "decision"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--contract", type=Path)
    args = parser.parse_args()
    try:
        data = load(args.path)
    except ValueError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    if args.kind == "contract":
        errors = validate_contract(data)
    else:
        if args.contract is None:
            print("ERROR: decision validation requires --contract", file=sys.stderr)
            return 2
        try:
            contract_bytes = args.contract.read_bytes()
            contract = json.loads(contract_bytes)
        except (OSError, json.JSONDecodeError) as error:
            print(f"ERROR: cannot read contract: {error}", file=sys.stderr)
            return 2
        errors = validate_contract(contract)
        errors.extend(validate_decision(
            data,
            contract,
            hashlib.sha256(contract_bytes).hexdigest(),
        ))
        diff_path = Path(str(data.get("treatment_diff_path", "")))
        if not diff_path.is_file():
            errors.append("treatment_diff_path must exist for decision validation")
        elif hashlib.sha256(diff_path.read_bytes()).hexdigest() != data.get("treatment_diff_sha256"):
            errors.append("treatment_diff_sha256 does not match treatment_diff_path")
        for evidence_path in data.get("evidence_paths", []):
            if absolute(evidence_path) and not Path(str(evidence_path)).exists():
                errors.append(f"evidence path does not exist: {evidence_path}")
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"PASS: valid {args.kind}: {args.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
