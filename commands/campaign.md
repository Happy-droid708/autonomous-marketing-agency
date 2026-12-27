# Command: `/campaign`

Run a brand-isolated full-funnel or creative campaign inside `brands/<brand_id>/campaigns/`. Supports `/brands -> <Brand> -> /campaign` and `/campaign -> /new-brand`.

## Execution Steps
1. Prepare brand context, memory, multi-modal theme/video DNA, and reference gap report (or pass `--new-brand "<Name>"` if creating a new brand):
   ```powershell
   python "scripts/research-utils/reference_engine.py" prepare-workflow --workflow campaign [--brand-id "<id>" | --new-brand "<Name>" --industry "<Industry>"]
   ```
2. If `reference_status.needs_auto_research` is `true`, run `/auto-make-references` for `campaign` (website + competitors + Meta Ad Library + `brand-theme.json` + `video-style-dna.json` + messaging references).
3. Create campaign (`workspace_manager.py create-campaign`), bootstrap DAG (`init-dag --workflow campaign` or `--workflow campaign-studio`), run the 5-level **Prompt Intelligence & Flow Script Pipeline** (`agency.py prompt-architect --brand-id <id> --campaign-id <cid> --brief "..."` -> `prompts/flow-pipeline/MASTER_SCRIPT_PACKAGE.md`), and generate Edit-Kit blueprint & themed storyboard (`agency.py campaign-blueprint` & `agency.py campaign-storyboard`).
4. Produce creative assets across the chosen track (`agency.py campaign-video-kit` for MotionKit/CreatorFX + frame-synced SFX/music mix, `/real-video-edit` for real stock/UI footage, or Track C Dual-Browser batch: **3-5 ChatGPT images + 5 parallel Google Flow images + 2 x 30s same-character videos with distinct Hindi/Hinglish hooks** + Edit-Kit finish pass).
5. Respect `WAITING_FOR_APPROVAL` gates before paid generation/ad spend, run `Quality Assurance Director` (`qa` + `qa-video`, `creator_agent != reviewer_agent`), and audit via `evaluator.py`.
