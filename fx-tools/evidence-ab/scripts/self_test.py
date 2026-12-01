#!/usr/bin/env python3
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("validator", ROOT / "scripts" / "validate_experiment.py")
assert SPEC and SPEC.loader
validator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validator)


def read(name: str) -> dict:
    return json.loads((ROOT / "assets" / name).read_text())


def check(label: str, condition: bool) -> None:
    if not condition:
        raise AssertionError(label)


def material_contract() -> dict:
    contract = read("experiment-contract.json")
    contract["experiment_id"] = "self-test"
    contract["active_worktree"] = "/tmp/fx-active"
    contract["a"]["sha"] = "1" * 40
    contract["a"]["source_path"] = "/tmp/fx-a"
    contract["b"]["base_sha"] = "1" * 40
    contract["b"]["source_path"] = "/tmp/fx-b"
    contract["comparability"]["fixture_path"] = "/tmp/fixture"
    contract["comparability"]["fixture_sha256"] = "2" * 64
    contract["comparability"]["environment_fingerprint"] = "darwin-arm64"
    contract["comparability"]["machine_comparability_reason"] = "same machine"
    contract["comparability"]["execution_order_reason"] = "alternates thermal order"
    contract["requirements"]["behavior_map_path"] = "/tmp/map.md"
    contract["requirements"]["behavior_map_sha256"] = "3" * 64
    contract["artifacts"]["root"] = "/tmp/fx-run"
    return contract


def material_decision() -> dict:
    decision = read("decision.json")
    decision["experiment_id"] = "self-test"
    decision["contract_sha256"] = "4" * 64
    decision["treatment_diff_path"] = "/tmp/treatment.diff"
    decision["treatment_diff_sha256"] = "5" * 64
    decision["comparison_basis"] = "all hard gates and declared metrics"
    decision["evidence_paths"] = ["/tmp/report.md"]
    return decision


def main() -> int:
    contract = material_contract()
    check("valid contract template", validator.validate_contract(contract) == [])

    check("unresolved contract rejected", validator.validate_contract(read("experiment-contract.json")) != [])

    same_path = copy.deepcopy(contract)
    same_path["b"]["source_path"] = same_path["a"]["source_path"]
    check("same A/B path rejected", any("must differ" in error for error in validator.validate_contract(same_path)))

    changed_base = copy.deepcopy(contract)
    changed_base["b"]["base_sha"] = "6" * 40
    check("base drift rejected", any("must equal" in error for error in validator.validate_contract(changed_base)))

    active_path = copy.deepcopy(contract)
    active_path["a"]["source_path"] = active_path["active_worktree"]
    check("active worktree reuse rejected", any("active worktree" in error for error in validator.validate_contract(active_path)))

    fixed_order = copy.deepcopy(contract)
    fixed_order["comparability"]["execution_order"] = "fixed-explained"
    fixed_order["comparability"].pop("execution_order_reason")
    check("unexplained fixed order rejected", any("execution_order_reason" in error for error in validator.validate_contract(fixed_order)))

    decision = material_decision()
    check("valid incomplete template", validator.validate_decision(decision) == [])

    false_win = copy.deepcopy(decision)
    false_win["verdict"] = "B_WINS"
    check("unrun B win rejected", any("requires every hard gate" in error for error in validator.validate_decision(false_win)))

    safe_win = copy.deepcopy(decision)
    safe_win["verdict"] = "B_WINS"
    safe_win["hard_gate_results"][0]["status"] = "PASS"
    check("zero-run B win rejected", any("positive run" in error for error in validator.validate_decision(safe_win)))
    safe_win["a"]["runs"] = 1
    safe_win["b"]["runs"] = 1
    safe_win["b"]["strict_successes"] = 1
    check("valid B win", validator.validate_decision(safe_win) == [])

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        contract_path = root / "contract.json"
        diff_path = root / "treatment.diff"
        report_path = root / "report.md"
        diff_path.write_text("treatment\n")
        report_path.write_text("evidence\n")
        contract_bytes = (json.dumps(contract, sort_keys=True) + "\n").encode()
        contract_path.write_bytes(contract_bytes)
        safe_win["contract_sha256"] = hashlib.sha256(contract_bytes).hexdigest()
        safe_win["treatment_diff_path"] = str(diff_path)
        safe_win["treatment_diff_sha256"] = hashlib.sha256(diff_path.read_bytes()).hexdigest()
        safe_win["evidence_paths"] = [str(report_path)]
        check(
            "contract-bound decision remains valid",
            validator.validate_decision(
                safe_win,
                contract,
                hashlib.sha256(contract_bytes).hexdigest(),
            ) == [],
        )
    print("PASS: 11 evidence-ab self-tests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
