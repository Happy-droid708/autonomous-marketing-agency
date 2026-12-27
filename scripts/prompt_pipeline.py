"""Hierarchical Prompt Intelligence, Lock System, Google Flow Compiler, QC & Versioning Pipeline."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import (
    detect_backstage_or_realism_leaks,
    detect_creative_tech_leaks,
    file_lock,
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
from character_identity import (
    MASTER_REALISM_DIRECTIVES,
    MASTER_VIDEO_NEGATIVE_CONSTRAINTS,
    MODEL_PRESERVATION_DISCLAIMER,
)
from content_ops import _markdown_to_plain_text
from validation.schema_validator import SCHEMAS_DIR, validate_against_schema


QC_DIMENSIONS: tuple[str, ...] = (
    "character_identity_consistency",
    "product_accuracy",
    "narrative_coherence",
    "scene_continuity",
    "dialogue_naturalness",
    "camera_feasibility",
    "lighting_consistency",
    "brand_integration",
    "cta_clarity",
    "prompt_contradictions",
    "flow_compatibility",
)

CRITICAL_QC_DIMENSIONS: frozenset[str] = frozenset({
    "character_identity_consistency",
    "product_accuracy",
    "scene_continuity",
    "prompt_contradictions",
    "flow_compatibility",
})

WORKFLOW_STEP_NAMES: tuple[str, ...] = (
    "STEP 1: Analyze campaign brief",
    "STEP 2: Generate campaign parent prompt",
    "STEP 3: Generate story parent prompt",
    "STEP 4: Generate character prompts",
    "STEP 5: Generate character reference images",
    "STEP 6: Generate product identity prompts and references",
    "STEP 7: Generate complete storyline",
    "STEP 8: Break storyline into scenes",
    "STEP 9: Generate scene child prompts",
    "STEP 10: Compile child prompts into Flow instructions",
    "STEP 11: Run automated consistency and quality checks",
    "STEP 12: Present complete script for review",
    "STEP 13: Enable individual scene regeneration",
    "STEP 14: Enable selective parent-to-child propagation",
    "STEP 15: Export production-ready Flow prompts and script",
)

_CONTRADICTION_PAIRS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("camera_motion", ("locked static tripod", "completely still camera", "static tripod"), ("rapid whip pan", "handheld shaky sprint", "fast FPV drone")),
    ("lighting_time", ("bright midday sun", "harsh noon daylight", "sunny afternoon"), ("pitch dark midnight", "dark candlelit night", "moonlit darkness")),
    ("setting_shift", ("indoor living room", "indoor study desk", "inside modern studio"), ("open desert dunes", "crowded outdoor highway", "rainy mountain cliff")),
)

_TECH_SANITIZE_MAP: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:ai|llm|gpt)\b", re.IGNORECASE), "smart"),
    (re.compile(r"\b(?:api|sdk|backend|frontend|database|pipeline|metadata|payload|json|html|css|localhost)\b", re.IGNORECASE), "system"),
    (re.compile(r"\b(?:ui|ux|viewport)\b", re.IGNORECASE), "screen view"),
    (re.compile(r"\b(?:lufs|fps)\b", re.IGNORECASE), "balanced"),
    (re.compile(r"\b(?:ephemeris|algorithm)\b", re.IGNORECASE), "astronomical calculation"),
    (re.compile(r"\b(?:tofu|mofu|bofu)\b", re.IGNORECASE), "story beat"),
)


def _canonical_hash(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _hex_to_color_name(hex_code: str) -> str:
    """Convert a #RRGGBB hex code into descriptive plain color prose without hex literals."""
    raw = hex_code.lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) < 6:
        return "warm neutral"
    try:
        r, g, b = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    except ValueError:
        return "warm neutral"
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    if max(r, g, b) - min(r, g, b) < 22:
        if lum < 0.2:
            return "deep charcoal black"
        if lum > 0.85:
            return "warm ivory cream"
        return "soft slate grey"
    if r >= g and r >= b:
        if g > 140 and b < 110:
            return "warm burnished gold" if lum < 0.72 else "soft amber cream"
        return "deep crimson" if lum < 0.45 else "warm terracotta coral"
    if b >= r and b >= g:
        return "deep midnight indigo" if lum < 0.35 else "calm twilight blue"
    return "deep emerald green" if lum < 0.45 else "fresh sage green"


def _sanitize_visual_prose(text: str) -> str:
    """Convert hex codes and technical tokens into clean plain-language visual prose."""
    out = re.sub(r"#[0-9a-fA-F]{3,8}\b", lambda m: _hex_to_color_name(m.group(0)), str(text or ""))
    for pat, repl in _TECH_SANITIZE_MAP:
        out = pat.sub(repl, out)
    out = re.sub(r"\b([a-z]{2,})_([a-z0-9_]{2,})\b", lambda m: f"{m.group(1)} {m.group(2).replace('_', ' ')}", out)
    out = strip_creative_tech_tokens(out)
    return re.sub(r"\s{2,}", " ", out).strip()


def _pipeline_dir(camp_dir: Path) -> Path:
    return camp_dir / "prompts" / "flow-pipeline"


def _pipeline_path(camp_dir: Path) -> Path:
    return _pipeline_dir(camp_dir) / "prompt-pipeline.json"


def _load_pipeline(brand_id: str, campaign_id: str, workspace_root: str | Path | None = None) -> tuple[Path, Path, Path, dict[str, Any]]:
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    p_path = _pipeline_path(camp_dir)
    data = read_json(p_path)
    if not data:
        raise FileNotFoundError(f"Prompt pipeline not initialized for brand '{norm_brand}', campaign '{campaign_id}'.")
    if data.get("brand_id") != norm_brand:
        raise PermissionError(f"Brand isolation violation: pipeline belongs to '{data.get('brand_id')}', not '{norm_brand}'.")
    return root, brand_dir, camp_dir, data


def _save_pipeline(camp_dir: Path, data: dict[str, Any]) -> Path:
    data["updated_at"] = utc_now_iso()
    schema_path = SCHEMAS_DIR / "prompt-pipeline.schema.json"
    if schema_path.exists():
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        errs = validate_against_schema(data, schema)
        if errs:
            raise ValueError(f"Prompt pipeline schema validation failed: {errs[:5]}")
    p_path = _pipeline_path(camp_dir)
    with file_lock(p_path):
        write_json_atomic(p_path, data)
    return p_path


def _snapshot_version(entity: dict[str, Any], reason: str, snapshot_keys: tuple[str, ...]) -> None:
    """Record current state into entity['history'] and increment entity['version']."""
    hist = entity.setdefault("history", [])
    cur_ver = int(entity.get("version", 1))
    snap = {k: copy.deepcopy(entity[k]) for k in snapshot_keys if k in entity}
    hist.append({
        "version": cur_ver,
        "timestamp": utc_now_iso(),
        "reason": reason,
        "snapshot": snap,
    })
    entity["version"] = cur_ver + 1


def _palette_words(brand: dict[str, Any], theme: dict[str, Any]) -> str:
    raw_colors: list[str] = []
    for bucket in ("primary", "secondary", "accent"):
        vals = (brand.get("colours") or {}).get(bucket) or []
        raw_colors.extend(str(v) for v in vals if v)
    for k in ("primary", "accent", "bg"):
        val = (theme.get("colors") or {}).get(k)
        if val:
            raw_colors.append(str(val))
    names: list[str] = []
    for c in raw_colors:
        word = _hex_to_color_name(c) if c.startswith("#") else _sanitize_visual_prose(c)
        if word and word not in names:
            names.append(word)
    return ", ".join(names[:4]) if names else "deep midnight indigo, warm gold, soft ivory cream"


def _discover_brand_references(brand_dir: Path, camp_dir: Path, explicit_refs: list[str] | None = None) -> dict[str, list[str]]:
    """Collect verified local reference image/video/character/product paths strictly within brand_dir."""
    imgs: list[str] = []
    vids: list[str] = []
    chars: dict[str, list[str]] = {}
    prods: list[str] = []

    def _add_file(p: Path, bucket: list[str]) -> None:
        rp = p.resolve()
        if not rp.exists() or not rp.is_file() or not rp.is_relative_to(brand_dir.resolve()):
            return
        s = str(rp)
        if s not in bucket:
            bucket.append(s)

    for raw in (explicit_refs or []):
        cand = Path(raw)
        if not cand.is_absolute():
            cand = (camp_dir / raw) if (camp_dir / raw).exists() else (brand_dir / raw)
        if cand.exists():
            ext = cand.suffix.lower()
            if ext in {".mp4", ".mov", ".webm", ".mkv"}:
                _add_file(cand, vids)
            elif ext in {".png", ".jpg", ".jpeg", ".webp"}:
                _add_file(cand, imgs)
                if "product" in cand.name.lower():
                    _add_file(cand, prods)

    for folder in (
        brand_dir / "references" / "images",
        brand_dir / "references" / "user-supplied" / "images",
        brand_dir / "approved-assets",
        camp_dir / "references",
    ):
        if folder.exists():
            for fp in sorted(folder.rglob("*")):
                if fp.is_file() and fp.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                    if "characters" in fp.parts:
                        continue
                    _add_file(fp, imgs)
                    if any(tok in fp.name.lower() for tok in ("product", "stone", "ring", "bottle", "screen", "app")):
                        _add_file(fp, prods)

    for folder in (brand_dir / "references" / "videos", brand_dir / "references" / "user-supplied" / "videos"):
        if folder.exists():
            for fp in sorted(folder.rglob("*")):
                if fp.is_file() and fp.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}:
                    _add_file(fp, vids)

    char_root = brand_dir / "references" / "characters"
    if char_root.exists():
        for cdir in sorted(char_root.iterdir()):
            if cdir.is_dir():
                cfiles = [str(p.resolve()) for p in sorted(cdir.glob("*.png")) if p.is_file()]
                if cfiles:
                    chars[cdir.name] = cfiles

    return {"images": imgs, "videos": vids, "characters": chars, "products": prods}


def build_brief_fact_ledger(raw: dict[str, Any], brand: dict[str, Any], memory: dict[str, Any], theme: dict[str, Any], dna: dict[str, Any], inferred_defaults: list[str]) -> dict[str, Any]:
    """Track where campaign facts came from so creative inference is never mistaken for verified product truth."""
    identity = brand.get("identity") or {}
    products = brand.get("products") or []
    first_product = products[0] if products and isinstance(products[0], dict) else {}
    sources = {
        "brand_name": ("user_supplied", "brief.brand_name") if raw.get("brand_name") else ("brand_record", "brand.json"),
        "product_service": ("user_supplied", "brief.product_service") if raw.get("product_service") else (("brand_record", "brand.json:products[0]") if first_product.get("name") else ("inferred", "brand industry/sub_niche fallback")),
        "product_details": ("user_supplied", "brief.product_details") if raw.get("product_details") else (("brand_record", "brand.json:products[0].description") if first_product.get("description") else (("brand_record", "brand.json:identity.value_proposition") if identity.get("value_proposition") else ("inferred", "product name fallback"))),
        "campaign_objective": ("user_supplied", "brief.campaign_objective") if raw.get("campaign_objective") or raw.get("objective") else ("inferred", "objective default"),
        "target_audience": ("user_supplied", "brief.target_audience") if raw.get("target_audience") else (("brand_memory", "brand-memory.json") if memory.get("audience_segments") else ("inferred", "generic audience fallback")),
        "content_style": ("user_supplied", "brief.content_style") if raw.get("content_style") else (("reference_analysis", "video-style-dna.json") if dna.get("primary_recommended_style") else (("brand_theme", "brand-theme.json") if theme.get("style") else ("inferred", "default creative style"))),
        "platform": ("user_supplied", "brief.platform") if raw.get("platform") else ("inferred", "default platform"),
        "duration_sec": ("user_supplied", "brief.duration_sec") if raw.get("duration_sec") else ("inferred", "30-second default"),
        "cta": ("user_supplied", "brief.cta") if raw.get("cta") else ("inferred", "brand-name CTA default"),
    }
    ledger = []
    for field, (source_type, source_ref) in sources.items():
        ledger.append({
            "field": field,
            "value": raw.get(field) if raw.get(field) is not None else None,
            "source_type": source_type,
            "source_ref": source_ref,
            "confidence": "high" if source_type in {"user_supplied", "brand_record"} else ("medium" if source_type in {"brand_memory", "brand_theme", "reference_analysis"} else "low"),
            "is_product_claim": field in {"product_service", "product_details"},
        })
    return {
        "fact_ledger": ledger,
        "assumptions": [{"field": key, "reason": "Value supplied by a conservative workflow default; confirm before making a factual claim."} for key in inferred_defaults],
        "unknowns": [row["field"] for row in ledger if row["source_type"] == "inferred"],
        "approval_gates": ["Confirm product facts and regulated/quantified claims before publishing.", "Approve final creative direction and generated assets before external use."],
    }


def validate_prompt_contract(pipeline: dict[str, Any]) -> dict[str, Any]:
    """Deterministic structural checks; this does not claim semantic or visual verification."""
    issues: list[dict[str, str]] = []
    scenes = pipeline.get("scenes") or []
    brief = pipeline.get("brief") or {}
    expected_duration = float(brief.get("duration_sec") or 0)
    actual_duration = round(sum(float(scene.get("duration_sec") or 0) for scene in scenes), 2)
    if expected_duration and abs(expected_duration - actual_duration) > 0.15:
        issues.append({"check": "runtime_reconciliation", "severity": "critical", "detail": f"Scene total {actual_duration}s does not match brief {expected_duration}s."})
    lock_sets = pipeline.get("locks") or {}
    for scene in scenes:
        sid = str(scene.get("scene_id") or "unknown")
        refs = scene.get("lock_refs") or {}
        for lid in refs.get("character_locks") or []:
            if lid not in (lock_sets.get("characters") or {}):
                issues.append({"check": "character_lock_reference", "severity": "critical", "detail": f"{sid} references missing lock {lid}."})
        for lid in refs.get("product_locks") or []:
            if lid not in (lock_sets.get("products") or {}):
                issues.append({"check": "product_lock_reference", "severity": "critical", "detail": f"{sid} references missing lock {lid}."})
        compiled = scene.get("compiled_flow_prompt") or {}
        if not str(compiled.get("prompt_text") or "").strip():
            issues.append({"check": "compiled_prompt_present", "severity": "critical", "detail": f"{sid} has no compiled Flow prompt."})
        if not scene.get("inherited_from", {}).get("campaign_parent_version") or not scene.get("inherited_from", {}).get("story_parent_version"):
            issues.append({"check": "parent_version_snapshot", "severity": "critical", "detail": f"{sid} is missing parent version snapshots."})
    return {
        "passed": not any(item["severity"] == "critical" for item in issues),
        "scope": "structural_only_not_semantic_or_visual",
        "scene_count": len(scenes),
        "expected_duration_sec": expected_duration,
        "actual_duration_sec": actual_duration,
        "issues": issues,
    }


def interpret_campaign_brief(
    brand_id: str,
    brief_input: str | dict[str, Any],
    *,
    campaign_id: str | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """STEP 1: ChatGPT Prompt Intelligence Layer converting conversational or partial briefs into structured specs + defaults."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand = read_json(brand_dir / "brand.json")
    if not brand:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    mem = read_json(brand_dir / "memory" / "brand-memory.json", default={}) or {}
    theme = read_json(brand_dir / "references" / "intel" / "brand-theme.json", default={}) or {}
    dna = read_json(brand_dir / "references" / "intel" / "video-style-dna.json", default={}) or {}
    char_reg = read_json(brand_dir / "references" / "character-registry.json", default={}) or {}

    if isinstance(brief_input, str):
        raw_text = brief_input.strip()
        raw: dict[str, Any] = {"raw_brief_text": raw_text}
        lower = raw_text.lower()
        if "youtube" in lower or "16:9" in lower:
            raw["platform"] = "youtube-16x9"
        elif "short" in lower:
            raw["platform"] = "youtube-shorts"
        elif "reel" in lower or "instagram" in lower or "meta" in lower:
            raw["platform"] = "instagram-reels"
        dur_match = re.search(r"(\d{1,3})\s*(?:s|sec|second|seconds)\b", lower)
        if dur_match:
            raw["duration_sec"] = float(dur_match.group(1))
        cta_match = re.search(r"(?:cta|call to action)\s*[:\-]\s*([^\n.;]+)", raw_text, re.IGNORECASE)
        if cta_match:
            raw["cta"] = cta_match.group(1).strip()
        aud_match = re.search(r"(?:audience|for)\s*[:\-]\s*([^\n.;]+)", raw_text, re.IGNORECASE)
        if aud_match:
            raw["target_audience"] = aud_match.group(1).strip()
    else:
        raw = copy.deepcopy(brief_input or {})
        raw_text = str(raw.get("raw_brief_text") or raw.get("notes") or "").strip()

    brand_name = str(raw.get("brand_name") or brand.get("brand_name") or norm_brand).strip()
    identity = brand.get("identity") or {}
    products_list = brand.get("products") or []
    first_prod = products_list[0] if products_list and isinstance(products_list[0], dict) else {}

    inferred_defaults: list[str] = []

    def _pick(key: str, fallback: Any) -> Any:
        val = raw.get(key)
        if val is None or (isinstance(val, str) and not val.strip()):
            inferred_defaults.append(key)
            return fallback
        return val

    product_service = str(_pick(
        "product_service",
        first_prod.get("name") or brand.get("sub_niche") or brand.get("industry") or f"{brand_name} flagship offering",
    )).strip()
    campaign_objective = str(_pick(
        "campaign_objective",
        raw.get("objective") or f"Drive qualified trials and conversions for {product_service}",
    )).strip()
    target_audience = str(_pick(
        "target_audience",
        (", ".join(mem.get("audience_segments") or []) or ", ".join(identity.get("target_regions") or []))
        or f"Urban decision-makers and families seeking trustworthy {brand.get('industry', 'solutions')}",
    )).strip()
    content_style = str(_pick(
        "content_style",
        dna.get("primary_recommended_style") or theme.get("style") or "cinematic photorealistic human story",
    )).strip()
    platform = str(_pick("platform", "instagram-reels")).strip().lower()
    aspect_ratio = str(raw.get("aspect_ratio") or ("16:9" if "16x9" in platform or "youtube-16" in platform else "9:16")).strip()
    duration_sec = float(_pick("duration_sec", 30.0))
    duration_sec = max(8.0, min(120.0, duration_sec))
    cta = str(_pick("cta", f"Try {brand_name} Today")).strip()

    camp_slug = campaign_id or slugify(str(raw.get("campaign_id") or f"{norm_brand}-{product_service[:24]}-flow"))
    camp_dir = resolve_campaign_dir(root, camp_slug, norm_brand)
    refs = _discover_brand_references(brand_dir, camp_dir, explicit_refs=raw.get("reference_paths") or raw.get("references"))

    tone_list = [str(t) for t in (identity.get("tone_of_voice") or ["warm", "trustworthy", "clear"])]
    prohibited = [str(p) for p in (mem.get("prohibited_claims") or [])]
    palette_prose = _palette_words(brand, theme)

    provenance = build_brief_fact_ledger(raw, brand, mem, theme, dna, inferred_defaults)
    normalized_brief = {
        **provenance,
        "brand_id": norm_brand,
        "brand_name": brand_name,
        "campaign_id": camp_slug,
        "industry": brand.get("industry", "General"),
        "website_url": brand.get("website_url", ""),
        "product_service": product_service,
        "product_details": raw.get("product_details") or first_prod.get("description") or identity.get("value_proposition") or product_service,
        "campaign_objective": campaign_objective,
        "target_audience": target_audience,
        "content_style": content_style,
        "platform": platform,
        "aspect_ratio": aspect_ratio,
        "duration_sec": duration_sec,
        "cta": _sanitize_visual_prose(cta),
        "tone_of_voice": tone_list,
        "palette_prose": palette_prose,
        "prohibited_claims": prohibited,
        "reference_assets": refs,
        "registered_characters": list((char_reg.get("characters") or {}).keys()),
        "registered_character_profiles": char_reg.get("characters") or {},
        "raw_brief_text": raw_text,
        "requested_characters": raw.get("characters") or [],
        "requested_products": raw.get("products") or [],
        "inferred_defaults": inferred_defaults,
    }
    for fact in normalized_brief.get("fact_ledger", []):
        fact["value"] = normalized_brief.get(fact["field"])
    return normalized_brief


def _sync_locks_from_parents(pipeline: dict[str, Any]) -> None:
    """Keep STYLE_001 and ENV_001 synchronized with Campaign Parent edits."""
    cp = pipeline["campaign_parent"]
    locks = pipeline["locks"]
    if "STYLE_001" in (locks.get("styles") or {}):
        locks["styles"]["STYLE_001"]["visual_grammar"] = _sanitize_visual_prose(cp.get("visual_language", ""))
    if "ENV_001" in (locks.get("environments") or {}):
        locks["environments"]["ENV_001"]["description"] = _sanitize_visual_prose(cp.get("environment", ""))
        locks["environments"]["ENV_001"]["lighting"] = _sanitize_visual_prose(cp.get("lighting", ""))


def _build_locks(brief: dict[str, Any], characters: list[dict[str, Any]], products: list[dict[str, Any]]) -> dict[str, Any]:
    """Create reusable CHARACTER_LOCK, PRODUCT_LOCK, STYLE_LOCK, and ENVIRONMENT_LOCK registries."""
    char_locks: dict[str, Any] = {}
    for ch in characters:
        lid = ch["lock_id"]
        char_locks[lid] = {
            "lock_id": lid,
            "character_id": ch["character_id"],
            "summary": _sanitize_visual_prose(
                f"{ch['age_appearance']}, {ch['skin_tone']}, {ch['hair']}, {ch['face_structure']}, wearing {ch['clothing']}"
            ),
            "voice_summary": _sanitize_visual_prose(
                f"{ch['voice_characteristics']}; speaking style: {ch['speaking_style']}"
            ),
            "reference_images": list(ch.get("reference_images") or []),
            "negative_prompts": list(ch.get("negative_prompts") or []),
        }

    prod_locks: dict[str, Any] = {}
    for pr in products:
        lid = pr["lock_id"]
        prod_locks[lid] = {
            "lock_id": lid,
            "product_id": pr["product_id"],
            "product_name": pr["product_name"],
            "summary": _sanitize_visual_prose(
                f"{pr['product_name']}: {pr['shape']}, {pr['color']}, {pr['material']}, {pr['texture']}, {pr['distinctive_visual_details']}"
            ),
            "mandatory_product_accuracy": pr["mandatory_product_accuracy"],
            "forbidden_alterations": list(pr.get("forbidden_alterations") or []),
            "reference_images": list(pr.get("reference_images") or []),
        }

    style_lock_id = "STYLE_001"
    env_lock_id = "ENV_001"
    style_locks = {
        style_lock_id: {
            "lock_id": style_lock_id,
            "style_name": brief["content_style"],
            "palette_prose": brief["palette_prose"],
            "visual_grammar": _sanitize_visual_prose(
                f"Photorealistic editorial commercial look in {brief['palette_prose']} tones, natural skin microtexture, crisp fabric weave, clean lens depth."
            ),
            "negative_rules": [
                "No plastic or wax skin",
                "No studio cameras, crew, or backstage gear visible",
                "No color codes or coding words on screen",
            ],
        }
    }
    env_locks = {
        env_lock_id: {
            "lock_id": env_lock_id,
            "setting_name": "Primary Story World",
            "description": _sanitize_visual_prose(
                f"Grounded warm indoor lifestyle room with soft window daylight, natural wooden desk, subtle {brief['palette_prose']} accents, and clean uncluttered depth."
            ),
            "lighting": "Warm motivated soft key light from side window with gentle fill and natural shadow falloff",
            "acoustic_tone": "Clean warm indoor room tone with quiet household ambience",
        }
    }
    return {
        "characters": char_locks,
        "products": prod_locks,
        "styles": style_locks,
        "environments": env_locks,
    }


def build_campaign_parent_prompt(brief: dict[str, Any]) -> dict[str, Any]:
    """STEP 2 (LEVEL 1): Generate immutable Campaign Parent Prompt serving as global source of truth."""
    brand_name = brief["brand_name"]
    tone_str = ", ".join(brief["tone_of_voice"])
    scene_count = max(3, min(6, round(brief["duration_sec"] / 7.5)))
    negatives = [
        "No unverified claims or fabricated guarantees",
        "No backstage equipment, cameras, crew, lighting stands, or clapperboards",
        "No plastic skin, extra fingers, or mutated product geometry",
        "No color hex codes, technical acronyms, or code syntax on screen",
        *[f"Forbidden claim: {p}" for p in brief.get("prohibited_claims", [])],
    ]
    parent = {
        "version": 1,
        "history": [],
        "locked": True,
        "brand_identity": _sanitize_visual_prose(
            f"{brand_name} ({brief['industry']}): voice is {tone_str}; visual world uses {brief['palette_prose']} tones."
        ),
        "product_identity": _sanitize_visual_prose(f"{brief['product_service']} — {brief['product_details']}"),
        "product_identity_source": next((item for item in brief.get("fact_ledger", []) if item.get("field") == "product_details"), {"source_type": "unknown", "confidence": "low"}),
        "claim_policy": "Use only claims explicitly supplied by the user or supported by approved brand records. Never invent performance, medical, financial, certification, price, ranking, testimonial, or guarantee claims.",
        "evidence_constraints": [
            "Distinguish verified facts, user-supplied claims, observations, estimates, hypotheses, and creative assumptions.",
            "Do not promote inferred values into product facts.",
            "If product geometry, color, material, packaging, logo, or capabilities are unknown, omit those specifics rather than inventing them.",
        ],
        "character_identities": "Recurring grounded characters with locked face, wardrobe, accessories, and natural conversational voice.",
        "character_appearance": "Authentic relatable protagonists and calm brand specialist with realistic skin pores and natural wardrobe folds.",
        "character_voice": f"Natural conversational cadence matching {tone_str}; crisp pronunciation with zero robotic rush.",
        "campaign_storyline": f"Human conflict resolved organically through {brief['product_service']} leading cleanly to {brief['cta']}.",
        "creative_style": _sanitize_visual_prose(f"{brief['content_style']} tailored for {brief['platform']} ({brief['aspect_ratio']})."),
        "overall_emotional_progression": "Relatable friction -> focused curiosity -> genuine relief -> confident action",
        "visual_language": _sanitize_visual_prose(f"Tactile photorealism grounded in {brief['palette_prose']} palette with clear mobile safe zones."),
        "camera_language": "Motivated cinema framing (medium close-up, over-shoulder insert, calm portrait) with smooth controlled movement.",
        "lighting_consistency": "Warm motivated key light from side window balanced by gentle ambient fill across all connected shots.",
        "scene_continuity": "Preserve exact wardrobe, facial identity, prop placement, and room light direction across every scene boundary.",
        "mandatory_restrictions": negatives,
        "campaign_wide_objectives": brief["campaign_objective"],
        # All 18 Master Prompt intelligence fields
        "campaign_objective": brief["campaign_objective"],
        "creative_direction": _sanitize_visual_prose(
            f"Lead with an immediate everyday hook for {brief['target_audience']}, demonstrate {brief['product_service']} organically, and close on '{brief['cta']}'."
        ),
        "target_audience_psychology": f"{brief['target_audience']} seeking authentic clarity and trustworthy proof without pushy sales hype.",
        "brand_identity_constraints": _sanitize_visual_prose(
            f"Stay strictly inside {brand_name} identity ({tone_str}); preserve brand colors ({brief['palette_prose']}) and avoid competitor tropes."
        ),
        "product_visual_constraints": _sanitize_visual_prose(
            f"Show only product attributes for {brief['product_service']} supported by approved references or brand records; omit unsupported logo, packaging, material, color, and performance details."
        ),
        "character_identity_constraints": "Attach canonical character reference images and preserve exact face, hair, age, build, wardrobe, and voice lock across every scene.",
        "storytelling_approach": "Story-first slice-of-life arc where the offering is explored naturally; do not imply unverified outcomes or endorsements.",
        "narrative_structure": f"{scene_count}-scene progression: Hook -> Friction -> Organic Product Discovery -> Relief & CTA",
        "video_format": f"{brief['platform']} vertical/widescreen ({brief['aspect_ratio']}), {int(brief['duration_sec'])}s total",
        "scene_structure": f"{scene_count} self-contained clips (~{round(brief['duration_sec'] / scene_count, 1)}s each) bridged by explicit continuity states",
        "voice_and_dialogue_guidelines": "Conversational spoken lines (~12-16 words per 7.5s clip), natural breathing pauses, matched room tone.",
        "camera_direction": "35mm-50mm natural cinema lens feel, steady motivated push-in or subtle handheld settle, zero erratic zooms.",
        "lighting": "Consistent warm window key light and soft natural shadows across every connected interior scene.",
        "environment": _sanitize_visual_prose(f"Lived-in contemporary room accented in {brief['palette_prose']} with uncluttered foreground."),
        "editing_rhythm": "Clean 0.3s settle before hook line, purposeful cut on emotional turn, unhurried final beat for CTA legibility.",
        "cta": brief["cta"],
        "negative_constraints": negatives,
        "continuity_requirements": "Every scene inherits parent locks and carries explicit previous/next physical state bridges without relying on generator memory.",
    }
    parent["parent_hash"] = _canonical_hash({k: v for k, v in parent.items() if k not in {"history", "parent_hash"}})
    return parent


def build_story_parent_prompt(brief: dict[str, Any], campaign_parent: dict[str, Any]) -> dict[str, Any]:
    """STEP 3 & STEP 7 (LEVEL 2): Generate narrative-specific Story Parent Prompt from Campaign Parent."""
    dur = float(brief["duration_sec"])
    scene_count = max(3, min(6, round(dur / 7.5)))
    prod = brief["product_service"]
    brand_name = brief["brand_name"]
    cta = campaign_parent["cta"]

    transitions = [
        f"Scene {i} to Scene {i + 1}: continuous room lighting and wardrobe match on action cut"
        for i in range(1, scene_count)
    ]
    return {
        "version": 1,
        "history": [],
        "story_concept": _sanitize_visual_prose(
            f"A relatable late-evening moment turns into calm clarity when the protagonist tries {prod} from {brand_name}."
        ),
        "hook": f"Opening 3 seconds capture quiet everyday hesitation around {prod.lower()} before a decisive choice.",
        "beginning": "Protagonist faces familiar frustration with generic guesswork while checking options at a warm desk.",
        "conflict": "Scattered advice and uncertainty create real decision fatigue at the exact moment clarity matters.",
        "emotional_progression": ["hesitation", "curious focus", "reassured discovery", "calm confidence"],
        "resolution": f"The protagonist examines the available details of {prod} and makes a more considered next step without promising an unverified outcome.",
        "product_integration": f"Protagonist examines {prod} as the subject of a grounded demonstration; show only capabilities confirmed in the brief or approved brand records.",
        "cta_placement": f"Final scene ({scene_count}/{scene_count}) presents the approved CTA '{cta}' without inventing a testimonial or endorsement.",
        "total_duration_sec": dur,
        "scene_count": scene_count,
        "scene_transitions": transitions,
        "natural_integration_notes": "Keep dialogue conversational and grounded; show authentic reaction before showing the CTA.",
        "parent_hash": campaign_parent["parent_hash"],
    }


def build_character_child_prompts(brief: dict[str, Any], refs: dict[str, Any]) -> list[dict[str, Any]]:
    """STEP 4 & STEP 5 (LEVEL 3): Create independent Character Child Prompts + attach/track character reference images."""
    requested = brief.get("requested_characters") or []
    char_refs_map = refs.get("characters") or {}
    reg_profiles = brief.get("registered_character_profiles") or {}

    if not requested and reg_profiles:
        for cid, prof in sorted(reg_profiles.items()):
            meta = prof.get("metadata") or {}
            vc = meta.get("voice_characteristics") or {}
            fg = meta.get("facial_geometry") or {}
            wd = meta.get("wardrobe_identity") or {}
            requested.append({
                "character_id": cid,
                "display_name": meta.get("display_name") or cid.title(),
                "role": meta.get("role") or "Recurring Character",
                "age_appearance": meta.get("age_appearance") or "Late 20s",
                "skin_tone": meta.get("skin_tone") or "Natural complexion with realistic skin texture",
                "face_structure": ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in fg.items()) or "Balanced natural facial structure",
                "hair": meta.get("hair_identity") or "Natural consistent hairstyle",
                "clothing": wd.get("outfit") or "Consistent brand-aligned wardrobe",
                "accessories": "Minimal subtle signature accessories",
                "body_proportions": meta.get("body_proportions") or "Natural balanced build",
                "personality": meta.get("personality") or "Authentic, relatable, calm",
                "voice_characteristics": ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in vc.items() if k != "emotional_range") or "Natural warm conversational voice",
                "speaking_style": vc.get("speaking_rhythm") or "Steady conversational cadence",
                "emotional_range": ", ".join(vc.get("emotional_range") or []) if isinstance(vc.get("emotional_range"), list) else str(vc.get("emotional_range") or "Calm to confident"),
                "movement_characteristics": "Natural measured posture and grounded hand gestures",
                "negative_prompts": list(meta.get("character_negative_constraints") or []),
                "reference_images": char_refs_map.get(cid) or [],
            })

    if not requested:
        requested = [
            {
                "character_id": "lead-protagonist",
                "display_name": "Aarav",
                "role": "Relatable Protagonist",
                "age_appearance": "Late 20s",
                "skin_tone": "Warm medium olive complexion with natural skin pores",
                "face_structure": "Balanced oval face, expressive dark brown eyes, natural eyebrows, relaxed jawline",
                "hair": "Neat dark brown textured short hair with natural side part",
                "clothing": "Soft breathable oatmeal linen overshirt over charcoal crew tee",
                "accessories": "Minimalist brushed steel wristwatch",
                "body_proportions": "Natural average athletic build, relaxed upright posture",
                "personality": "Thoughtful, skeptical of hype, appreciative of clear honest answers",
                "voice_characteristics": "Warm baritone, grounded urban neutral accent, steady unhurried pitch",
                "speaking_style": "Conversational, candid, 12-15 words per beat with natural pauses",
                "emotional_range": "Mild frustration -> attentive curiosity -> warm relieved smile",
                "movement_characteristics": "Natural measured hand gestures, authentic eye focus on prop/device",
            },
            {
                "character_id": "brand-guide",
                "display_name": "Meera",
                "role": "Calm Specialist Guide",
                "age_appearance": "Early 30s",
                "skin_tone": "Warm golden-wheat complexion with subtle natural texture",
                "face_structure": "Warm symmetrical features, calm steady gaze, defined cheekbones",
                "hair": "Dark espresso shoulder-length hair tucked neatly behind one ear",
                "clothing": "Tailored deep midnight navy cotton kurta-blazer with subtle ivory collar",
                "accessories": "Small subtle gold stud earrings",
                "body_proportions": "Poised medium build with calm grounded shoulder posture",
                "personality": "Empathetic, precise, reassuring without sales pressure",
                "voice_characteristics": "Clear warm mezzo voice, calm reassuring timbre, balanced cadence",
                "speaking_style": "Crisp, empathetic, direct everyday phrasing",
                "emotional_range": "Attentive empathy -> composed clarity -> encouraging warmth",
                "movement_characteristics": "Open calm posture, unhurried nod, steady hand placement",
            },
        ]

    children: list[dict[str, Any]] = []
    for idx, raw_ch in enumerate(requested, start=1):
        cid = slugify(str(raw_ch.get("character_id") or raw_ch.get("display_name") or f"character-{idx}"))
        lock_id = f"CHAR_{idx:03d}"
        matched_imgs = list(raw_ch.get("reference_images") or char_refs_map.get(cid) or [])
        if not matched_imgs and char_refs_map:
            first_key = sorted(char_refs_map.keys())[0] if idx == 1 else ""
            if first_key:
                matched_imgs = list(char_refs_map[first_key])
        ref_status = "verified_local_references" if matched_imgs else "pending_character_image_generation"

        child = {
            "character_id": cid,
            "display_name": str(raw_ch.get("display_name") or cid.replace("-", " ").title()),
            "lock_id": lock_id,
            "version": 1,
            "history": [],
            "role": str(raw_ch.get("role") or "Character"),
            "physical_appearance": _sanitize_visual_prose(
                str(raw_ch.get("physical_appearance") or f"{raw_ch.get('age_appearance', 'Late 20s')}, {raw_ch.get('skin_tone', 'natural complexion')}, {raw_ch.get('body_proportions', 'natural build')}")
            ),
            "face_structure": _sanitize_visual_prose(str(raw_ch.get("face_structure") or "Balanced natural facial structure with expressive eyes")),
            "skin_tone": _sanitize_visual_prose(str(raw_ch.get("skin_tone") or "Natural complexion with realistic pores and texture")),
            "hair": _sanitize_visual_prose(str(raw_ch.get("hair") or "Consistent natural dark hair")),
            "clothing": _sanitize_visual_prose(str(raw_ch.get("clothing") or "Consistent clean contemporary casual-smart attire")),
            "accessories": _sanitize_visual_prose(str(raw_ch.get("accessories") or "Minimal subtle wristwatch")),
            "age_appearance": _sanitize_visual_prose(str(raw_ch.get("age_appearance") or "Late 20s")),
            "body_proportions": _sanitize_visual_prose(str(raw_ch.get("body_proportions") or "Natural balanced proportions")),
            "personality": str(raw_ch.get("personality") or "Authentic, relatable, observant"),
            "voice_characteristics": str(raw_ch.get("voice_characteristics") or "Natural warm conversational tone with steady pitch"),
            "speaking_style": str(raw_ch.get("speaking_style") or "Candid everyday phrasing, 12-15 words per clip"),
            "emotional_range": str(raw_ch.get("emotional_range") or "Thoughtful concern to calm relief"),
            "movement_characteristics": str(raw_ch.get("movement_characteristics") or "Natural relaxed posture and grounded hand gestures"),
            "negative_prompts": list(raw_ch.get("negative_prompts") or [
                f"Never alter {cid} face structure, skin tone, hairstyle, or age appearance",
                f"Never change {cid} wardrobe colors or accessories across scenes",
                "No plastic skin, deformed fingers, or duplicated limbs",
            ]),
            "reference_images": matched_imgs,
            "reference_generation_status": ref_status,
            "reference_generation_prompt": _sanitize_visual_prose(
                f"Photorealistic character turnaround sheet for {raw_ch.get('display_name', cid)}: "
                f"{raw_ch.get('age_appearance', 'Late 20s')}, {raw_ch.get('skin_tone', 'natural skin texture')}, "
                f"{raw_ch.get('face_structure', '')}, hair {raw_ch.get('hair', '')}, wearing {raw_ch.get('clothing', '')}, "
                f"neutral warm daylight, 50mm portrait clarity, zero studio equipment visible."
            ),
        }
        children.append(child)
    return children


def build_product_child_prompts(brief: dict[str, Any], refs: dict[str, Any]) -> list[dict[str, Any]]:
    """STEP 6 (LEVEL 4): Create independent Product Child Prompt + attach product reference images."""
    requested = brief.get("requested_products") or []
    prod_refs = refs.get("products") or refs.get("images", [])[:2]

    if not requested:
        requested = [{
            "product_id": slugify(brief["product_service"])[:32],
            "product_name": brief["product_service"],
            "product_appearance": brief["product_details"],
            "shape": "Unspecified unless visible in an approved reference; do not invent a product silhouette.",
            "color": "Use only the verified product color visible in approved references; otherwise do not assert a specific product color.",
            "texture": "Unspecified unless visible in an approved product reference; do not invent a surface finish.",
            "packaging": "Use only approved packaging references; omit packaging if none is supplied.",
            "logo": "Use only an approved logo asset; omit rather than invent or approximate a logo.",
            "material": "Unspecified unless confirmed by an approved product reference or brand record.",
            "dimensions_proportions": "Realistic human-hand scale without oversized exaggeration",
            "distinctive_visual_details": "No distinctive product details supplied; do not invent them.",
            "mandatory_product_accuracy": "Preserve only details confirmed by approved references or brand records. Do not invent geometry, material, color, packaging, logo, certifications, or claims.",
            "forbidden_alterations": [
                "Never alter or misspell the brand logo",
                "Never change core product shape, material, or signature colors",
                "Never add sci-fi holographic clutter around the product",
            ],
        }]

    children: list[dict[str, Any]] = []
    for idx, raw_p in enumerate(requested, start=1):
        pid = slugify(str(raw_p.get("product_id") or raw_p.get("product_name") or f"product-{idx}"))
        lock_id = f"PROD_{idx:03d}"
        matched_imgs = list(raw_p.get("reference_images") or prod_refs)
        child = {
            "product_id": pid,
            "product_name": str(raw_p.get("product_name") or brief["product_service"]),
            "lock_id": lock_id,
            "version": 1,
            "history": [],
            "product_appearance": _sanitize_visual_prose(str(raw_p.get("product_appearance") or brief["product_details"])),
            "shape": _sanitize_visual_prose(str(raw_p.get("shape") or "Authentic real-world form factor")),
            "color": _sanitize_visual_prose(str(raw_p.get("color") or brief["palette_prose"])),
            "texture": _sanitize_visual_prose(str(raw_p.get("texture") or "Crisp realistic surface finish")),
            "packaging": _sanitize_visual_prose(str(raw_p.get("packaging") or f"Official {brief['brand_name']} presentation")),
            "logo": _sanitize_visual_prose(str(raw_p.get("logo") or f"Official {brief['brand_name']} mark")),
            "material": _sanitize_visual_prose(str(raw_p.get("material") or "Authentic tactile material")),
            "dimensions_proportions": _sanitize_visual_prose(str(raw_p.get("dimensions_proportions") or "True-to-life natural scale")),
            "distinctive_visual_details": _sanitize_visual_prose(str(raw_p.get("distinctive_visual_details") or "Clean unmistakable signature detail")),
            "mandatory_product_accuracy": _sanitize_visual_prose(str(raw_p.get("mandatory_product_accuracy") or "Keep exact proportions, surface finish, and brand mark intact.")),
            "forbidden_alterations": list(raw_p.get("forbidden_alterations") or [
                "Do not distort logo, text, or material finish",
                "Do not invent unverified badges or extra components",
            ]),
            "reference_images": matched_imgs,
            "reference_status": "reference_paths_present_unreviewed" if matched_imgs else "no_visual_reference_unverified_descriptors",
            "visual_descriptor_provenance": "Reference paths require visual inspection before approval." if matched_imgs else "Generated placeholders are not factual product attributes; omit unsupported visual specifics.",
        }
        children.append(child)
    return children


def _scene_template_beat(idx: int, total: int, brief: dict[str, Any], chars: list[dict[str, Any]], prods: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate structured narrative beat defaults for scene idx of total."""
    lead = chars[0]
    guide = chars[1] if len(chars) > 1 else chars[0]
    prod = prods[0]
    prod_name = prod["product_name"]
    cta = brief["cta"]

    if idx == 1:
        return {
            "objective": "Scroll-stop hook establishing relatable everyday tension",
            "characters_present": [lead["character_id"]],
            "character_locks": [lead["lock_id"]],
            "product_locks": [],
            "actions": f"{lead['display_name']} sits at the wooden desk pausing mid-scroll with a thoughtful furrowed brow.",
            "dialogue": [{"character_id": lead["character_id"], "line": "Why does every option sound the exact same when you actually need clarity?"}],
            "camera_framing": "Medium close-up portrait at eye level with clean upper and lower margins",
            "camera_movement": "Gentle slow push-in toward expressive eyes over the clip",
            "mood": "Relatable quiet frustration",
            "sound": "Soft quiet room tone, faint subtle clock tick, natural vocal breath",
            "product_placement": "Not yet featured; sets up organic need",
            "visual_transition": "Smooth match cut on hand movement into next scene",
            "prev_continuity": "Opening shot: character seated calmly at desk in warm window light.",
            "next_continuity": f"{lead['display_name']} leans forward holding the physical device in right hand.",
        }
    if idx < total - 1:
        return {
            "objective": f"Organic discovery of {prod_name} resolving the core friction",
            "characters_present": [lead["character_id"], guide["character_id"]] if len(chars) > 1 else [lead["character_id"]],
            "character_locks": [lead["lock_id"], guide["lock_id"]] if len(chars) > 1 else [lead["lock_id"]],
            "product_locks": [prod["lock_id"]],
            "actions": f"{lead['display_name']} inspects {prod_name} naturally in hand while {guide['display_name']} offers calm clear context.",
            "dialogue": [{"character_id": guide["character_id"], "line": "Let's look at the actual details, step by step."}],
            "camera_framing": "Over-shoulder medium shot balancing speaker expression and authentic product detail",
            "camera_movement": "Steady smooth lateral drift keeping both subject and product sharp",
            "mood": "Attentive curiosity turning into trust",
            "sound": "Matched warm room tone, gentle paper or tap Foley, clear calm voice",
            "product_placement": f"{prod_name} clearly visible in natural hand grip with realistic reflections and true scale.",
            "visual_transition": "Clean cut on expression shift into payoff scene",
            "prev_continuity": f"Continues seamlessly from {lead['display_name']} seated at desk in identical wardrobe and warm window light.",
            "next_continuity": f"{lead['display_name']} looks up smiling with {prod_name} resting cleanly in view.",
        }
    if idx == total - 1 and total >= 4:
        return {
            "objective": "Grounded product detail moment and considered next step",
            "characters_present": [lead["character_id"]],
            "character_locks": [lead["lock_id"]],
            "product_locks": [prod["lock_id"]],
            "actions": f"{lead['display_name']} relaxes shoulders, nods with genuine relief, and holds {prod_name} steadily.",
            "dialogue": [{"character_id": lead["character_id"], "line": "Now I understand what I should look at before deciding."}],
            "camera_framing": "Warm medium portrait with soft background separation",
            "camera_movement": "Calm subtle dolly-in holding steady eye contact",
            "mood": "Genuine relief and reassurance",
            "sound": "Warm subtle acoustic undertone beneath clear natural voice",
            "product_placement": f"{prod_name} held comfortably at chest height with crisp legible identity.",
            "visual_transition": "Soft motivated cut into final brand resolution beat",
            "prev_continuity": "Continues from discovery interaction in identical room light and wardrobe.",
            "next_continuity": "Carries warm smile and steady desk setup into final CTA beat.",
        }
    return {
        "objective": "Confident resolution and clear brand CTA payoff",
        "characters_present": [lead["character_id"]],
        "character_locks": [lead["lock_id"]],
        "product_locks": [prod["lock_id"]],
        "actions": f"{lead['display_name']} gives an assured nod looking toward lens with {prod_name} cleanly framed beside an open lower safe zone for '{cta}'.",
        "dialogue": [{"character_id": lead["character_id"], "line": f"Explore {brief['brand_name']} and see whether it is right for you."}],
        "camera_framing": "Clean commercial medium portrait keeping upper 14% and lower 25% clear for CTA",
        "camera_movement": "Steady locked framing with subtle gentle ease settle",
        "mood": "Warm confident invitation",
        "sound": "Warm resolved musical chord fade under crisp final line and clean room tone",
        "product_placement": f"{prod_name} anchored clearly in clean frame without overlapping CTA safe zone.",
        "visual_transition": "Clean end-card hold for CTA legibility",
        "prev_continuity": "Continues seamlessly from relief reaction in exact same wardrobe, lighting, and desk setup.",
        "next_continuity": "Final frame holds clean composition for brand CTA.",
    }


def _clip_prose(text: str, max_len: int) -> str:
    """Shorten prose cleanly on word boundaries without losing trailing punctuation."""
    clean = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    if len(clean) <= max_len:
        return clean
    if max_len < 16:
        return clean[:max_len]
    cut = clean[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:")
    return (cut + ".") if cut else clean[:max_len]


def _compile_character_injection(char_locks: dict[str, Any], lock_ids: list[str]) -> str:
    snippets: list[str] = []
    per_char = 260 if len(lock_ids) <= 1 else max(175, 400 // max(1, len(lock_ids)))
    for lid in lock_ids:
        entry = char_locks.get(lid)
        if entry:
            raw = f"{entry['character_id']}: {entry['summary']}. Voice: {entry['voice_summary']}"
            snippets.append(_clip_prose(raw, per_char))
    return " | ".join(snippets)


def _compile_product_injection(prod_locks: dict[str, Any], lock_ids: list[str]) -> str:
    snippets: list[str] = []
    for lid in lock_ids:
        entry = prod_locks.get(lid)
        if entry:
            raw = f"{entry['summary']} ({entry['mandatory_product_accuracy']})"
            snippets.append(_clip_prose(raw, 220))
    return " | ".join(snippets)


def _compress_sections_to_budget(
    visual_lines: list[str],
    dialogue_block: str,
    sound_block: str,
    guard_block: str,
    max_chars: int = 1550,
) -> str:
    """Allocate intelligent per-section budgets so Visual, Dialogue, Sound, and Constraints are all preserved."""
    reserved = len(dialogue_block) + len(sound_block) + len(guard_block) + 6
    visual_budget = max(360, max_chars - reserved)
    vis_joined = "\n".join(visual_lines)
    if len(vis_joined) > visual_budget:
        per_line = max(90, visual_budget // max(1, len(visual_lines)))
        vis_joined = "\n".join(
            ln if idx == 0 else _clip_prose(ln, per_line)
            for idx, ln in enumerate(visual_lines)
        )
        if len(vis_joined) > visual_budget:
            vis_joined = _clip_prose(vis_joined.replace("\n", " "), visual_budget)
    combined = f"{vis_joined}\n{dialogue_block}\n{sound_block}\n{guard_block}".strip()
    return combined if len(combined) <= max_chars else (
        f"{_clip_prose(vis_joined.replace(chr(10), ' '), max(240, max_chars - reserved))}\n{dialogue_block}\n{sound_block}\n{guard_block}"
    )


def compile_flow_prompt(
    scene: dict[str, Any],
    locks: dict[str, Any],
    campaign_parent: dict[str, Any],
    *,
    max_chars: int = 1550,
) -> dict[str, Any]:
    """SECTION 3: Google Flow Prompt Compiler with intelligent context selection, contradiction guard & compression."""
    lock_refs = scene.get("lock_refs") or {}
    c_locks = lock_refs.get("character_locks") or []
    p_locks = lock_refs.get("product_locks") or []
    s_lock_id = lock_refs.get("style_lock") or "STYLE_001"
    e_lock_id = lock_refs.get("environment_lock") or "ENV_001"

    char_desc = _compile_character_injection(locks.get("characters") or {}, c_locks)
    prod_desc = _compile_product_injection(locks.get("products") or {}, p_locks)
    style_obj = (locks.get("styles") or {}).get(s_lock_id) or {}
    env_obj = (locks.get("environments") or {}).get(e_lock_id) or {}

    # Translate dialogue cleanly & separate from visual instructions
    dlg_lines: list[str] = []
    for d in scene.get("dialogue") or []:
        if isinstance(d, dict):
            spk = str(d.get("character_id", "")).strip()
            ln = _sanitize_visual_prose(str(d.get("line", "")).strip())
            if ln:
                dlg_lines.append(f'{spk} speaks naturally: "{ln}"' if spk else f'"{ln}"')
        elif str(d).strip():
            dlg_lines.append(_sanitize_visual_prose(str(d)))
    dialogue_section = " ".join(dlg_lines) if dlg_lines else "No spoken dialogue; expressive physical performance only."

    # Check and resolve potential contradictions before formatting
    raw_visual = " ".join([
        str(scene.get("environment", "")),
        str(scene.get("lighting", "")),
        str(scene.get("camera_framing", "")),
        str(scene.get("camera_movement", "")),
        str(scene.get("character_actions", "")),
    ]).lower()

    contradictions_resolved: list[str] = []
    cam_move = _sanitize_visual_prose(str(scene.get("camera_movement") or "Steady smooth cinema movement"))
    lighting_txt = _sanitize_visual_prose(str(scene.get("lighting") or env_obj.get("lighting") or campaign_parent.get("lighting", "")))

    for kind, group_a, group_b in _CONTRADICTION_PAIRS:
        has_a = any(tok in raw_visual for tok in group_a)
        has_b = any(tok in raw_visual for tok in group_b)
        if has_a and has_b:
            contradictions_resolved.append(f"Resolved conflicting {kind} directives to parent baseline.")
            if kind == "camera_motion":
                cam_move = _sanitize_visual_prose(campaign_parent.get("camera_direction", "Steady motivated cinema movement"))
            elif kind == "lighting_time":
                lighting_txt = _sanitize_visual_prose(campaign_parent.get("lighting", "Consistent warm motivated key light"))

    # Attached reference image paths (canonical character + product refs)
    attached_refs: list[dict[str, str]] = []
    for lid in c_locks:
        c_entry = (locks.get("characters") or {}).get(lid) or {}
        for rp in (c_entry.get("reference_images") or [])[:3]:
            attached_refs.append({"lock_id": lid, "kind": "character", "path": rp})
    for lid in p_locks:
        p_entry = (locks.get("products") or {}).get(lid) or {}
        for rp in (p_entry.get("reference_images") or [])[:2]:
            attached_refs.append({"lock_id": lid, "kind": "product", "path": rp})

    dur_sec = float(scene.get("duration_sec", 7.5))
    env_prose = _sanitize_visual_prose(str(scene.get("environment") or env_obj.get("description") or ""))
    style_prose = _sanitize_visual_prose(str(style_obj.get("visual_grammar") or campaign_parent.get("visual_language") or ""))
    actions_prose = _sanitize_visual_prose(str(scene.get("character_actions") or ""))
    framing_prose = _sanitize_visual_prose(str(scene.get("camera_framing") or ""))
    prod_place_prose = _sanitize_visual_prose(str(scene.get("product_placement") or ""))
    sound_prose = _sanitize_visual_prose(str(scene.get("sound") or env_obj.get("acoustic_tone") or "Clean matched room tone"))
    continuity_prose = _sanitize_visual_prose(str(scene.get("previous_scene_continuity") or ""))
    next_continuity_prose = _sanitize_visual_prose(str(scene.get("next_scene_continuity") or ""))
    scene_objective_prose = _sanitize_visual_prose(str(scene.get("scene_objective") or ""))
    scene_identity = f"Scene {scene.get('order', '')} of campaign; parent versions Campaign v{(scene.get('inherited_from') or {}).get('campaign_parent_version', campaign_parent.get('version', 1))}, Story v{(scene.get('inherited_from') or {}).get('story_parent_version', 1)}."

    neg_items: list[str] = []
    for n in (scene.get("negative_constraints") or [])[:4]:
        sn = _sanitize_visual_prose(str(n))
        if sn and sn not in neg_items:
            neg_items.append(sn)
    neg_items.extend([
        "Maintain single continuous setting with no accidental scene shifts",
        "Only the specified characters and props appear; no extra people or unrequested objects",
        "Keep every frame inside story world with no cameras, crew, or studio equipment",
    ])

    visual_lines = [
        f"[VISUAL & ACTION | Duration: {dur_sec:.1f}s]",
        f"Style & Setting: {_clip_prose(style_prose, 120)} Setting: {_clip_prose(env_prose, 130)} Lighting: {_clip_prose(lighting_txt, 110)}.",
        f"Characters: {char_desc}.",
        f"{scene_identity} Purpose: {_clip_prose(scene_objective_prose, 90)}",
        f"Action & Continuity: {_clip_prose(actions_prose, 150)} Start: {_clip_prose(continuity_prose, 90)} End: {_clip_prose(next_continuity_prose, 90)}",
        f"Camera: {_clip_prose(framing_prose, 100)}; {_clip_prose(cam_move, 95)}.",
    ]
    if prod_desc:
        visual_lines.append(f"Product Fidelity: {prod_desc}. Placement: {_clip_prose(prod_place_prose, 100)}.")
    visual_block = "\n".join(visual_lines)

    sound_block = f"[SOUND & AMBIENCE]\n{_clip_prose(sound_prose, 140)}."
    dialogue_block = f"[DIALOGUE & VOICE]\n{_clip_prose(dialogue_section, 220)}"
    guard_block = f"[CONSTRAINTS]\n" + _clip_prose("; ".join(neg_items[:4]), 210) + "."

    full_prompt = _compress_sections_to_budget(visual_lines, dialogue_block, sound_block, guard_block, max_chars=max_chars)
    return {
        "scene_id": scene["scene_id"],
        "duration_sec": dur_sec,
        "prompt_text": full_prompt,
        "char_count": len(full_prompt),
        "word_count": len(full_prompt.split()),
        "sections": {
            "visual_and_action": visual_block,
            "dialogue_and_voice": dialogue_block,
            "sound_and_ambience": sound_block,
            "constraints": guard_block,
        },
        "attached_reference_images": attached_refs,
        "reference_preservation_note": MODEL_PRESERVATION_DISCLAIMER,
        "parent_versions": {
            "campaign_parent": (scene.get("inherited_from") or {}).get("campaign_parent_version", campaign_parent.get("version", 1)),
            "story_parent": (scene.get("inherited_from") or {}).get("story_parent_version", 1),
            "characters": (scene.get("inherited_from") or {}).get("character_versions", {}),
            "products": (scene.get("inherited_from") or {}).get("product_versions", {}),
        },
        "opening_continuity": continuity_prose,
        "ending_continuity": next_continuity_prose,
        "contradictions_resolved": contradictions_resolved,
        "compiled_at": utc_now_iso(),
    }


def build_scene_child_prompts(
    brief: dict[str, Any],
    campaign_parent: dict[str, Any],
    story_parent: dict[str, Any],
    characters: list[dict[str, Any]],
    products: list[dict[str, Any]],
    locks: dict[str, Any],
) -> list[dict[str, Any]]:
    """STEP 8, 9 & 10 (LEVEL 5): Break storyline into self-contained Scene Child Prompts & compile Flow prompts."""
    scene_count = int(story_parent["scene_count"])
    per_dur = round(float(story_parent["total_duration_sec"]) / scene_count, 2)
    env_lock = locks["environments"]["ENV_001"]
    style_lock = locks["styles"]["STYLE_001"]
    char_versions = {c["character_id"]: c["version"] for c in characters}
    prod_versions = {p["product_id"]: p["version"] for p in products}

    scenes: list[dict[str, Any]] = []
    for idx in range(1, scene_count + 1):
        beat = _scene_template_beat(idx, scene_count, brief, characters, products)
        sid = f"scene-{idx:02d}"
        dur = per_dur if idx < scene_count else round(float(story_parent["total_duration_sec"]) - per_dur * (scene_count - 1), 2)
        scene: dict[str, Any] = {
            "scene_id": sid,
            "order": idx,
            "version": 1,
            "history": [],
            "lock_refs": {
                "character_locks": beat["character_locks"],
                "product_locks": beat["product_locks"],
                "style_lock": style_lock["lock_id"],
                "environment_lock": env_lock["lock_id"],
            },
            "inherited_from": {
                "campaign_parent_version": campaign_parent["version"],
                "story_parent_version": story_parent["version"],
                "character_versions": {cid: char_versions[cid] for cid in beat["characters_present"] if cid in char_versions},
                "product_versions": {
                    locks["products"][pl]["product_id"]: prod_versions[locks["products"][pl]["product_id"]]
                    for pl in beat["product_locks"]
                    if pl in locks["products"]
                },
            },
            "scene_objective": beat["objective"],
            "duration_sec": dur,
            "previous_scene_continuity": beat["prev_continuity"],
            "next_scene_continuity": beat["next_continuity"],
            "characters_present": beat["characters_present"],
            "character_actions": beat["actions"],
            "dialogue": beat["dialogue"],
            "environment": env_lock["description"],
            "camera_framing": beat["camera_framing"],
            "camera_movement": beat["camera_movement"],
            "lighting": env_lock["lighting"],
            "mood": beat["mood"],
            "sound": beat["sound"],
            "product_placement": beat["product_placement"],
            "visual_transition": beat["visual_transition"],
            "exact_generation_instructions": _sanitize_visual_prose(
                f"Generate self-contained {dur:.1f}s clip for {brief['aspect_ratio']} {brief['platform']}: {beat['actions']} "
                f"Apply {MASTER_REALISM_DIRECTIVES['clothing_and_skin_microtexture']}"
            ),
            "negative_constraints": [
                *MASTER_VIDEO_NEGATIVE_CONSTRAINTS,
                *[f"No {p}" for p in brief.get("prohibited_claims", [])],
            ],
            "includes_cta": idx == scene_count,
        }
        scene["compiled_flow_prompt"] = compile_flow_prompt(scene, locks, campaign_parent)
        scenes.append(scene)
    return scenes


def build_dependency_map(
    campaign_parent: dict[str, Any],
    story_parent: dict[str, Any],
    characters: list[dict[str, Any]],
    products: list[dict[str, Any]],
    scenes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build explicit Prompt Dependency Map linking parent/child nodes and field-level impact."""
    nodes = [
        {"id": "campaign_parent", "level": 1, "version": campaign_parent["version"]},
        {"id": "story_parent", "level": 2, "version": story_parent["version"]},
        *[{"id": f"character:{c['character_id']}", "level": 3, "lock_id": c["lock_id"], "version": c["version"]} for c in characters],
        *[{"id": f"product:{p['product_id']}", "level": 4, "lock_id": p["lock_id"], "version": p["version"]} for p in products],
        *[{"id": f"scene:{s['scene_id']}", "level": 5, "version": s["version"]} for s in scenes],
    ]
    edges: list[dict[str, str]] = [
        {"from": "campaign_parent", "to": "story_parent", "relation": "governs_brand_and_objectives"},
    ]
    for c in characters:
        edges.append({"from": "campaign_parent", "to": f"character:{c['character_id']}", "relation": "constrains_style_and_voice"})
    for p in products:
        edges.append({"from": "campaign_parent", "to": f"product:{p['product_id']}", "relation": "constrains_brand_fidelity"})
    for s in scenes:
        sid = f"scene:{s['scene_id']}"
        edges.append({"from": "campaign_parent", "to": sid, "relation": "inherits_global_rules"})
        edges.append({"from": "story_parent", "to": sid, "relation": "inherits_narrative_beat"})
        for cid in s.get("characters_present", []):
            edges.append({"from": f"character:{cid}", "to": sid, "relation": "injects_character_lock"})
        for pl in (s.get("lock_refs") or {}).get("product_locks", []):
            edges.append({"from": f"lock:{pl}", "to": sid, "relation": "injects_product_lock"})

    all_scene_ids = [s["scene_id"] for s in scenes]
    cta_scene_ids = [s["scene_id"] for s in scenes if s.get("includes_cta")] or [scenes[-1]["scene_id"]]
    lighting_scenes = list(all_scene_ids)
    camera_scenes = list(all_scene_ids)

    parent_field_impact: dict[str, list[str]] = {
        "cta": cta_scene_ids,
        "lighting": lighting_scenes,
        "lighting_consistency": lighting_scenes,
        "camera_direction": camera_scenes,
        "camera_language": camera_scenes,
        "environment": all_scene_ids,
        "creative_direction": all_scene_ids,
        "visual_language": all_scene_ids,
        "negative_constraints": all_scene_ids,
        "mandatory_restrictions": all_scene_ids,
    }
    for c in characters:
        parent_field_impact[f"character:{c['character_id']}"] = [
            s["scene_id"] for s in scenes if c["character_id"] in (s.get("characters_present") or [])
        ]
    for p in products:
        parent_field_impact[f"product:{p['product_id']}"] = [
            s["scene_id"] for s in scenes if p["lock_id"] in ((s.get("lock_refs") or {}).get("product_locks") or [])
        ]

    return {"nodes": nodes, "edges": edges, "parent_field_impact": parent_field_impact}


def _score_scene_dimensions(
    scene: dict[str, Any],
    locks: dict[str, Any],
    campaign_parent: dict[str, Any],
    story_parent: dict[str, Any],
    prev_scene: dict[str, Any] | None,
) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Evaluate all 11 QC dimensions (1-10) for a single scene and emit actionable defect notes."""
    compiled = scene.get("compiled_flow_prompt") or {}
    ptxt = str(compiled.get("prompt_text") or "")
    ptxt_low = ptxt.lower()
    issues: list[dict[str, Any]] = []

    def _flag(dim: str, reason: str) -> None:
        issues.append({"scene_id": scene["scene_id"], "dimension": dim, "reason": reason})

    # 1. character_identity_consistency
    c_locks = (scene.get("lock_refs") or {}).get("character_locks") or []
    char_score = 9
    if not c_locks:
        char_score = 4
        _flag("character_identity_consistency", "Scene missing CHARACTER_LOCK binding.")
    else:
        for lid in c_locks:
            centry = (locks.get("characters") or {}).get(lid)
            if not centry or centry["character_id"] not in ptxt_low:
                char_score = min(char_score, 5)
                _flag("character_identity_consistency", f"Compiled prompt missing description for {lid}.")

    # 2. product_accuracy
    p_locks = (scene.get("lock_refs") or {}).get("product_locks") or []
    prod_score = 9
    if p_locks:
        for lid in p_locks:
            pentry = (locks.get("products") or {}).get(lid)
            pname = str((pentry or {}).get("product_name") or (pentry or {}).get("product_id") or "").lower()
            if not pentry or (pname and pname.split()[0] not in ptxt_low):
                prod_score = min(prod_score, 5)
                _flag("product_accuracy", f"Compiled prompt missing mandatory product accuracy details for {lid}.")

    # 3. narrative_coherence
    nar_score = 9 if (scene.get("scene_objective") and scene.get("character_actions")) else 5
    if nar_score < 7:
        _flag("narrative_coherence", "Missing scene objective or character action.")

    # 4. scene_continuity
    cont_score = 9
    if not str(scene.get("previous_scene_continuity", "")).strip() or not str(scene.get("next_scene_continuity", "")).strip():
        cont_score = 5
        _flag("scene_continuity", "Missing explicit previous or next scene continuity bridge.")
    elif prev_scene and str(prev_scene.get("lighting", "")).strip().lower() != str(scene.get("lighting", "")).strip().lower():
        cont_score = 6
        _flag("scene_continuity", "Lighting drifted relative to previous scene.")

    # 5. dialogue_naturalness
    dlg = scene.get("dialogue") or []
    dlg_score = 9
    total_words = sum(len(str(d.get("line", d) if isinstance(d, dict) else d).split()) for d in dlg)
    if total_words > 26:
        dlg_score = 6
        _flag("dialogue_naturalness", f"Dialogue too dense ({total_words} words) for a {scene.get('duration_sec', 7.5)}s clip.")

    # 6. camera_feasibility
    cam_score = 9 if (scene.get("camera_framing") and scene.get("camera_movement")) else 5
    if cam_score < 7:
        _flag("camera_feasibility", "Missing clear camera framing or movement instruction.")

    # 7. lighting_consistency
    light_score = 9 if str(scene.get("lighting", "")).strip() else 5
    if light_score < 7:
        _flag("lighting_consistency", "Missing lighting specification.")

    # 8. brand_integration
    brand_score = 9
    if not story_parent.get("product_integration"):
        brand_score = 6
        _flag("brand_integration", "Missing organic product integration context.")

    # 9. cta_clarity
    cta_score = 9
    if scene.get("includes_cta"):
        cta_txt = str(campaign_parent.get("cta") or "").strip().lower()
        action_and_prompt = f"{scene.get('character_actions', '')} {ptxt}".lower()
        if cta_txt and cta_txt.split()[0] not in action_and_prompt and "cta" not in action_and_prompt:
            cta_score = 6
            _flag("cta_clarity", "Final scene missing clear CTA phrasing.")

    # 10. prompt_contradictions
    contra_score = 10
    if compiled.get("contradictions_resolved"):
        contra_score = 8
    raw_combined = f"{scene.get('environment', '')} {scene.get('lighting', '')} {scene.get('camera_movement', '')}".lower()
    for kind, ga, gb in _CONTRADICTION_PAIRS:
        if any(t in raw_combined for t in ga) and any(t in raw_combined for t in gb):
            contra_score = 4
            _flag("prompt_contradictions", f"Unresolved contradiction detected in {kind}.")

    # 11. flow_compatibility
    flow_score = 9
    leaks = detect_creative_tech_leaks(ptxt) + detect_backstage_or_realism_leaks(ptxt)
    if leaks:
        flow_score = 4
        _flag("flow_compatibility", f"Flow prompt contains disallowed leaks: {leaks[:2]}")
    if "[VISUAL & ACTION" not in ptxt or "[DIALOGUE & VOICE]" not in ptxt or "Duration:" not in ptxt:
        flow_score = min(flow_score, 5)
        _flag("flow_compatibility", "Compiled Flow prompt missing required separated Visual/Dialogue/Duration blocks.")
    if len(ptxt) > 1650:
        flow_score = min(flow_score, 6)
        _flag("flow_compatibility", f"Flow prompt exceeds compression budget ({len(ptxt)} chars).")

    scores = {
        "character_identity_consistency": char_score,
        "product_accuracy": prod_score,
        "narrative_coherence": nar_score,
        "scene_continuity": cont_score,
        "dialogue_naturalness": dlg_score,
        "camera_feasibility": cam_score,
        "lighting_consistency": light_score,
        "brand_integration": brand_score,
        "cta_clarity": cta_score,
        "prompt_contradictions": contra_score,
        "flow_compatibility": flow_score,
    }
    return scores, issues


def _apply_targeted_scene_fix(
    scene: dict[str, Any],
    failing_dims: set[str],
    locks: dict[str, Any],
    campaign_parent: dict[str, Any],
) -> list[str]:
    """Revise ONLY the failing fields of a single child scene without regenerating the campaign."""
    applied: list[str] = []
    _snapshot_version(
        scene,
        f"Targeted QC auto-revision for {sorted(failing_dims)}",
        ("character_actions", "dialogue", "environment", "camera_framing", "camera_movement", "lighting", "previous_scene_continuity", "next_scene_continuity", "compiled_flow_prompt"),
    )
    if "character_identity_consistency" in failing_dims and not (scene.get("lock_refs") or {}).get("character_locks"):
        first_lock = next(iter((locks.get("characters") or {}).keys()), "CHAR_001")
        scene.setdefault("lock_refs", {})["character_locks"] = [first_lock]
        applied.append("Attached canonical CHARACTER_LOCK")
    if "scene_continuity" in failing_dims:
        if not str(scene.get("previous_scene_continuity", "")).strip():
            scene["previous_scene_continuity"] = "Continues seamlessly from prior scene lighting, wardrobe, and room setup."
        if not str(scene.get("next_scene_continuity", "")).strip():
            scene["next_scene_continuity"] = "Maintains clean visual bridge into the next connected shot."
        scene["lighting"] = (locks.get("environments", {}).get("ENV_001") or {}).get("lighting") or campaign_parent["lighting"]
        applied.append("Repaired continuity bridges and lighting match")
    if "lighting_consistency" in failing_dims:
        scene["lighting"] = (locks.get("environments", {}).get("ENV_001") or {}).get("lighting") or campaign_parent["lighting"]
        applied.append("Aligned lighting to parent environment lock")
    if "camera_feasibility" in failing_dims:
        scene["camera_framing"] = scene.get("camera_framing") or "Medium close-up at eye level with clear safe zones"
        scene["camera_movement"] = scene.get("camera_movement") or "Smooth controlled dolly push-in"
        applied.append("Specified feasible camera framing and movement")
    if "dialogue_naturalness" in failing_dims:
        trimmed: list[dict[str, str]] = []
        for d in scene.get("dialogue") or []:
            if isinstance(d, dict):
                words = str(d.get("line", "")).split()[:18]
                trimmed.append({"character_id": d.get("character_id", ""), "line": " ".join(words)})
        if trimmed:
            scene["dialogue"] = trimmed
            applied.append("Trimmed dialogue to natural clip pacing")
    if "prompt_contradictions" in failing_dims:
        scene["camera_movement"] = _sanitize_visual_prose(campaign_parent.get("camera_direction", "Steady smooth cinema movement"))
        scene["lighting"] = _sanitize_visual_prose(campaign_parent.get("lighting", "Consistent warm key light"))
        applied.append("Resolved conflicting camera/lighting instructions")
    if "cta_clarity" in failing_dims and scene.get("includes_cta"):
        scene["character_actions"] = f"{scene.get('character_actions', '').rstrip('.')} with clear CTA '{campaign_parent['cta']}'."
        applied.append("Restored CTA beat in final scene")
    if "product_accuracy" in failing_dims:
        if not (scene.get("lock_refs") or {}).get("product_locks") and (locks.get("products") or {}):
            first_pl = next(iter(locks["products"].keys()))
            scene.setdefault("lock_refs", {})["product_locks"] = [first_pl]
        first_prod = next(iter((locks.get("products") or {}).values()), None)
        if first_prod:
            scene["product_placement"] = f"{first_prod['product_id']} held cleanly with exact shape and finish."
        applied.append("Restored PRODUCT_LOCK fidelity")
    if "narrative_coherence" in failing_dims:
        scene["scene_objective"] = scene.get("scene_objective") or "Advance story naturally toward clarity"
        scene["character_actions"] = scene.get("character_actions") or "Character reacts naturally in the story environment."
        applied.append("Repaired scene objective and action")
    if "flow_compatibility" in failing_dims or applied:
        scene["character_actions"] = _sanitize_visual_prose(scene.get("character_actions", ""))
        scene["environment"] = _sanitize_visual_prose(scene.get("environment", ""))
        scene["compiled_flow_prompt"] = compile_flow_prompt(scene, locks, campaign_parent, max_chars=1450)
        applied.append("Recompiled clean Flow prompt")
    return applied


def evaluate_prompt_pipeline_qc(
    pipeline: dict[str, Any],
    *,
    auto_revise: bool = True,
    max_rounds: int = 2,
) -> dict[str, Any]:
    """SECTION 7 (STEP 11): Evaluate 11 QC dimensions (1-10); target-revise any scene with score < 7."""
    auto_revisions: list[dict[str, Any]] = list((pipeline.get("quality_control") or {}).get("auto_revisions") or [])

    for _round in range(1, (max_rounds if auto_revise else 1) + 1):
        scene_scores: dict[str, dict[str, int]] = {}
        all_issues: list[dict[str, Any]] = []
        failing_by_scene: dict[str, set[str]] = {}

        scenes = pipeline.get("scenes") or []
        for idx, sc in enumerate(scenes):
            prev_sc = scenes[idx - 1] if idx > 0 else None
            sc_scores, sc_issues = _score_scene_dimensions(
                sc,
                pipeline["locks"],
                pipeline["campaign_parent"],
                pipeline["story_parent"],
                prev_sc,
            )
            scene_scores[sc["scene_id"]] = sc_scores
            sc["qc_report"] = {"scores": sc_scores, "issues": sc_issues}
            all_issues.extend(sc_issues)
            low_dims = {d for d, val in sc_scores.items() if val < 7}
            if low_dims:
                failing_by_scene[sc["scene_id"]] = low_dims

        agg_dims: dict[str, float] = {}
        for dim in QC_DIMENSIONS:
            vals = [scene_scores[sid][dim] for sid in scene_scores]
            agg_dims[dim] = round(sum(vals) / max(1, len(vals)), 2)

        critical_low = [d for d in CRITICAL_QC_DIMENSIONS if agg_dims.get(d, 0) < 7]
        any_scene_low = bool(failing_by_scene)
        if not auto_revise or (not critical_low and not any_scene_low):
            overall = round(sum(agg_dims.values()) / len(QC_DIMENSIONS), 2)
            qc = {
                "evaluated_at": utc_now_iso(),
                "dimensions": agg_dims,
                "overall_score": overall,
                "passed": not critical_low and all(v >= 7 for v in agg_dims.values()),
                "critical_blockers": critical_low,
                "scene_scores": scene_scores,
                "issues": all_issues,
                "auto_revisions": auto_revisions,
            }
            pipeline["quality_control"] = qc
            return qc

        # Targeted revision ONLY for failing scenes
        for sc in scenes:
            f_dims = failing_by_scene.get(sc["scene_id"])
            if not f_dims:
                continue
            fixes = _apply_targeted_scene_fix(sc, f_dims, pipeline["locks"], pipeline["campaign_parent"])
            auto_revisions.append({
                "round": _round,
                "scene_id": sc["scene_id"],
                "new_version": sc["version"],
                "failing_dimensions": sorted(f_dims),
                "fixes_applied": fixes,
                "timestamp": utc_now_iso(),
            })

    # Final evaluation pass after max_rounds
    return evaluate_prompt_pipeline_qc(pipeline, auto_revise=False)


def export_script_package(
    brand_id: str,
    campaign_id: str,
    *,
    pipeline: dict[str, Any] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """STEP 15 (SECTION 6): Export complete Script Output Format (A-M) and per-scene Flow prompt files."""
    if pipeline is None:
        _, _, camp_dir, pipeline = _load_pipeline(brand_id, campaign_id, workspace_root=workspace_root)
    else:
        root = resolve_workspace(workspace_root)
        camp_dir = resolve_campaign_dir(root, campaign_id, slugify(brand_id))

    out_dir = _pipeline_dir(camp_dir)
    flow_dir = out_dir / "flow-prompts"
    flow_dir.mkdir(parents=True, exist_ok=True)

    cp = pipeline["campaign_parent"]
    sp = pipeline["story_parent"]
    chars = pipeline["characters"]
    prods = pipeline["products"]
    locks = pipeline["locks"]
    scenes = pipeline["scenes"]
    qc = pipeline["quality_control"]
    dep = pipeline["dependency_map"]

    scene_prompt_files: list[str] = []
    for sc in scenes:
        fp_txt = flow_dir / f"{sc['scene_id']}.txt"
        content = (
            "DRAFT SCAFFOLD ONLY — NOT APPROVED FOR PROVIDER SUBMISSION. Replace with an APPROVED GPT-authored prompt record and pass scripts/gpt_prompt_gate.py.\n"
            f"SCENE: {sc['scene_id']} (v{sc['version']}) | DURATION: {sc['duration_sec']}s\n"
            f"LOCKS: CHAR={sc['lock_refs'].get('character_locks')} PROD={sc['lock_refs'].get('product_locks')} "
            f"STYLE={sc['lock_refs'].get('style_lock')} ENV={sc['lock_refs'].get('environment_lock')}\n\n"
            f"{sc['compiled_flow_prompt']['prompt_text']}\n"
        )
        write_text_atomic(fp_txt, content)
        scene_prompt_files.append(str(fp_txt.resolve()))

    def _kv_bullets(obj: dict[str, Any], skip: set[str]) -> str:
        return "\n".join(f"- **{k.replace('_', ' ').title()}:** {v}" for k, v in obj.items() if k not in skip)

    char_bible_md = "\n\n".join(
        f"### {c['display_name']} (`{c['lock_id']}` / `{c['character_id']}`, v{c['version']})\n"
        f"- **Physical:** {c['physical_appearance']}\n"
        f"- **Face:** {c['face_structure']} | **Skin:** {c['skin_tone']} | **Hair:** {c['hair']}\n"
        f"- **Clothing & Accessories:** {c['clothing']} | {c['accessories']}\n"
        f"- **Voice & Style:** {c['voice_characteristics']} ({c['speaking_style']})\n"
        f"- **Emotional Range & Movement:** {c['emotional_range']} | {c['movement_characteristics']}\n"
        f"- **Reference Status:** `{c['reference_generation_status']}` ({len(c.get('reference_images', []))} image(s))\n"
        f"- **Negative Prompts:** {'; '.join(c['negative_prompts'])}"
        for c in chars
    )

    prod_bible_md = "\n\n".join(
        f"### {p['product_name']} (`{p['lock_id']}` / `{p['product_id']}`, v{p['version']})\n"
        f"- **Appearance:** {p['product_appearance']}\n"
        f"- **Shape / Color / Material / Texture:** {p['shape']} | {p['color']} | {p['material']} | {p['texture']}\n"
        f"- **Packaging & Logo:** {p['packaging']} | {p['logo']}\n"
        f"- **Dimensions & Details:** {p['dimensions_proportions']} | {p['distinctive_visual_details']}\n"
        f"- **Mandatory Accuracy:** {p['mandatory_product_accuracy']}\n"
        f"- **Forbidden Alterations:** {'; '.join(p['forbidden_alterations'])}"
        for p in prods
    )

    scene_script_md = "\n\n".join(
        f"### Scene {s['order']}: `{s['scene_id']}` (v{s['version']}, {s['duration_sec']}s)\n"
        f"- **Objective:** {s['scene_objective']}\n"
        f"- **Locks:** Characters `{', '.join(s['lock_refs']['character_locks'])}` | Products `{', '.join(s['lock_refs']['product_locks']) or 'None'}` | Style `{s['lock_refs']['style_lock']}` | Env `{s['lock_refs']['environment_lock']}`\n"
        f"- **Action:** {s['character_actions']}\n"
        f"- **Camera & Lighting:** {s['camera_framing']} ({s['camera_movement']}) | {s['lighting']}\n"
        f"- **Mood & Sound:** {s['mood']} | {s['sound']}\n"
        f"- **Product Placement:** {s['product_placement']}\n"
        f"- **Continuity:** Prev: {s['previous_scene_continuity']} -> Next: {s['next_scene_continuity']}\n"
        f"- **Transition:** {s['visual_transition']}"
        for s in scenes
    )

    flow_prompts_md = "\n\n".join(
        f"### Compiler Draft — `{s['scene_id']}` (v{s['version']}) — NOT PROVIDER-READY\n> Deterministic scaffold only. GPT must author and approve the final destination-specific prompt; validate it with gpt_prompt_gate.py.\n\n```text\n{s['compiled_flow_prompt']['prompt_text']}\n```"
        for s in scenes
    )

    dialogue_md = "\n".join(
        f"- **{s['scene_id']} ({s['duration_sec']}s):** "
        + (" | ".join(f"{d.get('character_id', 'speaker')}: \"{d.get('line', '')}\"" for d in (s.get("dialogue") or [])) or "Visual beat only")
        for s in scenes
    )

    continuity_md = "\n".join(
        f"- [x] `{s['scene_id']}`: Locks `{s['lock_refs']}` | Prev: {s['previous_scene_continuity']} | Next: {s['next_scene_continuity']}"
        for s in scenes
    )

    neg_library = sorted({
        *(cp.get("negative_constraints") or []),
        *[n for c in chars for n in (c.get("negative_prompts") or [])],
        *[n for p in prods for n in (p.get("forbidden_alterations") or [])],
    })

    qc_md = "\n".join(f"- **{k}:** {v}/10" for k, v in (qc.get("dimensions") or {}).items())

    master_md = f"""# Production Flow Script Package — {pipeline['brief']['brand_name']} (`{pipeline['campaign_id']}`)

Generated: {utc_now_iso()} | Pipeline v{pipeline['pipeline_version']} | QC Overall: **{qc.get('overall_score', 0)}/10** (`passed={qc.get('passed')}`)

> {MODEL_PRESERVATION_DISCLAIMER}

## A. Campaign Master Prompt (Level 1 — v{cp['version']})
{_kv_bullets(cp, {'version', 'history', 'locked', 'parent_hash', 'mandatory_restrictions', 'negative_constraints'})}

## B. Story Master Prompt (Level 2 — v{sp['version']})
{_kv_bullets(sp, {'version', 'history', 'parent_hash', 'scene_transitions', 'emotional_progression'})}
- **Emotional Progression:** {' -> '.join(sp['emotional_progression'])}
- **Scene Transitions:** {'; '.join(sp['scene_transitions'])}

## C. Character Bible (Level 3)
{char_bible_md}

## D. Product Bible (Level 4)
{prod_bible_md}

## E. Visual Style Bible
- **Style Lock (`STYLE_001`):** {locks['styles']['STYLE_001']['visual_grammar']}
- **Environment Lock (`ENV_001`):** {locks['environments']['ENV_001']['description']} | {locks['environments']['ENV_001']['lighting']}

## F. Complete Storyline
- **Hook:** {sp['hook']}
- **Beginning:** {sp['beginning']}
- **Conflict:** {sp['conflict']}
- **Resolution:** {sp['resolution']}
- **Product Integration:** {sp['product_integration']}

## G. Scene-by-Scene Script (Level 5)
{scene_script_md}

## H. Compiler Drafts — GPT Authoring Required Before Provider Submission
{flow_prompts_md}

## I. Voice and Dialogue Script
{dialogue_md}

## J. Continuity Checklist
{continuity_md}

## K. Negative Prompt Library
{chr(10).join(f'- {item}' for item in neg_library)}

## L. Campaign CTA
- **Primary CTA:** {cp['cta']}
- **Placement:** {sp['cta_placement']}

## M. Prompt Dependency Map & Autonomous Quality Control
- **Nodes:** {len(dep['nodes'])} | **Edges:** {len(dep['edges'])}
- **Parent Impact Keys:** {', '.join(sorted(dep['parent_field_impact'].keys()))}

### Quality Control Scores (1-10)
{qc_md}
"""
    md_path = out_dir / "MASTER_SCRIPT_PACKAGE.md"
    txt_path = out_dir / "MASTER_SCRIPT_PACKAGE.txt"
    write_text_atomic(md_path, master_md)
    write_text_atomic(txt_path, _markdown_to_plain_text(master_md))

    # Sync concise Flow export under prompts/google-flow/ for existing dashboard discovery
    gf_path = camp_dir / "prompts" / "google-flow" / "compiled-flow-prompts.md"
    write_text_atomic(gf_path, f"# Compiler Drafts — NOT PROVIDER-READY ({pipeline['campaign_id']})\n\n{flow_prompts_md}\n")

    exports = {
        "pipeline_json": str(_pipeline_path(camp_dir).resolve()),
        "master_md": str(md_path.resolve()),
        "master_txt": str(txt_path.resolve()),
        "google_flow_md": str(gf_path.resolve()),
        "scene_prompt_files": scene_prompt_files,
        "sections_included": list("ABCDEFGHIJKLM"),
    }
    pipeline["exports"] = exports
    _save_pipeline(camp_dir, pipeline)
    return exports


def run_autonomous_script_pipeline(
    brand_id: str,
    brief_input: str | dict[str, Any],
    *,
    campaign_id: str | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Execute the full 15-Step Autonomous Script Generation Workflow end-to-end."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brief = interpret_campaign_brief(norm_brand, brief_input, campaign_id=campaign_id, workspace_root=root)
    camp_id = brief["campaign_id"]

    # Ensure campaign folder & campaign.json exist cleanly without breaking existing workflows
    camp_dir = resolve_campaign_dir(root, camp_id, norm_brand)
    if not (camp_dir / "campaign.json").exists():
        import importlib.util
        spec = importlib.util.spec_from_file_location("workspace_manager", SCRIPTS_DIR / "asset-manager" / "workspace_manager.py")
        wm = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(wm)
        prefix = f"{norm_brand}-"
        camp_name = camp_id[len(prefix):] if camp_id.startswith(prefix) else camp_id
        obj_low = brief["campaign_objective"].lower()
        schema_obj = "awareness" if "aware" in obj_low else ("consideration" if "consider" in obj_low else "conversion")
        created = wm.create_campaign(
            norm_brand,
            camp_name,
            schema_obj,
            "creative-production",
            workspace_root=root,
            prompt=brief.get("raw_brief_text") or brief["campaign_objective"],
            target_audience=brief.get("target_audience", ""),
            channels=[brief.get("platform", "instagram-reels")],
        )
        camp_id = created["campaign_id"]
        brief["campaign_id"] = camp_id
        camp_dir = resolve_campaign_dir(root, camp_id, norm_brand)

    refs = brief["reference_assets"]
    campaign_parent = build_campaign_parent_prompt(brief)
    story_parent = build_story_parent_prompt(brief, campaign_parent)
    characters = build_character_child_prompts(brief, refs)
    products = build_product_child_prompts(brief, refs)
    locks = _build_locks(brief, characters, products)
    scenes = build_scene_child_prompts(brief, campaign_parent, story_parent, characters, products, locks)
    dep_map = build_dependency_map(campaign_parent, story_parent, characters, products, scenes)

    pipeline: dict[str, Any] = {
        "contract_validation": {},
        "brand_id": norm_brand,
        "campaign_id": camp_id,
        "isolation_scope": f"brand:{norm_brand}",
        "pipeline_version": 1,
        "brief": brief,
        "locks": locks,
        "campaign_parent": campaign_parent,
        "story_parent": story_parent,
        "characters": characters,
        "products": products,
        "scenes": scenes,
        "dependency_map": dep_map,
        "quality_control": {},
        "workflow_steps": [
            {"step": i + 1, "name": name, "status": "COMPLETED"}
            for i, name in enumerate(WORKFLOW_STEP_NAMES)
        ],
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
    }

    evaluate_prompt_pipeline_qc(pipeline, auto_revise=True)
    pipeline["contract_validation"] = validate_prompt_contract(pipeline)
    pipeline["dependency_map"] = build_dependency_map(
        pipeline["campaign_parent"],
        pipeline["story_parent"],
        pipeline["characters"],
        pipeline["products"],
        pipeline["scenes"],
    )
    exports = export_script_package(norm_brand, camp_id, pipeline=pipeline, workspace_root=root)
    return {**pipeline, "exports": exports}


def get_prompt_pipeline(brand_id: str, campaign_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Load the persisted prompt pipeline for a brand/campaign."""
    _, _, _, data = _load_pipeline(brand_id, campaign_id, workspace_root=workspace_root)
    return data


def update_parent_prompt(
    brand_id: str,
    campaign_id: str,
    updates: dict[str, Any],
    *,
    target: str = "campaign_parent",
    reason: str = "User parent prompt update",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Update Level 1 Campaign Parent or Level 2 Story Parent with version snapshot & changed-field tracking."""
    _, _, camp_dir, pipeline = _load_pipeline(brand_id, campaign_id, workspace_root=workspace_root)
    if target not in {"campaign_parent", "story_parent"}:
        raise ValueError("target must be 'campaign_parent' or 'story_parent'.")

    obj = pipeline[target]
    changed_fields: list[str] = []
    for k, v in (updates or {}).items():
        if k in {"version", "history", "locked", "parent_hash"}:
            continue
        if obj.get(k) != v:
            changed_fields.append(k)

    if not changed_fields:
        return {"updated": False, "target": target, "version": obj["version"], "changed_fields": []}

    snapshot_keys = tuple(k for k in obj.keys() if k not in {"version", "history", "parent_hash"})
    _snapshot_version(obj, reason, snapshot_keys)
    for k in changed_fields:
        val = updates[k]
        obj[k] = _sanitize_visual_prose(val) if isinstance(val, str) and k not in {"cta"} else val
    if target == "campaign_parent":
        obj["parent_hash"] = _canonical_hash({k: v for k, v in obj.items() if k not in {"history", "parent_hash"}})
        _sync_locks_from_parents(pipeline)

    pending = set(pipeline.get("pending_parent_changes") or [])
    pending.update(changed_fields if target == "campaign_parent" else [f"story:{f}" for f in changed_fields])
    pipeline["pending_parent_changes"] = sorted(pending)
    pipeline["pipeline_version"] = int(pipeline.get("pipeline_version", 1)) + 1
    _save_pipeline(camp_dir, pipeline)
    return {"updated": True, "target": target, "version": obj["version"], "changed_fields": changed_fields}


def update_character_prompt(
    brand_id: str,
    campaign_id: str,
    character_id: str,
    updates: dict[str, Any],
    *,
    reason: str = "Character prompt edit",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Update a Level 3 Character Child Prompt, refresh its CHAR_XXX lock, and mark pending propagation."""
    _, _, camp_dir, pipeline = _load_pipeline(brand_id, campaign_id, workspace_root=workspace_root)
    cid = slugify(character_id)
    char = next((c for c in pipeline["characters"] if c["character_id"] == cid), None)
    if not char:
        raise FileNotFoundError(f"Character '{cid}' not found in pipeline.")

    changed_fields = [k for k, v in (updates or {}).items() if k not in {"character_id", "lock_id", "version", "history"} and char.get(k) != v]
    if not changed_fields:
        return {"updated": False, "character_id": cid, "version": char["version"], "changed_fields": []}

    snap_keys = tuple(k for k in char.keys() if k not in {"version", "history"})
    _snapshot_version(char, reason, snap_keys)
    for k in changed_fields:
        char[k] = _sanitize_visual_prose(updates[k]) if isinstance(updates[k], str) else updates[k]

    pipeline["locks"] = _build_locks(pipeline["brief"], pipeline["characters"], pipeline["products"])
    pending = set(pipeline.get("pending_parent_changes") or [])
    pending.add(f"character:{cid}")
    pipeline["pending_parent_changes"] = sorted(pending)
    _save_pipeline(camp_dir, pipeline)
    return {"updated": True, "character_id": cid, "lock_id": char["lock_id"], "version": char["version"], "changed_fields": changed_fields}


def update_product_prompt(
    brand_id: str,
    campaign_id: str,
    product_id: str,
    updates: dict[str, Any],
    *,
    reason: str = "Product prompt edit",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Update a Level 4 Product Child Prompt, refresh its PROD_XXX lock, and mark pending propagation."""
    _, _, camp_dir, pipeline = _load_pipeline(brand_id, campaign_id, workspace_root=workspace_root)
    pid = slugify(product_id)
    prod = next((p for p in pipeline["products"] if p["product_id"] == pid), None)
    if not prod:
        raise FileNotFoundError(f"Product '{pid}' not found in pipeline.")

    changed_fields = [k for k, v in (updates or {}).items() if k not in {"product_id", "lock_id", "version", "history"} and prod.get(k) != v]
    if not changed_fields:
        return {"updated": False, "product_id": pid, "version": prod["version"], "changed_fields": []}

    snap_keys = tuple(k for k in prod.keys() if k not in {"version", "history"})
    _snapshot_version(prod, reason, snap_keys)
    for k in changed_fields:
        prod[k] = _sanitize_visual_prose(updates[k]) if isinstance(updates[k], str) else updates[k]

    pipeline["locks"] = _build_locks(pipeline["brief"], pipeline["characters"], pipeline["products"])
    pending = set(pipeline.get("pending_parent_changes") or [])
    pending.add(f"product:{pid}")
    pipeline["pending_parent_changes"] = sorted(pending)
    _save_pipeline(camp_dir, pipeline)
    return {"updated": True, "product_id": pid, "lock_id": prod["lock_id"], "version": prod["version"], "changed_fields": changed_fields}


def update_scene_prompt(
    brand_id: str,
    campaign_id: str,
    scene_id: str,
    updates: dict[str, Any],
    *,
    reason: str = "Manual scene prompt edit",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Edit a single Level 5 Scene Child Prompt, version it, and recompile ONLY that scene."""
    _, _, camp_dir, pipeline = _load_pipeline(brand_id, campaign_id, workspace_root=workspace_root)
    sid = slugify(scene_id)
    scene = next((s for s in pipeline["scenes"] if s["scene_id"] == sid), None)
    if not scene:
        raise FileNotFoundError(f"Scene '{sid}' not found.")

    snap_keys = tuple(k for k in scene.keys() if k not in {"version", "history"})
    _snapshot_version(scene, reason, snap_keys)
    for k, v in (updates or {}).items():
        if k in {"scene_id", "order", "version", "history", "compiled_flow_prompt"}:
            continue
        scene[k] = _sanitize_visual_prose(v) if isinstance(v, str) else v

    scene["compiled_flow_prompt"] = compile_flow_prompt(scene, pipeline["locks"], pipeline["campaign_parent"])
    evaluate_prompt_pipeline_qc(pipeline, auto_revise=False)
    exports = export_script_package(brand_id, campaign_id, pipeline=pipeline, workspace_root=workspace_root)
    return {"scene_id": sid, "version": scene["version"], "compiled_flow_prompt": scene["compiled_flow_prompt"], "exports": exports}


def regenerate_single_scene(
    brand_id: str,
    campaign_id: str,
    scene_id: str,
    *,
    directive: str = "",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """STEP 13: Regenerate a single scene cleanly without altering or regenerating any other scene."""
    _, _, camp_dir, pipeline = _load_pipeline(brand_id, campaign_id, workspace_root=workspace_root)
    sid = slugify(scene_id)
    scenes = pipeline["scenes"]
    idx = next((i for i, s in enumerate(scenes) if s["scene_id"] == sid), None)
    if idx is None:
        raise FileNotFoundError(f"Scene '{sid}' not found.")

    old_scene = scenes[idx]
    snap_keys = tuple(k for k in old_scene.keys() if k not in {"version", "history"})
    _snapshot_version(old_scene, f"Single scene regeneration ({directive or 'fresh beat'})", snap_keys)

    beat = _scene_template_beat(old_scene["order"], len(scenes), pipeline["brief"], pipeline["characters"], pipeline["products"])
    if directive.strip():
        clean_dir = _sanitize_visual_prose(directive.strip())
        old_scene["character_actions"] = f"{beat['actions']} Focus: {clean_dir}."
        old_scene["exact_generation_instructions"] = f"Regenerated {old_scene['duration_sec']}s shot incorporating: {clean_dir}."
    else:
        old_scene["character_actions"] = beat["actions"]
    old_scene["camera_framing"] = beat["camera_framing"]
    old_scene["camera_movement"] = beat["camera_movement"]
    old_scene["compiled_flow_prompt"] = compile_flow_prompt(old_scene, pipeline["locks"], pipeline["campaign_parent"])

    evaluate_prompt_pipeline_qc(pipeline, auto_revise=True)
    exports = export_script_package(brand_id, campaign_id, pipeline=pipeline, workspace_root=workspace_root)
    return {
        "regenerated_scene_id": sid,
        "new_version": old_scene["version"],
        "unaffected_scene_ids": [s["scene_id"] for s in scenes if s["scene_id"] != sid],
        "compiled_flow_prompt": old_scene["compiled_flow_prompt"],
        "exports": exports,
    }


def propagate_parent_changes(
    brand_id: str,
    campaign_id: str,
    *,
    changed_fields: list[str] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """STEP 14: Selectively propagate parent/character/product changes ONLY to affected child scenes."""
    _, _, camp_dir, pipeline = _load_pipeline(brand_id, campaign_id, workspace_root=workspace_root)
    fields = list(changed_fields or pipeline.get("pending_parent_changes") or [])
    if not fields:
        return {"propagated": False, "affected_scenes": [], "preserved_scenes": [s["scene_id"] for s in pipeline["scenes"]]}

    dep_impact = pipeline["dependency_map"]["parent_field_impact"]
    affected_ids: set[str] = set()
    for f in fields:
        clean_f = f.removeprefix("story:")
        if clean_f in dep_impact:
            affected_ids.update(dep_impact[clean_f])
        elif clean_f in {"story_concept", "hook", "beginning", "conflict", "resolution", "product_integration"}:
            affected_ids.update(s["scene_id"] for s in pipeline["scenes"])
        elif clean_f == "cta_placement":
            affected_ids.update(dep_impact.get("cta", []))
        else:
            affected_ids.update(s["scene_id"] for s in pipeline["scenes"])

    cp = pipeline["campaign_parent"]
    sp = pipeline["story_parent"]
    locks = pipeline["locks"]
    char_versions = {c["character_id"]: c["version"] for c in pipeline["characters"]}
    prod_versions = {p["product_id"]: p["version"] for p in pipeline["products"]}

    updated_scenes: list[str] = []
    preserved_scenes: list[str] = []
    for sc in pipeline["scenes"]:
        if sc["scene_id"] not in affected_ids:
            preserved_scenes.append(sc["scene_id"])
            continue

        snap_keys = tuple(k for k in sc.keys() if k not in {"version", "history"})
        _snapshot_version(sc, f"Selective propagation from {fields}", snap_keys)

        if any(f in fields for f in ("lighting", "lighting_consistency")):
            sc["lighting"] = _sanitize_visual_prose(cp["lighting"])
        if any(f in fields for f in ("camera_direction", "camera_language")):
            sc["camera_movement"] = _sanitize_visual_prose(cp["camera_direction"])
        if "environment" in fields:
            sc["environment"] = _sanitize_visual_prose(cp["environment"])
        if "cta" in fields and sc.get("includes_cta"):
            sc["dialogue"] = [{"character_id": sc["characters_present"][0], "line": f"Start today: {cp['cta']}"}]
            sc["character_actions"] = f"{sc['character_actions'].split('CTA:')[0].strip()} CTA: {cp['cta']}."
        if any(f in fields for f in ("negative_constraints", "mandatory_restrictions")):
            sc["negative_constraints"] = list(cp["negative_constraints"])

        sc["inherited_from"] = {
            "campaign_parent_version": cp["version"],
            "story_parent_version": sp["version"],
            "character_versions": {cid: char_versions[cid] for cid in sc.get("characters_present", []) if cid in char_versions},
            "product_versions": {
                locks["products"][pl]["product_id"]: prod_versions[locks["products"][pl]["product_id"]]
                for pl in (sc.get("lock_refs") or {}).get("product_locks", [])
                if pl in locks["products"]
            },
        }
        sc["compiled_flow_prompt"] = compile_flow_prompt(sc, locks, cp)
        updated_scenes.append(sc["scene_id"])

    pipeline["pending_parent_changes"] = []
    pipeline["dependency_map"] = build_dependency_map(cp, sp, pipeline["characters"], pipeline["products"], pipeline["scenes"])
    evaluate_prompt_pipeline_qc(pipeline, auto_revise=True)
    exports = export_script_package(brand_id, campaign_id, pipeline=pipeline, workspace_root=workspace_root)
    return {
        "propagated": True,
        "changed_fields": fields,
        "affected_scenes": updated_scenes,
        "preserved_scenes": preserved_scenes,
        "exports": exports,
    }


def rollback_prompt_version(
    brand_id: str,
    campaign_id: str,
    target: str,
    to_version: int,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Rollback campaign_parent, story_parent, character:<id>, product:<id>, or scene:<id> to a previous version."""
    _, _, camp_dir, pipeline = _load_pipeline(brand_id, campaign_id, workspace_root=workspace_root)

    obj: dict[str, Any] | None = None
    if target in {"campaign_parent", "story_parent"}:
        obj = pipeline[target]
    elif target.startswith("character:"):
        cid = slugify(target.split(":", 1)[1])
        obj = next((c for c in pipeline["characters"] if c["character_id"] == cid), None)
    elif target.startswith("product:"):
        pid = slugify(target.split(":", 1)[1])
        obj = next((p for p in pipeline["products"] if p["product_id"] == pid), None)
    elif target.startswith("scene:"):
        sid = slugify(target.split(":", 1)[1])
        obj = next((s for s in pipeline["scenes"] if s["scene_id"] == sid), None)
    else:
        raise ValueError(f"Unsupported rollback target: {target}")

    if not obj:
        raise FileNotFoundError(f"Rollback target '{target}' not found.")

    snap_rec = next((h for h in (obj.get("history") or []) if int(h.get("version", -1)) == int(to_version)), None)
    if not snap_rec:
        raise ValueError(f"Version {to_version} not found in history for '{target}'.")

    cur_keys = tuple(k for k in obj.keys() if k not in {"version", "history", "parent_hash"})
    _snapshot_version(obj, f"Pre-rollback snapshot before reverting to v{to_version}", cur_keys)
    for k, v in snap_rec["snapshot"].items():
        obj[k] = copy.deepcopy(v)
    if target == "campaign_parent":
        obj["parent_hash"] = _canonical_hash({k: v for k, v in obj.items() if k not in {"history", "parent_hash"}})
        _sync_locks_from_parents(pipeline)
    if target.startswith("character:") or target.startswith("product:"):
        pipeline["locks"] = _build_locks(pipeline["brief"], pipeline["characters"], pipeline["products"])
    if target.startswith("scene:"):
        obj["compiled_flow_prompt"] = compile_flow_prompt(obj, pipeline["locks"], pipeline["campaign_parent"])

    exports = export_script_package(brand_id, campaign_id, pipeline=pipeline, workspace_root=workspace_root)
    return {"rolled_back": True, "target": target, "restored_from_version": int(to_version), "new_version": obj["version"], "exports": exports}
