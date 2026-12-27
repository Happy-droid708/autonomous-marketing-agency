"""Hard gate for GPT-authored provider prompts. Never creates or rewrites prompt text."""
from __future__ import annotations
import argparse, hashlib, json, os, tempfile
from pathlib import Path
from typing import Any

VALID_STATUSES = {"DRAFT", "APPROVED", "SUBMITTED", "REJECTED", "SUPERSEDED"}
REQUIRED_FIELDS = {"prompt_id", "version", "authoring_source", "destination", "prompt_text", "content_sha256", "status"}

class PromptGateError(ValueError):
    """A prompt cannot be safely handed to a provider."""

def sha256_text(prompt_text: str) -> str:
    if not isinstance(prompt_text, str):
        raise PromptGateError("prompt_text must be a string")
    return hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()

def validate_prompt_record(record: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise PromptGateError("GPT_PROMPT_REQUIRED: prompt record must be an object")
    missing = sorted(REQUIRED_FIELDS - set(record))
    if missing:
        raise PromptGateError(f"GPT_PROMPT_REQUIRED: missing fields: {', '.join(missing)}")
    if record.get("authoring_source") != "GPT":
        raise PromptGateError("GPT_PROMPT_REQUIRED: authoring_source must be exactly GPT")
    if not isinstance(record.get("prompt_id"), str) or not record["prompt_id"].strip():
        raise PromptGateError("prompt_id must be a non-empty string")
    if isinstance(record.get("version"), bool) or not isinstance(record.get("version"), int) or record["version"] < 1:
        raise PromptGateError("version must be a positive integer")
    if not isinstance(record.get("destination"), str) or not record["destination"].strip():
        raise PromptGateError("destination must be a non-empty string")
    if not record["destination"].strip().lower().startswith("google-flow"):
        raise PromptGateError("FLOW_ONLY_VIOLATION: creative prompts must target a Google Flow operation")
    prompt_text = record.get("prompt_text")
    if not isinstance(prompt_text, str) or not prompt_text.strip():
        raise PromptGateError("GPT_PROMPT_REQUIRED: prompt_text is empty")
    if record.get("status") not in VALID_STATUSES:
        raise PromptGateError(f"status must be one of: {', '.join(sorted(VALID_STATUSES))}")
    if record.get("content_sha256") != sha256_text(prompt_text):
        raise PromptGateError("PROMPT_HASH_MISMATCH: stored prompt text does not match content_sha256")
    for field in ("parent_versions", "reference_asset_ids"):
        if field in record and not isinstance(record[field], list):
            raise PromptGateError(f"{field} must be an array when supplied")
    return record

def assert_gpt_prompt_ready(record: dict[str, Any], *, destination: str | None = None, provider_limit_chars: int | None = None) -> str:
    validate_prompt_record(record)
    if record["status"] != "APPROVED":
        raise PromptGateError(f"GPT_PROMPT_NOT_APPROVED: status is {record['status']!r}; only APPROVED prompts may be submitted")
    if destination and record["destination"] != destination:
        raise PromptGateError(f"PROMPT_DESTINATION_MISMATCH: expected {destination!r}, got {record['destination']!r}")
    if provider_limit_chars is not None:
        if isinstance(provider_limit_chars, bool) or not isinstance(provider_limit_chars, int) or provider_limit_chars < 1:
            raise PromptGateError("provider_limit_chars must be a positive integer")
        if len(record["prompt_text"]) > provider_limit_chars:
            raise PromptGateError("GPT_PROMPT_REAUTHOR_REQUIRED: prompt exceeds provider limit; return the limit to GPT. Automatic truncation is forbidden.")
    return record["prompt_text"]

def append_prompt_record(manifest_path: str | Path, record: dict[str, Any]) -> Path:
    validate_prompt_record(record)
    path = Path(manifest_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"schema_version": "1.0", "prompts": []}
    if not isinstance(data, dict) or not isinstance(data.get("prompts"), list):
        raise PromptGateError("manifest must contain a prompts array")
    key = (record["prompt_id"], record["version"])
    if any((item.get("prompt_id"), item.get("version")) == key for item in data["prompts"]):
        raise PromptGateError(f"PROMPT_VERSION_EXISTS: {key[0]} v{key[1]} is already recorded")
    data["prompts"].append(record)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try: os.unlink(tmp_name)
        except OSError: pass
        raise
    return path

def load_prompt_record(manifest_path: str | Path, prompt_id: str, version: int) -> dict[str, Any]:
    data = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    for record in data.get("prompts", []):
        if record.get("prompt_id") == prompt_id and record.get("version") == version:
            return validate_prompt_record(record)
    raise PromptGateError(f"GPT_PROMPT_REQUIRED: {prompt_id} v{version} not found in manifest")

def main() -> int:
    parser = argparse.ArgumentParser(description="Validate exact GPT-authored prompts before provider handoff.")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Check one prompt record for provider submission.")
    check.add_argument("--file", required=True)
    check.add_argument("--destination")
    check.add_argument("--provider-limit-chars", type=int)
    args = parser.parse_args()
    try:
        record = json.loads(Path(args.file).read_text(encoding="utf-8"))
        exact = assert_gpt_prompt_ready(record, destination=args.destination, provider_limit_chars=args.provider_limit_chars)
        print(json.dumps({"passed": True, "prompt_id": record["prompt_id"], "version": record["version"], "destination": record["destination"], "authoring_source": "GPT", "character_count": len(exact), "content_sha256": record["content_sha256"], "provider_prompt": exact}, ensure_ascii=False, indent=2))
        return 0
    except (OSError, json.JSONDecodeError, PromptGateError) as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, ensure_ascii=False))
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
