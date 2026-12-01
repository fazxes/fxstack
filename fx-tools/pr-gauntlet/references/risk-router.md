# Risk Router

Use this reference after scope is frozen and before specialist or dynamic work.
Risk overrides diff size. A one-line permission bypass may be Large; a broad
mechanical documentation update may be Tiny.

## Required Ledgers

Create a changed-artifact ledger for every changed path:

| Path | Owner | Role | Claim IDs | Callers | Tests | Runtime path | Risk | Review status |
|---|---|---|---|---|---|---|---|---|

Create a claim map for each material behavior:

| Claim ID | Contract | Owner | Changed symbols | Existing oracle | Lowest real boundary | Failure modes |
|---|---|---|---|---|---|---|

No changed artifact may remain unowned. A file without a material claim still
needs a role and review status.

## Tiers

| Tier | Typical shape | Minimum evidence |
|---|---|---|
| Tiny | Documentation, exact text, or narrowly local behavior with no shared contract | Frozen scope, conventions, focused review, focused test or observable binary smoke |
| Small | One ownership domain, local state machine, or shared helper | Full changed-file context, focused tests, one bounded mutation per critical changed decision, relevant runtime path |
| Medium | Cross-module behavior, terminal, gateway, permissions, persistence, process lifecycle | Independent focused passes, hostile scenarios, recovery/security/render/performance checks as triggered |
| Large | Shared authority, broad state, migration, release, or high blast radius | Full applicable graph, multiple hostile scenarios, cross-target or enforced-budget evidence, independent verification |

Escalate when impact, irreversibility, authority, persistence, concurrency, or
observability is higher than the line count suggests. Do not downgrade because
the patch is short or tests pass.

## Selection Procedure

1. Map intent, artifacts, owners, callers, tests, and runtime boundaries.
2. Pick the highest applicable tier.
3. Record `selected passes` with a trigger and expected evidence.
4. Record `skipped passes` with a concrete non-applicability reason.
5. Stop expensive lower-value work when a confirmed fundamental design or
   ownership defect requires the feature shape to change.
6. Never fan out to every skill merely to appear exhaustive.

## Routing Table

| Trigger | Risk | Specialist | Dynamic Evidence | May Skip When |
|---|---|---|---|---|
| Any committed Fx change | All | `how-to-work`, `map-first`, `behavior-map`, `how-to-code`, `review` | Scope manifest and applicable focused checks | Never; packets may be narrow |
| Ownership or cross-module contract | Small+ | architecture review; conditional `system-design` or `pattern-discovery` | Caller trace, full changed-file context, contract test | Pure text with no code contract |
| Permissions, files, shell, tools, secrets | Medium/Large | security and permission review | Explicit-deny abuse case, path variants, no-side-effect proof | No trust or authority boundary changed |
| Persistence or durable state | Medium/Large | lifecycle/recovery review | Ordered failure, restart, subsequent operation, retained state | No durable state touched |
| Process lifecycle, workers, cancellation | Medium/Large | systematic debugging and lifecycle review | Interrupt, timeout, child failure, cleanup, retry | No process or asynchronous state |
| Terminal input, TTY, UI state | Medium/Large | Fx runtime/render review | tmux or tape through the real terminal path | Output is not terminal-observable |
| Gateway, ACP, JSON, streaming | Medium/Large | protocol review | Malformed response, disconnect, timeout, replay | No transport or protocol contract |
| Security-sensitive boundary | Medium/Large | STRIDE-shaped abuse review | Smallest realistic privilege or integrity attack | No security-relevant surface |
| Performance-sensitive path | Conditional | performance review | Relevant enforced measurement and baseline | No documented or enforced budget |
| Render or layout behavior | Conditional | render review | Render Lab/tape/grid/trace artifact | No render path changed |
| Release, version, install, cross-target | Large | release review | Cross-target compile or release-specific checks | No packaging or release behavior |
| Tiny low-risk text correction | Tiny | conventions plus focused reviewer | Canonical source comparison | Risk trigger escalates it |

## Stop And Resume Rules

- A confirmed architecture defect may stop mutation, fuzz, and broad E2E work
  that would be invalidated by redesign.
- A stale manifest stops publication, not just one pass.
- Missing credentials or platforms produce explicit skips or `NOT_RUN`.
- A failed cleanup stops new destructive experiments until containment is
  restored.
- Resume only with the same verified manifest or a fresh run.
