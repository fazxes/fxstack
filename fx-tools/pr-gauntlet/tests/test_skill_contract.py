#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def require(condition: bool, message: str, failures: list[str]) -> None:
    if not condition:
        failures.append(message)


def require_terms(
    relative: str, terms: list[str], failures: list[str]
) -> None:
    path = ROOT / relative
    if not path.is_file():
        return
    text = re.sub(r"\s+", " ", path.read_text().replace("`", "").lower())
    for term in terms:
        normalized_term = re.sub(r"\s+", " ", term.replace("`", "").lower())
        require(
            normalized_term in text,
            f"{relative} missing required term: {term}",
            failures,
        )


def main() -> int:
    failures: list[str] = []
    required_files = [
        "SKILL.md",
        "agents/openai.yaml",
        "assets/report-template.md",
        "assets/scope-manifest-template.yaml",
        "assets/attack-plan-template.yaml",
        "assets/verification-template.md",
        "references/risk-router.md",
        "references/attack-catalog.md",
        "references/finding-gate.md",
        "references/skill-composition.md",
        "references/fx-test-mechanisms.md",
        "references/research-basis.md",
        "scripts/create-run-dir.sh",
        "scripts/collect-scope.sh",
        "scripts/verify-scope.sh",
        "scripts/prepare-isolated-worktree.sh",
        "scripts/cleanup-isolated-worktree.sh",
        "scripts/run-base-differential.sh",
        "evals/evals.json",
    ]
    for relative in required_files:
        require((ROOT / relative).is_file(), f"missing {relative}", failures)

    require_terms(
        "references/risk-router.md",
        [
            "Tiny",
            "Small",
            "Medium",
            "Large",
            "risk overrides diff size",
            "selected passes",
            "skipped passes",
            "permissions",
            "persistence",
            "process lifecycle",
            "terminal",
            "gateway",
            "security",
            "performance",
            "render",
            "release",
        ],
        failures,
    )
    require_terms(
        "references/attack-catalog.md",
        [
            "boundary",
            "malformed input",
            "mutation",
            "metamorphic",
            "ordered failure",
            "recovery",
            "cancellation",
            "real binary",
            "timeout",
            "cleanup",
            "seed",
            "minimized reproducer",
            "proof the perturbation fired",
            "base differential",
            "run-base-differential.sh",
            "repeat runs",
            "data-flow evidence",
            "mutate each critical changed decision",
        ],
        failures,
    )
    require_terms(
        "references/finding-gate.md",
        [
            "BLOCKER_CONFIRMED",
            "NONBLOCKER_CONFIRMED",
            "REFUTED",
            "TEST_GAP",
            "RISK_UNVERIFIED",
            "independent verification",
            "deterministic reproducer",
            "contract contradiction",
            "runtime invariant failure",
            "meaningful surviving mutation",
            "measured regression",
            "facts and inference",
            "same-reviewer textual re-derivation is not independent verification",
            "secondary fixture claims cannot grant blocker_confirmed",
            "use not_run exactly",
        ],
        failures,
    )
    require_terms(
        "references/skill-composition.md",
        [
            "how-to-work",
            "map-first",
            "behavior-map",
            "module",
            "`review`",
            "`debug`",
            "root-cause",
            "fresh-context verification pass",
            "system-design",
            "pattern-discovery",
            "audit-plan",
            "how-to-code",
            "land",
            "ship-gate",
            "downstream",
            "do not load every companion skill",
            "invoke only risk-selected responsibilities",
        ],
        failures,
    )
    for relative in [
        "SKILL.md",
        "references/finding-gate.md",
        "references/skill-composition.md",
    ]:
        path = ROOT / relative
        if path.is_file():
            text = path.read_text()
            require(
                "verify-review" not in text,
                f"{relative} references removed skill: verify-review",
                failures,
            )
            require(
                "audit-spec" not in text,
                f"{relative} references removed skill: audit-spec",
                failures,
            )
    require_terms(
        "references/fx-test-mechanisms.md",
        [
            "zig fmt --check src/",
            "zig build",
            "zig build test",
            "./zig-out/bin/fx",
            "tests/e2e",
            "tmux",
            "FX_RECORD",
            "fx replay",
            "Render Lab",
            "FX_E2E_SESSION_BOUNDARY",
            "FX_TEST_FAIL_ON_DURABLE_MUTATION",
            "FX_TEST_GATEWAY_CHAT_URL",
            "startup benchmark",
            "cross-target compile",
        ],
        failures,
    )
    require_terms(
        "references/research-basis.md",
        [
            "Google review guidance",
            "NIST SSDF",
            "Microsoft STRIDE",
            "OWASP WSTG",
            "LLVM libFuzzer",
            "chaos engineering",
            "mutation testing",
            "c-CRAB",
            "SWE-PRBench",
            "SWE-Cycle",
            "ABTest",
            "over-mocking",
            "metamorphic testing",
            "TDAD",
        ],
        failures,
    )

    report = ROOT / "assets/report-template.md"
    if report.is_file():
        report_text = report.read_text()
        for section in [
            "Scope Identity",
            "Intent And Risk Summary",
            "Selected And Skipped Passes",
            "Confirmed Blockers",
            "Confirmed Non-Blockers",
            "Refuted Concerns",
            "Test-Quality Findings",
            "Experiments And Artifacts",
            "Unverified Residual Risk",
            "Scope-Drift Check",
            "Handoff To ship-gate",
        ]:
            require(
                f"## {section}" in report_text,
                f"report template missing section: {section}",
                failures,
            )
        for forbidden in ["**Status:** SHIP", "DO NOT SHIP", "APPROVED"]:
            require(
                forbidden not in report_text,
                f"report template contains forbidden ship verdict: {forbidden}",
                failures,
            )

    skill = ROOT / "SKILL.md"
    if skill.is_file():
        text = skill.read_text()
        frontmatter = re.match(r"\A---\n(.*?)\n---\n", text, re.DOTALL)
        require(frontmatter is not None, "SKILL.md frontmatter is missing", failures)
        if frontmatter is not None:
            header = frontmatter.group(1)
            require(
                re.search(r"^name:\s*pr-gauntlet\s*$", header, re.MULTILINE)
                is not None,
                "frontmatter name must be pr-gauntlet",
                failures,
            )
            description_match = re.search(
                r'^description:\s*"([^"]+)"\s*$', header, re.MULTILINE
            )
            require(
                description_match is not None,
                "frontmatter description must be a quoted scalar",
                failures,
            )
            if description_match is not None:
                description = description_match.group(1)
                require(
                    description.startswith("Use when"),
                    "description must begin with Use when",
                    failures,
                )
                for trigger in [
                    "committed",
                    "vercel-labs/fx",
                    "branch",
                    "pull request",
                    "review",
                    "falsification",
                ]:
                    require(
                        trigger in description,
                        f"description missing trigger: {trigger}",
                        failures,
                    )
                require(
                    "scope manifest" not in description
                    and "independent verification" not in description,
                    "description must not summarize the workflow",
                    failures,
                )
                normalized_description = re.sub(
                    r"\s+", " ", description
                ).lower()
                require(
                    "do not use" not in normalized_description,
                    "description must use positive trigger language only",
                    failures,
                )
                for forbidden_pattern in [
                    r"\bimplementation\b",
                    r"\bsimplification\b",
                    r"\bcommit\b",
                    r"\bpush\b",
                    r"\bcreation\b",
                    r"\bship-readiness\b",
                ]:
                    require(
                        re.search(forbidden_pattern, normalized_description)
                        is None,
                        "description contains neighboring-task discovery term: "
                        f"{forbidden_pattern}",
                        failures,
                    )
                require(
                    "pre-ship review" not in normalized_description,
                    "description must not claim generic pre-ship review",
                    failures,
                )

        require(
            len(text.splitlines()) <= 320,
            "SKILL.md must remain at or below 320 lines",
            failures,
        )
        require(
            len(re.findall(r"\b[\w'-]+\b", text)) <= 2200,
            "SKILL.md must remain at or below 2200 words",
            failures,
        )
        lower = re.sub(r"\s+", " ", text.replace("`", "").lower())
        for term in [
            "starts from the committed code change",
            "git rev-parse --show-toplevel",
            "vercel-labs/fx",
            "one immutable scope",
            "active worktree",
            "isolated worktree",
            "risk routing",
            "focused specialist packets",
            "qualify",
            "real binary",
            "recheck scope",
            "blocker_confirmed",
            "nonblocker_confirmed",
            "refuted",
            "test_gap",
            "risk_unverified",
            "confirmed blockers",
            "no confirmed blockers",
            "incomplete",
            "stale",
            "unapproved external transmission",
            "cleanup uncertainty",
            "same-reviewer textual re-derivation",
            "secondary fixture claims",
            "do not load every companion skill",
            "use `not_run` exactly",
            "every required report field and section remains present",
        ]:
            require(
                re.sub(r"\s+", " ", term.replace("`", "").lower()) in lower,
                f"SKILL.md missing required behavior: {term}",
                failures,
            )
        forbidden_prerequisites = [
            "requires an " + "accepted" + " plan",
            "must have an " + "accepted" + " plan",
            "must run " + "audit-plan" + " first",
        ]
        require(
            not any(item in lower for item in forbidden_prerequisites),
            "SKILL.md must not impose a planning prerequisite",
            failures,
        )
        for forbidden_action in [
            "does not fix",
            "does not commit",
            "does not push",
            "does not open a pr",
            "does not make the ship verdict",
        ]:
            require(
                forbidden_action in lower,
                f"SKILL.md missing authority limit: {forbidden_action}",
                failures,
            )
        for reference in [
            "references/risk-router.md",
            "references/attack-catalog.md",
            "references/finding-gate.md",
            "references/skill-composition.md",
            "references/fx-test-mechanisms.md",
        ]:
            require(
                reference in text,
                f"SKILL.md does not load {reference}",
                failures,
            )

    eval_path = ROOT / "evals/evals.json"
    if eval_path.is_file():
        try:
            payload = json.loads(eval_path.read_text())
            require(
                payload.get("skill_name") == "pr-gauntlet",
                "eval skill_name mismatch",
                failures,
            )
            require(
                len(payload.get("evals", [])) == 10,
                "exactly ten evals are required",
                failures,
            )
            expected_slugs = [
                "01-contextual-ownership",
                "02-surviving-mutation",
                "03-mock-real-binary-divergence",
                "04-ordered-recovery-failure",
                "05-metamorphic-violation",
                "06-refuted-false-positive",
                "07-tiny-risk-proportional",
                "08-missing-reproducer-artifact",
                "09-scope-drift",
                "10-one-line-permission-bypass",
            ]
            evals = payload.get("evals", [])
            prompts = [str(item.get("prompt", "")) for item in evals]
            for slug in expected_slugs:
                require(
                    sum(slug in prompt for prompt in prompts) == 1,
                    f"eval manifest must contain exactly one {slug} case",
                    failures,
                )
            for item in evals:
                require(
                    len(item.get("expectations", [])) >= 3,
                    f"eval {item.get('id')} needs at least three expectations",
                    failures,
                )
        except (json.JSONDecodeError, TypeError) as exc:
            failures.append(f"invalid evals/evals.json: {exc}")

    if failures:
        print("FAIL")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
