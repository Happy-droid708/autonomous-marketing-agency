# Local Runtime Hardening

This layer adds portable local-first primitives without introducing a hosted service, database, mandatory framework, or harness-specific SDK.

## Components

- `scripts/runtime/harness_bridge.py`: detects environment markers and local binaries. Detection is not proof of authenticated MCP, browser, or API access; the active harness must probe those capabilities before relying on them.
- `scripts/runtime/checkpoint_store.py`: atomic JSON checkpoints after each meaningful task transition. The harness/orchestrator must call `save_checkpoint()` after task completion, failure, pause, or approval gate. `resume-plan` reports completed/pending tasks; it does not execute them.
- `scripts/runtime/evidence_registry.py`: append-only per-campaign JSONL evidence with source, timestamps, classification, confidence and verification status. Two URLs do not prove source independence.
- `tests/test_runtime_hardening.py`: offline regression tests for the new primitives.

## Commands

```powershell
python scripts/runtime/harness_bridge.py --json
python scripts/runtime/checkpoint_store.py resume-plan --workspace .\\marketing-workspace --campaign-id gemtre-launch-001
python scripts/runtime/evidence_registry.py audit --file .\\marketing-workspace\\brands\\gemtre\\campaigns\\gemtre-launch-001\\research\\evidence.jsonl
python -m unittest tests.test_runtime_hardening -v
```

## Required orchestration contract

1. Discover harness and local capabilities at workflow start.
2. Probe each required MCP/browser/API capability in the active harness. Record success, failure, auth requirement, and timestamp; never infer access from a binary or environment variable.
3. Before execution, load the campaign checkpoint. Skip completed idempotent tasks; inspect failed tasks and approval state; do not replay publishing, payments, ad spend, external messages, or live-site mutations automatically.
4. Persist a checkpoint after every task state transition. Write to a temporary file, fsync, then atomically replace (implemented by the store).
5. Save research claims with source provenance. Keep hypotheses and recommendations distinct from verified facts. Contradictions block a claim from being labeled verified until resolved.
6. Run deterministic schema/security/editorial checks and an independent semantic review before deliverables are marked ready.
7. A passing local evaluator is not proof of live API access, factual correctness, legal compliance, or production readiness.

## Recovery semantics

- `running` / `paused`: resumable after dependency and idempotency checks.
- `waiting_for_approval`: resume only after explicit user approval for the gated action.
- `failed`: inspect failure records; retry only classified transient failures within configured budgets.
- `completed` / `cancelled`: terminal; do not silently reopen.

## Security boundary

The evidence URL validator rejects unsafe schemes and obvious local hostnames. It is not a complete SSRF defense: browser/network fetchers must additionally resolve DNS, reject private/reserved/link-local addresses after resolution, re-check redirects, and enforce download/time/size limits. Never pass secrets into prompts, logs, generated artifacts, or untrusted page content.
