"""Flow-native campaign studio: strategy, storyboards and Flow execution manifests."""

from __future__ import annotations

import html as html_lib
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import read_json, resolve_brand_dir, resolve_campaign_dir, resolve_workspace, slugify, utc_now_iso, write_json_atomic, write_text_atomic
from character_identity import GenerationOrderError, MODEL_PRESERVATION_DISCLAIMER, load_character_bible
from edit_kit.project_builder import validate_motion_ledger
from edit_kit.theme_engine import extract_brand_theme
from edit_kit.video_ref_analyzer import EDIT_KIT_STYLE_CATALOG


def _clean_onscreen_text(text: str) -> str:
    """Enforce Edit-Kit house rule: no em/en dashes in on-screen video copy."""
    return str(text).replace("\u2014", " - ").replace("\u2013", "-").strip()


CREATIVE_BATCH_QUOTA: dict[str, Any] = {
    "flow_images": {"min_count": 3, "max_count": 5, "default_count": 5, "provider": "google_flow"},
    "flow_30s_videos": {
        "count": 2,
        "duration_sec": 30.0,
        "provider": "google_flow",
        "distinct_hooks_required": True,
        "shared_character_lock": True,
    },
    "voice_music_sfx_motion_graphics_and_final_edit": {"provider": "google_flow", "required": True},
}


def recommend_campaign_blueprint(
    brand_id: str,
    *,
    objective: str = "conversion",
    style: str | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Build a brand-isolated creative & production blueprint combining Meta Ads intel, Brand Theme DNA & Edit-Kit styles."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand = read_json(brand_dir / "brand.json")
    if not brand:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    mem = read_json(brand_dir / "memory" / "brand-memory.json", default={}) or {}
    theme = read_json(brand_dir / "references" / "intel" / "brand-theme.json")
    if not theme:
        theme = extract_brand_theme(norm_brand, style=style, workspace_root=root, save=True)

    dna = read_json(brand_dir / "references" / "intel" / "video-style-dna.json", default={}) or {}
    chosen_style = (style or "").strip().lower() or dna.get("primary_recommended_style") or theme.get("style") or "bold-impact"
    if chosen_style not in EDIT_KIT_STYLE_CATALOG:
        chosen_style = "bold-impact"

    brand_name = brand.get("brand_name", norm_brand)
    identity = brand.get("identity", {}) or {}
    value_prop = identity.get("value_proposition") or f"Verified {brand.get('industry', 'brand')} solutions from {brand_name}"
    prohibited = mem.get("prohibited_claims") or []

    angles = [
        {
            "funnel_stage": "TOFU",
            "angle_name": "Pattern-Interrupt Contrast Hook",
            "hook_3_words": _clean_onscreen_text("Stop Guessing Today"),
            "format": "9:16 Reels / Shorts (30s two-act)",
            "production_track": "Google Flow Agent multi-shot production and native finishing",
            "motion_route": "Staged reveals + Cut-the-curve LEFT",
        },
        {
            "funnel_stage": "MOFU",
            "angle_name": "Verified Proof & Product Walkthrough",
            "hook_3_words": _clean_onscreen_text("See Real Proof"),
            "format": "4:5 Meta Feed + 16:9 YouTube Explainer",
            "production_track": "Google Flow native video editing, motion graphics and Scenebuilder",
            "motion_route": "Sequenced UI life + Smooth zoom on impact line",
        },
        {
            "funnel_stage": "BOFU",
            "angle_name": "Objection Killer & Direct Offer",
            "hook_3_words": _clean_onscreen_text("Why Buyers Trust"),
            "format": "9:16 + 1:1 Meta Conversion Ad",
            "production_track": "Google Flow native kinetic typography, callouts and end-card animation",
            "motion_route": "Stillness before climax (0.4s) + Logo shimmer payoff",
        },
    ]

    dual_video_hooks = [
        {
            "video_id": "video-01",
            "duration_sec": 30.0,
            "structure": "15s Act 1 + 15s Act 2",
            "hook_angle": "Wait-Time & Relatable Daily Friction",
            "hook_text": _clean_onscreen_text("18 Minute Ka Intezaar Kyun?"),
            "shared_character_lock": True,
        },
        {
            "video_id": "video-02",
            "duration_sec": 30.0,
            "structure": "15s Act 1 + 15s Act 2",
            "hook_angle": "Sahi Samay & Instant Clarity Turn",
            "hook_text": _clean_onscreen_text("Har Sawaal Ka Sahi Jawaab"),
            "shared_character_lock": True,
        },
    ]

    return {
        "brand_id": norm_brand,
        "brand_name": brand_name,
        "isolation_scope": f"brand:{norm_brand}",
        "objective": objective,
        "recommended_style": chosen_style,
        "style_description": EDIT_KIT_STYLE_CATALOG[chosen_style]["look"],
        "theme_palette": theme.get("colors", {}),
        "theme_fonts": theme.get("fonts", {}),
        "value_proposition": value_prop,
        "prohibited_claims_guardrail": prohibited,
        "creative_deliverables_quota": copy.deepcopy(CREATIVE_BATCH_QUOTA) if "copy" in globals() else json.loads(json.dumps(CREATIVE_BATCH_QUOTA)),
        "dual_video_hook_plan": dual_video_hooks,
        "production_tracks": [
            "Primary: Google Flow Agent (when visibly available) for multi-shot image/video/audio/graphics/editing/assembly.",
            "Fallback: Google Flow native image/video generation, video-to-video editing and Scenebuilder; missing features block release.",
            "All stills, video, voice, music, SFX, motion graphics, captions and final edits are produced inside the same Google Flow project.",
        ],
        "creative_angles": angles,
    }


def build_creative_batch_plan(
    brand_id: str,
    campaign_id: str,
    *,
    flow_image_count: int = 5,
    flow_image_prompts: list[str] | None = None,
    video_hooks: list[str] | None = None,
    character_ids: list[str] | None = None,
    gpt_hooks: list[str] | None = None,
    # Deprecated compatibility inputs: interpreted only as GPT-authored copy, never as a ChatGPT image-generation route.
    chatgpt_image_count: int | None = None,
    chatgpt_hooks: list[str] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Build a Flow-only image/video batch plan; no media is generated by this local planner."""
    if chatgpt_image_count is not None and not (3 <= int(chatgpt_image_count) <= 5):
        raise ValueError(f"Deprecated chatgpt_image_count compatibility input must be between 3 and 5 (got {chatgpt_image_count}); it does not select an image provider or change the Flow image batch size.")
    if not (3 <= int(flow_image_count) <= 5):
        raise ValueError(f"flow_image_count must be between 3 and 5 (got {flow_image_count}).")

    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    brand = read_json(brand_dir / "brand.json") or {}
    brand_name = brand.get("brand_name", norm_brand)

    bible = read_json(camp_dir / "references" / "character-identity-bible.json") or {}
    bible_cids = [c["character_id"] for c in bible.get("characters", []) if c.get("character_id")]
    shared_cids = [slugify(c) for c in (character_ids or bible_cids)] or ["protagonist"]
    identity_hash = bible.get("identity_hash", "")

    default_hooks = [
        f"{brand_name}: Bina Intezaar Sahi Raah",
        "18 Minute Ka Intezaar Kyun?",
        "Har Sawaal Ke Alag Margdarshak",
        "Apna Sahi Samay Abhi Jaano",
        "Seedhi Baat, Bharosemand Jawaab",
    ]
    hook_source = list(gpt_hooks or chatgpt_hooks or default_hooks)[:int(flow_image_count)]
    while len(hook_source) < int(flow_image_count):
        hook_source.append(default_hooks[len(hook_source) % len(default_hooks)])

    default_flow_stills = [
        "Hero portrait close-up with natural warm key light and expressive curiosity",
        "Character using a phone naturally with a restrained, readable screen",
        "Calm specialist guidance medium shot with warm atmospheric depth",
        "Relief moment in a believable everyday Indian environment",
        "Clean commercial brand payoff portrait with upper and lower safe zones clear",
    ]
    raw_flow = list(flow_image_prompts or default_flow_stills)[:int(flow_image_count)]
    while len(raw_flow) < int(flow_image_count):
        raw_flow.append(default_flow_stills[len(raw_flow) % len(default_flow_stills)])

    flow_image_batch = [
        {
            "slot": idx + 1,
            "provider": "google_flow",
            "prompt_destination": "google-flow-image",
            "generation_location": "google_flow_project",
            "aspect_ratio": ["4:5", "4:5", "1:1", "9:16", "4:5"][idx % 5],
            "gpt_authored_hook_copy": _clean_onscreen_text(hook_source[idx]),
            "gpt_authored_shot_brief": _clean_onscreen_text(raw_flow[idx]),
            "shared_character_ids": list(shared_cids),
            "parent_identity_hash": identity_hash,
            "photorealism_rules": "Natural skin microtexture, tactile fabric weave and drape, accurate product geometry, layered background depth, physically plausible movement.",
            "prompt_gate_required": True,
        }
        for idx in range(int(flow_image_count))
    ]

    default_vid_hooks = ["18 Minute Ka Intezaar Kyun?", "Har Baar Vahi Purana Rashifal Kyun?"]
    chosen_vid_hooks = [_clean_onscreen_text(h) for h in (video_hooks or default_vid_hooks)]
    if len(chosen_vid_hooks) != 2 or not all(chosen_vid_hooks):
        raise ValueError("video_hooks must contain exactly 2 non-empty hooks (one per 30s video).")
    if slugify(chosen_vid_hooks[0]) == slugify(chosen_vid_hooks[1]):
        raise ValueError("Video 1 and Video 2 must have distinct hooks (duplicate hook provided).")

    videos_plan = [
        {
            "video_id": f"video-{idx + 1:02d}",
            "title": f"{brand_name} 30s Story - Hook {idx + 1}",
            "provider": "google_flow",
            "prompt_destination": "google-flow-video",
            "generation_and_edit_location": "google_flow_project",
            "duration_sec": 30.0,
            "structure": "Act 1 (0-15s Hook & Problem) + Act 2 (15-30s Resolution & CTA)",
            "hook_text": chosen_vid_hooks[idx],
            "shared_character_ids": list(shared_cids),
            "parent_identity_hash": identity_hash,
            "requires_shared_character_lock": True,
            "native_flow_audio_required": True,
            "native_flow_motion_graphics_required": True,
            "native_flow_scene_assembly_required": True,
            "prompt_gate_required": True,
        }
        for idx in range(2)
    ]

    plan = {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "generated_at": utc_now_iso(),
        "creative_provider": "google_flow",
        "all_generation_and_editing_inside_flow": True,
        "shared_character_ids": list(shared_cids),
        "parent_identity_hash": identity_hash,
        "quota": {
            "flow_images_count": len(flow_image_batch),
            "flow_30s_videos_count": len(videos_plan),
            "all_videos_share_same_characters": True,
            "all_videos_have_distinct_hooks": True,
            "voice_music_sfx_motion_graphics_and_final_edit_provider": "google_flow",
        },
        "flow_images_batch": flow_image_batch,
        "videos_30s": videos_plan,
        "local_media_generation_performed": False,
        "local_media_editing_performed": False,
        "status": "PENDING_FLOW_UI_CAPABILITY_DISCOVERY",
    }
    json_path = write_json_atomic(camp_dir / "strategy" / "creative-batch-plan.json", plan)

    md_lines = [
        f"# Google Flow Campaign Batch Plan - {brand_name} ({campaign_id})",
        f"- Shared Locked Characters: {', '.join(shared_cids)} (Identity Hash: {identity_hash[:12] or 'pending-phase-1'})",
        f"- Google Flow Images: {len(flow_image_batch)} (all generated inside the campaign Flow project)",
        f"- Google Flow Videos: {len(videos_plan)} x 30s (distinct hooks, same locked character set)",
        "- Audio / Motion Graphics / Editing / Assembly: Google Flow only",
        "",
        "## Flow Image Batch",
        *[f"- Slot {item['slot']} ({item['aspect_ratio']}): {item['gpt_authored_hook_copy']} — {item['gpt_authored_shot_brief']}" for item in flow_image_batch],
        "",
        "## Flow Video Batch",
        *[f"- {v['video_id']} (30s): {v['hook_text']} | Characters: {', '.join(v['shared_character_ids'])}" for v in videos_plan],
        "",
        "No media was generated locally. Validate current Flow UI capabilities and submit approved GPT-authored prompts through the prompt gate.",
    ]
    md_path = write_text_atomic(camp_dir / "strategy" / "creative-batch-plan.md", "\n".join(md_lines) + "\n")
    return {**plan, "json_path": str(json_path.resolve()), "markdown_path": str(md_path.resolve())}



def build_themed_storyboard(
    brand_id: str,
    campaign_id: str,
    title: str,
    *,
    aspect: str = "9:16",
    duration_sec: float = 30.0,
    style: str | None = None,
    beats: list[dict[str, Any]] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Generate a brand-themed STORYBOARD.md, visual storyboard.html, cues.json, and Motion Doctrine ledger.json."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    brand = read_json(brand_dir / "brand.json") or {}
    brand_name = brand.get("brand_name", norm_brand)

    theme = read_json(brand_dir / "references" / "intel" / "brand-theme.json")
    if not theme:
        theme = extract_brand_theme(norm_brand, style=style, workspace_root=root, save=True)
    elif style and theme.get("style") != style:
        theme = extract_brand_theme(norm_brand, style=style, workspace_root=root, save=False)

    mid_t = round(duration_sec * 0.5, 2)
    q1_t = round(duration_sec * 0.25, 2)
    q3_t = round(duration_sec * 0.78, 2)
    end_lock = round(max(1.0, duration_sec - 2.0), 2)

    default_beats = beats or [
        {
            "beat": 1,
            "act": "Act 1 (Hook)",
            "time_range": f"0.0s - {q1_t}s",
            "t_impact": 0.4,
            "spoken_words": f"Most buyers miss this about {brand.get('industry', 'quality')}.",
            "on_screen": _clean_onscreen_text(f"{brand_name}: STOP GUESSING"),
            "visual": "Kinetic slam headline in brand accent over dark grid + subtle film grain",
            "motion_vector": "Z push-in (1.0 -> 1.08) + MK.slam",
            "sfx_cue": "hit",
        },
        {
            "beat": 2,
            "act": "Act 1 (Conflict)",
            "time_range": f"{q1_t}s - {mid_t}s",
            "t_impact": q1_t,
            "spoken_words": "Hidden flaws and guesswork cost time and trust.",
            "on_screen": _clean_onscreen_text("NO GUESSWORK"),
            "visual": "Negative strike-through chip in neg color + kinetic serif lead captions",
            "motion_vector": "Staged reveal + MK.strike",
            "sfx_cue": "swipe",
        },
        {
            "beat": 3,
            "act": "Act 2 (Proof Turn)",
            "time_range": f"{mid_t}s - {q3_t}s",
            "t_impact": mid_t,
            "spoken_words": f"That is why {brand_name} shows verified proof upfront.",
            "on_screen": _clean_onscreen_text("VERIFIED PROOF"),
            "visual": "Cut-the-curve LEFT seam into glass proof card + checklist tick draw-on",
            "motion_vector": "Exit LEFT (-12%, power3.in) -> Entry LEFT (+10%, power4.out)",
            "sfx_cue": "whoosh",
        },
        {
            "beat": 4,
            "act": "Act 2 (Payoff & CTA)",
            "time_range": f"{q3_t}s - {duration_sec}s",
            "t_impact": end_lock,
            "spoken_words": f"Explore {brand_name} today with full confidence.",
            "on_screen": _clean_onscreen_text(f"{brand_name} | Explore Now"),
            "visual": "0.4s stillness before climax -> official brand logo lockup + shimmer CTA",
            "motion_vector": "Stillness hold -> CF.shimmer + clean end hold",
            "sfx_cue": "shimmer",
        },
    ]

    cues = [
        {"t": float(b.get("t_impact", 0.5)), "cue": str(b.get("sfx_cue", "pop")), "fx": _clean_onscreen_text(b.get("on_screen", ""))}
        for b in default_beats
    ]
    ledger = {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "film_current": "LEFT",
        "seams": [
            {
                "id": "act1-to-act2",
                "cut": mid_t,
                "type": "cut",
                "technique": "cut-the-curve-left",
                "exit": {"selector": "#act1", "axis": "x", "dir": -1, "dur": 0.34},
                "entry": {"selector": "#act2", "axis": "x", "dir": -1, "dur": 0.42, "travel": 10},
            }
        ],
    }
    ledger_check = validate_motion_ledger(ledger)

    strat_dir = camp_dir / "strategy"
    strat_dir.mkdir(parents=True, exist_ok=True)
    colors = theme.get("colors", {})
    fonts = theme.get("fonts", {})
    identity_line = ""
    try:
        bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
        phase_state = bible.get("phase_state", {})
        if not (phase_state.get("visual_approved") and phase_state.get("voice_approved")):
            raise GenerationOrderError(
                "Phase 1 Gate: Character visual identity and voice identity must both be approved before Phase 2/3 storyboard development."
            )
        char_ids = ", ".join(c["character_id"] for c in bible.get("characters", []))
        story_path = strat_dir / "storyline.json"
        scene_graph_path = strat_dir / "scene-graph.json"
        story_suffix = ""
        if story_path.exists():
            story_data = read_json(story_path)
            story_suffix += f" | StorylineArc=`{story_data.get('story_arc', '')[:48]}`"
        if scene_graph_path.exists():
            sg_data = read_json(scene_graph_path)
            story_suffix += f" | SceneGraphScenes=`{len(sg_data.get('scenes', []))}`"
        identity_line = (
            f"\n- **Character Identity Bible:** Locked=`{bible['locked']}` | Version=`{bible.get('version', 1)}` "
            f"| Hash=`{bible['identity_hash'][:12]}` | Characters=`{char_ids}`{story_suffix} ({MODEL_PRESERVATION_DISCLAIMER})"
        )
    except FileNotFoundError:
        pass

    md_rows = "\n".join(
        f"| {b['beat']} ({b['act']}) | {b['time_range']} | {b['spoken_words']} | `{_clean_onscreen_text(b['on_screen'])}` | {b['visual']} | {b['motion_vector']} | `{b['sfx_cue']}` @{b['t_impact']}s |"
        for b in default_beats
    )
    md_text = f"""# Campaign Storyboard - {_clean_onscreen_text(title)}

- **Brand:** {brand_name} (`{norm_brand}`)
- **Campaign:** `{campaign_id}`
- **Style:** `{theme.get('style')}` (`{theme.get('mood')}`)
- **Aspect / Duration:** `{aspect}` / `{duration_sec}s`
- **Palette:** BG `{colors.get('bg')}` | Text `{colors.get('text')}` | Accent `{colors.get('accent')}` | Caption `{colors.get('cap_color')}` | Neg `{colors.get('negative')}`
- **Fonts:** Serif `{fonts.get('serif')}` + Display `{fonts.get('display')}`
- **Seam Gate Ledger:** Valid={ledger_check['valid']} ({ledger_check['seam_count']} seam(s), current={ledger['film_current']}){identity_line}

| Beat | Time | Spoken Words | On-Screen Text | Visual Composition | Motion Vector | SFX Cue |
|---|---|---|---|---|---|---|
{md_rows}
"""

    rows_html = "\n".join(
        f"<tr><td><strong>#{b['beat']}</strong><br><small>{html_lib.escape(str(b['act']))}</small></td>"
        f"<td><code>{html_lib.escape(str(b['time_range']))}</code></td>"
        f"<td>{html_lib.escape(str(b['spoken_words']))}</td>"
        f"<td><span class='key-pill'>{html_lib.escape(_clean_onscreen_text(str(b['on_screen'])))}</span></td>"
        f"<td>{html_lib.escape(str(b['visual']))}</td>"
        f"<td><code>{html_lib.escape(str(b['motion_vector']))}</code></td>"
        f"<td><span class='cue-tag'>{html_lib.escape(str(b['sfx_cue']))} @{b['t_impact']}s</span></td></tr>"
        for b in default_beats
    )
    html_text = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{html_lib.escape(brand_name)} Storyboard - {html_lib.escape(title)}</title>
  <style>
    body {{ margin: 0; padding: 32px; background: {colors.get('bg', '#0b0d12')}; color: {colors.get('text', '#f5f2ea')}; font-family: system-ui, -apple-system, sans-serif; }}
    .wrap {{ max-width: 1180px; margin: 0 auto; }}
    .top {{ display: flex; justify-content: space-between; align-items: flex-end; gap: 20px; border-bottom: 1px solid rgba(255,255,255,.12); padding-bottom: 18px; margin-bottom: 24px; }}
    .swatches {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .sw {{ padding: 6px 12px; border-radius: 999px; font-size: 12px; border: 1px solid rgba(255,255,255,.18); }}
    table {{ width: 100%; border-collapse: collapse; background: rgba(255,255,255,.04); border-radius: 16px; overflow: hidden; }}
    th, td {{ padding: 14px 16px; text-align: left; border-bottom: 1px solid rgba(255,255,255,.08); vertical-align: top; font-size: 14px; }}
    th {{ background: rgba(255,255,255,.06); font-size: 12px; text-transform: uppercase; letter-spacing: .04em; }}
    .key-pill {{ display: inline-block; padding: 4px 10px; border-radius: 8px; background: {colors.get('accent', '#3ee0ff')}; color: #0b0d12; font-weight: 800; }}
    .cue-tag {{ display: inline-block; padding: 3px 8px; border-radius: 6px; background: rgba(255,255,255,.1); font-family: monospace; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div>
        <div style="opacity:.7;font-size:13px;">{html_lib.escape(brand_name)} · {html_lib.escape(campaign_id)} · {html_lib.escape(aspect)} ({duration_sec}s)</div>
        <h1 style="margin:6px 0 0;font-size:28px;">{html_lib.escape(_clean_onscreen_text(title))}</h1>
      </div>
      <div class="swatches">
        <span class="sw">BG {html_lib.escape(str(colors.get('bg')))}</span>
        <span class="sw" style="color:{colors.get('accent')}">Accent {html_lib.escape(str(colors.get('accent')))}</span>
        <span class="sw">Fonts: {html_lib.escape(str(fonts.get('serif')))} + {html_lib.escape(str(fonts.get('display')))}</span>
      </div>
    </div>
    <table>
      <thead><tr><th>Beat</th><th>Time</th><th>Words</th><th>On Screen</th><th>Visual</th><th>Motion Vector</th><th>SFX</th></tr></thead>
      <tbody>{rows_html}</tbody>
    </table>
  </div>
</body>
</html>
"""

    md_path = strat_dir / "STORYBOARD.md"
    html_path = strat_dir / "storyboard.html"
    write_text_atomic(md_path, md_text)
    write_text_atomic(html_path, html_text)
    cues_path = write_json_atomic(strat_dir / "cues.json", cues)
    ledger_path = write_json_atomic(strat_dir / "ledger.json", ledger)

    return {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "storyboard_md": str(md_path.resolve()),
        "storyboard_html": str(html_path.resolve()),
        "cues_json": str(cues_path.resolve()),
        "ledger_json": str(ledger_path.resolve()),
        "ledger_validation": ledger_check,
        "beat_count": len(default_beats),
        "cues": cues,
    }


def build_campaign_video_kit(
    brand_id: str,
    campaign_id: str,
    project_slug: str,
    *,
    aspect: str = "9:16",
    duration_sec: float = 30.0,
    style: str | None = None,
    bpm: float = 96.0,
    mood: str = "warm",
    voice_path: str | Path | None = None,
    headline: str = "",
    lead_words: list[str] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Create a strategy/storyboard and a Flow-only execution manifest; never render or synthesize media locally.

    Legacy parameters bpm, mood, voice_path and lead_words are accepted for CLI
    compatibility but are not used to synthesize or process creative assets.
    """
    clean_headline = _clean_onscreen_text(headline) if headline else _clean_onscreen_text(
        " ".join(w for w in project_slug.split() if w.lower() not in {"9x16", "16x9", "4x5", "1x1"})
    )
    storyboard = build_themed_storyboard(
        brand_id,
        campaign_id,
        clean_headline or project_slug,
        aspect=aspect,
        duration_sec=duration_sec,
        style=style,
        workspace_root=workspace_root,
    )

    root = resolve_workspace(workspace_root)
    camp_dir = resolve_campaign_dir(root, campaign_id, slugify(brand_id))
    requested_assets = [
        "canonical_character_product_style_environment_images",
        "scene_videos",
        "character_voice_and_dialogue",
        "original_music_and_soundtrack",
        "scene_ambience_foley_and_sound_effects",
        "motion_graphics_titles_and_captions",
        "colour_refinement_and_video_editing",
        "scene_assembly_and_audio_mix_master",
        "final_platform_exports",
    ]
    flow_plan = {
        "schema_version": "1.0",
        "brand_id": slugify(brand_id),
        "campaign_id": campaign_id,
        "project_slug": project_slug,
        "creative_provider": "google_flow",
        "creative_edit_location": "google_flow",
        "mode": "DISCOVER_FLOW_UI_CAPABILITIES",
        "status": "PENDING_FLOW_CAPABILITY_DISCOVERY",
        "capability_check": {
            "provider": "google_flow",
            "status": "PENDING_UI_EVIDENCE",
            "required": [
                "image_generation", "video_generation", "video_editing", "scene_builder",
                "voice_generation", "music_generation", "sound_design", "motion_graphics",
                "captioning", "audio_mix_master", "final_export"
            ],
            "observed_at": None,
            "evidence_ref": None
        },
        "tasks": [
            {
                "task_id": f"flow-{index:03d}",
                "asset": asset,
                "provider": "google_flow",
                "prompt_destination": {
                    "canonical_character_product_style_environment_images": "google-flow-image",
                    "scene_videos": "google-flow-video",
                    "character_voice_and_dialogue": "google-flow-voice",
                    "original_music_and_soundtrack": "google-flow-music",
                    "scene_ambience_foley_and_sound_effects": "google-flow-sfx",
                    "motion_graphics_titles_and_captions": "google-flow-motion-graphics",
                    "colour_refinement_and_video_editing": "google-flow-video-edit",
                    "scene_assembly_and_audio_mix_master": "google-flow-scene-edit",
                    "final_platform_exports": "google-flow-export",
                }[asset],
                "edit_location": "google_flow",
                "prompt_source": "GPT",
                "status": "BLOCKED_UNTIL_CAPABILITY_DISCOVERY",
                "prompt_gate_required": True
            }
            for index, asset in enumerate(requested_assets, start=1)
        ],
        "local_runtime_scope": [
            "planning", "prompt_hashing", "checkpointing", "media_inspection",
            "read_only_qa", "metadata_measurement", "archival", "learning"
        ],
        "prohibited_fallbacks": [
            "chatgpt_image_generation", "external_image_or_video_provider",
            "ffmpeg_render", "motionkit_render", "hyperframes_render",
            "local_audio_synthesis", "external_tts", "external_daw", "external_video_editor"
        ],
        "approved_flow_project_required": True,
        "generated_at": utc_now_iso()
    }
    plan_path = write_json_atomic(camp_dir / "strategy" / "flow-execution-plan.json", flow_plan)
    manifest = {
        "brand_id": slugify(brand_id),
        "campaign_id": campaign_id,
        "project_slug": project_slug,
        "generated_at": utc_now_iso(),
        "storyboard": storyboard,
        "flow_execution_plan": flow_plan,
        "flow_execution_plan_path": str(plan_path.resolve()),
        "local_media_generation_performed": False,
        "local_media_editing_performed": False,
        "status": "PENDING_FLOW_UI_CAPABILITY_DISCOVERY"
    }
    manifest_path = write_json_atomic(camp_dir / "strategy" / "campaign-studio-manifest.json", manifest)
    manifest["manifest_path"] = str(manifest_path.resolve())
    return manifest
