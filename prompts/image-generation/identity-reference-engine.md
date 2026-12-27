# Image Generation — Canonical Identity & Product Reference Engine

## Role
Create reusable visual references inside the campaign's authenticated Google Flow project. Google Flow is the only image-generation/editing environment for these assets. These are identity assets, not final advertisements unless the user explicitly requests finished creatives. Never route image creation to ChatGPT image generation, Gemini image tools, Canva, local Python/Pillow or another provider.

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

## Before generation
Read the approved Campaign Parent and relevant Character/Product/Style/Environment bibles. Confirm the active brand and campaign workspace. Identify whether the user requested reference sheets, product packshots, environments, or final campaign creatives. Do not infer an image deliverable when the request is only for text.

## Character reference set
For each approved character, create only the views needed by downstream production:
- clean front portrait, three-quarter portrait, side profile;
- full-body wardrobe reference;
- expression sheet with restrained natural expressions;
- optional pose/hand interaction reference when a scene requires it.

Preserve face geometry, apparent age, complexion, hair, body proportions, wardrobe, accessories and distinguishing marks. Keep the same neutral lighting/background where useful for comparison. No collage labels or embedded typography unless explicitly requested.

## Product reference set
Use user-supplied or approved brand product photos as truth. Preserve exact silhouette, proportions, material, color, finish, packaging, logo placement and distinctive features. Do not beautify, redesign, add components, invent certification marks, or alter product claims. If the reference is ambiguous, ask for a clearer source instead of fabricating detail.

## Style and environment references
Create separate reference assets for palette, lighting, lens/texture, composition, location layout and recurring props. Do not copy a competitor's logo, actors, distinctive campaign layout or protected artwork. Extract general visual grammar only.

## Output contract
For every generated asset, record:
- Flow project ID, Flow asset ID, Flow history/version ID, type, entity_id and version;
- exact GPT prompt ID/version/hash and active Flow image model;
- source reference paths and approval status;
- screenshot evidence, timestamp, archived local path, dimensions and format;
- what the asset is intended to lock;
- known deviations/limitations;
- review status: GENERATED_UNREVIEWED, APPROVED_REFERENCE, REJECTED or NEEDS_REVIEW.

Generation is not approval. A person/agent must inspect the actual image before it becomes canonical. Never mark an asset approved solely because the generation request completed.

 
# SKIN, FABRIC, PRODUCT AND ENVIRONMENT REFERENCE DETAIL

Reference generation must make material fidelity inspectable, not just establish a face or silhouette.

For each character reference set, include:
- neutral, consistent lighting close-up that shows natural pores, fine vellus hair, subtle tonal variation, fine lines and realistic skin highlights without beauty retouching;
- full-body and detail views that reveal the actual garment's weave/knit, fibre texture, weight, drape, stitching, seams, hems, embroidery/print, folds and finish;
- separate wardrobe detail crops for difficult fabrics, jewellery, footwear and accessories;
- environment reference views showing foreground/midground/background, architecture, floor/wall/ceiling materials, prop placement, signage, practical lights, reflections and spatial depth.

Avoid waxy skin, poreless smoothing, fake texture overlays, plastic/rubbery cloth, melted seams, pattern drift, generic blur, warped architecture and random text. Use approved source references when available; distinguish observed material facts from inferred visual approximations. Preserve skin tone, identity, garment cut and exact design across the reference set.

Create environment and material references as reusable canonical assets, with IDs, versions, source/provenance and approval status. Inspect face, fabric, product and background crops at full resolution before marking a reference approved.
