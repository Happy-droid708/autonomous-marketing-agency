# Workflow: Flow-Native Creative Production & Continuous Improvement

## Absolute production rule

**Google Flow is the only creative media generation and editing environment.** All campaign images, reference/character stills, video, voice, dialogue, music, ambience, sound effects, motion graphics, captions, compositing, colour treatment, scene assembly, audio mix/master and final exports must be created or edited inside the authenticated Google Flow project.

No local renderer, FFmpeg composition, Python/Pillow graphics generation, synthetic audio, external video editor, DAW, TTS provider or second media-generation provider may create or modify campaign deliverables. This is a hard rule, not a preferred route.

The local harness is allowed to research, plan, write/hash GPT prompts, manage references, checkpoint browser actions, download/archive Flow outputs, inspect media, run QA/metadata measurements, compare versions and record learning. These activities do not alter the creative media. Any missing Flow capability blocks that operation; never silently fall back to an external editor/provider.

## Flow execution mode discovery (must happen on every new campaign)

1. Open the authenticated Google Flow desktop web app using the active harness browser. Never assume a feature from subscription tier, a previous campaign or documentation alone.
2. Inspect the actual visible UI and record timestamped screenshot/evidence references for:
   - Flow Agent availability;
   - image generation/editing;
   - video generation and video-to-video editing;
   - Scenebuilder / timeline sequencing, trimming and preview;
   - voice references/custom voices and narration;
   - music/background soundtrack and sound-effect generation;
   - motion graphics, exact text/logo treatment and animation;
   - audio timing, mix/master controls and final export.
3. If the new multi-shot Flow Agent is visible and usable, select it as the primary route. It can plan multi-shot videos, create visuals, narration and music, sync cuts, add motion graphics and make targeted fixes within one Flow conversation. Use its longer-form workflow where available.
4. Otherwise use classic Flow: generate image/video assets in the project, use Flow's native clip editing and Scenebuilder to assemble/reorder/trim/preview clips. Use native voice/audio controls only where actually exposed.
5. Build a capability report with provider=google_flow, observed_at, evidence_ref and a boolean per required capability. Run `scripts/flow_only_policy.py` validation before any paid generation.
6. If any required capability is unavailable, region-restricted, subscription-gated, failing or not verifiable, set campaign status `BLOCKED_FLOW_CAPABILITY_MISSING`, name the exact missing feature and stop that production stage. Do not route it to FFmpeg, MotionKit, a DAW, another model or another editor.

## GPT prompt authority (non-negotiable)

GPT is the sole author of every creative prompt and creative copy: campaign/story, screenplay, character/product/style/location reference, image, video, Flow edit, dialogue/voice, music, SFX, motion graphics, captions, negative and regeneration prompts.

- Research/browser tools collect evidence only. Gemini/other models may critique or identify defects only; they never author, rewrite or paraphrase prompts.
- Store exact GPT-authored prompt text, destination=google-flow-<operation>, prompt ID/version, source parent versions, reference IDs, status=APPROVED and SHA-256 in the campaign manifest.
- Run `scripts/gpt_prompt_gate.py` immediately before each Flow handoff. Submit the exact returned text unchanged.
- Flow Agent may reason and execute UI actions, but the submitted creative instruction must remain the approved GPT-authored text. Do not let agent-side creative rewriting override it. If the agent proposes edits, return the proposal to GPT for an approved version.
- Provider rejection or text limit returns to GPT for a new version. Never truncate, paraphrase or route to another model.

## Agents activated

- Creative Director: story territories, campaign idea and emotional arc.
- Brand Identity Specialist: verified brand rules and approved references.
- Visual Research Specialist: reference evidence and visual grammar only; no copying.
- AI Prompt Engineer: GPT prompt hierarchy and exact provider-ready Flow prompts.
- Production & Continuity Specialist: character, wardrobe, product, location, audio and scene continuity.
- Quality Assurance Director: independent review of actual rendered assets; never the creator of the reviewed asset.

## Production sequence

### Phase 1 — Brand, reference and evidence preparation
- Load isolated brand context and approved brand memory.
- Research audience, region, competitors and references with source provenance.
- Separate verified facts, user-provided claims, estimates, hypotheses and unknowns.
- Upload approved logos, product photographs, character references, fonts/brand reference images and licensed/user-supplied media into the correct Flow project. These are inputs, not generated campaign outputs.
- Do not copy competitor creative, actors, logos, slogans or protected layouts.

### Phase 2 — Creative design before generation
- Develop three distinct story territories, select the strongest and write a timed screenplay.
- Build Campaign Parent → Story Parent → Character/Voice/Product/Style/Environment bibles → Scene Child prompts.
- Lock character face, natural complexion, skin texture, hair, wardrobe/material, voice, product geometry, location, colour science, camera language and continuity.
- Prepare a shot-by-shot edit decision list, scene durations, dialogue timing, transitions, exact on-screen copy, graphics hierarchy/keyframes, audio cue sheet, safe zones and CTA.
- Red-team the claims, hook, story logic, pacing and feasibility.
- Obtain user approval before expensive/paid generation.

### Phase 3 — Generate every asset inside Flow
- Generate canonical character, product, style and environment stills using Flow image generation (Nano Banana or the currently available image model); inspect and approve them in the Flow project.
- Generate all video shots inside Flow using the appropriate currently available Flow model/mode and approved references.
- Generate voice/narration/dialogue, music, ambience and SFX inside Flow using its visible native audio features. Preserve voice identity and pronunciation across scenes.
- Use the same Flow project and Flow asset library/collections/stacks for versions and source tracking.
- Each asset record must include Flow project/asset ID, history/version reference, exact GPT prompt ID/version, screenshot evidence, timestamp and QA status.
- A local file copy is archival/inspection only; it must never be modified and re-imported as an externally edited final.

### Phase 4 — Edit and finish everything inside Flow
- Use Flow Agent when available for multi-shot planning, edit, voiceover, soundtrack, motion graphics, sync and targeted fixes.
- In classic Flow, use native video-to-video editing for shot fixes and Scenebuilder for sequencing, clip order, trim handles, preview and scene download. Apply only controls actually present in the observed UI.
- Create branded motion graphics in Flow: exact copy, typography hierarchy, logo placement, kinetic text, animated callouts, UI/data reveals, masks/tracking, easing, timing and transitions. Keep faces, products, logos and subtitles unobstructed.
- Create/edit captions, voice timing, music, ambience and SFX in Flow. Dialogue must remain intelligible; music must not mask it; audio and visual transitions must be synchronized.
- Perform colour/exposure/continuity refinement and all targeted visual edits in Flow.
- Maintain a version stack. Never overwrite the approved original; make a new Flow version and compare it with the source.
- If Flow cannot complete a required professional finishing operation in the current account/UI, block release and report the limitation. No external post-production workaround.

### Phase 5 — Independent quality assurance
Reviewers must inspect actual Flow output, not just prompts or thumbnails. Local inspection tools may read/measure but must not alter media.

**Visual:** story/pacing, composition, identity, natural skin microtexture, fabric weave/drape/stitching, product geometry/logo, environment depth, lighting continuity, physical motion, anatomy, temporal flicker/morphing, camera movement, colour, transitions, text spelling/readability, graphic tracking/occlusion, safe zones and CTA.

**Audio:** exact dialogue, pronunciation, voice identity, emotional delivery, lip-sync, music arc, ambience, foley, SFX, intelligibility, masking, clipping, clicks/pops, noise, abrupt edits, channel/phase issues and picture sync. Listen to the complete export on headphones and phone/laptop speakers.

**Technical:** inspect actual downloaded Flow export for file integrity, duration, resolution, frame rate, aspect ratio, audio stream/channel/sample rate and measured loudness/true peak. These are read-only checks; never normalize, transcode, remux or repair the final file outside Flow.

Use PASS / FAIL / HUMAN_REVIEW_REQUIRED with exact timecodes and evidence. Recheck the entire export after every Flow edit. Only independent QA can approve release.

### Phase 6 — Targeted iteration
- Classify each defect: prompt ambiguity, missing/poor reference, Flow capability/model limitation, continuity conflict, editing/mix issue or unsupported factual claim.
- GPT authors a new version of only the affected child prompt or Flow edit instruction.
- Regenerate/re-edit only the failed Flow asset/segment; preserve prior versions and approved parent bibles.
- Use bounded retries. Repeated failures escalate to human review or capability block; do not lower quality criteria to force a pass.

### Phase 7 — Continuous improvement
At campaign close, record append-only learning events using `scripts/flow_learning_loop.py`:
- QA defects and winning assets with exact evidence/timecodes;
- user feedback and approved/rejected creative decisions;
- prompt ID/version, Flow asset/history version and regeneration outcomes;
- real campaign metrics supplied from ad/analytics exports, with source and date.

Run `summarize_learning` to identify recurring defects and repeatable wins. Compare only like-for-like objective, audience, format, offer and time window. Separate evidence from hypotheses. GPT converts supported patterns into versioned proposed improvements; user approval is required before durable brand-memory changes. Never auto-rewrite prompts, auto-promote unapproved memory or fabricate performance metrics.

## Required campaign artefacts

- `strategy/SCREENPLAY.md`, `strategy/scene-graph.json`, storyboard and edit decision list.
- Character/product/style/environment/voice bibles and reference provenance.
- GPT-only prompt manifest with exact text/hash/destination/status.
- Flow capability report and browser evidence.
- Flow project ID, collection/asset IDs, version/history references and generation/edit event log.
- Scene continuity ledger and audio cue sheet.
- Independent visual/audio/technical QA report with timecodes.
- Append-only Flow learning events and learning summary.
- Final approved Flow export plus read-only archive copy and human approval record.

## Release gate

A campaign is not complete merely because Flow generated a clip. It is complete only when every requested image/video/audio/graphics asset and all editing are inside Flow, Flow's final assembled export is verified, independent visual/audio/technical QA passes, provenance is complete and the user approves the final deliverable.

If Flow access, a required feature, generation, editing, export or evidence is missing, report `BLOCKED` / `PENDING` and the exact next requirement. Never claim an asset or professional finish that was not observed.
