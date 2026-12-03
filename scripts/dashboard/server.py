"""Minimalistic animated localhost status dashboard for Autonomous AI Marketing Agency."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import mimetypes
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import read_json, resolve_brand_dir, resolve_workspace, slugify, utc_now_iso


def _load_mod(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


# Avg seconds per pending task by phase for concise ETA estimation
EST_SECONDS_BY_PHASE = {
    "intelligence": 45,
    "seo": 35,
    "community": 30,
    "creative": 60,
    "quality": 20,
    "approval": 0,
    "general": 30,
}

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".m4a", ".aac"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".ps1", ".py", ".srt", ".ass", ".yaml", ".yml", ".html"}


def resolve_dashboard_workspace(explicit: str | Path | None = None) -> Path:
    """Resolve explicit workspace or auto-detect Desktop marketing-workspace."""
    if explicit:
        return resolve_workspace(explicit)
    default_ws = resolve_workspace(None)
    desktop_ws = Path.home().resolve() / "Desktop" / "marketing-workspace"
    try:
        if not default_ws.exists() and desktop_ws.exists():
            return desktop_ws
    except OSError:
        pass
    return default_ws


def _file_kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in TEXT_EXTS:
        return "text"
    return "other"


def _local_url(path: Path) -> str:
    return f"/local-file?path={quote(str(path.resolve()), safe='')}"


def _iso_from_mtime(mtime: float) -> str:
    return datetime.fromtimestamp(mtime, tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_resolve_local_file(root: Path, raw_path: str) -> Path | None:
    """Resolve an arbitrary local or relative path strictly within workspace_root."""
    if not raw_path:
        return None
    root_resolved = root.resolve()
    cand = Path(raw_path)
    if not cand.is_absolute():
        cand = root_resolved / cand
    try:
        resolved = cand.resolve()
    except OSError:
        return None
    if not resolved.is_relative_to(root_resolved):
        return None
    return resolved


def _resolve_task_output(root: Path, brand_dir: Path, chosen_id: str, expected: str) -> dict[str, Any]:
    """Resolve a task's expected_output string into an actual local path when present."""
    if not expected:
        return {"output_local_path": None, "output_exists": False, "output_is_dir": False, "output_viewer_url": None}

    raw = expected.strip().replace("\\", "/")
    has_glob = "*" in raw
    trimmed = raw.split("*")[0].rstrip("/") if has_glob else raw.rstrip("/")

    candidates: list[Path] = []
    # 1. Exact relative under brand_dir or workspace_root
    candidates.append(brand_dir / trimmed)
    candidates.append(root / trimmed)
    # 2. Common normalized mappings from older path shapes -> per-brand folders
    normalized = trimmed
    if normalized.startswith("projects/"):
        normalized = normalized[len("projects/"):]
    if normalized.startswith("references/meta-ads-library/"):
        normalized = normalized[len("references/"):]
    if f"/{chosen_id}" in normalized:
        normalized = normalized.replace(f"/{chosen_id}", "")
    candidates.append(brand_dir / normalized)

    for cand in candidates:
        if cand.exists():
            resolved = cand.resolve()
            is_dir = resolved.is_dir()
            return {
                "output_local_path": str(resolved),
                "output_exists": True,
                "output_is_dir": is_dir,
                "output_viewer_url": None if is_dir else _local_url(resolved),
            }

    fallback = (brand_dir / normalized).resolve()
    return {
        "output_local_path": str(fallback),
        "output_exists": False,
        "output_is_dir": fallback.suffix == "",
        "output_viewer_url": None,
    }


def _collect_files(root: Path, paths: list[Path]) -> list[dict[str, Any]]:
    """Collect real files from one or more directories/files sorted newest first."""
    seen: set[Path] = set()
    items: list[dict[str, Any]] = []
    root_resolved = root.resolve()

    def _add(p: Path) -> None:
        try:
            rp = p.resolve()
        except OSError:
            return
        if rp in seen or not rp.is_file():
            return
        seen.add(rp)
        st = rp.stat()
        try:
            rel = str(rp.relative_to(root_resolved))
        except ValueError:
            rel = str(rp)
        items.append({
            "name": rp.name,
            "rel_path": rel,
            "local_path": str(rp),
            "viewer_url": _local_url(rp),
            "kind": _file_kind(rp),
            "size_bytes": st.st_size,
            "modified_at": _iso_from_mtime(st.st_mtime),
            "_mtime": st.st_mtime,
        })

    for target in paths:
        if not target.exists():
            continue
        if target.is_file():
            _add(target)
        elif target.is_dir():
            for dirpath, _, filenames in os.walk(target):
                for fn in filenames:
                    _add(Path(dirpath) / fn)

    items.sort(key=lambda x: (-x["_mtime"], x["name"].lower()))
    for item in items:
        item.pop("_mtime", None)
    return items


def _read_jsonl_tail(path: Path, limit: int = 30) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                rows.append(obj)
        except json.JSONDecodeError:
            continue
    return rows[-limit:]


def workspace_signature(workspace_root: str | Path | None = None) -> str:
    """Compute a fast deterministic hash of all real files, mtimes, and sizes in the workspace."""
    root = resolve_dashboard_workspace(workspace_root)
    if not root.exists():
        return "missing"
    h = hashlib.sha256()
    entries: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in {".git", "__pycache__"})
        filenames.sort()
        for fn in filenames:
            fp = Path(dirpath) / fn
            try:
                st = fp.stat()
                entries.append(f"{fp}:{st.st_mtime_ns}:{st.st_size}")
            except OSError:
                continue
    h.update("\n".join(entries).encode("utf-8"))
    return h.hexdigest()


def build_dashboard_state(
    workspace_root: str | Path | None = None,
    brand_id: str | None = None,
) -> dict[str, Any]:
    """Aggregate live brand state, tasks, timings, problems, logs, and all local paths from disk."""
    wm = _load_mod("workspace_manager", "asset-manager/workspace_manager.py")
    root = resolve_dashboard_workspace(workspace_root)
    brands_info = wm.list_brands(workspace_root=root)

    chosen_id = slugify(brand_id) if brand_id else brands_info.get("active_brand_id")
    if not chosen_id and brands_info["brands"]:
        chosen_id = brands_info["brands"][0]["brand_id"]

    now_dt = datetime.now(timezone.utc)
    sys_files = _collect_files(root, [root / "system", root / "README.md", root / "open-dashboard.ps1"])

    if not chosen_id:
        return {
            "workspace": str(root.resolve()),
            "generated_at": utc_now_iso(),
            "server_epoch": now_dt.timestamp(),
            "brand": None,
            "brands": [],
            "paths": {
                "workspace_dir": str(root.resolve()),
                "brand_dir": None,
                "active_brand_json": str((root / "system" / "active-brand.json").resolve()),
                "execution_log": str((root / "system" / "logs" / "execution.jsonl").resolve()),
                "execution_log_url": _local_url(root / "system" / "logs" / "execution.jsonl") if (root / "system" / "logs" / "execution.jsonl").exists() else None,
            },
            "summary": {"total_tasks": 0, "done": 0, "running": 0, "waiting": 0, "pending": 0, "failed": 0, "problems": 1, "progress_pct": 0, "elapsed_seconds": 0, "eta_seconds": 0, "total_files": len(sys_files)},
            "stages": [],
            "tasks": [],
            "problems": [{"severity": "info", "title": "No brands created yet", "detail": "Run /new-brand or workspace_manager.py create-brand to start.", "local_path": str(root.resolve()), "viewer_url": None}],
            "counts": {},
            "sections": [{"id": "system", "title": "Workspace Root & System Logs", "local_path": str(root.resolve()), "files": sys_files}],
            "gallery": [],
            "activity": [],
        }

    brand_dir = resolve_brand_dir(root, chosen_id).resolve()
    brand_data = read_json(brand_dir / "brand.json") or {"brand_id": chosen_id, "brand_name": chosen_id}

    # Gather campaigns, tasks, QA reports & DLQs
    camp_root = brand_dir / "campaigns"
    campaigns: list[dict[str, Any]] = []
    all_tasks: list[dict[str, Any]] = []
    qa_reports: list[dict[str, Any]] = []
    dlq_records: list[dict[str, Any]] = []
    campaign_ids: set[str] = set()

    if camp_root.exists():
        for c_dir in sorted(camp_root.iterdir()):
            if not c_dir.is_dir():
                continue
            campaign_ids.add(c_dir.name)
            c_json = read_json(c_dir / "campaign.json")
            if c_json:
                campaigns.append(c_json)
            t_plan = read_json(c_dir / "tasks.json", default={"tasks": []})
            for t in t_plan.get("tasks", []):
                all_tasks.append(t)
            q_dir = c_dir / "quality-reports"
            if q_dir.exists():
                for qf in sorted(q_dir.glob("*.json")):
                    qd = read_json(qf)
                    if qd:
                        qa_reports.append({"_path": qf, **qd})
            dlq_path = root / "system" / "dead-letters" / f"{c_dir.name}.jsonl"
            if dlq_path.exists():
                for line in dlq_path.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.strip():
                        dlq_records.append({"_path": dlq_path, **json.loads(line)})

    done_tasks = [t for t in all_tasks if t.get("status") == "COMPLETED"]
    running_tasks = [t for t in all_tasks if t.get("status") == "RUNNING"]
    waiting_tasks = [t for t in all_tasks if t.get("status") == "WAITING_FOR_APPROVAL"]
    pending_tasks = [t for t in all_tasks if t.get("status") in {"PENDING", "REQUIRES_REVIEW"}]
    failed_tasks = [t for t in all_tasks if t.get("status") == "FAILED"]

    total = len(all_tasks)
    progress_pct = round((len(done_tasks) / total) * 100) if total else 0

    def _task_elapsed(t: dict[str, Any]) -> float:
        recorded = float((t.get("usage_metrics") or {}).get("execution_seconds", 0.0))
        if recorded > 0:
            return recorded
        if t.get("status") == "RUNNING":
            ref_ts = t.get("started_at") or t.get("updated_at")
            if ref_ts:
                try:
                    return max(0.0, (now_dt - datetime.fromisoformat(ref_ts)).total_seconds())
                except ValueError:
                    return 0.0
        if t.get("status") == "COMPLETED" and t.get("completed_at") and (t.get("started_at") or t.get("created_at")):
            try:
                s_dt = datetime.fromisoformat(t.get("started_at") or t["created_at"])
                e_dt = datetime.fromisoformat(t["completed_at"])
                return max(0.0, (e_dt - s_dt).total_seconds())
            except ValueError:
                return 0.0
        return 0.0

    elapsed_sec = sum(_task_elapsed(t) for t in all_tasks)
    if elapsed_sec <= 0 and campaigns:
        try:
            c_start = datetime.fromisoformat(campaigns[0]["created_at"])
            end_times = [datetime.fromisoformat(t["completed_at"]) for t in done_tasks if t.get("completed_at")]
            if running_tasks or waiting_tasks:
                end_dt = now_dt
            elif end_times:
                end_dt = max(end_times)
            else:
                end_dt = datetime.fromisoformat(campaigns[0].get("updated_at", campaigns[0]["created_at"]))
            elapsed_sec = max(0, int((end_dt - c_start).total_seconds()))
        except Exception:
            elapsed_sec = 0

    eta_sec = sum(EST_SECONDS_BY_PHASE.get(t.get("phase", "general"), 30) for t in (running_tasks + pending_tasks))

    # Problems & blockers detection with clickable local paths
    problems: list[dict[str, Any]] = []
    for ft in failed_tasks:
        t_out = _resolve_task_output(root, brand_dir, chosen_id, ft.get("expected_output", ""))
        problems.append({
            "severity": "error",
            "title": f"Task failed: {ft['task_id']}",
            "detail": ft.get("error_details") or ft.get("error_class") or "Unknown error",
            "local_path": t_out["output_local_path"],
            "viewer_url": t_out["output_viewer_url"],
        })
    for dlq in dlq_records:
        dp = dlq.get("_path")
        problems.append({
            "severity": "error",
            "title": f"Dead-letter: {dlq.get('task_id')}",
            "detail": f"{dlq.get('error_class')}: {dlq.get('error_details', '')}",
            "local_path": str(dp.resolve()) if isinstance(dp, Path) else None,
            "viewer_url": _local_url(dp) if isinstance(dp, Path) and dp.exists() else None,
        })

    cb_path = root / "system" / "circuit-breakers.json"
    circuits = read_json(cb_path, default={})
    for svc, c_state in circuits.items():
        if c_state.get("state") in {"OPEN", "HALF_OPEN"}:
            problems.append({
                "severity": "warn",
                "title": f"Circuit {c_state.get('state')}: {svc}",
                "detail": f"Consecutive failures: {c_state.get('consecutive_failures', 0)}",
                "local_path": str(cb_path.resolve()),
                "viewer_url": _local_url(cb_path) if cb_path.exists() else None,
            })

    if qa_reports:
        latest_qa = sorted(qa_reports, key=lambda r: r.get("reviewed_at", ""))[-1]
        if latest_qa.get("verdict") != "PASS":
            qp = latest_qa.get("_path")
            problems.append({
                "severity": "warn",
                "title": f"QA {latest_qa.get('verdict')}: {latest_qa.get('report_id')}",
                "detail": "; ".join(latest_qa.get("revision_instructions") or latest_qa.get("reasons") or []),
                "local_path": str(qp.resolve()) if isinstance(qp, Path) else None,
                "viewer_url": _local_url(qp) if isinstance(qp, Path) and qp.exists() else None,
            })

    if not shutil.which("ffmpeg"):
        render_scripts = list((brand_dir / "video-editing" / "projects").glob("*-render.ps1")) if (brand_dir / "video-editing" / "projects").exists() else []
        problems.append({
            "severity": "info",
            "title": "FFmpeg not on PATH",
            "detail": "Video edit plans & render scripts are ready; install ffmpeg to render .mp4 exports.",
            "local_path": str(render_scripts[0].resolve()) if render_scripts else str((brand_dir / "video-editing").resolve()),
            "viewer_url": _local_url(render_scripts[0]) if render_scripts else None,
        })

    # Artifact counts
    def _count(folder: Path, pattern: str = "*") -> int:
        return sum(1 for p in folder.glob(pattern) if p.is_file() and p.name.lower() != "readme.md") if folder.exists() else 0

    kw_list = read_json(brand_dir / "intelligence" / "keywords" / "keywords.json", default=[])
    ad_db = read_json(brand_dir / "meta-ads-library" / "ad-intelligence-db.json", default={"ads": []})
    counts = {
        "competitors": _count(brand_dir / "intelligence" / "competitors", "*.json"),
        "keywords": len(kw_list),
        "meta_ads": len(ad_db.get("ads", [])),
        "quora_approved": _count(brand_dir / "quora-marketing" / "approved-answers", "*.json"),
        "blogs": _count(brand_dir / "blogs" / "generated", "*.md"),
        "motion_icons": _count(brand_dir / "video-editing" / "motion-graphics", "*.png"),
        "final_assets": sum(_count(c_dir / "final") for c_dir in camp_root.iterdir() if c_dir.is_dir()) if camp_root.exists() else 0,
    }

    # Build complete local-path sections with dedicated sections for Blogs, Video Campaign,
    # Audio Campaign, Image Campaign, Keywords, and Edited Videos.
    camp_dirs = [d for d in sorted(camp_root.iterdir()) if d.is_dir()] if camp_root.exists() else []
    flow_prompt_dirs = [c / "prompts" / "google-flow" for c in camp_dirs]
    img_prompt_dirs = [c / "prompts" / "image-generation" for c in camp_dirs]
    gen_asset_dirs = [c / "generated-assets" for c in camp_dirs]

    sections_spec = [
        (
            "blogs",
            "Blogs (Generated, Prompts & References)",
            brand_dir / "blogs",
            [brand_dir / "blogs"],
        ),
        (
            "video-campaign",
            "Video Campaign (Scripts, Flow Prompts & Video Ads)",
            brand_dir / "video-campaign",
            [brand_dir / "video-campaign", brand_dir / "references" / "videos", brand_dir / "meta-ads-library" / "video-ads", *flow_prompt_dirs],
        ),
        (
            "audio-campaign",
            "Audio Campaign (Voiceover, BGM, SFX & Sonic Refs)",
            brand_dir / "audio-campaign",
            [brand_dir / "audio-campaign", brand_dir / "video-editing" / "audio", brand_dir / "references" / "audio"],
        ),
        (
            "image-campaign",
            "Image Campaign (Approved Statics, Image Prompts & Visual Refs)",
            brand_dir / "image-campaign",
            [brand_dir / "image-campaign", brand_dir / "approved-assets", brand_dir / "references" / "images", brand_dir / "meta-ads-library" / "image-ads", *gen_asset_dirs, *img_prompt_dirs],
        ),
        (
            "keywords",
            "Keywords (Clusters, CSV/JSON & SEO Roadmaps)",
            brand_dir / "intelligence" / "keywords",
            [brand_dir / "intelligence" / "keywords", brand_dir / "keywords", brand_dir / "intelligence" / "seo-reports"],
        ),
        (
            "edited-videos",
            "Edited Videos (Reels/Shorts, Stock, Motion Icons & Captions)",
            brand_dir / "edited-videos",
            [
                brand_dir / "edited-videos",
                brand_dir / "video-editing" / "exports",
                brand_dir / "video-editing" / "projects",
                brand_dir / "video-editing" / "captions",
                brand_dir / "video-editing" / "motion-graphics",
                brand_dir / "video-editing" / "raw-stock",
                brand_dir / "video-editing" / "real-assets",
                brand_dir / "video-editing" / "references",
            ],
        ),
        (
            "quora",
            "Quora Marketing (Discovered, Drafts & Approved)",
            brand_dir / "quora-marketing",
            [brand_dir / "quora-marketing"],
        ),
        (
            "campaigns",
            "Campaigns (Strategy, Briefs, Tasks & QA Reports)",
            brand_dir / "campaigns",
            [brand_dir / "campaigns"],
        ),
        (
            "intel",
            "Competitors & References (Market Intel & Ad Library)",
            brand_dir / "references",
            [brand_dir / "intelligence" / "competitors", brand_dir / "intelligence" / "markets", brand_dir / "meta-ads-library", brand_dir / "references"],
        ),
        (
            "system",
            "Brand Memory & System Logs (Config, Memory & Logs)",
            brand_dir,
            [brand_dir / "brand.json", brand_dir / "memory", brand_dir / "history", root / "system", root / "README.md", root / "open-dashboard.ps1"],
        ),
    ]

    sections: list[dict[str, Any]] = []
    gallery_by_hash: dict[str, dict[str, Any]] = {}
    unique_paths: set[str] = set()

    def _file_sha256(path_str: str) -> str:
        h = hashlib.sha256()
        with open(path_str, "rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    for sid, title, folder_path, roots in sections_spec:
        files = _collect_files(root, roots)
        for f in files:
            unique_paths.add(f["local_path"])
        sections.append({
            "id": sid,
            "title": title,
            "local_path": str(folder_path.resolve()),
            "count": len(files),
            "files": files,
        })
        if sid != "system":
            for f in files:
                if f["kind"] in {"image", "video", "audio"}:
                    try:
                        chash = _file_sha256(f["local_path"])
                    except OSError:
                        chash = f["local_path"]
                    if chash not in gallery_by_hash:
                        gallery_by_hash[chash] = {
                            "section": title,
                            **f,
                            "locations": [f["local_path"]],
                        }
                    elif f["local_path"] not in gallery_by_hash[chash]["locations"]:
                        gallery_by_hash[chash]["locations"].append(f["local_path"])

    total_files = len(unique_paths)
    gallery: list[dict[str, Any]] = list(gallery_by_hash.values())

    # Real activity stream from execution.jsonl + workspace.jsonl + brand-memory.json
    exec_log = root / "system" / "logs" / "execution.jsonl"
    ws_log = root / "system" / "logs" / "workspace.jsonl"
    mem_json = brand_dir / "memory" / "brand-memory.json"
    activity: list[dict[str, Any]] = []
    for row in _read_jsonl_tail(exec_log, limit=40):
        if not campaign_ids or row.get("campaign_id") in campaign_ids or not row.get("campaign_id"):
            activity.append({
                "timestamp": row.get("timestamp", ""),
                "source": "execution.jsonl",
                "event": row.get("event", "event"),
                "detail": " • ".join(str(v) for k, v in row.items() if k not in {"timestamp", "event"} and v is not None),
                "local_path": str(exec_log.resolve()),
                "viewer_url": _local_url(exec_log),
            })
    for row in _read_jsonl_tail(ws_log, limit=25):
        if not row.get("brand_id") or row.get("brand_id") == chosen_id:
            activity.append({
                "timestamp": row.get("timestamp", ""),
                "source": "workspace.jsonl",
                "event": row.get("event", "workspace"),
                "detail": " • ".join(str(v) for k, v in row.items() if k not in {"timestamp", "event"} and v is not None),
                "local_path": str(ws_log.resolve()),
                "viewer_url": _local_url(ws_log),
            })
    mem_data = read_json(mem_json, default={})
    for item in (mem_data.get("workflow_history") or [])[-20:]:
        activity.append({
            "timestamp": item.get("timestamp", ""),
            "source": "brand-memory.json",
            "event": f"/{item.get('workflow', 'workflow')}",
            "detail": item.get("summary", ""),
            "local_path": str(mem_json.resolve()),
            "viewer_url": _local_url(mem_json) if mem_json.exists() else None,
        })
    activity.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    activity = activity[:35]

    # Compact stage pipeline
    def _stage_state(phases: set[str], extra_done: bool = False) -> str:
        stage_tasks = [t for t in all_tasks if t.get("phase") in phases]
        if any(t.get("status") == "FAILED" for t in stage_tasks):
            return "error"
        if any(t.get("status") == "RUNNING" for t in stage_tasks):
            return "running"
        if any(t.get("status") == "WAITING_FOR_APPROVAL" for t in stage_tasks):
            return "waiting"
        if stage_tasks and all(t.get("status") == "COMPLETED" for t in stage_tasks):
            return "done"
        if extra_done:
            return "done"
        if stage_tasks:
            return "pending"
        return "idle"

    stages = [
        {"name": "Brand & Market", "state": _stage_state({"intelligence"})},
        {"name": "SEO & Ads", "state": _stage_state({"seo"}, extra_done=counts["keywords"] > 0)},
        {"name": "Quora & Blogs", "state": _stage_state({"community"}, extra_done=counts["blogs"] > 0)},
        {"name": "Creative & Video", "state": _stage_state({"creative"}, extra_done=counts["motion_icons"] > 0)},
        {"name": "QA & Approval", "state": _stage_state({"quality", "approval"})},
    ]

    formatted_tasks: list[dict[str, Any]] = []
    for t in all_tasks:
        out_info = _resolve_task_output(root, brand_dir, chosen_id, t.get("expected_output", ""))
        formatted_tasks.append({
            "task_id": t.get("task_id"),
            "phase": t.get("phase"),
            "agent": t.get("assigned_agent"),
            "status": t.get("status"),
            "objective": t.get("objective"),
            "expected_output": t.get("expected_output"),
            "completion_evidence": t.get("completion_evidence"),
            "started_at": t.get("started_at"),
            "updated_at": t.get("updated_at"),
            "completed_at": t.get("completed_at"),
            "elapsed_seconds": round(_task_elapsed(t), 1),
            "error": t.get("error_details"),
            **out_info,
        })

    # Compute multi-dimensional brand health scorecard (0-100) safely
    try:
        from validation.evaluator import evaluate_brand_workspace
        health = evaluate_brand_workspace(chosen_id, workspace_root=root)
    except Exception as exc:
        health = {
            "health_score": 0,
            "grade": "?",
            "passed": False,
            "dimensions": {},
            "recommendations": [str(exc)],
        }

    return {
        "workspace": str(root.resolve()),
        "signature": workspace_signature(root),
        "generated_at": utc_now_iso(),
        "server_epoch": now_dt.timestamp(),
        "brand": {
            "brand_id": brand_data.get("brand_id", chosen_id),
            "brand_name": brand_data.get("brand_name", chosen_id),
            "industry": brand_data.get("industry", ""),
            "website_url": brand_data.get("website_url", ""),
            "local_path": str(brand_dir),
            "brand_json_url": _local_url(brand_dir / "brand.json") if (brand_dir / "brand.json").exists() else None,
        },
        "brands": [
            {
                "brand_id": b["brand_id"],
                "brand_name": b["brand_name"],
                "local_path": str(resolve_brand_dir(root, b["brand_id"]).resolve()),
            }
            for b in brands_info["brands"]
        ],
        "paths": {
            "workspace_dir": str(root.resolve()),
            "brand_dir": str(brand_dir),
            "brand_json": str((brand_dir / "brand.json").resolve()),
            "active_brand_json": str((root / "system" / "active-brand.json").resolve()),
            "execution_log": str(exec_log.resolve()),
            "execution_log_url": _local_url(exec_log) if exec_log.exists() else None,
        },
        "summary": {
            "total_tasks": total,
            "done": len(done_tasks),
            "running": len(running_tasks),
            "waiting": len(waiting_tasks),
            "pending": len(pending_tasks),
            "failed": len(failed_tasks),
            "problems": len(problems),
            "progress_pct": progress_pct,
            "elapsed_seconds": round(elapsed_sec),
            "eta_seconds": round(eta_sec),
            "total_files": total_files,
        },
        "health": health,
        "stages": stages,
        "tasks": formatted_tasks,
        "problems": problems,
        "counts": counts,
        "sections": sections,
        "gallery": gallery,
        "activity": activity,
    }


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Autonomous Marketing Agency — Live Localhost OS</title>
  <style>
    :root {
      --bg: #050812;
      --bg-glow: #0b1121;
      --clay: #0e1526;
      --clay-hi: #131c31;
      --clay-well: #070c18;
      --border: rgba(255,255,255,0.045);
      --text: #eef1f7;
      --muted: #8b95a9;
      --gold: #d4af37;
      --gold-soft: #e2c464;
      --green: #22c55e;
      --blue: #38bdf8;
      --amber: #f59e0b;
      --red: #ef4444;
      --shadow-clay:
        12px 16px 32px rgba(1, 3, 9, 0.78),
        -4px -4px 16px rgba(32, 46, 84, 0.13),
        inset 0 1px 0 rgba(255, 255, 255, 0.055),
        inset -5px -6px 16px rgba(2, 4, 11, 0.72);
      --shadow-clay-sm:
        7px 9px 18px rgba(1, 3, 9, 0.68),
        -2px -2px 10px rgba(32, 46, 84, 0.11),
        inset 0 1px 0 rgba(255, 255, 255, 0.05),
        inset -3px -4px 10px rgba(2, 4, 11, 0.66);
      --shadow-inset:
        inset 5px 5px 12px rgba(2, 4, 10, 0.84),
        inset -3px -3px 8px rgba(36, 52, 92, 0.14);
      --shadow-btn:
        4px 6px 12px rgba(1, 3, 9, 0.68),
        inset 0 1px 0 rgba(255, 255, 255, 0.065),
        inset -2px -3px 7px rgba(2, 4, 10, 0.65);
    }
    * { box-sizing: border-box; }
    *::-webkit-scrollbar { width: 8px; height: 8px; }
    *::-webkit-scrollbar-track { background: var(--clay-well); border-radius: 999px; }
    *::-webkit-scrollbar-thumb { background: #1e2944; border-radius: 999px; }
    body {
      margin: 0;
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background:
        radial-gradient(900px circle at 85% -10%, rgba(28, 43, 86, 0.34), transparent 60%),
        radial-gradient(700px circle at 10% 110%, rgba(18, 28, 58, 0.28), transparent 55%),
        var(--bg);
      color: var(--text);
      min-height: 100vh;
      padding: 26px 20px 64px;
      font-variant-numeric: tabular-nums;
      -webkit-font-smoothing: antialiased;
    }
    .wrap { max-width: 1180px; margin: 0 auto; }
    .header {
      background: linear-gradient(145deg, var(--clay-hi), var(--clay));
      border: 1px solid var(--border);
      border-radius: 24px;
      box-shadow: var(--shadow-clay);
      padding: 18px 22px;
      display: flex; flex-wrap: wrap; gap: 16px; align-items: center; justify-content: space-between;
      margin-bottom: 18px;
      animation: fadeUp .28s ease;
    }
    .brand-title { display: flex; align-items: center; gap: 15px; min-width: 0; flex: 1; }
    .brand-avatar {
      width: 46px; height: 46px; border-radius: 16px; flex-shrink: 0;
      background: linear-gradient(145deg, #272112, #15192b);
      border: 1px solid rgba(212,175,55,0.28);
      box-shadow: var(--shadow-clay-sm);
      display: flex; align-items: center; justify-content: center;
      font-weight: 800; font-size: 18px; color: var(--gold-soft); letter-spacing: -0.02em;
    }
    .live-badge {
      display: inline-flex; align-items: center; gap: 8px; font-size: 11px; font-weight: 600;
      padding: 7px 12px; border-radius: 999px; background: var(--clay-well);
      border: 1px solid rgba(34,197,94,0.24); color: #4ade80;
      box-shadow: var(--shadow-inset);
    }
    .live-dot {
      width: 8px; height: 8px; border-radius: 999px; background: var(--green);
      box-shadow: 0 0 0 0 rgba(34, 197, 94, 0.7);
      animation: pulse 2s infinite;
    }
    @keyframes pulse {
      0% { box-shadow: 0 0 0 0 rgba(34,197,94,0.65); }
      70% { box-shadow: 0 0 0 9px rgba(34,197,94,0); }
      100% { box-shadow: 0 0 0 0 rgba(34,197,94,0); }
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    @keyframes shimmer {
      0% { background-position: -200% 0; }
      100% { background-position: 200% 0; }
    }
    @keyframes fadeUp {
      from { opacity: 0; transform: translateY(8px); }
      to { opacity: 1; transform: translateY(0); }
    }
    @keyframes flashBorder {
      0% { box-shadow: 0 0 0 2px rgba(212,175,55,0.55), var(--shadow-clay); }
      100% { box-shadow: var(--shadow-clay); }
    }
    h1 { font-size: 20px; margin: 0; font-weight: 700; letter-spacing: -0.02em; }
    .sub { font-size: 12px; color: var(--muted); margin-top: 3px; }
    .mono-path {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 11px; color: #9fb0cc; word-break: break-all; margin-top: 3px;
    }
    .controls { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    .header { position: relative; z-index: 30; }
    input[type="search"] {
      background: var(--clay-well); color: var(--text); border: 1px solid rgba(255,255,255,0.05);
      box-shadow: var(--shadow-inset);
      padding: 9px 13px; border-radius: 14px; font-size: 13px; outline: none;
      min-width: 220px; transition: border-color .18s ease;
    }
    input[type="search"]:focus { border-color: rgba(212,175,55,0.45); }
    /* Custom Dark Matte Clay Brand Dropdown */
    .clay-dd { position: relative; min-width: 195px; }
    .clay-dd-trigger {
      width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 10px;
      padding: 9px 13px; border-radius: 15px; cursor: pointer;
      background: linear-gradient(145deg, #141e36, #0d1425);
      color: var(--text); border: 1px solid rgba(255,255,255,0.055);
      box-shadow: var(--shadow-clay-sm); font-size: 13px; font-weight: 600;
      transition: transform .16s ease, border-color .18s ease, box-shadow .18s ease;
    }
    .clay-dd-trigger:hover { transform: translateY(-1px); border-color: rgba(212,175,55,0.34); }
    .clay-dd.open .clay-dd-trigger {
      border-color: rgba(212,175,55,0.42);
      box-shadow: var(--shadow-inset);
    }
    .clay-dd-left { display: flex; align-items: center; gap: 8px; min-width: 0; }
    .clay-dd-dot {
      width: 22px; height: 22px; border-radius: 8px; flex-shrink: 0;
      background: linear-gradient(145deg, #272112, #161826);
      border: 1px solid rgba(212,175,55,0.34); color: var(--gold-soft);
      font-size: 11px; font-weight: 800; display: flex; align-items: center; justify-content: center;
    }
    .dd-chevron {
      width: 16px; height: 16px; flex-shrink: 0; color: var(--muted);
      transition: transform .24s cubic-bezier(.22,1,.36,1), color .18s ease;
    }
    .clay-dd.open .dd-chevron { transform: rotate(180deg); color: var(--gold-soft); }
    .clay-dd-menu {
      position: absolute; right: 0; top: calc(100% + 9px); min-width: 265px; max-width: 340px;
      background: linear-gradient(145deg, #131d34, #0b1120);
      border: 1px solid rgba(255,255,255,0.065); border-radius: 19px;
      box-shadow: 0 22px 44px rgba(1,3,9,0.88), inset 0 1px 0 rgba(255,255,255,0.07), inset -4px -5px 12px rgba(2,4,10,0.72);
      padding: 8px; z-index: 45;
      opacity: 0; transform: translateY(-6px) scale(0.97); pointer-events: none;
      transition: opacity .18s ease, transform .2s cubic-bezier(.22,1,.36,1);
    }
    .clay-dd.open .clay-dd-menu {
      opacity: 1; transform: translateY(0) scale(1); pointer-events: auto;
    }
    .clay-dd-item {
      width: 100%; text-align: left; border: 1px solid transparent; background: transparent;
      color: var(--text); padding: 9px 11px; border-radius: 13px; cursor: pointer;
      display: flex; align-items: center; justify-content: space-between; gap: 10px;
      transition: background .15s ease, border-color .15s ease, transform .12s ease;
    }
    .clay-dd-item:hover { background: rgba(255,255,255,0.035); transform: translateX(2px); }
    .clay-dd-item.active {
      background: var(--clay-well); border-color: rgba(212,175,55,0.28);
      box-shadow: var(--shadow-inset);
    }
    .clay-dd-check {
      width: 8px; height: 8px; border-radius: 999px; flex-shrink: 0;
      background: var(--gold-soft); box-shadow: 0 0 8px rgba(212,175,55,0.55);
    }
    .btn {
      background: linear-gradient(145deg, #162038, #0f172a);
      color: var(--text); border: 1px solid var(--border);
      box-shadow: var(--shadow-btn);
      padding: 6px 11px; border-radius: 11px; font-size: 11.5px; font-weight: 500;
      cursor: pointer; text-decoration: none;
      display: inline-flex; align-items: center; gap: 5px;
      transition: transform .16s ease, box-shadow .16s ease, border-color .16s ease;
    }
    .btn:hover { transform: translateY(-1px); border-color: rgba(212,175,55,0.35); }
    .btn:active { transform: translateY(1px) scale(0.98); box-shadow: var(--shadow-inset); }
    .btn-gold {
      background: linear-gradient(145deg, #272112, #161826);
      border-color: rgba(212,175,55,0.34); color: var(--gold-soft);
    }
    .progress-card {
      background: linear-gradient(145deg, var(--clay-hi), var(--clay));
      border: 1px solid var(--border); border-radius: 24px;
      box-shadow: var(--shadow-clay);
      padding: 20px 22px; margin-bottom: 18px; animation: fadeUp .32s ease;
    }
    .progress-card.updated { animation: flashBorder 1s ease; }
    .progress-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; gap: 10px; flex-wrap: wrap; }
    .pct { font-size: 30px; font-weight: 800; color: var(--gold-soft); letter-spacing: -0.03em; }
    .bar-bg {
      height: 14px; border-radius: 999px; background: var(--clay-well);
      box-shadow: var(--shadow-inset); padding: 3px; overflow: hidden;
    }
    .bar-fill {
      height: 100%; border-radius: 999px; width: 0%;
      background: linear-gradient(90deg, #b89428, var(--gold-soft), var(--green));
      background-size: 200% 100%;
      box-shadow: inset 0 1px 0 rgba(255,255,255,0.35), 0 0 12px rgba(212,175,55,0.28);
      animation: shimmer 3.5s linear infinite;
      transition: width 0.55s cubic-bezier(.22,1,.36,1);
    }
    .stages {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 12px; margin-top: 16px;
    }
    .stage {
      padding: 11px 14px; border-radius: 16px; border: 1px solid var(--border);
      background: linear-gradient(145deg, #131c31, #0c1322);
      box-shadow: var(--shadow-clay-sm);
      display: flex; align-items: center; gap: 10px; font-size: 13px; font-weight: 500;
      transition: transform .2s ease, border-color .2s ease;
    }
    .stage:hover { transform: translateY(-2px); }
    .stage.done { border-color: rgba(34,197,94,0.28); }
    .stage.running { border-color: rgba(56,189,248,0.42); }
    .stage.waiting { border-color: rgba(245,158,11,0.38); }
    .stage.error { border-color: rgba(239,68,68,0.45); }
    .s-icon { width: 10px; height: 10px; border-radius: 50%; flex-shrink: 0; }
    .done .s-icon { background: var(--green); box-shadow: 0 0 8px rgba(34,197,94,0.45); }
    .running .s-icon { border: 2px solid var(--blue); border-top-color: transparent; animation: spin 0.9s linear infinite; }
    .waiting .s-icon { background: var(--amber); animation: pulse 1.8s infinite; }
    .error .s-icon { background: var(--red); }
    .pending .s-icon, .idle .s-icon { background: #3b4761; }
    .kpis {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; margin-bottom: 18px;
    }
    .kpi {
      background: linear-gradient(145deg, var(--clay-hi), var(--clay));
      border: 1px solid var(--border); border-radius: 20px;
      box-shadow: var(--shadow-clay);
      padding: 16px 18px; animation: fadeUp .36s ease;
      transition: transform .2s ease;
    }
    .kpi:hover { transform: translateY(-2px); }
    .kpi-label { font-size: 12px; color: var(--muted); font-weight: 500; }
    .kpi-val { font-size: 27px; font-weight: 800; margin-top: 5px; letter-spacing: -0.02em; }
    .kpi-note { font-size: 11.5px; color: var(--muted); margin-top: 4px; }
    .grid-2 { display: grid; grid-template-columns: 1.25fr 1fr; gap: 16px; margin-bottom: 18px; }
    @media (max-width: 840px) { .grid-2 { grid-template-columns: 1fr; } }
    .panel {
      background: linear-gradient(145deg, var(--clay-hi), var(--clay));
      border: 1px solid var(--border); border-radius: 22px;
      box-shadow: var(--shadow-clay);
      padding: 18px 20px; animation: fadeUp .4s ease; margin-bottom: 18px;
    }
    .panel h2 {
      font-size: 12.5px; margin: 0 0 14px; color: var(--muted); text-transform: uppercase;
      letter-spacing: 0.08em; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
    }
    .row {
      display: flex; align-items: flex-start; justify-content: space-between; gap: 12px;
      padding: 11px 12px; margin-bottom: 8px; border-radius: 15px; font-size: 13px;
      background: var(--clay-well); border: 1px solid rgba(255,255,255,0.03);
      box-shadow: var(--shadow-inset);
    }
    .row:last-child { margin-bottom: 0; }
    .pill {
      font-size: 10.5px; padding: 4px 10px; border-radius: 999px; font-weight: 700;
      white-space: nowrap; letter-spacing: 0.02em;
      box-shadow: inset 0 1px 0 rgba(255,255,255,0.08), 0 3px 8px rgba(0,0,0,0.45);
    }
    .pill.COMPLETED { background: rgba(22, 101, 52, 0.36); color: #4ade80; border: 1px solid rgba(34,197,94,0.28); }
    .pill.RUNNING { background: rgba(12, 74, 110, 0.42); color: #38bdf8; border: 1px solid rgba(56,189,248,0.32); }
    .pill.WAITING_FOR_APPROVAL { background: rgba(120, 53, 15, 0.42); color: #fbbf24; border: 1px solid rgba(245,158,11,0.32); }
    .pill.FAILED { background: rgba(127, 29, 29, 0.42); color: #f87171; border: 1px solid rgba(239,68,68,0.34); }
    .pill.PENDING, .pill.REQUIRES_REVIEW { background: #141d33; color: #b7c3d8; border: 1px solid rgba(255,255,255,0.06); }
    .prob {
      padding: 12px 14px; border-radius: 15px; margin-bottom: 10px; font-size: 12.5px;
      background: var(--clay-well); border-left: 3px solid var(--amber);
      box-shadow: var(--shadow-inset);
    }
    .prob.error { border-left-color: var(--red); }
    .prob.info { border-left-color: var(--blue); }
    .prob-title { font-weight: 600; margin-bottom: 4px; }
    .counts { display: flex; flex-wrap: wrap; gap: 9px; margin-top: 12px; }
    .chip {
      font-size: 12px; padding: 7px 12px; border-radius: 13px;
      background: linear-gradient(145deg, #131c31, #0c1322);
      border: 1px solid var(--border); box-shadow: var(--shadow-clay-sm);
    }
    .chip b { color: var(--gold-soft); margin-right: 3px; }
    .health-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 11px; margin-bottom: 12px; }
    .dim-card {
      padding: 11px 13px; border-radius: 15px; background: var(--clay-well);
      border: 1px solid rgba(255,255,255,0.035); box-shadow: var(--shadow-inset);
    }
    .dim-top { display: flex; justify-content: space-between; font-size: 11.5px; margin-bottom: 7px; }
    .dim-bar { height: 7px; border-radius: 999px; background: #04070f; overflow: hidden; }
    .dim-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--gold), var(--green)); transition: width .45s ease; }
    .grade-pill {
      padding: 5px 12px; border-radius: 999px; font-size: 12px; font-weight: 800;
      background: linear-gradient(145deg, #272112, #161826); color: var(--gold-soft);
      border: 1px solid rgba(212,175,55,0.34); box-shadow: var(--shadow-btn);
    }
    .tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
    .tab-pill {
      padding: 6px 12px; border-radius: 999px; font-size: 11.5px; font-weight: 600; cursor: pointer;
      background: var(--clay-well); color: var(--muted); border: 1px solid rgba(255,255,255,0.04);
      box-shadow: var(--shadow-inset); transition: all .18s ease;
    }
    .tab-pill:hover { color: var(--text); }
    .tab-pill.active {
      background: linear-gradient(145deg, #272112, #161826); color: var(--gold-soft);
      border-color: rgba(212,175,55,0.36); box-shadow: var(--shadow-btn);
    }
    .gallery {
      display: grid; grid-template-columns: repeat(auto-fill, minmax(185px, 1fr)); gap: 14px;
    }
    .media-card {
      background: linear-gradient(145deg, #121b30, #0b1120);
      border: 1px solid var(--border); border-radius: 18px; overflow: hidden;
      box-shadow: var(--shadow-clay-sm);
      display: flex; flex-direction: column; transition: transform .2s ease, border-color .2s ease;
    }
    .media-card:hover { transform: translateY(-3px); border-color: rgba(212,175,55,0.38); }
    .media-thumb {
      height: 128px; margin: 9px 9px 0; border-radius: 13px; background: var(--clay-well);
      box-shadow: var(--shadow-inset);
      display: flex; align-items: center; justify-content: center; overflow: hidden; cursor: pointer;
    }
    .media-thumb img { width: 100%; height: 100%; object-fit: cover; }
    .media-meta { padding: 10px 11px 11px; display: flex; flex-direction: column; gap: 6px; }
    .sec-box {
      border: 1px solid var(--border); border-radius: 18px; margin-bottom: 12px;
      background: linear-gradient(145deg, #111a2e, #0b111f);
      box-shadow: var(--shadow-clay-sm); overflow: hidden;
      transition: border-color .2s ease, transform .2s ease;
    }
    .sec-box.is-open { border-color: rgba(212,175,55,0.18); }
    .sec-head {
      padding: 13px 16px; cursor: pointer; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
      transition: background .16s ease;
    }
    .sec-head:hover { background: rgba(255,255,255,0.025); }
    .chev-badge {
      width: 28px; height: 28px; border-radius: 10px;
      background: var(--clay-well); border: 1px solid rgba(255,255,255,0.05);
      box-shadow: var(--shadow-inset); color: var(--muted);
      display: inline-flex; align-items: center; justify-content: center;
      transition: color .18s ease, border-color .18s ease;
    }
    .sec-box.is-open .chev-badge { color: var(--gold-soft); border-color: rgba(212,175,55,0.28); }
    .chev-badge svg {
      width: 14px; height: 14px;
      transition: transform .25s cubic-bezier(.22,1,.36,1);
    }
    .sec-box.is-open .chev-badge svg { transform: rotate(180deg); }
    @keyframes dropReveal {
      from { opacity: 0; transform: translateY(-4px); }
      to { opacity: 1; transform: translateY(0); }
    }
    .sec-files {
      padding: 8px 14px 12px; background: var(--clay-well); box-shadow: var(--shadow-inset);
      border-top: 1px solid rgba(255,255,255,0.04);
      animation: dropReveal .2s ease;
    }
    .file-row {
      display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 9px 4px;
      border-bottom: 1px solid rgba(255,255,255,0.04); font-size: 12.5px; flex-wrap: wrap;
    }
    .file-row:last-child { border-bottom: none; }
    .file-left { min-width: 240px; flex: 1; }
    .file-actions { display: flex; gap: 7px; align-items: center; flex-shrink: 0; }
    .modal-bg {
      position: fixed; inset: 0; background: rgba(3,5,12,0.86); backdrop-filter: blur(6px);
      display: none; align-items: center; justify-content: center; padding: 20px; z-index: 50;
    }
    .modal-bg.open { display: flex; }
    .modal {
      width: min(940px, 100%); max-height: 88vh;
      background: linear-gradient(145deg, var(--clay-hi), var(--clay));
      border: 1px solid rgba(255,255,255,0.06); border-radius: 24px;
      box-shadow: 0 28px 60px rgba(0,0,0,0.85), inset 0 1px 0 rgba(255,255,255,0.06);
      display: flex; flex-direction: column; overflow: hidden; animation: fadeUp .2s ease;
    }
    .modal-head {
      padding: 16px 20px; border-bottom: 1px solid var(--border); display: flex;
      justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
    }
    .modal-body {
      padding: 18px 20px; overflow: auto; flex: 1; background: var(--clay-well);
      box-shadow: var(--shadow-inset); margin: 14px; border-radius: 16px;
    }
    .modal-body pre {
      margin: 0; white-space: pre-wrap; word-break: break-word; font-size: 12.5px; line-height: 1.55;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; color: #dbe4f3;
    }
    .modal-body img { max-width: 100%; max-height: 66vh; border-radius: 14px; display: block; margin: 0 auto; box-shadow: 0 12px 28px rgba(0,0,0,0.65); }
    .toast {
      position: fixed; bottom: 20px; right: 20px;
      background: linear-gradient(145deg, #16223f, #0d152a);
      border: 1px solid rgba(56,189,248,0.32); box-shadow: var(--shadow-clay-sm);
      color: #e0f2fe; padding: 10px 15px; border-radius: 14px; font-size: 12px; opacity: 0; pointer-events: none;
      transition: opacity .25s ease, transform .25s ease; transform: translateY(6px); z-index: 60;
    }
    .toast.show { opacity: 1; transform: translateY(0); }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="header">
      <div class="brand-title">
        <div class="brand-avatar" id="brandAvatar">M</div>
        <div style="min-width:0">
          <h1 id="brandTitle">Marketing Agency OS</h1>
          <div class="sub" id="wsSub">Connecting to workspace...</div>
          <div class="mono-path" id="brandPathSub"></div>
        </div>
      </div>
      <div class="controls">
        <button class="btn js-copy" id="copyBrandBtn" data-path="">Copy Brand Path</button>
        <div class="live-badge" id="liveBadge"><div class="live-dot"></div><span id="liveText">REAL-TIME SSE</span></div>
        <div class="clay-dd" id="brandDropdown">
          <button type="button" class="clay-dd-trigger" id="brandDdTrigger" aria-haspopup="listbox" aria-expanded="false">
            <span class="clay-dd-left">
              <span class="clay-dd-dot" id="brandDdDot">B</span>
              <span id="brandDdLabel" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">Select brand</span>
            </span>
            <svg class="dd-chevron" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z" clip-rule="evenodd"/></svg>
          </button>
          <div class="clay-dd-menu" id="brandDdMenu" role="listbox"></div>
        </div>
      </div>
    </div>

    <div class="progress-card" id="progressCard">
      <div class="progress-top">
        <div>
          <div style="font-size:13px;color:var(--muted);font-weight:600">Overall Pipeline Progress (Live Disk State)</div>
          <div class="sub" id="updatedSub">—</div>
        </div>
        <div class="pct" id="pctText">0%</div>
      </div>
      <div class="bar-bg"><div class="bar-fill" id="barFill"></div></div>
      <div class="stages" id="stages"></div>
    </div>

    <div class="kpis">
      <div class="kpi">
        <div class="kpi-label">Done</div>
        <div class="kpi-val" style="color:var(--green)" id="kDone">0</div>
        <div class="kpi-note" id="kTotal">of 0 tasks</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Running / Approval</div>
        <div class="kpi-val" style="color:var(--blue)" id="kRun">0</div>
        <div class="kpi-note" id="kPend">0 pending</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Problems &amp; Notices</div>
        <div class="kpi-val" style="color:var(--amber)" id="kProb">0</div>
        <div class="kpi-note">Errors, QA &amp; env checks</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">Real Time &amp; ETA</div>
        <div class="kpi-val" style="color:var(--gold-soft)" id="kTime">0s</div>
        <div class="kpi-note" id="kEta">ETA: 0s remaining</div>
      </div>
    </div>

    <div class="panel" id="healthPanel">
      <h2>
        <span>Brand Health &amp; Readiness Scorecard</span>
        <div class="controls">
          <span class="grade-pill" id="healthBadge">Score: —</span>
          <button class="btn" id="detectRefsBtn">Run Gap Check</button>
          <button class="btn btn-gold" id="exportBriefBtn">Export Brief</button>
        </div>
      </h2>
      <div class="health-grid" id="healthGrid"></div>
      <div class="sub" id="healthRecs"></div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <h2><span>Tasks &amp; Local Outputs</span><span class="sub" id="taskCountNote"></span></h2>
        <div id="taskList"></div>
      </div>
      <div class="panel">
        <h2><span>Problems &amp; Output Summary</span><span class="sub" id="fileTotalNote"></span></h2>
        <div id="probList"></div>
        <div class="counts" id="countChips"></div>
      </div>
    </div>

    <div class="panel" id="galleryPanel">
      <h2><span>Visual &amp; Media Assets (Local Paths)</span><span class="sub" id="galleryCount"></span></h2>
      <div class="gallery" id="galleryGrid"></div>
    </div>

    <div class="panel">
      <h2>
        <span>All Workspace &amp; Brand Files (Real Local Paths)</span>
        <div class="controls">
          <button class="btn" id="expandAllBtn">Expand All</button>
          <button class="btn" id="collapseAllBtn">Collapse All</button>
          <input id="fileFilter" type="search" placeholder="Filter local paths or filenames..." />
        </div>
      </h2>
      <div class="tabs" id="secTabs"></div>
      <div id="sectionsList"></div>
    </div>

    <div class="panel">
      <h2><span>Real Execution &amp; Memory Log Stream</span><span class="sub">system/logs + brand-memory.json</span></h2>
      <div id="activityList"></div>
    </div>
  </div>

  <div class="modal-bg" id="modalBg">
    <div class="modal">
      <div class="modal-head">
        <div>
          <div style="font-weight:600;font-size:14px" id="modalTitle">Preview</div>
          <div class="mono-path" id="modalPath"></div>
        </div>
        <div class="file-actions">
          <button class="btn" id="modalCopyBtn">Copy Path</button>
          <a class="btn btn-gold" id="modalRawLink" target="_blank" rel="noopener">Open Raw</a>
          <button class="btn" id="modalCloseBtn">Close</button>
        </div>
      </div>
      <div class="modal-body" id="modalBody"></div>
    </div>
  </div>
  <div class="toast" id="toast"></div>

  <script>
    let currentBrand = "";
    let lastPayload = null;
    let lastSig = "";
    let sseConnected = false;
    let panelHashes = {};
    let activeTab = "all";
    let openSections = new Set(["blogs", "video-campaign", "audio-campaign", "image-campaign", "keywords", "edited-videos"]);
    let es = null;
    let baseElapsed = 0;
    let baseFetchTs = Date.now();
    let hasRunningTask = false;
    let previewRegistry = [];

    function setPanelIfChanged(elId, hashKey, rawData, renderFn) {
      const nextHash = JSON.stringify(rawData);
      if (panelHashes[hashKey] === nextHash) return false;
      panelHashes[hashKey] = nextHash;
      const el = document.getElementById(elId);
      if (el) el.innerHTML = renderFn();
      return true;
    }

    function regItem(item) {
      const idx = previewRegistry.length;
      previewRegistry.push(item);
      return idx;
    }
    function filterByPath(p) {
      activeTab = "all";
      const inp = document.getElementById("fileFilter");
      inp.value = p || "";
      if (lastPayload) renderSections(lastPayload);
      document.getElementById("sectionsList").scrollIntoView({ behavior: "smooth", block: "start" });
    }

    function fmtTime(sec) {
      sec = Math.max(0, Math.round(Number(sec || 0)));
      if (sec < 60) return sec + "s";
      const h = Math.floor(sec / 3600);
      const m = Math.floor((sec % 3600) / 60);
      const s = sec % 60;
      return h ? (h + "h " + m + "m " + s + "s") : (m + "m " + s + "s");
    }
    function fmtBytes(b) {
      b = Number(b || 0);
      if (b < 1024) return b + " B";
      if (b < 1024 * 1024) return (b / 1024).toFixed(1) + " KB";
      return (b / (1024 * 1024)).toFixed(2) + " MB";
    }
    function esc(s) {
      return String(s || "").replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
    }
    function showToast(msg) {
      const t = document.getElementById("toast");
      t.textContent = msg;
      t.classList.add("show");
      setTimeout(() => t.classList.remove("show"), 1800);
    }
    async function copyPath(p) {
      if (!p) return;
      try {
        await navigator.clipboard.writeText(p);
        showToast("Copied local path: " + p);
      } catch {
        showToast(p);
      }
    }
    async function openPreview(title, localPath, viewerUrl, kind) {
      document.getElementById("modalTitle").textContent = title || "Local File";
      document.getElementById("modalPath").textContent = localPath || "";
      document.getElementById("modalRawLink").href = viewerUrl || "#";
      document.getElementById("modalCopyBtn").onclick = () => copyPath(localPath);
      const body = document.getElementById("modalBody");
      body.innerHTML = `<div class="sub">Loading ${esc(localPath)}...</div>`;
      document.getElementById("modalBg").classList.add("open");

      if (kind === "image") {
        body.innerHTML = `<img src="${esc(viewerUrl)}" alt="${esc(title)}" />`;
      } else if (kind === "video") {
        body.innerHTML = `<video src="${esc(viewerUrl)}" controls autoplay style="width:100%;max-height:66vh;border-radius:12px"></video>`;
      } else if (kind === "audio") {
        body.innerHTML = `<audio src="${esc(viewerUrl)}" controls style="width:100%"></audio>`;
      } else {
        const res = await fetch(viewerUrl);
        const txt = await res.text();
        body.innerHTML = `<pre>${esc(txt)}</pre>`;
      }
    }
    document.getElementById("modalCloseBtn").onclick = () => document.getElementById("modalBg").classList.remove("open");
    document.getElementById("modalBg").onclick = (e) => {
      if (e.target.id === "modalBg") document.getElementById("modalBg").classList.remove("open");
    };
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") document.getElementById("modalBg").classList.remove("open");
    });

    function buildSecFilesHtml(sec, matched) {
      return matched.length
        ? matched.map(f => {
            const idx = regItem({ title: f.name, localPath: f.local_path, viewerUrl: f.viewer_url, kind: f.kind });
            return `
          <div class="file-row">
            <div class="file-left">
              <div style="font-weight:500">${esc(f.name)}</div>
              <div class="mono-path">${esc(f.local_path)}</div>
              <div class="sub">${esc(f.kind)} • ${fmtBytes(f.size_bytes)} • ${esc(f.modified_at)}</div>
            </div>
            <div class="file-actions">
              <button class="btn btn-gold js-preview" data-idx="${idx}">Preview</button>
              <a class="btn" href="${esc(f.viewer_url)}" target="_blank" rel="noopener">Open</a>
              <button class="btn js-copy" data-path="${esc(f.local_path)}">Copy Path</button>
            </div>
          </div>`;
          }).join("")
        : `<div class="sub" style="padding:6px 0">No matching files in this folder.</div>`;
    }

    function toggleSingleSection(secId) {
      if (!lastPayload) return;
      const sec = (lastPayload.sections || []).find(s => s.id === secId);
      const box = document.querySelector(`.sec-box[data-sec-box="${CSS.escape(secId)}"]`);
      if (!sec || !box) return;
      const q = (document.getElementById("fileFilter").value || "").trim().toLowerCase();
      const matched = q ? (sec.files || []).filter(f => (f.local_path + " " + f.name).toLowerCase().includes(q)) : (sec.files || []);
      const willOpen = !openSections.has(secId);
      if (willOpen) {
        openSections.add(secId);
        box.classList.add("is-open");
        if (!box.querySelector(".sec-files")) {
          const div = document.createElement("div");
          div.className = "sec-files";
          div.innerHTML = buildSecFilesHtml(sec, matched);
          box.appendChild(div);
        }
      } else {
        openSections.delete(secId);
        box.classList.remove("is-open");
        const oldFiles = box.querySelector(".sec-files");
        if (oldFiles) oldFiles.remove();
      }
    }

    function renderSections(d, forceRender = false) {
      const q = (document.getElementById("fileFilter").value || "").trim().toLowerCase();
      const secs = d.sections || [];
      const tabKey = JSON.stringify({ activeTab, counts: secs.map(s => [s.id, s.count]) });
      if (forceRender || panelHashes.secTabs !== tabKey) {
        panelHashes.secTabs = tabKey;
        const tabItems = [{ id: "all", label: "All Sections" }].concat(
          secs.map(s => ({ id: s.id, label: `${s.title.split("(")[0].trim()} (${s.count || 0})` }))
        );
        document.getElementById("secTabs").innerHTML = tabItems.map(t =>
          `<button class="tab-pill ${activeTab === t.id ? "active" : ""}" data-tab="${esc(t.id)}">${esc(t.label)}</button>`
        ).join("");
        document.querySelectorAll(".tab-pill").forEach(btn => {
          btn.onclick = () => {
            activeTab = btn.getAttribute("data-tab");
            if (activeTab !== "all") openSections.add(activeTab);
            if (lastPayload) renderSections(lastPayload, true);
          };
        });
      }

      const secKey = JSON.stringify({ q, activeTab, open: Array.from(openSections).sort(), secs });
      if (!forceRender && panelHashes.sections === secKey) return;
      panelHashes.sections = secKey;

      const visibleSecs = activeTab === "all" ? secs : secs.filter(s => s.id === activeTab);
      const html = visibleSecs.map(sec => {
        const matched = q
          ? (sec.files || []).filter(f => (f.local_path + " " + f.name).toLowerCase().includes(q))
          : (sec.files || []);
        const isOpen = (activeTab !== "all") || (q ? matched.length > 0 : openSections.has(sec.id));
        return `
          <div class="sec-box ${isOpen ? "is-open" : ""}" data-sec-box="${esc(sec.id)}">
            <div class="sec-head" data-sec="${esc(sec.id)}">
              <div>
                <div style="font-weight:600;font-size:13.5px">${esc(sec.title)} <span class="pill PENDING" style="margin-left:6px">${matched.length}</span></div>
                <div class="mono-path">${esc(sec.local_path)}</div>
              </div>
              <div class="file-actions">
                <button class="btn js-copy" data-path="${esc(sec.local_path)}">Copy Folder Path</button>
                <span class="chev-badge" aria-hidden="true">
                  <svg viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z" clip-rule="evenodd"/></svg>
                </span>
              </div>
            </div>
            ${isOpen ? `<div class="sec-files">${buildSecFilesHtml(sec, matched)}</div>` : ""}
          </div>`;
      }).join("");
      document.getElementById("sectionsList").innerHTML = html;
      document.querySelectorAll(".sec-head").forEach(el => {
        el.onclick = (e) => {
          if (e.target.closest(".js-copy")) return;
          toggleSingleSection(el.getAttribute("data-sec"));
        };
      });
    }

    function applyState(d, flash = false) {
      if (d.signature && d.signature === lastSig && lastPayload && lastPayload.brand && d.brand && lastPayload.brand.brand_id === d.brand.brand_id) {
        document.getElementById("updatedSub").textContent = "Live disk sync: " + (d.generated_at || "") + " • Workspace: " + (d.workspace || "");
        return;
      }
      lastSig = d.signature || "";
      lastPayload = d;
      if (d.brand) {
        currentBrand = d.brand.brand_id;
        document.getElementById("brandAvatar").textContent = (d.brand.brand_name || "M").slice(0, 1).toUpperCase();
        document.getElementById("brandTitle").textContent = d.brand.brand_name + " — Marketing OS";
        document.getElementById("wsSub").textContent = (d.brand.industry || "Brand Workspace") + (d.brand.website_url ? (" • " + d.brand.website_url) : "");
        document.getElementById("brandPathSub").innerHTML = `Local Brand Path: <b>${esc(d.brand.local_path)}</b>`;
        document.getElementById("copyBrandBtn").setAttribute("data-path", d.brand.local_path || "");
      } else {
        document.getElementById("wsSub").textContent = d.workspace || "";
        document.getElementById("copyBrandBtn").setAttribute("data-path", d.workspace || "");
      }

      const brands = d.brands || [];
      const activeBrandObj = brands.find(b => b.brand_id === currentBrand) || d.brand;
      document.getElementById("brandDdDot").textContent = ((activeBrandObj && activeBrandObj.brand_name) || "B").slice(0, 1).toUpperCase();
      document.getElementById("brandDdLabel").textContent = (activeBrandObj && activeBrandObj.brand_name) || "No brands";
      setPanelIfChanged("brandDdMenu", "brands", { currentBrand, brands }, () =>
        brands.length
          ? brands.map(b => {
              const isSel = b.brand_id === currentBrand;
              return `
              <button type="button" class="clay-dd-item ${isSel ? "active" : ""}" role="option" aria-selected="${isSel}" data-brand="${esc(b.brand_id)}">
                <div style="min-width:0;flex:1">
                  <div style="font-weight:600;font-size:13px">${esc(b.brand_name)}</div>
                  <div class="mono-path" style="font-size:10px;margin-top:2px">${esc(b.local_path)}</div>
                </div>
                ${isSel ? `<span class="clay-dd-check"></span>` : ""}
              </button>`;
            }).join("")
          : `<div class="sub" style="padding:8px 10px">No brands created yet</div>`
      );

      const s = d.summary || {};
      baseElapsed = Number(s.elapsed_seconds || 0);
      baseFetchTs = Date.now();
      hasRunningTask = Number(s.running || 0) > 0;

      document.getElementById("pctText").textContent = (s.progress_pct || 0) + "%";
      document.getElementById("barFill").style.width = (s.progress_pct || 0) + "%";
      document.getElementById("updatedSub").textContent = "Live disk sync: " + (d.generated_at || "") + " • Workspace: " + (d.workspace || "");
      if (flash && panelHashes._flashedSig && panelHashes._flashedSig !== lastSig) {
        const pc = document.getElementById("progressCard");
        pc.classList.remove("updated");
        void pc.offsetWidth;
        pc.classList.add("updated");
      }
      panelHashes._flashedSig = lastSig;

      document.getElementById("kDone").textContent = s.done || 0;
      document.getElementById("kTotal").textContent = "of " + (s.total_tasks || 0) + " tasks";
      document.getElementById("kRun").textContent = (s.running || 0) + (s.waiting || 0);
      document.getElementById("kPend").textContent = (s.pending || 0) + " pending • " + (s.waiting || 0) + " approval";
      document.getElementById("kProb").textContent = s.problems || 0;
      document.getElementById("kTime").textContent = fmtTime(baseElapsed);
      document.getElementById("kEta").textContent = "ETA: " + fmtTime(s.eta_seconds) + " remaining";
      document.getElementById("taskCountNote").textContent = (s.total_tasks || 0) + " tasks";
      document.getElementById("fileTotalNote").textContent = (s.total_files || 0) + " real local files";

      const h = d.health || {};
      const dims = h.dimensions || {};
      document.getElementById("healthBadge").textContent = "Health: " + (h.health_score ?? "—") + "/100 (Grade " + (h.grade || "?") + ")";
      const dimLabels = [
        ["provenance", "Provenance"],
        ["security_and_isolation", "Isolation & Security"],
        ["schema_integrity", "Schema Integrity"],
        ["approval_governance", "Approval Gates"],
        ["editorial_quality", "Editorial Quality"],
        ["workflow_readiness", "Workflow Coverage"],
      ];
      setPanelIfChanged("healthGrid", "healthGrid", dims, () =>
        dimLabels.map(([k, lbl]) => {
          const val = Number(dims[k] ?? 0);
          return `
            <div class="dim-card">
              <div class="dim-top"><span>${esc(lbl)}</span><b style="color:${val >= 85 ? 'var(--green)' : val >= 65 ? 'var(--gold-soft)' : 'var(--amber)'}">${val}%</b></div>
              <div class="dim-bar"><div class="dim-fill" style="width:${val}%"></div></div>
            </div>`;
        }).join("")
      );
      document.getElementById("healthRecs").innerHTML = (h.recommendations || []).map(r => "• " + esc(r)).join(" &nbsp;|&nbsp; ");

      setPanelIfChanged("stages", "stages", d.stages || [], () =>
        (d.stages || []).map(st =>
          `<div class="stage ${esc(st.state)}"><div class="s-icon"></div><div>${esc(st.name)}</div></div>`
        ).join("")
      );

      setPanelIfChanged("taskList", "tasks", d.tasks || [], () =>
        (d.tasks || []).length
          ? d.tasks.map(t => {
            const idx = t.output_viewer_url ? regItem({ title: t.task_id, localPath: t.output_local_path, viewerUrl: t.output_viewer_url, kind: "text" }) : -1;
            return `
            <div class="row">
              <div style="min-width:0;flex:1">
                <div style="font-weight:500">${esc(t.objective || t.task_id)}</div>
                <div class="sub">${esc(t.task_id)} • ${esc(t.agent)} • ${fmtTime(t.elapsed_seconds)}</div>
                ${t.output_local_path ? `<div class="mono-path" style="margin-top:3px">${esc(t.output_local_path)}</div>` : ""}
              </div>
              <div style="display:flex;flex-direction:column;align-items:flex-end;gap:5px">
                <span class="pill ${esc(t.status)}">${esc(t.status)}</span>
                ${t.output_viewer_url
                  ? `<button class="btn btn-gold js-preview" data-idx="${idx}">View File</button>`
                  : (t.output_local_path ? `<button class="btn js-filter" data-path="${esc(t.output_local_path)}">Show Folder</button>` : "")}
              </div>
            </div>`;
          }).join("")
          : `<div class="sub">No campaign tasks registered yet. Run /campaign to start tracked tasks.</div>`
      );

      setPanelIfChanged("probList", "problems", d.problems || [], () =>
        (d.problems || []).length
          ? d.problems.map(p => {
            const idx = p.viewer_url ? regItem({ title: p.title, localPath: p.local_path, viewerUrl: p.viewer_url, kind: "text" }) : -1;
            return `
            <div class="prob ${esc(p.severity)}">
              <div class="prob-title">${esc(p.title)}</div>
              <div style="color:var(--muted)">${esc(p.detail)}</div>
              ${p.local_path ? `<div class="mono-path" style="margin-top:4px">${esc(p.local_path)}</div>` : ""}
              ${p.viewer_url ? `<div style="margin-top:5px"><button class="btn js-preview" data-idx="${idx}">Open File</button></div>` : ""}
            </div>`;
          }).join("")
          : `<div class="prob info"><div class="prob-title">All clear</div><div style="color:var(--muted)">No errors or blockers detected.</div></div>`
      );

      const c = d.counts || {};
      setPanelIfChanged("countChips", "counts", c, () => [
        ["Competitors", c.competitors],
        ["Keywords", c.keywords],
        ["Meta Ads", c.meta_ads],
        ["Quora Approved", c.quora_approved],
        ["Blogs", c.blogs],
        ["Motion Icons", c.motion_icons],
        ["Final Assets", c.final_assets],
      ].map(([k, v]) => `<div class="chip"><b>${v || 0}</b> ${esc(k)}</div>`).join(""));

      const gal = d.gallery || [];
      document.getElementById("galleryCount").textContent = gal.length + " unique local media files";
      setPanelIfChanged("galleryGrid", "gallery", gal, () =>
        gal.length
          ? gal.map(g => {
            const idx = regItem({ title: g.name, localPath: g.local_path, viewerUrl: g.viewer_url, kind: g.kind });
            const locCount = (g.locations || []).length;
            return `
            <div class="media-card">
              <div class="media-thumb js-preview" data-idx="${idx}">
                ${g.kind === "image"
                  ? `<img src="${esc(g.viewer_url)}" alt="${esc(g.name)}" loading="lazy" />`
                  : `<div class="sub">${esc(g.kind.toUpperCase())}</div>`}
              </div>
              <div class="media-meta">
                <div style="display:flex;align-items:center;justify-content:space-between;gap:6px">
                  <div style="font-size:12px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(g.name)}</div>
                  ${locCount > 1 ? `<span class="pill PENDING" style="font-size:9.5px;padding:2px 6px" title="${esc((g.locations || []).join('\n'))}">${locCount} copies</span>` : ""}
                </div>
                <div class="mono-path" style="font-size:10px;max-height:28px;overflow:hidden">${esc(g.local_path)}</div>
                <div class="file-actions">
                  <a class="btn" href="${esc(g.viewer_url)}" target="_blank" rel="noopener">Open</a>
                  <button class="btn js-copy" data-path="${esc(g.local_path)}">Copy</button>
                </div>
              </div>
            </div>`;
          }).join("")
          : `<div class="sub">No images/videos/audio files in this brand yet.</div>`
      );

      renderSections(d);

      const act = d.activity || [];
      setPanelIfChanged("activityList", "activity", act, () =>
        act.length
          ? act.map(a => {
            const idx = a.viewer_url ? regItem({ title: a.source, localPath: a.local_path, viewerUrl: a.viewer_url, kind: "text" }) : -1;
            return `
            <div class="row">
              <div style="min-width:0;flex:1">
                <div><b>${esc(a.event)}</b> <span class="sub">• ${esc(a.source)} • ${esc(a.timestamp)}</span></div>
                <div class="sub">${esc(a.detail)}</div>
                <div class="mono-path">${esc(a.local_path)}</div>
              </div>
              ${a.viewer_url ? `<button class="btn js-preview" data-idx="${idx}">View Log</button>` : ""}
            </div>`;
          }).join("")
          : `<div class="sub">No workspace log events recorded yet.</div>`
      );
    }

    async function refresh() {
      try {
        const q = currentBrand ? ("?brand=" + encodeURIComponent(currentBrand)) : "";
        const res = await fetch("/api/status" + q);
        if (!res.ok) return;
        const d = await res.json();
        applyState(d, false);
      } catch {
        document.getElementById("liveText").textContent = "RECONNECTING...";
      }
    }

    function connectSSE() {
      if (es) es.close();
      const q = currentBrand ? ("?brand=" + encodeURIComponent(currentBrand)) : "";
      es = new EventSource("/api/events" + q);
      es.onopen = () => { sseConnected = true; };
      es.addEventListener("state", (ev) => {
        sseConnected = true;
        try {
          const data = JSON.parse(ev.data);
          applyState(data, true);
          document.getElementById("liveText").textContent = "LIVE SSE (REAL DISK)";
        } catch {}
      });
      es.onerror = () => {
        sseConnected = false;
        document.getElementById("liveText").textContent = "RECONNECTING...";
      };
    }

    const brandDd = document.getElementById("brandDropdown");
    const brandTrigger = document.getElementById("brandDdTrigger");
    brandTrigger.addEventListener("click", (e) => {
      e.stopPropagation();
      const isOpen = brandDd.classList.toggle("open");
      brandTrigger.setAttribute("aria-expanded", String(isOpen));
    });
    document.getElementById("brandDdMenu").addEventListener("click", (e) => {
      const item = e.target.closest(".clay-dd-item");
      if (!item) return;
      const nextBrand = item.getAttribute("data-brand");
      brandDd.classList.remove("open");
      brandTrigger.setAttribute("aria-expanded", "false");
      if (nextBrand && nextBrand !== currentBrand) {
        currentBrand = nextBrand;
        fetch("/api/brand/select", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({brand_id: nextBrand}),
        }).catch(() => {});
        refresh();
        connectSSE();
      }
    });
    document.getElementById("detectRefsBtn").addEventListener("click", async () => {
      if (!currentBrand) return;
      const res = await fetch("/api/references/detect", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({brand_id: currentBrand, workflow: "all"}),
      });
      const r = await res.json();
      showToast(r.needs_auto_research ? ("Gaps detected: " + (r.missing_items || []).length + " workflow(s)") : "All 5 workflow references verified!");
      refresh();
    });
    document.getElementById("exportBriefBtn").addEventListener("click", async () => {
      if (!currentBrand) return;
      const res = await fetch("/api/brief/export", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({brand_id: currentBrand}),
      });
      const r = await res.json();
      showToast("Saved brief: " + (r.md_path || ""));
      await refresh();
      if (r.md_path) {
        openPreview("executive-brief.md", r.md_path, "/local-file?path=" + encodeURIComponent(r.md_path), "text");
      }
    });
    document.addEventListener("click", (e) => {
      if (!e.target.closest("#brandDropdown")) {
        brandDd.classList.remove("open");
        brandTrigger.setAttribute("aria-expanded", "false");
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        brandDd.classList.remove("open");
        brandTrigger.setAttribute("aria-expanded", "false");
      }
    });
    document.getElementById("expandAllBtn").addEventListener("click", () => {
      if (lastPayload && lastPayload.sections) {
        lastPayload.sections.forEach(s => openSections.add(s.id));
        renderSections(lastPayload);
      }
    });
    document.getElementById("collapseAllBtn").addEventListener("click", () => {
      openSections.clear();
      activeTab = "all";
      if (lastPayload) renderSections(lastPayload);
    });
    document.getElementById("fileFilter").addEventListener("input", () => {
      if (lastPayload) renderSections(lastPayload);
    });

    document.addEventListener("click", (e) => {
      const cp = e.target.closest(".js-copy");
      if (cp) {
        e.stopPropagation();
        copyPath(cp.getAttribute("data-path"));
        return;
      }
      const flt = e.target.closest(".js-filter");
      if (flt) {
        filterByPath(flt.getAttribute("data-path"));
        return;
      }
      const pv = e.target.closest(".js-preview");
      if (pv) {
        const item = previewRegistry[Number(pv.getAttribute("data-idx"))];
        if (item) openPreview(item.title, item.localPath, item.viewerUrl, item.kind);
      }
    });

    // Live 1s clock ticker ONLY when a task is genuinely RUNNING on disk
    setInterval(() => {
      if (hasRunningTask) {
        const extra = Math.floor((Date.now() - baseFetchTs) / 1000);
        document.getElementById("kTime").textContent = fmtTime(baseElapsed + extra);
      }
    }, 1000);

    refresh().then(connectSSE);
    setInterval(() => { if (!sseConnected) refresh(); }, 5000);
  </script>
</body>
</html>
"""


def make_handler(workspace_root: str | Path | None = None):
    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)

            if parsed.path == "/api/status":
                brand = qs.get("brand", [None])[0]
                payload = build_dashboard_state(workspace_root=workspace_root, brand_id=brand)
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/api/events":
                brand = qs.get("brand", [None])[0]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                last_sig = ""
                last_ping = time.monotonic()
                try:
                    while True:
                        sig = workspace_signature(workspace_root)
                        if sig != last_sig:
                            last_sig = sig
                            payload = build_dashboard_state(workspace_root=workspace_root, brand_id=brand)
                            chunk = f"event: state\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
                            self.wfile.write(chunk)
                            self.wfile.flush()
                            last_ping = time.monotonic()
                        elif time.monotonic() - last_ping >= 10.0:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                            last_ping = time.monotonic()
                        time.sleep(0.6)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

            if parsed.path == "/local-file":
                raw_path = qs.get("path", [""])[0]
                root = resolve_dashboard_workspace(workspace_root)
                target = _safe_resolve_local_file(root, raw_path)
                if target is None:
                    self.send_response(403)
                    self.end_headers()
                    return
                if not target.exists() or not target.is_file():
                    self.send_response(404)
                    self.end_headers()
                    return

                ctype, _ = mimetypes.guess_type(str(target))
                if not ctype or target.suffix.lower() in {".md", ".jsonl", ".ps1", ".srt", ".ass", ".csv"}:
                    ctype = "text/plain; charset=utf-8" if target.suffix.lower() not in {".html"} else "text/html; charset=utf-8"
                data = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if parsed.path in ("/", "/index.html"):
                body = DASHBOARD_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw_body = self.rfile.read(min(length, 65536)) if length > 0 else b"{}"
            try:
                body_json = json.loads(raw_body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                body_json = {}

            root = resolve_dashboard_workspace(workspace_root)
            try:
                if parsed.path == "/api/brand/select":
                    wm = _load_mod("workspace_manager", "asset-manager/workspace_manager.py")
                    res = wm.select_brand(body_json.get("brand_id", ""), workspace_root=root)
                elif parsed.path == "/api/references/detect":
                    re_eng = _load_mod("reference_engine", "research-utils/reference_engine.py")
                    res = re_eng.detect_missing_references(
                        body_json.get("brand_id", ""),
                        body_json.get("workflow", "all"),
                        workspace_root=root,
                    )
                elif parsed.path == "/api/brief/export":
                    ag = _load_mod("agency", "agency.py")
                    res = ag.export_executive_brief(body_json.get("brand_id", ""), workspace_root=root)
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
            except Exception as exc:
                err = json.dumps({"error": str(exc)}).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
                return

            payload = json.dumps(res, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return DashboardHandler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run localhost status dashboard for Autonomous Marketing Agency.")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    ws = resolve_dashboard_workspace(args.workspace)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(ws))
    print(f"Marketing Agency Dashboard running at http://{args.host}:{args.port}/ (workspace={ws})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
