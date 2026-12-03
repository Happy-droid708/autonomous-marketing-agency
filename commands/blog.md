# Command: `/blog`

Write humanized, newspaper-referenced, Quora-grounded blogs saved as both `.md` and `.txt` in `brands/<brand_id>/blogs/generated/`. Supports `/brands -> <Brand> -> /blog` and `/blog -> /new-brand`.

## Execution Steps
1. Prepare brand context, memory, and `blog` reference gaps:
   ```powershell
   python "scripts/research-utils/reference_engine.py" prepare-workflow --workflow blog [--brand-id "<id>" | --new-brand "<Name>" --industry "<Industry>"]
   ```
2. If `reference_status.needs_auto_research` is `true`, run `/auto-make-references` for `blog` (Quora/Reddit FAQ clusters + newspaper editorial articles + SEO pillar structures) and save into `blogs/references/`.
3. Build/adapt the humanized Gemini prompt ([prompts/gemini/humanized-blog-writer.md](../prompts/gemini/humanized-blog-writer.md)) into `brands/<brand_id>/blogs/prompts/`.
4. Generate humanized blogs (avoiding AI clichés, opening with real human scenes, citing verified mechanics & honest disclaimers) and save both `.md` and `.txt` in `brands/<brand_id>/blogs/generated/`.
5. Record milestone via `workspace_manager.py update-memory` and audit with `evaluator.py`.
