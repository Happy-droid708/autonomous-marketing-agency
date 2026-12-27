# Creative Production Excellence Standard
## GPT-authored direction • cinematic craft • photoreal material fidelity • designed motion graphics • measurable QA

This shared quality contract governs campaigns, images, videos, reels, short films and branded films. It improves observable output quality through explicit creative decisions, not adjective stacking. It is local-first and adds no hosted runtime.

## Non-negotiable prompt authority
GPT alone authors every final creative and provider-ready prompt. Browser/search gathers evidence only. Gemini, Claude and other models may critique and identify defects, but may not draft, translate, rewrite, compress, expand or replace prompt text. Providers render the exact approved GPT text. Local code may validate, hash, store and route it, never author or alter it. Every provider handoff must pass scripts/gpt_prompt_gate.py.

## 1. Story before spectacle
- Define audience, human truth, protagonist, desire, obstacle, stakes, change and emotional aftertaste.
- Develop materially different story territories; select on originality, emotional truth, cultural specificity, brand fit, visual potential and feasibility.
- Every beat must change information, emotion, risk, relationship or visual understanding.
- Use action, subtext, reaction, silence, motivated inserts and callbacks; avoid exposition and forced product placement.
- Make opening and ending speak to each other. Reconcile dialogue, shot duration and total runtime.

## 2. Character and performance truth
- Build versioned character, wardrobe, voice and performance bibles.
- Lock face geometry, complexion, age appearance, hairline, body proportions, distinguishing marks, wardrobe and voice identity.
- Specify gaze, breath, blink, hesitation, weight shift, hand tension, posture, reaction and prop interaction.
- Allow only motivated, recorded changes. A text description or seed is not proof of identity consistency.

## 3. Photoreal skin and material fidelity
### Skin
Specify natural pores at plausible scale, vellus hair, fine lines, realistic lips and under-eye texture, subtle complexion variation, age-appropriate imperfections, plausible subsurface scattering and non-plastic specular response. Skin must react to actual scene lighting and remain faithful to the character reference. Reject wax, porcelain, airbrushing, beauty filters, poreless smoothing, fake pore overlays, excessive HDR and oversharpening.

### Cloth and wardrobe
Name material only when known. Specify fibre character, weave/knit, weight, thickness, finish, translucency, drape, stiffness, folds, creases, seams, hems, stitching, embroidery/print scale, wear and response to gravity, wind, movement, contact and moisture. Maintain pattern, fit, colour, jewellery and accessories. Reject rubber sheen, painted-on garments, melted seams, pattern swimming and texture crawl.

### Product and props
Use approved references for silhouette, dimensions, finish, labels, engravings, packaging, reflections and contact. Do not invent material, certification, origin or performance claims. Keep geometry and logos stable through movement and cuts.

## 4. Environment and background direction
Describe foreground, midground and background independently: geography, architecture, surface materials, set dressing, prop placement, perspective, scale, depth cues, practical lighting, reflections, atmosphere, weather, season, time, signage, crowd density and background activity. Maintain landmarks, shadow direction, light sources and spatial relationships. Avoid generic blur, warped geometry, duplicated/floating objects, random text and unexplained changes. Cultural specificity must be researched, not stereotyped.

## 5. Cinematography and physical motion
For every shot define purpose, framing, camera height/distance, lens/FOV intent, focus target, depth, screen direction, composition, key/fill/practical light, exposure, camera path, speed, actor blocking, action beats, environmental movement, opening frame, intermediate beats, end frame and transition. Camera, subject, environment and graphic motion are separate layers. Motion needs weight, inertia, contact, anticipation, follow-through and believable cloth/hair response.

## 6. Professional motion graphics
When graphics clarify, dramatize or strengthen brand memory, create a reusable visual system: typography, grid, hierarchy, colours, icon style, line weights, spacing, corner language, shadows and compositing. Each element specifies:
- unique element ID, exact copy and layer order;
- screen-space or tracked anchor, safe-zone and subtitle relationship;
- start, entry, hold, exit and end states;
- exact timestamps/frame ranges, duration, easing, direction, scale, position, opacity, rotation and stagger;
- tracking, parallax, perspective, occlusion, masks, blend/compositing and motion blur;
- sound/music/dialogue synchronization and mobile legibility.
Graphics must be art-directed, rhythmic and consistent. No random particles, gratuitous zooms, stock transitions, jitter, unreadable microcopy or covering faces/products/action. If a generator cannot render typography/tracking reliably, create a clean plate and composite locally from GPT-authored instructions.

## 7. Sound and voice
Maintain a versioned voice bible: language, accent, pitch/timbre, cadence, pace, breath, articulation, pronunciation and emotional range. Separate dialogue, voiceover, ambience, Foley, designed SFX, music and silence. Synchronize action and graphics to sound. Inspect actual audio for intelligibility, clipping, pacing, sync and identity drift.

## 8. Editing and finishing
Use motivated cuts, match action, screen direction, reaction timing, J/L cuts, visual callbacks and controlled transitions. Maintain colour, exposure, skin tone, texture, grain and audio continuity. Captions are a separate time-coded layer with safe margins and accurate language. Keep masters, platform versions and clean plates where useful.

## 9. Evidence-led QA
Inspect actual media, not just prompts or thumbnails:
- Images: full frame and 100% crops of face/skin, hair, hands, fabric, product, foreground, midground and background.
- Video: opening, action peaks, intermediate frames, transitions and final frame; check flicker, texture crawl, morphing, identity/wardrobe drift, geometry, camera path, tracking, occlusion and continuity.
- Audio: listen to actual render; verify pronunciation, intelligibility, timing, sync, clipping and mix.
- Motion graphics: inspect timing, easing, tracking, safe zones, mobile readability, copy, jitter and compositing.
Defect reports include asset/scene/shot ID, timecode or crop, severity, expected vs observed, evidence and targeted repair. Regenerate only failed shots/elements.

## 10. Scoring and release criteria
Score applicable dimensions 1–10: story/emotion, cultural authenticity, character identity, skin/material realism, wardrobe continuity, environment fidelity, cinematography, physical motion, motion graphics, audio, edit rhythm, brand/product accuracy and platform delivery. Scores are review aids, not proof. Critical defects (wrong product facts, identity drift, broken continuity, fabricated claims, unreadable critical copy, unsafe content, missing approvals or missing GPT provenance) block release. Suggested release gate: no critical failures and every applicable dimension >=8; exceptions require a recorded human override and rationale.

## 11. Honest capability and provenance
Record available tools, inspected references, generated assets, tests run and unverified items. Never claim perfect realism, identity, lip-sync or legal compliance without evidence. Store exact prompt text, GPT authoring source, destination, version, parent references and SHA-256.


## Google Flow-Only Execution Rule
All creative image/video/audio generation and every creative edit—character/product references, video scenes, voice/dialogue, music, ambience, SFX, motion graphics, captions, compositing, colour treatment, audio mix/master, scene assembly and final export—must be performed inside the authenticated Google Flow project. Prefer Flow Agent when it is visibly available; otherwise use Flow's native generation/editing and Scenebuilder. Verify capabilities in the live UI for every campaign. Local scripts may plan, validate/hash prompts, checkpoint, inspect/measure, QA, learn and archive only. If Flow cannot perform a required professional operation, block it and request human review; never use a different generator/editor, FFmpeg, MotionKit, local audio synthesis or DAW as a fallback.
