"""Multi-dimensional deterministic evaluator: provenance, schema integrity, isolation, governance, editorial quality & 0-100 readiness."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import read_json, resolve_brand_dir, resolve_workspace, slugify, utc_now_iso
from content_ops import FABRICATED_STAT_RE as FABRICATED_METRIC_RE, lint_humanized_copy
from security.sanitizer import SECRET_PATTERNS, detect_prompt_injection
from validation.schema_validator import SCHEMAS_DIR, validate_against_schema, validate_domain_rules


def _load_ref_engine():
    spec = importlib.util.spec_from_file_location("reference_engine", SCRIPTS_DIR / "research-utils" / "reference_engine.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def evaluate_brand_workspace(brand_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Audit provenance, isolation, security, schemas, approval governance, editorial quality & readiness (0-100)."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    brand = read_json(brand_dir / "brand.json")
    if not brand:
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    comp_dir = brand_dir / "intelligence" / "competitors"
    competitors = [read_json(p) for p in sorted(comp_dir.glob("*.json"))] if comp_dir.exists() else []
    competitors = [c for c in competitors if c]

    keywords = read_json(brand_dir / "intelligence" / "keywords" / "keywords.json", default=[])
    ad_db = read_json(brand_dir / "meta-ads-library" / "ad-intelligence-db.json", default={"ads": []})

    provenance_total = len(competitors) + len(keywords)
    provenance_valid = sum(
        1 for c in competitors if c.get("url") and c.get("accessed_at")
    ) + sum(
        1 for k in keywords if k.get("source_url") and k.get("accessed_at")
    )
    provenance_score = round(provenance_valid / provenance_total, 3) if provenance_total else 1.0

    # Cross-brand contamination, secret, fabricated claim, & injection checks
    other_brand_ids = [
        p.name for p in (root / "brands").iterdir() if p.is_dir() and p.name != norm_brand and not p.name.startswith("_")
    ] if (root / "brands").exists() else []

    contamination_hits: list[str] = []
    secret_hits: list[str] = []
    fabricated_hits: list[str] = []
    injection_hits: list[str] = []

    scan_dirs = [
        brand_dir / "intelligence" / "markets",
        brand_dir / "intelligence" / "competitors",
        brand_dir / "intelligence" / "keywords",
        brand_dir / "intelligence" / "seo-reports",
        brand_dir / "quora-marketing",
        brand_dir / "meta-ads-library",
        brand_dir / "blogs",
        brand_dir / "video-campaign",
        brand_dir / "audio-campaign",
        brand_dir / "image-campaign",
        brand_dir / "keywords",
        brand_dir / "edited-videos",
        brand_dir / "video-editing",
        brand_dir / "memory",
        brand_dir / "references" / "intel",
    ]
    camp_root = brand_dir / "campaigns"
    for c_dir in camp_root.iterdir() if camp_root.exists() else []:
        if c_dir.is_dir():
            scan_dirs.append(c_dir)

    for s_dir in scan_dirs:
        if not s_dir.exists():
            continue
        for file_path in s_dir.rglob("*"):
            if not file_path.is_file() or file_path.suffix.lower() not in {".json", ".md", ".csv", ".txt"}:
                continue
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            for other_id in other_brand_ids:
                if f"brand:{other_id}" in text:
                    contamination_hits.append(f"{file_path.name} references brand:{other_id}")
            for s_name, pat in SECRET_PATTERNS:
                if pat.search(text):
                    secret_hits.append(f"{file_path.name} matched {s_name}")
            if file_path.suffix.lower() in {".md", ".txt"} and FABRICATED_METRIC_RE.search(text):
                fabricated_hits.append(f"{file_path.name} contains unverified numeric SEO/traffic claim")
            inj = detect_prompt_injection(text)
            if inj:
                injection_hits.append(f"{file_path.name}: {inj[0]['pattern']}")

    # Schema integrity sweep
    schema_errors: list[str] = []
    schema_checks = 0
    schemas_cache: dict[str, Any] = {}

    def _check_schema(schema_name: str, obj: Any, label: str) -> None:
        nonlocal schema_checks
        schema_checks += 1
        if schema_name not in schemas_cache:
            schemas_cache[schema_name] = read_json(SCHEMAS_DIR / schema_name)
        errs = validate_against_schema(obj, schemas_cache[schema_name])
        if isinstance(obj, dict):
            errs.extend(validate_domain_rules(schema_name, obj))
        for e in errs[:3]:
            schema_errors.append(f"{label}: {e}")

    _check_schema("brand.schema.json", brand, "brand.json")
    mem_obj = read_json(brand_dir / "memory" / "brand-memory.json")
    if mem_obj is not None:
        _check_schema("brand-memory.schema.json", mem_obj, "brand-memory.json")
        if mem_obj.get("brand_id") != norm_brand or mem_obj.get("isolation_scope") != f"brand:{norm_brand}":
            contamination_hits.append("brand-memory.json isolation_scope mismatch")
    for p in sorted(comp_dir.glob("*.json")) if comp_dir.exists() else []:
        obj = read_json(p)
        if obj is not None:
            _check_schema("competitor.schema.json", obj, p.name)
    for kw in keywords:
        _check_schema("keyword.schema.json", kw, f"keyword:{kw.get('keyword', '?')}")
    for ad in ad_db.get("ads", []):
        _check_schema("advertisement.schema.json", ad, f"ad:{ad.get('ad_id', '?')}")
    if camp_root.exists():
        for c_dir in sorted(camp_root.iterdir()):
            if not c_dir.is_dir():
                continue
            c_obj = read_json(c_dir / "campaign.json")
            if c_obj:
                _check_schema("campaign.schema.json", c_obj, f"{c_dir.name}/campaign.json")
            for qf in sorted((c_dir / "quality-reports").glob("qa-*.json")) if (c_dir / "quality-reports").exists() else []:
                q_obj = read_json(qf)
                if q_obj:
                    _check_schema("qa-report.schema.json", q_obj, qf.name)
            c_bible = read_json(c_dir / "references" / "character-identity-bible.json")
            if c_bible:
                _check_schema("character-identity-bible.schema.json", c_bible, f"{c_dir.name}/character-identity-bible.json")

    # Approval governance checks
    governance_issues: list[str] = []
    pub_dir = brand_dir / "quora-marketing" / "published-answers"
    app_dir = brand_dir / "quora-marketing" / "approved-answers"
    if pub_dir.exists():
        for pf in sorted(pub_dir.glob("*.json")):
            if not (app_dir / pf.name).exists():
                governance_issues.append(f"Published answer '{pf.name}' missing counterpart in approved-answers/")
            p_obj = read_json(pf) or {}
            if p_obj.get("platform") == "reddit":
                governance_issues.append(f"Policy violation: Reddit entry '{pf.name}' in published-answers/")

    # Editorial & format parity quality
    editorial_scores: list[int] = []
    parity_issues: list[str] = []
    blog_gen = brand_dir / "blogs" / "generated"
    if blog_gen.exists():
        for md_file in sorted(blog_gen.glob("*.md")):
            lint = lint_humanized_copy(md_file.read_text(encoding="utf-8", errors="ignore"))
            editorial_scores.append(lint["human_score"])
            if not md_file.with_suffix(".txt").exists():
                parity_issues.append(f"Blog '{md_file.name}' missing companion .txt export")
    drafts_dir = brand_dir / "quora-marketing" / "answer-drafts"
    if drafts_dir.exists():
        for jf in sorted(drafts_dir.glob("*.json")):
            if not jf.with_suffix(".txt").exists():
                parity_issues.append(f"Quora draft '{jf.name}' missing companion .txt export")

    # Workflow reference readiness (supports 'auto' vs 'user_references' dual modes)
    gaps = _load_ref_engine().detect_missing_references(norm_brand, "all", write_manifest=False, workspace_root=root)
    ref_mode = gaps.get("reference_mode", brand.get("reference_mode", "auto"))
    missing_wf_count = len(gaps.get("missing_items", []))
    if ref_mode == "user_references":
        ref_readiness_pct = 100 if gaps.get("user_supplied_count", 0) > 0 else 20
    else:
        wf_cov = round(((5 - missing_wf_count) / 5) * 100)
        comp_score = int(gaps.get("completeness_score", 0))
        ref_readiness_pct = max(wf_cov, comp_score)

    dim_provenance = round(provenance_score * 100)
    dim_security = max(0, 100 - len(contamination_hits) * 40 - len(secret_hits) * 40 - len(fabricated_hits) * 30 - len(injection_hits) * 10)
    dim_schema = max(0, round(((schema_checks - len(schema_errors)) / schema_checks) * 100)) if schema_checks else 100
    dim_governance = max(0, 100 - len(governance_issues) * 50)
    dim_editorial = round(sum(editorial_scores) / len(editorial_scores)) if editorial_scores else (80 if not parity_issues else 60)
    if parity_issues:
        dim_editorial = max(0, dim_editorial - len(parity_issues) * 10)

    health_score = round(
        0.25 * dim_provenance
        + 0.25 * dim_security
        + 0.15 * dim_schema
        + 0.15 * dim_governance
        + 0.10 * dim_editorial
        + 0.10 * ref_readiness_pct
    )
    grade = "A" if health_score >= 90 else "B" if health_score >= 78 else "C" if health_score >= 62 else "D"

    recommendations: list[str] = []
    if ref_mode == "user_references":
        if gaps.get("user_supplied_count", 0) == 0:
            recommendations.append(f"My References Mode active: drop reference files into {gaps.get('user_supplied_root')}")
    elif missing_wf_count:
        wfs = ", ".join(m["workflow"] for m in gaps["missing_items"])
        recommendations.append(f"Run /auto-make-references for missing workflow references: {wfs}")
    if schema_errors:
        recommendations.append(f"Fix {len(schema_errors)} schema error(s), starting with: {schema_errors[0]}")
    if parity_issues:
        recommendations.append(f"Restore companion .txt exports: {parity_issues[0]}")
    if governance_issues:
        recommendations.append(f"Resolve approval governance violation: {governance_issues[0]}")
    if not recommendations:
        recommendations.append("All dimensions healthy — brand ready for execution and campaign scaling.")

    passed = (
        provenance_score >= 0.95
        and not contamination_hits
        and not secret_hits
        and not fabricated_hits
        and not schema_errors
        and not governance_issues
    )
    return {
        "brand_id": norm_brand,
        "evaluated_at": utc_now_iso(),
        "passed": passed,
        "health_score": health_score,
        "grade": grade,
        "dimensions": {
            "provenance": dim_provenance,
            "security_and_isolation": dim_security,
            "schema_integrity": dim_schema,
            "approval_governance": dim_governance,
            "editorial_quality": dim_editorial,
            "workflow_readiness": ref_readiness_pct,
        },
        "provenance_score": provenance_score,
        "provenance_checked": provenance_total,
        "schema_checked": schema_checks,
        "schema_errors": schema_errors,
        "governance_issues": governance_issues,
        "parity_issues": parity_issues,
        "contamination_hits": contamination_hits,
        "secret_hits": secret_hits,
        "fabricated_metric_hits": fabricated_hits,
        "injection_warnings": injection_hits,
        "recommendations": recommendations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate brand workspace quality, provenance, and security.")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--brand-id", required=True)
    args = parser.parse_args(argv)

    result = evaluate_brand_workspace(args.brand_id, workspace_root=args.workspace)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
