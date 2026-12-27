"""Verbatim GPT-authored prompt registry with SHA-256 integrity checks (stdlib only).

Enforces the Single Prompt Authority contract:
- Only exact GPT-authored prompt text is registered (`authoring_source == "GPT"`).
- Content is never rewritten, truncated, or auto-expanded by local scripts.
- Downstream execution gates call `verify_gpt_prompt()`, returning `GPT_PROMPT_REQUIRED`
  if missing or `PROMPT_HASH_MISMATCH` if altered.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _validate_ids(brand_id: str, campaign_id: str) -> None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", brand_id):
        raise ValueError("invalid brand_id")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}", campaign_id):
        raise ValueError("invalid campaign_id")


def manifest_path(workspace: str | Path, brand_id: str, campaign_id: str) -> Path:
    _validate_ids(brand_id, campaign_id)
    return (
        Path(workspace).resolve()
        / "brands"
        / brand_id
        / "campaigns"
        / campaign_id
        / "prompts"
        / "multimodal-production-manifest.json"
    )


def _load_or_init_manifest(path: Path, brand_id: str, campaign_id: str) -> dict[str, Any]:
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        data.setdefault("prompts", [])
        return data
    return {
        "schema_version": "1.0",
        "brand_id": brand_id,
        "campaign_id": campaign_id,
        "approval_status": "DRAFT",
        "assets": [],
        "prompts": [],
        "scene_reviews": [],
        "voice_profiles": [],
        "provider_runs": [],
        "human_approval_required": True,
        "updated_at": _utc_now(),
    }


def prompt_sha256(prompt_text: str) -> str:
    return hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()


def register_gpt_prompt(
    workspace: str | Path,
    brand_id: str,
    campaign_id: str,
    *,
    prompt_id: str,
    destination: str,
    prompt_text: str,
    version: int | None = None,
    source_parent_versions: dict[str, Any] | None = None,
    reference_asset_ids: list[str] | None = None,
    status: str = "APPROVED",
    provider_run_id: str | None = None,
) -> dict[str, Any]:
    if not prompt_id or not prompt_id.strip():
        raise ValueError("prompt_id is required")
    if not destination or not destination.strip():
        raise ValueError("destination is required")
    if not prompt_text or not prompt_text.strip():
        raise ValueError("GPT_PROMPT_REQUIRED: prompt_text must be non-empty")
    if status not in {"DRAFT", "APPROVED", "SUBMITTED", "REJECTED", "SUPERSEDED"}:
        raise ValueError("invalid prompt status")

    path = manifest_path(workspace, brand_id, campaign_id)
    manifest = _load_or_init_manifest(path, brand_id, campaign_id)
    prompts: list[dict[str, Any]] = manifest["prompts"]

    existing_versions = [
        int(p.get("version", 0))
        for p in prompts
        if p.get("prompt_id") == prompt_id and p.get("destination") == destination
    ]
    next_version = version if version is not None else (max(existing_versions, default=0) + 1)
    if next_version < 1:
        raise ValueError("version must be >= 1")

    for p in prompts:
        if (
            p.get("prompt_id") == prompt_id
            and p.get("destination") == destination
            and int(p.get("version", 0)) < next_version
            and p.get("status") in {"DRAFT", "APPROVED", "SUBMITTED"}
        ):
            p["status"] = "SUPERSEDED"

    entry: dict[str, Any] = {
        "prompt_id": prompt_id,
        "version": next_version,
        "authoring_source": "GPT",
        "destination": destination,
        "prompt_text": prompt_text,
        "content_sha256": prompt_sha256(prompt_text),
        "source_parent_versions": source_parent_versions or {},
        "reference_asset_ids": list(reference_asset_ids or []),
        "status": status,
    }
    if provider_run_id:
        entry["provider_run_id"] = provider_run_id

    prompts.append(entry)
    manifest["updated_at"] = _utc_now()
    _atomic_json(path, manifest)
    return entry


def verify_gpt_prompt(
    workspace: str | Path,
    brand_id: str,
    campaign_id: str,
    *,
    prompt_id: str,
    destination: str | None = None,
) -> dict[str, Any]:
    path = manifest_path(workspace, brand_id, campaign_id)
    if not path.exists():
        return {"valid": False, "error": "GPT_PROMPT_REQUIRED", "detail": "production manifest not found", "prompt_id": prompt_id}

    manifest = json.loads(path.read_text(encoding="utf-8"))
    candidates = [
        p
        for p in manifest.get("prompts", [])
        if p.get("prompt_id") == prompt_id
        and (destination is None or p.get("destination") == destination)
        and p.get("status") not in {"REJECTED", "SUPERSEDED"}
    ]
    if not candidates:
        return {"valid": False, "error": "GPT_PROMPT_REQUIRED", "detail": "no active GPT prompt registered", "prompt_id": prompt_id, "destination": destination}

    latest = max(candidates, key=lambda p: int(p.get("version", 0)))
    if latest.get("authoring_source") != "GPT" or not str(latest.get("prompt_text", "")).strip():
        return {"valid": False, "error": "GPT_PROMPT_REQUIRED", "detail": "authoring_source must be GPT with non-empty prompt_text", "prompt_id": prompt_id}

    expected_hash = prompt_sha256(latest["prompt_text"])
    if latest.get("content_sha256") != expected_hash:
        return {
            "valid": False,
            "error": "PROMPT_HASH_MISMATCH",
            "detail": "stored prompt_text hash does not match content_sha256",
            "prompt_id": prompt_id,
            "expected_sha256": expected_hash,
            "stored_sha256": latest.get("content_sha256"),
        }

    return {
        "valid": True,
        "prompt_id": latest["prompt_id"],
        "version": latest["version"],
        "authoring_source": "GPT",
        "destination": latest["destination"],
        "content_sha256": expected_hash,
        "status": latest["status"],
        "prompt_text": latest["prompt_text"],
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    reg = sub.add_parser("register")
    reg.add_argument("--workspace", required=True)
    reg.add_argument("--brand-id", required=True)
    reg.add_argument("--campaign-id", required=True)
    reg.add_argument("--prompt-id", required=True)
    reg.add_argument("--destination", required=True)
    reg.add_argument("--text", default=None)
    reg.add_argument("--file", default=None)
    reg.add_argument("--version", type=int, default=None)
    reg.add_argument("--status", default="APPROVED")

    ver = sub.add_parser("verify")
    ver.add_argument("--workspace", required=True)
    ver.add_argument("--brand-id", required=True)
    ver.add_argument("--campaign-id", required=True)
    ver.add_argument("--prompt-id", required=True)
    ver.add_argument("--destination", default=None)

    args = p.parse_args()
    if args.cmd == "register":
        text = Path(args.file).read_text(encoding="utf-8") if args.file else (args.text or "")
        res = register_gpt_prompt(
            args.workspace,
            args.brand_id,
            args.campaign_id,
            prompt_id=args.prompt_id,
            destination=args.destination,
            prompt_text=text,
            version=args.version,
            status=args.status,
        )
        print(json.dumps(res, indent=2))
    else:
        res = verify_gpt_prompt(
            args.workspace,
            args.brand_id,
            args.campaign_id,
            prompt_id=args.prompt_id,
            destination=args.destination,
        )
        print(json.dumps(res, indent=2))
        raise SystemExit(0 if res["valid"] else 1)


if __name__ == "__main__":
    main()
