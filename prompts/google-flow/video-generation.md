# Google Flow Prompts: 30-Second (`15s + 15s`) Multi-Character Story Production

Build **30-second (`15s + 15s`)** vertical (`9:16`) story ads **inside Google Flow SceneBuilder** (`https://flow.google.com/`). Never deliver an 8-second single-image zoom clip as a finished campaign video.

## Two-Act (`15s + 15s`) Story Structure Inside Google Flow
Each 30-second video combines **4 sequential Flow clips (~7.5s–8s each)** assembled and trimmed in **Flow SceneBuilder**:

| Act | Time Window | Flow Clips | Narrative Purpose | Audio / Multi-Character Voice Rule |
|---|---|---|---|---|
| **Act 1** | `00s–15s` | Clip 1 (`0–7.5s`) + Clip 2 (`7.5–15s`) | **Scroll-Stop Hook & Relatable Conflict** — Two characters in an everyday setting hitting the exact pain point (e.g., wrong generic AI chart, per-minute timer stalling, lost item panic, family marriage tension). | Character A + Character B speak natural, distinct dialogue lines (~14–18 words per clip) with matching lip-sync/emotion + ambient SFX. |
| **Act 2** | `15s–30s` | Clip 3 (`15–22.5s`) + Clip 4 (`22.5–30s`) | **Brand Turn, Visual Proof & Payoff CTA** — Smooth Flow SceneBuilder cut/extend into the product reveal, visual proof metaphor, Character A/B relief payoff, and clean brand lockup + CTA safe zone. | Specialist/Brand Voice (Character C) or Character B delivers the payoff + crisp CTA beat; warm music swell under dialogue. |

## Scene-by-Scene Multi-Voice Flow Prompt Template
```text
[FLOW SCENEBUILDER PROJECT: {campaign_slug}] [ASPECT RATIO: 9:16]
[ACT {1|2} — CLIP {1..4} ({start_sec}s–{end_sec}s of 30s)]

Visual & Action:
{detailed_cinematic_scene_with_indian_or_target_cultural_context}.
Camera & Motion: {camera_lens_and_smooth_movement}.
Continuity Lock: Maintain exact face, wardrobe, props, lighting, and #0B1026 / #D4AF37 brand accents from previous clip.

Multi-Character Voices & Audio (Speak Clearly, Natural Pacing):
- [SPEAKER 1 — {name, age, accent, tone}]: "{spoken_line_max_18_words}"
- [SPEAKER 2 — {name, age, accent, tone}]: "{reply_line_max_15_words}"
- Ambient SFX & Score: {realistic_ambient_sfx_and_music_cue}.

Safe Zone & Negative Constraints:
Keep upper 14% and lower 25% unobstructed for Reels/Shorts UI & post CTA. No gibberish on-screen text, no extra fingers, no warped faces, no watermarks.
```

## Mandatory Flow SceneBuilder Editing Checklist
1. **Generate Act 1 Clips (1 & 2)** using Ingredients/Frames-to-Video or Text-to-Video (`9:16`, Audio/Voice enabled).
2. **Add to Scene & Extend / Cut in SceneBuilder** so Clip 1 -> Clip 2 flows seamlessly across `0–15s` with continuous character identity.
3. **Generate Act 2 Clips (3 & 4)** from the ending frame of Clip 2 (or via SceneBuilder `"Extend"` / `"Jump to"`), maintaining consistent characters/environment through `15–30s`.
4. **Verify Inside Flow Player**: Watch the full `30s` timeline end-to-end inside Flow to verify lip-sync/multi-character voices, `15s + 15s` pacing, and zero visual morph defects before exporting MP4.
5. **Browser Pre-Flight Rule**: Requires `chrome_devtools` tools (`list_pages`, `select_page`, `take_snapshot`, `take_screenshot`, `click`, `fill`, `upload_file`, `evaluate_script`). If any are disabled, report the exact blocker rather than substituting a still-image slideshow.
