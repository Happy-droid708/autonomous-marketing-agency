"""Persistent Task DAG, Checkpointing, Exponential Backoff, Circuit Breakers, DLQ, and Approval Engine."""

from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import (
    append_jsonl,
    file_lock,
    read_json,
    resolve_campaign_dir,
    resolve_workspace,
    utc_now_iso,
    write_json_atomic,
)
from agent_contracts import estimate_task_cost, get_agent_contract
from security.sanitizer import redact_secrets
from validation.schema_validator import SCHEMAS_DIR, validate_against_schema


VALID_STATUSES = {
    "PENDING",
    "RUNNING",
    "WAITING_FOR_APPROVAL",
    "COMPLETED",
    "FAILED",
    "REQUIRES_REVIEW",
}

LIFECYCLE_STAGES = [
    "BRIEF",
    "RESEARCH",
    "STRATEGY",
    "CAMPAIGN_PLANNING",
    "CREATIVE_DEVELOPMENT",
    "INDEPENDENT_QA",
    "APPROVAL",
    "EXPORT",
    "PERFORMANCE_TRACKING",
    "LEARNING",
]

NON_RETRYABLE_CLASSES = {"AUTH_REQUIRED", "VALIDATION_ERROR", "POLICY_VIOLATION", "PERMANENT"}


def classify_error(error_message: str) -> str:
    """Classify an error string for retry, circuit-breaker, and dead-letter decisions."""
    msg = (error_message or "").lower()
    if any(k in msg for k in ("429", "rate limit", "too many requests", "quota")):
        return "RATE_LIMIT"
    if any(k in msg for k in ("timeout", "timed out", "504", "deadline")):
        return "TIMEOUT"
    if any(k in msg for k in ("401", "403", "auth", "login", "captcha", "session expired")):
        return "AUTH_REQUIRED"
    if any(k in msg for k in ("schema", "validation", "malformed json", "invalid format")):
        return "VALIDATION_ERROR"
    if any(k in msg for k in ("policy", "permission", "blocked", "traversal", "approval required")):
        return "POLICY_VIOLATION"
    if any(k in msg for k in ("500", "502", "503", "connection reset", "temporarily unavailable", "network")):
        return "TRANSIENT"
    return "PERMANENT"


def compute_backoff_seconds(
    retry_count: int,
    *,
    base_seconds: float = 2.0,
    max_seconds: float = 120.0,
    jitter_ratio: float = 0.2,
    rng: random.Random | None = None,
) -> float:
    """Compute bounded exponential backoff with jitter."""
    if base_seconds <= 0:
        return 0.0
    exp = min(max_seconds, base_seconds * (2 ** max(0, retry_count - 1)))
    rand = rng or random
    jitter = exp * jitter_ratio * rand.uniform(0.0, 1.0)
    return round(min(max_seconds, exp + jitter), 3)


def _circuits_path(root: Path) -> Path:
    return root / "system" / "circuit-breakers.json"


def check_circuit(
    service_key: str,
    *,
    cooldown_seconds: int = 60,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Return current circuit breaker state (CLOSED, OPEN, HALF_OPEN) for a service."""
    root = resolve_workspace(workspace_root)
    c_path = _circuits_path(root)
    with file_lock(c_path):
        circuits = read_json(c_path, default={})
        entry = circuits.get(service_key)
        if not entry:
            return {"service_key": service_key, "state": "CLOSED", "consecutive_failures": 0}

        if entry.get("state") == "OPEN" and entry.get("opened_at"):
            opened_dt = datetime.fromisoformat(entry["opened_at"])
            if datetime.now(timezone.utc) >= opened_dt + timedelta(seconds=cooldown_seconds):
                entry["state"] = "HALF_OPEN"
                circuits[service_key] = entry
                write_json_atomic(c_path, circuits)
        return {"service_key": service_key, **entry}


def record_circuit_outcome(
    service_key: str,
    *,
    success: bool,
    failure_threshold: int = 3,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Update circuit breaker state after a service call succeeds or fails."""
    root = resolve_workspace(workspace_root)
    c_path = _circuits_path(root)
    with file_lock(c_path):
        circuits = read_json(c_path, default={})
        entry = circuits.get(service_key, {"state": "CLOSED", "consecutive_failures": 0, "opened_at": None})
        if success:
            entry = {"state": "CLOSED", "consecutive_failures": 0, "opened_at": None, "updated_at": utc_now_iso()}
        else:
            failures = entry.get("consecutive_failures", 0) + 1
            state = "OPEN" if failures >= failure_threshold else entry.get("state", "CLOSED")
            entry = {
                "state": state,
                "consecutive_failures": failures,
                "opened_at": utc_now_iso() if state == "OPEN" else entry.get("opened_at"),
                "updated_at": utc_now_iso(),
            }
        circuits[service_key] = entry
        write_json_atomic(c_path, circuits)
        return {"service_key": service_key, **entry}


def _tasks_path(root: Path, campaign_id: str) -> Path:
    return resolve_campaign_dir(root, campaign_id) / "tasks.json"


def _dlq_path(root: Path, campaign_id: str) -> Path:
    return root / "system" / "dead-letters" / f"{campaign_id}.jsonl"


def _load_plan(root: Path, campaign_id: str) -> dict[str, Any]:
    path = _tasks_path(root, campaign_id)
    plan = read_json(path)
    if not plan:
        return {"campaign_id": campaign_id, "updated_at": utc_now_iso(), "tasks": []}
    return plan


def _save_plan(root: Path, campaign_id: str, plan: dict[str, Any]) -> None:
    plan["updated_at"] = utc_now_iso()
    task_schema = read_json(SCHEMAS_DIR / "task.schema.json")
    for task in plan["tasks"]:
        errs = validate_against_schema(task, task_schema)
        if errs:
            raise ValueError(f"Task {task.get('task_id')} schema error: {'; '.join(errs)}")
    write_json_atomic(_tasks_path(root, campaign_id), plan)


def _log_event(root: Path, event: dict[str, Any]) -> None:
    sanitized = {
        k: redact_secrets(v) if isinstance(v, str) else v
        for k, v in event.items()
    }
    append_jsonl(root / "system" / "logs" / "execution.jsonl", {"timestamp": utc_now_iso(), **sanitized})


def add_task(
    campaign_id: str,
    task_id: str,
    assigned_agent: str,
    objective: str,
    expected_output: str,
    *,
    dependencies: list[str] | None = None,
    input_references: list[str] | None = None,
    phase: str = "general",
    service_key: str = "default",
    idempotency_key: str | None = None,
    max_retries: int | None = None,
    base_backoff_seconds: float = 2.0,
    timeout_seconds: int | None = None,
    max_tasks_in_campaign: int = 100,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Add a task to a campaign plan with duplicate prevention, contract defaults, and max task cap."""
    root = resolve_workspace(workspace_root)
    camp_file = resolve_campaign_dir(root, campaign_id) / "campaign.json"
    if not camp_file.exists():
        raise FileNotFoundError(f"Campaign '{campaign_id}' does not exist.")

    contract = get_agent_contract(assigned_agent)
    eff_retries = contract.max_retries if max_retries is None else max_retries
    eff_timeout = contract.timeout_seconds if timeout_seconds is None else timeout_seconds
    t_path = _tasks_path(root, campaign_id)

    with file_lock(t_path):
        plan = _load_plan(root, campaign_id)
        key = idempotency_key or f"{campaign_id}:{task_id}"
        for existing in plan["tasks"]:
            if existing["task_id"] == task_id or existing.get("idempotency_key") == key:
                return existing

        if len(plan["tasks"]) >= max_tasks_in_campaign:
            raise RuntimeError(f"Campaign '{campaign_id}' reached max_tasks_in_campaign={max_tasks_in_campaign}.")

        now = utc_now_iso()
        task: dict[str, Any] = {
            "task_id": task_id,
            "campaign_id": campaign_id,
            "phase": phase,
            "assigned_agent": assigned_agent,
            "model_tier": contract.model_tier,
            "service_key": service_key,
            "objective": objective,
            "dependencies": dependencies or [],
            "input_references": input_references or [],
            "expected_output": expected_output,
            "outputs": [],
            "status": "PENDING",
            "idempotency_key": key,
            "retry_count": 0,
            "max_retries": eff_retries,
            "base_backoff_seconds": base_backoff_seconds,
            "next_retry_at": None,
            "error_class": None,
            "timeout_seconds": eff_timeout,
            "checkpoint": None,
            "completion_evidence": None,
            "error_details": None,
            "usage_metrics": {
                "execution_seconds": 0.0,
                "browser_operations": 0,
                "generation_attempts": 0,
                "failed_generations": 0,
                "api_calls": 0,
                "external_service_calls": 0,
                "estimated_cost_usd": 0.0,
            },
            "created_at": now,
            "updated_at": now,
            "completed_at": None,
        }
        plan["tasks"].append(task)
        _save_plan(root, campaign_id, plan)
    _log_event(root, {"event": "task_created", "campaign_id": campaign_id, "task_id": task_id, "agent": assigned_agent, "model_tier": contract.model_tier})
    return task


def _find_task(plan: dict[str, Any], task_id: str) -> dict[str, Any]:
    for task in plan["tasks"]:
        if task["task_id"] == task_id:
            return task
    raise KeyError(f"Task '{task_id}' not found in campaign '{plan['campaign_id']}'")


def next_ready_tasks(
    campaign_id: str,
    *,
    max_concurrency: int = 4,
    ignore_backoff: bool = False,
    workspace_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return runnable PENDING tasks respecting dependencies, backoff windows, and open circuits."""
    root = resolve_workspace(workspace_root)
    plan = _load_plan(root, campaign_id)
    status_by_id = {t["task_id"]: t["status"] for t in plan["tasks"]}
    currently_running = sum(1 for t in plan["tasks"] if t["status"] == "RUNNING")
    available_slots = max(0, max_concurrency - currently_running)
    if available_slots == 0:
        return []

    now_dt = datetime.now(timezone.utc)
    ready: list[dict[str, Any]] = []
    for task in plan["tasks"]:
        if task["status"] != "PENDING":
            continue
        if not all(status_by_id.get(dep) == "COMPLETED" for dep in task.get("dependencies", [])):
            continue
        if not ignore_backoff and task.get("next_retry_at"):
            if now_dt < datetime.fromisoformat(task["next_retry_at"]):
                continue
        svc = task.get("service_key", "default")
        if svc != "default" and check_circuit(svc, workspace_root=root)["state"] == "OPEN":
            continue
        ready.append(task)
        if len(ready) >= available_slots:
            break
    return ready


def start_task(campaign_id: str, task_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Transition a PENDING task to RUNNING after verifying dependencies and circuit breaker."""
    root = resolve_workspace(workspace_root)
    t_path = _tasks_path(root, campaign_id)
    with file_lock(t_path):
        plan = _load_plan(root, campaign_id)
        task = _find_task(plan, task_id)
        if task["status"] == "COMPLETED":
            return task
        if task["status"] not in {"PENDING", "REQUIRES_REVIEW"}:
            raise ValueError(f"Cannot start task '{task_id}' in status '{task['status']}'")

        status_by_id = {t["task_id"]: t["status"] for t in plan["tasks"]}
        unmet = [d for d in task.get("dependencies", []) if status_by_id.get(d) != "COMPLETED"]
        if unmet:
            raise ValueError(f"Task '{task_id}' blocked by incomplete dependencies: {unmet}")

        svc = task.get("service_key", "default")
        if svc != "default" and check_circuit(svc, workspace_root=root)["state"] == "OPEN":
            raise RuntimeError(f"Circuit breaker OPEN for service '{svc}'; deferring task '{task_id}'.")

        task["status"] = "RUNNING"
        now = utc_now_iso()
        if not task.get("started_at"):
            task["started_at"] = now
        task["updated_at"] = now
        _save_plan(root, campaign_id, plan)
    _log_event(root, {"event": "task_started", "campaign_id": campaign_id, "task_id": task_id})
    return task


def complete_task(
    campaign_id: str,
    task_id: str,
    evidence: str | dict[str, Any],
    *,
    outputs: list[str] | None = None,
    usage: dict[str, Any] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Mark a task COMPLETED with completion evidence, cost estimate, reset circuit breaker, and checkpoint."""
    root = resolve_workspace(workspace_root)
    t_path = _tasks_path(root, campaign_id)
    with file_lock(t_path):
        plan = _load_plan(root, campaign_id)
        task = _find_task(plan, task_id)
        if task["status"] == "WAITING_FOR_APPROVAL":
            raise ValueError(f"Task '{task_id}' requires explicit human approval before completion.")

        now = utc_now_iso()
        task["status"] = "COMPLETED"
        task["completion_evidence"] = evidence
        if outputs:
            existing_out = list(task.get("outputs") or [])
            for o in outputs:
                if o not in existing_out:
                    existing_out.append(o)
            task["outputs"] = existing_out
        task["error_details"] = None
        task["error_class"] = None
        task["next_retry_at"] = None
        task["updated_at"] = now
        task["completed_at"] = now
        if usage:
            _merge_usage(task, usage)
        metrics = task.setdefault("usage_metrics", {})
        if not metrics.get("execution_seconds"):
            ref_ts = task.get("started_at") or task.get("updated_at")
            if ref_ts:
                try:
                    elapsed = max(0.0, (datetime.fromisoformat(now) - datetime.fromisoformat(ref_ts)).total_seconds())
                    metrics["execution_seconds"] = round(elapsed, 2)
                except ValueError:
                    pass
        cost_info = estimate_task_cost(task.get("assigned_agent", ""), metrics)
        metrics["estimated_cost_usd"] = cost_info["estimated_cost_usd"]
        task["checkpoint"] = {"stage": task.get("phase", "general"), "completed_at": now}
        _save_plan(root, campaign_id, plan)

    svc = task.get("service_key", "default")
    if svc != "default":
        record_circuit_outcome(svc, success=True, workspace_root=root)

    camp_path = resolve_campaign_dir(root, campaign_id) / "campaign.json"
    with file_lock(camp_path):
        camp = read_json(camp_path)
        if camp:
            camp["checkpoint"] = {
                "last_completed_phase": task.get("phase", "general"),
                "last_task_id": task_id,
                "updated_at": now,
            }
            camp["updated_at"] = now
            write_json_atomic(camp_path, camp)

    _log_event(root, {"event": "task_completed", "campaign_id": campaign_id, "task_id": task_id, "estimated_cost_usd": metrics.get("estimated_cost_usd", 0.0)})
    return task


def fail_task(
    campaign_id: str,
    task_id: str,
    error_message: str,
    *,
    allow_retry: bool = True,
    usage: dict[str, Any] | None = None,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Classify failure, apply exponential backoff or send to Dead-Letter Queue, and update circuit breaker."""
    root = resolve_workspace(workspace_root)
    t_path = _tasks_path(root, campaign_id)
    with file_lock(t_path):
        plan = _load_plan(root, campaign_id)
        task = _find_task(plan, task_id)
        safe_err = redact_secrets(error_message)
        err_class = classify_error(safe_err)

        task["retry_count"] = task.get("retry_count", 0) + 1
        task["error_details"] = safe_err
        task["error_class"] = err_class
        task["updated_at"] = utc_now_iso()
        if usage:
            _merge_usage(task, usage)

        svc = task.get("service_key", "default")
        if svc != "default" and err_class in {"RATE_LIMIT", "TIMEOUT", "TRANSIENT"}:
            record_circuit_outcome(svc, success=False, workspace_root=root)

        can_retry = (
            allow_retry
            and err_class not in NON_RETRYABLE_CLASSES
            and task["retry_count"] <= task.get("max_retries", 2)
        )

        if can_retry:
            delay = compute_backoff_seconds(
                task["retry_count"],
                base_seconds=float(task.get("base_backoff_seconds", 2.0)),
            )
            task["status"] = "PENDING"
            task["next_retry_at"] = (datetime.now(timezone.utc) + timedelta(seconds=delay)).replace(microsecond=0).isoformat()
            outcome = "task_scheduled_retry"
        else:
            task["status"] = "FAILED"
            task["next_retry_at"] = None
            outcome = "task_dead_lettered"
            append_jsonl(
                _dlq_path(root, campaign_id),
                {
                    "dead_lettered_at": utc_now_iso(),
                    "campaign_id": campaign_id,
                    "task_id": task_id,
                    "assigned_agent": task["assigned_agent"],
                    "service_key": svc,
                    "error_class": err_class,
                    "retry_count": task["retry_count"],
                    "error_details": safe_err,
                },
            )

        _save_plan(root, campaign_id, plan)
    _log_event(
        root,
        {
            "event": outcome,
            "campaign_id": campaign_id,
            "task_id": task_id,
            "error_class": err_class,
            "retry_count": task["retry_count"],
            "next_retry_at": task.get("next_retry_at"),
            "error": safe_err,
        },
    )
    return task


def list_dead_letters(campaign_id: str, workspace_root: str | Path | None = None) -> list[dict[str, Any]]:
    """Return all dead-lettered task failure records for a campaign."""
    root = resolve_workspace(workspace_root)
    path = _dlq_path(root, campaign_id)
    if not path.exists():
        return []
    records = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def replay_dead_letter(campaign_id: str, task_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Reset a FAILED dead-lettered task back to PENDING for operator-triggered replay."""
    root = resolve_workspace(workspace_root)
    t_path = _tasks_path(root, campaign_id)
    with file_lock(t_path):
        plan = _load_plan(root, campaign_id)
        task = _find_task(plan, task_id)
        if task["status"] != "FAILED":
            raise ValueError(f"Task '{task_id}' is not FAILED (status={task['status']}).")
        task["status"] = "PENDING"
        task["retry_count"] = 0
        task["next_retry_at"] = None
        task["error_details"] = None
        task["error_class"] = None
        task["updated_at"] = utc_now_iso()
        _save_plan(root, campaign_id, plan)
    _log_event(root, {"event": "dead_letter_replayed", "campaign_id": campaign_id, "task_id": task_id})
    return task


def request_approval(
    campaign_id: str,
    task_id: str,
    gate_stage: str,
    summary: str,
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Pause a task in WAITING_FOR_APPROVAL until a human approves or rejects."""
    root = resolve_workspace(workspace_root)
    t_path = _tasks_path(root, campaign_id)
    now = utc_now_iso()
    with file_lock(t_path):
        plan = _load_plan(root, campaign_id)
        task = _find_task(plan, task_id)
        task["status"] = "WAITING_FOR_APPROVAL"
        task["completion_evidence"] = {"approval_gate": gate_stage, "summary": redact_secrets(summary)}
        task["updated_at"] = now
        _save_plan(root, campaign_id, plan)

    camp_path = resolve_campaign_dir(root, campaign_id) / "campaign.json"
    with file_lock(camp_path):
        camp = read_json(camp_path)
        if camp:
            camp["status"] = "WAITING_FOR_APPROVAL"
            camp.setdefault("approvals", []).append(
                {
                    "gate_id": f"{task_id}:{len(camp.get('approvals', [])) + 1}",
                    "stage": gate_stage,
                    "status": "PENDING",
                    "requested_at": now,
                    "notes": redact_secrets(summary),
                }
            )
            camp["updated_at"] = now
            write_json_atomic(camp_path, camp)

    _log_event(root, {"event": "approval_requested", "campaign_id": campaign_id, "task_id": task_id, "stage": gate_stage})
    return task


def resolve_approval(
    campaign_id: str,
    task_id: str,
    decision: str,
    notes: str = "",
    *,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Approve or reject a WAITING_FOR_APPROVAL task."""
    if decision not in {"APPROVED", "REJECTED", "MODIFIED"}:
        raise ValueError("Decision must be APPROVED, REJECTED, or MODIFIED")
    root = resolve_workspace(workspace_root)
    t_path = _tasks_path(root, campaign_id)
    now = utc_now_iso()
    with file_lock(t_path):
        plan = _load_plan(root, campaign_id)
        task = _find_task(plan, task_id)
        if task["status"] != "WAITING_FOR_APPROVAL":
            raise ValueError(f"Task '{task_id}' is not WAITING_FOR_APPROVAL (status={task['status']})")

        if decision == "APPROVED":
            task["status"] = "COMPLETED"
            task["completed_at"] = now
        else:
            task["status"] = "REQUIRES_REVIEW"
        task["updated_at"] = now
        if isinstance(task.get("completion_evidence"), dict):
            task["completion_evidence"]["decision"] = decision
            task["completion_evidence"]["decision_notes"] = redact_secrets(notes)
        _save_plan(root, campaign_id, plan)

    camp_path = resolve_campaign_dir(root, campaign_id) / "campaign.json"
    with file_lock(camp_path):
        camp = read_json(camp_path)
        if camp:
            for gate in reversed(camp.get("approvals", [])):
                if gate.get("status") == "PENDING":
                    gate["status"] = decision
                    gate["resolved_at"] = now
                    if notes:
                        gate["notes"] = redact_secrets(notes)
                    break
            if decision == "APPROVED":
                camp["status"] = "PRODUCING"
            camp["updated_at"] = now
            write_json_atomic(camp_path, camp)

    _log_event(root, {"event": "approval_resolved", "campaign_id": campaign_id, "task_id": task_id, "decision": decision})
    return task


def transition_campaign_stage(
    campaign_id: str,
    stage: str,
    *,
    notes: str = "",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Record explicit lifecycle stage transition on a campaign (BRIEF -> ... -> LEARNING)."""
    norm_stage = stage.strip().upper()
    if norm_stage not in LIFECYCLE_STAGES:
        raise ValueError(f"Invalid lifecycle stage {stage!r}; choose from {LIFECYCLE_STAGES}")
    root = resolve_workspace(workspace_root)
    camp_path = resolve_campaign_dir(root, campaign_id) / "campaign.json"
    with file_lock(camp_path):
        camp = read_json(camp_path)
        if not camp:
            raise FileNotFoundError(f"Campaign '{campaign_id}' not found.")
        now = utc_now_iso()
        camp["lifecycle_stage"] = norm_stage
        camp.setdefault("lifecycle_history", []).append({
            "stage": norm_stage,
            "entered_at": now,
            "notes": redact_secrets(notes),
        })
        camp.setdefault("checkpoint", {})["last_completed_phase"] = norm_stage
        camp["checkpoint"]["updated_at"] = now
        camp["updated_at"] = now
        write_json_atomic(camp_path, camp)
    _log_event(root, {"event": "campaign_stage_transition", "campaign_id": campaign_id, "stage": norm_stage})
    return camp


def reclaim_timed_out_tasks(
    campaign_id: str,
    *,
    workspace_root: str | Path | None = None,
) -> list[str]:
    """Detect RUNNING tasks that exceeded timeout_seconds and transition them via fail_task."""
    root = resolve_workspace(workspace_root)
    plan = _load_plan(root, campaign_id)
    now_dt = datetime.now(timezone.utc)
    timed_out: list[str] = []
    for t in plan["tasks"]:
        if t.get("status") != "RUNNING":
            continue
        started = t.get("started_at") or t.get("updated_at")
        timeout_sec = int(t.get("timeout_seconds") or 300)
        if started:
            try:
                if (now_dt - datetime.fromisoformat(started)).total_seconds() > timeout_sec:
                    timed_out.append(t["task_id"])
            except ValueError:
                continue
    for tid in timed_out:
        fail_task(campaign_id, tid, "Task execution timeout exceeded", workspace_root=root)
    return timed_out


def resume_campaign(campaign_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Recover an interrupted campaign: keep COMPLETED tasks, reset stale RUNNING to PENDING."""
    root = resolve_workspace(workspace_root)
    t_path = _tasks_path(root, campaign_id)
    reset_ids: list[str] = []
    preserved_ids: list[str] = []
    waiting_ids: list[str] = []
    failed_ids: list[str] = []

    with file_lock(t_path):
        plan = _load_plan(root, campaign_id)
        now = utc_now_iso()
        for task in plan["tasks"]:
            if task["status"] == "RUNNING":
                task["status"] = "PENDING"
                task["next_retry_at"] = None
                task["updated_at"] = now
                reset_ids.append(task["task_id"])
            elif task["status"] == "COMPLETED":
                preserved_ids.append(task["task_id"])
            elif task["status"] == "WAITING_FOR_APPROVAL":
                waiting_ids.append(task["task_id"])
            elif task["status"] == "FAILED":
                failed_ids.append(task["task_id"])

        _save_plan(root, campaign_id, plan)
    camp_path = resolve_campaign_dir(root, campaign_id) / "campaign.json"
    camp = read_json(camp_path) or {}
    _log_event(
        root,
        {
            "event": "campaign_resumed",
            "campaign_id": campaign_id,
            "preserved_completed": preserved_ids,
            "reset_from_running": reset_ids,
        },
    )
    return {
        "campaign_id": campaign_id,
        "lifecycle_stage": camp.get("lifecycle_stage", "BRIEF"),
        "checkpoint": camp.get("checkpoint"),
        "preserved_completed_tasks": preserved_ids,
        "reset_interrupted_tasks": reset_ids,
        "waiting_for_approval": waiting_ids,
        "failed_tasks": failed_ids,
        "dead_letters_count": len(list_dead_letters(campaign_id, workspace_root=root)),
        "next_ready_tasks": [t["task_id"] for t in next_ready_tasks(campaign_id, ignore_backoff=True, workspace_root=root)],
    }


def _merge_usage(task: dict[str, Any], delta: dict[str, Any]) -> None:
    metrics = task.setdefault(
        "usage_metrics",
        {
            "execution_seconds": 0.0,
            "browser_operations": 0,
            "generation_attempts": 0,
            "failed_generations": 0,
            "api_calls": 0,
            "external_service_calls": 0,
        },
    )
    for key, val in delta.items():
        if key in metrics and isinstance(val, (int, float)):
            metrics[key] = metrics[key] + val


def cost_report(campaign_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Aggregate usage and cost telemetry across all tasks in a campaign."""
    root = resolve_workspace(workspace_root)
    plan = _load_plan(root, campaign_id)
    totals = {
        "execution_seconds": 0.0,
        "browser_operations": 0,
        "generation_attempts": 0,
        "failed_generations": 0,
        "api_calls": 0,
        "external_service_calls": 0,
        "estimated_cost_usd": 0.0,
    }
    status_counts: dict[str, int] = {s: 0 for s in sorted(VALID_STATUSES)}
    for task in plan["tasks"]:
        status_counts[task["status"]] = status_counts.get(task["status"], 0) + 1
        for k, v in (task.get("usage_metrics") or {}).items():
            if k in totals and isinstance(v, (int, float)):
                totals[k] += v
    totals["estimated_cost_usd"] = round(float(totals["estimated_cost_usd"]), 4)
    return {"campaign_id": campaign_id, "task_counts": status_counts, "usage_totals": totals}


def bootstrap_campaign_dag(
    campaign_id: str,
    *,
    workflow: str = "campaign",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Populate a standard dependency-wired multi-channel task DAG for any workflow idempotently."""
    specs = [
        ("01-brand-intel", "market-research-strategist", "intelligence", [], "intelligence/markets/market-brief.md", "Analyze target market positioning, ICP, and messaging pillars"),
        ("02-competitor-audit", "competitor-intelligence-analyst", "intelligence", ["01-brand-intel"], "intelligence/competitors/", "Benchmark direct competitors with source provenance"),
        ("03-keyword-gaps", "keyword-research-specialist", "seo", ["01-brand-intel"], "keywords/keywords-master.csv", "Map 9-category keyword taxonomy & 30/60/90 SEO priorities"),
        ("04-meta-ads-analysis", "advertising-intelligence-analyst", "intelligence", ["02-competitor-audit"], "meta-ads-library/ad-intelligence-db.json", "Analyze Meta Ads Library creative hooks, formats, and CTAs"),
        ("05-quora-drafts", "customer-intent-researcher", "community", ["01-brand-intel", "03-keyword-gaps"], "quora-marketing/answer-drafts/", "Draft non-pushy Quora community answers (approval-gated)"),
        ("06-blog-article", "seo-content-strategist", "seo", ["03-keyword-gaps", "05-quora-drafts"], "blogs/generated/", "Produce humanized editorial blog paired as .md and .txt"),
        ("07-creative-and-video", "creative-director", "creative", ["02-competitor-audit", "04-meta-ads-analysis"], "image-campaign/", "Build themed storyboard, MotionKit/HyperFrames & Flow 30s video ads with frame-synced SFX"),
        ("08-qa-and-final-approval", "quality-assurance-director", "quality", ["06-blog-article", "07-creative-and-video"], "quality-reports/", "Independent QA + Edit-Kit format/loudness/SFX-sync check & human approval gate"),
    ]
    wf_norm = workflow.strip().lower().lstrip("/")
    if wf_norm in {"campaign-studio", "studio"}:
        specs = [
            specs[0],
            specs[1],
            specs[2],
            specs[3],
            ("05-theme-and-storyboard", "brand-identity-specialist", "creative", ["01-brand-intel", "04-meta-ads-analysis"], "strategy/storyboard.html", "Extract brand-theme.json, themed storyboard.html, cues.json & Motion Doctrine ledger.json"),
            ("06-motionkit-and-flow", "creative-director", "creative", ["05-theme-and-storyboard"], "generated-assets/", "Scaffold MotionKit/CreatorFX video project, Google Flow 30s clips & Real-Asset edit"),
            ("07-sound-and-finalize", "production-continuity-specialist", "creative", ["06-motionkit-and-flow"], "final/", "Synthesize frame-synced SFX (-17 dBFS), ducked music bed & -14 LUFS Premiere-safe MP4"),
            ("08-qa-and-final-approval", "quality-assurance-director", "quality", ["07-sound-and-finalize"], "quality-reports/", "Run Edit-Kit technical QA (format, loudness, SFX sync, safe zones) & human approval gate"),
        ]
    elif wf_norm in {"character-video", "mandatory-6-phase"}:
        specs = [
            ("01-character-creation", "brand-identity-specialist", "creative", [], "references/character-identity-bible.json", "Phase 1: Create canonical visual views (6 views), Character Identity Bible & approved voice registry"),
            ("02-story-development", "creative-director", "strategy", ["01-character-creation"], "strategy/storyline.json", "Phase 2: Develop approved character-compatible storyline, arc, dialogue & continuity requirements"),
            ("03-scene-planning", "creative-director", "creative", ["02-story-development"], "strategy/scene-graph.json", "Phase 3: Convert storyline into inherited scene graph with starting/ending continuity states"),
            ("04-video-generation", "production-continuity-specialist", "creative", ["03-scene-planning"], "generated-assets/", "Phase 4: Generate scenes with canonical character references, voice IDs & continuity context"),
            ("05-av-sync", "production-continuity-specialist", "creative", ["04-video-generation"], "quality-reports/", "Phase 5: Validate script dialogue match, voice consistency, lip-sync & cross-scene LUFS continuity"),
            ("06-campaign-qc", "quality-assurance-director", "quality", ["05-av-sync"], "quality-reports/", "Phase 6: Validate campaign-wide identity, wardrobe, dialogue & AV sync; bounded targeted regeneration"),
        ]
    elif wf_norm == "blog":
        specs = [s for s in specs if s[0] in {"01-brand-intel", "03-keyword-gaps", "05-quora-drafts", "06-blog-article", "08-qa-and-final-approval"}]
    elif wf_norm in {"keyword", "keywords", "seo", "seo-research"}:
        specs = [
            specs[0],
            specs[1],
            specs[2],
            ("04-seo-roadmap", "seo-content-strategist", "seo", ["02-competitor-audit", "03-keyword-gaps"], "intelligence/seo-reports/seo-30-60-90-roadmap.md", "Compile prioritized 30/60/90-day SEO roadmap"),
        ]
    elif wf_norm in {"quora-answer", "quora-answers", "quora", "quora-marketing"}:
        specs = [
            specs[0],
            ("02-quora-discovery", "customer-intent-researcher", "community", ["01-brand-intel"], "quora-marketing/discovered-questions/", "Discover high-intent Quora/Reddit threads with gap analysis"),
            ("03-quora-drafts", "customer-intent-researcher", "community", ["02-quora-discovery"], "quora-marketing/answer-drafts/", "Draft original value-first answers (approval-gated)"),
            ("04-quora-qa", "quality-assurance-director", "quality", ["03-quora-drafts"], "quality-reports/", "Independent QA & human approval before publishing"),
        ]
    elif wf_norm in {"real-video-edit", "video-editing", "video-edit"}:
        specs = [
            specs[0],
            ("02-video-assets", "video-editor", "creative", ["01-brand-intel"], "video-editing/projects/", "Inventory stock clips, real assets, motion icons, and audio stems"),
            ("03-video-edit-plan", "video-editor", "creative", ["02-video-assets"], "video-editing/projects/", "Compile safe-zone captions, audio ducking, and FFmpeg render script"),
            ("04-video-qa", "quality-assurance-director", "quality", ["03-video-edit-plan"], "quality-reports/", "Independent QA on pacing, safe zones, audio loudness, and approval gate"),
        ]
    elif wf_norm in {"competitor-analysis", "meta-ads-research"}:
        specs = [specs[0], specs[1], specs[3]]

    created = []
    for tid, agent, phase, deps, exp, obj in specs:
        t = add_task(
            campaign_id,
            tid,
            agent,
            obj,
            exp,
            dependencies=deps,
            phase=phase,
            workspace_root=workspace_root,
        )
        created.append(t["task_id"])
    return {"campaign_id": campaign_id, "workflow": workflow, "tasks_bootstrapped": created}


def preflight_campaign(
    campaign_id: str,
    *,
    auto_reclaim: bool = True,
    max_concurrency: int = 4,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Run campaign pre-flight diagnostics: reclaim timed-out tasks, inspect blockers, circuits, DLQs & character gates."""
    root = resolve_workspace(workspace_root)
    camp_dir = resolve_campaign_dir(root, campaign_id)
    camp = read_json(camp_dir / "campaign.json") or {}
    reclaimed = reclaim_timed_out_tasks(campaign_id, workspace_root=root) if auto_reclaim else []
    plan = _load_plan(root, campaign_id)
    ready = next_ready_tasks(campaign_id, max_concurrency=max_concurrency, workspace_root=root)
    dlqs = list_dead_letters(campaign_id, workspace_root=root)
    costs = cost_report(campaign_id, workspace_root=root)

    open_circuits = []
    for svc in sorted({t.get("service_key", "default") for t in plan["tasks"] if t.get("service_key", "default") != "default"}):
        cstate = check_circuit(svc, workspace_root=root)
        if cstate.get("state") != "CLOSED":
            open_circuits.append(cstate)

    waiting_tasks = [t["task_id"] for t in plan["tasks"] if t.get("status") == "WAITING_FOR_APPROVAL"]
    failed_tasks = [t["task_id"] for t in plan["tasks"] if t.get("status") == "FAILED"]
    running_tasks = [t["task_id"] for t in plan["tasks"] if t.get("status") == "RUNNING"]

    char_pipeline: dict[str, Any] | None = None
    if (camp_dir / "references" / "character-identity-bible.json").exists() and camp.get("brand_id"):
        try:
            from character_identity import get_character_pipeline_status
            char_pipeline = get_character_pipeline_status(camp["brand_id"], campaign_id, workspace_root=root)
        except Exception:
            char_pipeline = None

    actions: list[str] = []
    if reclaimed:
        actions.append(f"Reclaimed timed-out RUNNING tasks: {reclaimed}")
    if waiting_tasks:
        actions.append(f"Resolve approval gate(s): {waiting_tasks}")
    if failed_tasks:
        actions.append(f"Inspect & replay failed/DLQ tasks: {failed_tasks}")
    if open_circuits:
        actions.append(f"Wait for circuit cooldown: {[c['service_key'] for c in open_circuits]}")
    if char_pipeline and char_pipeline.get("next_allowed_action"):
        actions.append(f"Character pipeline: {char_pipeline['next_allowed_action']}")
    if ready:
        actions.append(f"Start next runnable DAG task(s): {[t['task_id'] for t in ready]}")

    return {
        "campaign_id": campaign_id,
        "brand_id": camp.get("brand_id"),
        "checked_at": utc_now_iso(),
        "timed_out_reclaimed": reclaimed,
        "running_tasks": running_tasks,
        "waiting_for_approval": waiting_tasks,
        "failed_tasks": failed_tasks,
        "dead_letters_count": len(dlqs),
        "open_circuits": open_circuits,
        "ready_task_ids": [t["task_id"] for t in ready],
        "task_counts": costs["task_counts"],
        "estimated_cost_usd": costs["usage_totals"]["estimated_cost_usd"],
        "character_pipeline": char_pipeline,
        "actionable_next_steps": actions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Campaign task orchestration & reliability CLI.")
    parser.add_argument("--workspace", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add-task")
    p_add.add_argument("--campaign-id", required=True)
    p_add.add_argument("--task-id", required=True)
    p_add.add_argument("--agent", required=True)
    p_add.add_argument("--objective", required=True)
    p_add.add_argument("--expected-output", required=True)
    p_add.add_argument("--deps", nargs="*", default=[])
    p_add.add_argument("--phase", default="general")
    p_add.add_argument("--service-key", default="default")

    p_next = sub.add_parser("next-ready")
    p_next.add_argument("--campaign-id", required=True)
    p_next.add_argument("--max-concurrency", type=int, default=4)
    p_next.add_argument("--ignore-backoff", action="store_true")

    p_start = sub.add_parser("start-task")
    p_start.add_argument("--campaign-id", required=True)
    p_start.add_argument("--task-id", required=True)

    p_done = sub.add_parser("complete-task")
    p_done.add_argument("--campaign-id", required=True)
    p_done.add_argument("--task-id", required=True)
    p_done.add_argument("--evidence", required=True)

    p_fail = sub.add_parser("fail-task")
    p_fail.add_argument("--campaign-id", required=True)
    p_fail.add_argument("--task-id", required=True)
    p_fail.add_argument("--error", required=True)
    p_fail.add_argument("--no-retry", action="store_true")

    p_dlq = sub.add_parser("list-dlq")
    p_dlq.add_argument("--campaign-id", required=True)

    p_rep = sub.add_parser("replay-dlq")
    p_rep.add_argument("--campaign-id", required=True)
    p_rep.add_argument("--task-id", required=True)

    p_req = sub.add_parser("request-approval")
    p_req.add_argument("--campaign-id", required=True)
    p_req.add_argument("--task-id", required=True)
    p_req.add_argument("--stage", required=True)
    p_req.add_argument("--summary", required=True)

    p_app = sub.add_parser("resolve-approval")
    p_app.add_argument("--campaign-id", required=True)
    p_app.add_argument("--task-id", required=True)
    p_app.add_argument("--decision", required=True, choices=["APPROVED", "REJECTED", "MODIFIED"])
    p_app.add_argument("--notes", default="")

    p_res = sub.add_parser("resume-campaign")
    p_res.add_argument("--campaign-id", required=True)

    p_cost = sub.add_parser("cost-report")
    p_cost.add_argument("--campaign-id", required=True)

    p_dag = sub.add_parser("init-dag", help="Bootstrap a standard multi-channel dependency DAG for a campaign")
    p_dag.add_argument("--campaign-id", required=True)
    p_dag.add_argument("--workflow", default="campaign")

    p_pre = sub.add_parser("preflight", help="Run campaign DAG + character gate preflight diagnostics")
    p_pre.add_argument("--campaign-id", required=True)

    args = parser.parse_args(argv)
    if args.cmd == "add-task":
        out = add_task(
            args.campaign_id,
            args.task_id,
            args.agent,
            args.objective,
            args.expected_output,
            dependencies=args.deps,
            phase=args.phase,
            service_key=args.service_key,
            workspace_root=args.workspace,
        )
    elif args.cmd == "next-ready":
        out = next_ready_tasks(
            args.campaign_id,
            max_concurrency=args.max_concurrency,
            ignore_backoff=args.ignore_backoff,
            workspace_root=args.workspace,
        )
    elif args.cmd == "start-task":
        out = start_task(args.campaign_id, args.task_id, workspace_root=args.workspace)
    elif args.cmd == "complete-task":
        out = complete_task(args.campaign_id, args.task_id, args.evidence, workspace_root=args.workspace)
    elif args.cmd == "fail-task":
        out = fail_task(args.campaign_id, args.task_id, args.error, allow_retry=not args.no_retry, workspace_root=args.workspace)
    elif args.cmd == "list-dlq":
        out = list_dead_letters(args.campaign_id, workspace_root=args.workspace)
    elif args.cmd == "replay-dlq":
        out = replay_dead_letter(args.campaign_id, args.task_id, workspace_root=args.workspace)
    elif args.cmd == "request-approval":
        out = request_approval(args.campaign_id, args.task_id, args.stage, args.summary, workspace_root=args.workspace)
    elif args.cmd == "resolve-approval":
        out = resolve_approval(args.campaign_id, args.task_id, args.decision, args.notes, workspace_root=args.workspace)
    elif args.cmd == "resume-campaign":
        out = resume_campaign(args.campaign_id, workspace_root=args.workspace)
    elif args.cmd == "cost-report":
        out = cost_report(args.campaign_id, workspace_root=args.workspace)
    elif args.cmd == "init-dag":
        out = bootstrap_campaign_dag(args.campaign_id, workflow=args.workflow, workspace_root=args.workspace)
    elif args.cmd == "preflight":
        out = preflight_campaign(args.campaign_id, workspace_root=args.workspace)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
