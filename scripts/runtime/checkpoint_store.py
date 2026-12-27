"""Atomic, resumable campaign checkpoints (stdlib only).

A checkpoint is a recovery record, not an execution engine. Harnesses remain
responsible for invoking agents/tools and must persist after each completed task.
"""
from __future__ import annotations
import argparse, json, os, tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
TERMINAL = {"completed", "cancelled"}

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\\n") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\\n"); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise

def checkpoint_path(workspace: Path, campaign_id: str) -> Path:
    safe = "".join(c for c in campaign_id if c.isalnum() or c in "-_ ").strip().replace(" ", "-")
    if not safe or safe != campaign_id.replace(" ", "-"):
        raise ValueError("campaign_id contains unsupported characters")
    return workspace / "system" / "checkpoints" / (safe + ".json")

def save_checkpoint(workspace: str | Path, campaign_id: str, *, stage: str,
                    completed_tasks: list[str], pending_tasks: list[str],
                    failed_tasks: list[dict[str, Any]] | None = None,
                    context_ref: str | None = None, status: str = "running",
                    metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    if status not in {"running", "paused", "waiting_for_approval", "failed", "completed", "cancelled"}:
        raise ValueError("invalid campaign status")
    if set(completed_tasks) & set(pending_tasks):
        raise ValueError("a task cannot be both completed and pending")
    path = checkpoint_path(Path(workspace).resolve(), campaign_id)
    previous = load_checkpoint(workspace, campaign_id) or {}
    payload = {
        "schema_version": SCHEMA_VERSION, "campaign_id": campaign_id,
        "stage": stage, "status": status,
        "completed_tasks": list(dict.fromkeys(completed_tasks)),
        "pending_tasks": list(dict.fromkeys(pending_tasks)),
        "failed_tasks": failed_tasks or [], "context_ref": context_ref,
        "metadata": metadata or {}, "created_at": previous.get("created_at", utc_now()),
        "updated_at": utc_now(), "revision": int(previous.get("revision", 0)) + 1,
    }
    _atomic_json(path, payload)
    return payload

def load_checkpoint(workspace: str | Path, campaign_id: str) -> dict[str, Any] | None:
    path = checkpoint_path(Path(workspace).resolve(), campaign_id)
    if not path.exists(): return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != SCHEMA_VERSION or data.get("campaign_id") != campaign_id:
        raise ValueError("checkpoint schema or campaign identity mismatch")
    if set(data.get("completed_tasks", [])) & set(data.get("pending_tasks", [])):
        raise ValueError("corrupt checkpoint: overlapping task states")
    return data

def resume_plan(workspace: str | Path, campaign_id: str) -> dict[str, Any]:
    data = load_checkpoint(workspace, campaign_id)
    if not data: raise FileNotFoundError(f"No checkpoint for {campaign_id}")
    return {"campaign_id": campaign_id, "resume": data["status"] not in TERMINAL,
            "stage": data["stage"], "completed_tasks": data["completed_tasks"],
            "pending_tasks": data["pending_tasks"], "failed_tasks": data["failed_tasks"],
            "requires_approval": data["status"] == "waiting_for_approval",
            "revision": data["revision"]}

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__); sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show"); s.add_argument("--workspace", required=True); s.add_argument("--campaign-id", required=True)
    r = sub.add_parser("resume-plan"); r.add_argument("--workspace", required=True); r.add_argument("--campaign-id", required=True)
    a = p.parse_args(); result = load_checkpoint(a.workspace, a.campaign_id) if a.cmd == "show" else resume_plan(a.workspace, a.campaign_id)
    print(json.dumps(result, indent=2))
if __name__ == "__main__": main()
