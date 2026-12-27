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

## Indian Cinematic Master Production Standard

For Indian narrative campaigns and character-led video, apply [Indian Cinematic Master Production Prompt](../prompts/chatgpt/indian-cinematic-master-production-prompt.md) before the ordinary prompt hierarchy. It governs browser-grounded regional research, screenplay quality, canonical character/voice locks, senior-DOP shot design, actual image/video inspection and targeted scene regeneration. Keep all work inside the existing local campaign workspace and existing harness/provider capabilities.

## Campaign Prompt Hierarchy & Production

For every campaign script/video request, apply the prompt-design pass before script generation:
- ChatGPT Campaign Parent/Story Parent/Entity Bible/Scene Child hierarchy.
- Gemini independent red-team review when available.
- Canonical image references and voice bible before scene generation.
- Google Flow one-scene-at-a-time execution.
- Independent media QA and local Edit-Kit assembly.

Use the contracts linked from the main [SKILL.md](../SKILL.md). Product claims and visual attributes must be sourced or marked unknown; no invented testimonials, endorsements, certifications, performance claims or product geometry. Keep all outputs in the brand/campaign local workspace. If a model/browser/MCP capability is unavailable, export the next-stage handoff rather than pretending the stage ran.
