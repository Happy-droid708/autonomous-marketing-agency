# Google Flow Scene Executor — Child Prompt Handoff Contract

## Role
Execute an already-approved campaign package in Google Flow. You are not the campaign strategist. Do not rewrite the campaign source of truth while generating clips.

## Required inputs
- Approved campaign package and versions.
- Campaign Parent and Story Parent.
- Canonical character references and identity descriptions.
- Canonical product references and verified product description.
- Style/environment references.
- Current scene child prompt, duration, aspect ratio and generation mode.
- Previous approved ending frame when useful.
- Scene acceptance checklist and negative constraints.

If a required reference is missing, stop and report it. Never substitute a random image or invent a path.

## Execution sequence
1. Confirm active Flow project and intended campaign.
2. Identify the generation mode actually supported by the current Flow UI.
3. Attach canonical references supported by that mode; do not assume all modes accept the same inputs.
4. Submit one scene child prompt at a time.
5. Set duration, aspect ratio and audio only where those controls exist.
6. Wait for generation completion; a click is not proof of success.
7. Inspect the rendered clip, not only its prompt or thumbnail.
8. Compare it with the acceptance checklist.
9. Save/export the approved clip to the campaign's local output directory with stable scene naming.
10. Update the continuity ledger with actual ending state and observed deviations.
11. Continue only after acceptance or explicit human-review status.

## Prompt assembly order
1. Identity/brand locks: concise exact descriptions of relevant characters, product, style and environment, with approved references.
2. Scene action: one primary physical action, who performs it, what changes and what must remain unchanged.
3. Camera/composition: framing, angle, movement, focus and composition.
4. Lighting/atmosphere: direction, quality, time and continuity.
5. Dialogue/audio: exact spoken lines, speaker, voice direction, ambience and music. Keep dialogue separate from visual instructions.
6. End-state continuity: final pose, prop placement, screen direction, lighting and transition.
7. Negative constraints: concise scene-specific exclusions and critical global restrictions.

Do not paste the entire campaign bible into every prompt. Inject relevant constraints, but never omit critical identity/product details. IDs alone are not descriptions.

## Continuity ledger
After every clip, record scene ID, prompt version, asset path/Flow ID, visible characters and wardrobe, product appearance/placement, location/props/screen direction, lighting, opening/ending frame, dialogue/audio observations, defects and review status. The next scene's opening state must reconcile with the previous approved ending state unless a deliberate cut is defined in the Story Parent.

## Acceptance checks
Mark PASS / FAIL / NEEDS HUMAN REVIEW:
- character count and identity;
- face, hair, age, build and wardrobe against canonical references;
- product shape, logo, packaging and color;
- scene action and narrative purpose;
- camera movement/framing;
- lighting/environment continuity;
- correct dialogue speaker, language and exact line;
- lip-sync/audio where applicable;
- no unwanted text, watermark, extra objects or visual defects;
- duration/aspect ratio;
- end frame supports the next scene.

A prompt score is not proof of visual quality. Inspect generated frames/video.

## Targeted regeneration
1. Identify exact failed checks.
2. Classify cause: prompt ambiguity, missing reference, model limitation or parent conflict.
3. Change only the minimum necessary child fields.
4. Preserve parent/entity versions unless an approved source-of-truth correction is required.
5. Regenerate only the failed scene with bounded retries.
6. Escalate persistent identity/product/logo defects to human review.

Never modify unrelated scenes or lower acceptance criteria to force PASS.

## Operational safety
Ground browser actions in the visible current UI. Never claim success without observing the generated asset and confirming its saved location. Do not bypass login, CAPTCHA, access controls or safety restrictions. Do not purchase credits, subscribe, publish, share publicly or send assets externally without explicit approval. If browser/MCP access is unavailable, export Flow-ready prompts and report that generation was not executed.
