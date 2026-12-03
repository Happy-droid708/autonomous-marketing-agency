# Workflow: Precision Brand Video Editing (Real Assets + Motion Graphics + Audio + Captions)

## Purpose
Edit real stock footage, screen recordings, and real product/brand assets—without generating synthetic AI video—using motion graphics, custom icons, voiceover + BGM audio mixing, and platform-safe captions ready for **Instagram Reels**, **YouTube Shorts**, and **YouTube 16:9**.

## Folder Layout (`brands/<brand_id>/video-editing/`)
- `raw-stock/` — Real B-roll, stock video clips, and genuine UI screen recordings (`.mp4`, `.mov`)
- `real-assets/` — Real brand photos, product shots, authentic screenshots, logos (`.png`, `.jpg`, `.jpeg`)
- `motion-graphics/` — Custom generated transparent PNG icons, badges, lower-thirds (`precision_edit.py make-icon`)
- `references/` — User-supplied video editing style, pacing, transition, and caption references
- `audio/voiceover/` — Raw & cleaned voiceover recordings (`.mp3`, `.wav`, `.m4a`)
- `audio/bgm/` — Background music stems (auto-ducked under voiceover via sidechain compression)
- `audio/sfx/` — Subtle transition swooshes, chimes, and UI clicks
- `captions/` — Time-coded `.srt` and Reels/Shorts safe-zone `.ass` subtitles
- `projects/` — Timeline edit plans (`*-edit-plan.json`), cue sheets, and compiled FFmpeg render scripts (`*-render.ps1`)
- `exports/` — Final platform exports (`instagram-reels/`, `youtube-shorts/`, `youtube-16x9/`)

## Execution Steps
1. **Ingest Real Assets & References**:
   - Inspect files placed in `raw-stock/`, `real-assets/`, `references/`, and `audio/` via `workspace_manager.py agent-context --role video-editor`.
2. **Generate Custom Motion-Graphic Icons**:
   - Run `scripts/video_editor/precision_edit.py make-icon` (or `image-generator` for complex badge illustrations) to create clean alpha-channel PNG overlays in `motion-graphics/` aligned with brand colors.
3. **Prepare Audio Chain (Voice + BGM + SFX)**:
   - Voiceover chain: 80 Hz high-pass filter, gentle compression (`ratio=3`), and loudness normalization (`-16 LUFS` Reels / `-14 LUFS` YouTube).
   - Background music: Bed at ~`0.28` volume with smooth fade-in and automatic `sidechaincompress` ducking whenever voiceover is active.
4. **Generate Safe-Zone Captions (`.srt` + `.ass`)**:
   - Use `precision_edit.write_captions(...)` with `MarginV=280` (Reels) / `260` (Shorts) / `72` (YouTube 16:9) so text never collides with bottom platform UI chrome.
5. **Compile & Render (`ffmpeg`)**:
   - Build timeline JSON + FFmpeg render script via `precision_edit.save_edit_plan(..., execute_ffmpeg=True)`. If `ffmpeg` is absent on PATH, save the validated edit plan & `.ps1` script for local rendering without fabricating output video files.
6. **Independent QA**:
   - Verify exported MP4 magic bytes (`verify_downloaded_asset`) and run `Quality Assurance Director` review before moving to campaign `final/`.
