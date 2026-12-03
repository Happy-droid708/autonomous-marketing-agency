# Command: `/campaign`

Run a brand-isolated full-funnel or creative campaign inside `brands/<brand_id>/campaigns/`. Supports `/brands -> <Brand> -> /campaign` and `/campaign -> /new-brand`.

## Execution Steps
1. Prepare brand context, memory, and reference gap report (or pass `--new-brand "<Name>"` if creating a new brand):
   ```powershell
   python "scripts/research-utils/reference_engine.py" prepare-workflow --workflow campaign [--brand-id "<id>" | --new-brand "<Name>" --industry "<Industry>"]
   ```
2. If `reference_status.needs_auto_research` is `true`, run `/auto-make-references` for `campaign` (website + competitors + Meta Ad Library + messaging references).
3. Create campaign (`workspace_manager.py create-campaign`), execute intelligence & strategy, respect `WAITING_FOR_APPROVAL` gates before paid generation/ad spend, run `Quality Assurance Director` (`creator_agent != reviewer_agent`), and audit via `evaluator.py`.
