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


## Google Flow-Only Creative Runtime
- For every creative campaign, discover and screenshot the current authenticated Google Flow desktop UI capabilities before paid generation. Prefer Flow Agent when actually enabled; otherwise use supported native Flow editing and Scenebuilder.
- All image/video/voice/music/SFX generation and all graphic/caption/video/audio editing, mixing, assembly and final export must execute inside Flow. The local harness may only plan, prompt-hash, checkpoint, inspect, measure, QA, learn and archive.
- Validate the UI evidence with `scripts/flow_only_policy.py --capabilities-file <flow-ui-capabilities.json>`. Missing capabilities block the affected operation. Never route to FFmpeg, MotionKit, a DAW, external TTS or another media provider/editor.
- Record Flow project, asset and history-version IDs with screenshots. A browser click is not proof of generation/edit completion.
- After each independent QA pass, consume the automatically recorded evidence in `scripts/flow_learning_loop.py`. Summarize campaign and brand-wide patterns. GPT authors any new prompt versions; human approval is required before durable memory changes.
