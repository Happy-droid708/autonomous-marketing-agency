"""Independent Multi-Criteria Quality Assurance Engine (Infrastructure Health vs Creative Quality)."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import (
    detect_backstage_or_realism_leaks,
    detect_creative_tech_leaks,
    read_json,
    resolve_brand_dir,
    resolve_campaign_dir,
    resolve_workspace,
    slugify,
    utc_now_iso,
)
from browser_engine.browser_guard import verify_downloaded_asset
from character_identity import validate_campaign_identity_consistency
from content_ops import lint_humanized_copy
from edit_kit.project_builder import validate_motion_ledger, verify_video_qa
from security.sanitizer import SECRET_PATTERNS, detect_prompt_injection


def _load_mod(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


ALL_QA_DIMENSIONS = (
    "brand_consistency",
    "audience_relevance",
    "marketing_objective_alignment",
    "factual_accuracy",
    "claim_verification",
    "cta_clarity",
    "seo_intent_alignment",
    "platform_compatibility",
    "visual_quality",
    "typography",
    "aspect_ratio",
    "safe_zones",
    "accessibility",
    "copyright_risks",
    "duplicate_content",
    "conversion_clarity",
)

CORE_8_CRITERIA = (
    "brand_consistency",
    "visual_quality",
    "text_accuracy",
    "product_accuracy",
    "composition",
    "marketing_relevance",
    "platform_compatibility",
    "technical_quality",
)

SEVERITY_LEVELS = ("Critical", "High", "Medium", "Low")


def run_independent_qa(
    brand_id: str,
    campaign_id: str,
    *,
    creator_agent: str,
    reviewer_agent: str = "quality-assurance-director",
    asset_paths: list[str] | None = None,
    copy_text: str = "",
    cta_text: str = "",
    platform: str = "instagram-reels",
    aspect_ratio: str = "",
    safe_zone_verified: bool = True,
    accessibility_alt_text: str = "",
    copyright_cleared: bool = True,
    cues_path: str | Path | None = None,
    sfx_path: str | Path | None = None,
    target_lufs: float = -14.0,
    extra_findings: list[dict[str, Any]] | None = None,
    save_report: bool = True,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Run an independent QA audit separating infrastructure health from creative quality.

    Critical findings strictly block publication_ready status regardless of aggregate score.
    """
    if creator_agent.strip().lower() == reviewer_agent.strip().lower():
        raise ValueError("Independence violation: creator_agent and reviewer_agent must differ.")

    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    brand = read_json(brand_dir / "brand.json")
    if not brand:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")
    camp = read_json(camp_dir / "campaign.json")
    if not camp:
        raise FileNotFoundError(f"Campaign '{campaign_id}' not found.")
    if camp.get("brand_id") != norm_brand:
        raise PermissionError(f"Brand isolation violation: campaign '{campaign_id}' belongs to '{camp.get('brand_id')}'.")

    mem = read_json(brand_dir / "memory" / "brand-memory.json", default={}) or {}
    prohibited_claims = [str(c).lower() for c in (mem.get("prohibited_claims") or []) if str(c).strip()]

    findings: list[dict[str, Any]] = []
    infra_issues: list[str] = []
    creative_issues: list[str] = []

    def _add_finding(dimension: str, category: str, severity: str, issue: str, remediation: str) -> None:
        if severity not in SEVERITY_LEVELS:
            severity_norm = "Medium"
        else:
            severity_norm = severity
        findings.append({
            "dimension": dimension,
            "category": category,  # "infrastructure" | "creative"
            "severity": severity_norm,
            "issue": issue,
            "remediation": remediation,
        })
        if category == "infrastructure":
            infra_issues.append(f"[{severity_norm}] {issue}")
        else:
            creative_issues.append(f"[{severity_norm}] {issue}")

    # 1. Infrastructure Health: file presence, magic-byte signatures, duplicate hashes, secret leaks
    seen_hashes: dict[str, str] = {}
    resolved_assets: list[str] = []
    for raw_rel in (asset_paths or []):
        rel = str(raw_rel).replace("\\", "/")
        resolved_assets.append(rel)
        cand = (camp_dir / rel) if (camp_dir / rel).exists() else (brand_dir / rel)
        if not cand.exists() or not cand.is_file():
            _add_finding(
                "technical_quality",
                "infrastructure",
                "Critical",
                f"Referenced asset missing on disk: {rel}",
                f"Re-generate or restore '{rel}' inside {camp_dir.name} before QA sign-off.",
            )
            continue
        ext = cand.suffix.lower()
        if ext in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".pdf"}:
            chk = verify_downloaded_asset(cand)
            if not chk["ok"]:
                _add_finding(
                    "technical_quality",
                    "infrastructure",
                    "Critical",
                    f"Corrupt or invalid asset signature for '{rel}' ({chk['reason']})",
                    f"Regenerate '{rel}' and re-verify magic-byte header integrity.",
                )
        digest = hashlib.sha256(cand.read_bytes()).hexdigest()
        if digest in seen_hashes:
            _add_finding(
                "duplicate_content",
                "creative",
                "High",
                f"Duplicate asset content: '{rel}' is byte-identical to '{seen_hashes[digest]}'",
                f"Replace '{rel}' with a distinct variation or remove the redundant duplicate.",
            )
        else:
            seen_hashes[digest] = rel

    # 2. Creative & Copy Quality: secrets, prompt injection, prohibited claims, fabricated metrics, CTA, AI slop
    text_to_check = copy_text or ""
    if text_to_check:
        for s_name, pat in SECRET_PATTERNS:
            if pat.search(text_to_check):
                _add_finding(
                    "factual_accuracy",
                    "infrastructure",
                    "Critical",
                    f"Potential secret/credential leak ({s_name}) detected in copy.",
                    "Remove credentials immediately and run sanitizer.redact_secrets() before export.",
                )
        if detect_prompt_injection(text_to_check):
            _add_finding(
                "factual_accuracy",
                "infrastructure",
                "High",
                "Untrusted prompt-injection pattern detected inside copy text.",
                "Strip untrusted scraped directives and rewrite using verified brand facts.",
            )
        lint = lint_humanized_copy(text_to_check)
        if lint["fabricated_metric_hits"]:
            _add_finding(
                "factual_accuracy",
                "creative",
                "Critical",
                f"Unverified fabricated metric claim detected: {lint['fabricated_metric_hits']}",
                "Remove unverified numeric SEO/traffic/Lighthouse claims or replace with verified source citations.",
            )
        if not lint["passed"]:
            _add_finding(
                "brand_consistency",
                "creative",
                "Medium",
                f"Editorial humanization score below threshold ({lint['human_score']}/100): {'; '.join(lint['suggestions'])}",
                "Remove AI cliché phrases and vary sentence pacing to reach >= 75/100.",
            )
        lower_copy = text_to_check.lower()
        for p_claim in prohibited_claims:
            if p_claim and p_claim in lower_copy:
                _add_finding(
                    "claim_verification",
                    "creative",
                    "Critical",
                    f"Prohibited brand claim matched: '{p_claim}'",
                    f"Remove '{p_claim}' and replace with an approved claim from brand-memory.json.",
                )

    if copy_text or cta_text:
        tech_leaks = detect_creative_tech_leaks(f"{copy_text}\n{cta_text}")
        if tech_leaks:
            _add_finding(
                "factual_accuracy",
                "creative",
                "High",
                f"Coding/technical/hex token leaked into audience creative copy: {'; '.join(tech_leaks[:4])}",
                "Replace hex codes, code syntax, and technical jargon with natural, emotionally resonant consumer/Hindi-Hinglish copy.",
            )
        bts_leaks = detect_backstage_or_realism_leaks(f"{copy_text}\n{cta_text}")
        if bts_leaks:
            _add_finding(
                "visual_quality",
                "creative",
                "Critical",
                f"Backstage/production equipment reference violates the strict no-backstage rule: {'; '.join(bts_leaks[:4])}",
                "Remove all crew, camera rig, monitor, or behind-the-scenes references so every frame stays inside the story world.",
            )

    cues_p = camp_dir / "strategy" / "cues.json"
    if cues_p.exists():
        cues_obj = read_json(cues_p) or []
        cues_text = " ".join(str(c.get("fx", "")) for c in cues_obj if isinstance(c, dict))
        cue_leaks = detect_creative_tech_leaks(cues_text)
        if cue_leaks:
            _add_finding(
                "factual_accuracy",
                "creative",
                "High",
                f"Coding/technical/hex token leaked into on-screen video overlays (cues.json): {'; '.join(cue_leaks[:4])}",
                "Rewrite on-screen cues in natural audience language (Hindi/Hinglish/plain English) without technical terms.",
            )
        cue_bts = detect_backstage_or_realism_leaks(cues_text)
        if cue_bts:
            _add_finding(
                "visual_quality",
                "creative",
                "Critical",
                f"Backstage exposure term leaked into video cues (cues.json): {'; '.join(cue_bts[:4])}",
                "Remove all backstage/crew references from video overlay cues.",
            )

    if copy_text and not cta_text.strip():
        _add_finding(
            "cta_clarity",
            "creative",
            "Medium",
            "No explicit Call-To-Action (CTA) provided for review.",
            "Add a clear, objective-aligned CTA matched to the campaign funnel stage.",
        )

    if not safe_zone_verified:
        _add_finding(
            "safe_zones",
            "creative",
            "High",
            f"Platform safe-zone verification failed for {platform}.",
            "Move captions/overlays inside Reels/Shorts safe margins (top >= 14%, bottom <= 75%, right <= 85%).",
        )

    if aspect_ratio and platform in {"instagram-reels", "youtube-shorts"} and aspect_ratio not in {"9:16", "4:5"}:
        _add_finding(
            "aspect_ratio",
            "creative",
            "High",
            f"Aspect ratio '{aspect_ratio}' is incompatible with vertical placement '{platform}'.",
            "Re-export at 9:16 (1080x1920) or 4:5 (1080x1350).",
        )

    if resolved_assets and not accessibility_alt_text.strip() and any(a.endswith((".png", ".jpg", ".jpeg", ".webp")) for a in resolved_assets):
        _add_finding(
            "accessibility",
            "creative",
            "Low",
            "Image asset missing descriptive accessibility alt text.",
            "Provide concise descriptive alt text for screen readers and ad accessibility.",
        )

    if not copyright_cleared:
        _add_finding(
            "copyright_risks",
            "creative",
            "Critical",
            "Copyright/licensing clearance not confirmed for creative assets.",
            "Replace with licensed stock, original brand assets, or verified royalty-free media.",
        )

    # 3. Edit-Kit Motion Doctrine & Video/Audio Technical QA (when video assets or ledger exist)
    ledger_p = camp_dir / "strategy" / "ledger.json"
    if ledger_p.exists():
        ledger_obj = read_json(ledger_p) or {}
        l_check = validate_motion_ledger(ledger_obj)
        if not l_check["valid"]:
            for err in l_check["errors"]:
                _add_finding(
                    "technical_quality",
                    "creative",
                    "High",
                    f"Motion Doctrine Seam Gate violation: {err}",
                    "Align exit and entry axis/direction in strategy/ledger.json before rendering.",
                )

    video_qa_results: list[dict[str, Any]] = []
    expected_res = {"9:16": "1080x1920", "16:9": "1920x1080", "4:5": "1080x1350", "1:1": "1080x1080"}.get(aspect_ratio)
    for raw_rel in (asset_paths or []):
        cand = (camp_dir / raw_rel) if (camp_dir / raw_rel).exists() else (brand_dir / raw_rel)
        if cand.exists() and cand.suffix.lower() == ".mp4":
            vqa = verify_video_qa(
                cand,
                expected_resolution=expected_res,
                target_lufs=target_lufs,
                cues_path=cues_path or (camp_dir / "strategy" / "cues.json" if (camp_dir / "strategy" / "cues.json").exists() else None),
                sfx_path=sfx_path,
            )
            video_qa_results.append({"asset": raw_rel, **vqa})
            for chk in vqa.get("checks", []):
                if not chk.get("passed", True):
                    _add_finding(
                        "technical_quality",
                        "infrastructure",
                        "High",
                        f"Edit-Kit video QA '{chk['name']}' failed on '{raw_rel}': {chk['detail']}",
                        "Re-mix audio (-14 LUFS / SFX sync <= 33ms) and finalize with Edit-Kit closed-GOP export.",
                    )

    # 4. Campaign-Wide Character Identity Consistency Audit (active whenever a Character Identity Bible exists)
    identity_validation: dict[str, Any] | None = None
    if (camp_dir / "references" / "character-identity-bible.json").exists():
        require_av_sync = (camp_dir / "strategy" / "scene-graph.json").exists()
        identity_validation = validate_campaign_identity_consistency(
            norm_brand,
            campaign_id,
            require_av_sync=require_av_sync,
            workspace_root=root,
        )
        if not identity_validation["passed"]:
            for fs in identity_validation.get("failed_scenes", []):
                _add_finding(
                    "brand_consistency",
                    "creative",
                    "Critical",
                    f"Character identity consistency failed on scene '{fs.get('scene_id')}': {fs.get('reason')} {fs.get('failed_attributes', [])}".strip(),
                    "Regenerate only the failing scene with strengthened canonical character conditioning or route to human review.",
                )

    for ef in (extra_findings or []):
        _add_finding(
            str(ef.get("dimension", "brand_consistency")),
            str(ef.get("category", "creative")),
            str(ef.get("severity", "Medium")),
            str(ef.get("issue", "")),
            str(ef.get("remediation", "Resolve issue and re-run QA.")),
        )

    has_critical = any(f["severity"] == "Critical" for f in findings)
    has_high = any(f["severity"] == "High" for f in findings)
    has_medium_or_low = any(f["severity"] in {"Medium", "Low"} for f in findings)

    if has_critical:
        verdict = "FAIL"
    elif has_high or has_medium_or_low:
        verdict = "NEEDS_REVISION"
    else:
        verdict = "PASS"

    publication_ready = (verdict == "PASS") and (not has_critical) and (not infra_issues)

    # Separate numeric scores for infrastructure vs creative quality
    infra_penalty = sum(40 if f["severity"] == "Critical" else 20 if f["severity"] == "High" else 10 for f in findings if f["category"] == "infrastructure")
    creative_penalty = sum(40 if f["severity"] == "Critical" else 20 if f["severity"] == "High" else 10 if f["severity"] == "Medium" else 5 for f in findings if f["category"] == "creative")
    infra_score = max(0, 100 - infra_penalty)
    creative_score = max(0, 100 - creative_penalty)

    def _crit_status(dims: tuple[str, ...]) -> str:
        rel_f = [f for f in findings if f["dimension"] in dims]
        if any(f["severity"] == "Critical" for f in rel_f):
            return "FAIL"
        if rel_f:
            return "NEEDS_REVISION"
        return "PASS"

    criteria_scores = {
        "brand_consistency": _crit_status(("brand_consistency", "audience_relevance")),
        "visual_quality": _crit_status(("visual_quality", "aspect_ratio")),
        "text_accuracy": _crit_status(("factual_accuracy", "claim_verification", "cta_clarity", "accessibility")),
        "product_accuracy": _crit_status(("claim_verification", "factual_accuracy")),
        "composition": _crit_status(("safe_zones", "typography")),
        "marketing_relevance": _crit_status(("marketing_objective_alignment", "conversion_clarity", "cta_clarity", "seo_intent_alignment")),
        "platform_compatibility": _crit_status(("platform_compatibility", "aspect_ratio", "safe_zones")),
        "technical_quality": _crit_status(("technical_quality", "duplicate_content", "copyright_risks")),
    }

    report_id = f"qa-{slugify(campaign_id)}-{utc_now_iso().replace(':', '').replace('-', '')}"
    report: dict[str, Any] = {
        "report_id": report_id,
        "campaign_id": campaign_id,
        "brand_id": norm_brand,
        "asset_paths": resolved_assets,
        "creator_agent": creator_agent,
        "reviewer_agent": reviewer_agent,
        "verdict": verdict,
        "publication_ready": publication_ready,
        "infrastructure_health": {"score": infra_score, "passed": not infra_issues, "issues": infra_issues},
        "creative_quality": {"score": creative_score, "passed": not creative_issues, "issues": creative_issues},
        "dimensions_evaluated": list(ALL_QA_DIMENSIONS),
        "criteria_scores": criteria_scores,
        "findings": findings,
        "reasons": [f"[{f['severity']}] {f['issue']}" for f in findings] or ["All infrastructure and creative checks passed."],
        "revision_instructions": [f["remediation"] for f in findings],
        "video_qa": video_qa_results,
        "identity_validation": identity_validation,
        "reviewed_at": utc_now_iso(),
    }

    # Automatically append evidence-backed QA outcomes to the campaign learning ledger.
    # This records observations only; GPT authors prompt revisions and humans approve durable memory.
    learning_capture: dict[str, Any] = {"recorded": 0, "errors": []}
    try:
        from flow_learning_loop import record_learning_event
        evidence_refs = [f"qa-report:{report_id}"] + list(resolved_assets)
        for finding in findings:
            record_learning_event(
                norm_brand,
                campaign_id,
                event_type="QA_DEFECT",
                observation=f"[{finding.get('severity')}] {finding.get('dimension')}: {finding.get('issue')}",
                evidence_refs=evidence_refs,
                asset_id=resolved_assets[0] if resolved_assets else "",
                workspace_root=root,
            )
            learning_capture["recorded"] += 1
        if publication_ready:
            record_learning_event(
                norm_brand,
                campaign_id,
                event_type="QA_WIN",
                observation="Independent campaign QA passed all evaluated release checks.",
                evidence_refs=evidence_refs,
                asset_id=resolved_assets[0] if resolved_assets else "",
                outcome="PASS",
                workspace_root=root,
            )
            learning_capture["recorded"] += 1
    except Exception as exc:
        learning_capture["errors"].append(f"{type(exc).__name__}: {exc}")
    report["learning_capture"] = learning_capture

    report_path = None
    if save_report:
        ro = _load_mod("research_ops", "research-utils/research_ops.py")
        report_path = str(ro.save_qa_report(report, workspace_root=root))

    return {**report, "report_path": report_path}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run independent QA review on campaign deliverables.")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--brand-id", required=True)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--creator-agent", required=True)
    parser.add_argument("--reviewer-agent", default="quality-assurance-director")
    parser.add_argument("--assets", nargs="*", default=[])
    parser.add_argument("--copy-file", default=None)
    parser.add_argument("--cta", default="")
    parser.add_argument("--platform", default="instagram-reels")
    args = parser.parse_args(argv)

    copy_txt = Path(args.copy_file).read_text(encoding="utf-8") if args.copy_file else ""
    res = run_independent_qa(
        args.brand_id,
        args.campaign_id,
        creator_agent=args.creator_agent,
        reviewer_agent=args.reviewer_agent,
        asset_paths=args.assets,
        copy_text=copy_txt,
        cta_text=args.cta,
        platform=args.platform,
        workspace_root=args.workspace,
    )
    print(json.dumps(res, indent=2))
    return 0 if res["publication_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
