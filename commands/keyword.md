# Command: `/keyword`

Discover 9-category keyword gaps and generate a prioritized 30/60/90-day SEO roadmap inside `brands/<brand_id>/intelligence/`. Supports `/brands -> <Brand> -> /keyword` and `/keyword -> /new-brand`.

## Execution Steps
1. Prepare brand context, memory, and `keyword` reference gaps:
   ```powershell
   python "scripts/research-utils/reference_engine.py" prepare-workflow --workflow keyword [--brand-id "<id>" | --new-brand "<Name>" --industry "<Industry>"]
   ```
2. Follow [workflows/seo-research/WORKFLOW.md](../workflows/seo-research/WORKFLOW.md): gather keywords across all 9 categories without fabricating search volumes (`volume_status="unavailable_no_tool"`, `measured_volume=null`), persist via `save_keywords`, and generate `seo-30-60-90-roadmap.md` via `report_generator.py seo-roadmap`.
3. Update `brand-memory.json` and verify with `evaluator.py`.
