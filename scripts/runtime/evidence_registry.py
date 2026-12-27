"""Append-only research evidence registry with explicit verification states."""
from __future__ import annotations
import argparse, json, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from typing import Any

TYPES={"VERIFIED_FACT","DIRECT_OBSERVATION","THIRD_PARTY_ESTIMATE","STRATEGIC_HYPOTHESIS","RECOMMENDATION","USER_PROVIDED"}
STATUSES={"unverified","corroborated","contradicted","rejected"}
def now(): return datetime.now(timezone.utc).isoformat()
def validate_url(url: str) -> None:
    p=urlparse(url)
    if p.scheme not in {"http","https"} or not p.hostname or p.username or p.password:
        raise ValueError("source_url must be an absolute public HTTP(S) URL without embedded credentials")
    if p.hostname.lower() in {"localhost","metadata.google.internal"} or p.hostname.lower().endswith(".local"):
        raise ValueError("local/internal source hosts are not allowed")
def add_evidence(workspace: str|Path, brand_id: str, campaign_id: str, *, claim: str,
                 evidence_type: str, source_url: str, accessed_at: str|None=None,
                 published_at: str|None=None, excerpt: str="", confidence: float=0.5,
                 verification_status: str="unverified", independent_source_group: str|None=None,
                 notes: str="") -> dict[str,Any]:
    if evidence_type not in TYPES: raise ValueError("unsupported evidence_type")
    if verification_status not in STATUSES: raise ValueError("unsupported verification_status")
    if not claim.strip(): raise ValueError("claim is required")
    if not 0 <= confidence <= 1: raise ValueError("confidence must be between 0 and 1")
    validate_url(source_url)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", brand_id): raise ValueError("invalid brand_id")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}", campaign_id): raise ValueError("invalid campaign_id")
    record={"evidence_id":f"ev-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}","brand_id":brand_id,
      "campaign_id":campaign_id,"claim":claim.strip(),"evidence_type":evidence_type,"source_url":source_url,
      "accessed_at":accessed_at or now(),"published_at":published_at,"excerpt":excerpt[:3000],
      "confidence":confidence,"verification_status":verification_status,
      "independent_source_group":independent_source_group,"notes":notes,"recorded_at":now()}
    path=Path(workspace).resolve()/"brands"/brand_id/"campaigns"/campaign_id/"research"/"evidence.jsonl"
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("a",encoding="utf-8",newline="\n") as f: f.write(json.dumps(record,ensure_ascii=False)+"\n")
    return record
def audit_evidence(path: str|Path) -> dict[str,Any]:
    p=Path(path); records=[]
    if p.exists():
      for n,line in enumerate(p.read_text(encoding="utf-8").splitlines(),1):
        if not line.strip(): continue
        try: records.append(json.loads(line))
        except json.JSONDecodeError: raise ValueError(f"invalid JSONL at line {n}")
    groups={}
    for r in records:
      key=re.sub(r"\W+"," ",r.get("claim","").lower()).strip()
      groups.setdefault(key,[]).append(r)
    report=[]
    for claim,items in groups.items():
      sources={i.get("independent_source_group") or i.get("source_url") for i in items}
      statuses={i.get("verification_status") for i in items}
      report.append({"claim":claim,"evidence_count":len(items),"independent_source_count":len(sources),
        "status":"contradicted" if "contradicted" in statuses else "corroborated" if len(sources)>=2 and "corroborated" in statuses else "unverified"})
    return {"total_records":len(records),"claims":report,"unverified_claims":sum(x["status"]=="unverified" for x in report),
            "contradicted_claims":sum(x["status"]=="contradicted" for x in report),
            "warning":"Two URLs are not necessarily independent sources; verify ownership and syndication manually."}
def main():
 p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="cmd",required=True)
 a=sub.add_parser("audit"); a.add_argument("--file",required=True); args=p.parse_args(); print(json.dumps(audit_evidence(args.file),indent=2))
if __name__=="__main__": main()
