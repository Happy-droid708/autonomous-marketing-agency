# Google Flow Prompts: 30-Second (`15s + 15s`) Multi-Character Story Production

Build **complete multi-asset campaign batches inside Google Flow SceneBuilder** (`https://flow.google.com/`):
1. **5 Flow Images in One Batch (`5` parallel stills):** Generate all **5 photorealistic character-locked keyframe/ad stills in one batch** using the locked canonical character ingredients (`references/characters/<character_id>/`) and Master Photorealistic Engine rules.
2. **2 x 30-Second (`15s + 15s`) Videos — Distinct Hooks, Same Character:** Produce **2 full 30-second vertical (`9:16`) videos** (`video-01` and `video-02`), each driven by **4 sequential Flow clips (~7.5s each)** in **Flow SceneBuilder**. Both videos **MUST share the exact same locked character identity, facial geometry, wardrobe, and voice**, while **Video 1 and Video 2 each open with their own distinct Hindi/Hinglish hook**.

Never deliver a single 8-second clip or a single-video/single-image stub as a complete dual-browser campaign.

## Two-Act (`15s + 15s`) Story Structure Inside Google Flow
Each 30-second video combines **4 sequential Flow clips (~7.5s–8s each)** assembled and trimmed in **Flow SceneBuilder**:

| Act | Time Window | Flow Clips | Narrative Purpose | Audio / Multi-Character Voice Rule |
|---|---|---|---|---|
| **Act 1** | `00s–15s` | Clip 1 (`0–7.5s`) + Clip 2 (`7.5–15s`) | **Scroll-Stop Hook & Relatable Conflict** — Two characters in an everyday grounded setting hitting the exact pain point (generic copy-paste readings, per-minute meter stalling, lost item panic, family marriage tension). | Character A + Character B speak natural, distinct dialogue lines (~14–16 words per clip) with matching lip-sync/emotion + room tone and ambient sounds. |
| **Act 2** | `15s–30s` | Clip 3 (`15–22.5s`) + Clip 4 (`22.5–30s`) | **Brand Turn, Visual Proof & Payoff CTA** — Smooth Flow SceneBuilder cut/extend into the product reveal, clean anchored screen proof (only when legibility requires it), Character A/B relief payoff, and clean brand lockup + CTA safe zone. | Specialist/Brand Voice (Character C) or Character B delivers the payoff + crisp CTA beat; restrained music swell under dialogue. |

## Master Photorealistic Production Engine Rules (`photorealistic-video-engine.md`)
Always apply all 16 pillars from [photorealistic-video-engine.md](photorealistic-video-engine.md) alongside Indian DNA & language accuracy:
- **Authentic Indian DNA & Hindi/Hinglish Accuracy:** Authentic urban/family Indian settings, expressive relatable casting, natural conversational Hindi/Hinglish (`14–16` words per `7.5s` clip, zero typos).
- **Physically Accurate Device Grip & Conditional Floating UI:** Natural hand/finger contact pressure and reflections on any phone/device; ONLY render subtle emerging anchored UI when audience legibility requires seeing the screen—never sci-fi holographic clutter or floating screens.
- **Skin & Fabric Microtexture (Zero Plasticity):** Authentic skin pores, fine vellus hair, natural subsurface scattering, and real textile weave/seams/folds (cotton, linen, silk behave differently). Zero wax/beauty-filter smoothing.
- **Professional Optics Without Backstage Exposure:** Motivated cinema lens depth and subtle natural optical settle when physical—**STRICT NO-BACKSTAGE RULE:** never reveal cameras, crew, lighting rigs, C-stands, clapperboards, monitors, or crew reflections.
- **Zero Coding, Color-Code, or Technical Jargon:** Describe colors, lighting, and actions purely in natural visual prose—never write `#hex` codes, JSON braces, hashes, or technical engineering acronyms anywhere inside video prompts or on-screen text.

## Partitioned Scene-by-Scene Generation Context & Flow Prompt Compiler
Before generating any clip, run the 5-level Prompt Intelligence & Flow Compiler (`agency.py prompt-architect --brand-id <id> --brief "..."`) OR complete the 6-Phase Character Identity sequence (`lock-character-bible`, `approve-character-phase`, `develop-storyline`, `plan-scene-graph`, `build-scene-context --provider google_flow`).
- **Reusable Identity Locks:** Every scene references `CHAR_XXX`, `PROD_XXX`, `STYLE_001`, and `ENV_001`, injecting compressed natural-language descriptions directly into each self-contained Flow prompt (never relying on Flow memory across clips).
- **11-Dimension QC & Targeted Regeneration:** Score every compiled scene 1–10 (`agency.py qc-prompts`); regenerate only failing scenes (`agency.py regenerate-scene-prompt`) or propagate parent edits selectively (`agency.py propagate-parent`) without rebuilding unaffected scenes.
- Keep the immutable parent identity section separate from scene action/camera/dialogue instructions, attach canonical master references (`references/characters/<character_id>/`) and approved voice references/IDs every time, and treat any previous approved scene's ending frame strictly as supplementary continuity—never as a replacement for the canonical master identity. Never assume text prompts alone guarantee identity consistency. After generating each clip, validate both Phase 4 visual identity (`agency.py validate-scene-identity`) and Phase 5 AV synchronization (`agency.py validate-av-sync`).

```text
[FLOW SCENEBUILDER PROJECT: {campaign_slug}] [ASPECT RATIO: 9:16]
[ACT {1|2} — SCENE {scene_id} ({start_sec}s–{end_sec}s of 30s)]

{identity_prompt_section_from_campaign_parent_bible}

{scene_prompt_section_action_camera_environment_and_dialogue}

Negative Constraints & Safe Zone:
{negative_prompt_section}. Keep upper 14% and lower 25% unobstructed for Reels/Shorts UI & post CTA. No on-screen speaker labels or subtitle clutter, no extra fingers, no warped faces, no watermarks.
```

*(Note: Generative video models condition probabilistically on reference images and cannot guarantee 100% biometric identity lock; run `agency.py validate-scene-identity` after every clip and regenerate only failing scenes within bounded retries.)*

## Mandatory Flow SceneBuilder Editing Checklist
1. **Generate Act 1 Clips (1 & 2)** using Ingredients/Frames-to-Video or Text-to-Video (`9:16`, Audio/Voice enabled).
2. **Add to Scene & Extend / Cut in SceneBuilder** so Clip 1 -> Clip 2 flows seamlessly across `0–15s` with continuous character identity.
3. **Generate Act 2 Clips (3 & 4)** from the ending frame of Clip 2 (or via SceneBuilder `"Extend"` / `"Jump to"`), maintaining consistent characters/environment through `15–30s`.
4. **Verify Inside Flow Player**: Watch the full `30s` timeline end-to-end inside Flow to verify lip-sync/multi-character voices, `15s + 15s` pacing, and zero visual morph defects before exporting MP4.
5. **Browser Pre-Flight Rule**: Requires `chrome_devtools` tools (`list_pages`, `select_page`, `take_snapshot`, `take_screenshot`, `click`, `fill`, `upload_file`, `evaluate_script`). If any are disabled, report the exact blocker rather than substituting a still-image slideshow.

## Mandatory Professional Audio + Post-Production Handoff
Flow generation is a source-footage stage, not the finished campaign master. Before generating each scene, prepare a timecoded audio cue sheet covering every speaker line, voice identity, pronunciation, ambience, foley, music energy and SFX/graphic sync point. Use the approved voice bible and keep speaker identities stable across all clips.

After generation, inspect the actual Flow audio. Retain only clean, intelligible, correctly attributed and well-synchronized material. Replace weak or inconsistent dialogue, music and effects with separately generated/recorded stems using the approved GPT-authored prompts. Never assume Flow's native audio is automatically a professional final mix or commercially cleared music.

Complete the edit and sound-design pass under ../../audio/professional-audio-post-production.md and ../../video/professional-video-post-production.md: separate dialogue, ambience, foley, SFX and music; design a deliberate score arc; duck music under speech; synchronize transient effects and graphic animation; mix/master; measure loudness and true peak; watch and listen to the full final export. A campaign without its required audio layers and verified final mix is not complete. If tools are unavailable, mark audio/post pending and provide the cue sheet rather than claiming completion.

