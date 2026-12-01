#!/usr/bin/env python3
"""Validate an Fx behavior-map handoff before Agent 2 consumes it."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


REQUIRED_HEADINGS = [
    "## 1. Scope identity and freshness",
    "## 2. Independent requirements",
    "## 3. Assumptions, contradictions, and unknowns",
    "## 4. Impact-cone summary",
    "## 5. Changed-artifact ledger",
    "## 6. Product and compatibility surface inventory",
    "## 7. Intent versus implementation discrepancies",
    "## 8. Actor/data/lifecycle graph",
    "## 9. Shared-ownership edges",
    "## 10. Risk flags by product surface",
    "## 11. Downstream test guidance",
    "## 12. Open design questions",
    "## 13. Agent 2 execution priority",
    "## 14. Handoff metadata",
]

ID_RE = re.compile(r"\b([PVX]\d+)\b")
UNRESOLVED_RE = re.compile(r"\{\{[^}\n]+\}\}|\[\[FILL:")
MIXED_RE = re.compile(
    r"MIXED:\s*([P]\d+)=(YES|NO|UNKNOWN)"
    r"(?:\s*;\s*([P]\d+)=(YES|NO|UNKNOWN))+"
)


def clean_cell(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == "`" and value[-1] == "`":
        value = value[1:-1].strip()
    return value


def subsection(text: str, heading: str, level: int) -> str:
    marker = re.compile(rf"^{re.escape(heading)}\s*$", re.MULTILINE)
    match = marker.search(text)
    if not match:
        return ""
    next_heading = re.compile(rf"^#{{1,{level}}}\s+", re.MULTILINE)
    following = next_heading.search(text, match.end())
    end = following.start() if following else len(text)
    return text[match.end() : end]


def markdown_table(section: str, required_header: str) -> tuple[list[str], list[list[str]]]:
    lines = [line.strip() for line in section.splitlines() if line.strip().startswith("|")]
    for index, line in enumerate(lines):
        cells = [clean_cell(cell) for cell in line.strip("|").split("|")]
        if required_header not in cells:
            continue
        if index + 1 >= len(lines):
            return cells, []
        rows: list[list[str]] = []
        for raw in lines[index + 2 :]:
            row = [clean_cell(cell) for cell in raw.strip("|").split("|")]
            if len(row) == len(cells):
                rows.append(row)
        return cells, rows
    return [], []


def defined_ids(text: str, heading: str, prefix: str) -> tuple[list[str], list[str]]:
    body = subsection(text, heading, 3)
    ids = re.findall(rf"^\|\s*({prefix}\d+)\s*\|", body, re.MULTILINE)
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    return ids, duplicates


def validate_text(text: str, changed_files: list[str] | None = None) -> list[str]:
    errors: list[str] = []

    if not re.search(r"^# Fx Behavior Map:", text, re.MULTILINE):
        errors.append("missing '# Fx Behavior Map:' title")

    for heading in REQUIRED_HEADINGS:
        if not re.search(rf"^{re.escape(heading)}\s*$", text, re.MULTILINE):
            errors.append(f"missing required heading: {heading}")

    unresolved = sorted(set(UNRESOLVED_RE.findall(text)))
    if unresolved:
        errors.append("unresolved template token or FILL marker remains")

    definitions: dict[str, set[str]] = {}
    for prefix, heading in (
        ("P", "### Product contracts"),
        ("V", "### Verification mandates"),
        ("X", "### Exploratory boundaries"),
    ):
        ids, duplicates = defined_ids(text, heading, prefix)
        definitions[prefix] = set(ids)
        if duplicates:
            errors.append(f"duplicate {prefix} definitions: {', '.join(duplicates)}")

    if not definitions["P"]:
        errors.append("at least one P# product contract is required")

    all_defined = set().union(*definitions.values())
    referenced = set(ID_RE.findall(text))
    undefined = sorted(referenced - all_defined)
    if undefined:
        errors.append(f"undefined requirement references: {', '.join(undefined)}")

    surface_section = subsection(
        text, "## 6. Product and compatibility surface inventory", 2
    )
    headers, rows = markdown_table(surface_section, "Agreement by claim")
    if not headers or not rows:
        errors.append("surface inventory must contain at least one data row")
    else:
        agreement_index = headers.index("Agreement by claim")
        claims_index = headers.index("Product claims") if "Product claims" in headers else -1
        surface_index = headers.index("Surface") if "Surface" in headers else -1
        contradicted: set[str] = set()
        for row in rows:
            agreement = row[agreement_index]
            surface = row[surface_index] if surface_index >= 0 else "<unknown>"
            claim_ids = set(ID_RE.findall(row[claims_index])) if claims_index >= 0 else set()
            if not claim_ids:
                errors.append(f"surface '{surface}' has no P# product claim")
            elif not claim_ids.issubset(definitions["P"]):
                bad = sorted(claim_ids - definitions["P"])
                errors.append(f"surface '{surface}' references undefined claims: {', '.join(bad)}")

            if agreement in {"YES", "UNKNOWN"}:
                continue
            if agreement == "NO":
                contradicted.update(claim_ids)
                continue
            if not MIXED_RE.fullmatch(agreement):
                errors.append(
                    f"surface '{surface}' has invalid agreement '{agreement}'; "
                    "use YES, NO, UNKNOWN, or 'MIXED: P1=YES; P2=UNKNOWN'"
                )
                continue
            pairs = re.findall(r"(P\d+)=(YES|NO|UNKNOWN)", agreement)
            pair_ids = {item for item, _ in pairs}
            statuses = {status for _, status in pairs}
            if len(pair_ids) < 2 or len(statuses) < 2:
                errors.append(f"surface '{surface}' has unexplained MIXED agreement")
            if not pair_ids.issubset(claim_ids):
                errors.append(f"surface '{surface}' MIXED agreement names claims not mapped to it")
            contradicted.update(item for item, status in pairs if status == "NO")

        discrepancy_section = subsection(
            text, "## 7. Intent versus implementation discrepancies", 2
        )
        discrepancy_headers, discrepancy_rows = markdown_table(
            discrepancy_section, "Product claim"
        )
        discrepancy_ids: set[str] = set()
        if discrepancy_headers:
            claim_index = discrepancy_headers.index("Product claim")
            for row in discrepancy_rows:
                discrepancy_ids.update(ID_RE.findall(row[claim_index]))
        missing_discrepancies = sorted(contradicted - discrepancy_ids)
        if missing_discrepancies:
            errors.append(
                "contradicted claims missing from discrepancy table: "
                + ", ".join(missing_discrepancies)
            )

    guidance = subsection(text, "## 11. Downstream test guidance", 2)
    product_body = subsection(guidance, "### Product-contract assertions", 3)
    verification_body = subsection(guidance, "### Required verification evidence", 3)
    exploratory_body = subsection(guidance, "### Exploratory probes", 3)

    product_headers, product_rows = markdown_table(product_body, "Product claim")
    product_guidance = set()
    if product_headers:
        index = product_headers.index("Product claim")
        for row in product_rows:
            product_guidance.update(ID_RE.findall(row[index]))
    missing_product_guidance = sorted(definitions["P"] - product_guidance)
    if missing_product_guidance:
        errors.append(
            "P# claims missing product-contract guidance: "
            + ", ".join(missing_product_guidance)
        )

    verification_headers, verification_rows = markdown_table(
        verification_body, "Verification ID"
    )
    verification_guidance = set()
    if verification_headers:
        index = verification_headers.index("Verification ID")
        for row in verification_rows:
            verification_guidance.update(ID_RE.findall(row[index]))
    missing_verification = sorted(definitions["V"] - verification_guidance)
    if missing_verification:
        errors.append(
            "V# mandates missing required-evidence guidance: "
            + ", ".join(missing_verification)
        )

    exploratory_headers, exploratory_rows = markdown_table(
        exploratory_body, "Exploratory ID"
    )
    exploratory_guidance = set()
    if exploratory_headers:
        id_index = exploratory_headers.index("Exploratory ID")
        authority_index = exploratory_headers.index("Expected-result authority")
        for row in exploratory_rows:
            ids = set(ID_RE.findall(row[id_index]))
            exploratory_guidance.update(ids)
            if row[authority_index] != "OBSERVE":
                errors.append(
                    f"exploratory probe {row[id_index]} must use OBSERVE authority"
                )
    missing_exploratory = sorted(definitions["X"] - exploratory_guidance)
    if missing_exploratory:
        errors.append(
            "X# boundaries missing exploratory guidance: "
            + ", ".join(missing_exploratory)
        )

    questions = subsection(text, "## 12. Open design questions", 2)
    question_headers, question_rows = markdown_table(questions, "Classification")
    if question_headers:
        class_index = question_headers.index("Classification")
        affected_index = question_headers.index("Affected IDs/surfaces")
        for row in question_rows:
            classification = row[class_index]
            if classification not in {"BLOCKS_ORACLE", "EXPLORATORY", "POLISH"}:
                errors.append(f"invalid open-question classification: {classification}")
            if classification == "BLOCKS_ORACLE" and not re.search(
                r"\bP\d+\b", row[affected_index]
            ):
                errors.append("BLOCKS_ORACLE question must identify an affected P# claim")

    priorities = subsection(text, "## 13. Agent 2 execution priority", 2)
    priority_headers, priority_rows = markdown_table(priorities, "Priority")
    if not priority_headers or not priority_rows:
        errors.append("execution priority must contain at least one data row")
    else:
        priority_index = priority_headers.index("Priority")
        for row in priority_rows:
            if row[priority_index] not in {"E0", "E1", "E2"}:
                errors.append(f"invalid execution priority: {row[priority_index]}")

    handoff = subsection(text, "## 14. Handoff metadata", 2)
    mode_matches = re.findall(r"\bin\s+([a-z-]+)\s+mode\b", handoff)
    if len(mode_matches) != 1 or mode_matches[0] not in {"tests-only", "test-and-fix"}:
        errors.append("handoff must contain exactly one valid tests-only or test-and-fix mode")

    if changed_files is not None:
        ledger = subsection(text, "## 5. Changed-artifact ledger", 2)
        ledger_headers, ledger_rows = markdown_table(ledger, "Path")
        ledger_paths: set[str] = set()
        if ledger_headers:
            path_index = ledger_headers.index("Path")
            ledger_paths = {row[path_index] for row in ledger_rows}
        missing_paths = sorted(set(changed_files) - ledger_paths)
        if missing_paths:
            errors.append("changed paths missing from artifact ledger: " + ", ".join(missing_paths))

    return errors


VALID_FIXTURE = """# Fx Behavior Map: fixture

## 1. Scope identity and freshness
valid
## 2. Independent requirements
### Product contracts
| ID | Intended behavior | Source | Confidence | Ambiguity |
| --- | --- | --- | --- | --- |
| P1 | Works | user | High | NONE |
### Verification mandates
| ID | Required verification/evidence | Source | Applies to |
| --- | --- | --- | --- |
| V1 | Measure | user | surface |
### Exploratory boundaries
| ID | Boundary or probe | Derived from | Why explore | Missing authority |
| --- | --- | --- | --- | --- |
| X1 | Probe | code | edge | no contract |
## 3. Assumptions, contradictions, and unknowns
NONE
## 4. Impact-cone summary
direct
## 5. Changed-artifact ledger
| Path | Class | Purpose | Requirement IDs | Product surfaces | Scope concern |
| --- | --- | --- | --- | --- | --- |
| src/a.zig | product | behavior | P1 | surface | NONE |
## 6. Product and compatibility surface inventory
| Surface | Class | Location | Trigger/owner/lifetime | Product claims | Observed implementation | Agreement by claim | Consumers | Risk flags | Failure/cleanup paths |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| surface | DIRECT | src/a.zig | key/runtime/turn | P1 | works | YES | UI | correctness | cleanup |
## 7. Intent versus implementation discrepancies
NONE
## 8. Actor/data/lifecycle graph
graph
## 9. Shared-ownership edges
NONE
## 10. Risk flags by product surface
surface correctness
## 11. Downstream test guidance
### Product-contract assertions
| Product claim | Surfaces | Observable invariant | Pass/fail authority | Realistic sequence | Failure/recovery path |
| --- | --- | --- | --- | --- | --- |
| P1 | surface | works | user | run | recover |
### Required verification evidence
| Verification ID | Surfaces | Required evidence | Workload/profile/artifacts | Related product claims |
| --- | --- | --- | --- | --- |
| V1 | surface | metrics | profile | P1 |
### Exploratory probes
| Exploratory ID | Surfaces | Probe | Expected-result authority | Record |
| --- | --- | --- | --- | --- |
| X1 | surface | boundary | OBSERVE | value |
## 12. Open design questions
NONE
## 13. Agent 2 execution priority
| Priority | Claims/surfaces | Why | Required evidence | Oracle blocker |
| --- | --- | --- | --- | --- |
| E0 | P1/surface | contract | assertion | NONE |
## 14. Handoff metadata
Use $adversarial-tests with /tmp/map.md in tests-only mode.
"""


def self_test() -> None:
    assert validate_text(VALID_FIXTURE, ["src/a.zig"]) == []
    valid_mixed = (
        VALID_FIXTURE.replace(
            "| P1 | Works | user | High | NONE |",
            "| P1 | Works | user | High | NONE |\n"
            "| P2 | Recovers | user | High | NONE |",
        )
        .replace(
            "| surface | DIRECT | src/a.zig | key/runtime/turn | P1 | works | YES |",
            "| surface | DIRECT | src/a.zig | key/runtime/turn | P1, P2 | works | "
            "MIXED: P1=YES; P2=NO |",
        )
        .replace(
            "## 7. Intent versus implementation discrepancies\nNONE",
            "## 7. Intent versus implementation discrepancies\n"
            "| Product claim | Surface | Status | Intended | Observed | Why it matters |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| P2 | surface | NO | recovers | does not | data loss |",
        )
        .replace(
            "| P1 | surface | works | user | run | recover |",
            "| P1 | surface | works | user | run | recover |\n"
            "| P2 | surface | recovers | user | fail | recover |",
        )
    )
    assert validate_text(valid_mixed, ["src/a.zig"]) == []
    cases = {
        "unresolved": VALID_FIXTURE + "\n{{leftover}}\n",
        "invalid mode": VALID_FIXTURE.replace("tests-only mode", "behavior-map mode"),
        "undefined id": VALID_FIXTURE.replace("metrics | profile", "metrics X9 | profile"),
        "bad priority": VALID_FIXTURE.replace("| E0 |", "| P0 |"),
        "bad authority": VALID_FIXTURE.replace("| X1 | surface | boundary | OBSERVE |", "| X1 | surface | boundary | PASS |"),
        "unexplained mixed": VALID_FIXTURE.replace("| works | YES |", "| works | MIXED: P1=YES |"),
        "blocked without claim": VALID_FIXTURE.replace(
            "## 12. Open design questions\nNONE",
            "## 12. Open design questions\n"
            "| Question | Classification | Affected IDs/surfaces | What Agent 2 may do |\n"
            "| --- | --- | --- | --- |\n"
            "| What happens? | BLOCKS_ORACLE | surface | observe |",
        ),
    }
    for name, fixture in cases.items():
        if not validate_text(fixture, ["src/a.zig"]):
            raise AssertionError(f"self-test case did not fail: {name}")
    if not validate_text(VALID_FIXTURE, ["src/missing.zig"]):
        raise AssertionError("self-test missing changed path did not fail")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map", nargs="?", type=Path, help="rendered behavior-map Markdown")
    parser.add_argument(
        "--changed-files",
        type=Path,
        help="newline-delimited merge-base-to-head changed paths",
    )
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        self_test()
        print("self-test passed")
        return 0
    if args.map is None:
        parser.error("map path is required unless --self-test is used")

    try:
        text = args.map.read_text(encoding="utf-8")
    except OSError as error:
        print(f"error: cannot read map: {error}", file=sys.stderr)
        return 2

    changed_files = None
    if args.changed_files is not None:
        try:
            changed_files = [
                line.strip()
                for line in args.changed_files.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except OSError as error:
            print(f"error: cannot read changed-files list: {error}", file=sys.stderr)
            return 2

    errors = validate_text(text, changed_files)
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1

    print(f"valid behavior map: {args.map}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
