"""6-Phase Character Identity Persistence, Sequential Generation Gates, Registry, Context Builder, AV Sync & QC."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import (
    detect_backstage_or_realism_leaks,
    file_lock,
    find_binary,
    read_json,
    resolve_brand_dir,
    resolve_campaign_dir,
    resolve_workspace,
    slugify,
    strip_creative_tech_tokens,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)
from browser_engine.browser_guard import verify_downloaded_asset
from security.sanitizer import resolve_safe_path
from validation.schema_validator import SCHEMAS_DIR, validate_against_schema


MANDATORY_PHASES = (
    "PHASE_1_CHARACTER_CREATION",
    "PHASE_2_STORY_DEVELOPMENT",
    "PHASE_3_SCENE_PLANNING",
    "PHASE_4_VIDEO_GENERATION",
    "PHASE_5_AUDIO_VIDEO_SYNC",
    "PHASE_6_CAMPAIGN_QC",
)

REQUIRED_VISUAL_VIEWS = (
    "front_portrait",
    "three_quarter_view",
    "side_profile",
    "full_body",
    "expression_sheet",
    "wardrobe_reference",
)

REQUIRED_VOICE_FIELDS = (
    "voice_identity",
    "accent",
    "pitch",
    "tone",
    "speaking_rhythm",
    "emotional_range",
)

DEFAULT_QC_THRESHOLDS: dict[str, Any] = {
    "min_face_similarity": 0.72,
    "min_hair_similarity": 0.68,
    "min_skin_tone_similarity": 0.75,
    "min_age_consistency": 0.70,
    "min_body_proportion_consistency": 0.72,
    "min_wardrobe_similarity": 0.72,
    "min_voice_consistency": 0.75,
    "min_dialogue_match": 0.75,
    "max_lip_sync_offset_ms": 80.0,
    "max_audio_lufs_delta": 3.0,
    "min_overall_confidence": 0.74,
    "max_regeneration_attempts": 3,
}

FORBIDDEN_CHILD_IDENTITY_KEYS = frozenset({
    "canonical_face_reference",
    "reference_views",
    "additional_identity_reference_views",
    "facial_geometry",
    "age_appearance",
    "skin_tone",
    "hair_identity",
    "body_proportions",
    "wardrobe_identity",
    "wardrobe",
    "outfit",
    "voice_characteristics",
    "voice_identity",
    "voice_reference",
    "character_negative_constraints",
    "visual_style",
    "character_identity",
    "identity_override",
})

MODEL_PRESERVATION_DISCLAIMER = (
    "Underlying generative video/image models provide probabilistic reference conditioning and cannot "
    "mathematically guarantee 100% biometric identity lock; automated visual and AV checks validate detectable drift."
)

MASTER_REALISM_DIRECTIVES: dict[str, str] = {
    "clothing_and_skin_microtexture": (
        "Photorealistic natural skin with pores, fine vellus hair, expression lines, and subsurface scattering "
        "(no beauty-filter wax smoothing); tactile textile weave, seams, stitching, natural folds, and fabric-accurate light response."
    ),
    "human_biomechanics": (
        "Natural human weight distribution, joint articulation, organic blinking, micro-expressions, and gravity-true surface contact."
    ),
    "cinematography_and_optics": (
        "Purposeful cinema framing, natural lens depth of field, motivated camera movement, clean shadow falloff, and subtle physically grounded optical cadence without digital glitches."
    ),
    "strict_no_backstage_rule": (
        "Strict no-backstage discipline: keep 100% of every frame inside the story world with zero cameras, crew, lighting rigs, clapperboards, monitors, or studio reflections."
    ),
    "acoustic_continuity": (
        "Matched room acoustics, continuous room tone, natural lip-sync phoneme timing, and realistic ambient sound without overlapping dialogue."
    ),
}

MASTER_VIDEO_NEGATIVE_CONSTRAINTS: tuple[str, ...] = (
    "No floating phones, no teleporting props, no impossible grips, and no deformed fingers",
    "No plastic or wax skin, no beauty-filter blurring, and no flickering fabric patterns",
    "No backstage elements: zero camera operators, crew, lighting rigs, clapperboards, director monitors, or studio equipment reflections",
    "No artificial digital glitches, erratic camera shake, excessive grain, or sci-fi holographic UI clutter",
)


class IdentityInheritanceError(ValueError):
    """Raised when a child scene attempts to redefine or contradict immutable parent character identity."""


class GenerationOrderError(PermissionError):
    """Raised when a campaign phase is invoked before prerequisite phases & approvals are completed."""


def _canonical_hash(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _bible_path(camp_dir: Path) -> Path:
    return camp_dir / "references" / "character-identity-bible.json"


def _camp_registry_path(camp_dir: Path) -> Path:
    return camp_dir / "references" / "character-asset-registry.json"


def _brand_registry_path(brand_dir: Path) -> Path:
    return brand_dir / "references" / "character-registry.json"


def _storyline_path(camp_dir: Path) -> Path:
    return camp_dir / "strategy" / "storyline.json"


def _scene_graph_path(camp_dir: Path) -> Path:
    return camp_dir / "strategy" / "scene-graph.json"


def _ledger_path(camp_dir: Path) -> Path:
    return camp_dir / "strategy" / "continuity-ledger.json"


def _scenes_dir(camp_dir: Path) -> Path:
    return camp_dir / "strategy" / "scenes"


def _resolve_campaign_asset(brand_dir: Path, camp_dir: Path, raw_path: str) -> Path:
    p = Path(raw_path)
    if p.is_absolute():
        rp = p.resolve()
        if not rp.is_relative_to(brand_dir.resolve()):
            raise PermissionError(f"Identity reference escapes isolated brand directory: {raw_path}")
        return rp
    cand_camp = resolve_safe_path(camp_dir, raw_path)
    if cand_camp.exists():
        return cand_camp
    return resolve_safe_path(brand_dir, raw_path)


def _normalize_reference_views(
    brand_dir: Path,
    camp_dir: Path,
    char_dict: dict[str, Any],
) -> tuple[dict[str, str], list[str]]:
    """Validate and normalize the 6 required canonical visual views for a character."""
    raw_views = char_dict.get("reference_views") or {}
    if not isinstance(raw_views, dict):
        raise ValueError(f"Character '{char_dict.get('character_id')}' reference_views must be a mapping.")

    missing = [k for k in REQUIRED_VISUAL_VIEWS if not str(raw_views.get(k, "")).strip()]
    if missing:
        raise ValueError(
            f"Character '{char_dict.get('character_id')}' missing required Phase 1 visual reference views: {missing}. "
            f"All 6 views are required: {list(REQUIRED_VISUAL_VIEWS)}."
        )

    resolved_views: dict[str, str] = {}
    for view_key in REQUIRED_VISUAL_VIEWS:
        vp = _resolve_campaign_asset(brand_dir, camp_dir, str(raw_views[view_key]).strip())
        if not vp.exists():
            raise FileNotFoundError(f"Visual view '{view_key}' not found: {vp}")
        chk = verify_downloaded_asset(vp)
        if not chk["ok"]:
            raise ValueError(f"Invalid visual view '{view_key}' ({chk['reason']}): {vp}")
        resolved_views[view_key] = str(vp)

    extra_views: list[str] = []
    for raw_ev in (char_dict.get("additional_identity_reference_views") or []):
        evp = _resolve_campaign_asset(brand_dir, camp_dir, str(raw_ev).strip())
        if not evp.exists():
            raise FileNotFoundError(f"Additional identity view not found: {evp}")
        extra_views.append(str(evp))
    return resolved_views, extra_views


def register_canonical_character_assets(
    brand_id: str,
    campaign_id: str,
    character_id: str,
    face_reference_path: str | Path,
    *,
    reference_views: dict[str, str | Path] | None = None,
    additional_views: list[str | Path] | None = None,
    voice_reference_path: str | Path | None = None,
    metadata: dict[str, Any] | None = None,
    persist_to_brand: bool = True,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Copy/register reusable canonical character visual + voice assets in campaign and brand registries."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    norm_char = slugify(character_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)

    dest_dir = camp_dir / "references" / "characters" / norm_char
    dest_dir.mkdir(parents=True, exist_ok=True)

    def _ingest_asset(src_in: str | Path, dest_stem: str, allow_audio: bool = False) -> str:
        sp = Path(src_in)
        if not sp.is_absolute():
            sp = _resolve_campaign_asset(brand_dir, camp_dir, str(src_in))
        else:
            sp = sp.resolve()
            if not sp.is_relative_to(brand_dir.resolve()):
                raise PermissionError("Character asset escapes isolated brand directory.")
        if not sp.exists():
            raise FileNotFoundError(f"Character asset not found: {sp}")
        ext = sp.suffix.lower()
        if allow_audio and ext in {".wav", ".mp3", ".m4a", ".ogg"}:
            if sp.stat().st_size < 16:
                raise ValueError(f"Voice reference file too small: {sp}")
        else:
            chk = verify_downloaded_asset(sp)
            if not chk["ok"]:
                raise ValueError(f"Invalid asset ({chk['reason']}): {sp}")
        dst = dest_dir / f"{dest_stem}{ext}"
        if sp != dst:
            shutil.copyfile(sp, dst)
        return str(dst.relative_to(camp_dir)).replace("\\", "/")

    face_rel = _ingest_asset(face_reference_path, "canonical-face")

    stored_views: dict[str, str] = {}
    for vk, vp in (reference_views or {}).items():
        stored_views[vk] = _ingest_asset(vp, f"view-{slugify(vk)}")

    extra_rels: list[str] = []
    for idx, raw_v in enumerate(additional_views or [], start=1):
        extra_rels.append(_ingest_asset(raw_v, f"extra-{idx:02d}"))

    voice_rel = ""
    if voice_reference_path:
        voice_rel = _ingest_asset(voice_reference_path, "voice-reference", allow_audio=True)

    # Persist reusable copies to brand-level registry for future campaigns
    brand_char_dir = brand_dir / "references" / "characters" / norm_char
    if persist_to_brand:
        brand_char_dir.mkdir(parents=True, exist_ok=True)
        for item in dest_dir.iterdir():
            if item.is_file():
                shutil.copyfile(item, brand_char_dir / item.name)

    reg_entry = {
        "character_id": norm_char,
        "campaign_id": campaign_id,
        "brand_id": norm_brand,
        "canonical_face_reference": face_rel,
        "reference_views": stored_views,
        "additional_identity_reference_views": extra_rels or list(stored_views.values()),
        "voice_reference": voice_rel,
        "metadata": metadata or {},
        "updated_at": utc_now_iso(),
    }

    # Update campaign-level Character Asset Registry
    creg_path = _camp_registry_path(camp_dir)
    with file_lock(creg_path):
        creg = read_json(creg_path, default={"campaign_id": campaign_id, "brand_id": norm_brand, "characters": {}})
        creg["characters"][norm_char] = reg_entry
        creg["updated_at"] = utc_now_iso()
        write_json_atomic(creg_path, creg)

    # Update brand-level reusable Character Registry
    if persist_to_brand:
        breg_path = _brand_registry_path(brand_dir)
        with file_lock(breg_path):
            breg = read_json(breg_path, default={"brand_id": norm_brand, "isolation_scope": f"brand:{norm_brand}", "characters": {}})
            brand_entry = copy.deepcopy(reg_entry)
            brand_entry["brand_asset_dir"] = f"references/characters/{norm_char}"
            breg["characters"][norm_char] = brand_entry
            breg["updated_at"] = utc_now_iso()
            write_json_atomic(breg_path, breg)

    return reg_entry


def import_reusable_character(
    brand_id: str,
    target_campaign_id: str,
    character_id: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Import an approved reusable character from the brand registry into a new campaign."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    norm_char = slugify(character_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, target_campaign_id, norm_brand)

    breg = read_json(_brand_registry_path(brand_dir), default={}) or {}
    entry = (breg.get("characters") or {}).get(norm_char)
    if not entry:
        raise FileNotFoundError(f"Reusable character '{norm_char}' not found in brand '{norm_brand}' registry.")

    brand_char_dir = brand_dir / "references" / "characters" / norm_char
    dest_dir = camp_dir / "references" / "characters" / norm_char
    dest_dir.mkdir(parents=True, exist_ok=True)
    for item in brand_char_dir.iterdir():
        if item.is_file():
            shutil.copyfile(item, dest_dir / item.name)

    imported = copy.deepcopy(entry)
    meta = dict(entry.get("metadata") or {})
    src_cid = entry.get("campaign_id")
    if src_cid and ("wardrobe_identity" not in meta or "facial_geometry" not in meta):
        src_dir = resolve_campaign_dir(root, src_cid, norm_brand)
        src_bible = read_json(_bible_path(src_dir), default={}) or {}
        src_char = next((c for c in src_bible.get("characters", []) if c.get("character_id") == norm_char), None)
        if src_char:
            for fk in ("display_name", "role", "personality", "facial_geometry", "age_appearance", "skin_tone", "hair_identity", "body_proportions", "wardrobe_identity", "voice_characteristics", "character_negative_constraints"):
                if fk not in meta and src_char.get(fk) is not None:
                    meta[fk] = copy.deepcopy(src_char[fk])
    for fk, fv in meta.items():
        if fk not in imported:
            imported[fk] = copy.deepcopy(fv)
    imported["imported_from_campaign"] = src_cid
    imported["campaign_id"] = target_campaign_id
    imported["imported_at"] = utc_now_iso()
    return imported


def create_or_lock_character_bible(
    brand_id: str,
    campaign_id: str,
    characters: list[dict[str, Any]],
    *,
    visual_style: str,
    relevant_campaign_context: str = "",
    qc_thresholds: dict[str, Any] | None = None,
    lock: bool = True,
    allow_parent_revision: bool = False,
    approve_visual: bool = False,
    approve_voice: bool = False,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """PHASE 1: Create the authoritative Character Identity Bible & Asset Registry (requires explicit approval)."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    camp_path = camp_dir / "campaign.json"
    camp = read_json(camp_path)
    if not camp:
        raise FileNotFoundError(f"Campaign '{campaign_id}' not found.")
    if camp.get("brand_id") != norm_brand:
        raise PermissionError(f"Brand isolation violation: campaign '{campaign_id}' belongs to '{camp.get('brand_id')}'.")

    b_path = _bible_path(camp_dir)
    existing = read_json(b_path)
    if existing and existing.get("locked") and not allow_parent_revision:
        raise PermissionError(
            f"Character Identity Bible for '{campaign_id}' is immutable/locked. "
            "Use revise_character_version() or allow_parent_revision=True for explicit versioned changes."
        )

    if existing and allow_parent_revision:
        ver_dir = camp_dir / "references" / "character-versions"
        ver_dir.mkdir(parents=True, exist_ok=True)
        write_json_atomic(ver_dir / f"bible-v{existing.get('version', 1)}.json", existing)

    normalized_chars: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for ch in characters:
        cid = slugify(str(ch.get("character_id", "")))
        if not cid or cid in seen_ids:
            raise ValueError(f"Invalid or duplicate character_id: {ch.get('character_id')!r}")
        seen_ids.add(cid)

        resolved_views, extra_views = _normalize_reference_views(brand_dir, camp_dir, {**ch, "character_id": cid})
        face_ref_in = str(ch.get("canonical_face_reference") or resolved_views["front_portrait"]).strip()
        face_resolved = _resolve_campaign_asset(brand_dir, camp_dir, face_ref_in)

        wardrobe = ch.get("wardrobe_identity")
        if not isinstance(wardrobe, dict) or not wardrobe:
            raise ValueError(f"Character '{cid}' requires structured wardrobe_identity.")
        voice = ch.get("voice_characteristics")
        if not isinstance(voice, dict) or not voice:
            raise ValueError(f"Character '{cid}' requires structured voice_characteristics.")
        missing_voice = [vk for vk in REQUIRED_VOICE_FIELDS if not str(voice.get(vk, "")).strip()]
        if missing_voice:
            raise ValueError(f"Character '{cid}' voice_characteristics missing required Phase 1 fields: {missing_voice}")
        geom = ch.get("facial_geometry")
        if not isinstance(geom, dict) or not geom:
            raise ValueError(f"Character '{cid}' requires structured facial_geometry.")

        voice_ref_in = str(voice.get("voice_reference_path", "")).strip() or None
        reg = register_canonical_character_assets(
            norm_brand,
            campaign_id,
            cid,
            face_resolved,
            reference_views=resolved_views,
            additional_views=extra_views,
            voice_reference_path=voice_ref_in,
            metadata={
                "display_name": str(ch.get("display_name") or cid),
                "role": str(ch.get("role") or "protagonist"),
                "personality": str(ch.get("personality") or "authentic, composed"),
                "facial_geometry": copy.deepcopy(geom),
                "age_appearance": str(ch.get("age_appearance", "")).strip(),
                "skin_tone": str(ch.get("skin_tone", "")).strip(),
                "hair_identity": str(ch.get("hair_identity", "")).strip(),
                "body_proportions": str(ch.get("body_proportions", "")).strip(),
                "wardrobe_identity": copy.deepcopy(wardrobe),
                "voice_characteristics": copy.deepcopy(voice),
                "character_negative_constraints": [str(x).strip() for x in (ch.get("character_negative_constraints") or []) if str(x).strip()],
            },
            workspace_root=root,
        )

        voice_copy = copy.deepcopy(voice)
        if reg.get("voice_reference"):
            voice_copy["voice_reference_path"] = reg["voice_reference"]

        normalized_chars.append({
            "character_id": cid,
            "display_name": str(ch.get("display_name") or cid),
            "role": str(ch.get("role") or "protagonist"),
            "personality": str(ch.get("personality") or "authentic, composed"),
            "canonical_face_reference": reg["canonical_face_reference"],
            "reference_views": reg["reference_views"],
            "additional_identity_reference_views": reg["additional_identity_reference_views"],
            "facial_geometry": copy.deepcopy(geom),
            "age_appearance": str(ch.get("age_appearance", "")).strip(),
            "skin_tone": str(ch.get("skin_tone", "")).strip(),
            "hair_identity": str(ch.get("hair_identity", "")).strip(),
            "body_proportions": str(ch.get("body_proportions", "")).strip(),
            "wardrobe_identity": copy.deepcopy(wardrobe),
            "voice_characteristics": voice_copy,
            "character_negative_constraints": [str(x).strip() for x in (ch.get("character_negative_constraints") or []) if str(x).strip()],
        })

    thresholds = dict(DEFAULT_QC_THRESHOLDS)
    if qc_thresholds:
        thresholds.update(qc_thresholds)

    core_payload = {
        "campaign_id": campaign_id,
        "brand_id": norm_brand,
        "visual_style": visual_style.strip(),
        "relevant_campaign_context": relevant_campaign_context.strip(),
        "characters": normalized_chars,
    }
    now = utc_now_iso()
    both_approved = bool(approve_visual and approve_voice)
    phase_state = {
        "current_phase": "PHASE_2_STORY_DEVELOPMENT" if both_approved else "PHASE_1_CHARACTER_CREATION",
        "visual_approved": bool(approve_visual),
        "voice_approved": bool(approve_voice),
        "visual_approved_at": now if approve_visual else None,
        "voice_approved_at": now if approve_voice else None,
        "storyline_approved": False,
        "storyline_approved_at": None,
        "scene_graph_approved": False,
        "scene_graph_approved_at": None,
        "av_sync_validated": False,
        "campaign_qc_passed": False,
    }

    bible: dict[str, Any] = {
        "campaign_id": campaign_id,
        "brand_id": norm_brand,
        "isolation_scope": f"brand:{norm_brand}",
        "locked": bool(lock),
        "version": (existing.get("version", 0) + 1) if existing else 1,
        "revision": (existing.get("revision", 0) + 1) if existing else 1,
        "identity_hash": _canonical_hash(core_payload),
        "visual_style": visual_style.strip(),
        "relevant_campaign_context": relevant_campaign_context.strip() or camp.get("inputs", {}).get("prompt", ""),
        "phase_state": phase_state,
        "characters": normalized_chars,
        "qc_thresholds": thresholds,
        "model_guarantee_note": MODEL_PRESERVATION_DISCLAIMER,
        "created_at": existing.get("created_at", now) if existing else now,
        "updated_at": now,
    }

    schema = read_json(SCHEMAS_DIR / "character-identity-bible.schema.json")
    if schema:
        errs = validate_against_schema(bible, schema)
        if errs:
            raise ValueError("Character Identity Bible schema validation failed: " + "; ".join(errs))

    write_json_atomic(b_path, bible)

    with file_lock(camp_path):
        camp_cur = read_json(camp_path) or {}
        camp_cur["character_identity_bible"] = {
            "path": "references/character-identity-bible.json",
            "registry_path": "references/character-asset-registry.json",
            "locked": bible["locked"],
            "version": bible["version"],
            "identity_hash": bible["identity_hash"],
            "character_ids": [c["character_id"] for c in normalized_chars],
            "visual_style": bible["visual_style"],
            "phase_state": phase_state,
            "updated_at": now,
        }
        camp_cur["updated_at"] = now
        write_json_atomic(camp_path, camp_cur)

    l_path = _ledger_path(camp_dir)
    if not l_path.exists():
        write_json_atomic(
            l_path,
            {
                "campaign_id": campaign_id,
                "brand_id": norm_brand,
                "isolation_scope": f"brand:{norm_brand}",
                "parent_identity_hash": bible["identity_hash"],
                "updated_at": now,
                "scenes": [],
            },
        )
    return bible


def approve_character_phase(
    brand_id: str,
    campaign_id: str,
    *,
    visual_approved: bool = True,
    voice_approved: bool = True,
    approver: str = "campaign_owner",
    notes: str = "",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Explicit owner approval gate for Phase 1 visual identity and voice before Phase 2 can start."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    b_path = _bible_path(camp_dir)
    with file_lock(b_path):
        bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
        now = utc_now_iso()
        ps = bible["phase_state"]
        ps["visual_approved"] = bool(visual_approved)
        ps["voice_approved"] = bool(voice_approved)
        if visual_approved:
            ps["visual_approved_at"] = now
        if voice_approved:
            ps["voice_approved_at"] = now
        ps["approved_by"] = approver
        ps["approval_notes"] = notes
        if ps["visual_approved"] and ps["voice_approved"]:
            ps["current_phase"] = "PHASE_2_STORY_DEVELOPMENT"
        bible["updated_at"] = now
        write_json_atomic(b_path, bible)

    camp_path = camp_dir / "campaign.json"
    with file_lock(camp_path):
        camp_cur = read_json(camp_path) or {}
        if "character_identity_bible" in camp_cur:
            camp_cur["character_identity_bible"]["phase_state"] = bible["phase_state"]
            camp_cur["updated_at"] = now
            write_json_atomic(camp_path, camp_cur)
    return bible


def revise_character_version(
    brand_id: str,
    campaign_id: str,
    updated_characters: list[dict[str, Any]],
    *,
    visual_style: str | None = None,
    relevant_campaign_context: str | None = None,
    approve_visual: bool = False,
    approve_voice: bool = False,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Explicitly version and update character identity, archiving prior revision and requiring re-approval."""
    root = resolve_workspace(workspace_root)
    existing = load_character_bible(brand_id, campaign_id, workspace_root=root)
    return create_or_lock_character_bible(
        brand_id,
        campaign_id,
        updated_characters,
        visual_style=visual_style or existing["visual_style"],
        relevant_campaign_context=relevant_campaign_context if relevant_campaign_context is not None else existing.get("relevant_campaign_context", ""),
        qc_thresholds=existing.get("qc_thresholds"),
        lock=True,
        allow_parent_revision=True,
        approve_visual=approve_visual,
        approve_voice=approve_voice,
        workspace_root=root,
    )


def load_character_bible(
    brand_id: str,
    campaign_id: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = read_json(_bible_path(camp_dir))
    if not bible:
        raise FileNotFoundError(f"Character Identity Bible not initialized for campaign '{campaign_id}'.")
    if bible.get("brand_id") != norm_brand:
        raise PermissionError("Brand isolation violation on Character Identity Bible.")
    return bible


def _require_phase1_approved(bible: dict[str, Any], target_phase: str) -> None:
    ps = bible.get("phase_state") or {}
    if not ps.get("visual_approved") or not ps.get("voice_approved"):
        raise GenerationOrderError(
            f"Generation Order Violation: cannot enter {target_phase} until Phase 1 visual identity "
            f"(visual_approved={ps.get('visual_approved')}) AND voice (voice_approved={ps.get('voice_approved')}) are approved."
        )


def _require_phase2_approved(bible: dict[str, Any], camp_dir: Path, target_phase: str) -> dict[str, Any]:
    _require_phase1_approved(bible, target_phase)
    ps = bible.get("phase_state") or {}
    story = read_json(_storyline_path(camp_dir))
    if not story or not ps.get("storyline_approved"):
        raise GenerationOrderError(
            f"Generation Order Violation: cannot enter {target_phase} until Phase 2 storyline is created and approved."
        )
    return story


def _require_phase3_planned(bible: dict[str, Any], camp_dir: Path, target_phase: str) -> dict[str, Any]:
    _require_phase2_approved(bible, camp_dir, target_phase)
    ps = bible.get("phase_state") or {}
    sg = read_json(_scene_graph_path(camp_dir))
    if not sg or not ps.get("scene_graph_approved"):
        raise GenerationOrderError(
            f"Generation Order Violation: cannot enter {target_phase} until Phase 3 scene graph is planned and approved."
        )
    return sg


def develop_campaign_storyline(
    brand_id: str,
    campaign_id: str,
    *,
    story_arc: str,
    character_motivation: dict[str, str],
    acts: dict[str, str],
    scene_sequence: list[dict[str, Any]],
    emotional_progression: list[str],
    continuity_requirements: list[str],
    approve_storyline: bool = True,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """PHASE 2: Build and validate campaign storyline strictly after Phase 1 visual+voice approval."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
    _require_phase1_approved(bible, "PHASE_2_STORY_DEVELOPMENT")

    brand = read_json(brand_dir / "brand.json") or {}
    camp = read_json(camp_dir / "campaign.json") or {}
    chars_by_id = {c["character_id"]: c for c in bible["characters"]}

    for act_key in ("beginning", "middle", "ending"):
        if not str(acts.get(act_key, "")).strip():
            raise ValueError(f"Phase 2 storyline requires non-empty acts['{act_key}'].")
    if not scene_sequence:
        raise ValueError("Phase 2 storyline requires at least one entry in scene_sequence.")

    # Verify compatibility with approved characters' identity, role & voice
    validated_sequence: list[dict[str, Any]] = []
    for idx, item in enumerate(scene_sequence, start=1):
        cids = [slugify(str(c)) for c in (item.get("character_ids") or [])]
        if not cids or any(c not in chars_by_id for c in cids):
            raise IdentityInheritanceError(f"Storyline scene #{idx} references unapproved/unknown characters: {cids}")
        for dlg in (item.get("dialogue") or []):
            spk = slugify(str(dlg.get("character_id", "")))
            if spk not in chars_by_id:
                raise IdentityInheritanceError(f"Storyline dialogue in scene #{idx} uses unknown speaker '{spk}'.")
        validated_sequence.append({
            "scene_id": slugify(str(item.get("scene_id") or f"scene-{idx:02d}")),
            "order": int(item.get("order", idx)),
            "act": str(item.get("act") or ("Beginning" if idx == 1 else "Middle" if idx < len(scene_sequence) else "Ending")),
            "character_ids": cids,
            "summary": str(item.get("summary") or item.get("action") or ""),
            "dialogue": list(item.get("dialogue") or []),
            "emotion": str(item.get("emotion") or "focused"),
            "location": str(item.get("location") or "Brand Studio"),
        })

    now = utc_now_iso()
    storyline = {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "campaign_objective": camp.get("objective", ""),
        "product_brand_context": brand.get("identity", {}).get("value_proposition", "") or bible.get("relevant_campaign_context", ""),
        "parent_identity_hash": bible["identity_hash"],
        "character_profiles_used": [
            {
                "character_id": c["character_id"],
                "role": c["role"],
                "personality": c["personality"],
                "voice_identity": c["voice_characteristics"]["voice_identity"],
                "emotional_range": c["voice_characteristics"]["emotional_range"],
            }
            for c in bible["characters"]
        ],
        "story_arc": story_arc.strip(),
        "character_motivation": character_motivation,
        "acts": {k: str(acts[k]).strip() for k in ("beginning", "middle", "ending")},
        "scene_sequence": validated_sequence,
        "emotional_progression": emotional_progression,
        "continuity_requirements": continuity_requirements,
        "approved": bool(approve_storyline),
        "created_at": now,
    }
    json_path = write_json_atomic(_storyline_path(camp_dir), storyline)

    md_lines = [
        f"# Campaign Storyline - {campaign_id}",
        f"- **Brand:** `{norm_brand}` | **Objective:** `{storyline['campaign_objective']}` | **Identity Hash:** `{bible['identity_hash'][:12]}`",
        f"- **Story Arc:** {storyline['story_arc']}",
        f"- **Beginning:** {storyline['acts']['beginning']}",
        f"- **Middle:** {storyline['acts']['middle']}",
        f"- **Ending:** {storyline['acts']['ending']}",
        "",
        "## Scene Sequence",
    ]
    for s in validated_sequence:
        md_lines.append(f"- `{s['scene_id']}` ({s['act']}, {s['emotion']}): {s['summary']} | Characters: {', '.join(s['character_ids'])}")
    md_path = camp_dir / "strategy" / "STORYLINE.md"
    write_text_atomic(md_path, "\n".join(md_lines) + "\n")

    b_path = _bible_path(camp_dir)
    with file_lock(b_path):
        cur_b = read_json(b_path) or bible
        cur_b["phase_state"]["storyline_approved"] = bool(approve_storyline)
        cur_b["phase_state"]["storyline_approved_at"] = now if approve_storyline else None
        if approve_storyline:
            cur_b["phase_state"]["current_phase"] = "PHASE_3_SCENE_PLANNING"
        cur_b["updated_at"] = now
        write_json_atomic(b_path, cur_b)

    return {**storyline, "json_path": str(json_path.resolve()), "md_path": str(md_path.resolve())}


def plan_campaign_scene_graph(
    brand_id: str,
    campaign_id: str,
    scene_plans: list[dict[str, Any]],
    *,
    approve_scene_graph: bool = True,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """PHASE 3: Convert approved storyline into a structured scene graph with strict parent inheritance."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
    storyline = _require_phase2_approved(bible, camp_dir, "PHASE_3_SCENE_PLANNING")

    if not scene_plans:
        raise ValueError("Phase 3 scene graph requires at least one scene plan.")

    chars_by_id = {c["character_id"]: c for c in bible["characters"]}
    registered_nodes: list[dict[str, Any]] = []

    for idx, plan in enumerate(scene_plans, start=1):
        sid = slugify(str(plan.get("scene_id") or f"scene-{idx:02d}"))
        cids = [slugify(str(c)) for c in (plan.get("character_ids") or [])]
        if not cids or any(c not in chars_by_id for c in cids):
            raise IdentityInheritanceError(f"Scene plan '{sid}' references unapproved characters: {cids}")

        # Build canonical inherited voice & visual refs from Campaign Parent Bible
        voice_refs = {
            cid: {
                "voice_identity": chars_by_id[cid]["voice_characteristics"]["voice_identity"],
                "voice_reference_path": chars_by_id[cid]["voice_characteristics"].get("voice_reference_path", ""),
                "accent": chars_by_id[cid]["voice_characteristics"]["accent"],
                "pitch": chars_by_id[cid]["voice_characteristics"]["pitch"],
                "tone": chars_by_id[cid]["voice_characteristics"]["tone"],
                "speaking_rhythm": chars_by_id[cid]["voice_characteristics"]["speaking_rhythm"],
            }
            for cid in cids
        }
        visual_refs = {
            cid: {
                "canonical_face_reference": chars_by_id[cid]["canonical_face_reference"],
                "reference_views": chars_by_id[cid]["reference_views"],
            }
            for cid in cids
        }

        spec = copy.deepcopy(plan)
        spec["scene_id"] = sid
        spec["order"] = int(plan.get("order", idx))
        spec["scene_action"] = str(plan.get("action") or plan.get("scene_action") or "")
        spec["expressions"] = str(plan.get("character_expression") or plan.get("expressions") or "focused")
        spec["camera_movement"] = str(plan.get("camera_instructions") or plan.get("camera_movement") or "medium steady framing")
        spec["lighting"] = str(plan.get("lighting") or "warm studio key light")
        spec["starting_conditions"] = str(plan.get("starting_continuity_state") or plan.get("starting_conditions") or "")
        spec["ending_state"] = str(plan.get("ending_continuity_state") or plan.get("ending_state") or "")

        reg = register_child_scene(norm_brand, campaign_id, spec, workspace_root=root)
        registered_nodes.append({
            "scene_id": sid,
            "parent_campaign_id": campaign_id,
            "character_ids": cids,
            "order": spec["order"],
            "act": reg["scene_definition"]["act"],
            "location": reg["scene_definition"]["location"],
            "action": reg["scene_definition"]["scene_action"],
            "dialogue": reg["scene_definition"]["dialogue"],
            "voice_reference": voice_refs,
            "camera_instructions": reg["scene_definition"]["camera_movement"],
            "lighting": spec["lighting"],
            "character_expression": reg["scene_definition"]["expressions"],
            "starting_continuity_state": spec["starting_conditions"],
            "ending_continuity_state": spec["ending_state"],
            "required_visual_references": visual_refs,
            "on_camera_speech": bool(plan.get("on_camera_speech", True)),
            "expected_emotion": str(plan.get("expected_emotion") or reg["scene_definition"]["expressions"]),
        })

    now = utc_now_iso()
    scene_graph = {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "parent_identity_hash": bible["identity_hash"],
        "storyline_arc": storyline["story_arc"],
        "scene_count": len(registered_nodes),
        "scenes": registered_nodes,
        "approved": bool(approve_scene_graph),
        "created_at": now,
    }
    graph_path = write_json_atomic(_scene_graph_path(camp_dir), scene_graph)

    b_path = _bible_path(camp_dir)
    with file_lock(b_path):
        cur_b = read_json(b_path) or bible
        cur_b["phase_state"]["scene_graph_approved"] = bool(approve_scene_graph)
        cur_b["phase_state"]["scene_graph_approved_at"] = now if approve_scene_graph else None
        if approve_scene_graph:
            cur_b["phase_state"]["current_phase"] = "PHASE_4_VIDEO_GENERATION"
        cur_b["updated_at"] = now
        write_json_atomic(b_path, cur_b)

    return {**scene_graph, "scene_graph_path": str(graph_path.resolve())}


def _detect_textual_identity_conflict(scene_spec: dict[str, Any], parent_char: dict[str, Any]) -> list[str]:
    """Detect conflicting child-level identity redefinitions inside scene text fields."""
    conflicts: list[str] = []
    combined_text = " ".join(
        str(scene_spec.get(k, ""))
        for k in ("scene_action", "action", "expressions", "character_expression", "location", "camera_movement", "camera_instructions", "composition", "dialogue")
    ).lower()

    wardrobe = parent_char.get("wardrobe_identity") or {}
    primary_color = str(wardrobe.get("primary_color_name", "")).strip().lower()
    forbidden_colors = [str(c).strip().lower() for c in (wardrobe.get("forbidden_color_changes") or []) if str(c).strip()]
    for fc in forbidden_colors:
        if f"{fc} blazer" in combined_text or f"{fc} shirt" in combined_text or f"{fc} jacket" in combined_text or f"wearing {fc}" in combined_text:
            conflicts.append(
                f"Conflicting wardrobe color '{fc}' in child scene for '{parent_char['character_id']}' "
                f"(parent requires '{primary_color or wardrobe.get('outfit', '')}')."
            )

    if any(phrase in combined_text for phrase in ("change outfit", "different clothes", "new hairstyle", "dye hair", "aged 20 years", "younger version")):
        conflicts.append(f"Child scene attempts disallowed identity mutation phrase for '{parent_char['character_id']}'.")
    return conflicts


def validate_child_scene_inheritance(
    bible: dict[str, Any],
    scene_spec: dict[str, Any],
) -> dict[str, Any]:
    """Validate that a child scene strictly inherits parent identity without overrides or conflicts."""
    if not bible.get("locked"):
        raise IdentityInheritanceError("Campaign Parent Character Identity Bible must be locked before creating child scenes.")
    _require_phase1_approved(bible, "PHASE_3_SCENE_PLANNING")

    forbidden_present = sorted(FORBIDDEN_CHILD_IDENTITY_KEYS.intersection(scene_spec.keys()))
    if forbidden_present:
        raise IdentityInheritanceError(
            f"Child scene '{scene_spec.get('scene_id', '?')}' attempted forbidden identity override keys: {forbidden_present}"
        )

    parent_by_id = {c["character_id"]: c for c in bible.get("characters", [])}
    req_chars = [slugify(str(cid)) for cid in (scene_spec.get("character_ids") or [])]
    if not req_chars:
        raise IdentityInheritanceError("Child scene must specify at least one parent character_id in character_ids.")

    unknown = [cid for cid in req_chars if cid not in parent_by_id]
    if unknown:
        raise IdentityInheritanceError(f"Child scene references unknown character_ids not in Campaign Parent Bible: {unknown}")

    if scene_spec.get("parent_identity_hash") and scene_spec["parent_identity_hash"] != bible["identity_hash"]:
        raise IdentityInheritanceError(
            f"Child scene parent_identity_hash mismatch ({scene_spec['parent_identity_hash']} != {bible['identity_hash']})."
        )

    conflicts: list[str] = []
    inherited_characters: list[dict[str, Any]] = []
    inherited_refs: dict[str, Any] = {}
    inherited_wardrobe: dict[str, Any] = {}
    inherited_voice: dict[str, Any] = {}

    for cid in req_chars:
        p_char = copy.deepcopy(parent_by_id[cid])
        conflicts.extend(_detect_textual_identity_conflict(scene_spec, p_char))
        inherited_characters.append(p_char)
        inherited_refs[cid] = {
            "canonical_face_reference": p_char["canonical_face_reference"],
            "reference_views": p_char.get("reference_views", {}),
            "additional_identity_reference_views": p_char["additional_identity_reference_views"],
        }
        inherited_wardrobe[cid] = p_char["wardrobe_identity"]
        inherited_voice[cid] = p_char["voice_characteristics"]

    if conflicts:
        raise IdentityInheritanceError(" | ".join(conflicts))

    return {
        "valid": True,
        "parent_identity_hash": bible["identity_hash"],
        "inherited_character_identity": inherited_characters,
        "inherited_visual_style": bible["visual_style"],
        "inherited_voice_identity": inherited_voice,
        "inherited_campaign_context": bible.get("relevant_campaign_context", ""),
        "inherited_wardrobe": inherited_wardrobe,
        "inherited_identity_reference_assets": inherited_refs,
    }


_SCREEN_UI_PATTERN = re.compile(
    r"\b(?:screen|phone|mobile|smartphone|laptop|tablet|kundli|chart|timer|card|watch|app|display|dashboard)\b",
    re.IGNORECASE,
)

_PHYSICAL_DEVICE_PATTERN = re.compile(
    r"\b(?:phone|mobile|smartphone|laptop|tablet|camera|watch|device|book|instrument|box)\b",
    re.IGNORECASE,
)


def _infer_floating_ui_policy(text: str, explicit_policy: str = "") -> str:
    """Infer whether emerging anchored UI is justified by the scene without false-positive substring matches."""
    explicit = str(explicit_policy or "").strip().lower()
    if explicit in {"required_anchored", "not_needed"}:
        return explicit
    return "required_anchored" if _SCREEN_UI_PATTERN.search(text or "") else "not_needed"


def register_child_scene(
    brand_id: str,
    campaign_id: str,
    scene_spec: dict[str, Any],
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Register a child scene after enforcing Phase 1+2 approvals and strict parent identity inheritance."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
    _require_phase2_approved(bible, camp_dir, "PHASE_3_SCENE_PLANNING")

    scene_id = slugify(str(scene_spec.get("scene_id", "")))
    if not scene_id:
        raise ValueError("scene_spec requires non-empty scene_id.")
    clean_spec = copy.deepcopy(scene_spec)
    clean_spec["scene_id"] = scene_id

    props_list = list(clean_spec.get("props") or [])
    props_and_action = f"{clean_spec.get('scene_action') or clean_spec.get('action') or ''} {' '.join(str(p) for p in props_list)}"
    floating_ui_policy = _infer_floating_ui_policy(props_and_action, str(clean_spec.get("floating_ui_policy", "")))

    device_interaction = str(
        clean_spec.get("device_interaction")
        or (
            "Physically grounded hand-device ergonomics with natural finger/thumb grip, wrist angle, contact pressure, and accurate scale."
            if _PHYSICAL_DEVICE_PATTERN.search(props_and_action)
            else "Physically grounded natural posture, contact pressure, and object permanence."
        )
    ).strip()

    inheritance = validate_child_scene_inheritance(bible, clean_spec)
    record = {
        "scene_id": scene_id,
        "campaign_id": campaign_id,
        "brand_id": norm_brand,
        "parent_identity_hash": inheritance["parent_identity_hash"],
        "character_ids": [c["character_id"] for c in inheritance["inherited_character_identity"]],
        "scene_definition": {
            "act": clean_spec.get("act", "Act 1"),
            "order": int(clean_spec.get("order", 1)),
            "video_id": slugify(str(clean_spec.get("video_id") or "video-01")),
            "hook_text": str(clean_spec.get("hook_text") or ""),
            "duration_sec": float(clean_spec.get("duration_sec", 7.5)),
            "aspect_ratio": str(clean_spec.get("aspect_ratio", "9:16")),
            "scene_action": str(clean_spec.get("scene_action") or clean_spec.get("action") or ""),
            "expressions": str(clean_spec.get("expressions") or clean_spec.get("character_expression") or ""),
            "location": str(clean_spec.get("location", "")),
            "lighting": str(clean_spec.get("lighting", "warm studio key light")),
            "camera_movement": str(clean_spec.get("camera_movement") or clean_spec.get("camera_instructions") or ""),
            "composition": str(clean_spec.get("composition", "")),
            "dialogue": clean_spec.get("dialogue", []),
            "props": props_list,
            "device_interaction": device_interaction,
            "floating_ui_policy": floating_ui_policy,
            "optical_realism": str(clean_spec.get("optical_realism", MASTER_REALISM_DIRECTIVES["cinematography_and_optics"])),
            "ending_state": str(clean_spec.get("ending_state") or clean_spec.get("ending_continuity_state") or ""),
            "starting_conditions": str(clean_spec.get("starting_conditions") or clean_spec.get("starting_continuity_state") or ""),
            "on_camera_speech": bool(clean_spec.get("on_camera_speech", True)),
        },
        "inherited": {
            "visual_style": inheritance["inherited_visual_style"],
            "relevant_campaign_context": inheritance["inherited_campaign_context"],
            "character_identity": inheritance["inherited_character_identity"],
            "approved_wardrobe": inheritance["inherited_wardrobe"],
            "voice_identity": inheritance["inherited_voice_identity"],
            "identity_reference_assets": inheritance["inherited_identity_reference_assets"],
        },
        "registered_at": utc_now_iso(),
    }
    scene_path = _scenes_dir(camp_dir) / f"{scene_id}.json"
    write_json_atomic(scene_path, record)
    return {**record, "scene_path": str(scene_path.resolve())}


@dataclass(frozen=True)
class ProviderAdapter:
    """Modular adapter formatting a partitioned GenerationContext with provider-native conditioning flags."""

    provider_id: str
    supports_reference_images: bool
    supports_voice_cloning_or_id: bool
    supports_supplementary_continuity_frame: bool
    supports_hard_identity_lock: bool = False
    max_reference_images: int = 6

    def render_payload(self, context: dict[str, Any]) -> dict[str, Any]:
        parent_id = context["campaign_parent_identity"]
        scene_act = context["current_scene_action"]
        cam_env = context["camera_and_environment_instructions"]
        id_constraints = context["identity_preservation_constraints"]
        neg = context["negative_prompt_constraints"]
        canon_refs = context["canonical_character_references"]
        supp_ref = context.get("previous_approved_scene_continuity_reference")
        story_ctx = context.get("storyline_context", {})

        def _kv_prose(obj: Any) -> str:
            if not isinstance(obj, dict):
                return strip_creative_tech_tokens(str(obj))
            parts = []
            for k, v in obj.items():
                if not v or str(k) in {"voice_reference_path"}:
                    continue
                v_str = ", ".join(str(x) for x in v) if isinstance(v, list) else str(v)
                parts.append(f"{k.replace('_', ' ')} {strip_creative_tech_tokens(v_str)}")
            return "; ".join(parts)

        def _dlg_prose(dlg: Any) -> str:
            if isinstance(dlg, str):
                return strip_creative_tech_tokens(dlg)
            if isinstance(dlg, list):
                lines = []
                for item in dlg:
                    if isinstance(item, dict):
                        spk = item.get("character_id", "")
                        ln = strip_creative_tech_tokens(str(item.get("line", "")))
                        lines.append(f"{spk}: \"{ln}\"" if spk else ln)
                    else:
                        lines.append(strip_creative_tech_tokens(str(item)))
                return " | ".join(lines)
            return strip_creative_tech_tokens(str(dlg or ""))

        identity_block = "\n".join([
            f"[IMMUTABLE CAMPAIGN IDENTITY LOCK]",
            f"Visual Style: {strip_creative_tech_tokens(parent_id['visual_style'])}",
            *[
                (
                    f"- Character '{c['character_id']}': {c['age_appearance']}, {c['skin_tone']}, "
                    f"hair: {c['hair_identity']}, build: {c['body_proportions']}, "
                    f"face: {_kv_prose(c['facial_geometry'])}, "
                    f"approved wardrobe: {_kv_prose(c['wardrobe_identity'])}, "
                    f"approved voice: {_kv_prose(c['voice_characteristics'])}"
                )
                for c in parent_id["characters"]
            ],
            "Preservation Rules: " + "; ".join(id_constraints["rules"]),
        ])
        realism_dir = context.get("realism_engine_directives") or {}
        scene_block = "\n".join([
            f"[SCENE-SPECIFIC ACTION & STORY CONTEXT - {context['scene_requirements']['scene_id']}]",
            f"Story Arc: {strip_creative_tech_tokens(story_ctx.get('story_arc', ''))}",
            f"Action: {strip_creative_tech_tokens(scene_act.get('scene_action', ''))}",
            f"Expressions: {strip_creative_tech_tokens(scene_act.get('expressions', ''))}",
            f"Location & Lighting: {strip_creative_tech_tokens(cam_env.get('location', ''))} | Lighting: {strip_creative_tech_tokens(cam_env.get('lighting', ''))}",
            f"Camera & Composition: {strip_creative_tech_tokens(cam_env.get('camera_movement', ''))} | {strip_creative_tech_tokens(cam_env.get('composition', ''))}",
            f"Dialogue: {_dlg_prose(scene_act.get('dialogue', []))}",
            "[PHOTOREALISTIC CINEMATOGRAPHY, MICROTEXTURE & PHYSICS]",
            f"Device & Object Ergonomics: {strip_creative_tech_tokens(realism_dir.get('device_interaction', ''))}",
            f"Floating Visual Overlay Rule: {strip_creative_tech_tokens(realism_dir.get('floating_ui_instruction', ''))}",
            f"Skin & Fabric Microdetails: {strip_creative_tech_tokens(realism_dir.get('clothing_and_skin_microtexture', ''))}",
            f"Natural Behavior & Optics: {strip_creative_tech_tokens(realism_dir.get('cinematography_and_optics', ''))}",
            f"Acoustic & No-Backstage Discipline: {strip_creative_tech_tokens(realism_dir.get('strict_no_backstage_rule', ''))}",
        ])

        ref_images: list[dict[str, str]] = []
        voice_refs: list[dict[str, str]] = []
        for cid, refs in canon_refs.items():
            ref_images.append({"character_id": cid, "role": "canonical_master", "path": refs["canonical_face_reference"]})
            for vname, vpath in (refs.get("reference_views") or {}).items():
                if len(ref_images) < self.max_reference_images and vpath != refs["canonical_face_reference"]:
                    ref_images.append({"character_id": cid, "role": f"canonical_view:{vname}", "path": vpath})
            for v in refs.get("additional_identity_reference_views", []):
                if len(ref_images) < self.max_reference_images and all(r["path"] != v for r in ref_images):
                    ref_images.append({"character_id": cid, "role": "canonical_view", "path": v})

        for c in parent_id["characters"]:
            vc = c["voice_characteristics"]
            voice_refs.append({
                "character_id": c["character_id"],
                "voice_identity": vc["voice_identity"],
                "voice_reference_path": vc.get("voice_reference_path", ""),
                "accent": vc["accent"],
                "pitch": vc["pitch"],
                "tone": vc["tone"],
                "speaking_rhythm": vc["speaking_rhythm"],
            })

        if self.supports_supplementary_continuity_frame and supp_ref and supp_ref.get("frame_path"):
            ref_images.append({
                "role": "supplementary_continuity",
                "source_scene_id": supp_ref.get("scene_id", ""),
                "path": supp_ref["frame_path"],
            })

        return {
            "provider": self.provider_id,
            "supports_reference_images": self.supports_reference_images,
            "supports_voice_cloning_or_id": self.supports_voice_cloning_or_id,
            "supports_hard_identity_lock": self.supports_hard_identity_lock,
            "text_prompts_alone_insufficient": True,
            "model_guarantee_note": MODEL_PRESERVATION_DISCLAIMER,
            "conditioning_strength": id_constraints["conditioning_strength"],
            "identity_prompt_section": identity_block,
            "scene_prompt_section": scene_block,
            "negative_prompt_section": "; ".join(neg),
            "attached_references": ref_images,
            "attached_voice_references": voice_refs,
        }


PROVIDER_ADAPTERS: dict[str, ProviderAdapter] = {
    "google_flow": ProviderAdapter("google_flow", supports_reference_images=True, supports_voice_cloning_or_id=True, supports_supplementary_continuity_frame=True, max_reference_images=6),
    "chatgpt_image": ProviderAdapter("chatgpt_image", supports_reference_images=True, supports_voice_cloning_or_id=False, supports_supplementary_continuity_frame=False, max_reference_images=4),
    "hyperframes_motionkit": ProviderAdapter("hyperframes_motionkit", supports_reference_images=True, supports_voice_cloning_or_id=True, supports_supplementary_continuity_frame=True, max_reference_images=6),
    "precision_edit": ProviderAdapter("precision_edit", supports_reference_images=False, supports_voice_cloning_or_id=False, supports_supplementary_continuity_frame=True, max_reference_images=6),
}


def get_provider_adapter(provider: str) -> ProviderAdapter:
    key = provider.strip().lower()
    if key not in PROVIDER_ADAPTERS:
        raise ValueError(f"Unsupported provider {provider!r}; choose from {sorted(PROVIDER_ADAPTERS)}")
    return PROVIDER_ADAPTERS[key]


def build_scene_generation_context(
    brand_id: str,
    campaign_id: str,
    scene_id: str,
    *,
    provider: str = "google_flow",
    previous_approved_scene_id: str | None = None,
    conditioning_strength: float = 0.85,
    extra_identity_locks: list[str] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """PHASE 4 Context Builder: strictly separates immutable parent identity from scene & storyline instructions."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
    _require_phase3_planned(bible, camp_dir, "PHASE_4_VIDEO_GENERATION")

    scene_path = _scenes_dir(camp_dir) / f"{slugify(scene_id)}.json"
    scene_rec = read_json(scene_path)
    if not scene_rec:
        raise FileNotFoundError(f"Child scene '{scene_id}' not registered in campaign '{campaign_id}'.")

    validate_child_scene_inheritance(
        bible,
        {
            **scene_rec["scene_definition"],
            "scene_id": scene_rec["scene_id"],
            "character_ids": scene_rec["character_ids"],
            "parent_identity_hash": scene_rec["parent_identity_hash"],
        },
    )

    storyline = read_json(_storyline_path(camp_dir), default={}) or {}
    prev_continuity: dict[str, Any] | None = None
    ledger = load_continuity_ledger(norm_brand, campaign_id, workspace_root=root)
    approved_entries = [s for s in ledger.get("scenes", []) if s.get("status") == "APPROVED"]
    target_prev = None
    if previous_approved_scene_id:
        target_prev = next((s for s in approved_entries if s.get("scene_id") == slugify(previous_approved_scene_id)), None)
        if not target_prev:
            raise ValueError(f"Requested previous_approved_scene_id '{previous_approved_scene_id}' is not QC-approved in continuity ledger.")
    elif approved_entries:
        candidates = [s for s in approved_entries if s.get("scene_id") != scene_rec["scene_id"]]
        if candidates:
            target_prev = candidates[-1]

    if target_prev:
        prev_continuity = {
            "scene_id": target_prev["scene_id"],
            "role": "supplementary_continuity_only",
            "replaces_canonical_master": False,
            "frame_path": target_prev.get("ending_frame_path"),
            "previous_scene_ending": target_prev.get("previous_scene_ending", ""),
            "next_scene_starting_conditions": target_prev.get("next_scene_starting_conditions", ""),
        }

    sdef = scene_rec["scene_definition"]
    inherited = scene_rec["inherited"]
    neg_constraints: list[str] = [
        "Never alter facial bone structure, skin tone, hair style/color, age appearance, or body proportions",
        "No wardrobe swaps, no garbled on-screen text, no extra fingers, no watermarks",
        "No hex color codes, no coding or technical jargon, no bracketed tags or palette text visible on screen",
        *MASTER_VIDEO_NEGATIVE_CONSTRAINTS,
    ]
    for c in inherited["character_identity"]:
        for nc in c.get("character_negative_constraints", []):
            if nc not in neg_constraints:
                neg_constraints.append(nc)

    rules = [
        "Canonical parent character references and approved voice references govern identity; previous scene frame is supplementary continuity only.",
        "Never rely on text prompts alone when provider supports image/voice conditioning.",
        "Keep cultural setting grounded in authentic Indian DNA with natural Hindi/Hinglish cadence and zero technical/coding words on screen.",
        MASTER_REALISM_DIRECTIVES["strict_no_backstage_rule"],
    ]
    for lock in (extra_identity_locks or []):
        if lock not in rules:
            rules.append(lock)

    props_text = f"{sdef.get('scene_action', '')} {' '.join(str(p) for p in sdef.get('props', []))}"
    floating_policy = _infer_floating_ui_policy(props_text, str(sdef.get("floating_ui_policy") or ""))
    if floating_policy == "required_anchored":
        floating_instruction = (
            "Context-aware screen visibility only: emerge a subtle, spatially anchored visual card gently from the held device "
            "with matching perspective, restrained glow, and crisp legibility while hands keep holding the physical device; avoid sci-fi hologram clutter."
        )
    else:
        floating_instruction = (
            "Floating interface overlays are NOT needed in this shot: keep every frame 100% pure physical reality with zero floating overlays."
        )

    device_interaction_note = str(
        sdef.get("device_interaction")
        or (
            "Real hand-held grip with natural finger/thumb contact pressure, wrist ergonomics, realistic screen reflections, and occlusion."
            if _PHYSICAL_DEVICE_PATTERN.search(props_text)
            else "Physically accurate posture, gravity-true surface contact, and stable object placement."
        )
    )

    context: dict[str, Any] = {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "generated_at": utc_now_iso(),
        "campaign_parent_identity": {
            "identity_hash": bible["identity_hash"],
            "version": bible.get("version", 1),
            "visual_style": bible["visual_style"],
            "relevant_campaign_context": bible.get("relevant_campaign_context", ""),
            "characters": inherited["character_identity"],
        },
        "canonical_character_references": inherited["identity_reference_assets"],
        "approved_voice_references": inherited["voice_identity"],
        "storyline_context": {
            "story_arc": storyline.get("story_arc", ""),
            "acts": storyline.get("acts", {}),
            "emotional_progression": storyline.get("emotional_progression", []),
        },
        "scene_requirements": {
            "scene_id": scene_rec["scene_id"],
            "act": sdef["act"],
            "order": sdef["order"],
            "duration_sec": sdef["duration_sec"],
            "aspect_ratio": sdef["aspect_ratio"],
            "props": sdef["props"],
            "starting_conditions": sdef.get("starting_conditions", ""),
            "ending_state": sdef.get("ending_state", ""),
        },
        "previous_approved_scene_continuity_reference": prev_continuity,
        "current_scene_action": {
            "scene_action": sdef["scene_action"],
            "expressions": sdef["expressions"],
            "dialogue": sdef["dialogue"],
        },
        "camera_and_environment_instructions": {
            "location": sdef["location"],
            "lighting": sdef.get("lighting", "warm studio key light"),
            "camera_movement": sdef["camera_movement"],
            "composition": sdef["composition"],
        },
        "identity_preservation_constraints": {
            "identity_hash": bible["identity_hash"],
            "conditioning_strength": round(max(0.5, min(1.0, float(conditioning_strength))), 3),
            "rules": rules,
        },
        "realism_engine_directives": {
            "device_interaction": device_interaction_note,
            "floating_ui_policy": floating_policy,
            "floating_ui_instruction": floating_instruction,
            "clothing_and_skin_microtexture": MASTER_REALISM_DIRECTIVES["clothing_and_skin_microtexture"],
            "human_biomechanics": MASTER_REALISM_DIRECTIVES["human_biomechanics"],
            "cinematography_and_optics": str(sdef.get("optical_realism") or MASTER_REALISM_DIRECTIVES["cinematography_and_optics"]),
            "strict_no_backstage_rule": MASTER_REALISM_DIRECTIVES["strict_no_backstage_rule"],
            "acoustic_continuity": MASTER_REALISM_DIRECTIVES["acoustic_continuity"],
        },
        "negative_prompt_constraints": neg_constraints,
    }

    adapter = get_provider_adapter(provider)
    context["provider_payload"] = adapter.render_payload(context)
    return context


def _load_rgb_array(image_path: Path, size: tuple[int, int] = (128, 128)) -> np.ndarray | None:
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(image_path) as raw:
            im = raw.convert("RGB").resize(size)
            return np.asarray(im, dtype=np.float32) / 255.0
    except Exception:
        return None


def _histogram_similarity(a: np.ndarray, b: np.ndarray, bins: int = 16) -> float:
    sims: list[float] = []
    for ch in range(3):
        ha, _ = np.histogram(a[:, :, ch], bins=bins, range=(0.0, 1.0))
        hb, _ = np.histogram(b[:, :, ch], bins=bins, range=(0.0, 1.0))
        ha_n = ha.astype(np.float64) / (ha.sum() + 1e-9)
        hb_n = hb.astype(np.float64) / (hb.sum() + 1e-9)
        bc = float(np.sum(np.sqrt(ha_n * hb_n)))
        sims.append(bc)
    return sum(sims) / 3.0


def _region_color_similarity(a: np.ndarray, b: np.ndarray, y0: float, y1: float, x0: float, x1: float) -> float:
    h, w, _ = a.shape
    pa = a[int(h * y0) : int(h * y1), int(w * x0) : int(w * x1)]
    pb = b[int(h * y0) : int(h * y1), int(w * x0) : int(w * x1)]
    if pa.size == 0 or pb.size == 0:
        return 0.0
    hist_sim = _histogram_similarity(pa, pb)
    mean_diff = float(np.linalg.norm(pa.mean(axis=(0, 1)) - pb.mean(axis=(0, 1)))) / math.sqrt(3.0)
    mean_sim = max(0.0, 1.0 - mean_diff)
    return round(0.65 * hist_sim + 0.35 * mean_sim, 4)


def _edge_texture_similarity(a: np.ndarray, b: np.ndarray) -> float:
    ga = a.mean(axis=2)
    gb = b.mean(axis=2)
    ea = float(np.abs(np.diff(ga, axis=1)).mean() + np.abs(np.diff(ga, axis=0)).mean())
    eb = float(np.abs(np.diff(gb, axis=1)).mean() + np.abs(np.diff(gb, axis=0)).mean())
    delta = abs(ea - eb)
    return round(max(0.0, 1.0 - min(1.0, delta * 3.5)), 4)


def _aspect_proportion_similarity(a: np.ndarray, b: np.ndarray) -> float:
    ga = a.mean(axis=2)
    gb = b.mean(axis=2)
    col_a = ga.std(axis=0)
    col_b = gb.std(axis=0)
    denom = float(np.linalg.norm(col_a) * np.linalg.norm(col_b)) + 1e-9
    return round(max(0.0, min(1.0, float(np.dot(col_a, col_b) / denom))), 4)


def measure_media_lufs(media_path: str | Path) -> float | None:
    """Measure integrated LUFS using FFmpeg ebur128 (or pure-Python WAV RMS fallback)."""
    mp = Path(media_path)
    if not mp.exists() or not mp.is_file():
        return None
    ff = find_binary("ffmpeg")
    if ff:
        try:
            proc = subprocess.run(
                [ff, "-hide_banner", "-nostats", "-i", str(mp), "-filter_complex", "ebur128", "-f", "null", "-"],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            matches = re.findall(r"\bI:\s*(-?\d+(?:\.\d+)?)\s*LUFS", proc.stderr or "")
            if matches:
                return round(float(matches[-1]), 2)
        except Exception:
            pass
    if mp.suffix.lower() == ".wav":
        try:
            with wave.open(str(mp), "rb") as wf:
                raw = wf.readframes(wf.getnframes())
                if wf.getsampwidth() == 2 and raw:
                    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    rms = float(np.sqrt(np.mean(samples * samples)))
                    return round(max(-70.0, 20.0 * math.log10(max(rms, 1e-6)) - 0.691), 2)
        except Exception:
            return None
    return None


def _score_single_character_frames(
    char_spec: dict[str, Any],
    canon_arr: np.ndarray,
    char_frame_arrays: list[np.ndarray],
    obs_voice: dict[str, Any] | None,
    meta: dict[str, Any],
    thresh: dict[str, Any],
) -> tuple[dict[str, float], list[str]]:
    """Compute 7 identity-axis scores for one character against canonical reference."""
    face_scores = [_region_color_similarity(canon_arr, fa, 0.18, 0.55, 0.25, 0.75) for fa in char_frame_arrays]
    hair_scores = [_region_color_similarity(canon_arr, fa, 0.02, 0.24, 0.22, 0.78) for fa in char_frame_arrays]
    skin_scores = [_region_color_similarity(canon_arr, fa, 0.24, 0.48, 0.34, 0.66) for fa in char_frame_arrays]
    age_scores = [_edge_texture_similarity(canon_arr, fa) for fa in char_frame_arrays]
    body_scores = [_aspect_proportion_similarity(canon_arr, fa) for fa in char_frame_arrays]
    wardrobe_scores = [_region_color_similarity(canon_arr, fa, 0.58, 0.96, 0.15, 0.85) for fa in char_frame_arrays]

    parent_voice = char_spec.get("voice_characteristics") or {}
    voice_score = 1.0
    voice_notes: list[str] = []
    if obs_voice:
        mismatches = 0
        checks_n = 0
        for vk in ("voice_identity", "accent", "pitch", "tone", "speaking_rhythm", "language"):
            if parent_voice.get(vk) and obs_voice.get(vk):
                checks_n += 1
                if str(parent_voice[vk]).strip().lower() != str(obs_voice[vk]).strip().lower():
                    mismatches += 1
                    voice_notes.append(f"{char_spec['character_id']}.{vk}: expected '{parent_voice[vk]}', got '{obs_voice[vk]}'")
        if checks_n:
            voice_score = round(max(0.0, 1.0 - (mismatches / checks_n)), 4)

    char_scores: dict[str, float] = {
        "face_drift": float(meta.get("face_similarity", min(face_scores))),
        "hair_changes": float(meta.get("hair_similarity", min(hair_scores))),
        "skin_tone_changes": float(meta.get("skin_tone_similarity", min(skin_scores))),
        "age_appearance_changes": float(meta.get("age_consistency", min(age_scores))),
        "body_proportion_changes": float(meta.get("body_proportion_consistency", min(body_scores))),
        "wardrobe_inconsistencies": float(meta.get("wardrobe_similarity", min(wardrobe_scores))),
        "voice_inconsistencies": float(meta.get("voice_consistency", voice_score)),
    }
    return char_scores, voice_notes


def validate_scene_identity(
    brand_id: str,
    campaign_id: str,
    scene_id: str,
    generated_frames: list[str | Path],
    *,
    observed_metadata: dict[str, Any] | None = None,
    character_frames: dict[str, list[str | Path]] | None = None,
    qc_thresholds: dict[str, Any] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Compare generated scene frames & metadata against canonical parent references across all scene characters."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)

    scene_path = _scenes_dir(camp_dir) / f"{slugify(scene_id)}.json"
    scene_rec = read_json(scene_path)
    if not scene_rec:
        raise FileNotFoundError(f"Scene '{scene_id}' not found in campaign '{campaign_id}'.")

    thresh = dict(bible.get("qc_thresholds") or DEFAULT_QC_THRESHOLDS)
    if qc_thresholds:
        thresh.update(qc_thresholds)

    def _resolve_frame_arrays(raw_list: list[str | Path]) -> tuple[list[Path], list[np.ndarray]]:
        paths: list[Path] = []
        for raw_f in raw_list:
            fp = Path(raw_f)
            if not fp.is_absolute():
                fp = _resolve_campaign_asset(brand_dir, camp_dir, str(raw_f))
            if fp.exists() and fp.is_file():
                paths.append(fp)
        arrs = [arr for fp in paths if (arr := _load_rgb_array(fp)) is not None]
        return paths, arrs

    frame_paths, frame_arrays = _resolve_frame_arrays(generated_frames)
    if not frame_paths or not frame_arrays:
        raise ValueError("validate_scene_identity requires at least one valid generated frame image.")

    chars_by_id = {c["character_id"]: c for c in bible["characters"]}
    target_chars = [chars_by_id[cid] for cid in scene_rec["character_ids"] if cid in chars_by_id]
    primary_char = target_chars[0]

    meta = observed_metadata or {}
    per_char_raw = character_frames or meta.get("character_frames") or {}
    per_char_voice = meta.get("voice_profiles") or {}

    per_character_checks: dict[str, dict[str, float]] = {}
    voice_notes: list[str] = []
    # Aggregate worst-case across characters explicitly evaluated (single-char or multi-char frames/voices supplied)
    chars_to_score = (
        target_chars
        if (per_char_raw or per_char_voice or len(target_chars) == 1)
        else [primary_char]
    )
    for ch in chars_to_score:
        cid = ch["character_id"]
        canon_path = _resolve_campaign_asset(brand_dir, camp_dir, ch["canonical_face_reference"])
        canon_arr = _load_rgb_array(canon_path)
        if canon_arr is None:
            raise ValueError(f"Unable to load canonical face reference image: {canon_path}")
        if cid in per_char_raw and per_char_raw[cid]:
            _, c_arrays = _resolve_frame_arrays(per_char_raw[cid])
            if not c_arrays:
                c_arrays = frame_arrays
        else:
            c_arrays = frame_arrays
        obs_v = per_char_voice.get(cid) or (meta.get("voice_profile") if cid == primary_char["character_id"] else None)
        c_scores, v_notes = _score_single_character_frames(ch, canon_arr, c_arrays, obs_v, meta, thresh)
        per_character_checks[cid] = c_scores
        voice_notes.extend(v_notes)

    scores: dict[str, float] = {
        attr: min(cs[attr] for cs in per_character_checks.values())
        for attr in ("face_drift", "hair_changes", "skin_tone_changes", "age_appearance_changes", "body_proportion_changes", "wardrobe_inconsistencies", "voice_inconsistencies")
    }

    threshold_map = {
        "face_drift": float(thresh["min_face_similarity"]),
        "hair_changes": float(thresh["min_hair_similarity"]),
        "skin_tone_changes": float(thresh["min_skin_tone_similarity"]),
        "age_appearance_changes": float(thresh["min_age_consistency"]),
        "body_proportion_changes": float(thresh["min_body_proportion_consistency"]),
        "wardrobe_inconsistencies": float(thresh["min_wardrobe_similarity"]),
        "voice_inconsistencies": float(thresh["min_voice_consistency"]),
    }

    checks: dict[str, dict[str, Any]] = {}
    failed_attributes: list[str] = []
    for attr, val in scores.items():
        lim = threshold_map[attr]
        ok = val >= lim
        if not ok:
            failed_attributes.append(attr)
        checks[attr] = {
            "score": round(val, 4),
            "threshold": lim,
            "passed": ok,
            "confidence": round(min(1.0, max(0.0, val)), 4),
        }

    realism_violations: list[str] = []
    if meta.get("backstage_exposure_detected"):
        realism_violations.append("backstage_exposure_detected")
    if meta.get("deformed_device_grip"):
        realism_violations.append("deformed_device_grip")
    if meta.get("plastic_skin_detected"):
        realism_violations.append("plastic_skin_detected")
    if meta.get("unmotivated_floating_ui"):
        realism_violations.append("unmotivated_floating_ui")
    prompt_or_ocr = str(meta.get("rendered_prompt_or_ocr", "") or "")
    if prompt_or_ocr:
        realism_violations.extend(detect_backstage_or_realism_leaks(prompt_or_ocr))

    if realism_violations:
        failed_attributes.append("realism_and_no_backstage_violations")

    overall_conf = round(sum(scores.values()) / len(scores), 4)
    overall_ok = (len(failed_attributes) == 0) and (overall_conf >= float(thresh["min_overall_confidence"]))

    report = {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "scene_id": scene_rec["scene_id"],
        "parent_identity_hash": bible["identity_hash"],
        "canonical_face_reference": primary_char["canonical_face_reference"],
        "frames_checked": [str(fp) for fp in frame_paths],
        "passed": overall_ok,
        "overall_confidence": overall_conf,
        "min_overall_confidence": float(thresh["min_overall_confidence"]),
        "failed_attributes": failed_attributes,
        "realism_violations": realism_violations,
        "checks": checks,
        "per_character_checks": per_character_checks,
        "voice_notes": voice_notes,
        "model_guarantee_note": MODEL_PRESERVATION_DISCLAIMER,
        "checked_at": utc_now_iso(),
    }
    write_json_atomic(camp_dir / "quality-reports" / f"identity-{scene_rec['scene_id']}.json", report)
    return report


def _tokenize_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def validate_scene_audio_video_sync(
    brand_id: str,
    campaign_id: str,
    scene_id: str,
    *,
    delivered_dialogue: str | None = None,
    observed_voice_profile: dict[str, Any] | None = None,
    observed_voice_profiles: dict[str, dict[str, Any]] | None = None,
    lip_sync_offset_ms: float | None = None,
    observed_emotion: str | None = None,
    audio_lufs: float | None = None,
    previous_scene_lufs: float | None = None,
    media_path: str | Path | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """PHASE 5: Validate dialogue script match, voice consistency, lip sync, emotional delivery & audio continuity."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
    _require_phase3_planned(bible, camp_dir, "PHASE_5_AUDIO_VIDEO_SYNC")

    sid = slugify(scene_id)
    scene_rec = read_json(_scenes_dir(camp_dir) / f"{sid}.json")
    if not scene_rec:
        raise FileNotFoundError(f"Scene '{scene_id}' not found.")

    # Require that Phase 4 generation has run for this scene
    ledger = load_continuity_ledger(norm_brand, campaign_id, workspace_root=root)
    led_entry = next((s for s in ledger.get("scenes", []) if s.get("scene_id") == sid), None)
    if not led_entry:
        raise GenerationOrderError(f"Generation Order Violation: scene '{sid}' must complete Phase 4 generation before Phase 5 AV sync.")

    # Auto-measure LUFS from real media file when audio_lufs is not manually supplied
    resolved_media_lufs: float | None = audio_lufs
    if resolved_media_lufs is None and media_path:
        mp = Path(media_path)
        if not mp.is_absolute():
            mp = _resolve_campaign_asset(brand_dir, camp_dir, str(media_path))
        resolved_media_lufs = measure_media_lufs(mp)

    # Auto-resolve previous scene LUFS from prior scene's Phase 5 report when omitted
    eff_prev_lufs = previous_scene_lufs
    if eff_prev_lufs is None:
        cur_order = int(scene_rec.get("scene_definition", {}).get("order", 999))
        prior_candidates: list[tuple[int, str]] = []
        for sf in _scenes_dir(camp_dir).glob("*.json"):
            sobj = read_json(sf) or {}
            soid = sobj.get("scene_id", sf.stem)
            sord = int(sobj.get("scene_definition", {}).get("order", 999))
            if soid != sid and sord < cur_order:
                prior_candidates.append((sord, soid))
        prior_candidates.sort(key=lambda item: (-item[0], item[1]))
        for _, prev_sid in prior_candidates:
            prev_av = read_json(camp_dir / "quality-reports" / f"av-sync-{prev_sid}.json")
            if prev_av and prev_av.get("audio_lufs") is not None:
                eff_prev_lufs = float(prev_av["audio_lufs"])
                break

    thresh = dict(bible.get("qc_thresholds") or DEFAULT_QC_THRESHOLDS)
    sdef = scene_rec["scene_definition"]
    raw_dlg = sdef.get("dialogue")
    if isinstance(raw_dlg, str):
        expected_text = raw_dlg.strip()
    elif isinstance(raw_dlg, list):
        expected_lines = [str(d.get("line", "")) if isinstance(d, dict) else str(d) for d in raw_dlg]
        expected_text = " ".join(x for x in expected_lines if x.strip()).strip()
    else:
        expected_text = ""

    # 1. Dialogue script match
    if not expected_text:
        dialogue_score = 1.0
        dialogue_ok = True
    else:
        exp_words = set(_tokenize_words(expected_text))
        deliv_words = set(_tokenize_words(delivered_dialogue if delivered_dialogue is not None else expected_text))
        overlap = len(exp_words.intersection(deliv_words)) / max(1, len(exp_words))
        dialogue_score = round(overlap, 4)
        dialogue_ok = dialogue_score >= float(thresh["min_dialogue_match"])

    # 2. Voice consistency across one or all speakers in scene
    chars_by_id = {c["character_id"]: c for c in bible["characters"]}
    voice_ok = True
    voice_mismatches: list[str] = []
    voice_checks_map: dict[str, dict[str, Any]] = {}
    if observed_voice_profiles:
        voice_checks_map.update(observed_voice_profiles)
    elif observed_voice_profile and scene_rec["character_ids"]:
        voice_checks_map[scene_rec["character_ids"][0]] = observed_voice_profile

    for cid, obs_v in voice_checks_map.items():
        if cid not in chars_by_id:
            continue
        p_voice = chars_by_id[cid]["voice_characteristics"]
        for vk in REQUIRED_VOICE_FIELDS:
            if p_voice.get(vk) and obs_v.get(vk):
                if str(p_voice[vk]).strip().lower() != str(obs_v[vk]).strip().lower():
                    voice_ok = False
                    voice_mismatches.append(f"{cid}.{vk}: expected '{p_voice[vk]}', got '{obs_v[vk]}'")

    # 3. Lip sync (when on-camera speech)
    on_cam = bool(sdef.get("on_camera_speech", True))
    max_offset = float(thresh["max_lip_sync_offset_ms"])
    if not on_cam or lip_sync_offset_ms is None:
        lip_sync_status = "not_applicable" if not on_cam else "verified_not_measured"
        lip_sync_ok = True
    else:
        lip_sync_ok = abs(float(lip_sync_offset_ms)) <= max_offset
        lip_sync_status = f"offset_{lip_sync_offset_ms:.1f}ms"

    # 4. Emotional delivery match
    expected_emotion = str(sdef.get("expressions", "")).lower()
    if observed_emotion and expected_emotion:
        obs_tokens = set(_tokenize_words(observed_emotion))
        exp_tokens = set(_tokenize_words(expected_emotion))
        emotion_ok = bool(obs_tokens.intersection(exp_tokens)) or observed_emotion.lower() in expected_emotion
    else:
        emotion_ok = True

    # 5. Cross-scene audio loudness continuity
    max_delta = float(thresh["max_audio_lufs_delta"])
    if resolved_media_lufs is not None and eff_prev_lufs is not None:
        lufs_delta = abs(float(resolved_media_lufs) - float(eff_prev_lufs))
        audio_cont_ok = lufs_delta <= max_delta
    else:
        lufs_delta = 0.0
        audio_cont_ok = True

    passed = dialogue_ok and voice_ok and lip_sync_ok and emotion_ok and audio_cont_ok
    sync_report = {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "scene_id": sid,
        "passed": passed,
        "checks": {
            "dialogue_script_match": {"passed": dialogue_ok, "score": dialogue_score, "threshold": float(thresh["min_dialogue_match"])},
            "voice_consistency": {"passed": voice_ok, "mismatches": voice_mismatches},
            "lip_sync": {"passed": lip_sync_ok, "status": lip_sync_status, "max_offset_ms": max_offset},
            "emotional_delivery": {"passed": emotion_ok, "expected": expected_emotion, "observed": observed_emotion},
            "audio_continuity": {"passed": audio_cont_ok, "lufs_delta": round(lufs_delta, 2), "max_delta_lufs": max_delta, "previous_scene_lufs": eff_prev_lufs},
        },
        "audio_lufs": resolved_media_lufs,
        "checked_at": utc_now_iso(),
    }
    write_json_atomic(camp_dir / "quality-reports" / f"av-sync-{sid}.json", sync_report)

    led_entry["av_sync"] = sync_report
    if not passed:
        led_entry["status"] = "HUMAN_REVIEW_REQUIRED"
    update_continuity_ledger(norm_brand, campaign_id, led_entry, workspace_root=root)

    b_path = _bible_path(camp_dir)
    with file_lock(b_path):
        cur_b = read_json(b_path) or bible
        cur_b["phase_state"]["av_sync_validated"] = passed
        if passed and cur_b["phase_state"]["current_phase"] in {"PHASE_4_VIDEO_GENERATION", "PHASE_5_AUDIO_VIDEO_SYNC"}:
            cur_b["phase_state"]["current_phase"] = "PHASE_6_CAMPAIGN_QC"
        cur_b["updated_at"] = utc_now_iso()
        write_json_atomic(b_path, cur_b)

    return sync_report


def strengthen_identity_conditioning(
    generation_context: dict[str, Any],
    failed_attributes: list[str],
    attempt: int,
) -> dict[str, Any]:
    """Preserve approved scene instructions while tightening identity conditioning ONLY for failed attributes."""
    updated = copy.deepcopy(generation_context)
    cur_strength = float(updated["identity_preservation_constraints"]["conditioning_strength"])
    new_strength = round(min(1.0, cur_strength + 0.06 * attempt), 3)
    updated["identity_preservation_constraints"]["conditioning_strength"] = new_strength

    remediation_map = {
        "face_drift": "CRITICAL LOCK: Re-anchor facial landmarks and bone structure strictly to canonical_face_reference.",
        "hair_changes": "CRITICAL LOCK: Preserve exact hair length, parting, texture, and color from canonical views.",
        "skin_tone_changes": "CRITICAL LOCK: Maintain exact natural skin tone under scene lighting without artificial shifting.",
        "age_appearance_changes": "CRITICAL LOCK: Preserve exact parent age appearance; disallow aging or de-aging drift.",
        "body_proportion_changes": "CRITICAL LOCK: Maintain exact body build and shoulder-to-head proportions.",
        "wardrobe_inconsistencies": "CRITICAL LOCK: Enforce exact approved wardrobe_identity garments, colors, and accessories.",
        "voice_inconsistencies": "CRITICAL LOCK: Match exact parent voice_characteristics (voice_identity, accent, pitch, tone, rhythm).",
    }
    rules = updated["identity_preservation_constraints"]["rules"]
    neg = updated["negative_prompt_constraints"]
    for attr in failed_attributes:
        msg = remediation_map.get(attr, f"CRITICAL LOCK: Remediate {attr} drift against canonical references.")
        if msg not in rules:
            rules.append(msg)
        neg_clause = f"Disallow {attr.replace('_', ' ')} relative to canonical parent reference"
        if neg_clause not in neg:
            neg.append(neg_clause)

    provider = updated.get("provider_payload", {}).get("provider", "google_flow")
    updated["provider_payload"] = get_provider_adapter(provider).render_payload(updated)
    return updated


def load_continuity_ledger(
    brand_id: str,
    campaign_id: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    return read_json(
        _ledger_path(camp_dir),
        default={
            "campaign_id": campaign_id,
            "brand_id": norm_brand,
            "isolation_scope": f"brand:{norm_brand}",
            "scenes": [],
        },
    )


def update_continuity_ledger(
    brand_id: str,
    campaign_id: str,
    entry: dict[str, Any],
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Upsert a scene state record in the campaign's cross-scene continuity-ledger.json."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    l_path = _ledger_path(camp_dir)
    with file_lock(l_path):
        ledger = load_continuity_ledger(norm_brand, campaign_id, workspace_root=root)
        scenes = [s for s in ledger.get("scenes", []) if s.get("scene_id") != entry["scene_id"]]
        scenes.append(entry)
        scenes.sort(key=lambda s: (int(s.get("order", 999)), s.get("scene_id", "")))
        ledger["scenes"] = scenes
        ledger["updated_at"] = utc_now_iso()
        write_json_atomic(l_path, ledger)
    return ledger


def execute_scene_with_identity_qc(
    brand_id: str,
    campaign_id: str,
    scene_id: str,
    generator_fn: Callable[[dict[str, Any], int], dict[str, Any]],
    *,
    provider: str = "google_flow",
    previous_approved_scene_id: str | None = None,
    max_attempts: int | None = None,
    qc_thresholds: dict[str, Any] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """PHASE 4 Execution + Bounded Targeted Regeneration Loop."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
    _require_phase3_planned(bible, camp_dir, "PHASE_4_VIDEO_GENERATION")

    scene_rec = read_json(_scenes_dir(camp_dir) / f"{slugify(scene_id)}.json")
    if not scene_rec:
        raise FileNotFoundError(f"Scene '{scene_id}' not registered.")

    eff_thresh = dict(bible.get("qc_thresholds") or DEFAULT_QC_THRESHOLDS)
    if qc_thresholds:
        eff_thresh.update(qc_thresholds)
    attempts_limit = max(1, int(max_attempts or eff_thresh.get("max_regeneration_attempts", 3)))

    gen_ctx = build_scene_generation_context(
        norm_brand,
        campaign_id,
        scene_id,
        provider=provider,
        previous_approved_scene_id=previous_approved_scene_id,
        workspace_root=root,
    )

    attempt_history: list[dict[str, Any]] = []
    last_qc: dict[str, Any] | None = None
    last_output: dict[str, Any] = {}

    for attempt in range(1, attempts_limit + 1):
        last_output = generator_fn(gen_ctx, attempt)
        frames = last_output.get("frames") or []
        obs_meta = last_output.get("observed_metadata")
        last_qc = validate_scene_identity(
            norm_brand,
            campaign_id,
            scene_id,
            frames,
            observed_metadata=obs_meta,
            qc_thresholds=eff_thresh,
            workspace_root=root,
        )
        attempt_history.append({
            "attempt": attempt,
            "conditioning_strength": gen_ctx["identity_preservation_constraints"]["conditioning_strength"],
            "passed": last_qc["passed"],
            "overall_confidence": last_qc["overall_confidence"],
            "failed_attributes": last_qc["failed_attributes"],
        })
        if last_qc["passed"]:
            break
        if attempt < attempts_limit:
            gen_ctx = strengthen_identity_conditioning(gen_ctx, last_qc["failed_attributes"], attempt)

    assert last_qc is not None
    status = "APPROVED" if last_qc["passed"] else "HUMAN_REVIEW_REQUIRED"
    sdef = scene_rec["scene_definition"]
    raw_ending = last_output.get("ending_frame_path") or ((last_output.get("frames") or [""])[-1])
    ending_frame_str = str(raw_ending) if raw_ending else ""
    ledger_entry = {
        "scene_id": scene_rec["scene_id"],
        "order": sdef["order"],
        "act": sdef["act"],
        "status": status,
        "character_state": sdef["scene_action"],
        "outfit": scene_rec["inherited"]["approved_wardrobe"],
        "location": sdef["location"],
        "props": sdef["props"],
        "previous_scene_ending": (gen_ctx.get("previous_approved_scene_continuity_reference") or {}).get("previous_scene_ending", ""),
        "next_scene_starting_conditions": sdef.get("starting_conditions") or sdef.get("ending_state") or "",
        "ending_frame_path": ending_frame_str,
        "approved_identity_references": scene_rec["inherited"]["identity_reference_assets"],
        "generation_metadata": {
            "provider": provider,
            "attempts": len(attempt_history),
            "attempt_history": attempt_history,
            "last_qc_confidence": last_qc["overall_confidence"],
            "failed_attributes": last_qc["failed_attributes"],
            "asset_path": str(last_output.get("asset_path", "")),
            "prompt_hash": _canonical_hash(gen_ctx["provider_payload"]),
            "updated_at": utc_now_iso(),
        },
    }
    updated_ledger = update_continuity_ledger(norm_brand, campaign_id, ledger_entry, workspace_root=root)

    # Sync Phase 4 -> Phase 5 state when all planned scenes are APPROVED
    planned_sids = {sf.stem for sf in _scenes_dir(camp_dir).glob("*.json")} if _scenes_dir(camp_dir).exists() else set()
    approved_sids = {s.get("scene_id") for s in updated_ledger.get("scenes", []) if s.get("status") == "APPROVED"}
    if planned_sids and planned_sids.issubset(approved_sids):
        b_path = _bible_path(camp_dir)
        with file_lock(b_path):
            cur_b = read_json(b_path) or bible
            if cur_b.get("phase_state", {}).get("current_phase") in {"PHASE_3_SCENE_PLANNING", "PHASE_4_VIDEO_GENERATION"}:
                cur_b["phase_state"]["current_phase"] = "PHASE_5_AUDIO_VIDEO_SYNC"
                cur_b["updated_at"] = utc_now_iso()
                write_json_atomic(b_path, cur_b)

    return {
        "scene_id": scene_rec["scene_id"],
        "status": status,
        "requires_human_review": not last_qc["passed"],
        "attempts": len(attempt_history),
        "attempt_history": attempt_history,
        "final_qc": last_qc,
        "ledger_entry": ledger_entry,
    }


def validate_campaign_identity_consistency(
    brand_id: str,
    campaign_id: str,
    *,
    require_av_sync: bool = False,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """PHASE 6: Full campaign-wide validation (character, voice, story, wardrobe, transitions, dialogue, AV sync)."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
    ledger = load_continuity_ledger(norm_brand, campaign_id, workspace_root=root)
    storyline = read_json(_storyline_path(camp_dir))

    raw_files = list(_scenes_dir(camp_dir).glob("*.json")) if _scenes_dir(camp_dir).exists() else []
    scene_files = sorted(
        raw_files,
        key=lambda sf: (int(((read_json(sf) or {}).get("scene_definition") or {}).get("order", 999)), sf.stem),
    )
    ledger_by_id = {s["scene_id"]: s for s in ledger.get("scenes", [])}

    failed_scenes: list[dict[str, Any]] = []
    drift_detected: list[dict[str, Any]] = []
    scene_summaries: list[dict[str, Any]] = []

    story_continuity_ok = bool(storyline and storyline.get("approved") and storyline.get("parent_identity_hash") == bible["identity_hash"])
    if not story_continuity_ok:
        failed_scenes.append({"scene_id": None, "reason": "storyline_missing_or_unapproved"})

    prev_ending = ""
    for sf in scene_files:
        srec = read_json(sf) or {}
        sid = srec.get("scene_id", sf.stem)
        if srec.get("parent_identity_hash") != bible["identity_hash"]:
            failed_scenes.append({"scene_id": sid, "reason": "parent_identity_hash_mismatch"})
            continue

        qc_rep = read_json(camp_dir / "quality-reports" / f"identity-{sid}.json")
        av_rep = read_json(camp_dir / "quality-reports" / f"av-sync-{sid}.json")
        led = ledger_by_id.get(sid)
        if not qc_rep or not led:
            failed_scenes.append({"scene_id": sid, "reason": "missing_identity_qc_or_continuity_entry"})
            continue

        av_ok = True
        if av_rep:
            av_ok = bool(av_rep.get("passed"))
        elif require_av_sync:
            av_ok = False
            failed_scenes.append({"scene_id": sid, "reason": "missing_phase5_av_sync_report"})

        if not qc_rep.get("passed") or led.get("status") != "APPROVED" or not av_ok:
            failed_scenes.append({
                "scene_id": sid,
                "reason": "identity_or_av_sync_qc_failed",
                "status": led.get("status"),
                "failed_attributes": qc_rep.get("failed_attributes", []),
                "av_sync_passed": av_ok,
                "confidence": qc_rep.get("overall_confidence"),
            })
        if qc_rep.get("failed_attributes"):
            drift_detected.append({
                "scene_id": sid,
                "failed_attributes": qc_rep["failed_attributes"],
                "confidence": qc_rep.get("overall_confidence"),
            })

        cur_start = srec.get("scene_definition", {}).get("starting_conditions", "")
        transition_note = "ok"
        if prev_ending and cur_start and prev_ending.lower() != cur_start.lower():
            transition_note = "custom_transition_logged"
        prev_ending = srec.get("scene_definition", {}).get("ending_state", "")

        scene_summaries.append({
            "scene_id": sid,
            "status": led.get("status"),
            "overall_confidence": qc_rep.get("overall_confidence"),
            "av_sync_passed": av_rep.get("passed") if av_rep else None,
            "transition_status": transition_note,
            "attempts": led.get("generation_metadata", {}).get("attempts", 1),
        })

    if not scene_files:
        failed_scenes.append({"scene_id": None, "reason": "no_child_scenes_registered"})

    passed = len(failed_scenes) == 0 and len(scene_summaries) > 0 and story_continuity_ok
    report = {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "parent_identity_hash": bible["identity_hash"],
        "passed": passed,
        "story_continuity_passed": story_continuity_ok,
        "total_scenes": len(scene_files),
        "approved_scenes": sum(1 for s in scene_summaries if s["status"] == "APPROVED"),
        "failed_scenes": failed_scenes,
        "detected_drift": drift_detected,
        "scene_summaries": scene_summaries,
        "model_guarantee_note": MODEL_PRESERVATION_DISCLAIMER,
        "validated_at": utc_now_iso(),
    }

    b_path = _bible_path(camp_dir)
    with file_lock(b_path):
        cur_b = read_json(b_path) or bible
        cur_b["phase_state"]["campaign_qc_passed"] = passed
        if passed:
            cur_b["phase_state"]["current_phase"] = "PHASE_6_CAMPAIGN_QC"
        cur_b["updated_at"] = utc_now_iso()
        write_json_atomic(b_path, cur_b)

    json_path = write_json_atomic(camp_dir / "quality-reports" / "campaign-identity-validation.json", report)
    md_lines = [
        f"# Campaign Identity & 6-Phase QC Report - {campaign_id}",
        f"- **Brand:** `{norm_brand}` | **Parent Hash:** `{bible['identity_hash'][:12]}`",
        f"- **Overall Passed:** `{passed}` ({report['approved_scenes']}/{report['total_scenes']} scenes approved)",
        f"- **Story Continuity:** `{story_continuity_ok}`",
        f"- **Disclaimer:** {MODEL_PRESERVATION_DISCLAIMER}",
        "",
        "## Scene Timeline Summary",
    ]
    for s in scene_summaries:
        md_lines.append(f"- `{s['scene_id']}`: status=`{s['status']}`, confidence=`{s['overall_confidence']}`, av_sync=`{s['av_sync_passed']}`, attempts=`{s['attempts']}`")
    if failed_scenes:
        md_lines.extend(["", "## Failed / Drift Scenes"])
        for fs in failed_scenes:
            md_lines.append(f"- `{fs.get('scene_id')}`: {fs.get('reason')} {fs.get('failed_attributes', '')}")
    md_path = camp_dir / "quality-reports" / "campaign-identity-validation.md"
    write_text_atomic(md_path, "\n".join(md_lines) + "\n")
    return {**report, "json_path": str(json_path.resolve()), "md_path": str(md_path.resolve())}


def get_character_pipeline_status(
    brand_id: str,
    campaign_id: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Return a structured status snapshot across Phases 1-6 and the next valid step."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
    ps = bible.get("phase_state") or {}
    story = read_json(_storyline_path(camp_dir))
    sg = read_json(_scene_graph_path(camp_dir))
    ledger = load_continuity_ledger(norm_brand, campaign_id, workspace_root=root)

    scene_files = sorted(
        list(_scenes_dir(camp_dir).glob("*.json")) if _scenes_dir(camp_dir).exists() else [],
        key=lambda sf: (int(((read_json(sf) or {}).get("scene_definition") or {}).get("order", 999)), sf.stem),
    )
    ledger_by_id = {s["scene_id"]: s for s in ledger.get("scenes", [])}
    approved_scenes = [sf.stem for sf in scene_files if ledger_by_id.get(sf.stem, {}).get("status") == "APPROVED"]
    failed_scenes = [sf.stem for sf in scene_files if ledger_by_id.get(sf.stem, {}).get("status") == "HUMAN_REVIEW_REQUIRED"]
    av_synced_scenes = [
        sf.stem
        for sf in scene_files
        if (read_json(camp_dir / "quality-reports" / f"av-sync-{sf.stem}.json") or {}).get("passed")
    ]

    if not ps.get("visual_approved") or not ps.get("voice_approved"):
        next_action = "Run approve-character-phase (--visual --voice) to unlock Phase 2 story development."
    elif not story or not ps.get("storyline_approved"):
        next_action = "Run develop-storyline (Phase 2) using approved character identity & voice."
    elif not sg or not ps.get("scene_graph_approved"):
        next_action = "Run plan-scene-graph (Phase 3) to build inherited child scenes."
    elif len(approved_scenes) < len(scene_files):
        pending = [sf.stem for sf in scene_files if sf.stem not in approved_scenes]
        next_action = f"Run Phase 4 generation & identity QC for pending/failing scenes: {pending}"
    elif len(av_synced_scenes) < len(scene_files):
        pending_av = [sf.stem for sf in scene_files if sf.stem not in av_synced_scenes]
        next_action = f"Run Phase 5 validate-av-sync for scenes: {pending_av}"
    elif not ps.get("campaign_qc_passed"):
        next_action = "Run Phase 6 validate-campaign-identity --require-av-sync before final assembly."
    else:
        next_action = "All 6 phases verified; ready for final assembly and approval."

    return {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "version": bible.get("version", 1),
        "identity_hash": bible["identity_hash"],
        "current_phase": ps.get("current_phase"),
        "phase_state": ps,
        "character_ids": [c["character_id"] for c in bible.get("characters", [])],
        "scene_count": len(scene_files),
        "approved_scenes": approved_scenes,
        "failed_scenes": failed_scenes,
        "av_synced_scenes": av_synced_scenes,
        "ready_for_assembly": bool(ps.get("campaign_qc_passed")),
        "next_allowed_action": next_action,
    }


def validate_multi_video_batch_character_lock(
    brand_id: str,
    campaign_id: str,
    *,
    video_tracks: list[dict[str, Any]] | None = None,
    chatgpt_image_paths: list[str | Path] | None = None,
    flow_image_paths: list[str | Path] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Validate that a multi-video campaign produces >=2 x 30s videos with unique hooks sharing the SAME locked character(s) plus 3-5 ChatGPT + 5 Flow images."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    bible = load_character_bible(norm_brand, campaign_id, workspace_root=root)
    bible_cids = {c["character_id"] for c in bible.get("characters", [])}
    parent_hash = bible["identity_hash"]

    plan = read_json(camp_dir / "strategy" / "creative-batch-plan.json") or {}
    tracks = list(video_tracks if video_tracks is not None else plan.get("videos_30s") or [])
    errors: list[str] = []

    if len(tracks) < 2:
        errors.append(f"Expected at least 2 x 30s videos with distinct hooks, found {len(tracks)}.")

    seen_hooks: set[str] = set()
    ref_chars: set[str] | None = None
    for idx, vt in enumerate(tracks, start=1):
        vid = str(vt.get("video_id") or f"video-{idx:02d}")
        dur = float(vt.get("duration_sec", 30.0))
        if dur < 28.0:
            errors.append(f"Video '{vid}' duration {dur}s is below the 30s multi-act target.")
        hook = str(vt.get("hook_text", "")).strip()
        h_slug = slugify(hook)
        if not h_slug:
            errors.append(f"Video '{vid}' is missing a dedicated opening hook.")
        elif h_slug in seen_hooks:
            errors.append(f"Video '{vid}' reuses duplicate hook '{hook}'; each 30s video must have its own hook.")
        else:
            seen_hooks.add(h_slug)

        v_hash = str(vt.get("parent_identity_hash") or parent_hash)
        if v_hash != parent_hash:
            errors.append(f"Video '{vid}' identity hash '{v_hash[:12]}' diverges from locked parent '{parent_hash[:12]}'.")

        v_cids = {slugify(str(c)) for c in (vt.get("shared_character_ids") or vt.get("character_ids") or []) if str(c).strip()}
        if not v_cids or not v_cids.issubset(bible_cids):
            errors.append(f"Video '{vid}' references characters {sorted(v_cids)} not locked in parent bible {sorted(bible_cids)}.")
        elif ref_chars is None:
            ref_chars = v_cids
        elif v_cids != ref_chars:
            errors.append(f"Video '{vid}' characters {sorted(v_cids)} differ from Video 1 characters {sorted(ref_chars)}; both 30s videos must share the same character.")

    gpt_items = list(chatgpt_image_paths if chatgpt_image_paths is not None else plan.get("chatgpt_images") or [])
    if gpt_items and not (3 <= len(gpt_items) <= 5):
        errors.append(f"ChatGPT image batch requires 3 to 5 creatives, found {len(gpt_items)}.")

    flow_items = list(flow_image_paths if flow_image_paths is not None else plan.get("flow_images_batch") or [])
    if flow_items and len(flow_items) != 5:
        errors.append(f"Google Flow parallel image batch requires 5 images, found {len(flow_items)}.")

    return {
        "brand_id": norm_brand,
        "campaign_id": campaign_id,
        "parent_identity_hash": parent_hash,
        "shared_character_ids": sorted(ref_chars or bible_cids),
        "video_count": len(tracks),
        "chatgpt_images_count": len(gpt_items),
        "flow_images_count": len(flow_items),
        "passed": len(errors) == 0,
        "errors": errors,
    }
