# Command: `/auto-make-references`

Universal, workflow-adaptive reference generator available for every existing brand, every `/new-brand`, and every individual workflow.

## Execution Steps
1. Run multi-modal gap detection, staleness check, completeness scoring, and automatic local visual/video DNA synthesis (`brand-theme.json` + `video-style-dna.json`):
   ```powershell
   python "scripts/research-utils/reference_engine.py" detect-gaps --brand-id "<brand_id>" --workflow "<workflow|all>"
   ```
2. Execute only the non-fresh `adaptive_plans[wf].recommended_queries` via `search_web` (and browser tools if enabled), extracting reusable patterns without copying competitor content verbatim.
3. (Optional) Search/download CC0 & CC-BY license-safe visual/audio assets with automatic `ASSETS.md` provenance logging:
   ```powershell
   python "scripts/research-utils/reference_engine.py" fetch-licensed --brand-id "<brand_id>" --kind image --query "<topic>"
   ```
4. Merge deduplicated references (with semantic content fingerprinting & source reliability scoring):
   ```powershell
   python "scripts/research-utils/reference_engine.py" merge-refs --brand-id "<brand_id>" --workflow "<workflow>" --file "<entries.json>"
   ```
5. Verify updated `references/reference-manifest.json`, `references/intel/brand-theme.json`, `references/intel/video-style-dna.json`, and `memory/brand-memory.json`.
