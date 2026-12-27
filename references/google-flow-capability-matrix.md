# Google Flow Capability Matrix — Operational Reference

**Reviewed:** 2026-12-28  
**Policy:** Google Flow is the sole creative media generation and editing environment. This reference explains known Flow surfaces; the actual signed-in desktop UI must be checked for every campaign because rollout, country, subscription and model restrictions vary.

## 1. Preferred route: Flow Agent

Google announced a redesigned Flow Agent preview on 2026-12-15. The announcement describes a single conversational production thread that can plan, generate, score and edit multi-shot videos up to 60 seconds; build shot lists; generate visuals; create voiceovers and music; synchronize cuts; add motion graphics; make targeted frame/text/voice timing fixes; and resize final cuts for 16:9, 9:16 and 1:1.

The announcement states that early access initially rolls out to eligible Google AI Ultra subscribers on desktop web, with broader rollout expected later. Do not assume the feature is enabled for every account or region. Inspect the actual Agent toggle and verify it performs the requested operation before relying on it.

Official announcement:
https://blog.google/innovation-and-ai/models-and-research/google-labs/google-flow-agent-preview/

## 2. Classic Flow capabilities

Official Flow Help documents the following native capabilities, subject to model/account/region availability:

- Image and video generation from text, ingredients/references, start/end frames and existing videos.
- Voice references for consistent character voice across supported video generations; custom voice creation is documented for supported Omni Flash workflows.
- Video-to-video editing in supported models, including prompt-directed changes to selected segments and follow-up refinement.
- Clip version history/stacks and saving frames as image references.
- Scenebuilder: arrange clips in sequence, reorder them, trim clip starts/ends, preview the sequence and download a scene.
- Video extension and other editing controls are model/subscription dependent.

Official Help:
https://support.google.com/flow/answer/16353334
https://support.google.com/flow/answer/16935718
https://support.google.com/flow/answer/16352836

## 3. Capability gates by deliverable

Before any generation or edit, inspect the visible UI and record a screenshot/evidence reference for every capability required by the campaign.

| Capability | What must be verified in the current Flow UI |
|---|---|
| Image generation/edit | Current image model, reference ingredients, edit controls and output history |
| Video generation | Current video model, aspect ratio, duration, reference mode and audio behavior |
| Video editing | Video-to-video edit, trim segment, prompt refinement and version history |
| Scene assembly | Scenebuilder/Agent timeline, sequence order, trim, preview and export |
| Voice/dialogue | Voice references/custom voice, language/pronunciation controls and audio output |
| Music | Native soundtrack/music generation and ability to place/synchronize it |
| Sound design | Native ambience/SFX generation and synchronization |
| Motion graphics | Exact typography/copy, logo fidelity, animated titles/callouts, tracking and keyframe/timing controls |
| Captions | Exact approved text, timing, placement, safe-zone and legibility controls |
| Audio mix/master | Required balance, dialogue clarity, music ducking, fades, channel layout and export controls |
| Final export | Required format, resolution, frame rate, duration, aspect ratio and audio stream |

A feature is available only when observed in the current account UI and supported by a successful, evidenced test. A help article, account tier, prior campaign or a button that is disabled does not count as capability evidence.

## 4. Flow Agent vs classic Flow

1. Prefer Flow Agent when its toggle is visibly present and it can execute the full requested production chain.
2. Otherwise use classic Flow's native generation/editing controls and Scenebuilder for operations actually exposed.
3. Do not claim classic Flow supports a full professional mix/master or advanced motion-design operation unless the controls are present and the exported result passes QA.
4. If a requested capability is missing, set `BLOCKED_FLOW_CAPABILITY_MISSING`. Do not use FFmpeg, MotionKit/HyperFrames, local synthesis, a DAW, another generator or another editor to bridge the gap.

## 5. Local harness boundary

Allowed outside Flow: research, prompt authoring by GPT, prompt hashing/validation, UI orchestration, browser checkpoints, capability evidence, file inventory, read-only media inspection, metadata/loudness measurement, QA reports, learning records and archival copies.

Forbidden outside Flow: generating or editing any campaign image/video/audio, synthesizing music/SFX, TTS/voice generation, rendering/compositing, graphic/caption creation, colour grading, clip trimming/assembly, audio mixing/mastering, transcoding or repairing final media.

The output copied from Flow to local storage is an immutable QA/archive copy. Any creative correction must return to GPT for a new approved prompt version and then be executed inside Flow.

## 6. Sources and freshness

- Google Flow Agent preview announcement, 2026-12-15: https://blog.google/innovation-and-ai/models-and-research/google-flow-agent-preview/
- Create videos in Google Flow: https://support.google.com/flow/answer/16353334
- Edit videos and build scenes in Google Flow: https://support.google.com/flow/answer/16935718
- Flow models and supported features: https://support.google.com/flow/answer/16352836

Re-check these official pages and the live UI when updating this reference. Product features and rollout can change without notice.
