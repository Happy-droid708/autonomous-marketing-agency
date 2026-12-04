"""Research utilities: domain dedupe, provenance scoring, cross-verification, coverage, competitors, keywords, Meta Ads, Quora, QA."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import (
    file_lock,
    read_json,
    resolve_brand_dir,
    resolve_campaign_dir,
    resolve_workspace,
    slugify,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)
from security.sanitizer import (
    redact_secrets,
    sanitize_csv_cell,
    sanitize_structured_data,
    sanitize_untrusted_text,
    validate_external_url,
)
from validation.schema_validator import SCHEMAS_DIR, validate_against_schema, validate_domain_rules


PRIMARY_LAB_DOMAINS = {"gia.edu", "igi.org", "grs-swisslab.com", "gii.in", "iigj.org", "bis.gov.in"}
COMMUNITY_DOMAINS = {"quora.com", "reddit.com"}


def normalize_domain(url_or_domain: str) -> str:
    """Extract lowercase root hostname without scheme or leading www."""
    raw = url_or_domain.strip()
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.netloc or parsed.path).split(":")[0].lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def score_source_reliability(url: str, evidence_type: str = "DIRECT_OBSERVATION") -> dict[str, Any]:
    """Assign a deterministic source reliability tier & score based on domain authority & evidence type."""
    domain = normalize_domain(url)
    if domain in PRIMARY_LAB_DOMAINS or domain.endswith(".gov") or domain.endswith(".gov.in") or domain.endswith(".edu"):
        base, tier = 0.95, "PRIMARY_INSTITUTIONAL"
    elif domain == "facebook.com" or "ads/library" in url:
        base, tier = 0.85, "OFFICIAL_PLATFORM_ARCHIVE"
    elif domain in COMMUNITY_DOMAINS:
        base, tier = 0.45, "USER_COMMUNITY_OPINION"
    elif evidence_type == "DIRECT_OBSERVATION":
        base, tier = 0.75, "DIRECT_PRIMARY_SITE"
    elif evidence_type == "THIRD_PARTY_ESTIMATE":
        base, tier = 0.50, "THIRD_PARTY_ESTIMATE"
    else:
        base, tier = 0.40, "UNCORROBORATED"
    return {"domain": domain, "tier": tier, "reliability_score": base}


def cross_verify_claim(claim_text: str, sources: list[dict[str, str]]) -> dict[str, Any]:
    """Compute confidence classification from independent corroborating source domains."""
    unique_domains = sorted({normalize_domain(s.get("url", "")) for s in sources if s.get("url")})
    scores = [score_source_reliability(s["url"], s.get("evidence_type", "DIRECT_OBSERVATION"))["reliability_score"] for s in sources if s.get("url")]
    avg_score = round(sum(scores) / len(scores), 2) if scores else 0.0

    if len(unique_domains) >= 2 and avg_score >= 0.7:
        confidence = "HIGH"
    elif len(unique_domains) >= 1 and avg_score >= 0.65:
        confidence = "MEDIUM"
    elif len(unique_domains) >= 1:
        confidence = "LOW"
    else:
        confidence = "UNVERIFIED"

    return {
        "claim": redact_secrets(claim_text),
        "corroborating_domains": unique_domains,
        "source_count": len(unique_domains),
        "avg_reliability_score": avg_score,
        "confidence": confidence,
    }


def dedupe_domains(
    items: list[dict[str, str] | str],
    *,
    exclude_domains: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Deduplicate search results by normalized domain while filtering unsafe URLs."""
    excluded = {normalize_domain(d) for d in (exclude_domains or set())}
    by_domain: dict[str, dict[str, Any]] = {}
    for entry in items:
        if isinstance(entry, str):
            url, query = entry, ""
        else:
            url = entry.get("url", "")
            query = entry.get("query", "")
        candidate_url = url if "://" in url else f"https://{url}"
        ok, _ = validate_external_url(candidate_url)
        if not ok:
            continue
        domain = normalize_domain(candidate_url)
        if not domain or domain in excluded:
            continue
        if domain not in by_domain:
            by_domain[domain] = {
                "domain": domain,
                "url": candidate_url,
                "discovery_queries": [query] if query else [],
            }
        elif query and query not in by_domain[domain]["discovery_queries"]:
            by_domain[domain]["discovery_queries"].append(query)
    return list(by_domain.values())


def generate_search_coverage_report(
    brand_id: str,
    queries_executed: list[str],
    raw_urls: list[str],
    unique_domains: list[dict[str, Any]],
    *,
    excluded_domains: list[str] | None = None,
    failed_queries: list[dict[str, str]] | None = None,
    workspace_root: str | Path | None = None,
) -> Path:
    """Persist search coverage telemetry to prevent shallow single-query research."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    report = {
        "brand_id": norm_brand,
        "generated_at": utc_now_iso(),
        "queries_executed_count": len(queries_executed),
        "queries_executed": queries_executed,
        "failed_queries": failed_queries or [],
        "raw_urls_collected": len(raw_urls),
        "unique_domains_count": len(unique_domains),
        "excluded_domains": excluded_domains or [],
        "coverage_adequate": len(queries_executed) >= 3 and len(unique_domains) >= 5,
    }
    dest = resolve_brand_dir(root, norm_brand) / "intelligence" / "markets" / "search-coverage.json"
    return write_json_atomic(dest, report)


def batch_items(items: list[Any], batch_size: int = 5) -> list[list[Any]]:
    """Split a list into sequential batches for bounded parallel agent execution."""
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    return [items[i : i + batch_size] for i in range(0, len(items), batch_size)]


def _validate(schema_name: str, payload: dict[str, Any]) -> None:
    schema = read_json(SCHEMAS_DIR / schema_name)
    errs = validate_against_schema(payload, schema) + validate_domain_rules(schema_name, payload)
    if errs:
        raise ValueError(f"Validation error ({schema_name}): " + "; ".join(errs))


def _sanitize_competitor_record(record: dict[str, Any]) -> dict[str, Any]:
    """Sanitize all untrusted strings extracted from competitor websites and attach reliability score."""
    ok, reason = validate_external_url(record.get("url", ""))
    if not ok:
        raise ValueError(f"Unsafe competitor URL ({reason})")
    adv = record.get("advertising")
    if isinstance(adv, dict) and adv.get("meta_ads_library_url"):
        ad_ok, ad_reason = validate_external_url(adv["meta_ads_library_url"])
        if not ad_ok:
            raise ValueError(f"Unsafe competitor meta_ads_library_url ({ad_reason})")

    warnings: list[dict[str, str]] = []
    sanitized = sanitize_structured_data(dict(record), source_url=record["url"], warnings_out=warnings)
    if warnings:
        existing_w = list(sanitized.get("security_warnings") or [])
        existing_w.extend(warnings)
        sanitized["security_warnings"] = existing_w
    pos = sanitized.get("positioning", {})
    sanitized["source_reliability"] = score_source_reliability(
        sanitized["url"],
        pos.get("epistemic_type", "DIRECT_OBSERVATION") if isinstance(pos, dict) else "DIRECT_OBSERVATION",
    )
    return sanitized


def build_evidence_record(
    claim: str,
    *,
    source_url: str,
    source_title: str = "",
    source_type: str = "website",
    epistemic_type: str = "DIRECT_OBSERVATION",
    relevant_evidence: str = "",
    verification_status: str = "OBSERVED",
    contradictory_findings: list[str] | None = None,
    retrieved_at: str | None = None,
) -> dict[str, Any]:
    """Create a structured, sanitized, provenance-tracked intelligence evidence record."""
    ok, reason = validate_external_url(source_url)
    if not ok:
        raise ValueError(f"Unsafe evidence source_url ({reason})")
    valid_epistemic = {
        "VERIFIED_FACT",
        "THIRD_PARTY_ESTIMATE",
        "DIRECT_OBSERVATION",
        "STRATEGIC_HYPOTHESIS",
        "RECOMMENDATION",
    }
    if epistemic_type not in valid_epistemic:
        raise ValueError(f"Invalid epistemic_type {epistemic_type!r}; choose from {sorted(valid_epistemic)}")

    rel = score_source_reliability(source_url, epistemic_type)
    score = rel["reliability_score"]
    confidence = "HIGH" if score >= 0.85 else "MEDIUM" if score >= 0.65 else "LOW"
    san_claim = sanitize_untrusted_text(claim, source_url=source_url, wrap_delimiter=False)
    san_ev = sanitize_untrusted_text(relevant_evidence, source_url=source_url, wrap_delimiter=False)
    return {
        "claim": san_claim["plain_text"],
        "source_url": source_url,
        "source_title": redact_secrets(source_title.strip()),
        "source_type": source_type,
        "source_reliability": rel,
        "retrieved_at": retrieved_at or utc_now_iso(),
        "relevant_evidence": san_ev["plain_text"],
        "confidence_level": confidence,
        "verification_status": verification_status,
        "epistemic_type": epistemic_type,
        "contradictory_findings": [redact_secrets(c) for c in (contradictory_findings or [])],
        "injection_warning": san_claim["injection_detected"] or san_ev["injection_detected"],
    }


def _research_cache_path(brand_dir: Path, cache_key: str) -> Path:
    digest = hashlib.sha256(cache_key.strip().lower().encode("utf-8")).hexdigest()[:24]
    return brand_dir / "intelligence" / ".cache" / f"{digest}.json"


def save_research_cache(
    brand_id: str,
    cache_key: str,
    payload: Any,
    *,
    ttl_hours: int = 168,
    workspace_root: str | Path | None = None,
) -> Path:
    """Cache sanitized research results per brand to avoid redundant web queries."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    dest = _research_cache_path(brand_dir, cache_key)
    now = datetime.now(timezone.utc)
    record = {
        "brand_id": norm_brand,
        "cache_key": cache_key,
        "cached_at": now.replace(microsecond=0).isoformat(),
        "expires_at": (now + timedelta(hours=ttl_hours)).replace(microsecond=0).isoformat(),
        "payload": sanitize_structured_data(payload, source_url=f"cache:{norm_brand}"),
    }
    return write_json_atomic(dest, record)


def get_cached_research(
    brand_id: str,
    cache_key: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return cached brand research payload if present and unexpired, else None."""
    root = resolve_workspace(workspace_root)
    brand_dir = resolve_brand_dir(root, slugify(brand_id))
    rec = read_json(_research_cache_path(brand_dir, cache_key))
    if not rec:
        return None
    exp = rec.get("expires_at")
    if exp:
        try:
            if datetime.now(timezone.utc) >= datetime.fromisoformat(exp):
                return None
        except ValueError:
            return None
    return rec


def save_competitor(record: dict[str, Any], workspace_root: str | Path | None = None) -> Path:
    """Sanitize, validate, and save a brand-isolated competitor analysis JSON file."""
    record = _sanitize_competitor_record(dict(record))
    _validate("competitor.schema.json", record)
    root = resolve_workspace(workspace_root)
    brand_id = slugify(record["brand_id"])
    domain = normalize_domain(record["domain"])
    record["domain"] = domain
    dest = resolve_brand_dir(root, brand_id) / "intelligence" / "competitors" / f"{slugify(domain)}.json"
    return write_json_atomic(dest, record)


def load_competitors(brand_id: str, workspace_root: str | Path | None = None) -> list[dict[str, Any]]:
    """Load all competitor records strictly for one brand_id."""
    root = resolve_workspace(workspace_root)
    comp_dir = resolve_brand_dir(root, brand_id) / "intelligence" / "competitors"
    if not comp_dir.exists():
        return []
    records = []
    for f in sorted(comp_dir.glob("*.json")):
        data = read_json(f)
        if data and data.get("brand_id") == slugify(brand_id):
            records.append(data)
    return records


def save_keywords(
    brand_id: str,
    records: list[dict[str, Any]],
    workspace_root: str | Path | None = None,
) -> tuple[Path, Path]:
    """Validate, sanitize, merge-dedupe, and save brand-isolated keywords as JSON and CSV."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    kw_dir = resolve_brand_dir(root, norm_brand) / "intelligence" / "keywords"
    kw_dir.mkdir(parents=True, exist_ok=True)
    json_path = kw_dir / "keywords.json"
    csv_path = kw_dir / "keywords.csv"

    with file_lock(json_path):
        existing = read_json(json_path, default=[])
        merged: dict[str, dict[str, Any]] = {r["keyword"].strip().lower(): r for r in existing}
        for raw_rec in records:
            rec = dict(raw_rec)
            src_url = rec.get("source_url", "")
            ok, reason = validate_external_url(src_url)
            if not ok:
                raise ValueError(f"Unsafe keyword source_url ({reason})")
            rec = sanitize_structured_data(rec, source_url=src_url)
            rec["brand_id"] = norm_brand
            _validate("keyword.schema.json", rec)
            merged[rec["keyword"].strip().lower()] = rec

        ordered = sorted(merged.values(), key=lambda r: (r["cluster"], r["category"], r["keyword"]))
        write_json_atomic(json_path, ordered)

        fieldnames = [
            "brand_id",
            "keyword",
            "category",
            "intent",
            "cluster",
            "target_page_type",
            "target_url_slug",
            "observed_rank_position",
            "opportunity_tier",
            "volume_status",
            "measured_volume",
            "evidence_type",
            "source_url",
            "accessed_at",
        ]
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in ordered:
            safe_row = {k: sanitize_csv_cell(row.get(k)) for k in fieldnames}
            writer.writerow(safe_row)
        write_text_atomic(csv_path, buf.getvalue())
    return json_path, csv_path


def _resolve_ad_lib_root(root: Path, brand_id: str | None = None) -> Path:
    """Resolve the Meta Ads Library directory inside a brand folder (or _shared if unspecified)."""
    if brand_id:
        return resolve_brand_dir(root, brand_id) / "meta-ads-library"
    return root / "brands" / "_shared" / "meta-ads-library"


def save_ad_reference(record: dict[str, Any], workspace_root: str | Path | None = None) -> Path:
    """Sanitize, validate, and store a Meta Ads Library reference inside the brand's folder."""
    ok, reason = validate_external_url(record.get("source_url", ""))
    if not ok:
        raise ValueError(f"Unsafe ad source_url ({reason})")
    if record.get("landing_page"):
        lp_ok, lp_reason = validate_external_url(record["landing_page"])
        if not lp_ok:
            raise ValueError(f"Unsafe ad landing_page ({lp_reason})")
    warnings: list[dict[str, str]] = []
    record = sanitize_structured_data(dict(record), source_url=record["source_url"], warnings_out=warnings)
    if warnings:
        record["security_warnings"] = warnings
    _validate("advertisement.schema.json", record)
    root = resolve_workspace(workspace_root)
    lib_root = _resolve_ad_lib_root(root, record.get("brand_id"))
    cat_dir = lib_root / record["category_folder"]
    cat_dir.mkdir(parents=True, exist_ok=True)
    ad_file = cat_dir / f"{record['ad_id']}.json"
    db_path = lib_root / "ad-intelligence-db.json"
    with file_lock(db_path):
        write_json_atomic(ad_file, record)
        db = read_json(db_path, default={"updated_at": utc_now_iso(), "ads": []})
        ads = [a for a in db.get("ads", []) if a.get("ad_id") != record["ad_id"]]
        entry = dict(record)
        entry["reference_file"] = str(ad_file.relative_to(lib_root)).replace("\\", "/")
        ads.append(entry)
        db["ads"] = ads
        db["updated_at"] = utc_now_iso()
        write_json_atomic(db_path, db)
    return ad_file


def query_ad_library(
    *,
    brand_id: str | None = None,
    advertiser: str | None = None,
    ad_format: str | None = None,
    category: str | None = None,
    angle: str | None = None,
    tag: str | None = None,
    workspace_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Retrieve matching ad references from a brand's Meta Ads DB (or across all brands if brand_id is omitted)."""
    root = resolve_workspace(workspace_root)
    all_ads: list[dict[str, Any]] = []
    if brand_id:
        db = read_json(_resolve_ad_lib_root(root, brand_id) / "ad-intelligence-db.json", default={"ads": []})
        all_ads.extend(db.get("ads", []))
    else:
        brands_dir = root / "brands"
        if brands_dir.exists():
            for b_dir in sorted(brands_dir.iterdir()):
                if b_dir.is_dir():
                    db = read_json(b_dir / "meta-ads-library" / "ad-intelligence-db.json", default={"ads": []})
                    all_ads.extend(db.get("ads", []))

    results: list[dict[str, Any]] = []
    for ad in all_ads:
        if advertiser and advertiser.lower() not in ad.get("advertiser", "").lower():
            continue
        if ad_format and ad.get("format") != ad_format:
            continue
        if category and ad.get("category_folder") != category:
            continue
        if angle and angle.lower() not in ad.get("marketing_angle", "").lower():
            continue
        if tag and tag.lower() not in [t.lower() for t in ad.get("tags", [])]:
            continue
        results.append(ad)
    return results


def _resolve_quora_root(root: Path, brand_id: str = "", question_id: str = "") -> Path:
    """Resolve the quora-marketing directory inside the owning brand folder."""
    if brand_id:
        return resolve_brand_dir(root, brand_id) / "quora-marketing"
    if question_id:
        qid = slugify(question_id)
        brands_dir = root / "brands"
        if brands_dir.exists():
            for b_dir in sorted(brands_dir.iterdir()):
                q_dir = b_dir / "quora-marketing"
                if (
                    (q_dir / "discovered-questions" / f"{qid}.json").exists()
                    or (q_dir / "answer-drafts" / f"{qid}.json").exists()
                    or (q_dir / "approved-answers" / f"{qid}.json").exists()
                ):
                    return q_dir
    return root / "brands" / "_shared" / "quora-marketing"


def save_community_question(
    question_id: str,
    platform: str,
    question_text: str,
    source_url: str,
    *,
    brand_id: str = "",
    topic: str = "gemstones",
    existing_answers_summary: str = "",
    information_gaps: list[str] | None = None,
    workspace_root: str | Path | None = None,
) -> Path:
    """Sanitize and save a discovered Quora or Reddit question and gap analysis inside the brand folder."""
    if platform not in {"quora", "reddit"}:
        raise ValueError("platform must be 'quora' or 'reddit'")
    ok, reason = validate_external_url(source_url)
    if not ok:
        raise ValueError(f"Unsafe community source_url ({reason})")
    san_q = sanitize_untrusted_text(question_text, source_url=source_url, wrap_delimiter=False)
    san_sum = sanitize_untrusted_text(existing_answers_summary, source_url=source_url, wrap_delimiter=False)

    root = resolve_workspace(workspace_root)
    q_root = _resolve_quora_root(root, brand_id=brand_id)
    qid = slugify(question_id)
    q_record = {
        "question_id": qid,
        "platform": platform,
        "brand_id": slugify(brand_id) if brand_id else "",
        "topic": topic,
        "question_text": san_q["plain_text"],
        "source_url": source_url,
        "source_reliability": score_source_reliability(source_url),
        "injection_warning": san_q["injection_detected"] or san_sum["injection_detected"],
        "discovered_at": utc_now_iso(),
    }
    q_path = write_json_atomic(q_root / "discovered-questions" / f"{qid}.json", q_record)
    ref_lines = [
        f"Question ID: {qid}",
        f"Platform: {platform}",
        f"Topic: {topic}",
        f"Source URL: {source_url}",
        f"Discovered At: {q_record['discovered_at']}",
        "",
        "Question:",
        san_q["plain_text"],
    ]
    if existing_answers_summary:
        ref_lines.extend(["", "Existing Answers Summary:", san_sum["plain_text"]])
    if information_gaps:
        ref_lines.extend(["", "Information Gaps:"])
        ref_lines.extend(f"- {g}" for g in information_gaps)
    ref_txt_path = q_root / "discovered-questions" / f"{qid}-reference.txt"
    write_text_atomic(ref_txt_path, "\n".join(ref_lines) + "\n")

    if existing_answers_summary or information_gaps:
        analysis = {
            "question_id": qid,
            "platform": platform,
            "existing_answers_summary": san_sum["plain_text"],
            "information_gaps": information_gaps or [],
            "analyzed_at": utc_now_iso(),
        }
        write_json_atomic(q_root / "question-analysis" / f"{qid}.json", analysis)
    return q_path


def save_answer_draft(
    question_id: str,
    draft_markdown: str,
    *,
    brand_id: str = "",
    platform: str = "quora",
    brand_reference_included: bool = True,
    supporting_resources: list[str] | None = None,
    workspace_root: str | Path | None = None,
) -> Path:
    """Save an original community answer draft awaiting human approval (JSON + .txt) inside the brand folder."""
    if platform not in {"quora", "reddit"}:
        raise ValueError("platform must be 'quora' or 'reddit'")
    root = resolve_workspace(workspace_root)
    q_root = _resolve_quora_root(root, brand_id=brand_id, question_id=question_id)
    qid = slugify(question_id)
    clean_text = redact_secrets(draft_markdown)
    meta = {
        "question_id": qid,
        "platform": platform,
        "status": "DRAFT_AWAITING_APPROVAL",
        "brand_reference_included": brand_reference_included,
        "supporting_resources": [redact_secrets(str(r)) for r in (supporting_resources or [])],
        "draft_markdown": clean_text,
        "created_at": utc_now_iso(),
    }
    draft_dir = q_root / "answer-drafts"
    json_path = write_json_atomic(draft_dir / f"{qid}.json", meta)
    write_text_atomic(draft_dir / f"{qid}.txt", clean_text + "\n")
    return json_path


def approve_answer_draft(
    question_id: str,
    approver_notes: str = "",
    *,
    brand_id: str = "",
    workspace_root: str | Path | None = None,
) -> Path:
    """Approve an answer draft so it moves to approved-answers/ (JSON + .txt)."""
    root = resolve_workspace(workspace_root)
    q_root = _resolve_quora_root(root, brand_id=brand_id, question_id=question_id)
    qid = slugify(question_id)
    draft_path = q_root / "answer-drafts" / f"{qid}.json"
    with file_lock(draft_path):
        draft = read_json(draft_path)
        if not draft:
            raise FileNotFoundError(f"Draft not found for question '{qid}'")
        draft["status"] = "APPROVED"
        draft["approved_at"] = utc_now_iso()
        draft["approver_notes"] = redact_secrets(approver_notes)
        app_dir = q_root / "approved-answers"
        json_path = write_json_atomic(app_dir / f"{qid}.json", draft)
        write_text_atomic(app_dir / f"{qid}.txt", (draft.get("draft_markdown") or "") + "\n")
    return json_path


def publish_answer(
    question_id: str,
    published_url: str,
    *,
    brand_id: str = "",
    workspace_root: str | Path | None = None,
) -> Path:
    """Record a published answer ONLY if an explicit approved-answers record exists (JSON + .txt)."""
    ok, reason = validate_external_url(published_url)
    if not ok:
        raise ValueError(f"Unsafe published_url ({reason})")
    root = resolve_workspace(workspace_root)
    q_root = _resolve_quora_root(root, brand_id=brand_id, question_id=question_id)
    qid = slugify(question_id)
    approved_path = q_root / "approved-answers" / f"{qid}.json"
    with file_lock(approved_path):
        approved = read_json(approved_path)
        if not approved or approved.get("status") != "APPROVED":
            raise PermissionError(
                f"Publishing blocked for '{qid}': explicit human approval in approved-answers/ is required."
            )
        if approved.get("platform") == "reddit":
            raise PermissionError("Automated publishing to Reddit is disabled by policy (research & drafting only).")

        approved["status"] = "PUBLISHED"
        approved["published_url"] = published_url
        approved["published_at"] = utc_now_iso()
        pub_dir = q_root / "published-answers"
        json_path = write_json_atomic(pub_dir / f"{qid}.json", approved)
        write_text_atomic(
            pub_dir / f"{qid}.txt",
            f"Published URL: {published_url}\n\n{approved.get('draft_markdown') or ''}\n",
        )
    return json_path


def save_qa_report(report: dict[str, Any], workspace_root: str | Path | None = None) -> Path:
    """Validate (including independent reviewer check) and store a QA report."""
    _validate("qa-report.schema.json", report)
    root = resolve_workspace(workspace_root)
    camp_dir = resolve_campaign_dir(root, report["campaign_id"], report.get("brand_id"))
    dest = camp_dir / "quality-reports" / f"{report['report_id']}.json"
    return write_json_atomic(dest, report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Marketing intelligence & research CLI.")
    parser.add_argument("--workspace", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_dedupe = sub.add_parser("dedupe-domains")
    p_dedupe.add_argument("--urls", nargs="+", required=True)
    p_dedupe.add_argument("--batch-size", type=int, default=5)

    p_qads = sub.add_parser("query-ads")
    p_qads.add_argument("--brand-id", default=None)
    p_qads.add_argument("--advertiser", default=None)
    p_qads.add_argument("--format", dest="ad_format", default=None)
    p_qads.add_argument("--category", default=None)
    p_qads.add_argument("--angle", default=None)
    p_qads.add_argument("--tag", default=None)

    p_quora = sub.add_parser("approve-quora")
    p_quora.add_argument("--question-id", required=True)
    p_quora.add_argument("--brand-id", default="")
    p_quora.add_argument("--notes", default="")

    args = parser.parse_args(argv)
    if args.cmd == "dedupe-domains":
        unique = dedupe_domains(args.urls)
        batches = batch_items(unique, batch_size=args.batch_size)
        print(json.dumps({"unique_count": len(unique), "unique": unique, "batches": batches}, indent=2))
    elif args.cmd == "query-ads":
        print(
            json.dumps(
                query_ad_library(
                    brand_id=args.brand_id,
                    advertiser=args.advertiser,
                    ad_format=args.ad_format,
                    category=args.category,
                    angle=args.angle,
                    tag=args.tag,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    elif args.cmd == "approve-quora":
        path = approve_answer_draft(args.question_id, args.notes, brand_id=args.brand_id, workspace_root=args.workspace)
        print(json.dumps({"approved_file": str(path)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
