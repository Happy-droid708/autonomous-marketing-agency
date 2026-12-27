# Professional Audio Production & Post-Production Contract

## Objective
Deliver intentional, broadcast-clean, emotionally effective campaign audio. Audio is a designed production track, not an afterthought or a generic music bed. All dialogue, voice, music, ambience, foley, SFX, editing, mix/master and final audio export must be generated or edited inside Google Flow. Local tools are read-only for QA and measurement. Silent exports are permitted only when explicitly requested and labelled as silent masters.

## GPT-only prompt authorship
GPT authors every creative prompt, spoken script, voice direction, music brief, sound-design brief, regeneration instruction and provider-specific audio prompt. Store exact text with destination, prompt ID/version and SHA-256 using the GPT prompt gate. Audio tools may process approved stems but must not rewrite creative instructions. Reviewers return findings, not replacement prompts.

## 1. Audio design before generation
Create a per-scene audio cue sheet with:
- exact dialogue, speaker, language, approved pronunciation, emotional intent and time window;
- locked voice identity and consent/usage status for every recurring speaker;
- ambience/room tone and location-specific environmental sound;
- designed foley and action-synchronized sound effects;
- music mood, tempo, instrumentation, energy curve, entry/exit and ducking plan;
- transition and motion-graphic sync points;
- silence/breath/negative-space decisions.

Every sound must have a narrative or functional purpose. Avoid generic drones, repetitive stock swooshes, excessive impacts, fake UI sounds and music that competes with speech.

## 2. Voice and dialogue production
1. Use an approved original voice or a properly authorized voice reference. Never clone or imitate a real person without clear authorization and required consent.
2. Lock voice ID, language/accent, pitch range, timbre, cadence, pronunciation dictionary and emotional range across scenes.
3. Generate/record each speaker as an isolated clean stem wherever the tool permits; do not bake dialogue into music or effects.
4. Preserve natural breaths, pauses, conversational overlap and emotional variation. Do not force every line to the same cadence.
5. Check dialogue duration against the edit; never speed speech unnaturally to fit. Rewrite/re-record through GPT approval when timing does not fit.
6. Record provider/model, voice ID, settings, consent evidence reference, exact prompt version and output asset path.

## 3. Music production
- Commission/generate an original track or use a properly licensed track with documented source, licence, permitted platforms, territory, term and attribution requirements.
- Match tempo, instrumentation, tonal mood and arrangement to the story and brand; build a clear energy arc with intro, lift, payoff and resolved ending.
- Prefer editable stems (rhythm, bass, harmony, melody/texture) when available. Keep music separate from dialogue and SFX.
- Avoid copyrighted song imitation, sound-alike requests, unlicensed samples and misleading licence assumptions.
- Duck music dynamically under speech and important sound cues; automate transitions rather than abruptly changing levels.

## 4. Sound design and foley
Build scene-specific layers: location ambience, room tone, tactile foley, device interaction, movement, transition accents and restrained designed effects. Sync important transients to actual picture events and graphic keyframes. Maintain perspective, distance, room reflections and consistent acoustic space. Do not add a sound for every visual movement.

## 5. Editing and mix — inside Google Flow only
- Build and edit dialogue/VO, ambience, foley, SFX and music in Flow's native audio workflow or Flow Agent when visible and available.
- Use Flow's native voice, soundtrack and timing controls to maintain intelligibility, coherent energy and synchronized transitions.
- Keep dialogue intelligible above music; control music under speech and avoid abrupt changes, clipping, harshness, noise and unnatural voice processing.
- Preserve stereo/mono compatibility where Flow exposes the controls. Check transitions, fades, room-tone continuity and complete-scene playback.
- If the current Flow UI cannot perform a required professional audio edit or mix/master, mark the audio stage BLOCKED. Do not use an external DAW, FFmpeg or local synthesis.

## 6. Delivery targets
All creative audio processing and export remain inside Flow. Use platform/client specifications when supplied. Otherwise use these as starting targets, not universal laws:
- Social video master: integrated loudness around -14 to -16 LUFS, true peak no higher than -1 dBTP, stereo 48 kHz.
- Dialogue should remain clearly intelligible above music on phone speakers; no fixed dialogue-to-music ratio substitutes for listening.
- Keep a high-quality PCM/WAV mix master and a delivery AAC audio stream appropriate to the video codec.
- Do not claim compliance from a target setting alone: measure the rendered file.

## 7. Mandatory audio QA
Listen to the complete Flow final export on headphones and phone/laptop speakers. Local analysis may measure, but must never modify, the file. Inspect:
- exact dialogue, speaker identity, pronunciation, emotion, timing and lip-sync;
- clicks, pops, clipping, distortion, noise, pumping, harshness and abrupt edits;
- music masking, ducking, ambience continuity, stereo/mono compatibility;
- SFX timing against actual action and motion graphics;
- measured integrated LUFS, loudness range where useful, sample peak and true peak;
- beginning/end silence, fades, channel layout, sample rate and duration against picture.

Log findings with timestamps and PASS / FAIL / HUMAN REVIEW. Re-render and re-listen after any audio change.

## 8. Flow-only failure policy
Missing dialogue, voice drift, bad pronunciation, audible artefacts, unlicensed music, severe masking, clipping or broken sync are release blockers. If Flow generation or mixing tools are unavailable, create a cue sheet and clean GPT-authored Flow brief, mark the asset pending, and do not route audio generation or mixing to another tool or fabricate a finished audio file.
