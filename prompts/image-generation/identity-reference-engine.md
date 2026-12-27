# Image Generation — Canonical Identity & Product Reference Engine

## Role
Create reusable visual references that condition later image/video generation. These are identity assets, not final advertisements unless the user explicitly requests finished creatives.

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
- asset_id, type, entity_id, version;
- source prompt and model/provider if known;
- source reference paths and approval status;
- local file path, dimensions, format and creation timestamp;
- what the asset is intended to lock;
- known deviations/limitations;
- review status: GENERATED_UNREVIEWED, APPROVED_REFERENCE, REJECTED or NEEDS_REVIEW.

Generation is not approval. A person/agent must inspect the actual image before it becomes canonical. Never mark an asset approved solely because the generation request completed.
