"""Append-only, evidence-backed creative learning loop for Flow campaigns.

This module records observed QA/user/performance outcomes and surfaces recurring
patterns. It never rewrites prompts or auto-promotes memory; GPT authors changes
and the user approves durable brand-level decisions.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from agency_core import resolve_brand_dir, resolve_campaign_dir, resolve_workspace, slugify, utc_now_iso, write_json_atomic


def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def record_learning_event(
    brand_id: str,
    campaign_id: str,
    *,
    event_type: str,
    observation: str,
    evidence_refs: list[str],
    asset_id: str = "",
    prompt_id: str = "",
    prompt_version: int | None = None,
    outcome: str = "OBSERVED",
    user_approved: bool = False,
    metrics: dict[str, Any] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    allowed = {"QA_DEFECT", "QA_WIN", "USER_FEEDBACK", "PERFORMANCE_RESULT", "REGENERATION_RESULT", "HUMAN_DECISION"}
    if event_type not in allowed:
        raise ValueError(f"Unsupported learning event type: {event_type}")
    if not observation.strip() or not evidence_refs:
        raise ValueError("Learning events require a concrete observation and at least one evidence reference.")
    root = resolve_workspace(workspace_root)
    camp_dir = resolve_campaign_dir(root, campaign_id, slugify(brand_id))
    record = {
        "brand_id": slugify(brand_id),
        "campaign_id": campaign_id,
        "event_type": event_type,
        "observation": observation.strip(),
        "evidence_refs": list(evidence_refs),
        "asset_id": asset_id or None,
        "prompt_id": prompt_id or None,
        "prompt_version": prompt_version,
        "outcome": outcome,
        "user_approved": bool(user_approved),
        "metrics": metrics,
        "recorded_at": utc_now_iso(),
        "learning_status": "APPROVED_FOR_REUSE" if user_approved else "EVIDENCE_ONLY",
    }
    path = camp_dir / "learning" / "flow-learning-events.jsonl"
    _append_jsonl(path, record)
    return {"record": record, "path": str(path)}


def summarize_learning(
    brand_id: str,
    campaign_id: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    root = resolve_workspace(workspace_root)
    camp_dir = resolve_campaign_dir(root, campaign_id, slugify(brand_id))
    path = camp_dir / "learning" / "flow-learning-events.jsonl"
    events = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(json.loads(line))
    defects = Counter(e["observation"] for e in events if e["event_type"] == "QA_DEFECT")
    wins = Counter(e["observation"] for e in events if e["event_type"] == "QA_WIN")
    approved = [e for e in events if e.get("user_approved")]
    proposals = [
        {"pattern": issue, "count": count, "proposal_type": "GPT_REVIEW_REQUIRED"}
        for issue, count in defects.most_common()
    ]
    summary = {
        "brand_id": slugify(brand_id),
        "campaign_id": campaign_id,
        "event_count": len(events),
        "event_type_counts": dict(Counter(e["event_type"] for e in events)),
        "approved_learning_count": len(approved),
        "recurring_defects": proposals,
        "observed_wins": [{"pattern": issue, "count": count} for issue, count in wins.most_common()],
        "user_feedback_observations": [
            {"observation": e["observation"], "evidence_refs": e["evidence_refs"], "recorded_at": e["recorded_at"]}
            for e in events if e["event_type"] == "USER_FEEDBACK"
        ],
        "regeneration_outcomes": [
            {"observation": e["observation"], "outcome": e["outcome"], "evidence_refs": e["evidence_refs"]}
            for e in events if e["event_type"] == "REGENERATION_RESULT"
        ],
        "performance_observations": [
            {"metrics": e.get("metrics"), "evidence_refs": e["evidence_refs"], "recorded_at": e["recorded_at"]}
            for e in events if e["event_type"] == "PERFORMANCE_RESULT"
        ],
        "next_action": "GPT_AUTHORS_VERSIONED_IMPROVEMENT; HUMAN_APPROVAL_REQUIRED",
        "auto_prompt_rewrite": False,
        "auto_memory_promotion": False,
        "updated_at": utc_now_iso(),
    }
    out = camp_dir / "learning" / "flow-learning-summary.json"
    write_json_atomic(out, summary)
    return {"summary": summary, "path": str(out)}



def summarize_brand_learning(
    brand_id: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Aggregate evidence-backed learning across this brand's campaigns only."""
    root = resolve_workspace(workspace_root)
    brand_dir = resolve_brand_dir(root, slugify(brand_id))
    campaigns_dir = brand_dir / "campaigns"
    events: list[dict[str, Any]] = []
    if campaigns_dir.exists():
        for campaign_dir in sorted(campaigns_dir.iterdir()):
            event_path = campaign_dir / "learning" / "flow-learning-events.jsonl"
            if not campaign_dir.is_dir() or not event_path.exists():
                continue
            for line in event_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    event = json.loads(line)
                    if event.get("brand_id") == slugify(brand_id):
                        events.append(event)
    defects = Counter(e["observation"] for e in events if e["event_type"] == "QA_DEFECT")
    wins = Counter(e["observation"] for e in events if e["event_type"] == "QA_WIN")
    event_types = Counter(e["event_type"] for e in events)
    summary = {
        "brand_id": slugify(brand_id),
        "campaign_count_with_learning": len({e["campaign_id"] for e in events}),
        "event_count": len(events),
        "event_type_counts": dict(event_types),
        "approved_learning_count": sum(1 for e in events if e.get("user_approved")),
        "recurring_defects": [
            {"pattern": issue, "count": count, "proposal_type": "GPT_REVIEW_REQUIRED"}
            for issue, count in defects.most_common()
        ],
        "observed_wins": [{"pattern": issue, "count": count} for issue, count in wins.most_common()],
        "performance_comparisons_require_matching_objective_audience_offer_format_and_time_window": True,
        "next_action": "GPT_AUTHORS_VERSIONED_IMPROVEMENT; HUMAN_APPROVAL_REQUIRED",
        "auto_prompt_rewrite": False,
        "auto_memory_promotion": False,
        "updated_at": utc_now_iso(),
    }
    out = brand_dir / "learning" / "flow-learning-summary.json"
    write_json_atomic(out, summary)
    return {"summary": summary, "path": str(out)}



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--brand-id", required=True)
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--event-type", choices=["QA_DEFECT", "QA_WIN", "USER_FEEDBACK", "PERFORMANCE_RESULT", "REGENERATION_RESULT", "HUMAN_DECISION"])
    parser.add_argument("--observation", default="")
    parser.add_argument("--evidence-ref", nargs="*", default=[])
    parser.add_argument("--asset-id", default="")
    parser.add_argument("--prompt-id", default="")
    parser.add_argument("--prompt-version", type=int, default=None)
    parser.add_argument("--outcome", default="OBSERVED")
    parser.add_argument("--approved", action="store_true")
    args = parser.parse_args(argv)
    recorded = None
    if args.event_type:
        if not args.observation or not args.evidence_ref:
            parser.error("--event-type requires --observation and at least one --evidence-ref")
        recorded = record_learning_event(
            args.brand_id,
            args.campaign_id,
            event_type=args.event_type,
            observation=args.observation,
            evidence_refs=args.evidence_ref,
            asset_id=args.asset_id,
            prompt_id=args.prompt_id,
            prompt_version=args.prompt_version,
            outcome=args.outcome,
            user_approved=args.approved,
            workspace_root=args.workspace,
        )
    campaign = summarize_learning(args.brand_id, args.campaign_id, workspace_root=args.workspace)
    brand = summarize_brand_learning(args.brand_id, workspace_root=args.workspace)
    print(json.dumps({"recorded_event": recorded, "campaign": campaign, "brand": brand}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
