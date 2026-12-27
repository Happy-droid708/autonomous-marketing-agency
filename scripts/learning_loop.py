"""Evidence-backed Performance Learning Loop with manual CSV import and strict anti-fabrication."""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import read_json, resolve_brand_dir, resolve_campaign_dir, resolve_workspace, slugify, utc_now_iso
from reporting.report_generator import record_campaign_feedback
from security.sanitizer import redact_secrets


def _load_wm():
    spec = importlib.util.spec_from_file_location("workspace_manager", SCRIPTS_DIR / "asset-manager" / "workspace_manager.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


NUMERIC_INT_METRICS = {
    "impressions",
    "reach",
    "clicks",
    "conversions",
    "organic_impressions",
    "search_clicks",
}

NUMERIC_FLOAT_METRICS = {
    "ctr_percent",
    "cpc",
    "cpm",
    "cpa",
    "engagement_rate_percent",
    "landing_page_bounce_rate",
    "landing_page_load_ms",
    "ranking_delta",
}


def parse_performance_csv(csv_path: str | Path) -> dict[str, Any]:
    """Parse a manually exported ad/analytics CSV safely into aggregated verified metrics."""
    path = Path(csv_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Performance CSV not found: {path}")

    rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            cleaned = {str(k).strip().lower(): str(v).strip() for k, v in row.items() if k}
            if any(cleaned.values()):
                rows.append(cleaned)

    if not rows:
        raise ValueError("Performance CSV contains zero data rows; refusing to fabricate metrics.")

    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    currency = ""
    for row in rows:
        if not currency and row.get("currency"):
            currency = redact_secrets(row["currency"])
        for key in NUMERIC_INT_METRICS | NUMERIC_FLOAT_METRICS:
            raw_val = row.get(key)
            if raw_val in (None, "", "N/A", "-", "null"):
                continue
            try:
                num = float(raw_val.replace(",", "").rstrip("%"))
            except ValueError as exc:
                raise ValueError(f"Invalid numeric value {raw_val!r} for metric '{key}' in CSV.") from exc
            if key != "ranking_delta" and num < 0:
                raise ValueError(f"Negative metric value {num} for '{key}' is invalid.")
            totals[key] = totals.get(key, 0.0) + num
            counts[key] = counts.get(key, 0) + 1

    if not totals:
        raise ValueError("No recognized numeric performance columns found in CSV.")

    aggregated: dict[str, Any] = {}
    for k in NUMERIC_INT_METRICS:
        if k in totals:
            aggregated[k] = int(round(totals[k]))
    for k in NUMERIC_FLOAT_METRICS:
        if k in totals:
            aggregated[k] = round(totals[k] / counts[k], 3)

    # Derive exact CTR / CPC / CPA from totals if raw counts exist and rates weren't supplied
    if aggregated.get("impressions", 0) > 0 and aggregated.get("clicks") is not None and "ctr_percent" not in aggregated:
        aggregated["ctr_percent"] = round((aggregated["clicks"] / aggregated["impressions"]) * 100.0, 3)

    if currency:
        aggregated["currency"] = currency
    aggregated["source_note"] = f"Imported from manual CSV ({path.name}, {len(rows)} row(s))"
    return aggregated


def _previous_campaign_metrics(brand_dir: Path, exclude_campaign_id: str) -> list[dict[str, Any]]:
    camp_root = brand_dir / "campaigns"
    if not camp_root.exists():
        return []
    prev: list[dict[str, Any]] = []
    for c_dir in sorted(camp_root.iterdir()):
        if not c_dir.is_dir() or c_dir.name == exclude_campaign_id:
            continue
        fb = read_json(c_dir / "final" / "campaign-feedback.json")
        if fb and fb.get("performance_data_supplied") and fb.get("performance_metrics"):
            prev.append({
                "campaign_id": c_dir.name,
                "metrics": fb["performance_metrics"],
                "recorded_at": fb.get("recorded_at"),
            })
    return prev



def _record_feedback_learning_events(
    brand_id: str,
    campaign_id: str,
    feedback_path: str | Path,
    *,
    user_feedback: list[str] | None,
    approved_versions: list[str] | None,
    workspace_root: str | Path,
) -> list[dict[str, Any]]:
    """Persist user feedback and human-approved versions as evidence-backed learning events."""
    from flow_learning_loop import record_learning_event
    evidence = [str(feedback_path)]
    events: list[dict[str, Any]] = []
    for note in user_feedback or []:
        events.append(record_learning_event(
            brand_id, campaign_id, event_type="USER_FEEDBACK",
            observation=str(note), evidence_refs=evidence, workspace_root=workspace_root
        ))
    for version in approved_versions or []:
        events.append(record_learning_event(
            brand_id, campaign_id, event_type="HUMAN_DECISION",
            observation=f"Human approved creative/prompt version: {version}",
            evidence_refs=evidence, outcome="APPROVED", user_approved=True,
            workspace_root=workspace_root
        ))
    return events



def analyze_and_record_performance(
    brand_id: str,
    campaign_id: str,
    *,
    performance_metrics: dict[str, Any] | None = None,
    csv_path: str | Path | None = None,
    cta_tested: str = "",
    messaging_angle: str = "",
    creative_notes: list[str] | None = None,
    user_feedback: list[str] | None = None,
    approved_versions: list[str] | None = None,
    update_memory: bool = True,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Ingest verified campaign metrics (dict or CSV), compare vs objective & history, and record validated learnings."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    camp_dir = resolve_campaign_dir(root, campaign_id, norm_brand)
    camp = read_json(camp_dir / "campaign.json")
    if not camp:
        raise FileNotFoundError(f"Campaign '{campaign_id}' not found.")
    if camp.get("brand_id") != norm_brand:
        raise PermissionError(f"Brand isolation violation: campaign belongs to '{camp.get('brand_id')}'.")

    metrics = dict(performance_metrics or {})
    if csv_path:
        metrics.update(parse_performance_csv(csv_path))

    if not metrics:
        fb_path = record_campaign_feedback(
            campaign_id,
            norm_brand,
            camp.get("name", campaign_id),
            approved_versions or [],
            performance_metrics=None,
            user_feedback=user_feedback,
            workspace_root=root,
        )
        feedback_events = _record_feedback_learning_events(
            norm_brand, campaign_id, fb_path,
            user_feedback=user_feedback, approved_versions=approved_versions, workspace_root=root
        )
        return {
            "campaign_id": campaign_id,
            "brand_id": norm_brand,
            "performance_data_supplied": False,
            "feedback_path": str(fb_path),
            "flow_learning_events": feedback_events,
            "memory_updated": False,
            "recommendations": ["No metrics supplied — empirical learning skipped to prevent fabrication."],
        }

    # Compare against objective, audience, creative, CTA, and previous brand campaigns
    objective = camp.get("objective", "awareness")
    audience = camp.get("target_audience", "")
    prev_runs = _previous_campaign_metrics(brand_dir, campaign_id)
    comparisons: list[str] = []
    recommendations: list[str] = []

    ctr = metrics.get("ctr_percent")
    cpc = metrics.get("cpc")
    cpm = metrics.get("cpm")
    conv = metrics.get("conversions")
    eng = metrics.get("engagement_rate_percent")
    bounce = metrics.get("landing_page_bounce_rate")
    org_imp = metrics.get("organic_impressions")
    search_clicks = metrics.get("search_clicks")
    rank_delta = metrics.get("ranking_delta")

    if ctr is not None:
        if ctr < 1.0:
            recommendations.append(
                f"CTR {ctr}% for objective '{objective}' (audience='{audience or 'default'}', CTA='{cta_tested or 'unspecified'}'): "
                "test stronger pattern-interrupt opening hook and clearer above-the-fold CTA."
            )
        else:
            recommendations.append(
                f"CTR {ctr}% with angle '{messaging_angle or 'current'}': preserve winning creative hook and test landing-page conversion uplift."
            )
    if objective == "conversion" and conv is not None and conv == 0:
        recommendations.append("Conversion objective recorded 0 conversions: audit offer-to-landing-page congruence and trust badges.")
    if bounce is not None and bounce > 65.0:
        recommendations.append(f"Landing page bounce rate {bounce}% is elevated: align headline with ad promise and improve above-fold proof.")
    if cpc is not None and cpm is not None:
        comparisons.append(f"Paid efficiency observed: CPC={cpc}, CPM={cpm}.")
    if eng is not None:
        comparisons.append(f"Engagement rate observed: {eng}%.")
    if org_imp is not None or search_clicks is not None:
        recommendations.append(
            f"Organic search telemetry (impressions={org_imp}, clicks={search_clicks}, ranking_delta={rank_delta}): "
            "prioritize internal links and FAQ schema on pages gaining impressions."
        )

    if prev_runs and ctr is not None:
        last_prev = prev_runs[-1]
        prev_ctr = last_prev["metrics"].get("ctr_percent")
        if prev_ctr is not None:
            delta = round(ctr - prev_ctr, 3)
            comparisons.append(f"CTR vs previous campaign ({last_prev['campaign_id']}): {delta:+}% ({prev_ctr}% -> {ctr}%).")

    fb_path = record_campaign_feedback(
        campaign_id,
        norm_brand,
        camp.get("name", campaign_id),
        approved_versions or [],
        performance_metrics=metrics,
        user_feedback=user_feedback,
        workspace_root=root,
    )

    flow_learning_event = None
    try:
        from flow_learning_loop import record_learning_event
        flow_learning_event = record_learning_event(
            norm_brand,
            campaign_id,
            event_type="PERFORMANCE_RESULT",
            observation=f"Verified campaign performance metrics imported for objective '{objective}'.",
            evidence_refs=[str(fb_path)],
            outcome="OBSERVED",
            metrics=metrics,
            workspace_root=root,
        )
    except Exception as exc:
        flow_learning_event = {"recorded": False, "error": f"{type(exc).__name__}: {exc}"}

    feedback_events = _record_feedback_learning_events(
        norm_brand, campaign_id, fb_path,
        user_feedback=user_feedback, approved_versions=approved_versions, workspace_root=root
    )

    memory_updated = False
    if update_memory and recommendations:
        wm = _load_wm()
        summary = f"[{campaign_id}] " + (comparisons[0] if comparisons else recommendations[0])
        wm.update_brand_memory(
            norm_brand,
            performance_learning={
                "validated": True,
                "campaign_id": campaign_id,
                "objective": objective,
                "cta": redact_secrets(cta_tested),
                "messaging_angle": redact_secrets(messaging_angle),
                "creative_notes": [redact_secrets(n) for n in (creative_notes or [])],
                "metrics": metrics,
                "comparisons": comparisons,
                "summary": redact_secrets(summary),
            },
            source=f"learning_loop:{campaign_id}",
            confidence="HIGH",
            workspace_root=root,
        )
        memory_updated = True

    return {
        "campaign_id": campaign_id,
        "brand_id": norm_brand,
        "performance_data_supplied": True,
        "metrics": metrics,
        "comparisons": comparisons,
        "recommendations": recommendations,
        "feedback_path": str(fb_path),
        "flow_learning_event": flow_learning_event,
        "flow_feedback_events": feedback_events,
        "memory_updated": memory_updated,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest verified campaign metrics and update brand learnings.")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--brand-id", required=True)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--csv", default=None, help="Path to manual CSV export of performance metrics")
    parser.add_argument("--cta", default="")
    parser.add_argument("--angle", default="")
    args = parser.parse_args(argv)

    res = analyze_and_record_performance(
        args.brand_id,
        args.campaign_id,
        csv_path=args.csv,
        cta_tested=args.cta,
        messaging_angle=args.angle,
        workspace_root=args.workspace,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
