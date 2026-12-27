# Workflow: Google Flow-Native Video Editing

## Hard rule
All creative editing and generation must happen inside Google Flow. This workflow supports user-supplied footage, product videos, screen recordings and brand assets, but the final edited deliverable must be assembled, graphically finished, sound-designed, mixed/mastered and exported from the same authenticated Flow project.

Do not use FFmpeg, MoviePy, MotionKit, HyperFrames, Pillow, local audio synthesis, an external DAW, an external editor or another generative provider to create/modify final campaign media. Local tools may inventory, plan, inspect, measure, checkpoint and archive only. If Flow lacks a required feature, stop and report the missing capability instead of falling back.

## 1. Intake and provenance
- Inventory user-supplied source media, logos, brand assets, fonts/licences and usage rights. Keep original files immutable.
- Record source path, owner/supplier, licence/permission, allowed platforms, territory, term and attribution.
- Prepare a creative brief, audience, objective, platform/aspect ratio, duration, CTA, story beats and quality bar.
- Upload source media and approved references into the campaign's Google Flow project. Confirm upload completion visually.

## 2. Flow capability discovery
Inspect the authenticated Flow desktop UI for Flow Agent, video-to-video edit, Scenebuilder, image/video generation, voice/narration, music/SFX, motion graphics/captions, audio mixing and export. Save timestamped screenshot evidence. Use Flow Agent when available; otherwise use native classic Flow editing and Scenebuilder. Capability is not inferred from subscription plan or help docs.
Validate the capability report with `scripts/flow_only_policy.py`. Any missing required feature blocks the affected operation; no third-party editor or local-render fallback.

## 3. GPT-authored edit plan
GPT authors the exact edit prompts and copy. Prepare:
- Timecoded edit decision list with hook, story beats, proof, payoff and CTA.
- Shot/clip in-out points, sequence, transitions, pacing and continuity.
- Motion design system: typography, exact copy, brand palette, hierarchy, anchors, keyframes, easing, masks, tracking, safe zones and mobile readability.
- Audio cue sheet: dialogue/VO, speaker identity, music, ambience, foley, SFX and sync points.
- Colour/exposure and visual continuity instructions.
- Per-shot acceptance criteria and defect taxonomy.

Persist every Flow-directed creative instruction in the GPT prompt manifest and pass the exact approved text through `scripts/gpt_prompt_gate.py`. No local compiler, browser agent or Flow Agent may rewrite the approved prompt. If a new instruction is needed, GPT authors and versions it.

## 4. Edit inside Flow
- Use Flow's native video editing / video-to-video mode to refine uploaded source footage and generated scenes.
- Use Flow Agent for multi-shot editing, voiceovers, soundtrack, motion graphics and timing when the feature is available to the account.
- Use classic Scenebuilder to sequence, reorder, trim and preview clips when Agent mode is unavailable.
- Generate/edit all titles, captions, lower-thirds, logos, diagrams, UI callouts and motion graphics inside Flow.
- Generate/edit all voice, dialogue, music, ambience and SFX inside Flow. Maintain consistent voices and accurate pronunciation. Keep dialogue intelligible above music.
- Perform colour refinement, visual fixes, timing changes, transitions and final assembly inside Flow.
- Preserve source and prior versions in Flow history/stacks; create a new version for each edit and compare against its parent.

## 5. Professional QA
Watch the entire final Flow export at normal speed; inspect every cut, transition, title, caption, graphic, action-critical moment and lip-sync event. Listen to the complete mix on headphones and phone/laptop speakers. Review visual realism, identity, skin/fabric/product/background detail, temporal stability, exact copy, mobile safe zones, dialogue clarity, music balance, ambience, foley, SFX, clipping, noise and sync.
Read-only local QA may inspect frames, probe metadata, measure loudness/true peak and generate reports/contact sheets. It must never alter, normalize, transcode, composite, remux or repair the final media. Corrections go back to GPT for prompt authoring and then into Flow.

## 6. Export and release
Export the final master and requested platform derivatives directly from Flow. Verify actual file existence, codec, dimensions, frame rate, duration, aspect ratio, audio stream, sample rate, channels, loudness/true peak and playback. A successful download or export toast alone is not a QA pass.
Record Flow project/asset/history IDs, prompt versions, screenshots, source licences, edit decisions and QA evidence. Release only after independent QA and human approval.

## 7. Continuous improvement
Append QA wins/defects, user feedback, prompt/asset versions, regeneration outcomes and actual supplied performance metrics using `scripts/flow_learning_loop.py`. Summarize recurring patterns. GPT proposes versioned improvements from evidence; human approval is required before updating persistent brand memory. No automatic prompt rewrites or fabricated metrics.
