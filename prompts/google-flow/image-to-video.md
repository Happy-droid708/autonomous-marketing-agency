# Google Flow Prompts: Image-to-Video & Browser Execution Checklist

## Illustrative Motion Structure — Not a Submission Prompt

This example is a reference for the kinds of details a prompt may need. **Never submit this template or its placeholders to a provider. GPT must author the complete final image-to-video prompt for the specific asset, scene, provider and duration.** The template is not an alternate prompt source.

## Image-to-Video Motion Prompt Template
```text
Animate the uploaded reference image of {product_name} with subtle, physically plausible motion:
- Camera: Slow 10-degree orbital push-in over {duration_sec} seconds.
- Lighting: Gentle caustic light sweep across the gemstone facets; soft shimmer on metal setting.
- Background: Keep {background_style} steady and clean so brand headline/logo safe zones remain undisturbed.
- Continuity: Lock product/character geometry, skin/fabric microtexture, lighting direction, and color exactly to the input frame.
- Realism & No-Backstage: Physically accurate grip/contact shadows; zero floating objects, zero plastic smoothing, zero backstage crew/rigs/monitors/equipment reflections.
- Avoid: Morphing facets, melting metal edges, flicker, artificial digital glitches, hex/coding text, or random visual artifacts.
```

## Mandatory Browser Execution Checklist (Google Flow)

Gemini is not a prompt author or image/video generation step in this workflow. If used for critique, it is read-only. Submit only the exact GPT-authored prompt and verify the field value matches the saved prompt text byte-for-byte.
1. **Inspect State**: Verify active tab URL and authenticated user session (`list_pages` + `take_snapshot`). Never bypass auth or limits.
2. **Upload Verification**: Upload product/reference image -> wait for thumbnail/preview confirmation in DOM before proceeding.
3. **Prompt Verification**: Fill prompt field -> read back field value to verify zero truncation.
4. **Generation Wait**: Click Generate -> verify generation-in-progress state -> wait cleanly until final output renders (handle timeouts by refreshing snapshot, never assuming completion).
5. **Visual Inspection**: Capture screenshot / inspect rendered output for defects before downloading.
6. **Save & Log**: Store asset in `campaigns/<campaign_id>/generated-assets/`, update `usage_metrics` (`browser_operations`, `generation_attempts`, `failed_generations`), and hand off to Quality Assurance Director (different agent).

 
# HIGH-FIDELITY TEXTURE + PROFESSIONAL MOTION GRAPHICS — VIDEO PROMPT RULES

Every scene prompt must describe what the viewer can actually see and how it changes over time. Do not rely on generic “cinematic”, “realistic” or “beautiful background” wording.

## A. Skin realism
For visible faces, specify natural pores, fine vellus hair, subtle tonal variation, fine lines, realistic lips/under-eye detail, age-appropriate texture, plausible subsurface scattering and physically coherent highlights. Keep complexion and facial identity locked. Explicitly prohibit waxy/plastic/porcelain skin, airbrushing, beauty filters, poreless smoothing, fake pore overlays and excessive sharpening/HDR.

## B. Cloth realism
Specify garment material and tactile properties: weave/knit, fibre texture, weight, drape, folds, creases, stitching, seams, hems, embroidery/print, translucency, finish and wear. State how fabric responds to body movement, gravity, wind and contact. Preserve garment cut, colour, pattern and accessories through the clip. Prohibit melted seams, rubbery shine, painted-on fabric, pattern swimming and texture flicker.

## C. Background realism and continuity
Describe foreground, midground and background as separate layers, with real spatial relationships, architecture, surface texture, props, signage, lighting, reflections, atmosphere, weather/time and background action. Keep geometry, perspective, shadows, landmarks, practical lights and prop placement coherent throughout the shot. Avoid warped architecture, duplicated objects, floating props, random text and artificial blur.

## D. Motion and motion graphics
Specify physical motion independently from graphic motion:
1. **Camera:** locked/tripod, pan, tilt, dolly, track, crane, handheld or orbit; direction, speed, path, start/end framing and motivation.
2. **Subject/action:** exact blocking, gestures, eye line, timing, weight transfer, cloth/hair response and interaction/contact.
3. **Environment:** wind, foliage, smoke, rain, reflections, crowds, vehicles or other movement—only when justified.
4. **Motion graphics:** when useful, include polished kinetic typography, animated titles, lower thirds, icons, diagrams, product labels/callouts, UI overlays, tracked graphics, particles, masks, wipes, transitions and animated CTA/end cards. Define exact copy, font/style, hierarchy, grid, colour, anchor, layer order, entry/hold/exit, keyframe timing, duration, easing, direction, position/scale/opacity/rotation, stagger, tracking, parallax, perspective, occlusion, motion blur and synchronization to dialogue/music/SFX. Respect safe zones and mobile legibility. Graphics must be stable, intentional and consistent—not random decorative clutter.
5. **Temporal continuity:** define opening frame, intermediate beats and final frame; preserve character face, skin, costume, product geometry, background layout, light direction and screen direction. Avoid morphing, flicker, texture crawl, jitter, rubber motion and sudden unexplained changes.

If a provider cannot render legible text, complex tracking or exact graphic choreography, request a clean plate and create the graphic in local editing/compositing using the exact GPT-authored motion specification. Do not allow another model or template to write or rewrite the prompt.

## E. Shot-level required prompt structure
For each scene provide: scene/shot ID; narrative purpose; duration/aspect ratio; reference assets; locked identity and wardrobe; skin/fabric details; layered environment; lens/framing/focus; lighting; camera path; subject choreography; environmental motion; motion-graphics plan with exact timings; audio/sync cues; negative constraints; final-frame state; and observable acceptance criteria.

## F. Render review
Inspect multiple frames across the whole clip, including opening, action peaks, transitions and final frame. Check skin and fabric stability, character/wardrobe continuity, background geometry, realistic motion, camera path, graphic tracking, typography legibility, safe zones, occlusion, flicker and audio sync. Do not approve from a single thumbnail. Log timecodes and regenerate only failed shots.

## Professional Audio and Finishing Requirements
Image-to-video output is raw scene material. For every shot, GPT must provide a destination-specific audio brief covering dialogue/voice identity, ambience, foley, music and sound effects, with exact timing and sync points. If the image-to-video mode cannot generate reliable dialogue or audio, generate the visual cleanly and create audio as separate stems in the approved audio workflow; do not force weak native audio into the final cut.

Finish the assembled sequence with professional editorial pacing, custom motion graphics, captions, colour correction, sound design and mastering. Review the full picture and full mix after export. Follow ../../audio/professional-audio-post-production.md and ../../video/professional-video-post-production.md. Generated clips alone are never a final deliverable.

