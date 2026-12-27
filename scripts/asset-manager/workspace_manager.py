"""Multi-brand, multi-campaign workspace manager with strict isolation, versioning, and context compression."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import (
    append_jsonl,
    file_lock,
    read_json,
    record_workspace_hint,
    resolve_brand_dir,
    resolve_campaign_dir,
    resolve_workspace,
    slugify,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)
from security.sanitizer import redact_secrets, resolve_safe_path
from validation.schema_validator import SCHEMAS_DIR, validate_against_schema


BRAND_SUBDIRS = [
    "identity",
    "logos",
    "typography",
    "colours",
    "products",
    "guidelines",
    "approved-assets",
    "history",
]

BRAND_REFERENCE_SUBDIRS = [
    "images",
    "videos",
    "audio",
    "competitors",
    "intel",
    "user-supplied/images",
    "user-supplied/videos",
    "user-supplied/audio",
    "user-supplied/competitors",
    "user-supplied/documents",
]

INTELLIGENCE_SUBDIRS = [
    "markets",
    "competitors",
    "keywords",
    "meta-ads",
    "customer-research",
    "seo-reports",
]

CAMPAIGN_SUBDIRS = [
    "brief",
    "references",
    "research",
    "strategy",
    "prompts",
    "generated-assets",
    "quality-reports",
    "final",
]

BLOG_SUBDIRS = [
    "references",
    "prompts",
    "generated",
]

VIDEO_CAMPAIGN_SUBDIRS = [
    "references",
    "scripts",
    "prompts",
    "exports",
]

AUDIO_CAMPAIGN_SUBDIRS = [
    "references",
    "scripts",
    "voiceovers",
    "bgm",
    "exports",
]

IMAGE_CAMPAIGN_SUBDIRS = [
    "references",
    "prompts",
    "generated",
    "approved",
]

KEYWORD_SUBDIRS = [
    "research",
    "clusters",
    "reports",
]

EDITED_VIDEOS_SUBDIRS = [
    "instagram-reels",
    "youtube-shorts",
    "youtube-16x9",
    "final",
]

VIDEO_EDITING_SUBDIRS = [
    "raw-stock",
    "real-assets",
    "motion-graphics",
    "references",
    "audio/voiceover",
    "audio/bgm",
    "audio/sfx",
    "captions",
    "projects",
    "exports/instagram-reels",
    "exports/youtube-shorts",
    "exports/youtube-16x9",
]

META_ADS_SUBDIRS = [
    "competitor-ads",
    "gemstone-ads",
    "jewellery-ads",
    "astrology-ads",
    "product-ads",
    "video-ads",
    "image-ads",
    "promotional-ads",
    "ad-copy",
    "landing-pages",
]

QUORA_SUBDIRS = [
    "discovered-questions",
    "question-analysis",
    "answer-drafts",
    "approved-answers",
    "published-answers",
]

TEMPLATE_SUBDIRS = [
    "creative-briefs",
    "seo-reports",
    "competitor-reports",
    "ad-copy",
    "video-prompts",
]

SYSTEM_SUBDIRS = ["agents", "workflows", "schemas", "logs", "dead-letters"]


def init_workspace(workspace_root: str | Path | None = None) -> Path:
    """Create the top-level workspace tree (brands/, templates/, system/)."""
    root = resolve_workspace(workspace_root)
    for sub in ["brands", "templates", "system"]:
        (root / sub).mkdir(parents=True, exist_ok=True)
    for sub in TEMPLATE_SUBDIRS:
        (root / "templates" / sub).mkdir(parents=True, exist_ok=True)
    for sub in SYSTEM_SUBDIRS:
        (root / "system" / sub).mkdir(parents=True, exist_ok=True)
    install_workspace_launchers(root)
    record_workspace_hint(root)
    return root


def install_workspace_launchers(workspace_root: Path) -> None:
    """Write cross-shell CLI launchers (agency.ps1, agency.cmd, open-dashboard.ps1) inside workspace root."""
    skill_scripts = SCRIPTS_DIR.resolve()
    agency_py = str((skill_scripts / "agency.py").resolve())
    server_py = str((skill_scripts / "dashboard" / "server.py").resolve())

    ps1 = (
        "$ErrorActionPreference = 'Stop'\n"
        "$ws = $PSScriptRoot\n"
        f"& python \"{agency_py}\" --workspace \"$ws\" @args\n"
    )
    cmd = (
        "@echo off\r\n"
        "setlocal\r\n"
        "set \"WS=%~dp0\"\r\n"
        "if \"%WS:~-1%\"==\"\\\" set \"WS=%WS:~0,-1%\"\r\n"
        f"python \"{agency_py}\" --workspace \"%WS%\" %*\r\n"
    )
    open_dash = (
        "$ws = $PSScriptRoot\n"
        "$c = New-Object System.Net.Sockets.TcpClient\n"
        "$up = $false\n"
        "try { $ar = $c.BeginConnect('127.0.0.1', 8765, $null, $null); if ($ar.AsyncWaitHandle.WaitOne(250, $false)) { $c.EndConnect($ar); $up = $true } } catch {} finally { $c.Dispose() }\n"
        "Start-Process 'http://127.0.0.1:8765/'\n"
        "if (-not $up) {\n"
        f"  & python \"{server_py}\" --workspace \"$ws\" --host 127.0.0.1 --port 8765\n"
        "}\n"
    )
    try:
        write_text_atomic(workspace_root / "agency.ps1", ps1)
        write_text_atomic(workspace_root / "agency.cmd", cmd)
        write_text_atomic(workspace_root / "open-dashboard.ps1", open_dash)
    except OSError:
        pass


def init_brand_tree(brand_dir: Path) -> list[str]:
    """Create all isolated subdirectories inside brands/<brand_id>/ and missing README guides."""
    for sub in BRAND_SUBDIRS:
        (brand_dir / sub).mkdir(parents=True, exist_ok=True)
    (brand_dir / "memory").mkdir(parents=True, exist_ok=True)
    for ref_sub in BRAND_REFERENCE_SUBDIRS:
        (brand_dir / "references" / ref_sub).mkdir(parents=True, exist_ok=True)
    for intel in INTELLIGENCE_SUBDIRS:
        (brand_dir / "intelligence" / intel).mkdir(parents=True, exist_ok=True)
    (brand_dir / "campaigns").mkdir(parents=True, exist_ok=True)
    for sub in META_ADS_SUBDIRS:
        (brand_dir / "meta-ads-library" / sub).mkdir(parents=True, exist_ok=True)
    for sub in QUORA_SUBDIRS:
        (brand_dir / "quora-marketing" / sub).mkdir(parents=True, exist_ok=True)
    for sub in BLOG_SUBDIRS:
        (brand_dir / "blogs" / sub).mkdir(parents=True, exist_ok=True)
    for sub in VIDEO_CAMPAIGN_SUBDIRS:
        (brand_dir / "video-campaign" / sub).mkdir(parents=True, exist_ok=True)
    for sub in AUDIO_CAMPAIGN_SUBDIRS:
        (brand_dir / "audio-campaign" / sub).mkdir(parents=True, exist_ok=True)
    for sub in IMAGE_CAMPAIGN_SUBDIRS:
        (brand_dir / "image-campaign" / sub).mkdir(parents=True, exist_ok=True)
    for sub in KEYWORD_SUBDIRS:
        (brand_dir / "keywords" / sub).mkdir(parents=True, exist_ok=True)
    for sub in EDITED_VIDEOS_SUBDIRS:
        (brand_dir / "edited-videos" / sub).mkdir(parents=True, exist_ok=True)
    for sub in VIDEO_EDITING_SUBDIRS:
        (brand_dir / "video-editing" / sub).mkdir(parents=True, exist_ok=True)
    db_path = brand_dir / "meta-ads-library" / "ad-intelligence-db.json"
    if not db_path.exists():
        write_json_atomic(db_path, {"updated_at": utc_now_iso(), "ads": []})
    mem_path = brand_dir / "memory" / "brand-memory.json"
    if not mem_path.exists():
        write_json_atomic(mem_path, _default_brand_memory(brand_dir.name))
    return _write_reference_readmes(brand_dir)


def _default_brand_memory(brand_id: str) -> dict[str, Any]:
    """Return initial versioned, structured brand memory preserving backward-compatible keys."""
    now = utc_now_iso()
    return {
        "brand_id": brand_id,
        "version": 1,
        "isolation_scope": f"brand:{brand_id}",
        "brand_identity": {},
        "positioning_notes": [],
        "products_services": [],
        "audience_segments": [],
        "tone_of_voice": [],
        "approved_claims": [],
        "prohibited_claims": [],
        "visual_identity": {},
        "approved_assets": [],
        "reference_materials": [],
        "competitor_intelligence": [],
        "campaign_history": [],
        "rejected_concepts": [],
        "performance_learnings": [],
        "key_learnings": [],
        "user_preferences": {},
        "temporary_context": {},
        "pending_proposals": [],
        "conflicts": [],
        "provenance": [],
        "workflow_history": [],
        "updated_at": now,
    }


def _upgrade_brand_memory(mem: dict[str, Any], brand_id: str) -> dict[str, Any]:
    """Non-destructively upgrade legacy brand-memory.json in memory without losing existing fields."""
    base = _default_brand_memory(brand_id)
    for k, v in base.items():
        if k not in mem:
            mem[k] = v
    if not mem.get("version"):
        mem["version"] = 1
    return mem


def _write_reference_readmes(brand_dir: Path) -> list[str]:
    """Create non-destructive README.md drop-guides inside brand reference folders if missing."""
    brand_id = brand_dir.name
    created: list[str] = []
    guides = {
        brand_dir / "references" / "README.md": (
            f"# Brand Media & Competitor References (`{brand_id}`)\n\n"
            "Drop your reference files directly into the matching subfolder:\n\n"
            "- `images/` — Visual moodboards, product photos, UI screenshots (`.png`, `.jpg`, `.jpeg`, `.img`)\n"
            "- `videos/` — Reference Reels/Shorts, pacing & transition examples (`.mp4`, `.mov`)\n"
            "- `audio/` — Voiceover tone samples, BGM mood tracks, sonic cues (`.mp3`, `.wav`, `.m4a`)\n"
            "- `competitors/` — Competitor ad screenshots & landing page captures (`.png`, `.jpg`, `.jpeg`, `.img`)\n"
        ),
        brand_dir / "references" / "competitors" / "README.md": (
            f"# Competitor Visual References (`{brand_id}`)\n\n"
            "Save competitor ad screenshots and landing-page visual captures here as `.png`, `.jpg`, `.jpeg`, or `.img`.\n"
        ),
        brand_dir / "blogs" / "references" / "README.md": (
            f"# Blog References (`{brand_id}`)\n\n"
            "Drop newspaper articles, editorial benchmarks, and Quora FAQ digests here (`.md`, `.txt`, `.pdf`).\n"
        ),
        brand_dir / "video-editing" / "README.md": (
            f"# Precision Video Editing (`{brand_id}`)\n\n"
            "- `raw-stock/` — Real stock footage & UI screen recordings\n"
            "- `real-assets/` — Real product photos, screenshots, logos\n"
            "- `motion-graphics/` — Custom generated transparent PNG icons & overlays\n"
            "- `references/` — Video editing style, pacing, transition & caption references\n"
            "- `audio/voiceover/`, `audio/bgm/`, `audio/sfx/` — Voice, BGM, and SFX stems\n"
            "- `captions/` — Time-coded `.srt` & safe-zone `.ass` subtitles\n"
            "- `projects/` — Edit plans & FFmpeg render scripts\n"
            "- `exports/` — Ready-to-post `instagram-reels/`, `youtube-shorts/`, `youtube-16x9/`\n"
        ),
        brand_dir / "video-campaign" / "README.md": (
            f"# Video Campaign (`{brand_id}`)\n\n"
            "Dedicated storage for video campaign briefs, scripts, Google Flow prompts, and rendered video ads.\n"
        ),
        brand_dir / "audio-campaign" / "README.md": (
            f"# Audio Campaign (`{brand_id}`)\n\n"
            "Dedicated storage for audio campaign scripts, voiceovers, BGM mixes, and sonic ad exports.\n"
        ),
        brand_dir / "image-campaign" / "README.md": (
            f"# Image Campaign (`{brand_id}`)\n\n"
            "Dedicated storage for image ad prompts, generated visuals, and approved campaign statics.\n"
        ),
        brand_dir / "keywords" / "README.md": (
            f"# Keywords Workspace (`{brand_id}`)\n\n"
            "Dedicated keyword research & SEO cluster space (synced with `intelligence/keywords/`).\n"
        ),
        brand_dir / "edited-videos" / "README.md": (
            f"# Edited Videos (`{brand_id}`)\n\n"
            "Final precision-edited Reels, YouTube Shorts, and 16:9 exports ready for publishing.\n"
        ),
        brand_dir / "references" / "user-supplied" / "README.md": (
            f"# User-Supplied References (`{brand_id}`)\n\n"
            "Use this folder when running in **My References Mode** (`reference_mode: user_references`).\n"
            "Drop your own reference files from your end into:\n\n"
            "- `images/` — Visual style, product & ad layout references\n"
            "- `videos/` — Reference videos, hooks & pacing samples\n"
            "- `audio/` — Voiceover samples, BGM tracks & SFX\n"
            "- `competitors/` — Competitor screenshots & tearsheets\n"
            "- `documents/` — Briefs, scripts, PDFs, newspaper clippings & notes\n"
        ),
    }
    for path, content in guides.items():
        if not path.exists():
            write_text_atomic(path, content)
            created.append(str(path))
    return created


def ensure_brand_references(
    brand_id: str | None = None,
    *,
    all_brands: bool = False,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Idempotently auto-create all brand reference folders and README guides (/auto-make-references)."""
    root = resolve_workspace(workspace_root)
    targets: list[Path] = []
    if all_brands:
        brands_dir = root / "brands"
        if brands_dir.exists():
            targets = [p for p in sorted(brands_dir.iterdir()) if p.is_dir() and not p.name.startswith("_")]
    elif brand_id:
        b_dir = resolve_brand_dir(root, brand_id)
        if not (b_dir / "brand.json").exists():
            raise FileNotFoundError(f"Brand '{slugify(brand_id)}' not found at {b_dir}")
        targets = [b_dir]
    else:
        raise ValueError("Provide brand_id or set all_brands=True.")

    updated_brands: list[dict[str, Any]] = []
    for b_dir in targets:
        created_readmes = init_brand_tree(b_dir)
        updated_brands.append(
            {
                "brand_id": b_dir.name,
                "references_root": str(b_dir / "references"),
                "blogs_references": str(b_dir / "blogs" / "references"),
                "video_editing_references": str(b_dir / "video-editing" / "references"),
                "created_readmes": created_readmes,
            }
        )
    return {"workspace": str(root), "brands_processed": updated_brands}


def list_brands(workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Discover all saved brands, their reference asset paths/counts, and available slash commands (/brands)."""
    candidate_roots: list[Path] = [resolve_workspace(workspace_root)]
    if not workspace_root:
        desktop_ws = Path.home().resolve() / "Desktop" / "marketing-workspace"
        if desktop_ws not in candidate_roots:
            candidate_roots.append(desktop_ws)

    seen_ids: set[str] = set()
    brands_out: list[dict[str, Any]] = []
    active_ws = str(candidate_roots[0])

    for ws_root in candidate_roots:
        try:
            brands_dir = ws_root / "brands"
            if not brands_dir.exists():
                continue
            for b_dir in sorted(brands_dir.iterdir()):
                if not b_dir.is_dir() or b_dir.name.startswith("_"):
                    continue
                b_json = read_json(b_dir / "brand.json")
                if not b_json or b_json["brand_id"] in seen_ids:
                    continue
                seen_ids.add(b_json["brand_id"])
                active_ws = str(ws_root)

                def _count_files(p: Path) -> int:
                    if not p.exists():
                        return 0
                    return sum(1 for f in p.iterdir() if f.is_file() and f.name.lower() != "readme.md")

                camp_dir = b_dir / "campaigns"
                campaigns = [
                    c.name for c in sorted(camp_dir.iterdir()) if c.is_dir() and (c / "campaign.json").exists()
                ] if camp_dir.exists() else []

                brands_out.append(
                    {
                        "brand_id": b_json["brand_id"],
                        "brand_name": b_json["brand_name"],
                        "industry": b_json.get("industry", ""),
                        "website_url": b_json.get("website_url", ""),
                        "workspace_root": str(ws_root),
                        "brand_path": str(b_dir),
                        "references": {
                            "images": {"path": str(b_dir / "references" / "images"), "count": _count_files(b_dir / "references" / "images")},
                            "videos": {"path": str(b_dir / "references" / "videos"), "count": _count_files(b_dir / "references" / "videos")},
                            "audio": {"path": str(b_dir / "references" / "audio"), "count": _count_files(b_dir / "references" / "audio")},
                            "competitors": {"path": str(b_dir / "references" / "competitors"), "count": _count_files(b_dir / "references" / "competitors")},
                            "blogs": {"path": str(b_dir / "blogs" / "references"), "count": _count_files(b_dir / "blogs" / "references")},
                            "video_editing": {"path": str(b_dir / "video-editing" / "references"), "count": _count_files(b_dir / "video-editing" / "references")},
                        },
                        "campaigns": campaigns,
                    }
                )
        except OSError:
            continue

    return {
        "workspace": active_ws,
        "active_brand_id": (get_active_brand(workspace_root=active_ws) or {}).get("brand_id"),
        "brand_count": len(brands_out),
        "brands": brands_out,
        "commands": ["/new-brand", "/campaign", "/blog", "/real-video-edit", "/keyword", "/quora-answer", "/auto-make-references"],
    }


def select_brand(brand_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Persistently select the active brand in system/active-brand.json for cross-harness continuity."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand_data = read_json(brand_dir / "brand.json")
    if not brand_data:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found at {brand_dir}")
    init_brand_tree(brand_dir)
    state = {
        "brand_id": norm_brand,
        "brand_name": brand_data["brand_name"],
        "industry": brand_data.get("industry", ""),
        "selected_at": utc_now_iso(),
    }
    write_json_atomic(root / "system" / "active-brand.json", state)
    record_workspace_hint(root)
    return state


def get_active_brand(workspace_root: str | Path | None = None) -> dict[str, Any] | None:
    """Return the persisted active brand if set and valid on disk."""
    root = resolve_workspace(workspace_root)
    state = read_json(root / "system" / "active-brand.json")
    if not state or not state.get("brand_id"):
        return None
    brand_file = resolve_brand_dir(root, state["brand_id"]) / "brand.json"
    if not brand_file.exists():
        return None
    return state


CRITICAL_MEMORY_FIELDS = {"approved_claims", "prohibited_claims", "brand_identity"}


def _save_memory_snapshot(brand_dir: Path, mem: dict[str, Any]) -> None:
    """Persist previous version snapshot into history/ before incrementing version."""
    prev_ver = int(mem.get("version") or 1)
    hist_dir = brand_dir / "history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    write_json_atomic(hist_dir / f"memory-v{prev_ver}.json", mem)
    mem["version"] = prev_ver + 1


def _append_unique_str(bucket: list[str], value: str) -> bool:
    clean = redact_secrets(value.strip())
    if clean and clean not in bucket:
        bucket.append(clean)
        return True
    return False


def update_brand_memory(
    brand_id: str,
    *,
    positioning_note: str | None = None,
    audience_segment: str | None = None,
    learning: str | None = None,
    workflow_event: dict[str, Any] | None = None,
    approved_claim: str | None = None,
    prohibited_claim: str | None = None,
    rejected_concept: dict[str, Any] | None = None,
    performance_learning: dict[str, Any] | None = None,
    brand_identity_patch: dict[str, Any] | None = None,
    user_preference: dict[str, Any] | None = None,
    temporary_context_patch: dict[str, Any] | None = None,
    product_or_service: str | None = None,
    tone_note: str | None = None,
    competitor_note: str | None = None,
    source: str = "system",
    confidence: str = "MEDIUM",
    approve_critical_change: bool = False,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Append deduplicated, versioned, provenance-tracked insights to brands/<brand_id>/memory/brand-memory.json."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    if not (brand_dir / "brand.json").exists():
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")
    init_brand_tree(brand_dir)
    mem_path = brand_dir / "memory" / "brand-memory.json"

    with file_lock(mem_path):
        mem = _upgrade_brand_memory(read_json(mem_path, default={}) or {}, norm_brand)
        now = utc_now_iso()
        changed_critical = False
        changed_any = False

        # Snapshot prior version if any structural content exists
        if any([positioning_note, audience_segment, learning, approved_claim, prohibited_claim, rejected_concept, performance_learning, brand_identity_patch]):
            _save_memory_snapshot(brand_dir, mem)

        def _log_prov(field: str, val: Any, approved_flag: bool = True) -> None:
            mem.setdefault("provenance", []).append({
                "field": field,
                "value_summary": redact_secrets(str(val))[:240],
                "source": redact_secrets(source),
                "confidence": confidence,
                "added_at": now,
                "approved": approved_flag,
            })
            mem["provenance"] = mem["provenance"][-200:]

        if positioning_note and _append_unique_str(mem["positioning_notes"], positioning_note):
            _log_prov("positioning_notes", positioning_note)
            changed_any = True
        if audience_segment and _append_unique_str(mem["audience_segments"], audience_segment):
            _log_prov("audience_segments", audience_segment)
            changed_any = True
        if learning and _append_unique_str(mem["key_learnings"], learning):
            _log_prov("key_learnings", learning)
            changed_any = True
        if product_or_service and _append_unique_str(mem["products_services"], product_or_service):
            _log_prov("products_services", product_or_service)
            changed_any = True
        if tone_note and _append_unique_str(mem["tone_of_voice"], tone_note):
            _log_prov("tone_of_voice", tone_note)
            changed_any = True
        if competitor_note and _append_unique_str(mem["competitor_intelligence"], competitor_note):
            _log_prov("competitor_intelligence", competitor_note)
            changed_any = True

        # Critical memory mutations require explicit approval or enter pending_proposals
        if approved_claim:
            clean_c = redact_secrets(approved_claim.strip())
            if clean_c in mem["prohibited_claims"]:
                mem.setdefault("conflicts", []).append({
                    "field": "approved_claims",
                    "incoming": clean_c,
                    "conflicts_with": "prohibited_claims",
                    "resolution": "blocked_by_prohibited_claims" if not approve_critical_change else "pending_override",
                    "detected_at": now,
                })
            if approve_critical_change:
                if clean_c in mem["prohibited_claims"]:
                    mem["prohibited_claims"] = [x for x in mem["prohibited_claims"] if x != clean_c]
                if _append_unique_str(mem["approved_claims"], clean_c):
                    _log_prov("approved_claims", clean_c, True)
                changed_critical = True
            else:
                mem.setdefault("pending_proposals", []).append({
                    "proposal_id": f"prop-{len(mem.get('pending_proposals', [])) + 1}",
                    "field": "approved_claims",
                    "value": clean_c,
                    "source": redact_secrets(source),
                    "status": "PENDING_APPROVAL",
                    "proposed_at": now,
                })

        if prohibited_claim:
            clean_p = redact_secrets(prohibited_claim.strip())
            if clean_p in mem["approved_claims"]:
                mem.setdefault("conflicts", []).append({
                    "field": "prohibited_claims",
                    "incoming": clean_p,
                    "conflicts_with": "approved_claims",
                    "resolution": "requires_explicit_approval" if not approve_critical_change else "moved_to_prohibited",
                    "detected_at": now,
                })
            if approve_critical_change:
                if clean_p in mem["approved_claims"]:
                    mem["approved_claims"] = [x for x in mem["approved_claims"] if x != clean_p]
                if _append_unique_str(mem["prohibited_claims"], clean_p):
                    _log_prov("prohibited_claims", clean_p, True)
                changed_critical = True
            else:
                mem.setdefault("pending_proposals", []).append({
                    "proposal_id": f"prop-{len(mem.get('pending_proposals', [])) + 1}",
                    "field": "prohibited_claims",
                    "value": clean_p,
                    "source": redact_secrets(source),
                    "status": "PENDING_APPROVAL",
                    "proposed_at": now,
                })

        if brand_identity_patch:
            if approve_critical_change:
                for k, v in brand_identity_patch.items():
                    old_val = mem["brand_identity"].get(k)
                    if old_val is not None and old_val != v:
                        mem.setdefault("conflicts", []).append({
                            "field": f"brand_identity.{k}",
                            "previous": old_val,
                            "incoming": v,
                            "resolution": "explicit_approved_overwrite",
                            "detected_at": now,
                        })
                    mem["brand_identity"][k] = redact_secrets(v) if isinstance(v, str) else v
                _log_prov("brand_identity", brand_identity_patch, True)
                changed_critical = True
            else:
                mem.setdefault("pending_proposals", []).append({
                    "proposal_id": f"prop-{len(mem.get('pending_proposals', [])) + 1}",
                    "field": "brand_identity",
                    "value": brand_identity_patch,
                    "source": redact_secrets(source),
                    "status": "PENDING_APPROVAL",
                    "proposed_at": now,
                })

        if rejected_concept:
            entry = {
                "recorded_at": now,
                "concept": redact_secrets(str(rejected_concept.get("concept", ""))),
                "reason": redact_secrets(str(rejected_concept.get("reason", ""))),
                "campaign_id": str(rejected_concept.get("campaign_id", "")),
            }
            mem.setdefault("rejected_concepts", []).append(entry)
            _log_prov("rejected_concepts", entry["concept"])
            changed_any = True

        if performance_learning:
            if not performance_learning.get("validated"):
                raise ValueError("Performance learnings may only be stored after validation (validated=True).")
            entry = {"recorded_at": now, **performance_learning}
            mem.setdefault("performance_learnings", []).append(entry)
            if performance_learning.get("summary"):
                _append_unique_str(mem["key_learnings"], str(performance_learning["summary"]))
            _log_prov("performance_learnings", performance_learning.get("summary", "validated_learning"))
            changed_any = True

        if user_preference:
            mem.setdefault("user_preferences", {}).update(user_preference)
            changed_any = True

        if temporary_context_patch:
            mem.setdefault("temporary_context", {}).update(temporary_context_patch)
            changed_any = True

        if workflow_event:
            entry = {"timestamp": now, **workflow_event}
            mem.setdefault("workflow_history", []).append(entry)
            changed_any = True

        if changed_critical or changed_any or workflow_event:
            mem["updated_at"] = now
        else:
            mem["updated_at"] = now
        write_json_atomic(mem_path, mem)

        md_lines = [
            f"# Persistent Brand Memory — {norm_brand} (v{mem.get('version', 1)})",
            f"Isolation Scope: `brand:{norm_brand}` | Updated: {mem['updated_at']}",
            "",
            "## Positioning Notes",
            *([f"- {x}" for x in mem["positioning_notes"]] or ["- _None recorded yet_"]),
            "",
            "## Audience Segments",
            *([f"- {x}" for x in mem["audience_segments"]] or ["- _None recorded yet_"]),
            "",
            "## Approved Claims",
            *([f"- {x}" for x in mem.get("approved_claims", [])] or ["- _None approved yet_"]),
            "",
            "## Prohibited Claims",
            *([f"- {x}" for x in mem.get("prohibited_claims", [])] or ["- _None recorded yet_"]),
            "",
            "## Key Learnings",
            *([f"- {x}" for x in mem["key_learnings"]] or ["- _None recorded yet_"]),
            "",
            "## Rejected Concepts (Do Not Repeat)",
            *([f"- {r.get('concept')} — {r.get('reason')}" for r in mem.get("rejected_concepts", [])[-10:]] or ["- _None recorded_"]),
            "",
            "## Workflow History",
            *([f"- `{w.get('timestamp')}` **{w.get('workflow')}**: {w.get('summary', '')}" for w in mem["workflow_history"][-20:]] or ["- _None yet_"]),
        ]
        write_text_atomic(brand_dir / "memory" / "brand-memory.md", "\n".join(md_lines) + "\n")
    return mem


def approve_memory_proposal(
    brand_id: str,
    proposal_id: str,
    *,
    decision: str = "APPROVED",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Approve or reject a pending critical brand-memory change proposal."""
    if decision not in {"APPROVED", "REJECTED"}:
        raise ValueError("decision must be APPROVED or REJECTED")
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    mem_path = brand_dir / "memory" / "brand-memory.json"
    with file_lock(mem_path):
        mem = _upgrade_brand_memory(read_json(mem_path, default={}) or {}, norm_brand)
        proposals = mem.get("pending_proposals", [])
        target = next((p for p in proposals if p.get("proposal_id") == proposal_id), None)
        if not target:
            raise KeyError(f"Proposal '{proposal_id}' not found for brand '{norm_brand}'")
        target["status"] = decision
        target["resolved_at"] = utc_now_iso()
        write_json_atomic(mem_path, mem)

    if decision == "APPROVED":
        field = target.get("field")
        val = target.get("value")
        if field == "approved_claims":
            return update_brand_memory(norm_brand, approved_claim=str(val), source=target.get("source", "proposal"), approve_critical_change=True, workspace_root=root)
        if field == "prohibited_claims":
            return update_brand_memory(norm_brand, prohibited_claim=str(val), source=target.get("source", "proposal"), approve_critical_change=True, workspace_root=root)
        if field == "brand_identity" and isinstance(val, dict):
            return update_brand_memory(norm_brand, brand_identity_patch=val, source=target.get("source", "proposal"), approve_critical_change=True, workspace_root=root)
    return mem


def query_brand_memory(
    brand_id: str,
    query: str = "",
    *,
    fields: list[str] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Selective, brand-isolated retrieval from structured brand memory."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    mem_path = resolve_brand_dir(root, norm_brand) / "memory" / "brand-memory.json"
    mem = _upgrade_brand_memory(read_json(mem_path, default={}) or {}, norm_brand)
    terms = [t.lower() for t in query.split() if t.strip()]
    selected_fields = fields or [
        "brand_identity",
        "positioning_notes",
        "products_services",
        "audience_segments",
        "tone_of_voice",
        "approved_claims",
        "prohibited_claims",
        "rejected_concepts",
        "performance_learnings",
        "key_learnings",
        "temporary_context",
    ]
    out: dict[str, Any] = {"brand_id": norm_brand, "version": mem.get("version", 1), "isolation_scope": f"brand:{norm_brand}", "results": {}}
    for f in selected_fields:
        val = mem.get(f)
        if not terms:
            out["results"][f] = val
        elif isinstance(val, list):
            out["results"][f] = [item for item in val if any(t in json.dumps(item, ensure_ascii=False).lower() for t in terms)]
        elif isinstance(val, dict):
            out["results"][f] = {k: v for k, v in val.items() if any(t in f"{k} {v}".lower() for t in terms)}
    return out


def clear_temporary_context(brand_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Clear temporary project context from brand memory without touching durable memory."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    mem_path = resolve_brand_dir(root, norm_brand) / "memory" / "brand-memory.json"
    with file_lock(mem_path):
        mem = _upgrade_brand_memory(read_json(mem_path, default={}) or {}, norm_brand)
        mem["temporary_context"] = {}
        mem["updated_at"] = utc_now_iso()
        write_json_atomic(mem_path, mem)
    return mem


def _validate_or_raise(schema_name: str, payload: dict[str, Any]) -> None:
    schema = read_json(SCHEMAS_DIR / schema_name)
    if not schema:
        raise FileNotFoundError(f"Schema missing: {schema_name}")
    errors = validate_against_schema(payload, schema)
    if errors:
        raise ValueError("Schema validation failed: " + "; ".join(errors))


def create_brand(
    brand_name: str,
    industry: str,
    *,
    workspace_root: str | Path | None = None,
    sub_niche: str = "",
    website_url: str = "",
    value_proposition: str = "",
    tone_of_voice: list[str] | None = None,
    colours_primary: list[str] | None = None,
    typography_headings: str = "",
    typography_body: str = "",
    reference_mode: str | None = None,
) -> dict[str, Any]:
    """Initialize or update an isolated brand profile directory with version snapshots."""
    root = init_workspace(workspace_root)
    brand_id = slugify(brand_name)
    brand_dir = resolve_brand_dir(root, brand_id)
    init_brand_tree(brand_dir)

    now = utc_now_iso()
    brand_file = brand_dir / "brand.json"
    with file_lock(brand_file):
        existing = read_json(brand_file) or {}
        if existing:
            prev_ver = int(existing.get("version", 1))
            write_json_atomic(brand_dir / "history" / f"brand-v{prev_ver}.json", existing)
            next_ver = prev_ver + 1
        else:
            next_ver = 1

        chosen_mode = reference_mode or existing.get("reference_mode") or "auto"
        if chosen_mode not in {"auto", "user_references"}:
            raise ValueError("reference_mode must be 'auto' or 'user_references'")

        brand_data: dict[str, Any] = {
            "brand_id": brand_id,
            "version": next_ver,
            "brand_name": brand_name,
            "industry": industry,
            "sub_niche": sub_niche or existing.get("sub_niche", ""),
            "website_url": website_url or existing.get("website_url", ""),
            "reference_mode": chosen_mode,
            "isolation_scope": f"brand:{brand_id}",
            "identity": {
                "mission": existing.get("identity", {}).get("mission", ""),
                "value_proposition": value_proposition or existing.get("identity", {}).get("value_proposition", ""),
                "differentiators": existing.get("identity", {}).get("differentiators", []),
                "tone_of_voice": tone_of_voice or existing.get("identity", {}).get("tone_of_voice", []),
                "target_regions": existing.get("identity", {}).get("target_regions", []),
            },
            "colours": {
                "primary": colours_primary or existing.get("colours", {}).get("primary", []),
                "secondary": existing.get("colours", {}).get("secondary", []),
                "accent": existing.get("colours", {}).get("accent", []),
            },
            "typography": {
                "headings": typography_headings or existing.get("typography", {}).get("headings", ""),
                "body": typography_body or existing.get("typography", {}).get("body", ""),
            },
            "logos": existing.get("logos", []),
            "products": existing.get("products", []),
            "guidelines": existing.get("guidelines", []),
            "approved_assets": existing.get("approved_assets", []),
            "references": existing.get("references", {"images": [], "videos": [], "audio": [], "competitors": [], "blogs": []}),
            "research_dates": existing.get("research_dates", {}),
            "created_at": existing.get("created_at", now),
            "updated_at": now,
        }
        _validate_or_raise("brand.schema.json", brand_data)
        write_json_atomic(brand_file, brand_data)
    select_brand(brand_id, workspace_root=root)
    append_jsonl(
        root / "system" / "logs" / "workspace.jsonl",
        {"timestamp": now, "event": "brand_upserted", "brand_id": brand_id, "version": next_ver},
    )
    return brand_data


def add_brand_asset(
    brand_id: str,
    asset_type: str,
    source_path: str | Path,
    *,
    workspace_root: str | Path | None = None,
    product_name: str | None = None,
    product_category: str = "general",
) -> Path:
    """Copy a logo, product image, guideline, or approved asset safely inside the brand folder."""
    valid_types = {
        "logo": ("logos", "logos"),
        "product": ("products", "products"),
        "guideline": ("guidelines", "guidelines"),
        "approved": ("approved-assets", "approved_assets"),
        "ref-image": ("references/images", "images"),
        "ref-video": ("references/videos", "videos"),
        "ref-audio": ("references/audio", "audio"),
        "ref-competitor": ("references/competitors", "competitors"),
        "ref-blog": ("blogs/references", "blogs"),
        "video-stock": ("video-editing/raw-stock", "video_stock"),
        "video-real-asset": ("video-editing/real-assets", "video_real_assets"),
        "video-motion-gfx": ("video-editing/motion-graphics", "video_motion_graphics"),
        "video-ref": ("video-editing/references", "video_references"),
        "video-voiceover": ("video-editing/audio/voiceover", "video_voiceover"),
        "video-bgm": ("video-editing/audio/bgm", "video_bgm"),
        "video-sfx": ("video-editing/audio/sfx", "video_sfx"),
        "video-caption": ("video-editing/captions", "video_captions"),
        "video-campaign": ("video-campaign/exports", "videos"),
        "audio-campaign": ("audio-campaign/exports", "audio"),
        "image-campaign": ("image-campaign/approved", "images"),
        "edited-video": ("edited-videos/final", "videos"),
    }
    if asset_type not in valid_types:
        raise ValueError(f"Unsupported asset_type {asset_type!r}; choose from {sorted(valid_types)}")

    root = resolve_workspace(workspace_root)
    brand_dir = resolve_brand_dir(root, brand_id)
    brand_file = brand_dir / "brand.json"
    src = Path(source_path).expanduser().resolve()
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"Asset file not found: {src}")

    folder_name, field_name = valid_types[asset_type]
    dest_dir = brand_dir / folder_name
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_filename = Path(src.name).name
    dest = resolve_safe_path(dest_dir, safe_filename)

    with file_lock(brand_file):
        brand_data = read_json(brand_file)
        if not brand_data:
            raise FileNotFoundError(f"Brand '{brand_id}' does not exist at {brand_file}")
        if src != dest.resolve():
            shutil.copy2(src, dest)
        rel_ref = str(dest.relative_to(brand_dir)).replace("\\", "/")

        if asset_type == "product":
            products = brand_data.setdefault("products", [])
            p_name = product_name or src.stem
            match = next((p for p in products if p.get("name") == p_name), None)
            if match is None:
                products.append(
                    {
                        "product_id": slugify(p_name),
                        "name": p_name,
                        "category": product_category,
                        "image_paths": [rel_ref],
                    }
                )
            else:
                imgs = match.setdefault("image_paths", [])
                if rel_ref not in imgs:
                    imgs.append(rel_ref)
        elif asset_type.startswith("ref-") or asset_type.startswith("video-"):
            refs = brand_data.setdefault("references", {"images": [], "videos": [], "audio": [], "competitors": [], "blogs": []})
            bucket = refs.setdefault(field_name, [])
            if rel_ref not in bucket:
                bucket.append(rel_ref)
        else:
            items = brand_data.setdefault(field_name, [])
            if rel_ref not in items:
                items.append(rel_ref)

        brand_data["updated_at"] = utc_now_iso()
        _validate_or_raise("brand.schema.json", brand_data)
        write_json_atomic(brand_file, brand_data)
    return dest


def create_campaign(
    brand_id: str,
    campaign_name: str,
    objective: str,
    workflow_type: str,
    *,
    workspace_root: str | Path | None = None,
    prompt: str = "",
    target_audience: str = "",
    channels: list[str] | None = None,
) -> dict[str, Any]:
    """Create an isolated campaign directory linked strictly to a single brand_id."""
    root = init_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand_data = read_json(brand_dir / "brand.json")
    if not brand_data:
        raise FileNotFoundError(f"Cannot create campaign: brand '{norm_brand}' not found.")

    campaign_id = f"{norm_brand}-{slugify(campaign_name)}"
    camp_dir = brand_dir / "campaigns" / campaign_id
    for sub in CAMPAIGN_SUBDIRS:
        (camp_dir / sub).mkdir(parents=True, exist_ok=True)

    now = utc_now_iso()
    campaign_data: dict[str, Any] = {
        "campaign_id": campaign_id,
        "brand_id": norm_brand,
        "name": campaign_name,
        "objective": objective,
        "workflow_type": workflow_type,
        "status": "INITIALIZED",
        "target_audience": target_audience,
        "channels": channels or [],
        "inputs": {
            "prompt": redact_secrets(prompt),
            "reference_images": [],
            "reference_videos": [],
            "brand_assets": [],
            "competitor_urls": [],
            "documents": [],
        },
        "approvals": [],
        "checkpoint": {
            "last_completed_phase": "INITIALIZED",
            "last_task_id": "",
            "updated_at": now,
        },
        "created_at": now,
        "updated_at": now,
    }
    _validate_or_raise("campaign.schema.json", campaign_data)
    write_json_atomic(camp_dir / "campaign.json", campaign_data)
    if prompt:
        write_text_atomic(
            camp_dir / "brief" / "user-prompt.md",
            f"# Campaign Brief\n\n{redact_secrets(prompt)}\n",
        )
    return campaign_data


def get_brand_context(brand_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Load strictly isolated context for one brand without touching other brands."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand_data = read_json(brand_dir / "brand.json")
    if not brand_data:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    campaigns = []
    camp_root = brand_dir / "campaigns"
    if camp_root.exists():
        for c_file in camp_root.glob("*/campaign.json"):
            c_data = read_json(c_file)
            if c_data and c_data.get("brand_id") == norm_brand:
                campaigns.append(
                    {
                        "campaign_id": c_data["campaign_id"],
                        "brand_id": c_data["brand_id"],
                        "name": c_data["name"],
                        "status": c_data["status"],
                        "workflow_type": c_data["workflow_type"],
                    }
                )

    intel_counts = {}
    for sub in INTELLIGENCE_SUBDIRS:
        sub_dir = brand_dir / "intelligence" / sub
        intel_counts[sub] = len(list(sub_dir.glob("*"))) if sub_dir.exists() else 0

    return {
        "brand": brand_data,
        "campaigns": campaigns,
        "intelligence_artifact_counts": intel_counts,
    }


def retrieve_brand_history(
    brand_id: str,
    query: str = "",
    *,
    limit: int = 10,
    workspace_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Retrieve historical campaigns and feedback strictly scoped to one brand_id."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    terms = [t.lower() for t in query.split() if t.strip()]
    hits: list[dict[str, Any]] = []

    camp_root = resolve_brand_dir(root, norm_brand) / "campaigns"
    if not camp_root.exists():
        return []
    for c_dir in sorted(camp_root.iterdir()):
        c_data = read_json(c_dir / "campaign.json")
        if not c_data or c_data.get("brand_id") != norm_brand:
            continue
        fb = read_json(c_dir / "final" / "campaign-feedback.json")
        haystack = json.dumps({"campaign": c_data, "feedback": fb}, ensure_ascii=False).lower()
        if not terms or any(t in haystack for t in terms):
            hits.append(
                {
                    "campaign_id": c_data["campaign_id"],
                    "name": c_data["name"],
                    "objective": c_data["objective"],
                    "status": c_data["status"],
                    "feedback_supplied": bool(fb and fb.get("performance_data_supplied")),
                    "improvements": (fb or {}).get("improvements", []),
                }
            )
    return hits[:limit]


def build_agent_context(
    brand_id: str,
    campaign_id: str,
    agent_role: str,
    *,
    max_chars: int = 4000,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Build a compressed, role-scoped, brand-isolated context slice for a specific agent."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand = read_json(brand_dir / "brand.json")
    if not brand:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")
    camp = read_json(resolve_campaign_dir(root, campaign_id) / "campaign.json")
    if camp and camp.get("brand_id") != norm_brand:
        raise PermissionError(f"Brand isolation violation: campaign '{campaign_id}' belongs to '{camp.get('brand_id')}', not '{norm_brand}'.")

    role_l = agent_role.lower()
    mem = _upgrade_brand_memory(read_json(brand_dir / "memory" / "brand-memory.json", default={}) or {}, norm_brand)
    slice_data: dict[str, Any] = {
        "brand_id": norm_brand,
        "isolation_scope": brand["isolation_scope"],
        "brand_name": brand["brand_name"],
        "industry": brand["industry"],
        "campaign_id": campaign_id,
        "agent_role": agent_role,
        "brand_memory": {
            "version": mem.get("version", 1),
            "positioning_notes": (mem.get("positioning_notes") or [])[-5:],
            "audience_segments": (mem.get("audience_segments") or [])[-5:],
            "key_learnings": (mem.get("key_learnings") or [])[-5:],
            "approved_claims": (mem.get("approved_claims") or [])[-10:],
            "prohibited_claims": (mem.get("prohibited_claims") or [])[-10:],
            "rejected_concepts": [r.get("concept") for r in (mem.get("rejected_concepts") or [])[-5:] if isinstance(r, dict)],
            "temporary_context": mem.get("temporary_context") or {},
        },
    }

    if any(k in role_l for k in ("creative", "visual", "brand", "prompt", "qa", "quality", "continuity", "video", "audio", "editor", "motion", "copy")):
        slice_data["colours"] = brand.get("colours", {})
        slice_data["typography"] = brand.get("typography", {})
        slice_data["tone_of_voice"] = brand.get("identity", {}).get("tone_of_voice", [])
        slice_data["logos"] = brand.get("logos", [])
        slice_data["products"] = brand.get("products", [])[:5]
        refs: dict[str, list[str]] = {}
        for ref_sub in BRAND_REFERENCE_SUBDIRS:
            registered = list((brand.get("references") or {}).get(ref_sub, []))
            ref_dir = brand_dir / "references" / ref_sub
            if ref_dir.exists():
                for f in sorted(ref_dir.iterdir()):
                    if f.is_file() and f.name.lower() != "readme.md":
                        rel = str(f.relative_to(brand_dir)).replace("\\", "/")
                        if rel not in registered:
                            registered.append(rel)
            refs[ref_sub] = registered
        slice_data["references"] = refs
        ve_dir = brand_dir / "video-editing"
        if ve_dir.exists():
            ve_inventory: dict[str, list[str]] = {}
            for sub in VIDEO_EDITING_SUBDIRS:
                s_dir = ve_dir / sub
                if s_dir.exists():
                    ve_inventory[sub] = [
                        str(f.relative_to(brand_dir)).replace("\\", "/")
                        for f in sorted(s_dir.iterdir())
                        if f.is_file() and f.name.lower() != "readme.md"
                    ]
            slice_data["video_editing"] = ve_inventory
        camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
        bible_obj = read_json(camp_dir / "references" / "character-identity-bible.json")
        if bible_obj:
            registry_obj = read_json(camp_dir / "references" / "character-asset-registry.json", default={})
            slice_data["character_identity_bible"] = {
                "version": bible_obj.get("version", 1),
                "locked": bible_obj.get("locked"),
                "phase_state": bible_obj.get("phase_state", {}),
                "identity_hash": bible_obj.get("identity_hash"),
                "visual_style": bible_obj.get("visual_style"),
                "characters": [
                    {
                        "character_id": c.get("character_id"),
                        "role": c.get("role"),
                        "personality": c.get("personality"),
                        "canonical_face_reference": c.get("canonical_face_reference"),
                        "reference_views": c.get("reference_views", {}),
                        "additional_identity_reference_views": c.get("additional_identity_reference_views", []),
                        "wardrobe_identity": c.get("wardrobe_identity"),
                        "voice_characteristics": c.get("voice_characteristics"),
                    }
                    for c in bible_obj.get("characters", [])
                ],
                "character_asset_registry": registry_obj.get("characters", {}),
            }
    if any(k in role_l for k in ("seo", "keyword", "competitor", "strategist", "blog", "content", "research", "ads", "quora")):
        comp_dir = brand_dir / "intelligence" / "competitors"
        comp_domains = [p.stem for p in sorted(comp_dir.glob("*.json"))][:15] if comp_dir.exists() else []
        kws = read_json(brand_dir / "intelligence" / "keywords" / "keywords.json", default=[])
        slice_data["competitor_domains"] = comp_domains
        slice_data["keyword_count"] = len(kws)
        slice_data["sample_clusters"] = sorted({k["cluster"] for k in kws})[:10]
        blog_refs_dir = brand_dir / "blogs" / "references"
        if blog_refs_dir.exists():
            slice_data["blog_references"] = [
                str(f.relative_to(brand_dir)).replace("\\", "/")
                for f in sorted(blog_refs_dir.iterdir())
                if f.is_file() and f.name.lower() != "readme.md"
            ]

    serialized = json.dumps(slice_data, ensure_ascii=False)
    if len(serialized) > max_chars:
        slice_data["compressed"] = True
        slice_data["products"] = slice_data.get("products", [])[:2]
        slice_data["competitor_domains"] = slice_data.get("competitor_domains", [])[:8]
        if len(json.dumps(slice_data, ensure_ascii=False)) > max_chars and "video_editing" in slice_data:
            slice_data["video_editing"] = {k: v[:3] for k, v in slice_data["video_editing"].items() if v}
        if len(json.dumps(slice_data, ensure_ascii=False)) > max_chars and "references" in slice_data:
            slice_data["references"] = {k: v[:5] for k, v in slice_data["references"].items() if v}
        if len(json.dumps(slice_data, ensure_ascii=False)) > max_chars:
            slice_data["brand_memory"]["temporary_context"] = {}
    return slice_data


def set_brand_mode(
    brand_id: str,
    mode: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Switch a brand's operating reference mode between 'auto' and 'user_references'."""
    if mode not in {"auto", "user_references"}:
        raise ValueError("mode must be 'auto' or 'user_references'")
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand_file = brand_dir / "brand.json"
    with file_lock(brand_file):
        brand_data = read_json(brand_file)
        if not brand_data:
            raise FileNotFoundError(f"Brand '{norm_brand}' not found.")
        init_brand_tree(brand_dir)
        now = utc_now_iso()
        brand_data["reference_mode"] = mode
        brand_data["updated_at"] = now
        _validate_or_raise("brand.schema.json", brand_data)
        write_json_atomic(brand_file, brand_data)
    update_brand_memory(
        norm_brand,
        workflow_event={"workflow": "reference-mode", "summary": f"Switched reference_mode to '{mode}'"},
        workspace_root=root,
    )
    append_jsonl(
        root / "system" / "logs" / "workspace.jsonl",
        {"timestamp": now, "event": "reference_mode_changed", "brand_id": norm_brand, "reference_mode": mode},
    )
    return brand_data


def ingest_user_references(
    brand_id: str,
    source_paths: list[str | Path],
    *,
    category: str | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Copy user-supplied reference files safely into references/user-supplied/<category>/."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand_file = brand_dir / "brand.json"

    ext_bucket = {
        ".png": "images", ".jpg": "images", ".jpeg": "images", ".webp": "images", ".gif": "images", ".img": "images", ".svg": "images",
        ".mp4": "videos", ".mov": "videos", ".webm": "videos", ".mkv": "videos", ".avi": "videos",
        ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".ogg": "audio", ".aac": "audio",
    }
    saved: list[str] = []
    with file_lock(brand_file):
        brand_data = read_json(brand_file)
        if not brand_data:
            raise FileNotFoundError(f"Brand '{norm_brand}' not found.")
        init_brand_tree(brand_dir)
        for raw in source_paths:
            src = Path(raw).expanduser().resolve()
            if not src.exists() or not src.is_file():
                raise FileNotFoundError(f"Reference file not found: {src}")
            bucket = category if category in {"images", "videos", "audio", "competitors", "documents"} else ext_bucket.get(src.suffix.lower(), "documents")
            dest_dir = brand_dir / "references" / "user-supplied" / bucket
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = resolve_safe_path(dest_dir, Path(src.name).name)
            if src != dest.resolve():
                shutil.copy2(src, dest)
            rel = str(dest.relative_to(brand_dir)).replace("\\", "/")
            saved.append(str(dest.resolve()))
            ref_key = bucket if bucket in {"images", "videos", "audio", "competitors"} else "blogs"
            refs = brand_data.setdefault("references", {}).setdefault(ref_key, [])
            if rel not in refs:
                refs.append(rel)

        brand_data["updated_at"] = utc_now_iso()
        _validate_or_raise("brand.schema.json", brand_data)
        write_json_atomic(brand_file, brand_data)
    update_brand_memory(
        norm_brand,
        workflow_event={"workflow": "user-references", "summary": f"Added {len(saved)} user-supplied reference file(s)"},
        workspace_root=root,
    )
    return {"brand_id": norm_brand, "saved_files": saved, "user_supplied_root": str((brand_dir / "references" / "user-supplied").resolve())}


def record_research_date(
    brand_id: str,
    research_key: str,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Update last-researched timestamp for a research category on a brand."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_file = root / "brands" / norm_brand / "brand.json"
    with file_lock(brand_file):
        brand_data = read_json(brand_file)
        if not brand_data:
            raise FileNotFoundError(f"Brand '{norm_brand}' not found.")
        now = utc_now_iso()
        brand_data.setdefault("research_dates", {})[research_key] = now
        brand_data["updated_at"] = now
        write_json_atomic(brand_file, brand_data)
    return brand_data["research_dates"]


def check_staleness(
    brand_id: str,
    research_key: str,
    *,
    max_age_days: int = 30,
    refresh: bool = False,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Check whether prior research is fresh enough to reuse or needs refresh."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_data = read_json(root / "brands" / norm_brand / "brand.json")
    if not brand_data:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")
    if refresh:
        return {"research_key": research_key, "needs_refresh": True, "reason": "explicit_refresh_requested"}

    last_str = brand_data.get("research_dates", {}).get(research_key)
    if not last_str:
        return {"research_key": research_key, "needs_refresh": True, "reason": "never_researched"}

    last_dt = datetime.fromisoformat(last_str)
    age = datetime.now(timezone.utc) - last_dt
    stale = age > timedelta(days=max_age_days)
    return {
        "research_key": research_key,
        "last_researched": last_str,
        "age_days": round(age.total_seconds() / 86400, 2),
        "needs_refresh": stale,
        "reason": "stale" if stale else "fresh_reusable",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage multi-brand marketing workspaces.")
    parser.add_argument("--workspace", default=None, help="Path to marketing-workspace root")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-workspace", help="Create workspace directory layout")

    p_brand = sub.add_parser("create-brand", help="Create or update a brand profile")
    p_brand.add_argument("--name", required=True)
    p_brand.add_argument("--industry", required=True)
    p_brand.add_argument("--sub-niche", default="")
    p_brand.add_argument("--website", default="")
    p_brand.add_argument("--value-prop", default="")
    p_brand.add_argument("--tone", nargs="*", default=[])
    p_brand.add_argument("--colours", nargs="*", default=[])

    p_asset = sub.add_parser("add-asset", help="Add a logo, product image, guideline, approved asset, or media reference")
    p_asset.add_argument("--brand-id", required=True)
    p_asset.add_argument(
        "--type",
        required=True,
        choices=[
            "logo",
            "product",
            "guideline",
            "approved",
            "ref-image",
            "ref-video",
            "ref-audio",
            "ref-competitor",
            "ref-blog",
            "video-stock",
            "video-real-asset",
            "video-motion-gfx",
            "video-ref",
            "video-voiceover",
            "video-bgm",
            "video-sfx",
            "video-caption",
            "video-campaign",
            "audio-campaign",
            "image-campaign",
            "edited-video",
        ],
    )
    p_asset.add_argument("--file", required=True)
    p_asset.add_argument("--product-name", default=None)
    p_asset.add_argument("--product-category", default="general")

    p_camp = sub.add_parser("create-campaign", help="Create a campaign isolated to a brand")
    p_camp.add_argument("--brand-id", required=True)
    p_camp.add_argument("--name", required=True)
    p_camp.add_argument("--objective", required=True)
    p_camp.add_argument("--workflow", required=True)
    p_camp.add_argument("--prompt", default="")
    p_camp.add_argument("--audience", default="")
    p_camp.add_argument("--channels", nargs="*", default=[])

    p_ctx = sub.add_parser("get-brand-context", help="Inspect isolated brand context")
    p_ctx.add_argument("--brand-id", required=True)

    p_agent_ctx = sub.add_parser("agent-context", help="Build compressed role-scoped context")
    p_agent_ctx.add_argument("--brand-id", required=True)
    p_agent_ctx.add_argument("--campaign-id", required=True)
    p_agent_ctx.add_argument("--role", required=True)
    p_agent_ctx.add_argument("--max-chars", type=int, default=4000)

    p_hist = sub.add_parser("brand-history", help="Retrieve historical campaigns for one brand")
    p_hist.add_argument("--brand-id", required=True)
    p_hist.add_argument("--query", default="")

    p_stale = sub.add_parser("check-staleness", help="Check if research needs refresh")
    p_stale.add_argument("--brand-id", required=True)
    p_stale.add_argument("--key", required=True)
    p_stale.add_argument("--max-age-days", type=int, default=30)
    p_stale.add_argument("--refresh", action="store_true")

    sub.add_parser("list-brands", help="List all saved brands and reference asset folders (/brands)")

    p_refs = sub.add_parser("ensure-references", help="Auto-create all brand reference folders & READMEs (/auto-make-references)")
    p_refs.add_argument("--brand-id", default=None)
    p_refs.add_argument("--all", action="store_true")

    p_sel = sub.add_parser("select-brand", help="Persistently select active brand across harness sessions")
    p_sel.add_argument("--brand-id", required=True)

    sub.add_parser("get-active-brand", help="Inspect the currently selected active brand")

    p_mem = sub.add_parser("update-memory", help="Append deduplicated insight to brand-memory.json")
    p_mem.add_argument("--brand-id", required=True)
    p_mem.add_argument("--positioning", default=None)
    p_mem.add_argument("--audience", default=None)
    p_mem.add_argument("--learning", default=None)

    p_mode = sub.add_parser("set-mode", help="Set reference_mode ('auto' or 'user_references')")
    p_mode.add_argument("--brand-id", required=True)
    p_mode.add_argument("--mode", required=True, choices=["auto", "user_references"])

    p_ing = sub.add_parser("ingest-refs", help="Ingest user-supplied reference files")
    p_ing.add_argument("--brand-id", required=True)
    p_ing.add_argument("--category", default=None, choices=["images", "videos", "audio", "competitors", "documents"])
    p_ing.add_argument("--files", nargs="+", required=True)

    args = parser.parse_args(argv)
    if args.cmd == "init-workspace":
        root = init_workspace(args.workspace)
        print(json.dumps({"workspace": str(root)}, indent=2))
    elif args.cmd == "create-brand":
        res = create_brand(
            args.name,
            args.industry,
            workspace_root=args.workspace,
            sub_niche=args.sub_niche,
            website_url=args.website,
            value_proposition=args.value_prop,
            tone_of_voice=args.tone,
            colours_primary=args.colours,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "add-asset":
        dest = add_brand_asset(
            args.brand_id,
            args.type,
            args.file,
            workspace_root=args.workspace,
            product_name=args.product_name,
            product_category=args.product_category,
        )
        print(json.dumps({"saved_to": str(dest)}, indent=2))
    elif args.cmd == "create-campaign":
        res = create_campaign(
            args.brand_id,
            args.name,
            args.objective,
            args.workflow,
            workspace_root=args.workspace,
            prompt=args.prompt,
            target_audience=args.audience,
            channels=args.channels,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "get-brand-context":
        print(json.dumps(get_brand_context(args.brand_id, args.workspace), indent=2))
    elif args.cmd == "agent-context":
        print(
            json.dumps(
                build_agent_context(
                    args.brand_id,
                    args.campaign_id,
                    args.role,
                    max_chars=args.max_chars,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    elif args.cmd == "brand-history":
        print(json.dumps(retrieve_brand_history(args.brand_id, args.query, workspace_root=args.workspace), indent=2))
    elif args.cmd == "check-staleness":
        print(
            json.dumps(
                check_staleness(
                    args.brand_id,
                    args.key,
                    max_age_days=args.max_age_days,
                    refresh=args.refresh,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    elif args.cmd == "list-brands":
        print(json.dumps(list_brands(workspace_root=args.workspace), indent=2))
    elif args.cmd == "ensure-references":
        print(
            json.dumps(
                ensure_brand_references(
                    args.brand_id,
                    all_brands=args.all,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    elif args.cmd == "select-brand":
        print(json.dumps(select_brand(args.brand_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "get-active-brand":
        print(json.dumps({"active_brand": get_active_brand(workspace_root=args.workspace)}, indent=2))
    elif args.cmd == "update-memory":
        print(
            json.dumps(
                update_brand_memory(
                    args.brand_id,
                    positioning_note=args.positioning,
                    audience_segment=args.audience,
                    learning=args.learning,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    elif args.cmd == "set-mode":
        print(json.dumps(set_brand_mode(args.brand_id, args.mode, workspace_root=args.workspace), indent=2))
    elif args.cmd == "ingest-refs":
        print(json.dumps(ingest_user_references(args.brand_id, args.files, category=args.category, workspace_root=args.workspace), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
