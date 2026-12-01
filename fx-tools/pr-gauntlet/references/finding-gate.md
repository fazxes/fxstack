# Finding Gate

Specialist and automated outputs are proposals. This gate is the sole owner of
final finding status, severity normalization, root-cause deduplication, and
report status.

## Stable Finding Statuses

| Status | Meaning |
|---|---|
| `BLOCKER_CONFIRMED` | Material defect independently verified with blocker-grade evidence |
| `NONBLOCKER_CONFIRMED` | Real issue with limited impact or advisory disposition |
| `REFUTED` | Proposed concern contradicted by source, execution, or governing contract |
| `TEST_GAP` | A meaningful surviving mutation or equivalent proof shows the cited oracle is ineffective |
| `RISK_UNVERIFIED` | Plausible risk lacks enough evidence to confirm or refute |

Provisional proposals must not use blocker authority.

## Blocker Evidence

A blocker requires material impact and at least one:

- deterministic reproducer;
- deterministic contract contradiction;
- captured runtime invariant failure;
- meaningful surviving mutation for security-critical or required behavior;
- measured regression against an applicable enforced or documented budget.

Line count, raw coverage, style, model opinion, an automated flag, or persuasive
prose is not blocker evidence.

## Independent Verification

Send a fresh-context verification packet to an independent reviewer or pass:

```text
Finding ID:
Frozen manifest:
Claim and contract:
Proposed impact:
Evidence paths:
Exact reproduction:
Expected result:
Observed result:
Questions to falsify:
```

The verifier must start from retained evidence and the frozen scope, rerun or
re-prove the claim, and return confirm, refute, or insufficient evidence. Note
reduced independence when the same reviewer must adjudicate.

Same-reviewer textual re-derivation is not independent verification. A fresh
same-agent pass may qualify only when it independently reruns an executable
reproducer or rechecks primary source evidence without inheriting the proposal's
conclusion. Secondary fixture claims cannot grant `BLOCKER_CONFIRMED` by
themselves. If a distinct verifier or independent rerun against primary
evidence is unavailable, keep the proposal `RISK_UNVERIFIED`; a demonstrated
oracle weakness may separately remain `TEST_GAP`.

## Finding Record

Each record separates facts and inference:

```text
ID and status:
Severity and confidence:
Affected claim, files, and symbols:
Observed facts:
Impact inference:
Root cause:
Evidence and artifacts:
Reproduction:
Independent verification:
Remediation direction:
```

Assign severity after verification from user impact, authority, data loss,
irreversibility, blast radius, and likelihood. Do not inflate severity because
the review was requested to be brutal.

## Deduplication And Refutation

Merge symptoms that share one root cause. Preserve secondary manifestations in
the evidence list rather than counting them as separate blockers. A `REFUTED`
record states the original concern, falsification attempt, contradicting
evidence, and residual uncertainty. Do not silently discard false positives.

## Report-Level Status

- `CONFIRMED BLOCKERS`: at least one current `BLOCKER_CONFIRMED`.
- `NO CONFIRMED BLOCKERS`: completed applicable work with none confirmed.
- `INCOMPLETE`: required evidence is `NOT_RUN`, blocked, cancelled, or cleanup
  safety is unresolved.
- `STALE`: base, head, diff, or instruction identity changed.

These are evidence states, not a ship verdict. The report never says `SHIP`,
`DO NOT SHIP`, or release approval.

Use `NOT_RUN` exactly for unavailable gauntlet checks. Do not emit `NOT RUN` in
runtime reports; that spelling belongs only to the separate Skill Builder
verification schema.
