# Adversarial test report: {{change_identity}}

## Verdict

{{verdict}}

## Scope and mode

| Field | Value |
| --- | --- |
| Mode | {{mode}} |
| Repository | {{repository}} |
| PR or branch | {{change_identity}} |
| Head / base SHA | {{head_base_sha}} |
| Diff hash | {{diff_hash}} |
| Behavior map path / hash | {{map_path_hash}} |
| Behavior-map schema validation | {{map_validation}} |
| Test / main worktrees | {{worktrees}} |
| Build mode / toolchain | {{build_toolchain}} |

## Files changed

| Class | Files | Purpose |
| --- | --- | --- |
| Tests | {{test_files}} | {{test_purpose}} |
| Harness | {{harness_files}} | {{harness_purpose}} |
| Product | {{product_files}} | {{product_purpose}} |

## Requirement coverage

### Product-contract assertions

| Product claim | Surface | Assertion/oracle | PR baseline | Main | Final | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| {{product_claim}} | {{surface}} | {{assertion_oracle}} | {{pr_result}} | {{main_result}} | {{final_result}} | {{evidence}} |

### Verification-mandate completion

| Verification ID | Required evidence | Status | Result/artifacts | Related product claims |
| --- | --- | --- | --- | --- |
| {{verification_id}} | {{required_evidence}} | {{COMPLETE_PARTIAL_NOT_RUN_NOT_APPLICABLE}} | {{result_artifacts}} | {{related_product_claims}} |

### Exploratory observations

| Exploratory ID | Probe | Status | Observation | Related product claims/action |
| --- | --- | --- | --- | --- |
| {{exploratory_id}} | {{probe}} | {{OBSERVED_OR_NOT_RUN}} | {{observation}} | {{related_claims_action}} |

### Blocked oracles

| Product claim | Blocking question | Work allowed | Status |
| --- | --- | --- | --- |
| {{product_claim}} | {{blocking_question}} | {{allowed_work}} | `BLOCKED` |

## Scenario evidence

| Requirement ID | Evidence class | Surface | Risk flag | Scenario / scale | Oracle | Result | Artifacts |
| --- | --- | --- | --- | --- | --- | --- | --- |
| {{requirement_id}} | {{ASSERT_MEASURE_OBSERVE}} | {{surface}} | {{risk}} | {{scenario}} | {{oracle}} | {{result}} | {{artifacts}} |

## Commands and repetitions

| Command | Environment delta | Repetitions / duration | Timeout | Exit / flake count | Result |
| --- | --- | --- | --- | --- | --- |
| `{{command}}` | {{environment}} | {{repetitions}} | {{timeout}} | {{exit_flakes}} | {{result}} |

## Performance

| Workload | Budget source / value | Samples | p50 | p95 | p99 | Max | Throughput | Main delta | Raw data |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| {{workload}} | {{budget}} | {{samples}} | {{p50}} | {{p95}} | {{p99}} | {{max}} | {{throughput}} | {{delta}} | {{raw_path}} |

## CPU profile

| Workload / profiler | Hottest self-time stacks | Hottest total-time stacks | Raw profile |
| --- | --- | --- | --- |
| {{profile_workload}} | {{self_stacks}} | {{total_stacks}} | {{profile_path}} |

## Memory and lifecycle

| Workload / cycles | Start RSS | Peak RSS | Quiescent RSS | Growth slope | Allocations / heap | Handles / processes / threads | Raw data |
| --- | --- | --- | --- | --- | --- | --- | --- |
| {{memory_workload}} | {{start_rss}} | {{peak_rss}} | {{quiescent_rss}} | {{slope}} | {{heap}} | {{handles}} | {{raw_path}} |

## Harness qualification

{{harness_qualification}}

## Coverage and mutation

| Check | Status | Evidence | Gap / action |
| --- | --- | --- | --- |
| Behavior coverage | {{status}} | {{evidence}} | {{gap}} |
| Changed-line coverage | {{status}} | {{evidence}} | {{gap}} |
| Mutation spot-check | {{status}} | {{evidence}} | {{gap}} |

## Failures and root causes

{{failures_root_causes}}

## Retained artifacts

{{artifact_paths}}

## Remaining risks and open questions

{{remaining_risks}}

## Evidence completeness

### Product contracts

| Pass | Fail | Flaky | Not applicable | Not run | Blocked | Overall |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| {{p_pass}} | {{p_fail}} | {{p_flaky}} | {{p_not_applicable}} | {{p_not_run}} | {{p_blocked}} | {{p_overall}} |

### Verification mandates

| Complete | Partial | Not applicable | Not run | Overall |
| ---: | ---: | ---: | ---: | --- |
| {{v_complete}} | {{v_partial}} | {{v_not_applicable}} | {{v_not_run}} | {{v_overall}} |

### Exploratory probes

| Observed | Not applicable | Not run | Overall |
| ---: | ---: | ---: | --- |
| {{x_observed}} | {{x_not_applicable}} | {{x_not_run}} | {{x_overall}} |

## Cleanup and next action

{{cleanup_next_action}}
