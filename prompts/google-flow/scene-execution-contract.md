# Google Flow — Complete Generation, Editing & Finishing Contract

## Authority and scope
Google Flow is the sole creative media environment for this agency. Every generated or edited campaign image, character/product reference, video, voice, dialogue, music, ambience, SFX, motion graphic, caption, composite, scene assembly, grade, mix/master and final export must remain inside the same authenticated Flow project.

GPT is the sole author of all creative prompts and copy. The active harness operates the visible Flow UI, records evidence and checkpoints. Local code may validate prompts, manage state, inspect/measure media and archive exports, but may not generate or modify creative media.

## GPT-only prompt handoff
1. GPT authors each destination-specific Flow prompt: image, video, video edit, voice, music, SFX, graphics, caption, targeted fix and regeneration.
2. Persist exact prompt text with `authoring_source=GPT`, prompt ID/version, `destination=google-flow-<operation>`, parent versions, reference IDs, approval status and SHA-256.
3. Validate with `scripts/gpt_prompt_gate.py` immediately before handoff.
4. Submit the exact returned text unchanged. Browser automation may only populate the visible Flow UI and set non-creative controls.
5. Flow Agent may execute multi-step operations but must not replace GPT-authored creative text. Any proposed prompt change returns to GPT for authorship/versioning.
6. Never use Gemini/Claude/another LLM or provider prompt enhancer to rewrite the instruction. Reviewers may return defect findings only.

## Flow mode selection and capability proof
At the start of every campaign, inspect the authenticated desktop UI and save timestamped screenshot evidence.

- **Flow Agent mode:** use when the Agent toggle is visibly available and operational. The current Agent preview can plan/generate/edit multi-shot videos, create visuals, voiceovers and music, synchronize cuts, add motion graphics, and make targeted fixes within one conversation. Availability may be limited by account/region/rollout.
- **Classic Flow mode:** otherwise use available native image/video generation, video-to-video edits, Flow's asset library/history, and Scenebuilder for clip sequencing, reordering, trimming and preview. Use voice references/custom voices and native audio only where the UI exposes them.
- **Hard capability gate:** verify image generation, video generation/edit, scene assembly, required voice/audio, motion graphics/captions, mixing/mastering and final export for the specific deliverable. Run `scripts/flow_only_policy.py` with provider, timestamp, evidence reference and capability booleans. Missing features mean BLOCKED, never an external fallback.

## Inputs required
- Approved campaign/story parent and scene child.
- Canonical character, product, style and environment references stored in the Flow project.
- Approved voice bible: stable identity, language/accent, pitch/timbre/cadence, pronunciation and consent/usage status.
- Exact dialogue, music and SFX brief.
- Scene action, shot purpose, camera/framing, lighting, duration, aspect ratio and opening/ending continuity.
- Motion-graphics/caption specification and mobile safe zones.
- Acceptance checklist and approved prompt record.

If a consequential reference or fact is missing, ask for it or mark it unknown. Never invent product specifications, logos, claims, voice permissions or source licences.

## End-to-end Flow production sequence

### A. Build the creative project
Create one Flow project per campaign. Upload approved brand logos, product/reference photographs, character images, style/location references and user-supplied media. Organize with collections and clear asset names. Confirm every upload is visible in the project.

### B. Generate canonical images in Flow
Use Flow's currently available image model for character views, product frames, storyboards, location/style frames and graphic assets. Inspect and approve each asset in Flow before using it as an ingredient. Preserve identity and product truth. Do not create graphics or images with local scripts.

### C. Generate video and native audio in Flow
Use the appropriate Flow video model/mode, canonical ingredients and exact GPT-authored scene prompt. Where supported, generate synchronized dialogue, ambience and SFX; use voice references/custom voices to maintain speaker identity. Generate narration/music through Flow Agent/native Flow audio features when visible. If a requested sound layer is not supported in the current Flow UI, block that layer and the final campaign rather than synthesizing it elsewhere.

### D. Edit and assemble in Flow
- Prefer Flow Agent for multi-shot story planning, clip creation, narration, soundtrack, motion graphics, cut synchronization and targeted corrections when available.
- In classic Flow, use native video-to-video editing for source footage/shot fixes and Scenebuilder for clip order, trimming, sequencing and preview.
- Make all title cards, typography, lower-thirds, animated callouts, logos, diagrams, UI overlays, masks, tracking and captions inside Flow.
- Make all dialogue timing, music, ambience, foley/SFX, audio balancing and final soundtrack inside Flow.
- Make colour/exposure refinements, continuity corrections, transitions, crops and final assembly inside Flow.
- Keep each version in Flow's history/asset stack; never overwrite the approved parent asset.

### E. Material and motion realism
**Skin:** natural pores, vellus hair, fine lines, subtle pigmentation variation, realistic lips/under-eye detail, plausible subsurface scattering and non-plastic highlights. Reject waxy, airbrushed or frame-varying faces.

**Cloth:** specify material, weave/fibre, weight, thickness, finish, translucency, drape, folds, seams, stitching, embroidery/print scale and physical response. Reject rubber sheen, painted-on cloth, texture crawl and pattern swimming.

**Environment:** define foreground/midground/background, architecture, surface materials, props, practical lights, reflections, atmosphere, depth, weather and background activity. Reject warped geometry, floating props and inconsistent shadows.

**Physical motion:** separate actor, object, camera, environmental and graphic motion. Specify anticipation, inertia, contact, follow-through and physically plausible camera movement.

### F. Professional motion graphics
For every element specify exact approved copy, element ID, typeface/weight/hierarchy, brand palette, grid, layer order, anchor, bounding box, start/hold/end state, keyframe timing, duration, easing, direction, position, scale, opacity, rotation, stagger, tracking, parallax, perspective, occlusion, mask, transition and synchronized sound cue. Keep text legible at mobile size and within platform safe zones. Do not cover faces, mouths, product details or CTA. If Flow cannot accurately render exact copy/logo/tracking, keep the asset BLOCKED for a Flow-native correction; do not add graphics locally.

### G. Professional sound
Create a scene-level cue sheet for dialogue, voiceover, music, ambience, foley and SFX. Lock voices and pronunciation across scenes. Use original Flow-generated material or properly licensed user-supplied material uploaded to Flow. Mix dialogue clearly above music; design a coherent music arc; synchronize sound effects to picture and motion graphics. Inspect the complete soundtrack. Never assume generated music is commercially cleared without checking applicable terms.

### H. Export and verification
Export the final assembled scene/master directly from Flow. Read-only local QA may verify file integrity, dimensions, frame rate, duration, codec, audio stream, channel layout, sample rate, loudness and true peak; it may not transcode, normalize, remux, composite or repair the file. A render/download toast is not proof of a valid export.

## Evidence and continuity
For every Flow operation record:
- campaign/project ID and operation;
- Flow asset ID and history/version ID;
- exact GPT prompt ID/version/hash;
- visible UI screenshot/evidence reference and timestamp;
- input reference asset IDs;
- observed result, status and QA findings.

After each scene, update the continuity ledger with visible character/wardrobe, product state, location/props, screen direction, lighting, opening/ending frame, dialogue/audio observations and defects. The next scene inherits the approved previous ending state unless the screenplay calls for a deliberate transition.

## Acceptance checks
- Character identity, face, hair, age/build, skin and wardrobe continuity.
- Product geometry, colour, logo, packaging and factual accuracy.
- Action, anatomy, physical contact, camera and environment continuity.
- Natural skin/fabric texture and temporal stability; no flicker, morphing or texture crawl.
- Correct dialogue, speaker identity, pronunciation, lip-sync and emotional performance.
- Music, ambience, foley and SFX quality, intelligibility, sync and clean transitions.
- Motion graphics exact copy, correct logo, hierarchy, tracking, easing, timing, safe zones and readability.
- Full video playback, full audio listen and technical export checks.

## Targeted iteration
1. Record exact defect and timecode with evidence.
2. Identify whether the cause is source reference, prompt ambiguity, continuity, Flow limitation or execution error.
3. GPT authors a new version only for the affected Flow asset/segment.
4. Re-edit/regenerate that item inside Flow; preserve prior history versions.
5. Re-run full relevant QA. Bounded retries only; repeated failures require human review or capability block.

## Continuous improvement
Append QA defects/wins, user decisions, regeneration results and actual performance outcomes to the Flow learning ledger. Summarize recurring patterns across comparable campaigns. GPT turns supported findings into versioned improvement proposals; only user-approved decisions may update durable brand memory. Never auto-rewrite prompts, lower acceptance criteria or invent metrics.

## Release gate
A Flow generation is not a finished campaign. Release only after all requested generation and editing occurred in Flow, the final Flow export is verified, independent visual/audio/technical QA passes, provenance is complete and human approval is recorded. Otherwise status remains BLOCKED, PENDING or HUMAN_REVIEW_REQUIRED.
