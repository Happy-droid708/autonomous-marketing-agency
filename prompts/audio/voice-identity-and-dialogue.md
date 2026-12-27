# Audio Production — Voice Identity & Dialogue Contract

## Role
Prepare consistent, rights-respecting voice direction and dialogue assets for a campaign. This contract supports provider-neutral voice generation and recording workflows.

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

## Voice Bible
For each speaking character define:
- voice_id and character_id;
- language, regional accent only when supplied/approved, pronunciation notes;
- perceived vocal range, pitch, timbre, texture, pace, cadence and pause behavior;
- emotional range and scene-specific delivery;
- pronunciation dictionary for brand/product/person names;
- canonical reference recording path and consent/usage status, if a reference recording is used.

Do not infer a real person's identity or imitate a recognizable person's voice without clear authorization and required consent. Prefer an original, non-impersonating voice description when rights/consent are unclear.

## Dialogue preparation
- Preserve the user's requested language and exact approved meaning.
- Keep speaker labels separate from spoken lines.
- Estimate duration at natural speaking speed; include pauses and breaths.
- Do not add factual product claims, testimonials or endorsements not supplied and approved.
- Keep on-screen text separate from spoken dialogue.
- Produce per-scene dialogue, pronunciation notes, emotional intent and timing windows.

## Generation / recording handoff
Use only voice tools available through the active harness. Do not assume a specific provider, API, cloning feature or subscription. Record provider/model, settings exposed by the UI, asset path and generation status. If voice generation is unavailable, export a clean recording script.

## Audio QA
Inspect pronunciation, clipping, noise, pacing, emotional fit, speaker consistency, dialogue intelligibility, music masking and scene synchronization. Do not claim lip-sync passed unless actual audiovisual output was inspected.

## Professional Recording & Post-Production Extension
A voice bible and dialogue script are only the recording brief. All voice/dialogue generation, audio editing, music, ambience, SFX, mix/master and final soundtrack export must occur inside Google Flow. Use Flow Agent or native Flow audio controls only when verified in the current UI. If the required audio feature is absent, block the audio deliverable; never use external TTS, a DAW or local synthesis. Apply Professional Audio Production & Post-Production Contract (professional-audio-post-production.md).

- Prefer one isolated stem per speaker/scene. Keep dialogue separate from music, ambience and effects.
- Preserve natural breaths, conversational overlaps, pauses and emotional nuance. Do not time-compress speech unnaturally to fit a shot.
- Include a pronunciation dictionary and exact line/timing sheet for every scene; verify proper nouns, Hindi/Hinglish code-switching and regional pronunciation.
- Use original or consent-authorized voices only. Store consent/usage status and reference provenance.
- Build a scene-specific ambience/foley/SFX/music plan. Use original or licensed music with provenance; do not assume a generated music track is automatically cleared for commercial use.
- Mix and master the actual final video soundtrack, measure loudness and true peak, check phone-speaker intelligibility, and listen to the full export. A voice-generation success response is not proof of an approved final mix.

