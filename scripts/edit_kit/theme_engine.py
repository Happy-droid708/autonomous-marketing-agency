"""Brand-isolated visual theme & Edit-Kit token extractor (logo, reference images, video frames, and brand.json)."""

from __future__ import annotations

import colorsys
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import read_json, resolve_brand_dir, resolve_workspace, slugify, utc_now_iso, write_json_atomic
from video_editor.precision_edit import find_ffmpeg_binary

STYLE_MOODS: dict[str, tuple[str, str, str, str]] = {
    "saas": ("tech", "Instrument Serif", "Inter Tight", "cool"),
    "motion-explainer": ("tech", "Instrument Serif", "Inter Tight", "cool"),
    "vox": ("editorial", "DM Serif Display", "Inter Tight", "warm"),
    "ali-abdaal": ("clean", "Instrument Serif", "Poppins", "cool"),
    "real-estate": ("luxury", "Playfair Display", "Inter Tight", "warm"),
    "construction": ("industrial", "Playfair Display", "Anton", "warm"),
    "gadzhi": ("luxury", "Playfair Display", "Inter Tight", "warm"),
    "bold-impact": ("bold", "Playfair Display", "Montserrat", "warm"),
    "podcast": ("bold", "Instrument Serif", "Inter Tight", "cool"),
    "finance": ("tech", "Instrument Serif", "Inter Tight", "cool"),
    "talking-head": ("clean", "Instrument Serif", "Inter Tight", "warm"),
}

ACCENT_CANDIDATES: dict[str, list[str]] = {
    "warm": ["#ffc24b", "#e8b04a", "#ff7a3d", "#d4af37"],
    "cool": ["#2b4bff", "#1ec8ff", "#6f86ff", "#3ef0b0"],
}


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (11, 13, 18)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (11, 13, 18)


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % (
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def ch(c: int) -> float:
        v = c / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = sorted([_relative_luminance(a), _relative_luminance(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


def lift_caption_color(accent_hex: str) -> str:
    """Lift accent until it reads >= 4.5:1 against near-black dark scrim."""
    r, g, b = _hex_to_rgb(accent_hex)
    k = 0.0
    while k < 0.9:
        cand = (int(r + (255 - r) * k), int(g + (255 - g) * k), int(b + (255 - b) * k))
        if contrast_ratio(cand, (20, 20, 20)) >= 4.5:
            return _rgb_to_hex(cand)
        k += 0.05
    return _rgb_to_hex((int(r + (255 - r) * k), int(g + (255 - g) * k), int(b + (255 - b) * k)))


def _infer_style_from_industry(industry: str) -> str:
    ind = (industry or "").lower()
    if any(k in ind for k in ("saas", "software", "tech", "ai", "app", "agency", "cloud")):
        return "saas"
    if any(k in ind for k in ("jewel", "gem", "luxury", "watch", "fashion", "real estate", "property")):
        return "real-estate"
    if any(k in ind for k in ("finance", "fintech", "wealth", "bank", "trading", "crypto")):
        return "finance"
    if any(k in ind for k in ("news", "media", "journal", "education", "edtech")):
        return "vox"
    if any(k in ind for k in ("construction", "industrial", "hardware", "manufacturing")):
        return "construction"
    if any(k in ind for k in ("podcast", "creator", "coaching")):
        return "podcast"
    return "talking-head"


def _sample_video_frames(video_path: Path, n: int = 8) -> list[Path]:
    ffmpeg_bin = find_ffmpeg_binary("ffmpeg")
    if not ffmpeg_bin or not video_path.exists():
        return []
    tmp_dir = Path(tempfile.mkdtemp(prefix="ek_theme_frames_"))
    dur = 0.0
    probe = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(video_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stderr
    if "Duration: " in probe:
        tok = probe.split("Duration: ", 1)[1].split(",", 1)[0]
        parts = tok.strip().split(":")
        if len(parts) == 3:
            try:
                dur = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            except ValueError:
                dur = 0.0
    fps = n / max(dur, 1.0)
    subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"fps={fps:.4f},scale=192:-2",
            str(tmp_dir / "f%02d.png"),
        ],
        check=False,
        capture_output=True,
    )
    return sorted(tmp_dir.glob("f*.png"))


def _analyze_images_with_pillow(image_paths: list[Path]) -> dict[str, Any]:
    try:
        from PIL import Image, ImageStat
    except ImportError:
        return {}

    lumas: list[float] = []
    temps: list[float] = []
    busy_vals: list[float] = []
    cells = [[0.0] * 3 for _ in range(3)]
    palette: dict[tuple[int, int, int], int] = {}
    used = 0

    for img_p in image_paths[:12]:
        try:
            with Image.open(img_p) as im_raw:
                im = im_raw.convert("RGB")
                st = ImageStat.Stat(im)
                r, g, b = st.mean
                lumas.append(0.299 * r + 0.587 * g + 0.114 * b)
                temps.append(r - b)
                busy_vals.append(sum(ImageStat.Stat(im.convert("L")).stddev))
                q = im.quantize(6).convert("RGB")
                for cnt, col in q.getcolors(64) or []:
                    palette[col] = palette.get(col, 0) + cnt
                w, h = im.size
                if w >= 9 and h >= 9:
                    gray = im.convert("L")
                    for i in range(3):
                        for j in range(3):
                            cell = gray.crop((j * w // 3, i * h // 3, (j + 1) * w // 3, (i + 1) * h // 3))
                            cells[i][j] += ImageStat.Stat(cell).stddev[0]
                used += 1
        except Exception:
            continue

    if not used or not palette:
        return {}

    for i in range(3):
        for j in range(3):
            cells[i][j] /= used

    dom = sorted(palette.items(), key=lambda kv: -kv[1])[:6]
    dominant_hex = [_rgb_to_hex(col) for col, _ in dom]

    # Pick most saturated dark/accent from sampled pixels
    sat_candidates: list[tuple[float, tuple[int, int, int]]] = []
    dark_candidates: list[tuple[float, tuple[int, int, int]]] = []
    for col, _ in dom:
        _, ll, ss = colorsys.rgb_to_hls(*(c / 255.0 for c in col))
        sat_candidates.append((ss, col))
        dark_candidates.append((ll, col))
    sat_candidates.sort(key=lambda x: -x[0])
    dark_candidates.sort(key=lambda x: x[0])

    L = sum(lumas) / len(lumas)
    T = sum(temps) / len(temps)
    B = sum(busy_vals) / len(busy_vals)
    light = "bright" if L > 150 else "dark" if L < 85 else "mid"
    temp = "warm" if T > 12 else "cool" if T < -8 else "neutral"
    emptiest = sorted(
        (
            (cells[i][j], f"{['top', 'middle', 'bottom'][i]}-{['left', 'center', 'right'][j]}")
            for i in range(3)
            for j in range(3)
        )
    )[:3]
    avg_rgb = tuple(int(sum(c[i] * n for c, n in dom) / sum(n for _, n in dom)) for i in range(3))

    return {
        "samples_analyzed": used,
        "light": light,
        "temperature": temp,
        "busy": round(B, 1),
        "dominant": dominant_hex,
        "emptiest_regions": [e[1] for e in emptiest],
        "strongest_saturated_hex": _rgb_to_hex(sat_candidates[0][1]) if sat_candidates and sat_candidates[0][0] > 0.15 else None,
        "darkest_hex": _rgb_to_hex(dark_candidates[0][1]) if dark_candidates else None,
        "avg_rgb": avg_rgb,
    }


def extract_brand_theme(
    brand_id: str,
    *,
    style: str | None = None,
    video_path: str | Path | None = None,
    logo_path: str | Path | None = None,
    workspace_root: str | Path | None = None,
    save: bool = True,
) -> dict[str, Any]:
    """Generate a contrast-verified Edit-Kit theme.json from brand config, logos, images, and/or reference video."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand = read_json(brand_dir / "brand.json")
    if not brand:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    chosen_style = (style or "").strip().lower() or _infer_style_from_industry(brand.get("industry", ""))
    if chosen_style not in STYLE_MOODS:
        chosen_style = "talking-head"
    mood, serif, sans, fam = STYLE_MOODS[chosen_style]

    # Collect visual evidence inside this isolated brand only
    image_exts = {".png", ".jpg", ".jpeg", ".webp"}
    video_exts = {".mp4", ".mov", ".webm", ".mkv"}

    logos = [
        p
        for p in sorted((brand_dir / "logos").glob("*"))
        if p.is_file() and p.suffix.lower() in image_exts
    ] if (brand_dir / "logos").exists() else []
    if logo_path:
        lp = Path(logo_path)
        if lp.exists() and lp.is_file():
            logos.insert(0, lp)

    ref_images: list[Path] = []
    for d in (
        brand_dir / "references" / "images",
        brand_dir / "references" / "user-supplied" / "images",
        brand_dir / "video-editing" / "real-assets",
    ):
        if d.exists():
            ref_images.extend(p for p in sorted(d.rglob("*")) if p.is_file() and p.suffix.lower() in image_exts)

    vid_frames: list[Path] = []
    vid_file: Path | None = Path(video_path) if video_path else None
    if vid_file is None:
        for d in (
            brand_dir / "references" / "user-supplied" / "videos",
            brand_dir / "references" / "videos",
            brand_dir / "video-editing" / "references",
            brand_dir / "video-editing" / "raw-stock",
        ):
            if d.exists():
                found = [p for p in sorted(d.rglob("*")) if p.is_file() and p.suffix.lower() in video_exts]
                if found:
                    vid_file = found[0]
                    break
    if vid_file and vid_file.exists():
        vid_frames = _sample_video_frames(vid_file)

    logo_stats = _analyze_images_with_pillow(logos) if logos else {}
    footage_stats = _analyze_images_with_pillow(vid_frames or ref_images) if (vid_frames or ref_images) else {}

    identity = brand.get("identity", {}) or {}
    brand_colors = [str(c).strip() for c in (identity.get("primary_colours") or []) if str(c).strip().startswith("#")]
    brand_fonts = [str(f).strip() for f in (identity.get("typography") or []) if str(f).strip()]
    if len(brand_fonts) >= 2:
        serif, sans = brand_fonts[0], brand_fonts[1]
    elif len(brand_fonts) == 1:
        sans = brand_fonts[0]

    # Priority: explicit brand_colors > logo quantized colors > footage contrast > style defaults
    bg_hex = brand_colors[0] if brand_colors else (logo_stats.get("darkest_hex") or "#0b0d12")
    bg_rgb = _hex_to_rgb(bg_hex)
    if _relative_luminance(bg_rgb) > 0.45 and len(brand_colors) == 0:
        bg_hex = "#0b0d12"
        bg_rgb = _hex_to_rgb(bg_hex)

    accent_hex = ""
    if len(brand_colors) >= 2:
        accent_hex = brand_colors[1]
    elif logo_stats.get("strongest_saturated_hex"):
        accent_hex = logo_stats["strongest_saturated_hex"]
    elif footage_stats.get("avg_rgb"):
        avg = footage_stats["avg_rgb"]
        cands = ACCENT_CANDIDATES[fam] + ACCENT_CANDIDATES["cool" if fam == "warm" else "warm"][:1]
        readable = [c for c in cands if contrast_ratio(_hex_to_rgb(c), avg) >= 3.0]
        accent_hex = readable[0] if readable else cands[0]
    else:
        accent_hex = ACCENT_CANDIDATES[fam][0]

    accent2_hex = brand_colors[2] if len(brand_colors) >= 3 else ACCENT_CANDIDATES["cool" if fam == "warm" else "warm"][0]
    text_hex = "#111318" if _relative_luminance(bg_rgb) > 0.45 else "#f5f2ea"
    neg_hex = "#ff4a5a"
    ar, ag, ab = _hex_to_rgb(accent_hex)
    cap_hex = lift_caption_color(accent_hex)
    bg_accent_contrast = round(contrast_ratio(_hex_to_rgb(accent_hex), bg_rgb), 2)

    light_label = footage_stats.get("light", "dark" if _relative_luminance(bg_rgb) <= 0.45 else "bright")
    temp_label = footage_stats.get("temperature", "warm" if fam == "warm" else "cool")
    emptiest = footage_stats.get("emptiest_regions", ["top-center", "bottom-center", "middle-left"])

    notes = [
        f"Style '{chosen_style}' (mood: {mood}) mapped for {brand.get('brand_name', norm_brand)}.",
        f"Primary contrast (accent {accent_hex} on bg {bg_hex}): {bg_accent_contrast}:1.",
        f"Preferred headline regions (least visual clutter): {', '.join(emptiest)}. Never place text over faces or logos.",
        "Kinetic typography captions only (never boxed karaoke); add .mk-scrim on bright footage.",
        f"Keep negative emphasis words in {neg_hex}; hero key words in {cap_hex}.",
    ]

    theme: dict[str, Any] = {
        "brand_id": norm_brand,
        "brand_name": brand.get("brand_name", norm_brand),
        "isolation_scope": f"brand:{norm_brand}",
        "generated_at": utc_now_iso(),
        "style": chosen_style,
        "mood": mood,
        "colors": {
            "bg": bg_hex,
            "text": text_hex,
            "accent": accent_hex,
            "accent2": accent2_hex,
            "cap_color": cap_hex,
            "negative": neg_hex,
            "accent_contrast_on_bg": bg_accent_contrast,
        },
        "fonts": {
            "display": sans,
            "serif": serif,
            "body": sans,
            "mono": "JetBrains Mono",
        },
        "logo": {
            "primary": logos[0].name if logos else "",
            "available_logos": [p.name for p in logos],
            "placement": "end card + clean high-contrast corner lockup",
        },
        "cards": {
            "style": "dark glass" if _relative_luminance(bg_rgb) <= 0.45 else "light glass",
            "radius": 26,
            "border": "1.5px solid rgba(255,255,255,0.14)",
            "shadow": "soft",
        },
        "captions": {
            "style": "kinetic",
            "case": "upper key word",
            "highlight": "accent",
            "safe_zones": {
                "9:16": {"x": [150, 930], "y": [210, 1530], "margin_v": 280},
                "16:9": {"x": [96, 1824], "y": [54, 1026], "margin_v": 72},
                "4:5": {"x": [90, 990], "y": [140, 1180], "margin_v": 150},
                "1:1": {"x": [90, 990], "y": [120, 940], "margin_v": 120},
            },
        },
        "footage": {
            "light": light_label,
            "temperature": temp_label,
            "busy": footage_stats.get("busy", 0.0),
            "dominant": footage_stats.get("dominant", brand_colors[:4]),
            "emptiest_regions": emptiest,
            "source_video": vid_file.name if vid_file else None,
            "logo_sampled": bool(logo_stats),
        },
        "css": {
            "bg": bg_hex,
            "text": text_hex,
            "accent": accent_hex,
            "second": accent2_hex,
            "cap-color": cap_hex,
            "accent-glow": f"rgba({ar},{ag},{ab},0.5)",
            "neg": neg_hex,
            "display": f'"{sans}", sans-serif',
            "serif": f'"{serif}", serif',
            "mono": '"JetBrains Mono", monospace',
        },
        "notes": notes,
        "rules": [
            f"Use ONLY {brand.get('brand_name', norm_brand)} brand colors/fonts/logo (never mix brands).",
            "No em/en dashes in on-screen video copy.",
            "Smooth eased zooms on impact lines; cut-the-curve transitions along one dominant vector.",
        ],
    }

    if save:
        intel_path = brand_dir / "references" / "intel" / "brand-theme.json"
        id_path = brand_dir / "identity" / "edit-kit-theme.json"
        write_json_atomic(intel_path, theme)
        write_json_atomic(id_path, theme)
        theme["saved_paths"] = [str(intel_path.resolve()), str(id_path.resolve())]
    return theme
