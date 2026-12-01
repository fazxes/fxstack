# Fx Runtime Harness Report

## Intent

{{WHAT_WAS_INVESTIGATED}}

## Target And Scenario

- Run: `{{RUN_ID}}`
- Kind: `{{KIND}}`
- Target: `{{TARGET_HEAD}}`
- Worktree: `{{WORKTREE}}`
- Exact command and input: {{EXACT_COMMAND_AND_INPUT}}
- Determinism: {{REPEAT_COUNT_AND_OUTCOME}}

## Uninstrumented Baseline

{{VISIBLE_OUTPUT_STATE_LOGS_AND_DURABLE_EFFECTS}}

## Runtime Timeline

{{ORDERED_EVENTS_WITH_RELATIVE_TIMES}}

## Callback And State Order

{{ACTUAL_DYNAMIC_BRANCHES_CALLBACKS_AND_STATE_TRANSITIONS}}

## First Divergence Or Extension Boundary

{{EARLIEST_BROKEN_CONTRACT_OR_CONFIRMED_FEATURE_SEAM}}

## Temporary Instrumentation

{{WHAT_WAS_ADDED_WHY_AND_WHETHER_IT_CHANGED_THE_OUTCOME}}

## Evidence And Confidence

{{ARTIFACT_PATHS_OBSERVATIONS_INFERENCES_AND_CONFIDENCE}}

## Limits And Blind Spots

{{AMBIGUOUS_ORDERING_MISSING_PROBES_OR_UNOBSERVABLE_STATE}}

## Cleanup

{{PROCESS_TMUX_SERVER_AND_WORKTREE_STATUS}}

## Stop Point

No product fix, feature implementation, or solution plan was produced during this run.
