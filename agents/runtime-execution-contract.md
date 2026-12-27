# Runtime Execution Contract (Harness-Neutral)

## Startup
- Read `SKILL.md`, identify the requested outcome, and activate only required workflow specialists.
- Run `python scripts/runtime/harness_bridge.py --json`.
- Probe required MCP, browser, API, filesystem and media capabilities using the active harness. Mark each `available`, `auth_required`, `unavailable`, or `not_required` with evidence and timestamp.
- Resolve the workspace and brand explicitly. Never infer a brand from unrelated folders or reuse another brand's memory.

## Execution
- Build a dependency DAG with stable task IDs, idempotency keys, bounded concurrency and retry budgets.
- Load `checkpoint_store.resume_plan()` before continuing an existing campaign.
- Persist after every state transition. Checkpoint data contains references/paths, not credentials or entire sensitive prompts.
- Research agents collect evidence; synthesis agents consume only saved, provenance-bearing findings.
- Mark each claim as `VERIFIED_FACT`, `DIRECT_OBSERVATION`, `THIRD_PARTY_ESTIMATE`, `STRATEGIC_HYPOTHESIS`, `RECOMMENDATION`, or `USER_PROVIDED`.
- An independent reviewer must challenge source independence, recency, contradictory findings, and unsupported metrics.

## Approval and side effects
Always stop before publishing, ad spend, external messages, purchases, live website edits, or paid generation. A previous approval does not authorize a materially different action, audience, budget, asset, or destination.

## Completion
- Run unit tests, schema validation, security scan, provenance audit and workflow-specific QA.
- Deliver exact local paths and distinguish completed work from blocked/environment-dependent work.
- Save a final checkpoint and concise campaign summary. Do not claim a live action succeeded without a returned success signal from the connected tool.
