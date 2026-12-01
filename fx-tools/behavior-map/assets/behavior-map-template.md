# Fx Behavior Map: {{change_identity}}

## 1. Scope identity and freshness

| Field | Value |
| --- | --- |
| Repository | {{repository}} |
| PR or branch | {{change_identity}} |
| Head SHA | {{head_sha}} |
| Declared base | {{declared_base}} |
| Merge base | {{merge_base}} |
| Current main SHA | {{current_main_sha}} |
| Merge-base-to-head diff hash | {{diff_hash}} |
| Dirty state | {{dirty_state}} |
| Instruction hashes | {{instruction_hashes}} |
| Freshness | {{freshness_status}} |

## 2. Independent requirements

### Sources

{{intent_sources}}

### Product contracts

| ID | Intended behavior | Source | Confidence | Ambiguity |
| --- | --- | --- | --- | --- |
| P1 | {{product_behavior}} | {{source}} | {{confidence}} | {{ambiguity}} |

### Verification mandates

| ID | Required verification/evidence | Source | Applies to |
| --- | --- | --- | --- |
| V1 | {{verification_requirement}} | {{source}} | {{surfaces}} |

### Exploratory boundaries

| ID | Boundary or probe | Derived from | Why explore | Missing authority |
| --- | --- | --- | --- | --- |
| X1 | {{exploratory_boundary}} | {{derived_from}} | {{reason}} | {{missing_authority}} |

## 3. Assumptions, contradictions, and unknowns

{{assumptions_contradictions_unknowns}}

## 4. Impact-cone summary

### Direct product path

```text
{{direct_impact_cone}}
```

### Unchanged compatibility boundaries

{{compatibility_boundaries}}

### Confirmed out of scope

{{confirmed_out_of_scope}}

## 5. Changed-artifact ledger

| Path | Class | Purpose | Requirement IDs | Product surfaces | Scope concern |
| --- | --- | --- | --- | --- | --- |
| {{path}} | {{artifact_class}} | {{purpose}} | {{requirement_ids}} | {{product_surfaces}} | {{scope_concern}} |

## 6. Product and compatibility surface inventory

| Surface | Class | Location | Trigger/owner/lifetime | Product claims | Observed implementation | Agreement by claim | Consumers | Risk flags | Failure/cleanup paths |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| {{surface}} | {{surface_class}} | {{location}} | {{trigger_owner_lifetime}} | {{product_claims}} | {{observed}} | {{agreement_by_claim}} | {{consumers}} | {{risk_flags}} | {{failure_cleanup}} |

Allowed surface classes: `DIRECT`, `COMPATIBILITY`.

Allowed agreement summaries: `YES`, `NO`, `UNKNOWN`, or `MIXED` followed by
claim-level statuses in the exact form `MIXED: P1=YES; P2=UNKNOWN`.

## 7. Intent versus implementation discrepancies

| Product claim | Surface | Status | Intended | Observed | Why it matters |
| --- | --- | --- | --- | --- | --- |
| {{product_claim}} | {{surface}} | {{status}} | {{intended}} | {{observed}} | {{impact}} |

## 8. Actor/data/lifecycle graph

{{flow_graph}}

## 9. Shared-ownership edges

| Edge | Actors | Shared state | Intended conflict behavior | Authority | Risk |
| --- | --- | --- | --- | --- | --- |
| {{edge}} | {{actors}} | {{state}} | {{conflict_behavior}} | {{authority}} | {{risk}} |

## 10. Risk flags by product surface

| Surface | Class | Correctness | Scale/perf | Memory/lifecycle | Concurrency | Persistence | External I/O | Security/input | Terminal | Why |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| {{surface}} | {{surface_class}} | {{status}} | {{status}} | {{status}} | {{status}} | {{status}} | {{status}} | {{status}} | {{status}} | {{reason}} |

## 11. Downstream test guidance

### Product-contract assertions

| Product claim | Surfaces | Observable invariant | Pass/fail authority | Realistic sequence | Failure/recovery path |
| --- | --- | --- | --- | --- | --- |
| {{product_claim}} | {{surfaces}} | {{invariant}} | {{authority}} | {{sequence}} | {{recovery}} |

### Required verification evidence

| Verification ID | Surfaces | Required evidence | Workload/profile/artifacts | Related product claims |
| --- | --- | --- | --- | --- |
| {{verification_id}} | {{surfaces}} | {{evidence}} | {{workload}} | {{related_product_claims}} |

### Exploratory probes

| Exploratory ID | Surfaces | Probe | Expected-result authority | Record |
| --- | --- | --- | --- | --- |
| {{exploratory_id}} | {{surfaces}} | {{probe}} | `OBSERVE` | {{record}} |

## 12. Open design questions

| Question | Classification | Affected IDs/surfaces | What Agent 2 may do |
| --- | --- | --- | --- |
| {{question}} | {{BLOCKS_ORACLE_OR_EXPLORATORY_OR_POLISH}} | {{affected}} | {{allowed_action}} |

## 13. Agent 2 execution priority

| Priority | Claims/surfaces | Why | Required evidence | Oracle blocker |
| --- | --- | --- | --- | --- |
| {{E0_E1_E2}} | {{claims_surfaces}} | {{reason}} | {{evidence}} | {{blocker_or_none}} |

## 14. Handoff metadata

| Field | Value |
| --- | --- |
| Artifact path | {{absolute_path}} |
| Head SHA | {{head_sha}} |
| Base SHA | {{base_sha}} |
| Diff hash | {{diff_hash}} |
| Suggested next invocation | `Use $adversarial-tests with {{absolute_path}} in {{tests-only_or_test-and-fix}} mode.` |
