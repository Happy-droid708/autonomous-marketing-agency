# Command: `/real-video-edit`

Precision edit real stock video, genuine UI recordings, and real brand assets with custom motion-graphic icons, voice/BGM audio ducking, and Reels/YouTube safe-zone captions inside `brands/<brand_id>/video-editing/`. Supports `/brands -> <Brand> -> /real-video-edit` and `/real-video-edit -> /new-brand`.

## Execution Steps
1. Prepare brand context, memory, and `real-video-edit` reference gaps:
   ```powershell
   python "scripts/research-utils/reference_engine.py" prepare-workflow --workflow real-video-edit [--brand-id "<id>" | --new-brand "<Name>" --industry "<Industry>"]
   ```
2. Inspect `video-editing/raw-stock/`, `video-editing/real-assets/`, `video-editing/references/`, and `video-editing/audio/` via `agent-context --role video-editor`. Run `/auto-make-references` if pacing/hook/style references are missing.
3. Follow [workflows/video-editing/WORKFLOW.md](../workflows/video-editing/WORKFLOW.md) and [scripts/video_editor/precision_edit.py](../scripts/video_editor/precision_edit.py) (`make-icon`, `write_captions`, `build-plan`) to produce Instagram Reels, YouTube Shorts, or YouTube 16:9 exports.
