# Command: `/real-video-edit`

Edit user-supplied stock footage, genuine UI recordings and real brand assets entirely inside Google Flow. Flow is the only place where creative video, graphics, captions, audio, transitions, colour treatment, assembly and export may be generated or edited. Supports `/brands -> <Brand> -> /real-video-edit` and `/real-video-edit -> /new-brand`.

## Execution Steps
1. Prepare brand context, memory and source/licence inventory using the workspace manager and reference engine.
2. Open authenticated Google Flow desktop and create/select the campaign project. Upload original footage and approved brand references; confirm them in the Flow asset library.
3. Inspect the current Flow UI and record available Agent, video-to-video, Scenebuilder, voice, music/SFX, motion graphics/captions, audio mixing and export capabilities. Validate with `scripts/flow_only_policy.py`.
4. GPT writes the exact edit instructions, motion-graphics spec, dialogue/caption copy and audio cue sheet. Validate the prompt using `scripts/gpt_prompt_gate.py` and submit the exact text to Flow.
5. Edit and assemble footage, graphics, captions, sound and colour entirely inside Flow. Use Flow Agent if visible; otherwise use native video editing and Scenebuilder.
6. Independently review the complete Flow export; local tools may inspect and measure only. Any correction goes back through GPT and Flow.
7. Record Flow asset/history IDs, screenshots, QA, human approval and append-only learning events. If Flow lacks a required feature, stop and report the blocker; do not use FFmpeg or another editor.
