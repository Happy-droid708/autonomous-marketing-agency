"""Precision video editing engine for real stock footage, motion graphics, audio ducking, and captions."""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import resolve_brand_dir, resolve_workspace, slugify, utc_now_iso, write_json_atomic, write_text_atomic
from security.sanitizer import resolve_safe_path


def find_ffmpeg_binary(name: str = "ffmpeg") -> str | None:
    """Locate ffmpeg or ffprobe on PATH, common Windows package directories, or imageio-ffmpeg."""
    direct = shutil.which(name)
    if direct:
        return direct
    exe = f"{name}.exe" if sys.platform == "win32" else name
    home = Path.home()
    candidates = [
        Path("C:/ffmpeg/bin") / exe,
        Path("C:/Program Files/ffmpeg/bin") / exe,
        home / "scoop" / "shims" / exe,
        home / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / exe,
    ]
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return str(cand.resolve())
    winget_root = home / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_root.exists():
        for found in winget_root.glob(f"*FFmpeg*/**/{exe}"):
            if found.is_file():
                return str(found.resolve())
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg  # type: ignore
            ff = imageio_ffmpeg.get_ffmpeg_exe()
            if ff and Path(ff).exists():
                return str(Path(ff).resolve())
        except Exception:
            pass
    return None


PLATFORM_PRESETS: dict[str, dict[str, Any]] = {
    "instagram-reels": {
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "target_lufs": -16,
        "margin_v": 280,
        "export_subdir": "exports/instagram-reels",
        "max_duration_sec": 90,
    },
    "youtube-shorts": {
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "target_lufs": -14,
        "margin_v": 260,
        "export_subdir": "exports/youtube-shorts",
        "max_duration_sec": 60,
    },
    "youtube-16x9": {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "target_lufs": -14,
        "margin_v": 72,
        "export_subdir": "exports/youtube-16x9",
        "max_duration_sec": 3600,
    },
}


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hrs, rem = divmod(cs_total, 360_000)
    mins, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _hex_to_ass_bgr(hex_color: str, alpha_hex: str = "00") -> str:
    clean = hex_color.strip().lstrip("#")
    if len(clean) != 6:
        return f"&H{alpha_hex}FFFFFF"
    r, g, b = clean[0:2], clean[2:4], clean[4:6]
    return f"&H{alpha_hex}{b.upper()}{g.upper()}{r.upper()}"


def write_captions(
    brand_id: str,
    project_slug: str,
    segments: list[dict[str, Any]],
    *,
    platform: str = "instagram-reels",
    primary_hex: str = "#F8F5EE",
    highlight_hex: str = "#D4AF37",
    outline_hex: str = "#0B1026",
    workspace_root: str | Path | None = None,
) -> tuple[Path, Path]:
    """Generate both .srt and safe-zone-aligned .ass captions inside brands/<brand_id>/video-editing/captions/."""
    if platform not in PLATFORM_PRESETS:
        raise ValueError(f"Unsupported platform {platform!r}; choose from {sorted(PLATFORM_PRESETS)}")
    preset = PLATFORM_PRESETS[platform]
    root = resolve_workspace(workspace_root)
    cap_dir = resolve_brand_dir(root, brand_id) / "video-editing" / "captions"
    cap_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(project_slug)

    srt_lines: list[str] = []
    ass_events: list[str] = []
    for idx, seg in enumerate(segments, start=1):
        start = float(seg["start"])
        end = float(seg["end"])
        text = str(seg["text"]).strip()
        srt_lines.append(f"{idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{text}\n")
        ass_text = text.replace("\n", "\\N")
        ass_events.append(f"Dialogue: 0,{_fmt_ass_time(start)},{_fmt_ass_time(end)},Default,,0,0,0,,{ass_text}")

    srt_path = cap_dir / f"{slug}-{platform}.srt"
    write_text_atomic(srt_path, "\n".join(srt_lines))

    ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {preset['width']}
PlayResY: {preset['height']}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,58,{_hex_to_ass_bgr(primary_hex)},{_hex_to_ass_bgr(highlight_hex)},{_hex_to_ass_bgr(outline_hex)},&H800B1026,-1,0,0,0,100,100,0,0,1,4,2,2,60,60,{preset['margin_v']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ass_path = cap_dir / f"{slug}-{platform}.ass"
    write_text_atomic(ass_path, ass_header + "\n".join(ass_events) + "\n")
    return srt_path, ass_path


def generate_motion_icon(
    brand_id: str,
    icon_name: str,
    icon_kind: str,
    *,
    bg_hex: str = "#0B1026",
    accent_hex: str = "#D4AF37",
    ivory_hex: str = "#F8F5EE",
    size: int = 256,
    workspace_root: str | Path | None = None,
) -> Path:
    """Render a crisp transparent PNG motion-graphic icon overlay using Pillow."""
    from PIL import Image, ImageDraw

    root = resolve_workspace(workspace_root)
    out_dir = resolve_brand_dir(root, brand_id) / "video-editing" / "motion-graphics"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{slugify(icon_name)}.png"

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = int(size * 0.08)
    cx = cy = size // 2
    r_outer = (size // 2) - pad

    # Dark circular badge with gold rim
    draw.ellipse([pad, pad, size - pad, size - pad], fill=bg_hex + "EB", outline=accent_hex, width=max(4, size // 42))

    stroke = max(4, size // 48)
    if icon_kind == "astrolabe":
        for scale in (0.68, 0.48, 0.28):
            r = int(r_outer * scale)
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=accent_hex, width=stroke)
        # North Indian Kundli diamond inside circle
        d = int(r_outer * 0.62)
        draw.polygon([(cx, cy - d), (cx + d, cy), (cx, cy + d), (cx - d, cy)], outline=ivory_hex, width=stroke)
    elif icon_kind == "compass":
        r = int(r_outer * 0.68)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=accent_hex, width=stroke)
        # 4-point star + angled needle
        tip = int(r_outer * 0.56)
        side = int(r_outer * 0.14)
        draw.polygon([(cx + tip // 2, cy - tip // 2), (cx + side, cy), (cx, cy - side)], fill=accent_hex)
        draw.polygon([(cx - tip // 2, cy + tip // 2), (cx - side, cy), (cx, cy + side)], fill=ivory_hex)
        draw.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=accent_hex)
    elif icon_kind == "wallet":
        w = int(r_outer * 1.05)
        h = int(r_outer * 0.72)
        left, top = cx - w // 2, cy - h // 2
        draw.rounded_rectangle([left, top, left + w, top + h], radius=max(10, size // 18), outline=accent_hex, width=stroke)
        # Timer / coin dot on flap
        flap_w = int(w * 0.36)
        flap_h = int(h * 0.34)
        fy = cy - flap_h // 2
        draw.rounded_rectangle([left + w - flap_w, fy, left + w + 2, fy + flap_h], radius=8, fill=bg_hex, outline=accent_hex, width=stroke)
        dot_r = max(5, size // 36)
        dcx = left + w - flap_w // 2
        draw.ellipse([dcx - dot_r, cy - dot_r, dcx + dot_r, cy + dot_r], fill=ivory_hex)
    elif icon_kind == "sparkle":
        # 4-point crisp editorial star burst
        tip = int(r_outer * 0.62)
        mid = int(r_outer * 0.16)
        pts = [(cx, cy - tip), (cx + mid, cy - mid), (cx + tip, cy), (cx + mid, cy + mid),
               (cx, cy + tip), (cx - mid, cy + mid), (cx - tip, cy), (cx - mid, cy - mid)]
        draw.polygon(pts, fill=accent_hex, outline=ivory_hex, width=max(2, stroke // 2))
    elif icon_kind == "chart":
        # 3 ascending analytics bars + trend stroke
        bar_w = max(12, int(r_outer * 0.24))
        base_y = cy + int(r_outer * 0.48)
        for i, frac in enumerate((0.36, 0.60, 0.92)):
            bx = cx - int(r_outer * 0.50) + i * int(bar_w * 1.45)
            bh = int(r_outer * frac)
            draw.rounded_rectangle([bx, base_y - bh, bx + bar_w, base_y], radius=4,
                                   fill=accent_hex if i == 2 else ivory_hex)
    elif icon_kind == "shield":
        # Lab / verification shield with check
        w, h = int(r_outer * 0.72), int(r_outer * 0.85)
        draw.polygon([(cx - w, cy - h // 2), (cx, cy - int(h * 0.78)), (cx + w, cy - h // 2),
                      (cx + int(w * 0.78), cy + int(h * 0.35)), (cx, cy + int(h * 0.85)),
                      (cx - int(w * 0.78), cy + int(h * 0.35))], outline=accent_hex, width=stroke)
        draw.line([(cx - w // 3, cy + 4), (cx - 4, cy + h // 3), (cx + w // 2, cy - h // 5)], fill=ivory_hex, width=stroke)
    else:
        # Clean concentric checkmark / pulse badge
        r = int(r_outer * 0.62)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=accent_hex, width=stroke)
        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            x1 = cx + int(math.cos(rad) * r * 0.75)
            y1 = cy + int(math.sin(rad) * r * 0.75)
            x2 = cx + int(math.cos(rad) * r * 0.95)
            y2 = cy + int(math.sin(rad) * r * 0.95)
            draw.line([(x1, y1), (x2, y2)], fill=ivory_hex, width=stroke)

    img.save(out_path, format="PNG")
    return out_path


_SAFE_EXPR_RE = re.compile(r"^[0-9a-zA-Z_+\-*/(). ]{1,64}$")


def _safe_overlay_expr(value: Any, default: str) -> str:
    s = str(value if value is not None else default).strip()
    if not _SAFE_EXPR_RE.match(s):
        raise ValueError(f"Unsafe FFmpeg overlay expression rejected: {s!r}")
    return s


def _resolve_media_path(brand_dir: Path, ve_dir: Path, rel_path: str) -> Path:
    if not rel_path or not isinstance(rel_path, str):
        raise ValueError("Media path must be a non-empty relative string.")
    p = Path(rel_path)
    if p.is_absolute():
        raise PermissionError(f"Absolute paths are not permitted in edit plans: {rel_path}")
    cand_brand = resolve_safe_path(brand_dir, rel_path)
    if cand_brand.exists():
        return cand_brand
    return resolve_safe_path(ve_dir, rel_path)


def build_ffmpeg_command(plan: dict[str, Any], brand_dir: Path) -> list[str]:
    """Compile a precision FFmpeg CLI command for stock concatenation, overlays, audio ducking, and captions."""
    platform = plan.get("platform", "instagram-reels")
    if platform not in PLATFORM_PRESETS:
        raise ValueError(f"Unsupported platform {platform!r}; choose from {sorted(PLATFORM_PRESETS)}")
    preset = PLATFORM_PRESETS[platform]
    w, h, fps = preset["width"], preset["height"], preset["fps"]
    lufs = preset["target_lufs"]

    clips: list[dict[str, Any]] = plan.get("stock_clips", [])
    overlays: list[dict[str, Any]] = plan.get("overlays", [])
    vo_rel = plan.get("voiceover_path")
    bgm_rel = plan.get("bgm_path")
    ass_rel = plan.get("captions_ass_path")
    out_rel = plan.get("output_path") or f"{preset['export_subdir']}/{slugify(plan['project_id'])}-{platform}.mp4"

    ve_dir = brand_dir / "video-editing"
    ffmpeg_bin = find_ffmpeg_binary("ffmpeg") or "ffmpeg"
    cmd: list[str] = [ffmpeg_bin, "-y"]
    filter_parts: list[str] = []
    input_idx = 0

    clip_labels: list[str] = []
    for c in clips:
        src_path = _resolve_media_path(brand_dir, ve_dir, str(c["path"]))
        src = str(src_path)
        is_still = src_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        if is_still:
            cmd.extend(["-loop", "1", "-t", str(float(c.get("duration") or 3.0))])
        else:
            if c.get("start") is not None:
                cmd.extend(["-ss", str(float(c["start"]))])
            if c.get("duration") is not None:
                cmd.extend(["-t", str(float(c["duration"]))])
        cmd.extend(["-i", src])
        lbl = f"v{input_idx}"
        filter_parts.append(
            f"[{input_idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},setsar=1,fps={fps}[{lbl}]"
        )
        clip_labels.append(f"[{lbl}]")
        input_idx += 1

    if len(clip_labels) > 1:
        filter_parts.append(f"{''.join(clip_labels)}concat=n={len(clip_labels)}:v=1:a=0[vbase]")
        current_v = "vbase"
    elif len(clip_labels) == 1:
        current_v = clip_labels[0].strip("[]")
    else:
        raise ValueError("Edit plan must include at least one stock_clips entry.")

    for o_idx, ov in enumerate(overlays):
        ov_src = str(_resolve_media_path(brand_dir, ve_dir, str(ov["path"])))
        cmd.extend(["-loop", "1", "-i", ov_src])
        ov_w = int(ov.get("width", 220))
        x_expr = _safe_overlay_expr(ov.get("x"), "(W-w)/2")
        y_expr = _safe_overlay_expr(ov.get("y"), "160")
        t_start = float(ov.get("start", 0.0))
        t_end = float(ov.get("end", 4.0))
        scaled = f"ov{o_idx}"
        next_v = f"vov{o_idx}"
        filter_parts.append(f"[{input_idx}:v]scale={ov_w}:-1[{scaled}]")
        filter_parts.append(
            f"[{current_v}][{scaled}]overlay=x={x_expr}:y={y_expr}:enable='between(t,{t_start},{t_end})'[{next_v}]"
        )
        current_v = next_v
        input_idx += 1

    if ass_rel:
        ass_resolved = _resolve_media_path(brand_dir, ve_dir, str(ass_rel))
        ass_abs = str(ass_resolved).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        filter_parts.append(f"[{current_v}]subtitles='{ass_abs}'[vout]")
        current_v = "vout"

    # Audio chain: voiceover EQ + compression + loudnorm, BGM sidechain ducking
    audio_map = None
    if vo_rel and bgm_rel:
        vo_idx = input_idx
        cmd.extend(["-i", str(_resolve_media_path(brand_dir, ve_dir, str(vo_rel)))])
        input_idx += 1
        bgm_idx = input_idx
        cmd.extend(["-stream_loop", "-1", "-i", str(_resolve_media_path(brand_dir, ve_dir, str(bgm_rel)))])
        input_idx += 1
        filter_parts.append(
            f"[{vo_idx}:a]highpass=f=80,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,"
            f"loudnorm=I={lufs}:TP=-1.5:LRA=11,asplit=2[vo_sc][vo_mix]"
        )
        filter_parts.append(f"[{bgm_idx}:a]volume=0.28,afade=t=in:st=0:d=0.8[bgm_pre]")
        filter_parts.append(
            "[bgm_pre][vo_sc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=350[bgm_ducked]"
        )
        filter_parts.append("[vo_mix][bgm_ducked]amix=inputs=2:duration=first:dropout_transition=2[aout]")
        audio_map = "[aout]"
    elif vo_rel:
        vo_idx = input_idx
        cmd.extend(["-i", str(_resolve_media_path(brand_dir, ve_dir, str(vo_rel)))])
        input_idx += 1
        filter_parts.append(
            f"[{vo_idx}:a]highpass=f=80,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,"
            f"loudnorm=I={lufs}:TP=-1.5:LRA=11[aout]"
        )
        audio_map = "[aout]"
    elif bgm_rel:
        bgm_idx = input_idx
        cmd.extend(["-stream_loop", "-1", "-i", str(_resolve_media_path(brand_dir, ve_dir, str(bgm_rel)))])
        input_idx += 1
        filter_parts.append(f"[{bgm_idx}:a]volume=0.35,loudnorm=I={lufs}:TP=-1.5:LRA=11[aout]")
        audio_map = "[aout]"

    cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", f"[{current_v}]"])
    if audio_map:
        cmd.extend(["-map", audio_map, "-c:a", "aac", "-b:a", "192k", "-ar", "48000"])
    else:
        cmd.append("-an")

    out_path_safe = resolve_safe_path(ve_dir, str(out_rel))
    out_abs = str(out_path_safe)
    out_path_safe.parent.mkdir(parents=True, exist_ok=True)
    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-shortest",
            out_abs,
        ]
    )
    return cmd


def save_edit_plan(
    brand_id: str,
    plan: dict[str, Any],
    *,
    execute_ffmpeg: bool = False,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Validate and save an edit plan + PowerShell render script (and run FFmpeg if requested & available)."""
    root = resolve_workspace(workspace_root)
    brand_dir = resolve_brand_dir(root, brand_id)
    ve_dir = brand_dir / "video-editing"
    proj_dir = ve_dir / "projects"
    proj_dir.mkdir(parents=True, exist_ok=True)

    pid = slugify(plan["project_id"])
    cmd = build_ffmpeg_command(plan, brand_dir)
    cmd_str = subprocess.list2cmdline(cmd)

    ffmpeg_bin = find_ffmpeg_binary("ffmpeg")
    plan_payload = {
        **plan,
        "brand_id": slugify(brand_id),
        "ffmpeg_available": bool(ffmpeg_bin),
        "ffmpeg_binary": ffmpeg_bin,
        "ffmpeg_command": cmd,
        "updated_at": utc_now_iso(),
    }
    plan_path = write_json_atomic(proj_dir / f"{pid}-edit-plan.json", plan_payload)
    ps1_path = proj_dir / f"{pid}-render.ps1"
    write_text_atomic(ps1_path, f"# Auto-generated precision edit render script for {brand_id}\n{cmd_str}\n")

    rendered = False
    render_error = None
    if execute_ffmpeg:
        if not ffmpeg_bin:
            render_error = "ffmpeg_not_installed_on_path"
        else:
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode == 0:
                rendered = True
            else:
                render_error = proc.stderr[-500:]

    return {
        "plan_path": str(plan_path),
        "render_script": str(ps1_path),
        "ffmpeg_available": plan_payload["ffmpeg_available"],
        "rendered": rendered,
        "render_error": render_error,
    }


def discover_video_assets(brand_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Inventory all real stock clips, visual assets, icons, audio stems, and captions for a brand."""
    root = resolve_workspace(workspace_root)
    brand_dir = resolve_brand_dir(root, brand_id)
    ve_dir = brand_dir / "video-editing"
    buckets = {
        "raw_stock": ve_dir / "raw-stock",
        "real_assets": ve_dir / "real-assets",
        "motion_graphics": ve_dir / "motion-graphics",
        "voiceover": ve_dir / "audio" / "voiceover",
        "bgm": ve_dir / "audio" / "bgm",
        "sfx": ve_dir / "audio" / "sfx",
        "captions": ve_dir / "captions",
        "references": ve_dir / "references",
        "brand_ref_videos": brand_dir / "references" / "videos",
        "brand_ref_images": brand_dir / "references" / "images",
        "user_supplied_videos": brand_dir / "references" / "user-supplied" / "videos",
        "user_supplied_images": brand_dir / "references" / "user-supplied" / "images",
        "user_supplied_audio": brand_dir / "references" / "user-supplied" / "audio",
    }
    inventory: dict[str, list[dict[str, Any]]] = {}
    for key, folder in buckets.items():
        items: list[dict[str, Any]] = []
        if folder.exists():
            for fp in sorted(folder.rglob("*")):
                if fp.is_file() and fp.name.lower() != "readme.md":
                    items.append({
                        "name": fp.name,
                        "rel_to_video_editing": str(fp.relative_to(ve_dir)).replace("\\", "/") if fp.is_relative_to(ve_dir) else str(fp.relative_to(brand_dir)).replace("\\", "/"),
                        "local_path": str(fp.resolve()),
                        "size_bytes": fp.stat().st_size,
                    })
        inventory[key] = items
    ffmpeg_bin = find_ffmpeg_binary("ffmpeg")
    ffprobe_bin = find_ffmpeg_binary("ffprobe")
    return {
        "brand_id": slugify(brand_id),
        "ffmpeg_available": bool(ffmpeg_bin),
        "ffprobe_available": bool(ffprobe_bin),
        "ffmpeg_binary": ffmpeg_bin,
        "ffprobe_binary": ffprobe_bin,
        "counts": {k: len(v) for k, v in inventory.items()},
        "assets": inventory,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Precision brand video editing & caption CLI.")
    parser.add_argument("--workspace", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_icon = sub.add_parser("make-icon", help="Generate transparent PNG motion-graphic icon overlay")
    p_icon.add_argument("--brand-id", required=True)
    p_icon.add_argument("--name", required=True)
    p_icon.add_argument("--kind", required=True, choices=["astrolabe", "compass", "wallet", "badge", "sparkle", "chart", "shield"])
    p_icon.add_argument("--bg", default="#0B1026")
    p_icon.add_argument("--accent", default="#D4AF37")
    p_icon.add_argument("--ivory", default="#F8F5EE")

    p_render = sub.add_parser("build-plan", help="Compile edit-plan JSON into FFmpeg render script")
    p_render.add_argument("--brand-id", required=True)
    p_render.add_argument("--plan-file", required=True)
    p_render.add_argument("--execute", action="store_true")

    p_disc = sub.add_parser("discover", help="Inventory real stock, audio, icon, and reference files for video editing")
    p_disc.add_argument("--brand-id", required=True)

    args = parser.parse_args(argv)
    if args.cmd == "make-icon":
        out = generate_motion_icon(
            args.brand_id,
            args.name,
            args.kind,
            bg_hex=args.bg,
            accent_hex=args.accent,
            ivory_hex=args.ivory,
            workspace_root=args.workspace,
        )
        print(json.dumps({"icon_path": str(out)}, indent=2))
    elif args.cmd == "build-plan":
        plan_data = json.loads(Path(args.plan_file).read_text(encoding="utf-8"))
        res = save_edit_plan(args.brand_id, plan_data, execute_ffmpeg=args.execute, workspace_root=args.workspace)
        print(json.dumps(res, indent=2))
    elif args.cmd == "discover":
        print(json.dumps(discover_video_assets(args.brand_id, workspace_root=args.workspace), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
