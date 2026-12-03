# Command: `/auto-make-references`

Universal, workflow-adaptive reference generator available for every existing brand, every `/new-brand`, and every individual workflow.

## Execution Steps
1. Run gap detection & staleness check:
   ```powershell
   python "scripts/research-utils/reference_engine.py" detect-gaps --brand-id "<brand_id>" --workflow "<workflow|all>"
   ```
2. Execute only the non-fresh `adaptive_plans[wf].recommended_queries` via `search_web` (and browser tools if enabled), extracting reusable patterns without copying competitor content verbatim.
3. Merge deduplicated references non-destructively:
   ```powershell
   python "scripts/research-utils/reference_engine.py" merge-refs --brand-id "<brand_id>" --workflow "<workflow>" --file "<entries.json>"
   ```
4. Verify updated `references/reference-manifest.json` and `memory/brand-memory.json`.
