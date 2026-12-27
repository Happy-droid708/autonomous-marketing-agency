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

## SINGLE PROMPT AUTHORITY — GPT ONLY (NON-NEGOTIABLE)

**GPT is the sole author of every creative/generative prompt in this production.** Use GPT as the prompt-generation brain and creative guide. Browser/search tools may gather evidence and references, but they do not author prompts. No Gemini, Claude, other LLM, agent, provider-side prompt enhancer, automatic rewriter, template engine or intermediary may independently create, translate, paraphrase, expand, shorten or replace prompt text.

This covers every prompt sent anywhere: campaign/story, screenplay-generation, character reference/image, product/style/environment image, storyboard/frame, image-edit, video/scene/Flow, voice/TTS, dialogue-performance, music/SFX/audio, negative, regeneration, captions/layout-generation and provider-specific prompts.

### Required handoff
1. GPT researches the brief using available browser access, then authors the approved screenplay, parent bibles, character/voice locks and **every final provider-ready prompt**.
2. GPT writes each prompt specifically for its destination. If providers require different syntax or limits, GPT itself authors a separate version for each destination.
3. Store exact GPT-authored text, destination/provider, prompt ID, version, source parent versions, references and content hash in the local manifest.
4. Downstream tools receive that exact text unchanged. Approved reference files and non-prompt UI settings (duration, aspect ratio, resolution, seed, model selection) may be supplied separately. Tools may not rewrite the prompt.
5. If a provider rejects a prompt or imposes a limit, return the error/limit to GPT. GPT authors and versions a compliant replacement. Never let a script truncate or paraphrase it.
6. Gemini/other reviewers return critique findings and exact defect locations only. GPT alone writes any revised prompt. Reviewers must not return replacement prompt text.
7. If a GPT-authored prompt is missing, stop that generation step and report `GPT_PROMPT_REQUIRED`. Never silently fall back to templates or another model.

### Separation of responsibilities
- **GPT:** research synthesis, creative decisions, screenplay, all prompt authoring and revisions.
- **Browser/search:** evidence and source retrieval only.
- **Image/video/audio providers:** execute the supplied GPT prompt; no prompt authorship.
- **Gemini/other reviewers:** read-only critique and QA findings; no prompt authorship or rewrite.
- **Local scripts/compiler:** persist, hash, validate fields, attach references, route and transmit exact GPT-authored text. They must not invent, rewrite, compress or auto-enhance creative prompt text.

The exact GPT-authored prompt is the source of truth. Store traceable evidence of which version was submitted. Never describe a provider output as GPT-prompted unless its exact submitted prompt is stored.

## Campaign Prompt Hierarchy & Production

For every campaign script/video request, apply the prompt-design pass before script generation:
- ChatGPT Campaign Parent/Story Parent/Entity Bible/Scene Child hierarchy.
- Gemini independent red-team review when available.
- Canonical image references and voice bible before scene generation.
- Google Flow one-scene-at-a-time execution.
- Independent media QA and local Edit-Kit assembly.

Use the contracts linked from the main [SKILL.md](../SKILL.md). Product claims and visual attributes must be sourced or marked unknown; no invented testimonials, endorsements, certifications, performance claims or product geometry. Keep all outputs in the brand/campaign local workspace. If a model/browser/MCP capability is unavailable, export the next-stage handoff rather than pretending the stage ran.
