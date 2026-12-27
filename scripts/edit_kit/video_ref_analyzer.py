"""Reference video style deconstructor (pacing, brightness, dominant colors, safe zones, and Edit-Kit style match)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import resolve_brand_dir, resolve_workspace, slugify, utc_now_iso, write_json_atomic, write_text_atomic
from edit_kit.theme_engine import _analyze_images_with_pillow, _sample_video_frames
from security.sanitizer import resolve_safe_path
from video_editor.precision_edit import find_ffmpeg_binary

EDIT_KIT_STYLE_CATALOG: dict[str, dict[str, str]] = {
    "creator-explainer": {"aspect": "16:9 / 9:16", "look": "Creator Explainer (talking head + kinetic keywords + PiP)"},
    "saas": {"aspect": "16:9 / 9:16", "look": "SaaS / Tech Product (glass UI, 3D dashboard, prompt bars, cursor clicks)"},
    "motion-explainer": {"aspect": "9:16 / 16:9", "look": "Motion Graphics Explainer (faceless kinetic type + progress steps)"},
    "vox": {"aspect": "16:9", "look": "Vox Explainer (editorial serif, paper/archival cards, clean highlights)"},
    "ali-abdaal": {"aspect": "9:16 / 16:9", "look": "Ali Abdaal Clean (warm light studio, rounded cards, smooth pops)"},
    "real-estate": {"aspect": "9:16", "look": "Real Estate (luxury serif, clean walkthrough cards, high-contrast scrim)"},
    "construction": {"aspect": "9:16", "look": "Construction / Trades (bold impact sans, progress badges)"},
    "gadzhi": {"aspect": "16:9 / 9:16", "look": "Gadzhi Cinematic (moody dark grade, slow push, gold/ivory serif)"},
    "bold-impact": {"aspect": "9:16", "look": "Bold Impact (high-energy 3-word hooks, slam type, rapid beat switches)"},
    "podcast": {"aspect": "9:16", "look": "Podcast Clip (speaker framing, dynamic keyword emphasis, clean captions)"},
    "finance": {"aspect": "9:16 / 16:9", "look": "Finance / Money (counters, charts, dark neon or crisp editorial)"},
}


def _probe_video(path: Path) -> dict[str, Any]:
    ffprobe = find_ffmpeg_binary("ffprobe")
    if ffprobe:
        r = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration,size:stream=codec_type,width,height,r_frame_rate,channels",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if r.returncode == 0 and r.stdout.strip():
            data = json.loads(r.stdout)
            v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
            a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
            fps = None
            if v and v.get("r_frame_rate") and "/" in v["r_frame_rate"] and v["r_frame_rate"] != "0/0":
                num, den = v["r_frame_rate"].split("/", 1)
                if float(den) > 0:
                    fps = round(float(num) / float(den), 3)
            dur = float((data.get("format") or {}).get("duration") or 0.0)
            w = v.get("width") if v else None
            h = v.get("height") if v else None
            return {
                "probe_method": "ffprobe",
                "duration_sec": round(dur, 3),
                "width": w,
                "height": h,
                "aspect": _classify_aspect(w, h),
                "fps": fps,
                "has_audio": a is not None,
                "audio_channels": a.get("channels") if a else 0,
                "size_bytes": path.stat().st_size,
            }
    return {
        "probe_method": "filesystem_fallback",
        "duration_sec": None,
        "width": None,
        "height": None,
        "aspect": "unknown",
        "fps": None,
        "has_audio": None,
        "audio_channels": None,
        "size_bytes": path.stat().st_size,
    }


def _classify_aspect(w: int | None, h: int | None) -> str:
    if not w or not h:
        return "unknown"
    ratio = w / h
    if ratio < 0.72:
        return "9:16"
    if ratio < 0.92:
        return "4:5"
    if ratio <= 1.12:
        return "1:1"
    return "16:9"


def _detect_scene_cuts_ffmpeg(path: Path) -> list[float]:
    ffmpeg_bin = find_ffmpeg_binary("ffmpeg")
    if not ffmpeg_bin:
        return []
    r = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(path),
            "-vf",
            "select='gt(scene,0.28)',showinfo",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    cuts: list[float] = []
    for line in r.stderr.splitlines():
        if "pts_time:" in line:
            try:
                t_val = float(line.split("pts_time:", 1)[1].split()[0])
                cuts.append(round(t_val, 2))
            except ValueError:
                continue
    return cuts


def _render_contact_sheet(frames: list[Path], out_path: Path) -> str | None:
    if not frames:
        return None
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None

    thumbs: list[Image.Image] = []
    for fp in frames[:16]:
        try:
            with Image.open(fp) as raw:
                im = raw.convert("RGB")
                im.thumbnail((320, 320))
                thumbs.append(im)
        except Exception:
            continue
    if not thumbs:
        return None
    cols = min(4, len(thumbs))
    rows = (len(thumbs) + cols - 1) // cols
    tw, th = thumbs[0].size
    sheet = Image.new("RGB", (cols * tw, rows * th), (12, 14, 20))
    draw = ImageDraw.Draw(sheet)
    for idx, im in enumerate(thumbs):
        r_idx, c_idx = divmod(idx, cols)
        resized = im.resize((tw, th))
        sheet.paste(resized, (c_idx * tw, r_idx * th))
        draw.text((c_idx * tw + 8, r_idx * th + 8), f"#{idx + 1}", fill=(255, 255, 255))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="JPEG", quality=85)
    return str(out_path.resolve())


def _recommend_style(aspect: str, light: str, avg_shot_len: float | None, industry: str) -> str:
    ind = (industry or "").lower()
    if any(k in ind for k in ("saas", "software", "tech", "ai")):
        return "saas" if aspect == "16:9" else "motion-explainer"
    if any(k in ind for k in ("jewel", "gem", "luxury", "real estate")):
        return "real-estate" if aspect == "9:16" else "gadzhi"
    if any(k in ind for k in ("finance", "fintech", "trading")):
        return "finance"
    if avg_shot_len is not None and avg_shot_len <= 2.2:
        return "bold-impact" if aspect == "9:16" else "creator-explainer"
    if light == "bright":
        return "ali-abdaal"
    return "creator-explainer" if aspect == "16:9" else "bold-impact"


def analyze_video_reference(
    brand_id: str,
    video_path: str | Path,
    *,
    industry: str = "",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Deconstruct a single reference video into reusable structural DNA (anti-copy compliant)."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand = read_json_safe(brand_dir / "brand.json")
    vp = Path(video_path)
    if not vp.is_absolute():
        vp = resolve_safe_path(brand_dir, str(video_path))
    else:
        vp = vp.resolve()
        if not vp.is_relative_to(brand_dir.resolve()):
            raise PermissionError("Reference video must reside inside the isolated brand directory.")
    if not vp.exists():
        raise FileNotFoundError(f"Video reference not found: {vp}")

    meta = _probe_video(vp)
    frames = _sample_video_frames(vp, n=12)
    visual_stats = _analyze_images_with_pillow(frames) if frames else {}
    cuts = _detect_scene_cuts_ffmpeg(vp)
    dur = meta.get("duration_sec") or 0.0
    avg_shot = round(dur / max(1, len(cuts) + 1), 2) if dur > 0 else None

    sheet_path = brand_dir / "references" / "intel" / "sheets" / f"{slugify(vp.stem)}-sheet.jpg"
    sheet_saved = _render_contact_sheet(frames, sheet_path)

    rec_style = _recommend_style(
        meta.get("aspect", "unknown"),
        visual_stats.get("light", "mid"),
        avg_shot,
        industry or (brand or {}).get("industry", ""),
    )

    return {
        "file": str(vp.relative_to(brand_dir)).replace("\\", "/"),
        "filename": vp.name,
        "analyzed_at": utc_now_iso(),
        "probe": meta,
        "pacing": {
            "detected_cuts_count": len(cuts),
            "cut_timestamps_sec": cuts[:30],
            "avg_shot_length_sec": avg_shot,
            "recommended_hook_window_sec": [0.0, 2.5],
        },
        "visual": {
            "light": visual_stats.get("light", "unknown"),
            "temperature": visual_stats.get("temperature", "unknown"),
            "busy": visual_stats.get("busy"),
            "dominant_colors": visual_stats.get("dominant", []),
            "emptiest_regions": visual_stats.get("emptiest_regions", ["top-center", "bottom-center"]),
        },
        "recommended_edit_kit_style": rec_style,
        "recommended_edit_kit_look": EDIT_KIT_STYLE_CATALOG[rec_style]["look"],
        "contact_sheet_path": sheet_saved,
        "anti_copy_rules": [
            "Extract only pacing, hook rhythm, camera movement, and empty-region layout.",
            "Never copy reference logos, actors, product claims, or verbatim scripts.",
        ],
    }


def read_json_safe(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def analyze_all_brand_video_references(
    brand_id: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Scan all brand-isolated reference video folders and write references/intel/video-style-dna.{json,md}."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand = read_json_safe(brand_dir / "brand.json")
    if not brand:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    video_exts = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
    search_dirs = [
        brand_dir / "references" / "videos",
        brand_dir / "references" / "user-supplied" / "videos",
        brand_dir / "video-editing" / "references",
        brand_dir / "video-campaign" / "references",
    ]
    found_files: list[Path] = []
    seen: set[Path] = set()
    for d in search_dirs:
        if d.exists():
            for p in sorted(d.rglob("*")):
                rp = p.resolve()
                if p.is_file() and p.suffix.lower() in video_exts and rp not in seen:
                    seen.add(rp)
                    found_files.append(rp)

    analyses = [
        analyze_video_reference(norm_brand, fp, industry=brand.get("industry", ""), workspace_root=root)
        for fp in found_files[:10]
    ]

    style_votes: dict[str, int] = {}
    for a in analyses:
        st = a["recommended_edit_kit_style"]
        style_votes[st] = style_votes.get(st, 0) + 1
    top_style = max(style_votes, key=lambda k: style_votes[k]) if style_votes else None

    doc = {
        "brand_id": norm_brand,
        "isolation_scope": f"brand:{norm_brand}",
        "updated_at": utc_now_iso(),
        "video_count": len(analyses),
        "primary_recommended_style": top_style,
        "style_catalog": EDIT_KIT_STYLE_CATALOG,
        "videos": analyses,
    }
    json_path = write_json_atomic(brand_dir / "references" / "intel" / "video-style-dna.json", doc)

    md_lines = [
        f"# Video Style DNA — {brand.get('brand_name', norm_brand)}",
        f"Updated: {doc['updated_at']} | Videos Analyzed: {len(analyses)} | Recommended Style: `{top_style or 'auto'}`",
        "",
    ]
    if not analyses:
        md_lines.append("No local reference videos found yet. Drop `.mp4`/`.mov` files into `references/videos/` or `references/user-supplied/videos/` and rerun.")
    for a in analyses:
        pr = a["probe"]
        md_lines.extend([
            f"## {a['filename']} (`{a['recommended_edit_kit_style']}`)",
            f"- **Aspect / Resolution:** {pr.get('aspect')} ({pr.get('width')}x{pr.get('height')}, {pr.get('fps')} fps, {pr.get('duration_sec')}s)",
            f"- **Pacing:** {a['pacing']['detected_cuts_count']} cuts (avg shot {a['pacing']['avg_shot_length_sec']}s)",
            f"- **Visual Tone:** {a['visual']['light']} / {a['visual']['temperature']} | Safe regions: {', '.join(a['visual']['emptiest_regions'])}",
            f"- **Dominant Colors:** {', '.join(a['visual']['dominant_colors']) or 'N/A'}",
            "",
        ])
    md_path = brand_dir / "references" / "intel" / "video-style-dna.md"
    write_text_atomic(md_path, "\n".join(md_lines))
    return {**doc, "json_path": str(json_path.resolve()), "md_path": str(md_path.resolve())}
