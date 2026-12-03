"""Report generation (Gemstone 11-section report, SEO 30/60/90 roadmap) and feedback analysis."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import (
    read_json,
    resolve_brand_dir,
    resolve_campaign_dir,
    resolve_workspace,
    slugify,
    utc_now_iso,
    write_json_atomic,
)
from validation.schema_validator import SCHEMAS_DIR, validate_against_schema, validate_domain_rules


def generate_gemstone_report(
    brand_id: str,
    *,
    market_overview_notes: str = "",
    differentiation_notes: str = "",
    workspace_root: str | Path | None = None,
) -> Path:
    """Compile the 11-section Final Gemstone Research Report for a single isolated brand."""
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
    ads = [a for a in ad_db.get("ads", []) if a.get("brand_id") in ("", None, norm_brand)]

    q_root = brand_dir / "quora-marketing" / "discovered-questions"
    questions = [read_json(p) for p in sorted(q_root.glob("*.json"))] if q_root.exists() else []
    questions = [q for q in questions if q and q.get("brand_id") in ("", None, norm_brand)]

    comp_rows = "\n".join(
        f"| {c['domain']} | {c['positioning']['summary']} | {', '.join(c['products']['categories'][:3])} | "
        f"{', '.join(c['trust'].get('certifications', [])[:3]) or 'None noted'} | "
        f"{', '.join(c['opportunities']['gaps'][:2]) or 'TBD'} |"
        for c in competitors
    ) or "| _No competitors analyzed yet_ | - | - | - | - |"

    kw_rows = "\n".join(
        f"| {k['keyword']} | {k['category']} | {k['intent']} | {k['cluster']} | {k['target_page_type']} | "
        f"{k.get('observed_rank_position') or 'Unobserved'} | {k.get('volume_status')} | {k['evidence_type']} |"
        for k in keywords[:50]
    ) or "| _No keywords recorded yet_ | - | - | - | - | - | - | - |"

    ad_lines = "\n".join(
        f"- **{a['advertiser']}** ({a['format']}): Angle `{a['marketing_angle']}` | Hook: {a.get('hook', 'N/A')} | Ref: {a['source_url']}"
        for a in ads[:20]
    ) or "- No Meta Ads Library references logged yet."

    q_lines = "\n".join(
        f"- [{q['platform'].upper()}] {q['question_text']} ({q['source_url']})"
        for q in questions[:20]
    ) or "- No community questions logged yet."

    gap_bullets = "\n".join(
        f"- **{c['domain']}**: " + "; ".join(c["opportunities"]["gaps"])
        for c in competitors
        if c["opportunities"]["gaps"]
    ) or "- Pending competitor gap synthesis."

    report_md = f"""# Final Gemstone Research Report — {brand['brand_name']}

Generated: {utc_now_iso()}
Brand Isolation Scope: `{brand['isolation_scope']}`

## 1. Market Overview
{market_overview_notes or 'Gemstone ecommerce spans natural & certified stones, astrological gemstones, birthstones, Rudraksha, and gemstone jewellery. Buyers prioritize lab certification (GIA/IGI/GII), origin transparency, untreated verification, and astrological consultation.'}

## 2. Competitor Domain Database
Total unique competitor domains analyzed: **{len(competitors)}**

{chr(10).join(f"- {c['domain']} ({c['url']}) — accessed {c['accessed_at']}" for c in competitors) or '- None recorded yet.'}

## 3. Competitor Comparison
| Domain | Positioning | Product Categories | Trust Signals | Key Gaps |
|---|---|---|---|---|
{comp_rows}

## 4. Keyword Master Database
Total classified keywords: **{len(keywords)}**

| Keyword | Category | Intent | Cluster | Target Page | Observed Rank | Volume Status | Evidence Type |
|---|---|---|---|---|---|---|---|
{kw_rows}

## 5. Keyword Gap Analysis
- Competitor and SERP gap opportunities derived from observed rankings vs. target brand coverage:
{gap_bullets}

## 6. SEO Opportunities
- Build dedicated commercial category/product hubs for certified natural stones with schema markup (`Product`, `FAQPage`, `BreadcrumbList`).
- Address informational buying-guide gaps (natural vs. treated stones, lab certificate verification, carat/ratti selection).

## 7. Content Strategy
- **Bottom-of-Funnel**: Lab-certified product pages with transparent origin, treatment disclosure, and certificate lookup.
- **Mid-Funnel**: Comparison & authenticity guides ("How to identify original Blue Sapphire", "Natural vs Heated Ruby").
- **Top-of-Funnel**: Birthstone & astrological consultation explainers + Quora/Reddit educational answers.

## 8. Meta Ads Competitor Analysis
{ad_lines}

## 9. Customer Question Analysis
{q_lines}

## 10. Brand Differentiation Strategy
{differentiation_notes or (brand.get('identity', {}).get('value_proposition') or 'Position around verifiable lab certification, transparent sourcing/treatment disclosure, and expert guidance rather than unverified claims.')}

## 11. 90-Day Marketing Roadmap
- **Days 1–30 (Foundation & Trust)**: Finalize brand assets, technical SEO architecture fixes, certificate verification pages, and top commercial landing pages.
- **Days 31–60 (Content & Creative Testing)**: Publish buying guides + FAQ clusters, launch controlled Meta Ads creative angle tests (requires budget approval), and publish human-approved Quora answers.
- **Days 61–90 (Scale & Optimize)**: Expand winning creative hooks, build internal linking across clusters, and evaluate supplied campaign performance metrics for iteration.
"""
    out_path = brand_dir / "intelligence" / "markets" / "gemstone-research-report.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report_md, encoding="utf-8")
    return out_path


def generate_seo_roadmap(brand_id: str, workspace_root: str | Path | None = None) -> Path:
    """Generate a prioritized 30/60/90-day SEO roadmap from brand keyword clusters."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    keywords = read_json(brand_dir / "intelligence" / "keywords" / "keywords.json", default=[])
    clusters: dict[str, list[dict[str, Any]]] = {}
    for kw in keywords:
        clusters.setdefault(kw["cluster"], []).append(kw)

    cluster_md = "\n".join(
        f"### Cluster: {name}\n"
        + "\n".join(f"- `{k['keyword']}` ({k['category']} / {k['intent']}) -> `{k['target_page_type']}`" for k in items)
        for name, items in sorted(clusters.items())
    ) or "_No keyword clusters found yet._"

    md = f"""# 30/60/90-Day SEO Roadmap — {norm_brand}

Generated: {utc_now_iso()}

## Keyword Clusters & Page Mapping
{cluster_md}

## Days 1–30: Technical Architecture & Commercial Core
- Audit title tags, H1-H3 hierarchy, canonicals, XML sitemap, mobile usability, and Product/FAQ structured data.
- Map transactional and commercial keywords to category, product, and consultation pages.

## Days 31–60: Content Clusters, Buying Guides & Internal Linking
- Publish pillar buying guides and question-based FAQs linking contextually to commercial product pages.
- Fix orphan pages and strengthen breadcrumb and hub-and-spoke internal links.

## Days 61–90: Gap Expansion & Refresh
- Expand comparison pages for high-intent gaps uncovered in SERP analysis.
- Refresh underperforming pages using actual Search Console / analytics observations when available.
"""
    out_path = brand_dir / "intelligence" / "seo-reports" / "seo-30-60-90-roadmap.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")
    return out_path


def record_campaign_feedback(
    campaign_id: str,
    brand_id: str,
    brief_summary: str,
    approved_versions: list[str],
    *,
    performance_metrics: dict[str, Any] | None = None,
    user_feedback: list[str] | None = None,
    workspace_root: str | Path | None = None,
) -> Path:
    """Store campaign feedback and derive empirical insights ONLY when real metrics are supplied."""
    root = resolve_workspace(workspace_root)
    supplied = performance_metrics is not None and len(performance_metrics) > 0
    improvements: list[str] = []

    if supplied and performance_metrics:
        ctr = performance_metrics.get("ctr_percent")
        cpa = performance_metrics.get("cpa")
        conv = performance_metrics.get("conversions")
        if ctr is not None and ctr < 1.0:
            improvements.append(f"Observed CTR is {ctr}% (<1.0%): test stronger opening 3-second visual hooks and clearer value proposition headlines.")
        elif ctr is not None:
            improvements.append(f"Observed CTR is {ctr}%: preserve winning hook structure while testing new CTA variants.")
        if conv is not None and conv == 0:
            improvements.append("Zero conversions observed in supplied metrics: audit landing page trust signals, offer clarity, and checkout friction.")
        if cpa is not None:
            improvements.append(f"Observed CPA is {cpa} {performance_metrics.get('currency', '')}: compare against target unit economics before scaling spend.")
    else:
        improvements.append("Performance metrics not supplied — no empirical performance learning claimed.")

    payload: dict[str, Any] = {
        "campaign_id": campaign_id,
        "brand_id": slugify(brand_id),
        "brief_summary": brief_summary,
        "approved_versions": approved_versions,
        "user_feedback": user_feedback or [],
        "performance_data_supplied": supplied,
        "performance_metrics": performance_metrics if supplied else None,
        "improvements": improvements,
        "recorded_at": utc_now_iso(),
    }

    schema = read_json(SCHEMAS_DIR / "feedback.schema.json")
    errs = validate_against_schema(payload, schema) + validate_domain_rules("feedback.schema.json", payload)
    if errs:
        raise ValueError("Feedback validation failed: " + "; ".join(errs))

    dest = resolve_campaign_dir(root, campaign_id, brand_id) / "final" / "campaign-feedback.json"
    return write_json_atomic(dest, payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate marketing intelligence reports and feedback.")
    parser.add_argument("--workspace", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gem = sub.add_parser("gemstone-report")
    p_gem.add_argument("--brand-id", required=True)

    p_seo = sub.add_parser("seo-roadmap")
    p_seo.add_argument("--brand-id", required=True)

    args = parser.parse_args(argv)
    if args.cmd == "gemstone-report":
        path = generate_gemstone_report(args.brand_id, workspace_root=args.workspace)
        print(json.dumps({"report_path": str(path)}, indent=2))
    elif args.cmd == "seo-roadmap":
        path = generate_seo_roadmap(args.brand_id, workspace_root=args.workspace)
        print(json.dumps({"roadmap_path": str(path)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
