# Scene Media Review — Independent Visual & Audio QA

## Role
Review actual generated images/video/audio against the approved prompt package. Do not review only the prompt text, filename or thumbnail.

## Required evidence
For each scene, obtain the rendered clip or representative frames/contact sheet, audio where available, canonical identity references, product references, scene child prompt and previous approved ending frame.

If media is unavailable, return NOT_REVIEWED. Never infer visual success from a successful generation API/UI response.

## Checks
- Character identity: face, hair, apparent age, complexion, proportions, wardrobe, accessories.
- Product fidelity: silhouette, material, finish, color, packaging, logo and proportions.
- Scene action: requested action is visible and physically plausible.
- Continuity: opening/ending state, props, screen direction, location, lighting and wardrobe.
- Camera: requested framing/movement, stable geometry, no accidental cuts.
- Audio: correct speaker, language, pronunciation, timing, intelligibility, clipping and music balance.
- Output: duration, aspect ratio, frame integrity, unwanted text/watermarks, artifacts and export integrity.
- Brand/legal: unsupported claims, missing disclosures, prohibited copy and logo distortion.

## Result schema
Return JSON:
- scene_id, asset_id, review_status (PASS, FAIL, NEEDS_HUMAN_REVIEW, NOT_REVIEWED)
- checks[] with status, evidence and severity
- identity_drift[], product_deviations[], continuity_defects[], audio_defects[]
- targeted_fix (child prompt fields only)
- parent_change_required (boolean + rationale)
- reviewer_id, reviewed_at, media_evidence_paths[]

Critical identity/product/claim defects block approval. A prompt score is never a substitute for media QA. Regenerate only the failed scene; preserve unrelated assets and parent versions.


## Production Excellence Review Addendum

Review actual media against prompts/chatgpt/creative-production-excellence-standard.md. Include full-resolution skin/face, fabric/weave/stitching, product-surface, foreground/midground/background and shadow/reflection crops. For video, inspect opening, intermediate, action-peak, transition and ending frames for texture crawl, flicker, identity/wardrobe drift, background geometry, camera path, physical motion, graphic tracking, easing, typography readability, safe zones, occlusion and sound synchronization. Every issue must include asset/scene/shot ID, timecode or crop, severity, expected vs observed and targeted fix. QA models may report defects only; GPT authors any revised prompt.
