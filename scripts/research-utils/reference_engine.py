"""Workflow-adaptive automatic reference engine, gap detector, and dynamic /new-brand router."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import file_lock, read_json, resolve_brand_dir, resolve_workspace, slugify, utc_now_iso, write_json_atomic, write_text_atomic
from edit_kit.licensed_assets import download_licensed_asset, search_licensed_assets
from edit_kit.theme_engine import extract_brand_theme
from edit_kit.video_ref_analyzer import analyze_all_brand_video_references
from security.sanitizer import sanitize_untrusted_text, validate_external_url


def _load_wm():
    spec = importlib.util.spec_from_file_location("workspace_manager", SCRIPTS_DIR / "asset-manager" / "workspace_manager.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


CANONICAL_WORKFLOWS = {
    "campaign": {
        "research_key": "campaign_references",
        "focus_areas": [
            "Brand website value proposition, products, and pricing transparency",
            "Competitor positioning, conversion funnels, and trust signals",
            "Meta Ads Library creative hooks, formats, headlines, and CTAs",
            "Visual & brand identity references without copying competitor creatives",
        ],
        "reference_dirs": ["references/images", "references/competitors", "meta-ads-library", "intelligence/competitors", "intelligence/markets"],
    },
    "blog": {
        "research_key": "blog_references",
        "focus_areas": [
            "Topical authority structures and editorial pillar gaps",
            "Newspaper/journalism narrative angles and balanced reporting cues",
            "Frequently asked Quora & Reddit questions mapped to search intent",
            "SEO internal linking targets and schema opportunities",
        ],
        "reference_dirs": ["blogs/references", "quora-marketing/discovered-questions", "intelligence/keywords", "intelligence/seo-reports"],
    },
    "real-video-edit": {
        "research_key": "video_edit_references",
        "focus_areas": [
            "Visual pacing, opening 3-second hook patterns, and transition styles",
            "Real stock clips, genuine UI recordings, and custom motion-graphic icon needs",
            "Voiceover tone, BGM mood/ducking levels, and SFX cues",
            "Platform-safe caption placement (Reels / Shorts / YouTube 16:9)",
        ],
        "reference_dirs": ["video-editing/references", "video-editing/raw-stock", "video-editing/real-assets", "video-editing/motion-graphics", "video-editing/audio/voiceover", "video-editing/audio/bgm"],
    },
    "keyword": {
        "research_key": "keyword_references",
        "focus_areas": [
            "9-category keyword taxonomy (primary through question_based)",
            "Search intent mapping and target page-type gaps",
            "Observed SERP domain leaders and comparison opportunities",
        ],
        "reference_dirs": ["intelligence/keywords", "intelligence/seo-reports", "intelligence/competitors"],
    },
    "quora-answer": {
        "research_key": "quora_references",
        "focus_areas": [
            "High-intent Quora & Reddit questions in the brand's niche",
            "Audience skepticism, pain points, and misinformation gaps",
            "Authority-building educational angles with non-pushy brand mentions",
        ],
        "reference_dirs": ["quora-marketing/discovered-questions", "quora-marketing/question-analysis", "quora-marketing/answer-drafts"],
    },
}


def normalize_workflow_name(workflow: str) -> str:
    w = workflow.strip().lower().lstrip("/")
    aliases = {
        "quora-answers": "quora-answer",
        "quora": "quora-answer",
        "quora-marketing": "quora-answer",
        "keywords": "keyword",
        "seo": "keyword",
        "seo-research": "keyword",
        "blogs": "blog",
        "video-edit": "real-video-edit",
        "video-editing": "real-video-edit",
        "full-campaign": "campaign",
        "campaigns": "campaign",
    }
    return aliases.get(w, w)


def _count_non_readme_files(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for p in path.rglob("*") if p.is_file() and p.name.lower() != "readme.md")


def _infer_target_market(brand_data: dict[str, Any]) -> str:
    """Infer target geography from brand config or website TLD without hardcoding a country."""
    explicit = (brand_data.get("target_market") or brand_data.get("country") or "").strip()
    if explicit:
        return explicit
    url = (brand_data.get("website_url") or "").lower()
    if ".in" in url:
        return "India"
    if ".co.uk" in url or ".uk" in url:
        return "UK"
    if ".ae" in url:
        return "UAE"
    return ""


def build_adaptive_queries(brand_data: dict[str, Any], workflow: str) -> list[str]:
    """Generate workflow-specific search queries anchored to the isolated brand profile."""
    name = brand_data.get("brand_name", "")
    industry = brand_data.get("industry", "")
    sub_niche = brand_data.get("sub_niche", "")
    website = brand_data.get("website_url", "")
    market = _infer_target_market(brand_data)
    domain = website.replace("https://", "").replace("http://", "").strip("/")
    geo_suffix = f" {market}" if market else ""

    base = f"{name} {industry} {sub_niche}".strip()
    if workflow == "campaign":
        q = [
            f"{name} {industry} competitors pricing positioning reviews{geo_suffix}".strip(),
            f'"{industry}" Meta ads Facebook Instagram ad creative hooks',
            f"{base} buyer objections trust signals",
        ]
        if domain:
            q.insert(0, f"site:{domain}")
        return q
    if workflow == "blog":
        return [
            f'site:quora.com "{industry}" OR "{sub_niche or name}" accuracy trust',
            f'"{industry}" newspaper feature OR editorial analysis{geo_suffix}'.strip(),
            f"{base} common myths beginner guide",
        ]
    if workflow == "real-video-edit":
        return [
            f'"{industry}" Instagram Reels YouTube Shorts hook editing style',
            f"{base} product demo pacing captions visual storytelling",
        ]
    if workflow == "keyword":
        return [
            f"best {industry} platforms tools{geo_suffix} SERP".strip(),
            f'"{sub_niche or industry}" comparison vs alternative',
            f'"{industry}" frequently asked questions',
        ]
    if workflow == "quora-answer":
        return [
            f'site:quora.com "{industry}" OR "{sub_niche or name}"',
            f'site:reddit.com "{industry}" OR "{sub_niche or name}"',
        ]
    return [base, f"{name} competitors {industry}", f'site:quora.com "{industry}"']


def build_licensed_asset_queries(brand_data: dict[str, Any], workflow: str) -> list[dict[str, str]]:
    """Generate CC0 / CC-BY license-safe visual and audio search queries for Openverse/Freesound."""
    industry = (brand_data.get("industry") or "lifestyle").strip()
    sub_niche = (brand_data.get("sub_niche") or "").strip()
    topic = sub_niche or industry
    if workflow == "campaign":
        return [
            {"kind": "image", "query": f"{topic} minimal studio texture background"},
            {"kind": "audio", "query": "warm ambient minimal underscore"},
        ]
    if workflow == "real-video-edit":
        return [
            {"kind": "image", "query": f"{topic} macro texture editorial"},
            {"kind": "audio", "query": "clean subtle whoosh transition"},
        ]
    if workflow == "blog":
        return [{"kind": "image", "query": f"{topic} editorial photography"}]
    return []


def _load_research_ops():
    spec = importlib.util.spec_from_file_location("research_ops", SCRIPTS_DIR / "research-utils" / "research_ops.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def synthesize_local_references(
    brand_id: str,
    *,
    force: bool = False,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Extract multi-modal local references (Edit-Kit brand-theme.json + video-style-dna.json + manifest)."""
    wm = _load_wm()
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    if not (brand_dir / "brand.json").exists():
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")
    wm.init_brand_tree(brand_dir)

    theme_path = brand_dir / "references" / "intel" / "brand-theme.json"
    theme_generated = False
    if force or not theme_path.exists():
        theme = extract_brand_theme(norm_brand, workspace_root=root, save=True)
        theme_generated = True
    else:
        theme = read_json(theme_path, default={})

    dna_path = brand_dir / "references" / "intel" / "video-style-dna.json"
    video_exts = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
    has_ref_videos = any(
        p.is_file() and p.suffix.lower() in video_exts
        for d in (
            brand_dir / "references" / "videos",
            brand_dir / "references" / "user-supplied" / "videos",
            brand_dir / "video-editing" / "references",
            brand_dir / "video-campaign" / "references",
        )
        if d.exists()
        for p in d.rglob("*")
    )
    dna_generated = False
    if force or not dna_path.exists() or has_ref_videos:
        dna = analyze_all_brand_video_references(norm_brand, workspace_root=root)
        dna_generated = True
    else:
        dna = read_json(dna_path, default={})

    manifest_path = build_reference_manifest(norm_brand, workspace_root=root)
    return {
        "brand_id": norm_brand,
        "theme_generated": theme_generated,
        "theme_style": (theme or {}).get("style"),
        "theme_accent": ((theme or {}).get("colors") or {}).get("accent"),
        "theme_path": str(theme_path.resolve()),
        "video_dna_generated": dna_generated,
        "video_count": (dna or {}).get("video_count", 0),
        "recommended_video_style": (dna or {}).get("primary_recommended_style"),
        "video_dna_path": str(dna_path.resolve()),
        "manifest_path": str(manifest_path.resolve()),
    }


def build_reference_manifest(brand_id: str, workspace_root: str | Path | None = None) -> Path:
    """Index all brand media assets and research reference files into references/reference-manifest.json."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    if not (brand_dir / "brand.json").exists():
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    buckets = {
        "images": brand_dir / "references" / "images",
        "videos": brand_dir / "references" / "videos",
        "audio": brand_dir / "references" / "audio",
        "competitors_media": brand_dir / "references" / "competitors",
        "intel_files": brand_dir / "references" / "intel",
        "blog_references": brand_dir / "blogs" / "references",
        "video_editing_references": brand_dir / "video-editing" / "references",
        "competitor_profiles": brand_dir / "intelligence" / "competitors",
        "keywords": brand_dir / "intelligence" / "keywords",
        "meta_ads": brand_dir / "meta-ads-library",
        "quora_questions": brand_dir / "quora-marketing" / "discovered-questions",
        "video_campaign": brand_dir / "video-campaign",
        "audio_campaign": brand_dir / "audio-campaign",
        "image_campaign": brand_dir / "image-campaign",
        "edited_videos": brand_dir / "edited-videos",
        "user_supplied": brand_dir / "references" / "user-supplied",
        "brand_logos": brand_dir / "logos",
        "brand_identity": brand_dir / "identity",
    }
    indexed: dict[str, list[str]] = {}
    for key, folder in buckets.items():
        if not folder.exists():
            indexed[key] = []
        else:
            indexed[key] = [
                str(p.relative_to(brand_dir)).replace("\\", "/")
                for p in sorted(folder.rglob("*"))
                if p.is_file() and p.name.lower() != "readme.md"
            ]

    manifest = {
        "brand_id": norm_brand,
        "isolation_scope": f"brand:{norm_brand}",
        "updated_at": utc_now_iso(),
        "indexed": indexed,
    }
    return write_json_atomic(brand_dir / "references" / "reference-manifest.json", manifest)


def detect_missing_references(
    brand_id: str,
    workflow: str = "all",
    *,
    max_age_days: int = 30,
    write_manifest: bool = True,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Inspect existing references for a brand + workflow and identify missing or stale gaps."""
    wm = _load_wm()
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand_data = read_json(brand_dir / "brand.json")
    if not brand_data:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    if write_manifest:
        wm.init_brand_tree(brand_dir)
        synthesize_local_references(norm_brand, force=False, workspace_root=root)
    norm_wf = normalize_workflow_name(workflow)
    workflows_to_check = list(CANONICAL_WORKFLOWS.keys()) if norm_wf == "all" else [norm_wf]

    missing_items: list[dict[str, Any]] = []
    stale_keys: list[dict[str, Any]] = []
    existing_counts: dict[str, int] = {}
    adaptive_plans: dict[str, Any] = {}
    missing_modalities: list[str] = []

    theme_exists = (brand_dir / "references" / "intel" / "brand-theme.json").exists()
    dna_doc = read_json(brand_dir / "references" / "intel" / "video-style-dna.json", default={}) or {}
    if not theme_exists:
        missing_modalities.append("brand_theme_dna")

    for wf in workflows_to_check:
        if wf not in CANONICAL_WORKFLOWS:
            raise ValueError(f"Unknown workflow {workflow!r}; choose from {sorted(CANONICAL_WORKFLOWS)} or 'all'.")
        spec = CANONICAL_WORKFLOWS[wf]
        staleness = wm.check_staleness(norm_brand, spec["research_key"], max_age_days=max_age_days, workspace_root=root)
        if staleness["needs_refresh"]:
            stale_keys.append(staleness)

        wf_counts = {rel: _count_non_readme_files(brand_dir / rel) for rel in spec["reference_dirs"]}
        existing_counts.update(wf_counts)
        empty_dirs = [rel for rel, cnt in wf_counts.items() if cnt == 0]
        intel_file = brand_dir / "references" / "intel" / f"{wf}-references.json"
        if empty_dirs or not intel_file.exists():
            missing_items.append(
                {
                    "workflow": wf,
                    "empty_reference_dirs": empty_dirs,
                    "missing_intel_summary": not intel_file.exists(),
                }
            )
        adaptive_plans[wf] = {
            "research_key": spec["research_key"],
            "focus_areas": spec["focus_areas"],
            "recommended_queries": build_adaptive_queries(brand_data, wf),
            "licensed_asset_queries": build_licensed_asset_queries(brand_data, wf),
            "target_output_file": str(intel_file),
        }

    ref_mode = brand_data.get("reference_mode", "auto")
    user_ref_dirs = [
        brand_dir / "references" / "user-supplied",
        brand_dir / "references" / "images",
        brand_dir / "references" / "videos",
        brand_dir / "references" / "audio",
        brand_dir / "references" / "competitors",
        brand_dir / "blogs" / "references",
        brand_dir / "video-editing" / "references",
        brand_dir / "video-editing" / "raw-stock",
        brand_dir / "video-editing" / "real-assets",
        brand_dir / "video-campaign" / "references",
        brand_dir / "audio-campaign" / "references",
        brand_dir / "image-campaign" / "references",
    ]
    user_supplied_files = sorted({
        str(p.resolve())
        for d in user_ref_dirs
        if d.exists()
        for p in d.rglob("*")
        if p.is_file() and p.name.lower() != "readme.md"
    })
    user_supplied_by_category: dict[str, list[str]] = {}
    sup_root = brand_dir / "references" / "user-supplied"
    for bucket in ("images", "videos", "audio", "competitors", "documents"):
        b_dir = sup_root / bucket
        user_supplied_by_category[bucket] = [
            str(p.resolve())
            for p in sorted(b_dir.rglob("*"))
            if p.is_file() and p.name.lower() != "readme.md"
        ] if b_dir.exists() else []
    user_supplied_notes: list[dict[str, str]] = []
    for doc_path_str in user_supplied_by_category["documents"][:6]:
        dp = Path(doc_path_str)
        if dp.suffix.lower() in {".md", ".txt", ".json", ".csv"}:
            raw_txt = dp.read_text(encoding="utf-8", errors="ignore")[:500]
            clean_note = sanitize_untrusted_text(raw_txt, source_url=dp.name)["sanitized_text"][:280]
            if clean_note:
                user_supplied_notes.append({"file": dp.name, "excerpt": clean_note})

    if ref_mode == "user_references":
        user_ref_status = "READY_WITH_USER_REFS" if user_supplied_files else "WAITING_FOR_USER_REFERENCES"
        needs_auto = False
    else:
        user_ref_status = "AUTO_MODE"
        needs_auto = bool(missing_items or stale_keys)

    # Multi-modal 0-100 reference completeness score
    wf_total = max(1, len(workflows_to_check))
    intel_present = sum(
        1 for wf in workflows_to_check if (brand_dir / "references" / "intel" / f"{wf}-references.json").exists()
    )
    fresh_count = wf_total - len(stale_keys)
    score_textual = round((intel_present / wf_total) * 35)
    score_fresh = round((fresh_count / wf_total) * 20)
    score_theme = 20 if (brand_dir / "references" / "intel" / "brand-theme.json").exists() else 0
    score_video_dna = 15 if dna_doc.get("video_count", 0) > 0 else (5 if (brand_dir / "references" / "intel" / "video-style-dna.json").exists() else 0)
    score_user_assets = 10 if user_supplied_files else 0
    completeness_score = min(100, score_textual + score_fresh + score_theme + score_video_dna + score_user_assets)
    readiness_grade = (
        "A" if completeness_score >= 85 else
        "B" if completeness_score >= 70 else
        "C" if completeness_score >= 55 else
        "D" if completeness_score >= 40 else "F"
    )
    modality_status = {
        "textual_intel_workflows": f"{intel_present}/{wf_total}",
        "fresh_workflows": f"{fresh_count}/{wf_total}",
        "brand_theme_ready": score_theme > 0,
        "video_style_dna_count": dna_doc.get("video_count", 0),
        "recommended_video_style": dna_doc.get("primary_recommended_style"),
        "user_supplied_count": len(user_supplied_files),
    }

    manifest_path = (
        build_reference_manifest(norm_brand, workspace_root=root)
        if write_manifest
        else (brand_dir / "references" / "reference-manifest.json")
    )
    return {
        "brand_id": norm_brand,
        "workflow": norm_wf,
        "reference_mode": ref_mode,
        "user_reference_status": user_ref_status,
        "user_supplied_root": str(sup_root.resolve()),
        "user_supplied_count": len(user_supplied_files),
        "user_supplied_files": user_supplied_files,
        "user_supplied_by_category": user_supplied_by_category,
        "user_supplied_notes": user_supplied_notes,
        "needs_auto_research": needs_auto,
        "missing_items": missing_items,
        "stale_keys": stale_keys,
        "missing_modalities": missing_modalities,
        "completeness_score": completeness_score,
        "readiness_grade": readiness_grade,
        "modality_status": modality_status,
        "existing_counts": existing_counts,
        "adaptive_plans": adaptive_plans,
        "manifest_path": str(manifest_path),
    }


def merge_reference_intel(
    brand_id: str,
    workflow: str,
    entries: list[dict[str, Any]],
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Sanitize, deduplicate, and non-destructively merge workflow references into brands/<id>/references/intel/."""
    wm = _load_wm()
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    if not (brand_dir / "brand.json").exists():
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")
    wm.init_brand_tree(brand_dir)

    norm_wf = normalize_workflow_name(workflow)
    if norm_wf not in CANONICAL_WORKFLOWS:
        raise ValueError(f"Unknown workflow {workflow!r}")

    intel_dir = brand_dir / "references" / "intel"
    json_path = intel_dir / f"{norm_wf}-references.json"
    md_path = intel_dir / f"{norm_wf}-references.md"

    with file_lock(json_path):
        existing_doc = read_json(json_path, default={"brand_id": norm_brand, "workflow": norm_wf, "entries": []})
        by_key: dict[str, dict[str, Any]] = {}
        fp_to_key: dict[str, str] = {}
        ro = _load_research_ops()
        for item in existing_doc.get("entries", []):
            k = f"{item.get('title', '').strip().lower()}|{item.get('source_url', '').strip().lower()}"
            by_key[k] = item
            if item.get("content_fingerprint"):
                fp_to_key[item["content_fingerprint"]] = k

        added = 0
        updated = 0
        for raw in entries:
            src = (raw.get("source_url") or "").strip()
            if src:
                ok, reason = validate_external_url(src)
                if not ok:
                    raise ValueError(f"Unsafe reference source_url ({reason}): {src}")
            title_san = sanitize_untrusted_text(str(raw.get("title", "")), source_url=src or "brand:local", wrap_delimiter=False)
            summary_san = sanitize_untrusted_text(str(raw.get("summary", "")), source_url=src or "brand:local", wrap_delimiter=False)
            ev_type = str(raw.get("evidence_type", "DIRECT_OBSERVATION"))
            rel_info = ro.score_source_reliability(src or "https://localhost.local", ev_type) if src else {"tier": "INTERNAL_BRAND_ASSET", "reliability_score": 0.85}
            fp_src = f"{title_san['plain_text'].strip().lower()}|{' '.join(summary_san['plain_text'].lower().split()[:20])}"
            fingerprint = hashlib.sha256(fp_src.encode("utf-8")).hexdigest()[:16]
            record = {
                "title": title_san["plain_text"],
                "category": str(raw.get("category", norm_wf)),
                "summary": summary_san["plain_text"],
                "insights": [str(i) for i in raw.get("insights", [])],
                "source_url": src,
                "evidence_type": ev_type,
                "source_reliability": rel_info,
                "content_fingerprint": fingerprint,
                "accessed_at": str(raw.get("accessed_at") or utc_now_iso()),
                "injection_warning": title_san["injection_detected"] or summary_san["injection_detected"],
            }
            k = f"{record['title'].strip().lower()}|{record['source_url'].strip().lower()}"
            match_key = k if k in by_key else fp_to_key.get(fingerprint)
            if match_key and match_key in by_key:
                prev_insights = list(by_key[match_key].get("insights", []))
                for ins in record["insights"]:
                    if ins not in prev_insights:
                        prev_insights.append(ins)
                record["insights"] = prev_insights
                if len(by_key[match_key].get("summary", "")) > len(record["summary"]):
                    record["summary"] = by_key[match_key]["summary"]
                if by_key[match_key].get("source_url") and not record["source_url"]:
                    record["source_url"] = by_key[match_key]["source_url"]
                    if by_key[match_key].get("source_reliability"):
                        record["source_reliability"] = by_key[match_key]["source_reliability"]
                by_key[match_key] = record
                updated += 1
            else:
                by_key[k] = record
                fp_to_key[fingerprint] = k
                added += 1

        merged_entries = sorted(by_key.values(), key=lambda x: (x["category"], x["title"]))
        doc = {
            "brand_id": norm_brand,
            "isolation_scope": f"brand:{norm_brand}",
            "workflow": norm_wf,
            "updated_at": utc_now_iso(),
            "entry_count": len(merged_entries),
            "entries": merged_entries,
        }
        write_json_atomic(json_path, doc)

        md_lines = [
            f"# {norm_wf.replace('-', ' ').title()} References — {norm_brand}",
            f"Updated: {doc['updated_at']} | Entries: {len(merged_entries)}",
            "",
        ]
        for e in merged_entries:
            md_lines.append(f"## {e['title']} (`{e['category']}` / `{e['evidence_type']}`)")
            if e["source_url"]:
                md_lines.append(f"- **Source:** {e['source_url']} (accessed {e['accessed_at']})")
            md_lines.append(f"- **Summary:** {e['summary']}")
            for ins in e["insights"]:
                md_lines.append(f"  - {ins}")
            md_lines.append("")
        write_text_atomic(md_path, "\n".join(md_lines))

    wm.record_research_date(norm_brand, CANONICAL_WORKFLOWS[norm_wf]["research_key"], workspace_root=root)
    wm.update_brand_memory(
        norm_brand,
        workflow_event={"workflow": f"auto-make-references:{norm_wf}", "summary": f"Merged {added} new, {updated} updated references"},
        workspace_root=root,
    )
    manifest_path = build_reference_manifest(norm_brand, workspace_root=root)
    return {
        "brand_id": norm_brand,
        "workflow": norm_wf,
        "added": added,
        "updated": updated,
        "total_entries": len(merged_entries),
        "json_path": str(json_path),
        "md_path": str(md_path),
        "manifest_path": str(manifest_path),
    }


def prepare_workflow(
    workflow: str,
    *,
    brand_id: str | None = None,
    new_brand_name: str | None = None,
    industry: str = "General",
    website_url: str = "",
    reference_mode: str | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Universal workflow entry router supporting /brands -> <brand> -> /<wf> AND /<wf> -> /new-brand."""
    wm = _load_wm()
    root = wm.init_workspace(workspace_root)
    norm_wf = normalize_workflow_name(workflow)

    created_new_brand = False
    if new_brand_name:
        brand_data = wm.create_brand(
            new_brand_name,
            industry,
            website_url=website_url,
            reference_mode=reference_mode,
            workspace_root=root,
        )
        target_brand_id = brand_data["brand_id"]
        created_new_brand = True
    elif brand_id:
        target_brand_id = slugify(brand_id)
        wm.select_brand(target_brand_id, workspace_root=root)
        if reference_mode:
            wm.set_brand_mode(target_brand_id, reference_mode, workspace_root=root)
    else:
        active = wm.get_active_brand(workspace_root=root)
        if not active:
            return {
                "status": "BRAND_REQUIRED",
                "workflow": norm_wf,
                "message": "No active brand selected. Choose a brand via /brands or pass --new-brand.",
                "available_brands": wm.list_brands(workspace_root=root)["brands"],
            }
        target_brand_id = active["brand_id"]
        if reference_mode:
            wm.set_brand_mode(target_brand_id, reference_mode, workspace_root=root)

    wm.ensure_brand_references(target_brand_id, workspace_root=root)
    ctx = wm.get_brand_context(target_brand_id, workspace_root=root)
    mem = read_json(resolve_brand_dir(root, target_brand_id) / "memory" / "brand-memory.json", default={})
    gap_report = detect_missing_references(target_brand_id, norm_wf, workspace_root=root)

    return {
        "status": "READY",
        "workflow": norm_wf,
        "created_new_brand": created_new_brand,
        "brand": ctx["brand"],
        "brand_memory": mem,
        "campaigns": ctx["campaigns"],
        "intelligence_artifact_counts": ctx["intelligence_artifact_counts"],
        "reference_status": gap_report,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Workflow-adaptive reference detection, merging, and routing CLI.")
    parser.add_argument("--workspace", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_det = sub.add_parser("detect-gaps", help="Detect missing/stale references for a brand and workflow")
    p_det.add_argument("--brand-id", required=True)
    p_det.add_argument("--workflow", default="all")
    p_det.add_argument("--max-age-days", type=int, default=30)

    p_prep = sub.add_parser("prepare-workflow", help="Prepare active or newly created brand context for any /workflow")
    p_prep.add_argument("--workflow", required=True)
    p_prep.add_argument("--brand-id", default=None)
    p_prep.add_argument("--new-brand", default=None)
    p_prep.add_argument("--industry", default="General")
    p_prep.add_argument("--website", default="")

    p_merge = sub.add_parser("merge-refs", help="Merge deduplicated JSON reference entries for a workflow")
    p_merge.add_argument("--brand-id", required=True)
    p_merge.add_argument("--workflow", required=True)
    p_merge.add_argument("--file", required=True)

    p_syn = sub.add_parser("synthesize-local", help="Extract brand-theme.json & video-style-dna.json from local brand assets")
    p_syn.add_argument("--brand-id", required=True)
    p_syn.add_argument("--force", action="store_true")

    p_lic = sub.add_parser("fetch-licensed", help="Search or download CC0/CC-BY assets into brand references")
    p_lic.add_argument("--brand-id", required=True)
    p_lic.add_argument("--kind", choices=["image", "audio"], default="image")
    p_lic.add_argument("--query", required=True)
    p_lic.add_argument("--limit", type=int, default=6)
    p_lic.add_argument("--cc0", action="store_true")
    p_lic.add_argument("--download-first", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "detect-gaps":
        print(
            json.dumps(
                detect_missing_references(
                    args.brand_id,
                    args.workflow,
                    max_age_days=args.max_age_days,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    elif args.cmd == "prepare-workflow":
        print(
            json.dumps(
                prepare_workflow(
                    args.workflow,
                    brand_id=args.brand_id,
                    new_brand_name=args.new_brand,
                    industry=args.industry,
                    website_url=args.website,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    elif args.cmd == "merge-refs":
        entries = json.loads(Path(args.file).read_text(encoding="utf-8"))
        print(
            json.dumps(
                merge_reference_intel(
                    args.brand_id,
                    args.workflow,
                    entries,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    elif args.cmd == "synthesize-local":
        print(
            json.dumps(
                synthesize_local_references(
                    args.brand_id,
                    force=args.force,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    elif args.cmd == "fetch-licensed":
        res = search_licensed_assets(args.query, kind=args.kind, limit=args.limit, cc0_only=args.cc0)
        if args.download_first and res["results"]:
            top = res["results"][0]
            ext = ".jpg" if args.kind == "image" else ".mp3"
            fname = f"{slugify(args.query)[:30]}{ext}"
            res["downloaded"] = download_licensed_asset(
                args.brand_id,
                top["url"],
                fname,
                source=top["source"],
                license_name=top["license"],
                page_url=top.get("page", ""),
                attribution=top.get("attribution", ""),
                kind=args.kind,
                workspace_root=args.workspace,
            )
        print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
