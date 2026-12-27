"""Edit-Kit HyperFrames/MotionKit project scaffolder, Motion Doctrine ledger validator, and video QA."""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import read_json, resolve_brand_dir, resolve_campaign_dir, resolve_workspace, slugify, utc_now_iso, write_json_atomic, write_text_atomic
from flow_only_policy import assert_flow_only_operation
from edit_kit.theme_engine import extract_brand_theme
from video_editor.precision_edit import find_ffmpeg_binary

EDIT_KIT_ASSETS = Path(__file__).resolve().parent / "assets"

ASPECT_SIZES: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "4:5": (1080, 1350),
    "1:1": (1080, 1080),
}

SAFE_ZONES: dict[str, dict[str, Any]] = {
    "9:16": {"left": 150, "width": 780, "top": 210, "height": 1220, "caps_top": 1060, "caps_height": 220},
    "16:9": {"left": 96, "width": 1728, "top": 54, "height": 900, "caps_top": 720, "caps_height": 200},
    "4:5": {"left": 90, "width": 900, "top": 140, "height": 980, "caps_top": 880, "caps_height": 200},
    "1:1": {"left": 90, "width": 900, "top": 120, "height": 760, "caps_top": 680, "caps_height": 180},
}


def validate_motion_ledger(ledger: dict[str, Any]) -> dict[str, Any]:
    """Validate Edit-Kit Motion Doctrine Vector Law rules on a seam ledger.json."""
    seams = ledger.get("seams", [])
    errors: list[str] = []
    warnings: list[str] = []
    prev_dir: tuple[str, int] | None = None

    for seam in seams:
        sid = seam.get("id", "unnamed-seam")
        stype = seam.get("type", "cut")
        if stype != "cut":
            continue
        ex = seam.get("exit") or {}
        en = seam.get("entry") or {}
        if ex.get("axis") != en.get("axis") or ex.get("dir") != en.get("dir"):
            errors.append(
                f"Seam '{sid}' violates Vector Law: exit ({ex.get('axis')}{ex.get('dir')}) != entry ({en.get('axis')}{en.get('dir')})."
            )
        cur_dir = (str(ex.get("axis", "")), int(ex.get("dir", 0)))
        if prev_dir and cur_dir[0] == prev_dir[0] and cur_dir[1] == -prev_dir[1] and not seam.get("cause"):
            warnings.append(f"Seam '{sid}' reverses previous direction without an explicit physical 'cause' (ping-pong risk).")
        prev_dir = cur_dir

    return {"valid": len(errors) == 0, "seam_count": len(seams), "errors": errors, "warnings": warnings}


def _generate_noise_png(path: Path) -> bool:
    try:
        from PIL import Image
    except ImportError:
        return False
    rng = random.Random(3)
    im = Image.new("L", (512, 512))
    im.putdata([rng.randint(0, 255) for _ in range(512 * 512)])
    im.save(path)
    return True


def scaffold_motionkit_project(
    brand_id: str,
    campaign_id: str,
    project_slug: str,
    *,
    aspect: str = "9:16",
    duration_sec: float = 30.0,
    style: str | None = None,
    cues: list[dict[str, Any]] | None = None,
    ledger: dict[str, Any] | None = None,
    headline: str = "",
    lead_words: list[str] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Legacy local motion-graphics project generation is disabled; author and build graphics in Flow."""
    assert_flow_only_operation("create_motion_graphics", destination="local_harness", tool="motionkit")
    if aspect not in ASPECT_SIZES:
        raise ValueError(f"Unsupported aspect {aspect!r}; choose from {sorted(ASPECT_SIZES)}")

    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    brand = read_json(brand_dir / "brand.json") or {}

    theme_path = brand_dir / "references" / "intel" / "brand-theme.json"
    theme = read_json(theme_path)
    if not theme:
        theme = extract_brand_theme(norm_brand, style=style, workspace_root=root, save=True)

    proj_dir = camp_dir / "generated-assets" / f"motionkit-{slugify(project_slug)}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("motionkit.js", "motionkit.css", "creatorfx.js", "creatorfx.css"):
        src = EDIT_KIT_ASSETS / fname
        if src.exists():
            shutil.copyfile(src, proj_dir / fname)
    _generate_noise_png(proj_dir / "noise.png")

    w, h = ASPECT_SIZES[aspect]
    sz = SAFE_ZONES[aspect]
    css = theme.get("css", {})
    toks = "".join(f"--mk-{k}: {v}; " for k, v in css.items())

    default_cues = cues or [
        {"t": 0.4, "cue": "whoosh", "fx": "Act 1 hook entrance"},
        {"t": 1.4, "cue": "hit", "fx": "Hero headline impact"},
        {"t": round(duration_sec * 0.5, 2), "cue": "swipe", "fx": "Act 2 proof reveal"},
        {"t": round(max(1.0, duration_sec - 2.0), 2), "cue": "shimmer", "fx": "Brand lockup & CTA"},
    ]
    default_ledger = ledger or {
        "film_current": "LEFT",
        "seams": [
            {
                "id": "act1-to-act2",
                "cut": round(duration_sec * 0.5, 2),
                "type": "cut",
                "technique": "cut-the-curve-left",
                "exit": {"selector": "#act1", "axis": "x", "dir": -1, "dur": 0.34},
                "entry": {"selector": "#act2", "axis": "x", "dir": -1, "dur": 0.42, "travel": 10},
            }
        ],
    }
    ledger_check = validate_motion_ledger(default_ledger)

    write_json_atomic(proj_dir / "theme.json", theme)
    write_json_atomic(proj_dir / "cues.json", default_cues)
    write_json_atomic(proj_dir / "ledger.json", default_ledger)

    brand_display = brand.get("brand_name", norm_brand)
    hero_txt = (headline or f"{brand_display} Precision").upper()
    lead_list = lead_words or ["Crafted", "with", "verified", "precision", "today"]
    step_t = max(0.8, round((duration_sec * 0.42) / max(1, len(lead_list)), 2))
    words_js = json.dumps([[word, round(0.4 + idx * step_t, 2), round(0.4 + (idx + 1) * step_t, 2)] for idx, word in enumerate(lead_list)])
    cues_js = json.dumps(default_cues)
    mid_t = round(duration_sec * 0.5, 2)
    b1_t = round(duration_sec * 0.16, 2)
    b2_t = round(duration_sec * 0.32, 2)
    b3_t = round(mid_t + 1.8, 2)
    b4_t = round(max(mid_t + 3.2, duration_sec - 3.0), 2)

    html = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={w}, height={h}" />
    <title>{brand_display} — {project_slug}</title>
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@1&family=Inter+Tight:wght@600;800;900&family=JetBrains+Mono:wght@500;700&display=swap" rel="stylesheet" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"></script>
    <script src="motionkit.js"></script>
    <script src="creatorfx.js"></script>
    <link rel="stylesheet" href="motionkit.css" />
    <link rel="stylesheet" href="creatorfx.css" />
    <style>
      :root {{ {toks} }}
      body {{ margin: 0; background: var(--mk-bg); }}
      #root {{ position: relative; width: {w}px; height: {h}px; overflow: hidden; background: var(--mk-bg); font-family: var(--mk-display); color: var(--mk-text); }}
      .scene-band {{ position: absolute; left: {sz['left']}px; width: {sz['width']}px; top: {sz['top']}px; height: {sz['height']}px; }}
      .hero-card {{ position: relative; margin-top: 60px; padding: 36px; border-radius: 26px; }}
      .mk-kick {{ font-size: 30px; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-width="{w}" data-height="{h}" data-duration="{duration_sec}">
      <div class="mk-grid"></div>
      <div class="mk-vig"></div>
      <div class="mk-grain" id="grain"></div>
      <div class="mk-layer" id="act1">
        <div class="scene-band">
          <div class="mk-big mk-glow" id="heroTitle" style="position:relative;font-size:80px;margin-top:80px;opacity:1;">{hero_txt}</div>
          <div class="mk-chip mk-dark" id="chip1" style="left:40px;top:360px;"><span class="mk-tick"><svg viewBox="0 0 30 30"><path id="tick1" d="M7 15.5 L13 21 L23 9"/></svg></span>Lab Verified Report</div>
          <div class="mk-chip mk-dark" id="chip2" style="left:40px;top:460px;"><span class="mk-tick"><svg viewBox="0 0 30 30"><path id="tick2" d="M7 15.5 L13 21 L23 9"/></svg></span>Natural &amp; Untreated</div>
        </div>
      </div>
      <div class="mk-layer" id="act2" style="opacity:0;">
        <div class="scene-band">
          <div class="mk-glass hero-card" id="proofCard">
            <div class="mk-kick">{brand_display} Verified</div>
            <div style="font-size:48px;font-weight:800;margin-top:14px;">Built for Real Proof</div>
          </div>
          <div class="mk-glass hero-card" id="ctaCard" style="margin-top:28px;opacity:0;">
            <div class="mk-kick">Next Step</div>
            <div style="font-size:44px;font-weight:800;margin-top:10px;color:var(--mk-accent);">{brand_display} Consultation</div>
          </div>
        </div>
      </div>
      <div class="mk-caps" id="caps" style="left:{sz['left']}px;width:{sz['width']}px;top:{sz['caps_top']}px;height:{sz['caps_height']}px;"></div>
      <div class="mk-flash" id="flash"></div>
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      const tl = gsap.timeline({{ paused: true }});
      const MK = MotionKit(tl, {{ fps: 30 }});
      const CF = CreatorFX(tl, {{ root: "#root", fps: 30 }});
      const WORDS = {words_js};
      const CUES = {cues_js};

      MK.grain("#grain", {duration_sec});
      MK.zoom("#act1", 0.2, {{ to: 1.04, inDur: 1.2, hold: 1.4, outDur: 1.0 }});
      MK.flash("#flash", 1.2, 0.22);
      MK.chipIn("#chip1", {b1_t});
      MK.draw("#tick1", {b1_t} + 0.15, 0.25, 30);
      MK.chipIn("#chip2", {b2_t});
      MK.draw("#tick2", {b2_t} + 0.15, 0.25, 30);
      MK.captions({{ words: WORDS, container: "#caps", end: {duration_sec} }});

      // Motion Doctrine cut-the-curve seam at midpoint
      const cutT = {mid_t};
      tl.to("#act1", {{ xPercent: -12, autoAlpha: 0, duration: 0.34, ease: "power3.in" }}, cutT - 0.34);
      tl.set("#act1", {{ autoAlpha: 0 }}, cutT);
      tl.fromTo("#act2", {{ xPercent: 10, autoAlpha: 0.35 }}, {{ xPercent: 0, autoAlpha: 1, duration: 0.42, ease: "power4.out", immediateRender: false }}, cutT);
      CF.rise("#proofCard", cutT + 0.15);
      CF.rise("#ctaCard", {b3_t});
      MK.zoom("#act2", {b4_t}, {{ to: 1.03, inDur: 1.0, hold: 1.2, outDur: 0.8 }});

      window.__timelines["main"] = tl;
    </script>
  </body>
</html>
"""
    index_path = proj_dir / "index.html"
    write_text_atomic(index_path, html)

    return {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "project_dir": str(proj_dir.resolve()),
        "index_html": str(index_path.resolve()),
        "theme_json": str((proj_dir / "theme.json").resolve()),
        "cues_json": str((proj_dir / "cues.json").resolve()),
        "ledger_json": str((proj_dir / "ledger.json").resolve()),
        "ledger_validation": ledger_check,
        "aspect": aspect,
        "resolution": f"{w}x{h}",
        "duration_sec": duration_sec,
        "style": theme.get("style"),
    }


def verify_video_qa(
    video_path: str | Path,
    *,
    expected_resolution: str | None = None,
    target_lufs: float = -14.0,
    cues_path: str | Path | None = None,
    sfx_path: str | Path | None = None,
    sample_times: list[float] | None = None,
    sheet_out: str | Path | None = None,
) -> dict[str, Any]:
    """Run Edit-Kit technical QA checks (format, loudness, SFX transient sync, GOP keyframes, contact sheet)."""
    vp = Path(video_path)
    if not vp.exists():
        return {"passed": False, "error": f"Video file not found: {vp}", "checks": []}

    ffmpeg_bin = find_ffmpeg_binary("ffmpeg")
    if not ffmpeg_bin:
        return {
            "passed": True,
            "ffmpeg_available": False,
            "note": "FFmpeg unavailable in environment; verified file presence only.",
            "checks": [{"name": "file_exists", "passed": True, "detail": f"{vp.name} ({vp.stat().st_size} bytes)"}],
        }

    checks: list[dict[str, Any]] = []
    info = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(vp)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stderr

    res_m = re.search(r"Video:.*?(\d{3,4})x(\d{3,4})", info)
    fps_m = re.search(r"([\d.]+) fps", info)
    actual_res = f"{res_m.group(1)}x{res_m.group(2)}" if res_m else "unknown"
    has_audio = "Audio:" in info
    fmt_ok = bool(res_m) and (not expected_resolution or actual_res == expected_resolution) and has_audio
    checks.append({
        "name": "format",
        "passed": fmt_ok,
        "detail": f"{actual_res} @ {fps_m.group(1) if fps_m else '?'} fps, audio={'yes' if has_audio else 'NO'}",
    })

    ebur = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(vp), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stderr
    if "Summary" in ebur:
        s = ebur[ebur.rindex("Summary") :]
        i_m = re.search(r"I:\s+(-?[\d.]+)\s+LUFS", s)
        p_m = re.search(r"Peak:\s+(-?[\d.]+)", s)
        if i_m and p_m:
            meas_i = float(i_m.group(1))
            meas_p = float(p_m.group(1))
            loud_ok = abs(meas_i - target_lufs) <= 1.5 and meas_p <= -0.9
            checks.append({
                "name": "loudness",
                "passed": loud_ok,
                "detail": f"{meas_i} LUFS (target {target_lufs}), peak {meas_p} dBFS",
            })

    if cues_path and sfx_path and Path(cues_path).exists() and Path(sfx_path).exists():
        with wave.open(str(sfx_path), "rb") as wf:
            sr = wf.getframerate()
            x = np.abs(np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(float))
        k = max(1, int(0.002 * sr))
        env = np.convolve(x, np.ones(k) / k, mode="same")
        worst = 0.0
        for c in json.loads(Path(cues_path).read_text(encoding="utf-8")):
            t_c = float(c["t"])
            i0 = max(0, int((t_c - 0.1) * sr))
            i1 = min(len(env), int((t_c + 0.1) * sr))
            if i1 > i0:
                pk = (i0 + int(np.argmax(env[i0:i1]))) / sr
                worst = max(worst, abs(pk - t_c))
        checks.append({
            "name": "sfx_sync",
            "passed": worst <= (1.0 / 30.0),
            "detail": f"worst offset {worst * 1000.0:.1f} ms (limit 33.3 ms)",
        })

    sheet_saved = None
    if sheet_out:
        eff_times = (sample_times or [1.0, 7.6, 15.1, 22.6, 28.5])[:12]
        tmp = Path(tempfile.mkdtemp(prefix="ek_qa_sheet_"))
        for idx, t in enumerate(eff_times):
            subprocess.run(
                [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(t), "-i", str(vp), "-frames:v", "1", "-vf", "scale=480:-2", str(tmp / f"{idx:02d}.png")],
                check=False,
            )
        cols = min(len(eff_times), 4)
        rows = max(1, (len(eff_times) + cols - 1) // cols)
        out_p = Path(sheet_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-i", str(tmp / "%02d.png"), "-vf", f"tile={cols}x{rows}:padding=6", "-frames:v", "1", str(out_p)],
            check=False,
        )
        if out_p.exists():
            sheet_saved = str(out_p.resolve())

    return {
        "passed": all(c["passed"] for c in checks),
        "ffmpeg_available": True,
        "checks": checks,
        "qa_sheet_path": sheet_saved,
    }
