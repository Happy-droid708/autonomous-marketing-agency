"""Minimalistic animated localhost status dashboard for Autonomous AI Marketing Agency."""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import mimetypes
import os
import shutil
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

_BRAND_WRITE_LOCK = threading.Lock()

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import file_lock, find_binary, read_json, resolve_brand_dir, resolve_workspace, slugify, utc_now_iso, write_json_atomic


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


def _resolve_task_output(root: Path, brand_dir: Path, chosen_id: str, expected: str, *, campaign_id: str | None = None) -> dict[str, Any]:
    """Resolve a task's expected_output string into an actual local path when present."""
    if not expected:
        return {"output_local_path": None, "output_exists": False, "output_is_dir": False, "output_viewer_url": None}

    raw = expected.strip().replace("\\", "/")
    has_glob = "*" in raw
    trimmed = raw.split("*")[0].rstrip("/") if has_glob else raw.rstrip("/")

    candidates: list[Path] = []
    if campaign_id:
        candidates.append(brand_dir / "campaigns" / campaign_id / trimmed)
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
                        try:
                            dlq_records.append({"_path": dlq_path, **json.loads(line)})
                        except json.JSONDecodeError:
                            continue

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
        t_out = _resolve_task_output(root, brand_dir, chosen_id, ft.get("expected_output", ""), campaign_id=ft.get("campaign_id"))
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

    if not find_binary("ffmpeg"):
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
            "my-references",
            "My References (User-Supplied Drops)",
            brand_dir / "references" / "user-supplied",
            [brand_dir / "references" / "user-supplied"],
        ),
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
                            "section_id": sid,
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

    all_collected_by_path: dict[str, dict[str, Any]] = {}
    for sec in sections:
        for f in sec["files"]:
            all_collected_by_path.setdefault(f["local_path"], f)

    def _task_related_files(t: dict[str, Any], out_info: dict[str, Any]) -> list[dict[str, Any]]:
        matched: dict[str, dict[str, Any]] = {}
        out_p = out_info.get("output_local_path")
        if out_p:
            p_obj = Path(out_p)
            if p_obj.is_dir():
                for f in _collect_files(root, [p_obj]):
                    matched[f["local_path"]] = f
            elif p_obj.is_file():
                for f in _collect_files(root, [p_obj]):
                    matched[f["local_path"]] = f
        tid = (t.get("task_id") or "").lower()
        phase = (t.get("phase") or "").lower()
        svc = (t.get("service_key") or "").lower()
        prefix_hints: list[Path] = []
        if "market" in tid:
            prefix_hints.extend([brand_dir / "intelligence" / "markets"])
        if "competitor" in tid:
            prefix_hints.extend([brand_dir / "intelligence" / "competitors", brand_dir / "references" / "competitors"])
        if phase == "seo" or "keyword" in tid:
            prefix_hints.extend([brand_dir / "intelligence" / "keywords", brand_dir / "intelligence" / "seo-reports", brand_dir / "keywords"])
        if svc == "meta_ads" or "meta" in tid:
            prefix_hints.extend([brand_dir / "meta-ads-library"])
        if svc == "quora" or "quora" in tid or phase == "community":
            prefix_hints.extend([brand_dir / "quora-marketing" / "approved-answers", brand_dir / "quora-marketing" / "answer-drafts"])
        if phase == "creative" or "creative" in tid:
            prefix_hints.extend([brand_dir / "approved-assets", *[c / "final" for c in camp_dirs], *[c / "prompts" for c in camp_dirs]])
        if phase == "quality" or "qa" in tid:
            prefix_hints.extend([c / "quality-reports" for c in camp_dirs])
        for f in _collect_files(root, prefix_hints):
            matched.setdefault(f["local_path"], f)
        return list(matched.values())[:40]

    raw_exec_rows = _read_jsonl_tail(exec_log, limit=120)
    formatted_tasks: list[dict[str, Any]] = []
    total_cost_usd = 0.0
    total_api_calls = 0
    total_gen_attempts = 0
    for t in all_tasks:
        out_info = _resolve_task_output(root, brand_dir, chosen_id, t.get("expected_output", ""), campaign_id=t.get("campaign_id"))
        tid = t.get("task_id")
        rel_files = _task_related_files(t, out_info)
        rel_act = [
            {
                "timestamp": r.get("timestamp", ""),
                "event": r.get("event", ""),
                "detail": " • ".join(str(v) for k, v in r.items() if k not in {"timestamp", "event", "task_id"} and v is not None),
            }
            for r in raw_exec_rows
            if r.get("task_id") == tid
        ]
        u_metrics = t.get("usage_metrics") or {}
        t_cost = float(u_metrics.get("estimated_cost_usd", 0.0) or 0.0)
        total_cost_usd += t_cost
        total_api_calls += int(u_metrics.get("api_calls", 0) or 0)
        total_gen_attempts += int(u_metrics.get("generation_attempts", 0) or 0)
        formatted_tasks.append({
            "task_id": tid,
            "campaign_id": t.get("campaign_id"),
            "phase": t.get("phase"),
            "agent": t.get("assigned_agent"),
            "model_tier": t.get("model_tier", "standard"),
            "service_key": t.get("service_key"),
            "dependencies": t.get("dependencies") or [],
            "status": t.get("status"),
            "retry_count": t.get("retry_count", 0),
            "max_retries": t.get("max_retries", 2),
            "error_class": t.get("error_class"),
            "objective": t.get("objective"),
            "expected_output": t.get("expected_output"),
            "completion_evidence": t.get("completion_evidence"),
            "usage_metrics": u_metrics,
            "estimated_cost_usd": round(t_cost, 4),
            "created_at": t.get("created_at"),
            "started_at": t.get("started_at"),
            "updated_at": t.get("updated_at"),
            "completed_at": t.get("completed_at"),
            "elapsed_seconds": round(_task_elapsed(t), 1),
            "error": t.get("error_details"),
            "related_files": rel_files,
            "related_activity": list(reversed(rel_act)),
            **out_info,
        })

    # Collect performance feedback/analytics and brand version history
    analytics_records: list[dict[str, Any]] = []
    if camp_root.exists():
        for c_dir in sorted(camp_root.iterdir()):
            fb = read_json(c_dir / "final" / "campaign-feedback.json")
            if fb:
                analytics_records.append(fb)
    hist_dir = brand_dir / "history"
    brand_versions = [
        {"name": p.name, "local_path": str(p.resolve()), "viewer_url": _local_url(p)}
        for p in sorted(hist_dir.glob("*.json"))
    ] if hist_dir.exists() else []

    clean_qa_reports = [
        {k: v for k, v in r.items() if k != "_path"}
        for r in sorted(qa_reports, key=lambda x: x.get("reviewed_at", ""), reverse=True)
    ]
    clean_dlq = [
        {k: v for k, v in d.items() if k != "_path"}
        for d in dlq_records
    ]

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

    character_pipelines: list[dict[str, Any]] = []
    prompt_pipelines: list[dict[str, Any]] = []
    if camp_root.exists():
        for c_dir in sorted(camp_root.iterdir()):
            if (c_dir / "references" / "character-identity-bible.json").exists():
                try:
                    from character_identity import get_character_pipeline_status
                    character_pipelines.append(get_character_pipeline_status(chosen_id, c_dir.name, workspace_root=root))
                except Exception:
                    pass
            pp_file = c_dir / "prompts" / "flow-pipeline" / "prompt-pipeline.json"
            if pp_file.exists():
                pp_data = read_json(pp_file)
                if pp_data and pp_data.get("brand_id") == chosen_id:
                    prompt_pipelines.append(pp_data)

    return {
        "workspace": str(root.resolve()),
        "signature": workspace_signature(root),
        "generated_at": utc_now_iso(),
        "server_epoch": now_dt.timestamp(),
        "character_pipelines": character_pipelines,
        "prompt_pipelines": prompt_pipelines,
        "brand": {
            "brand_id": brand_data.get("brand_id", chosen_id),
            "brand_name": brand_data.get("brand_name", chosen_id),
            "industry": brand_data.get("industry", ""),
            "website_url": brand_data.get("website_url", ""),
            "version": brand_data.get("version", 1),
            "reference_mode": brand_data.get("reference_mode", "auto"),
            "user_supplied_root": str((brand_dir / "references" / "user-supplied").resolve()),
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
            "estimated_cost_usd": round(total_cost_usd, 4),
        },
        "cost_summary": {
            "estimated_cost_usd": round(total_cost_usd, 4),
            "api_calls": total_api_calls,
            "generation_attempts": total_gen_attempts,
            "execution_seconds": round(elapsed_sec),
        },
        "campaigns": campaigns,
        "brand_versions": brand_versions,
        "memory": {
            "version": mem_data.get("version", 1),
            "positioning_notes": mem_data.get("positioning_notes") or [],
            "audience_segments": mem_data.get("audience_segments") or [],
            "approved_claims": mem_data.get("approved_claims") or [],
            "prohibited_claims": mem_data.get("prohibited_claims") or [],
            "rejected_concepts": mem_data.get("rejected_concepts") or [],
            "pending_proposals": mem_data.get("pending_proposals") or [],
            "conflicts": mem_data.get("conflicts") or [],
            "performance_learnings": mem_data.get("performance_learnings") or [],
        },
        "qa_reports": clean_qa_reports,
        "analytics": analytics_records,
        "dlq": clean_dlq,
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
  <title>Autonomous Marketing Agency — Single-Screen OS</title>
  <style>
    :root {
      --bg: #04070e;
      --clay: #0c1220;
      --clay-hi: #0f1627;
      --clay-well: #060913;
      --border: rgba(148,163,184,0.04);
      --text: #e6eaf2;
      --muted: #7f8a9e;
      --gold: #c6a446;
      --gold-soft: #d6b865;
      --green: #38a169;
      --blue: #469cc7;
      --amber: #cc8a29;
      --red: #c95252;
      --shadow-clay:
        9px 13px 26px rgba(1, 2, 7, 0.78),
        -3px -3px 10px rgba(26, 37, 68, 0.08),
        inset 2px 2px 6px rgba(148, 163, 184, 0.025),
        inset -4px -5px 13px rgba(1, 2, 7, 0.72);
      --shadow-clay-sm:
        5px 7px 14px rgba(1, 2, 7, 0.68),
        -2px -2px 7px rgba(26, 37, 68, 0.07),
        inset 1px 1px 4px rgba(148, 163, 184, 0.022),
        inset -3px -4px 9px rgba(1, 2, 7, 0.66);
      --shadow-inset:
        inset 4px 4px 10px rgba(1, 2, 7, 0.85),
        inset -2px -2px 6px rgba(30, 42, 76, 0.09);
      --shadow-btn:
        4px 5px 10px rgba(1, 2, 7, 0.65),
        inset 1px 1px 3px rgba(148, 163, 184, 0.025),
        inset -2px -3px 6px rgba(1, 2, 7, 0.64);
    }
    * { box-sizing: border-box; }
    *::-webkit-scrollbar { width: 7px; height: 7px; }
    *::-webkit-scrollbar-track { background: var(--clay-well); border-radius: 999px; }
    *::-webkit-scrollbar-thumb { background: #182138; border-radius: 999px; }
    body {
      margin: 0;
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      height: 100vh;
      overflow: hidden;
      font-variant-numeric: tabular-nums;
      -webkit-font-smoothing: antialiased;
    }
    .shell {
      display: flex;
      height: 100vh;
      gap: 14px;
      padding: 14px;
    }
    .sidebar {
      width: 308px;
      flex-shrink: 0;
      height: 100%;
      background: var(--clay);
      border: 1px solid var(--border);
      border-radius: 24px;
      box-shadow: var(--shadow-clay);
      display: flex;
      flex-direction: column;
      padding: 14px;
      gap: 11px;
      position: relative;
      z-index: 30;
    }
    .main-pane {
      flex: 1;
      min-width: 0;
      height: 100%;
      display: flex;
      flex-direction: column;
      gap: 12px;
      overflow: hidden;
    }
    @media (max-width: 960px) {
      body { height: auto; overflow: auto; }
      .shell { flex-direction: column; height: auto; }
      .sidebar { width: 100%; height: auto; }
      .main-pane { height: auto; overflow: visible; }
    }
    @keyframes pulse {
      0% { box-shadow: 0 0 0 0 rgba(34,197,94,0.65); }
      70% { box-shadow: 0 0 0 8px rgba(34,197,94,0); }
      100% { box-shadow: 0 0 0 0 rgba(34,197,94,0); }
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    @keyframes fadeUp {
      from { opacity: 0; transform: translateY(5px); }
      to { opacity: 1; transform: translateY(0); }
    }
    .sub { font-size: 11.5px; color: var(--muted); }
    .mono-path {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 11px; color: #9fb0cc; word-break: break-all;
    }
    .btn {
      background: var(--clay-hi);
      color: var(--text); border: 1px solid var(--border); box-shadow: var(--shadow-btn);
      padding: 6px 10px; border-radius: 11px; font-size: 11px; font-weight: 500;
      cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; gap: 5px;
      transition: transform .15s ease, border-color .15s ease;
    }
    .btn:hover { transform: translateY(-1px); border-color: rgba(198,164,70,0.34); }
    .btn:active { transform: translateY(1px) scale(0.98); box-shadow: var(--shadow-inset); }
    .btn-gold {
      background: #1a1816;
      border-color: rgba(198,164,70,0.34); color: var(--gold-soft);
    }
    input[type="search"] {
      background: var(--clay-well); color: var(--text); border: 1px solid rgba(148,163,184,0.045);
      box-shadow: var(--shadow-inset); padding: 7px 12px; border-radius: 12px; font-size: 12px;
      outline: none; min-width: 175px;
    }
    input[type="search"]:focus { border-color: rgba(198,164,70,0.42); }

    /* Custom Ultra-Matte Clay Dropdown (Brand, Reference Category, Subfolder Filter) */
    .clay-dd { position: relative; }
    .clay-dd-trigger {
      width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 9px;
      padding: 8px 12px; border-radius: 14px; cursor: pointer;
      background: var(--clay-hi);
      color: var(--text); border: 1px solid var(--border);
      box-shadow: var(--shadow-clay-sm); font-size: 12.5px; font-weight: 600;
      transition: border-color .16s ease;
    }
    .clay-dd-trigger:hover { border-color: rgba(198,164,70,0.34); }
    .clay-dd.open .clay-dd-trigger { border-color: rgba(198,164,70,0.42); box-shadow: var(--shadow-inset); }
    .clay-dd-left { display: flex; align-items: center; gap: 8px; min-width: 0; }
    .clay-dd-dot {
      width: 24px; height: 24px; border-radius: 8px; flex-shrink: 0;
      background: #1a1816; border: 1px solid rgba(198,164,70,0.3); color: var(--gold-soft);
      font-size: 11px; font-weight: 800; display: flex; align-items: center; justify-content: center;
    }
    .dd-chevron { width: 15px; height: 15px; color: var(--muted); transition: transform .2s ease; flex-shrink: 0; }
    .clay-dd.open .dd-chevron { transform: rotate(180deg); color: var(--gold-soft); }
    .clay-dd-menu {
      position: absolute; left: 0; right: 0; top: calc(100% + 7px); min-width: 215px;
      background: var(--clay-hi);
      border: 1px solid rgba(148,163,184,0.06); border-radius: 16px;
      box-shadow: 0 18px 36px rgba(1,2,7,0.88), inset 1px 1px 4px rgba(148,163,184,0.025);
      padding: 6px; z-index: 70; max-height: 260px; overflow-y: auto;
      opacity: 0; transform: translateY(-5px) scale(0.98); pointer-events: none;
      transition: opacity .15s ease, transform .17s ease;
    }
    .clay-dd.open .clay-dd-menu { opacity: 1; transform: translateY(0) scale(1); pointer-events: auto; }
    .clay-dd-item {
      width: 100%; text-align: left; border: 1px solid transparent; background: transparent;
      color: var(--text); padding: 8px 10px; border-radius: 11px; cursor: pointer;
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
    }
    .clay-dd-item:hover { background: rgba(148,163,184,0.04); }
    .clay-dd-item.active { background: var(--clay-well); border-color: rgba(198,164,70,0.28); box-shadow: var(--shadow-inset); }
    .clay-dd-check { width: 7px; height: 7px; border-radius: 999px; background: var(--gold-soft); flex-shrink: 0; }

    .sb-stats {
      background: var(--clay-well); border-radius: 16px; padding: 10px 12px;
      box-shadow: var(--shadow-inset); border: 1px solid rgba(255,255,255,0.035);
    }
    .sb-top-row { display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 7px; }
    .live-badge {
      display: inline-flex; align-items: center; gap: 6px; font-size: 10.5px; font-weight: 700; color: #4ade80;
    }
    .live-dot { width: 7px; height: 7px; border-radius: 999px; background: var(--green); animation: pulse 2s infinite; }
    .bar-bg { height: 9px; border-radius: 999px; background: #04070f; padding: 2px; overflow: hidden; }
    .bar-fill {
      height: 100%; border-radius: 999px; width: 0%;
      background: linear-gradient(90deg, #b89428, var(--gold-soft), var(--green));
      transition: width .45s ease;
    }
    .sb-mini-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin-top: 8px; text-align: center; font-size: 11px; }
    .sb-mini b { display: block; font-size: 13px; }

    .sb-nav {
      flex: 1; min-height: 0; overflow-y: auto; padding-right: 3px;
      display: flex; flex-direction: column; gap: 10px;
    }
    .sb-group-btn {
      width: 100%; background: transparent; border: none; cursor: pointer;
      display: flex; align-items: center; justify-content: space-between;
      font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em;
      color: var(--muted); padding: 3px 4px 5px;
    }
    .sb-group-btn:hover { color: var(--text); }
    .sb-group-btn svg { width: 13px; height: 13px; transition: transform .2s ease; }
    .sb-group-btn.collapsed svg { transform: rotate(-90deg); }
    .nav-item {
      width: 100%; text-align: left; border: 1px solid var(--border);
      background: var(--clay-hi);
      box-shadow: var(--shadow-clay-sm); color: var(--text);
      padding: 9px 11px; border-radius: 13px; cursor: pointer; margin-bottom: 6px;
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      transition: transform .14s ease, border-color .14s ease;
    }
    .nav-item:hover { transform: translateX(2px); border-color: rgba(198,164,70,0.28); }
    .nav-item.active {
      background: var(--clay-well); box-shadow: var(--shadow-inset);
      border-color: rgba(198,164,70,0.42);
    }
    .nav-left { display: flex; align-items: center; gap: 8px; min-width: 0; flex: 1; }
    .nav-title { font-size: 12px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .nav-sub { font-size: 10.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .st-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; background: #475569; }
    .st-dot.COMPLETED, .st-dot.done { background: var(--green); }
    .st-dot.RUNNING, .st-dot.running { border: 2px solid var(--blue); border-top-color: transparent; background: transparent; animation: spin .9s linear infinite; }
    .st-dot.WAITING_FOR_APPROVAL, .st-dot.waiting { background: var(--amber); animation: pulse 1.8s infinite; }
    .st-dot.FAILED, .st-dot.error { background: var(--red); }
    .st-dot.folder { background: var(--gold); opacity: 0.85; }
    .cnt-pill {
      font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 999px;
      background: rgba(148,163,184,0.07); color: #b7c3d8; flex-shrink: 0;
    }

    /* Right Single-Screen Workspace */
    .clay-card {
      background: var(--clay);
      border: 1px solid var(--border); border-radius: 22px;
      box-shadow: var(--shadow-clay); padding: 15px 18px;
      animation: fadeUp .22s ease;
    }
    .head-card {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; flex-shrink: 0;
    }
    .pill {
      font-size: 10.5px; padding: 4px 10px; border-radius: 999px; font-weight: 700; white-space: nowrap;
      box-shadow: var(--shadow-btn);
    }
    .pill.COMPLETED { background: #10251c; color: #5ec98c; border: 1px solid rgba(56,161,105,0.28); }
    .pill.RUNNING { background: #0d2130; color: #63bbe3; border: 1px solid rgba(70,156,199,0.3); }
    .pill.WAITING_FOR_APPROVAL { background: #261c0f; color: #e2aa54; border: 1px solid rgba(204,138,41,0.3); }
    .pill.FAILED { background: #281316; color: #e07676; border: 1px solid rgba(201,82,82,0.32); }
    .pill.PENDING, .pill.REQUIRES_REVIEW { background: #111828; color: #aeb9ce; border: 1px solid rgba(148,163,184,0.06); }

    .split-pane {
      flex: 1; min-height: 0;
      display: grid; grid-template-columns: 0.95fr 1.15fr; gap: 14px;
    }
    @media (max-width: 960px) { .split-pane { grid-template-columns: 1fr; } }
    .pane-col {
      background: var(--clay);
      border: 1px solid var(--border); border-radius: 22px; box-shadow: var(--shadow-clay);
      padding: 15px 16px; display: flex; flex-direction: column; min-height: 0; overflow: hidden;
    }
    .pane-scroll {
      flex: 1; min-height: 0; overflow-y: auto; padding-right: 4px;
    }
    .col-title {
      font-size: 11.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em;
      color: var(--muted); margin: 0 0 10px; display: flex; justify-content: space-between; align-items: center; gap: 8px;
    }
    .well-box {
      background: var(--clay-well); border: 1px solid rgba(255,255,255,0.035);
      box-shadow: var(--shadow-inset); border-radius: 15px; padding: 11px 13px; margin-bottom: 10px;
    }
    .meta-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 8px; margin-bottom: 10px; }
    .meta-tile {
      background: var(--clay-well); border-radius: 13px; padding: 9px 11px;
      box-shadow: var(--shadow-inset); border: 1px solid rgba(255,255,255,0.03);
    }
    .meta-tile .k { font-size: 10.5px; color: var(--muted); }
    .meta-tile .v { font-size: 12.5px; font-weight: 600; margin-top: 2px; word-break: break-word; }

    .f-item {
      display: flex; align-items: center; justify-content: space-between; gap: 9px;
      padding: 9px 11px; border-radius: 13px; margin-bottom: 7px; cursor: pointer;
      background: var(--clay-well); border: 1px solid rgba(255,255,255,0.035); box-shadow: var(--shadow-inset);
      transition: border-color .14s ease;
    }
    .f-item:hover { border-color: rgba(212,175,55,0.3); }
    .f-item.active { border-color: rgba(212,175,55,0.55); background: #0b1326; }
    .f-thumb {
      width: 40px; height: 40px; border-radius: 9px; background: #04070f; overflow: hidden;
      flex-shrink: 0; display: flex; align-items: center; justify-content: center; font-size: 10px; color: var(--muted);
    }
    .f-thumb img { width: 100%; height: 100%; object-fit: cover; }

    .preview-well {
      flex: 1; min-height: 0; overflow: auto; background: var(--clay-well);
      border-radius: 16px; box-shadow: var(--shadow-inset); padding: 14px;
      border: 1px solid rgba(255,255,255,0.04);
    }
    .preview-well pre {
      margin: 0; white-space: pre-wrap; word-break: break-word; font-size: 12px; line-height: 1.55;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; color: #dbe4f3;
    }
    .preview-well img {
      max-width: 100%; max-height: 100%; border-radius: 12px; display: block; margin: 0 auto;
      box-shadow: 0 12px 26px rgba(0,0,0,0.65);
    }

    /* Overview single-screen compact grid */
    .ov-scroll { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; padding-right: 3px; }
    .kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 11px; }
    @media (max-width: 780px) { .kpis { grid-template-columns: repeat(2, 1fr); } }
    .kpi {
      background: var(--clay);
      border: 1px solid var(--border); border-radius: 18px; box-shadow: var(--shadow-clay-sm); padding: 12px 14px;
    }
    .kpi-val { font-size: 22px; font-weight: 800; margin-top: 3px; }
    .stages { display: grid; grid-template-columns: repeat(5, 1fr); gap: 9px; }
    @media (max-width: 780px) { .stages { grid-template-columns: repeat(2, 1fr); } }
    .stage {
      padding: 9px 11px; border-radius: 14px; background: var(--clay-well); box-shadow: var(--shadow-inset);
      border: 1px solid var(--border); display: flex; align-items: center; gap: 8px; font-size: 12px; font-weight: 600;
    }
    .health-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; }
    @media (max-width: 780px) { .health-grid { grid-template-columns: repeat(2, 1fr); } }
    .dim-card {
      padding: 9px 11px; border-radius: 13px; background: var(--clay-well); box-shadow: var(--shadow-inset);
    }
    .dim-top { display: flex; justify-content: space-between; font-size: 11px; margin-bottom: 5px; }
    .dim-bar { height: 6px; border-radius: 999px; background: #03050b; overflow: hidden; }
    .dim-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--gold), var(--green)); }
    .gallery { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 11px; }
    .media-card {
      background: var(--clay-well); border: 1px solid var(--border); border-radius: 15px;
      box-shadow: var(--shadow-inset); padding: 7px; cursor: pointer;
    }
    .media-card:hover { border-color: rgba(198,164,70,0.38); }
    .media-thumb { height: 96px; border-radius: 10px; overflow: hidden; background: #03050b; margin-bottom: 6px; display: flex; align-items: center; justify-content: center; }
    .media-thumb img { width: 100%; height: 100%; object-fit: cover; }

    .prob { padding: 9px 12px; border-radius: 13px; margin-bottom: 7px; font-size: 12px; background: var(--clay-well); border-left: 3px solid var(--amber); box-shadow: var(--shadow-inset); }
    .prob.error { border-left-color: var(--red); }
    .prob.info { border-left-color: var(--blue); }
    .mode-switch {
      display: grid; grid-template-columns: 1fr 1fr; gap: 6px; padding: 5px;
      border-radius: 15px; background: var(--clay-well); box-shadow: var(--shadow-inset);
      border: 1px solid var(--border);
    }
    .mode-btn {
      border: 1px solid transparent; background: transparent; color: var(--muted);
      padding: 7px 8px; border-radius: 11px; font-size: 11px; font-weight: 700; cursor: pointer;
      transition: all .16s ease;
    }
    .mode-btn:hover { color: var(--text); }
    .mode-btn.active {
      background: #1a1816; color: var(--gold-soft);
      border-color: rgba(198,164,70,0.34); box-shadow: var(--shadow-btn);
    }
    .sr-only-input {
      position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none;
    }
    .upload-wrap {
      display: flex; flex-direction: column; gap: 8px;
      padding: 10px 12px; border-radius: 15px; background: var(--clay-well);
      border: 1px solid rgba(148,163,184,0.12); box-shadow: var(--shadow-inset); margin-bottom: 10px;
    }
    .upload-toolbar {
      display: flex; flex-wrap: wrap; align-items: center; gap: 8px; justify-content: space-between;
    }
    .drop-surface {
      display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
      padding: 12px 14px; border-radius: 13px; background: #080d19;
      border: 1.5px dashed rgba(198,164,70,0.32); cursor: pointer;
      transition: border-color .16s ease, background .16s ease, transform .14s ease;
    }
    .drop-surface:hover {
      border-color: rgba(198,164,70,0.62); background: #0b1120;
    }
    .drop-surface.drag-over {
      border-color: var(--gold); background: #101726; transform: scale(0.996);
    }
    .drop-icon {
      width: 34px; height: 34px; border-radius: 10px; display: grid; place-items: center; flex: none;
      background: #121a2d; color: var(--gold-soft); border: 1px solid rgba(198,164,70,0.28);
      font-size: 16px; font-weight: 800;
    }
    .uq-list {
      display: flex; flex-direction: column; gap: 6px; max-height: 150px; overflow-y: auto; padding-right: 2px;
    }
    .uq-row {
      display: grid; grid-template-columns: 32px 1fr auto; align-items: center; gap: 9px;
      padding: 6px 9px; border-radius: 11px; background: var(--clay);
      border: 1px solid rgba(148,163,184,0.12);
    }
    .uq-thumb {
      width: 32px; height: 32px; border-radius: 8px; overflow: hidden; background: var(--clay-well);
      display: grid; place-items: center; font-size: 9px; font-weight: 700; color: var(--muted); text-transform: uppercase;
    }
    .uq-thumb img { width: 100%; height: 100%; object-fit: cover; }
    .uq-bar { height: 4px; border-radius: 999px; background: #050810; overflow: hidden; margin-top: 4px; }
    .uq-fill { height: 100%; border-radius: 999px; background: var(--gold); transition: width .12s linear; }
    .uq-fill.done { background: var(--green); }
    .uq-fill.err { background: var(--red); }
    .btn-del {
      padding: 4px 8px; font-size: 10px; border-radius: 8px; border: 1px solid rgba(201,82,82,0.25);
      background: #1a1114; color: #e29595; cursor: pointer;
    }
    .btn-del:hover { background: #26161a; border-color: rgba(201,82,82,0.5); }
    .global-drop {
      position: fixed; inset: 0; z-index: 200; background: rgba(4,7,14,0.88);
      backdrop-filter: blur(4px); display: none; align-items: center; justify-content: center; padding: 24px;
    }
    .global-drop.active { display: flex; }
    .global-drop-card {
      width: min(520px, 100%); padding: 34px 28px; border-radius: 22px; text-align: center;
      background: var(--clay); border: 2px dashed var(--gold); box-shadow: var(--shadow-clay);
    }
    .toast {
      position: fixed; bottom: 18px; right: 18px; background: var(--clay-hi);
      border: 1px solid rgba(70,156,199,0.3); box-shadow: var(--shadow-clay-sm);
      color: #dbe8f5; padding: 9px 14px; border-radius: 13px; font-size: 12px;
      opacity: 0; pointer-events: none; transition: opacity .2s ease; z-index: 90;
    }
    .toast.show { opacity: 1; }
    .studio-rail { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
    .studio-step {
      padding: 5px 10px; border-radius: 999px; font-size: 10.5px; font-weight: 700;
      background: var(--clay-well); border: 1px solid rgba(198,164,70,0.22); color: var(--muted);
    }
    .studio-step.active { background: #1a1816; color: var(--gold-soft); border-color: rgba(198,164,70,0.45); }
    .studio-input, .studio-textarea, .studio-select {
      width: 100%; background: var(--clay-well); color: var(--text);
      border: 1px solid rgba(148,163,184,0.12); border-radius: 10px;
      padding: 7px 10px; font-size: 12px; font-family: inherit; outline: none;
    }
    .studio-textarea { min-height: 64px; resize: vertical; line-height: 1.45; }
    .studio-input:focus, .studio-textarea:focus { border-color: rgba(198,164,70,0.45); }
    .lock-badge {
      display: inline-flex; align-items: center; gap: 4px; padding: 2px 7px; border-radius: 999px;
      font-size: 10px; font-weight: 700; background: #121a2d; color: var(--gold-soft);
      border: 1px solid rgba(198,164,70,0.3);
    }
    .inherit-tree { display: flex; flex-direction: column; gap: 8px; }
    .inherit-node {
      padding: 8px 11px; border-radius: 12px; background: var(--clay-well);
      border-left: 3px solid var(--gold); font-size: 11.5px;
    }
    .qc-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 6px; }
    .qc-chip {
      padding: 6px 8px; border-radius: 10px; background: #070b15;
      border: 1px solid rgba(148,163,184,0.08); font-size: 11px;
      display: flex; justify-content: space-between; align-items: center;
    }
  </style>
</head>
<body>
  <div class="shell">
    <aside class="sidebar">
      <div class="clay-dd" id="brandDropdown">
        <button type="button" class="clay-dd-trigger" id="brandDdTrigger" aria-haspopup="listbox" aria-expanded="false">
          <span class="clay-dd-left">
            <span class="clay-dd-dot" id="brandDdDot">K</span>
            <span id="brandDdLabel" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">Loading...</span>
          </span>
          <svg class="dd-chevron" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z" clip-rule="evenodd"/></svg>
        </button>
        <div class="clay-dd-menu" id="brandDdMenu" role="listbox"></div>
      </div>

      <div style="display:flex;gap:6px">
        <button type="button" class="btn" id="newBrandToggleBtn" style="flex:1;padding:6px 10px;font-size:11px">+ New Brand</button>
      </div>
      <div id="newBrandPanel" style="display:none;flex-direction:column;gap:6px;padding:10px;border-radius:14px;background:var(--clay-well);border:1px solid rgba(198,164,70,0.24)">
        <input id="nbNameInput" type="text" placeholder="Brand name..." style="width:100%;font-size:12px" />
        <input id="nbIndInput" type="text" placeholder="Industry (e.g. D2C Skincare)" style="width:100%;font-size:12px" />
        <input id="nbWebInput" type="text" placeholder="Website URL (optional)" style="width:100%;font-size:12px" />
        <div style="display:flex;gap:6px">
          <button type="button" class="btn btn-gold" id="nbCreateBtn" style="flex:1">Create</button>
          <button type="button" class="btn" id="nbCancelBtn">Cancel</button>
        </div>
      </div>

      <div class="sb-stats">
        <div class="sb-top-row">
          <div class="live-badge"><div class="live-dot"></div><span id="liveText">LIVE SSE</span></div>
          <span style="font-size:12px;font-weight:800;color:var(--gold-soft)" id="pctText">0%</span>
        </div>
        <div class="bar-bg"><div class="bar-fill" id="barFill"></div></div>
        <div class="sb-mini-grid">
          <div class="sb-mini"><b style="color:var(--green)" id="sbDone">0</b><span class="sub">Done</span></div>
          <div class="sb-mini"><b style="color:var(--blue)" id="sbRun">0</b><span class="sub">Run</span></div>
          <div class="sb-mini"><b style="color:var(--amber)" id="sbProb">0</b><span class="sub">Alert</span></div>
          <div class="sb-mini"><b style="color:var(--gold-soft)" id="sbTime">0s</b><span class="sub">Time</span></div>
        </div>
      </div>

      <div class="mode-switch" id="modeSwitch" title="Switch between Full Auto System vs Your Own References">
        <button type="button" class="mode-btn" data-mode="auto">Auto System</button>
        <button type="button" class="mode-btn" data-mode="user_references">My References</button>
      </div>

      <div class="sb-nav" id="sbNav"></div>
    </aside>

    <main class="main-pane" id="mainPane"></main>
  </div>
  <div class="global-drop" id="globalDropOverlay">
    <div class="global-drop-card">
      <div style="font-size:28px;margin-bottom:8px">+</div>
      <div style="font-size:17px;font-weight:700;color:#e6edf8">Drop files anywhere to upload</div>
      <div class="sub" id="globalDropHint" style="margin-top:6px">Auto-sorted into My References (images, videos, audio, documents)</div>
    </div>
  </div>
  <div class="toast" id="toast"></div>

  <script>
    let currentBrand = "";
    let lastPayload = null;
    let lastSig = "";
    let sseConnected = false;
    let selected = { type: "overview", id: "overview" };
    let activePreviewPath = "";
    let sectionSearch = "";
    let sidebarHash = "";
    let mainHash = "";
    let baseElapsed = 0;
    let baseFetchTs = Date.now();
    let hasRunningTask = false;
    let previewCache = {};
    let uploadCategory = "auto";
    let sectionSubfolder = "all";
    let closedGroups = new Set();
    let uploadQueue = [];
    let uploadSeq = 0;
    let activeUploads = 0;
    let batchRefreshTimer = null;
    let studioCampaignId = "";
    let studioSceneId = "";
    let studioCharId = "";
    let studioProdId = "";
    let studioTab = "architect";

    function esc(s) {
      return String(s || "").replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
    }
    function resolveUploadBucket(filename, chosenCat) {
      if (chosenCat && chosenCat !== "auto") return chosenCat;
      const ext = "." + (String(filename || "").split(".").pop() || "").toLowerCase();
      if ([".png",".jpg",".jpeg",".webp",".gif",".svg",".bmp"].includes(ext)) return "images";
      if ([".mp4",".mov",".webm",".mkv",".avi"].includes(ext)) return "videos";
      if ([".mp3",".wav",".ogg",".m4a",".aac",".flac"].includes(ext)) return "audio";
      return "documents";
    }
    function renderUploadQueueDom() {
      const box = document.getElementById("uploadQueue");
      if (!box) return;
      if (!uploadQueue.length) { box.innerHTML = ""; return; }
      const doneCount = uploadQueue.filter(q => q.status === "done").length;
      const headerHtml = `
        <div style="display:flex;align-items:center;justify-content:space-between;font-size:11px;color:var(--muted);padding:0 2px">
          <span>Upload Queue (${uploadQueue.length} file${uploadQueue.length === 1 ? "" : "s"}${doneCount ? (" • " + doneCount + " saved") : ""})</span>
          ${doneCount ? `<button type="button" class="btn" id="uqClearBtn" style="padding:3px 8px;font-size:10px">Clear Done</button>` : ""}
        </div>`;
      box.innerHTML = headerHtml + uploadQueue.slice().reverse().map(q => {
        const pct = q.status === "done" ? 100 : (q.progress || 0);
        const cls = q.status === "done" ? "done" : (q.status === "error" ? "err" : "");
        const stTxt = q.status === "done" ? ("Saved -> " + q.cat) : (q.status === "error" ? (q.err || "Failed") : (q.status === "uploading" ? (pct + "%") : "Queued"));
        const thumbHtml = q.thumbUrl ? `<img src="${q.thumbUrl}" alt="" />` : esc((q.cat || "doc").slice(0, 3));
        return `
          <div class="uq-row">
            <div class="uq-thumb">${thumbHtml}</div>
            <div style="min-width:0">
              <div style="display:flex;align-items:center;gap:6px">
                <span style="font-size:11px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(q.name)}</span>
                <span class="badge" style="font-size:9px;padding:1px 6px">${esc(q.cat)}</span>
              </div>
              <div class="uq-bar"><div class="uq-fill ${cls}" style="width:${pct}%"></div></div>
            </div>
            <div style="display:flex;align-items:center;gap:6px">
              <span class="sub" style="font-size:10px;white-space:nowrap">${esc(fmtBytes(q.size))} • ${esc(stTxt)}</span>
              ${q.status !== "uploading" ? `<button type="button" class="btn" data-uq-dismiss="${q.uid}" style="padding:2px 6px;font-size:10px">×</button>` : ""}
            </div>
          </div>`;
      }).join("");
    }
    async function extractDroppedFiles(dt) {
      const collected = [];
      async function walkEntry(entry) {
        if (!entry) return;
        if (entry.isFile) {
          await new Promise(res => entry.file(f => { collected.push(f); res(); }, () => res()));
        } else if (entry.isDirectory) {
          const reader = entry.createReader();
          const readBatch = () => new Promise(res => reader.readEntries(entries => res(entries || []), () => res([])));
          let entries = await readBatch();
          while (entries.length) {
            for (const child of entries) await walkEntry(child);
            entries = await readBatch();
          }
        }
      }
      if (dt && dt.items && dt.items.length && dt.items[0].webkitGetAsEntry) {
        const entries = Array.from(dt.items).map(it => it.webkitGetAsEntry()).filter(Boolean);
        if (entries.length) {
          for (const ent of entries) await walkEntry(ent);
          if (collected.length) return collected;
        }
      }
      return Array.from((dt && dt.files) || []);
    }
    function enqueueFiles(fileList, overrideCat = null) {
      const files = Array.from(fileList || []).filter(f => f && f.name);
      if (!files.length || !currentBrand) return;
      const chosenCat = overrideCat || uploadCategory || "auto";
      for (const f of files) {
        const cat = resolveUploadBucket(f.name, chosenCat);
        const isImg = String(f.type || "").startsWith("image/");
        uploadQueue.push({
          uid: ++uploadSeq,
          file: f,
          name: f.name,
          size: f.size || 0,
          cat,
          status: "queued",
          progress: 0,
          err: "",
          thumbUrl: isImg ? URL.createObjectURL(f) : "",
        });
      }
      renderUploadQueueDom();
      processUploadQueue();
    }
    function processUploadQueue() {
      const MAX_CONCURRENT = 3;
      while (activeUploads < MAX_CONCURRENT) {
        const nextItem = uploadQueue.find(q => q.status === "queued");
        if (!nextItem) break;
        nextItem.status = "uploading";
        activeUploads++;
        renderUploadQueueDom();

        const url = "/api/references/upload?brand_id=" + encodeURIComponent(currentBrand)
          + "&category=" + encodeURIComponent(nextItem.cat)
          + "&filename=" + encodeURIComponent(nextItem.name);
        const xhr = new XMLHttpRequest();
        xhr.open("POST", url, true);
        xhr.setRequestHeader("Content-Type", "application/octet-stream");
        xhr.upload.onprogress = (ev) => {
          if (ev.lengthComputable) {
            nextItem.progress = Math.min(99, Math.round((ev.loaded * 100) / Math.max(1, ev.total)));
            renderUploadQueueDom();
          }
        };
        xhr.onload = () => {
          activeUploads = Math.max(0, activeUploads - 1);
          try {
            const resp = JSON.parse(xhr.responseText || "{}");
            if (xhr.status >= 200 && xhr.status < 300 && resp.saved_path) {
              nextItem.status = "done";
              nextItem.progress = 100;
              activePreviewPath = resp.saved_path;
              if (sectionSubfolder !== "all" && sectionSubfolder !== nextItem.cat) sectionSubfolder = "all";
            } else {
              nextItem.status = "error";
              nextItem.err = resp.error || ("HTTP " + xhr.status);
            }
          } catch {
            nextItem.status = "error";
            nextItem.err = "Invalid server response";
          }
          renderUploadQueueDom();
          processUploadQueue();
          if (activeUploads === 0 && !uploadQueue.some(q => q.status === "queued")) {
            const okCount = uploadQueue.filter(q => q.status === "done").length;
            showToast(okCount ? ("Uploaded " + okCount + " file(s) seamlessly") : "Upload completed with errors");
            clearTimeout(batchRefreshTimer);
            batchRefreshTimer = setTimeout(() => {
              uploadQueue = uploadQueue.filter(q => {
                if (q.status === "done") {
                  if (q.thumbUrl) URL.revokeObjectURL(q.thumbUrl);
                  return false;
                }
                return true;
              });
              refresh(true);
            }, 900);
          }
        };
        xhr.onerror = () => {
          activeUploads = Math.max(0, activeUploads - 1);
          nextItem.status = "error";
          nextItem.err = "Network error";
          renderUploadQueueDom();
          processUploadQueue();
        };
        xhr.send(nextItem.file);
      }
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

    async function loadInlinePreview(fileObj) {
      const box = document.getElementById("inlinePreviewBox");
      const metaTitle = document.getElementById("pvTitle");
      const metaPath = document.getElementById("pvPath");
      const openBtn = document.getElementById("pvOpenBtn");
      const copyBtn = document.getElementById("pvCopyBtn");
      if (!box) return;

      if (!fileObj || !fileObj.viewer_url) {
        if (metaTitle) metaTitle.textContent = "No File Selected";
        if (metaPath) metaPath.textContent = fileObj ? (fileObj.local_path || "") : "Pick any file on the left to inspect it on this screen.";
        if (openBtn) openBtn.style.display = "none";
        if (copyBtn) copyBtn.style.display = fileObj && fileObj.local_path ? "inline-flex" : "none";
        if (copyBtn && fileObj && fileObj.local_path) copyBtn.setAttribute("data-path", fileObj.local_path);
        box.innerHTML = `<div class="sub">No previewable file yet. Create or drop assets into this local folder.</div>`;
        return;
      }

      activePreviewPath = fileObj.local_path;
      document.querySelectorAll(".f-item").forEach(el => {
        el.classList.toggle("active", el.getAttribute("data-path") === activePreviewPath);
      });

      if (metaTitle) metaTitle.textContent = fileObj.name || "Output Preview";
      if (metaPath) metaPath.textContent = fileObj.local_path || "";
      if (openBtn) { openBtn.style.display = "inline-flex"; openBtn.href = fileObj.viewer_url; }
      if (copyBtn) { copyBtn.style.display = "inline-flex"; copyBtn.setAttribute("data-path", fileObj.local_path || ""); }

      if (fileObj.kind === "image") {
        box.innerHTML = `<img src="${esc(fileObj.viewer_url)}" alt="${esc(fileObj.name)}" />`;
      } else if (fileObj.kind === "video") {
        box.innerHTML = `<video src="${esc(fileObj.viewer_url)}" controls style="width:100%;max-height:100%;border-radius:12px"></video>`;
      } else if (fileObj.kind === "audio") {
        box.innerHTML = `<audio src="${esc(fileObj.viewer_url)}" controls style="width:100%;margin-top:20px"></audio>`;
      } else {
        if (previewCache[fileObj.viewer_url] !== undefined) {
          box.innerHTML = `<pre>${esc(previewCache[fileObj.viewer_url])}</pre>`;
          return;
        }
        box.innerHTML = `<div class="sub">Loading ${esc(fileObj.local_path)}...</div>`;
        try {
          const res = await fetch(fileObj.viewer_url);
          const txt = await res.text();
          previewCache[fileObj.viewer_url] = txt;
          if (activePreviewPath === fileObj.local_path) {
            box.innerHTML = `<pre>${esc(txt)}</pre>`;
          }
        } catch {
          box.innerHTML = `<div class="sub">Failed to load local file.</div>`;
        }
      }
    }

    function renderSidebar(d) {
      const tasks = d.tasks || [];
      const secs = d.sections || [];
      const nextHash = JSON.stringify({
        selected,
        closedGroups: Array.from(closedGroups).sort(),
        tasks: tasks.map(t => [t.task_id, t.status, t.elapsed_seconds]),
        secs: secs.map(s => [s.id, s.count]),
      });
      if (sidebarHash === nextHash) return;
      sidebarHash = nextHash;

      const isOv = selected.type === "overview";
      const isStudio = selected.type === "prompt-studio";
      const h = d.health || {};
      const ppCount = (d.prompt_pipelines || []).length;
      const taskKey = t => `${t.campaign_id || ""}::${t.task_id}`;
      const mkTask = t => {
        const k = taskKey(t);
        const isAct = selected.type === "task" && (selected.id === k || selected.id === t.task_id);
        return `
          <button type="button" class="nav-item ${isAct ? "active" : ""}" data-sel-type="task" data-sel-id="${esc(k)}">
            <div class="nav-left">
              <span class="st-dot ${esc(t.status)}"></span>
              <div style="min-width:0">
                <div class="nav-title">${esc(t.objective || t.task_id)}</div>
                <div class="nav-sub">${esc(t.campaign_id ? t.campaign_id + " • " : "")}${esc(t.task_id)} • ${esc(t.status)}</div>
              </div>
            </div>
            <span class="cnt-pill">${(t.related_files || []).length}</span>
          </button>`;
      };
      const mkSec = s => {
        const isAct = selected.type === "section" && selected.id === s.id;
        const shortName = s.title.split("(")[0].trim();
        return `
          <button type="button" class="nav-item ${isAct ? "active" : ""}" data-sel-type="section" data-sel-id="${esc(s.id)}">
            <div class="nav-left">
              <span class="st-dot folder"></span>
              <div style="min-width:0">
                <div class="nav-title">${esc(shortName)}</div>
                <div class="nav-sub">${esc(s.local_path)}</div>
              </div>
            </div>
            <span class="cnt-pill">${s.count || 0}</span>
          </button>`;
      };

      const refSecIds = new Set(["my-references", "intel"]);
      const refSecs = secs.filter(s => refSecIds.has(s.id));
      const chanSecs = secs.filter(s => !refSecIds.has(s.id));
      const chevSvg = `<svg viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z" clip-rule="evenodd"/></svg>`;

      document.getElementById("sbNav").innerHTML = `
        <div>
          <button type="button" class="nav-item ${isOv ? "active" : ""}" data-sel-type="overview" data-sel-id="overview">
            <div class="nav-left">
              <span class="st-dot done"></span>
              <div style="min-width:0">
                <div class="nav-title">Overview &amp; Readiness</div>
                <div class="nav-sub">Health ${h.health_score ?? "—"}/100 • ${(d.summary || {}).total_files || 0} files</div>
              </div>
            </div>
            <span class="cnt-pill">OS</span>
          </button>
          <button type="button" class="nav-item ${isStudio ? "active" : ""}" data-sel-type="prompt-studio" data-sel-id="prompt-studio">
            <div class="nav-left">
              <span class="st-dot folder"></span>
              <div style="min-width:0">
                <div class="nav-title">Prompt Architect &amp; Flow Studio</div>
                <div class="nav-sub">Parent-Child Locks • ${ppCount} pipeline(s)</div>
              </div>
            </div>
            <span class="cnt-pill">FLOW</span>
          </button>
        </div>
        <div>
          <button type="button" class="sb-group-btn ${closedGroups.has("refs") ? "collapsed" : ""}" data-sb-group="refs">
            <span>References (${refSecs.reduce((a, b) => a + (b.count || 0), 0)})</span>${chevSvg}
          </button>
          ${closedGroups.has("refs") ? "" : refSecs.map(mkSec).join("")}
        </div>
        <div>
          <button type="button" class="sb-group-btn ${closedGroups.has("tasks") ? "collapsed" : ""}" data-sb-group="tasks">
            <span>Campaign Tasks (${tasks.length})</span>${chevSvg}
          </button>
          ${closedGroups.has("tasks") ? "" : (tasks.map(mkTask).join("") || `<div class="sub" style="padding:4px">No campaign tasks yet.</div>`)}
        </div>
        <div>
          <button type="button" class="sb-group-btn ${closedGroups.has("chans") ? "collapsed" : ""}" data-sb-group="chans">
            <span>Dedicated Sections (${chanSecs.length})</span>${chevSvg}
          </button>
          ${closedGroups.has("chans") ? "" : chanSecs.map(mkSec).join("")}
        </div>`;
    }

    function renderMain(d, force = false) {
      if (!force && uploadQueue.some(q => q.status === "queued" || q.status === "uploading")) return;
      const nextHash = JSON.stringify({ selected, sectionSearch, sectionSubfolder, uploadCategory, sig: d.signature, brand: d.brand && d.brand.brand_id });
      if (!force && mainHash === nextHash) return;
      mainHash = nextHash;

      const pane = document.getElementById("mainPane");

      if (selected.type === "prompt-studio") {
        const pipelines = d.prompt_pipelines || [];
        let activePipe = pipelines.find(p => p.campaign_id === studioCampaignId) || pipelines[0] || null;
        if (activePipe) studioCampaignId = activePipe.campaign_id;
        const scenes = activePipe ? (activePipe.scenes || []) : [];
        const chars = activePipe ? (activePipe.characters || []) : [];
        const prods = activePipe ? (activePipe.products || []) : [];
        let activeScene = scenes.find(s => s.scene_id === studioSceneId) || scenes[0] || null;
        if (activeScene) studioSceneId = activeScene.scene_id;
        let activeChar = chars.find(c => c.character_id === studioCharId) || chars[0] || null;
        if (activeChar) studioCharId = activeChar.character_id;
        let activeProd = prods.find(p => p.product_id === studioProdId) || prods[0] || null;
        if (activeProd) studioProdId = activeProd.product_id;

        const railSteps = [
          "Campaign Brief",
          "AI Prompt Architect",
          "Parent Prompts",
          "Character & Product References",
          "Storyboard",
          "Scene Child Prompts",
          "Flow Script Export",
          "Review & Regeneration",
        ];
        const cp = activePipe ? (activePipe.campaign_parent || {}) : {};
        const sp = activePipe ? (activePipe.story_parent || {}) : {};
        const qc = activePipe ? (activePipe.quality_control || {}) : {};
        const qcDims = qc.dimensions || {};

        pane.innerHTML = `
          <div class="clay-card head-card">
            <div style="min-width:0;flex:1">
              <div style="display:flex;align-items:center;gap:9px;flex-wrap:wrap">
                <h1 style="margin:0;font-size:18px">Prompt Intelligence &amp; Google Flow Studio</h1>
                ${activePipe ? `<span class="pill ${qc.passed ? "COMPLETED" : "WAITING_FOR_APPROVAL"}">QC: ${qc.overall_score ?? "—"}/10 • v${activePipe.pipeline_version || 1}</span>` : `<span class="pill PENDING">Ready to Architect</span>`}
              </div>
              <div class="studio-rail" style="margin-top:8px;margin-bottom:0">
                ${railSteps.map((st, i) => `<span class="studio-step ${(activePipe || i === 0) ? "active" : ""}">${i + 1}. ${esc(st)}</span>`).join("")}
              </div>
            </div>
            <div style="display:flex;gap:7px;flex-wrap:wrap">
              ${activePipe ? `<button type="button" class="btn" id="stRunQcBtn">Run QC (1-10)</button>` : ""}
              ${activePipe ? `<button type="button" class="btn" id="stPropagateBtn">Propagate Parent Changes</button>` : ""}
              ${activePipe ? `<button type="button" class="btn btn-gold" id="stExportAllBtn">Export All Prompts (A-M)</button>` : ""}
            </div>
          </div>

          <div class="split-pane">
            <div class="pane-col">
              <div class="col-title">
                <span>1. Brief &amp; Parent / Reference Editors</span>
                <div style="display:flex;gap:5px">
                  <button type="button" class="btn ${studioTab === "architect" ? "btn-gold" : ""}" data-st-tab="architect">Brief</button>
                  <button type="button" class="btn ${studioTab === "parent" ? "btn-gold" : ""}" data-st-tab="parent">Parent</button>
                  <button type="button" class="btn ${studioTab === "char" ? "btn-gold" : ""}" data-st-tab="char">Character</button>
                  <button type="button" class="btn ${studioTab === "prod" ? "btn-gold" : ""}" data-st-tab="prod">Product</button>
                </div>
              </div>
              <div class="pane-scroll">
                ${pipelines.length ? `
                  <div class="well-box" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
                    <span class="sub" style="font-weight:700">Campaign Pipeline:</span>
                    <select id="stCampSelect" class="studio-select" style="flex:1">
                      ${pipelines.map(p => `<option value="${esc(p.campaign_id)}" ${p.campaign_id === studioCampaignId ? "selected" : ""}>${esc(p.campaign_id)} (v${p.pipeline_version || 1})</option>`).join("")}
                    </select>
                  </div>` : ""}

                ${studioTab === "architect" ? `
                  <div class="well-box" style="display:flex;flex-direction:column;gap:8px">
                    <div style="font-size:12px;font-weight:700">Conversational Brief -> 5-Level Flow Prompt Pipeline</div>
                    <input id="stBriefProd" class="studio-input" placeholder="Product / Service (optional, inferred from brand)" />
                    <input id="stBriefObj" class="studio-input" placeholder="Campaign Objective (e.g. Drive 30s Reel conversions)" />
                    <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
                      <input id="stBriefAud" class="studio-input" placeholder="Target Audience" />
                      <input id="stBriefStyle" class="studio-input" placeholder="Preferred Content Style" />
                    </div>
                    <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px">
                      <input id="stBriefPlat" class="studio-input" value="instagram-reels" placeholder="Platform" />
                      <input id="stBriefDur" class="studio-input" type="number" value="30" placeholder="Duration (s)" />
                      <input id="stBriefCta" class="studio-input" placeholder="CTA (e.g. Start Free Today)" />
                    </div>
                    <textarea id="stBriefText" class="studio-textarea" placeholder="Conversational brief notes, hooks, references, or story direction..."></textarea>
                    <button type="button" class="btn btn-gold" id="stGenerateBtn">Generate 5-Level Flow Prompt Pipeline</button>
                  </div>` : ""}

                ${(studioTab === "parent" && activePipe) ? `
                  <div class="well-box" style="display:flex;flex-direction:column;gap:8px">
                    <div style="display:flex;justify-content:space-between;align-items:center">
                      <b>Level 1 Campaign Parent (v${cp.version || 1})</b>
                      ${(cp.history || []).length ? `<button type="button" class="btn" id="stRbParentBtn" data-ver="${cp.history[cp.history.length - 1].version}">Rollback to v${cp.history[cp.history.length - 1].version}</button>` : ""}
                    </div>
                    <label class="sub">Creative Direction</label>
                    <textarea id="stParentCreative" class="studio-textarea">${esc(cp.creative_direction || "")}</textarea>
                    <label class="sub">Lighting Consistency</label>
                    <input id="stParentLight" class="studio-input" value="${esc(cp.lighting || "")}" />
                    <label class="sub">Camera Direction</label>
                    <input id="stParentCam" class="studio-input" value="${esc(cp.camera_direction || "")}" />
                    <label class="sub">Campaign CTA</label>
                    <input id="stParentCta" class="studio-input" value="${esc(cp.cta || "")}" />
                    <button type="button" class="btn btn-gold" id="stSaveParentBtn">Save Parent Prompt</button>
                    <hr style="border-color:rgba(148,163,184,0.1);width:100%" />
                    <b>Level 2 Story Parent (v${sp.version || 1})</b>
                    <textarea id="stStoryConcept" class="studio-textarea">${esc(sp.story_concept || "")}</textarea>
                    <button type="button" class="btn" id="stSaveStoryBtn">Save Story Parent</button>
                  </div>` : ""}

                ${(studioTab === "char" && activeChar) ? `
                  <div class="well-box" style="display:flex;flex-direction:column;gap:8px">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
                      <select id="stCharSelect" class="studio-select" style="flex:1">
                        ${chars.map(c => `<option value="${esc(c.character_id)}" ${c.character_id === activeChar.character_id ? "selected" : ""}>${esc(c.lock_id)} — ${esc(c.display_name)} (v${c.version})</option>`).join("")}
                      </select>
                      <span class="lock-badge">${esc(activeChar.lock_id)}</span>
                    </div>
                    <label class="sub">Physical &amp; Face Structure</label>
                    <textarea id="stCharFace" class="studio-textarea">${esc(activeChar.face_structure || "")}</textarea>
                    <label class="sub">Clothing (Wardrobe Lock)</label>
                    <input id="stCharCloth" class="studio-input" value="${esc(activeChar.clothing || "")}" />
                    <label class="sub">Voice Characteristics</label>
                    <input id="stCharVoice" class="studio-input" value="${esc(activeChar.voice_characteristics || "")}" />
                    <div class="sub">Reference Images: ${(activeChar.reference_images || []).length} (${esc(activeChar.reference_generation_status || "")})</div>
                    <button type="button" class="btn btn-gold" id="stSaveCharBtn">Save Character Prompt</button>
                  </div>` : ""}

                ${(studioTab === "prod" && activeProd) ? `
                  <div class="well-box" style="display:flex;flex-direction:column;gap:8px">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
                      <select id="stProdSelect" class="studio-select" style="flex:1">
                        ${prods.map(p => `<option value="${esc(p.product_id)}" ${p.product_id === activeProd.product_id ? "selected" : ""}>${esc(p.lock_id)} — ${esc(p.product_name)} (v${p.version})</option>`).join("")}
                      </select>
                      <span class="lock-badge">${esc(activeProd.lock_id)}</span>
                    </div>
                    <label class="sub">Product Appearance</label>
                    <textarea id="stProdApp" class="studio-textarea">${esc(activeProd.product_appearance || "")}</textarea>
                    <label class="sub">Material &amp; Color</label>
                    <input id="stProdColor" class="studio-input" value="${esc(activeProd.color || "")}" />
                    <label class="sub">Mandatory Accuracy</label>
                    <input id="stProdAcc" class="studio-input" value="${esc(activeProd.mandatory_product_accuracy || "")}" />
                    <button type="button" class="btn btn-gold" id="stSaveProdBtn">Save Product Prompt</button>
                  </div>` : ""}

                ${activePipe ? `
                  <div class="well-box">
                    <div class="col-title"><span>Prompt Inheritance Visualization</span><span>${(activePipe.dependency_map?.edges || []).length} edges</span></div>
                    <div class="inherit-tree">
                      <div class="inherit-node"><b>L1 Campaign Parent (v${cp.version})</b><div class="sub">${esc(cp.narrative_structure || "")}</div></div>
                      <div class="inherit-node" style="margin-left:12px"><b>L2 Story Parent (v${sp.version})</b><div class="sub">${esc(sp.story_concept || "")}</div></div>
                      <div class="inherit-node" style="margin-left:24px"><b>L3 &amp; L4 Locks</b><div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:4px">${chars.map(c => `<span class="lock-badge">${esc(c.lock_id)}</span>`).join("")}${prods.map(p => `<span class="lock-badge">${esc(p.lock_id)}</span>`).join("")}<span class="lock-badge">STYLE_001</span><span class="lock-badge">ENV_001</span></div></div>
                      ${activeScene ? `<div class="inherit-node" style="margin-left:36px"><b>L5 Scene: ${esc(activeScene.scene_id)} (v${activeScene.version})</b><div class="sub">Inherits L1 v${activeScene.inherited_from?.campaign_parent_version} • L2 v${activeScene.inherited_from?.story_parent_version}</div></div>` : ""}
                    </div>
                  </div>` : ""}
              </div>
            </div>

            <div class="pane-col">
              <div class="col-title">
                <span>2. Storyboard, Scene Child Editor &amp; Flow Export</span>
                ${activeScene ? `<span class="pill COMPLETED">${esc(activeScene.scene_id)} • v${activeScene.version} • ${activeScene.duration_sec}s</span>` : ""}
              </div>
              <div class="pane-scroll">
                ${activePipe && activeScene ? `
                  <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px">
                    ${scenes.map(sc => `<button type="button" class="btn ${sc.scene_id === activeScene.scene_id ? "btn-gold" : ""}" data-st-scene="${esc(sc.scene_id)}">${esc(sc.scene_id)} (${sc.duration_sec}s)</button>`).join("")}
                  </div>
                  <div class="well-box" style="display:flex;flex-direction:column;gap:7px">
                    <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center">
                      ${(activeScene.lock_refs?.character_locks || []).map(l => `<span class="lock-badge">${esc(l)}</span>`).join("")}
                      ${(activeScene.lock_refs?.product_locks || []).map(l => `<span class="lock-badge">${esc(l)}</span>`).join("")}
                      <span class="lock-badge">${esc(activeScene.lock_refs?.style_lock || "STYLE_001")}</span>
                      <span class="lock-badge">${esc(activeScene.lock_refs?.environment_lock || "ENV_001")}</span>
                    </div>
                    <label class="sub">Character Actions</label>
                    <textarea id="stSceneAct" class="studio-textarea">${esc(activeScene.character_actions || "")}</textarea>
                    <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
                      <div><label class="sub">Camera Framing</label><input id="stSceneFrame" class="studio-input" value="${esc(activeScene.camera_framing || "")}" /></div>
                      <div><label class="sub">Camera Movement</label><input id="stSceneMove" class="studio-input" value="${esc(activeScene.camera_movement || "")}" /></div>
                    </div>
                    <label class="sub">Lighting &amp; Sound</label>
                    <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
                      <input id="stSceneLight" class="studio-input" value="${esc(activeScene.lighting || "")}" />
                      <input id="stSceneSound" class="studio-input" value="${esc(activeScene.sound || "")}" />
                    </div>
                    <input id="stSceneDir" class="studio-input" placeholder="Optional regeneration directive for this scene only..." />
                    <div style="display:flex;gap:7px;flex-wrap:wrap">
                      <button type="button" class="btn btn-gold" id="stSaveSceneBtn">Save Scene</button>
                      <button type="button" class="btn" id="stRegenSceneBtn">Regenerate This Scene</button>
                      <a class="btn" href="/api/prompts/export-scene?brand=${encodeURIComponent(currentBrand)}&campaign=${encodeURIComponent(activePipe.campaign_id)}&scene=${encodeURIComponent(activeScene.scene_id)}" target="_blank" rel="noopener">Export Scene</a>
                    </div>
                  </div>
                  <div class="well-box">
                    <div class="col-title"><span>Compiled Google Flow Prompt</span><span>${activeScene.compiled_flow_prompt?.char_count || 0} chars</span></div>
                    <div class="preview-well" style="max-height:210px"><pre>${esc(activeScene.compiled_flow_prompt?.prompt_text || "")}</pre></div>
                  </div>
                  <div class="well-box">
                    <div class="col-title"><span>Autonomous QC (11 Dimensions, 1-10)</span><span>${qc.passed ? "PASS" : "CHECK"}</span></div>
                    <div class="qc-grid">
                      ${Object.entries(qcDims).map(([k, v]) => `<div class="qc-chip"><span>${esc(k.replace(/_/g, " "))}</span><b style="color:${Number(v) >= 7 ? "var(--green)" : "var(--red)"}">${v}/10</b></div>`).join("")}
                    </div>
                  </div>` : `<div class="well-box sub">Enter a conversational brief on the left and click <b>Generate 5-Level Flow Prompt Pipeline</b> to create Parent Prompts, Locks, Storyboard &amp; Flow-Ready Scene Prompts.</div>`}
              </div>
            </div>
          </div>`;

        document.getElementById("stCampSelect")?.addEventListener("change", (e) => {
          studioCampaignId = e.target.value;
          studioSceneId = "";
          renderMain(lastPayload, true);
        });
        document.getElementById("stCharSelect")?.addEventListener("change", (e) => {
          studioCharId = e.target.value;
          renderMain(lastPayload, true);
        });
        document.getElementById("stProdSelect")?.addEventListener("change", (e) => {
          studioProdId = e.target.value;
          renderMain(lastPayload, true);
        });
        document.getElementById("stGenerateBtn")?.addEventListener("click", async () => {
          const payload = {
            brand_id: currentBrand,
            brief: {
              product_service: document.getElementById("stBriefProd")?.value || "",
              campaign_objective: document.getElementById("stBriefObj")?.value || "",
              target_audience: document.getElementById("stBriefAud")?.value || "",
              content_style: document.getElementById("stBriefStyle")?.value || "",
              platform: document.getElementById("stBriefPlat")?.value || "instagram-reels",
              duration_sec: Number(document.getElementById("stBriefDur")?.value || 30),
              cta: document.getElementById("stBriefCta")?.value || "",
              raw_brief_text: document.getElementById("stBriefText")?.value || "",
            },
          };
          const r = await fetch("/api/prompts/generate", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload) }).then(x => x.json());
          if (r.campaign_id) {
            studioCampaignId = r.campaign_id;
            studioSceneId = "";
            showToast("Generated Flow Prompt Pipeline: " + r.campaign_id);
            refresh(true);
          } else {
            showToast(r.error || "Failed to generate pipeline");
          }
        });
        document.getElementById("stSaveParentBtn")?.addEventListener("click", async () => {
          const r = await fetch("/api/prompts/parent/update", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({
              brand_id: currentBrand, campaign_id: activePipe.campaign_id, target: "campaign_parent",
              updates: {
                creative_direction: document.getElementById("stParentCreative")?.value || "",
                lighting: document.getElementById("stParentLight")?.value || "",
                camera_direction: document.getElementById("stParentCam")?.value || "",
                cta: document.getElementById("stParentCta")?.value || "",
              },
            }),
          }).then(x => x.json());
          showToast(r.updated ? ("Saved Parent v" + r.version + " (click Propagate to update affected scenes)") : (r.error || "No parent changes"));
          refresh(true);
        });
        document.getElementById("stSaveStoryBtn")?.addEventListener("click", async () => {
          const r = await fetch("/api/prompts/parent/update", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({
              brand_id: currentBrand, campaign_id: activePipe.campaign_id, target: "story_parent",
              updates: { story_concept: document.getElementById("stStoryConcept")?.value || "" },
            }),
          }).then(x => x.json());
          showToast(r.updated ? ("Saved Story Parent v" + r.version) : (r.error || "No story changes"));
          refresh(true);
        });
        document.getElementById("stRbParentBtn")?.addEventListener("click", async (e) => {
          const ver = Number(e.target.getAttribute("data-ver"));
          const r = await fetch("/api/prompts/rollback", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({ brand_id: currentBrand, campaign_id: activePipe.campaign_id, target: "campaign_parent", to_version: ver }),
          }).then(x => x.json());
          showToast(r.rolled_back ? ("Rolled back Parent to v" + ver) : (r.error || "Rollback failed"));
          refresh(true);
        });
        document.getElementById("stSaveCharBtn")?.addEventListener("click", async () => {
          const r = await fetch("/api/prompts/character/update", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({
              brand_id: currentBrand, campaign_id: activePipe.campaign_id, character_id: activeChar.character_id,
              updates: {
                face_structure: document.getElementById("stCharFace")?.value || "",
                clothing: document.getElementById("stCharCloth")?.value || "",
                voice_characteristics: document.getElementById("stCharVoice")?.value || "",
              },
            }),
          }).then(x => x.json());
          showToast(r.updated ? ("Saved Character " + r.lock_id + " v" + r.version) : (r.error || "No character changes"));
          refresh(true);
        });
        document.getElementById("stSaveProdBtn")?.addEventListener("click", async () => {
          const r = await fetch("/api/prompts/product/update", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({
              brand_id: currentBrand, campaign_id: activePipe.campaign_id, product_id: activeProd.product_id,
              updates: {
                product_appearance: document.getElementById("stProdApp")?.value || "",
                color: document.getElementById("stProdColor")?.value || "",
                mandatory_product_accuracy: document.getElementById("stProdAcc")?.value || "",
              },
            }),
          }).then(x => x.json());
          showToast(r.updated ? ("Saved Product " + r.lock_id + " v" + r.version) : (r.error || "No product changes"));
          refresh(true);
        });
        document.getElementById("stPropagateBtn")?.addEventListener("click", async () => {
          const r = await fetch("/api/prompts/parent/propagate", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({ brand_id: currentBrand, campaign_id: activePipe.campaign_id }),
          }).then(x => x.json());
          showToast(r.propagated ? ("Propagated to " + (r.affected_scenes || []).length + " scene(s); preserved " + (r.preserved_scenes || []).length) : "No pending parent changes");
          refresh(true);
        });
        document.getElementById("stSaveSceneBtn")?.addEventListener("click", async () => {
          const r = await fetch("/api/prompts/scene/update", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({
              brand_id: currentBrand, campaign_id: activePipe.campaign_id, scene_id: activeScene.scene_id,
              updates: {
                character_actions: document.getElementById("stSceneAct")?.value || "",
                camera_framing: document.getElementById("stSceneFrame")?.value || "",
                camera_movement: document.getElementById("stSceneMove")?.value || "",
                lighting: document.getElementById("stSceneLight")?.value || "",
                sound: document.getElementById("stSceneSound")?.value || "",
              },
            }),
          }).then(x => x.json());
          showToast(r.scene_id ? ("Updated & recompiled " + r.scene_id + " v" + r.version) : (r.error || "Save failed"));
          refresh(true);
        });
        document.getElementById("stRegenSceneBtn")?.addEventListener("click", async () => {
          const r = await fetch("/api/prompts/scene/regenerate", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({
              brand_id: currentBrand, campaign_id: activePipe.campaign_id, scene_id: activeScene.scene_id,
              directive: document.getElementById("stSceneDir")?.value || "",
            }),
          }).then(x => x.json());
          showToast(r.regenerated_scene_id ? ("Regenerated " + r.regenerated_scene_id + " v" + r.new_version) : (r.error || "Regeneration failed"));
          refresh(true);
        });
        document.getElementById("stRunQcBtn")?.addEventListener("click", async () => {
          const r = await fetch("/api/prompts/qc", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({ brand_id: currentBrand, campaign_id: activePipe.campaign_id }),
          }).then(x => x.json());
          showToast("QC Overall: " + (r.overall_score ?? "—") + "/10");
          refresh(true);
        });
        document.getElementById("stExportAllBtn")?.addEventListener("click", async () => {
          const r = await fetch("/api/prompts/export", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({ brand_id: currentBrand, campaign_id: activePipe.campaign_id }),
          }).then(x => x.json());
          showToast("Exported A-M Script Package: " + (r.master_md || ""));
          refresh(true);
        });
        return;
      }

      if (selected.type === "task") {
        const t = (d.tasks || []).find(x => `${x.campaign_id || ""}::${x.task_id}` === selected.id || x.task_id === selected.id) || (d.tasks || [])[0];
        if (!t) {
          selected = { type: "overview", id: "overview" };
          return renderMain(d, true);
        }
        const files = t.related_files || [];
        const chosenFile = files.find(f => f.local_path === activePreviewPath) || files[0] || (t.output_viewer_url ? {
          name: (t.output_local_path || "").split(/[\\\\/]/).pop(),
          local_path: t.output_local_path,
          viewer_url: t.output_viewer_url,
          kind: "text",
        } : null);

        pane.innerHTML = `
          <div class="clay-card head-card">
            <div style="min-width:0;flex:1">
              <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
                <h1 style="margin:0;font-size:18px">${esc(t.objective || t.task_id)}</h1>
                <span class="pill ${esc(t.status)}">${esc(t.status)}</span>
              </div>
              <div class="mono-path" style="margin-top:4px">${esc(t.output_local_path || t.expected_output || "")}</div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              ${t.status === "WAITING_FOR_APPROVAL" ? `<button class="btn btn-gold" id="approveTaskBtn" data-cid="${esc(t.campaign_id || "")}" data-tid="${esc(t.task_id || "")}">Approve Gate</button><button class="btn" id="rejectTaskBtn" data-cid="${esc(t.campaign_id || "")}" data-tid="${esc(t.task_id || "")}">Reject</button>` : ""}
              ${(t.status === "FAILED" || t.status === "REQUIRES_REVIEW") ? `<button class="btn btn-gold" id="retryTaskBtn" data-cid="${esc(t.campaign_id || "")}" data-tid="${esc(t.task_id || "")}">Retry Task</button>` : ""}
              ${t.output_local_path ? `<button class="btn js-copy" data-path="${esc(t.output_local_path)}">Copy Output Path</button>` : ""}
              <button class="btn" data-sel-type="overview" data-sel-id="overview">Back to Overview</button>
            </div>
          </div>

          <div class="split-pane">
            <div class="pane-col">
              <div class="col-title"><span>Task Details &amp; Produced Files</span><span>${files.length} files</span></div>
              <div class="pane-scroll">
                <div class="meta-grid">
                  <div class="meta-tile"><div class="k">Task ID</div><div class="v">${esc(t.task_id)}</div></div>
                  <div class="meta-tile"><div class="k">Assigned Agent</div><div class="v">${esc(t.agent)}</div></div>
                  <div class="meta-tile"><div class="k">Phase</div><div class="v">${esc(t.phase)}</div></div>
                  <div class="meta-tile"><div class="k">Elapsed Time</div><div class="v" style="color:var(--gold-soft)">${fmtTime(t.elapsed_seconds)}</div></div>
                  <div class="meta-tile"><div class="k">Started / Updated</div><div class="v">${esc(t.started_at || t.updated_at || "—")}</div></div>
                  <div class="meta-tile"><div class="k">Completed At</div><div class="v">${esc(t.completed_at || "In progress / pending")}</div></div>
                </div>

                ${t.error ? `<div class="prob error"><div style="font-weight:700">Task Error / Blocker</div><div>${esc(t.error)}</div></div>` : ""}

                <div class="well-box">
                  <div class="sub" style="font-weight:700;margin-bottom:3px">Completion Evidence &amp; Dependencies</div>
                  <div style="font-size:12.5px">${esc((t.completion_evidence && typeof t.completion_evidence === "object") ? (t.completion_evidence.summary ? `${t.completion_evidence.decision ? t.completion_evidence.decision + ": " : ""}${t.completion_evidence.summary}` : JSON.stringify(t.completion_evidence)) : (t.completion_evidence || "Awaiting completion evidence"))}</div>
                  <div class="sub" style="margin-top:5px">Dependencies: ${esc((t.dependencies || []).join(", ") || "None")}</div>
                </div>

                <div class="col-title" style="margin-top:10px"><span>Related Local Files (Click to Preview)</span></div>
                ${files.length
                  ? files.map(f => `
                    <div class="f-item ${chosenFile && f.local_path === chosenFile.local_path ? "active" : ""}" data-preview-path="${esc(f.local_path)}">
                      <div class="f-thumb">${f.kind === "image" ? `<img src="${esc(f.viewer_url)}" alt="${esc(f.name)}" loading="lazy" />` : esc(f.kind)}</div>
                      <div style="min-width:0;flex:1">
                        <div style="font-size:12px;font-weight:600">${esc(f.name)}</div>
                        <div class="mono-path" style="font-size:10px">${esc(f.local_path)}</div>
                        <div class="sub">${fmtBytes(f.size_bytes)} • ${esc(f.modified_at)}</div>
                      </div>
                      <button class="btn js-copy" data-path="${esc(f.local_path)}">Copy</button>
                    </div>`).join("")
                  : `<div class="well-box sub">No local output files detected yet for this task.</div>`}

                <div class="col-title" style="margin-top:10px"><span>Task Event History</span><span>${(t.related_activity || []).length}</span></div>
                ${(t.related_activity || []).length
                  ? t.related_activity.map(a => `
                    <div class="well-box" style="padding:8px 11px;margin-bottom:6px">
                      <div style="font-size:12px"><b>${esc(a.event)}</b> <span class="sub">• ${esc(a.timestamp)}</span></div>
                      <div class="sub">${esc(a.detail)}</div>
                    </div>`).join("")
                  : `<div class="sub">No events recorded for this task ID yet.</div>`}
              </div>
            </div>

            <div class="pane-col">
              <div class="col-title">
                <span id="pvTitle">Output Preview</span>
                <div style="display:flex;gap:6px">
                  <button class="btn js-copy" id="pvCopyBtn" data-path="">Copy Path</button>
                  <a class="btn btn-gold" id="pvOpenBtn" target="_blank" rel="noopener">Open Raw</a>
                </div>
              </div>
              <div class="mono-path" id="pvPath" style="margin-bottom:8px"></div>
              <div class="preview-well" id="inlinePreviewBox"></div>
            </div>
          </div>`;

        window.__CURRENT_FILES = files;
        loadInlinePreview(chosenFile || { local_path: t.output_local_path || "" });
        const appBtn = document.getElementById("approveTaskBtn");
        if (appBtn) {
          appBtn.onclick = async () => {
            const r = await fetch("/api/tasks/approve", {
              method: "POST",
              headers: {"Content-Type": "application/json"},
              body: JSON.stringify({ campaign_id: appBtn.getAttribute("data-cid"), task_id: appBtn.getAttribute("data-tid"), decision: "APPROVED" }),
            }).then(x => x.json());
            showToast(r.status ? ("Task updated -> " + r.status) : (r.error || "Approval failed"));
            refresh(true);
          };
        }
        const rejBtn = document.getElementById("rejectTaskBtn");
        if (rejBtn) {
          rejBtn.onclick = async () => {
            const r = await fetch("/api/tasks/approve", {
              method: "POST",
              headers: {"Content-Type": "application/json"},
              body: JSON.stringify({ campaign_id: rejBtn.getAttribute("data-cid"), task_id: rejBtn.getAttribute("data-tid"), decision: "REJECTED", notes: "Rejected in dashboard" }),
            }).then(x => x.json());
            showToast(r.status ? ("Task updated -> " + r.status) : (r.error || "Reject failed"));
            refresh(true);
          };
        }
        const retBtn = document.getElementById("retryTaskBtn");
        if (retBtn) {
          retBtn.onclick = async () => {
            const r = await fetch("/api/tasks/retry", {
              method: "POST",
              headers: {"Content-Type": "application/json"},
              body: JSON.stringify({ campaign_id: retBtn.getAttribute("data-cid"), task_id: retBtn.getAttribute("data-tid") }),
            }).then(x => x.json());
            showToast(r.status ? ("Requeued task -> " + r.status) : (r.error || "Retry failed"));
            refresh(true);
          };
        }
        return;
      }

      if (selected.type === "section") {
        const sec = (d.sections || []).find(s => s.id === selected.id) || (d.sections || [])[0];
        const rawFiles = sec.files || [];
        const subfolders = Array.from(new Set(rawFiles.map(f => {
          const norm = (f.rel_path || "").replace(/\\\\/g, "/");
          const parts = norm.split("/");
          return parts.length > 2 ? parts.slice(2, -1).join("/") || "root" : "root";
        }))).sort();
        if (sectionSubfolder !== "all" && !subfolders.includes(sectionSubfolder)) sectionSubfolder = "all";

        const q = sectionSearch.trim().toLowerCase();
        const files = rawFiles.filter(f => {
          const norm = (f.rel_path || "").replace(/\\\\/g, "/");
          const parts = norm.split("/");
          const sf = parts.length > 2 ? parts.slice(2, -1).join("/") || "root" : "root";
          if (sectionSubfolder !== "all" && sf !== sectionSubfolder) return false;
          return !q || (f.local_path + " " + f.name).toLowerCase().includes(q);
        });
        const chosenFile = files.find(f => f.local_path === activePreviewPath) || files[0] || null;

        const chevSvg = `<svg class="dd-chevron" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z" clip-rule="evenodd"/></svg>`;
        const sfOptions = ["all", ...subfolders];
        const filterDdHtml = `
          <div class="clay-dd" id="secFilterDd" style="min-width:175px">
            <button type="button" class="clay-dd-trigger" data-dd-toggle="secFilterDd">
              <span class="clay-dd-left"><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(sectionSubfolder === "all" ? "All Subfolders" : sectionSubfolder)}</span></span>
              ${chevSvg}
            </button>
            <div class="clay-dd-menu">
              ${sfOptions.map(sf => `
                <button type="button" class="clay-dd-item ${sectionSubfolder === sf ? "active" : ""}" data-sf-val="${esc(sf)}">
                  <span style="font-size:12px">${esc(sf === "all" ? "All Subfolders" : sf)}</span>
                  ${sectionSubfolder === sf ? `<span class="clay-dd-check"></span>` : ""}
                </button>`).join("")}
            </div>
          </div>`;

        const refCats = [
          ["auto", "Auto-Sort by File Type", "images / videos / audio / docs"],
          ["images", "Images & Visuals", "user-supplied/images"],
          ["videos", "Videos & Reels", "user-supplied/videos"],
          ["audio", "Audio & Voiceover", "user-supplied/audio"],
          ["competitors", "Competitors Captures", "user-supplied/competitors"],
          ["documents", "Documents & Briefs", "user-supplied/documents"],
        ];
        const effectiveCat = sec.id === "competitors" && uploadCategory === "auto" ? "competitors" : uploadCategory;
        const activeCatMeta = refCats.find(c => c[0] === effectiveCat) || refCats[0];
        const showUpload = sec.id === "my-references" || sec.id === "competitors";
        const uploadHtml = showUpload ? `
          <div class="upload-wrap">
            <div class="upload-toolbar">
              <div class="clay-dd" id="refCatDropdown" style="min-width:210px">
                <button type="button" class="clay-dd-trigger" data-dd-toggle="refCatDropdown">
                  <span class="clay-dd-left">
                    <span class="clay-dd-dot">${esc(activeCatMeta[0][0].toUpperCase())}</span>
                    <span style="font-size:12px">${esc(activeCatMeta[1])}</span>
                  </span>
                  ${chevSvg}
                </button>
                <div class="clay-dd-menu">
                  ${refCats.map(([cid, clabel, csub]) => `
                    <button type="button" class="clay-dd-item ${effectiveCat === cid ? "active" : ""}" data-up-cat="${esc(cid)}">
                      <div>
                        <div style="font-size:12px;font-weight:600">${esc(clabel)}</div>
                        <div class="mono-path" style="font-size:10px">${esc(csub)}</div>
                      </div>
                      ${effectiveCat === cid ? `<span class="clay-dd-check"></span>` : ""}
                    </button>`).join("")}
                </div>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                <button type="button" class="btn btn-gold" id="upFilesBtn">+ Add Files</button>
                <button type="button" class="btn" id="upFolderBtn">Add Folder</button>
              </div>
            </div>
            <input type="file" id="upFileInput" multiple class="sr-only-input" />
            <input type="file" id="upFolderInput" webkitdirectory directory multiple class="sr-only-input" />
            <div class="drop-surface" id="upDropZone" title="Click, drop multiple files/folders, or press Ctrl+V to paste">
              <div style="display:flex;align-items:center;gap:10px;min-width:0;flex:1">
                <div class="drop-icon">+</div>
                <div style="min-width:0">
                  <div style="font-size:12px;font-weight:700;color:#e4ebf7">Drop multiple files or folders here</div>
                  <div class="sub" style="margin-top:2px">Click to browse, drag batch in, or paste image (Ctrl+V) • ${esc(activeCatMeta[2])}</div>
                </div>
              </div>
            </div>
            <div class="uq-list" id="uploadQueue"></div>
          </div>` : "";

        pane.innerHTML = `
          <div class="clay-card head-card" style="position:relative;z-index:25">
            <div style="min-width:0;flex:1">
              <h1 style="margin:0;font-size:18px">${esc(sec.title)}</h1>
              <div class="mono-path" style="margin-top:4px">${esc(sec.local_path)}</div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
              ${filterDdHtml}
              <input id="secSearchInput" type="search" placeholder="Filter local files..." value="${esc(sectionSearch)}" />
              <button class="btn js-copy" data-path="${esc(sec.local_path)}">Copy Folder Path</button>
            </div>
          </div>

          <div class="split-pane">
            <div class="pane-col">
              <div class="col-title"><span>Local Files</span><span>${files.length} items</span></div>
              ${uploadHtml}
              <div class="pane-scroll">
                ${files.length
                  ? files.map(f => {
                    const isUserSup = String(f.rel_path || "").replace(/\\\\/g, "/").includes("references/user-supplied/");
                    return `
                    <div class="f-item ${chosenFile && f.local_path === chosenFile.local_path ? "active" : ""}" data-preview-path="${esc(f.local_path)}">
                      <div class="f-thumb">${f.kind === "image" ? `<img src="${esc(f.viewer_url)}" alt="${esc(f.name)}" loading="lazy" />` : esc(f.kind)}</div>
                      <div style="min-width:0;flex:1">
                        <div style="font-size:12px;font-weight:600">${esc(f.name)}</div>
                        <div class="mono-path" style="font-size:10px">${esc(f.local_path)}</div>
                        <div class="sub">${fmtBytes(f.size_bytes)} • ${esc(f.modified_at)}</div>
                      </div>
                      <div style="display:flex;gap:5px;align-items:center">
                        <button class="btn js-copy" data-path="${esc(f.local_path)}">Copy</button>
                        ${isUserSup ? `<button class="btn-del" data-del-ref="${esc(f.local_path)}" title="Remove uploaded reference">×</button>` : ""}
                      </div>
                    </div>`;
                  }).join("")
                  : `<div class="well-box sub">No files yet — drag &amp; drop files above to add references right away.</div>`}
              </div>
            </div>

            <div class="pane-col">
              <div class="col-title">
                <span id="pvTitle">File Preview</span>
                <div style="display:flex;gap:6px">
                  <button class="btn js-copy" id="pvCopyBtn" data-path="">Copy Path</button>
                  <a class="btn btn-gold" id="pvOpenBtn" target="_blank" rel="noopener">Open Raw</a>
                </div>
              </div>
              <div class="mono-path" id="pvPath" style="margin-bottom:8px"></div>
              <div class="preview-well" id="inlinePreviewBox"></div>
            </div>
          </div>`;

        window.__CURRENT_FILES = files;
        loadInlinePreview(chosenFile);
        renderUploadQueueDom();
        const upZone = document.getElementById("upDropZone");
        const upInp = document.getElementById("upFileInput");
        const upFolderInp = document.getElementById("upFolderInput");
        const upFilesBtn = document.getElementById("upFilesBtn");
        const upFolderBtn = document.getElementById("upFolderBtn");
        if (upFilesBtn && upInp) upFilesBtn.onclick = (e) => { e.stopPropagation(); upInp.click(); };
        if (upFolderBtn && upFolderInp) upFolderBtn.onclick = (e) => { e.stopPropagation(); upFolderInp.click(); };
        if (upZone && upInp) {
          upZone.onclick = () => upInp.click();
          upZone.ondragenter = (e) => { e.preventDefault(); e.stopPropagation(); upZone.classList.add("drag-over"); };
          upZone.ondragover = (e) => { e.preventDefault(); e.stopPropagation(); upZone.classList.add("drag-over"); };
          upZone.ondragleave = (e) => { e.preventDefault(); e.stopPropagation(); if (!upZone.contains(e.relatedTarget)) upZone.classList.remove("drag-over"); };
          upZone.ondrop = async (e) => {
            e.preventDefault(); e.stopPropagation();
            upZone.classList.remove("drag-over");
            document.getElementById("globalDropOverlay")?.classList.remove("active");
            const dropped = await extractDroppedFiles(e.dataTransfer);
            enqueueFiles(dropped, effectiveCat);
          };
        }
        if (upInp) {
          upInp.onchange = () => {
            if (upInp.files && upInp.files.length) enqueueFiles(upInp.files, effectiveCat);
            upInp.value = "";
          };
        }
        if (upFolderInp) {
          upFolderInp.onchange = () => {
            if (upFolderInp.files && upFolderInp.files.length) enqueueFiles(upFolderInp.files, effectiveCat);
            upFolderInp.value = "";
          };
        }
        const inp = document.getElementById("secSearchInput");
        if (inp) {
          inp.oninput = (e) => {
            sectionSearch = e.target.value;
            renderMain(lastPayload, true);
            const nextInp = document.getElementById("secSearchInput");
            if (nextInp) {
              nextInp.focus();
              nextInp.setSelectionRange(sectionSearch.length, sectionSearch.length);
            }
          };
        }
        return;
      }

      // Overview & Health (fits cleanly in single-screen pane)
      const activeMode = (d.brand && d.brand.reference_mode) || "auto";
      document.querySelectorAll(".mode-btn").forEach(btn => {
        btn.classList.toggle("active", btn.getAttribute("data-mode") === activeMode);
      });

      const s = d.summary || {};
      const h = d.health || {};
      const dims = h.dimensions || {};
      const gal = d.gallery || [];
      const dimLabels = [
        ["provenance", "Provenance"],
        ["security_and_isolation", "Isolation & Security"],
        ["schema_integrity", "Schema Integrity"],
        ["approval_governance", "Approval Gates"],
        ["editorial_quality", "Editorial Quality"],
        ["workflow_readiness", "Workflow Coverage"],
      ];
      const refMode = (d.brand && d.brand.reference_mode) || "auto";
      const modePill = refMode === "user_references"
        ? `<span class="pill WAITING_FOR_APPROVAL">MODE: MY REFERENCES (USER END)</span>`
        : `<span class="pill COMPLETED">MODE: AUTO SYSTEM</span>`;
      pane.innerHTML = `
        <div class="clay-card head-card">
          <div style="min-width:0;flex:1">
            <div style="display:flex;align-items:center;gap:9px;flex-wrap:wrap">
              <h1 style="margin:0;font-size:18px">${esc((d.brand && d.brand.brand_name) || "Workspace")} — Marketing Operating System</h1>
              ${modePill}
            </div>
            <div class="mono-path" style="margin-top:3px">${esc(refMode === "user_references" ? ((d.brand && d.brand.user_supplied_root) || "") : ((d.brand && d.brand.local_path) || d.workspace || ""))}</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            ${refMode === "user_references" ? `<button class="btn btn-gold" data-sel-type="section" data-sel-id="my-references">Open My References Drop</button>` : ""}
            <button class="btn js-copy" data-path="${esc((d.brand && d.brand.local_path) || d.workspace || "")}">Copy Brand Path</button>
            <button class="btn" id="healWsBtn">Auto-Heal &amp; Sync</button>
            <button class="btn" id="detectRefsBtn">Run Gap Check</button>
            <button class="btn btn-gold" id="exportBriefBtn">Export Brief</button>
          </div>
        </div>

        <div class="ov-scroll">
          <div class="kpis">
            <div class="kpi"><div class="sub">Done Tasks</div><div class="kpi-val" style="color:var(--green)">${s.done || 0} / ${s.total_tasks || 0}</div></div>
            <div class="kpi"><div class="sub">Running / Approval</div><div class="kpi-val" style="color:var(--blue)">${(s.running || 0) + (s.waiting || 0)}</div></div>
            <div class="kpi"><div class="sub">Problems &amp; Notices</div><div class="kpi-val" style="color:var(--amber)">${s.problems || 0}</div></div>
            <div class="kpi"><div class="sub">Time / ETA</div><div class="kpi-val" style="color:var(--gold-soft)" id="ovTime">${fmtTime(s.elapsed_seconds)}</div></div>
          </div>

          <div class="stages">
            ${(d.stages || []).map(st => `<div class="stage"><span class="st-dot ${esc(st.state)}"></span><span>${esc(st.name)}</span></div>`).join("")}
          </div>

          <div class="clay-card" id="healthPanel">
            <div class="col-title">
              <span>Brand Health &amp; Readiness (6 Dimensions)</span>
              <span class="pill COMPLETED">Health: ${h.health_score ?? "—"}/100 (Grade ${esc(h.grade || "?")})</span>
            </div>
            <div class="health-grid">
              ${dimLabels.map(([k, lbl]) => {
                const v = Number(dims[k] ?? 0);
                return `<div class="dim-card"><div class="dim-top"><span>${esc(lbl)}</span><b>${v}%</b></div><div class="dim-bar"><div class="dim-fill" style="width:${v}%"></div></div></div>`;
              }).join("")}
            </div>
            <div class="sub" style="margin-top:8px">${(h.recommendations || []).map(r => "• " + esc(r)).join(" | ")}</div>
          </div>

          <div class="split-pane" style="flex:none">
            <div class="pane-col" style="max-height:290px">
              <div class="col-title"><span>Problems &amp; Notices</span><span>${(d.problems || []).length}</span></div>
              <div class="pane-scroll">
                ${(d.problems || []).length
                  ? d.problems.map(p => `<div class="prob ${esc(p.severity)}"><b>${esc(p.title)}</b><div class="sub">${esc(p.detail)}</div><div class="mono-path">${esc(p.local_path || "")}</div></div>`).join("")
                  : `<div class="prob info"><b>All clear</b><div class="sub">Zero errors or blockers detected.</div></div>`}
              </div>
            </div>
            <div class="pane-col" style="max-height:290px">
              <div class="col-title"><span>Unique Visual Gallery</span><span>${gal.length} unique media</span></div>
              <div class="pane-scroll">
                <div class="gallery" id="galleryGrid">
                  ${gal.length
                    ? gal.map(g => `
                      <div class="media-card" data-jump-sec="${esc(g.section_id || (g.section.toLowerCase().includes("edited") ? "edited-videos" : "image-campaign"))}" data-preview-path="${esc(g.local_path)}">
                        <div class="media-thumb">${g.kind === "image" ? `<img src="${esc(g.viewer_url)}" alt="${esc(g.name)}" loading="lazy" />` : esc(g.kind)}</div>
                        <div style="font-size:11px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(g.name)}</div>
                        <div class="sub">${(g.locations || []).length > 1 ? ((g.locations || []).length + " synced copies") : "1 local file"}</div>
                      </div>`).join("")
                    : `<div class="sub">No visual assets yet.</div>`}
                </div>
              </div>
            </div>
          </div>

          <div class="split-pane" style="flex:none">
            <div class="pane-col" style="max-height:280px">
              <div class="col-title"><span>Approvals, Failed Tasks &amp; Cost Telemetry</span><span>Est. $${Number((d.cost_summary || {}).estimated_cost_usd || 0).toFixed(4)}</span></div>
              <div class="pane-scroll">
                ${(d.tasks || []).filter(t => t.status === "WAITING_FOR_APPROVAL" || t.status === "FAILED").map(t => `
                  <div class="prob ${t.status === "FAILED" ? "error" : ""}">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
                      <b>${esc(t.task_id)} (${esc(t.status)})</b>
                      <div style="display:flex;gap:5px">
                        ${t.status === "WAITING_FOR_APPROVAL" ? `<button class="btn btn-gold" data-ov-approve="${esc(t.task_id)}" data-cid="${esc(t.campaign_id || "")}">Approve</button><button class="btn" data-ov-reject="${esc(t.task_id)}" data-cid="${esc(t.campaign_id || "")}">Reject</button>` : ""}
                        ${t.status === "FAILED" ? `<button class="btn btn-gold" data-ov-retry="${esc(t.task_id)}" data-cid="${esc(t.campaign_id || "")}">Retry</button>` : ""}
                      </div>
                    </div>
                    <div class="sub">${esc(t.objective || t.error || "")}</div>
                  </div>`).join("") || `<div class="prob info"><b>No pending approvals or failed tasks</b><div class="sub">API calls: ${(d.cost_summary || {}).api_calls || 0} • Generations: ${(d.cost_summary || {}).generation_attempts || 0}</div></div>`}
              </div>
            </div>
            <div class="pane-col" style="max-height:280px">
              <div class="col-title"><span>Brand Memory, QA &amp; Performance</span><span>v${(d.memory || {}).version || 1}</span></div>
              <div class="pane-scroll">
                <div class="well-box" style="margin-bottom:8px">
                  <div class="sub"><b>Claims:</b> ${((d.memory || {}).approved_claims || []).length} approved, ${((d.memory || {}).prohibited_claims || []).length} prohibited • <b>Versions:</b> ${(d.brand_versions || []).length}</div>
                  ${((d.memory || {}).pending_proposals || []).filter(p => p.status === "PENDING_APPROVAL").map(p => `
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-top:6px">
                      <span class="sub">Proposal ${esc(p.proposal_id)}: ${esc(p.field)} = ${esc(JSON.stringify(p.value))}</span>
                      <button class="btn btn-gold" data-approve-prop="${esc(p.proposal_id)}">Approve</button>
                    </div>`).join("")}
                </div>
                ${(d.qa_reports || []).slice(0, 4).map(q => `
                  <div class="prob ${q.publication_ready ? "info" : "error"}">
                    <b>QA ${esc(q.verdict)} (${q.publication_ready ? "Publication Ready" : "Blocked"})</b>${q.campaign_id ? ` <span class="sub">• ${esc(q.campaign_id)}</span>` : ""}
                    <div class="sub">Infra: ${(q.infrastructure_health || {}).score ?? "—"}% • Creative: ${(q.creative_quality || {}).score ?? "—"}%</div>
                  </div>`).join("")}
                ${(d.analytics || []).slice(0, 2).map(a => `
                  <div class="prob info">
                    <b>Analytics (${esc(a.campaign_id)})</b>
                    <div class="sub">${a.performance_data_supplied ? esc(JSON.stringify(a.performance_metrics)) : "No empirical metrics supplied yet."}</div>
                  </div>`).join("")}
              </div>
            </div>
          </div>
        </div>`;

      const healBtn = document.getElementById("healWsBtn");
      if (healBtn) {
        healBtn.onclick = async () => {
          const res = await fetch("/api/workspace/heal", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({brand_id: currentBrand}) });
          const r = await res.json();
          const b0 = (r.brands && r.brands[0]) || {};
          showToast("Synced & healed! Health: " + (b0.health_score ?? "OK") + " (fixed " + (b0.companion_txt_repaired || 0) + " .txt)");
          refresh(true);
        };
      }
      const detBtn = document.getElementById("detectRefsBtn");
      if (detBtn) {
        detBtn.onclick = async () => {
          const res = await fetch("/api/references/detect", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({brand_id: currentBrand, workflow: "all"}) });
          const r = await res.json();
          showToast(r.needs_auto_research ? ("Gaps detected: " + (r.missing_items || []).length + " workflow(s)") : "All 5 workflow references verified!");
          refresh(true);
        };
      }
      const expBtn = document.getElementById("exportBriefBtn");
      if (expBtn) {
        expBtn.onclick = async () => {
          const res = await fetch("/api/brief/export", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({brand_id: currentBrand}) });
          const r = await res.json();
          showToast("Exported brief: " + (r.md_path || ""));
          await refresh(true);
          if (r.md_path) {
            selected = { type: "section", id: "system" };
            activePreviewPath = r.md_path;
            renderSidebar(lastPayload);
            renderMain(lastPayload, true);
          }
        };
      }
    }

    function applyState(d, force = false) {
      if (!force && d.signature && d.signature === lastSig && lastPayload && lastPayload.brand && d.brand && lastPayload.brand.brand_id === d.brand.brand_id) {
        return;
      }
      lastSig = d.signature || "";
      lastPayload = d;
      if (d.brand) currentBrand = d.brand.brand_id;

      const brands = d.brands || [];
      const activeBrandObj = brands.find(b => b.brand_id === currentBrand) || d.brand;
      document.getElementById("brandDdDot").textContent = ((activeBrandObj && activeBrandObj.brand_name) || "B").slice(0, 1).toUpperCase();
      document.getElementById("brandDdLabel").textContent = (activeBrandObj && activeBrandObj.brand_name) || "No brands";
      document.getElementById("brandDdMenu").innerHTML = brands.map(b => {
        const isSel = b.brand_id === currentBrand;
        return `<button type="button" class="clay-dd-item ${isSel ? "active" : ""}" role="option" aria-selected="${isSel}" data-brand="${esc(b.brand_id)}">
          <div style="min-width:0;flex:1"><div style="font-weight:600;font-size:12.5px">${esc(b.brand_name)}</div><div class="mono-path" style="font-size:10px">${esc(b.local_path)}</div></div>
          ${isSel ? `<span class="clay-dd-check"></span>` : ""}
        </button>`;
      }).join("");

      const activeMode = (d.brand && d.brand.reference_mode) || "auto";
      document.querySelectorAll(".mode-btn").forEach(btn => {
        btn.classList.toggle("active", btn.getAttribute("data-mode") === activeMode);
      });

      const s = d.summary || {};
      baseElapsed = Number(s.elapsed_seconds || 0);
      baseFetchTs = Date.now();
      hasRunningTask = Number(s.running || 0) > 0;
      document.getElementById("pctText").textContent = (s.progress_pct || 0) + "%";
      document.getElementById("barFill").style.width = (s.progress_pct || 0) + "%";
      document.getElementById("sbDone").textContent = s.done || 0;
      document.getElementById("sbRun").textContent = (s.running || 0) + (s.waiting || 0);
      document.getElementById("sbProb").textContent = s.problems || 0;
      document.getElementById("sbTime").textContent = fmtTime(baseElapsed);

      renderSidebar(d);
      renderMain(d, force);
    }

    async function refresh(force = false) {
      try {
        const q = currentBrand ? ("?brand=" + encodeURIComponent(currentBrand)) : "";
        const res = await fetch("/api/status" + q);
        if (!res.ok) return;
        const d = await res.json();
        applyState(d, force);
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
          applyState(JSON.parse(ev.data), false);
          document.getElementById("liveText").textContent = "LIVE SSE";
        } catch {}
      });
      es.onerror = () => {
        sseConnected = false;
        document.getElementById("liveText").textContent = "RECONNECTING...";
      };
    }

    const brandDd = document.getElementById("brandDropdown");
    const brandTrigger = document.getElementById("brandDdTrigger");
    const nbToggle = document.getElementById("newBrandToggleBtn");
    const nbPanel = document.getElementById("newBrandPanel");
    if (nbToggle && nbPanel) {
      nbToggle.onclick = () => {
        const vis = nbPanel.style.display === "flex";
        nbPanel.style.display = vis ? "none" : "flex";
        if (!vis) document.getElementById("nbNameInput")?.focus();
      };
      document.getElementById("nbCancelBtn").onclick = () => { nbPanel.style.display = "none"; };
      document.getElementById("nbCreateBtn").onclick = async () => {
        const name = (document.getElementById("nbNameInput")?.value || "").trim();
        const industry = (document.getElementById("nbIndInput")?.value || "").trim() || "General";
        const website = (document.getElementById("nbWebInput")?.value || "").trim();
        if (!name) { showToast("Enter a brand name first"); return; }
        const r = await fetch("/api/brand/new", {
          method: "POST",
          headers: {"Content-Type":"application/json"},
          body: JSON.stringify({ name, industry, website }),
        }).then(x => x.json());
        if (r.brand_id) {
          nbPanel.style.display = "none";
          currentBrand = r.brand_id;
          selected = { type: "overview", id: "overview" };
          showToast("Created brand: " + name);
          refresh(true);
          connectSSE();
        } else {
          showToast(r.error || "Could not create brand");
        }
      };
    }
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
        selected = { type: "overview", id: "overview" };
        activePreviewPath = "";
        fetch("/api/brand/select", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({brand_id: nextBrand}) }).catch(() => {});
        refresh(true);
        connectSSE();
      }
    });

    document.addEventListener("click", (e) => {
      const ddToggle = e.target.closest("[data-dd-toggle]");
      if (ddToggle) {
        e.stopPropagation();
        const id = ddToggle.getAttribute("data-dd-toggle");
        const box = document.getElementById(id);
        document.querySelectorAll(".clay-dd.open").forEach(el => { if (el.id !== id) el.classList.remove("open"); });
        if (box) box.classList.toggle("open");
        return;
      }
      if (!e.target.closest(".clay-dd")) {
        document.querySelectorAll(".clay-dd.open").forEach(el => el.classList.remove("open"));
        brandTrigger.setAttribute("aria-expanded", "false");
      }
      const catItem = e.target.closest("[data-up-cat]");
      if (catItem) {
        uploadCategory = catItem.getAttribute("data-up-cat") || "images";
        if (lastPayload) renderMain(lastPayload, true);
        return;
      }
      const sfItem = e.target.closest("[data-sf-val]");
      if (sfItem) {
        sectionSubfolder = sfItem.getAttribute("data-sf-val") || "all";
        if (lastPayload) renderMain(lastPayload, true);
        return;
      }
      const grpBtn = e.target.closest("[data-sb-group]");
      if (grpBtn) {
        const g = grpBtn.getAttribute("data-sb-group");
        if (closedGroups.has(g)) closedGroups.delete(g);
        else closedGroups.add(g);
        if (lastPayload) renderSidebar(lastPayload);
        return;
      }
      const cp = e.target.closest(".js-copy");
      if (cp) {
        e.stopPropagation();
        copyPath(cp.getAttribute("data-path"));
        return;
      }
      const modeBtn = e.target.closest(".mode-btn");
      if (modeBtn && currentBrand) {
        const nextMode = modeBtn.getAttribute("data-mode");
        fetch("/api/brand/mode", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ brand_id: currentBrand, mode: nextMode }),
        }).then(() => {
          showToast(nextMode === "user_references" ? "Switched to My References Mode" : "Switched to Auto System Mode");
          if (nextMode === "user_references") {
            selected = { type: "section", id: "my-references" };
            activePreviewPath = "";
          }
          refresh(true);
        }).catch(() => {});
        return;
      }
      const navBtn = e.target.closest("[data-sel-type]");
      if (navBtn) {
        selected = { type: navBtn.getAttribute("data-sel-type"), id: navBtn.getAttribute("data-sel-id") };
        activePreviewPath = "";
        sectionSubfolder = "all";
        if (lastPayload) {
          renderSidebar(lastPayload);
          renderMain(lastPayload, true);
        }
        return;
      }
      const stTab = e.target.closest("[data-st-tab]");
      if (stTab) {
        studioTab = stTab.getAttribute("data-st-tab") || "architect";
        if (lastPayload) renderMain(lastPayload, true);
        return;
      }
      const stSc = e.target.closest("[data-st-scene]");
      if (stSc) {
        studioSceneId = stSc.getAttribute("data-st-scene") || "";
        if (lastPayload) renderMain(lastPayload, true);
        return;
      }
      const uqDis = e.target.closest("[data-uq-dismiss]");
      if (uqDis) {
        const uid = Number(uqDis.getAttribute("data-uq-dismiss"));
        uploadQueue = uploadQueue.filter(q => {
          if (q.uid === uid && q.thumbUrl) URL.revokeObjectURL(q.thumbUrl);
          return q.uid !== uid;
        });
        renderUploadQueueDom();
        return;
      }
      if (e.target.closest("#uqClearBtn")) {
        uploadQueue = uploadQueue.filter(q => {
          if (q.status === "done") { if (q.thumbUrl) URL.revokeObjectURL(q.thumbUrl); return false; }
          return true;
        });
        renderUploadQueueDom();
        return;
      }
      const delRef = e.target.closest("[data-del-ref]");
      if (delRef && currentBrand) {
        e.stopPropagation();
        const delPath = delRef.getAttribute("data-del-ref");
        fetch("/api/references/delete", {
          method: "POST",
          headers: {"Content-Type":"application/json"},
          body: JSON.stringify({ brand_id: currentBrand, local_path: delPath }),
        }).then(r => r.json()).then(res => {
          if (res.deleted) {
            if (activePreviewPath === delPath) activePreviewPath = "";
            showToast("Removed " + (delPath || "").split(/[\\\\/]/).pop());
            refresh(true);
          } else {
            showToast(res.error || "Could not delete file");
          }
        }).catch(() => {});
        return;
      }
      const ovApprove = e.target.closest("[data-ov-approve]");
      if (ovApprove) {
        fetch("/api/tasks/approve", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ campaign_id: ovApprove.getAttribute("data-cid"), task_id: ovApprove.getAttribute("data-ov-approve"), decision: "APPROVED" }),
        }).then(r => r.json()).then(res => {
          showToast(res.status ? ("Approved -> " + res.status) : (res.error || "Approval failed"));
          refresh(true);
        }).catch(() => showToast("Network error approving task"));
        return;
      }
      const ovReject = e.target.closest("[data-ov-reject]");
      if (ovReject) {
        fetch("/api/tasks/approve", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ campaign_id: ovReject.getAttribute("data-cid"), task_id: ovReject.getAttribute("data-ov-reject"), decision: "REJECTED", notes: "Rejected in dashboard" }),
        }).then(r => r.json()).then(res => {
          showToast(res.status ? ("Rejected -> " + res.status) : (res.error || "Reject failed"));
          refresh(true);
        }).catch(() => showToast("Network error rejecting task"));
        return;
      }
      const ovRetry = e.target.closest("[data-ov-retry]");
      if (ovRetry) {
        fetch("/api/tasks/retry", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ campaign_id: ovRetry.getAttribute("data-cid"), task_id: ovRetry.getAttribute("data-ov-retry") }),
        }).then(r => r.json()).then(res => {
          showToast(res.status ? ("Retried -> " + res.status) : (res.error || "Retry failed"));
          refresh(true);
        }).catch(() => showToast("Network error retrying task"));
        return;
      }
      const appProp = e.target.closest("[data-approve-prop]");
      if (appProp && currentBrand) {
        fetch("/api/memory/approve", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ brand_id: currentBrand, proposal_id: appProp.getAttribute("data-approve-prop"), decision: "APPROVED" }),
        }).then(r => r.json()).then(res => {
          showToast(res.brand_id ? "Memory proposal approved" : (res.error || "Proposal update failed"));
          refresh(true);
        }).catch(() => showToast("Network error approving proposal"));
        return;
      }
      const fItem = e.target.closest("[data-preview-path]");
      if (fItem && !e.target.closest(".js-copy") && !e.target.closest("[data-del-ref]")) {
        const jumpSec = fItem.getAttribute("data-jump-sec");
        const targetPath = fItem.getAttribute("data-preview-path");
        if (jumpSec && lastPayload) {
          selected = { type: "section", id: jumpSec };
          activePreviewPath = targetPath;
          renderSidebar(lastPayload);
          renderMain(lastPayload, true);
          return;
        }
        const match = (window.__CURRENT_FILES || []).find(x => x.local_path === targetPath);
        if (match) loadInlinePreview(match);
      }
    });

    let globalDragDepth = 0;
    const globalDropEl = document.getElementById("globalDropOverlay");
    const globalDropHint = document.getElementById("globalDropHint");
    function hasDragFiles(e) {
      return e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
    }
    window.addEventListener("dragenter", (e) => {
      if (!hasDragFiles(e)) return;
      e.preventDefault();
      globalDragDepth++;
      const tgtCat = (selected.type === "section" && selected.id === "competitors" && uploadCategory === "auto") ? "competitors" : uploadCategory;
      if (globalDropHint) {
        globalDropHint.textContent = tgtCat === "auto"
          ? "Auto-sorted into My References (images, videos, audio, documents)"
          : ("Saving directly into user-supplied/" + tgtCat);
      }
      if (globalDropEl) globalDropEl.classList.add("active");
    });
    window.addEventListener("dragover", (e) => {
      if (!hasDragFiles(e)) return;
      e.preventDefault();
    });
    window.addEventListener("dragleave", (e) => {
      if (!hasDragFiles(e)) return;
      globalDragDepth = Math.max(0, globalDragDepth - 1);
      if (globalDragDepth === 0 && globalDropEl) globalDropEl.classList.remove("active");
    });
    window.addEventListener("drop", async (e) => {
      if (!hasDragFiles(e)) return;
      e.preventDefault();
      globalDragDepth = 0;
      if (globalDropEl) globalDropEl.classList.remove("active");
      const files = await extractDroppedFiles(e.dataTransfer);
      if (!files.length) return;
      const tgtCat = (selected.type === "section" && selected.id === "competitors" && uploadCategory === "auto") ? "competitors" : uploadCategory;
      if (selected.type !== "section" || (selected.id !== "my-references" && selected.id !== "competitors")) {
        selected = { type: "section", id: "my-references" };
        if (lastPayload) { renderSidebar(lastPayload); renderMain(lastPayload, true); }
      }
      enqueueFiles(files, tgtCat);
    });
    document.addEventListener("paste", (e) => {
      const items = e.clipboardData && e.clipboardData.items ? Array.from(e.clipboardData.items) : [];
      const pastedFiles = [];
      const ts = new Date().toISOString().replace(/[-:.TZ]/g, "").slice(0, 14);
      let idx = 0;
      for (const it of items) {
        if (it.kind === "file") {
          const f = it.getAsFile();
          if (f) {
            const safeName = (!f.name || f.name === "image.png") ? `pasted-${ts}-${++idx}.png` : f.name;
            pastedFiles.push(safeName === f.name ? f : new File([f], safeName, { type: f.type || "image/png" }));
          }
        }
      }
      if (pastedFiles.length) {
        const tgtCat = (selected.type === "section" && selected.id === "competitors" && uploadCategory === "auto") ? "competitors" : uploadCategory;
        enqueueFiles(pastedFiles, tgtCat);
      }
    });

    setInterval(() => {
      if (hasRunningTask) {
        const tStr = fmtTime(baseElapsed + Math.floor((Date.now() - baseFetchTs) / 1000));
        document.getElementById("sbTime").textContent = tStr;
        const ovT = document.getElementById("ovTime");
        if (ovT) ovT.textContent = tStr;
      }
    }, 1000);

    let es = null;
    refresh(true).then(connectSSE);
    setInterval(() => { if (!sseConnected) refresh(false); }, 5000);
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
                if not ctype or target.suffix.lower() in {".md", ".jsonl", ".ps1", ".srt", ".ass", ".csv", ".html", ".htm", ".svg"}:
                    ctype = "text/plain; charset=utf-8"
                data = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'; img-src 'self'; media-src 'self'")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if parsed.path == "/api/prompts/export-scene":
                brand = qs.get("brand", [""])[0]
                camp = qs.get("campaign", [""])[0]
                scene = qs.get("scene", [""])[0]
                root = resolve_dashboard_workspace(workspace_root)
                pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                pline = pp.get_prompt_pipeline(brand, camp, workspace_root=root)
                sc = next((s for s in pline.get("scenes", []) if s.get("scene_id") == slugify(scene)), None)
                if not sc:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.dumps({"brand_id": slugify(brand), "campaign_id": camp, "scene_id": sc["scene_id"], "version": sc["version"], "compiled_flow_prompt": sc["compiled_flow_prompt"]}, indent=2, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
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
            qs = parse_qs(parsed.query)
            ctype = (self.headers.get("Content-Type") or "").lower()
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            max_bytes = 150_000_000
            if length > max_bytes:
                err = json.dumps({"error": "File too large (max 150 MB)"}).encode("utf-8")
                self.send_response(413)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
                return
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            is_raw_upload = parsed.path == "/api/references/upload" and (
                ctype.startswith("application/octet-stream") or "filename" in qs
            )
            body_json = {}
            if not is_raw_upload:
                try:
                    body_json = json.loads(raw_body.decode("utf-8") or "{}")
                except json.JSONDecodeError:
                    body_json = {}

            root = resolve_dashboard_workspace(workspace_root)
            try:
                if parsed.path == "/api/brand/select":
                    wm = _load_mod("workspace_manager", "asset-manager/workspace_manager.py")
                    with _BRAND_WRITE_LOCK:
                        res = wm.select_brand(body_json.get("brand_id", ""), workspace_root=root)
                elif parsed.path == "/api/brand/mode":
                    wm = _load_mod("workspace_manager", "asset-manager/workspace_manager.py")
                    with _BRAND_WRITE_LOCK:
                        res = wm.set_brand_mode(body_json.get("brand_id", ""), body_json.get("mode", "auto"), workspace_root=root)
                elif parsed.path == "/api/references/upload":
                    wm = _load_mod("workspace_manager", "asset-manager/workspace_manager.py")
                    from security.sanitizer import resolve_safe_path
                    if is_raw_upload:
                        bid = slugify(qs.get("brand_id", [""])[0])
                        cat = qs.get("category", ["auto"])[0]
                        fname = Path(str(qs.get("filename", ["reference.bin"])[0])).name
                        raw_bytes = raw_body
                    else:
                        bid = slugify(body_json.get("brand_id", ""))
                        cat = body_json.get("category", "auto")
                        fname = Path(str(body_json.get("filename", "reference.txt"))).name
                        try:
                            raw_bytes = base64.b64decode(body_json.get("content_base64", ""), validate=True)
                        except Exception as exc:
                            raise ValueError("Invalid base64 payload in content_base64.") from exc
                    if not fname or fname in {".", ".."}:
                        raise ValueError("Valid filename is required.")
                    if cat not in {"auto", "images", "videos", "audio", "competitors", "documents"}:
                        raise ValueError(f"Unsupported upload category: {cat}")
                    ext = Path(fname).suffix.lower()
                    if cat == "auto":
                        if ext in IMAGE_EXTS or ext in {".bmp", ".img"}:
                            cat = "images"
                        elif ext in VIDEO_EXTS:
                            cat = "videos"
                        elif ext in AUDIO_EXTS or ext == ".flac":
                            cat = "audio"
                        else:
                            cat = "documents"
                    bdir = resolve_brand_dir(root, bid)
                    if not (bdir / "brand.json").exists():
                        raise FileNotFoundError(f"Brand '{bid}' does not exist.")
                    with _BRAND_WRITE_LOCK:
                        wm.init_brand_tree(bdir)
                        dest = resolve_safe_path(bdir / "references" / "user-supplied" / cat, fname)
                        dest.write_bytes(raw_bytes)
                        ing = wm.ingest_user_references(bid, [dest], category=cat, workspace_root=root)
                    res = {"saved_path": str(dest.resolve()), "category": cat, **ing}
                elif parsed.path == "/api/references/delete":
                    from security.sanitizer import resolve_safe_path
                    bid = slugify(body_json.get("brand_id", ""))
                    raw_path = str(body_json.get("local_path", "")).strip()
                    bdir = resolve_brand_dir(root, bid)
                    if not (bdir / "brand.json").exists():
                        raise FileNotFoundError(f"Brand '{bid}' does not exist.")
                    sup_root = (bdir / "references" / "user-supplied").resolve()
                    target = Path(raw_path).expanduser().resolve()
                    try:
                        rel_sup = target.relative_to(sup_root)
                    except ValueError as exc:
                        raise ValueError("Only files inside references/user-supplied can be removed.") from exc
                    _ = resolve_safe_path(sup_root, rel_sup.as_posix())
                    with _BRAND_WRITE_LOCK:
                        if target.exists() and target.is_file():
                            target.unlink()
                        rel_brand = target.relative_to(bdir.resolve()).as_posix()
                        brand_file = bdir / "brand.json"
                        with file_lock(brand_file):
                            brand_data = read_json(brand_file) or {}
                            refs = brand_data.get("references") or {}
                            if isinstance(refs, dict):
                                for k, arr in list(refs.items()):
                                    if isinstance(arr, list):
                                        refs[k] = [p for p in arr if p != rel_brand]
                            brand_data["updated_at"] = utc_now_iso()
                            write_json_atomic(brand_file, brand_data)
                    res = {"deleted": str(target), "brand_id": bid}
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
                elif parsed.path == "/api/workspace/heal":
                    ag = _load_mod("agency", "agency.py")
                    with _BRAND_WRITE_LOCK:
                        res = ag.auto_heal_workspace(body_json.get("brand_id") or None, workspace_root=root)
                elif parsed.path == "/api/brand/new":
                    re_eng = _load_mod("reference_engine", "research-utils/reference_engine.py")
                    with _BRAND_WRITE_LOCK:
                        prep = re_eng.prepare_workflow(
                            "campaign",
                            new_brand_name=body_json.get("name", ""),
                            industry=body_json.get("industry", "General"),
                            website_url=body_json.get("website", ""),
                            reference_mode=body_json.get("mode", "auto"),
                            workspace_root=root,
                        )
                        res = {"brand_id": (prep.get("brand") or {}).get("brand_id"), **prep}
                elif parsed.path == "/api/tasks/approve":
                    te = _load_mod("task_engine", "task_engine/engine.py")
                    with _BRAND_WRITE_LOCK:
                        res = te.resolve_approval(
                            body_json.get("campaign_id", ""),
                            body_json.get("task_id", ""),
                            body_json.get("decision", "APPROVED"),
                            body_json.get("notes", ""),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/tasks/retry":
                    te = _load_mod("task_engine", "task_engine/engine.py")
                    with _BRAND_WRITE_LOCK:
                        cid = body_json.get("campaign_id", "")
                        tid = body_json.get("task_id", "")
                        plan = te._load_plan(root, cid)
                        t_obj = te._find_task(plan, tid)
                        res = te.replay_dead_letter(cid, tid, workspace_root=root) if t_obj.get("status") == "FAILED" else te.start_task(cid, tid, workspace_root=root)
                elif parsed.path == "/api/memory/approve":
                    wm = _load_mod("workspace_manager", "asset-manager/workspace_manager.py")
                    with _BRAND_WRITE_LOCK:
                        res = wm.approve_memory_proposal(
                            body_json.get("brand_id", ""),
                            body_json.get("proposal_id", ""),
                            decision=body_json.get("decision", "APPROVED"),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/analytics/import":
                    ll = _load_mod("learning_loop", "learning_loop.py")
                    with _BRAND_WRITE_LOCK:
                        res = ll.analyze_and_record_performance(
                            body_json.get("brand_id", ""),
                            body_json.get("campaign_id", ""),
                            performance_metrics=body_json.get("performance_metrics"),
                            cta_tested=body_json.get("cta_tested", ""),
                            messaging_angle=body_json.get("messaging_angle", ""),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/prompts/generate":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        res = pp.run_autonomous_script_pipeline(
                            body_json.get("brand_id", ""),
                            body_json.get("brief", ""),
                            campaign_id=body_json.get("campaign_id"),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/prompts/parent/update":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        res = pp.update_parent_prompt(
                            body_json.get("brand_id", ""),
                            body_json.get("campaign_id", ""),
                            body_json.get("updates", {}),
                            target=body_json.get("target", "campaign_parent"),
                            reason=body_json.get("reason", "Dashboard parent prompt update"),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/prompts/parent/propagate":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        res = pp.propagate_parent_changes(
                            body_json.get("brand_id", ""),
                            body_json.get("campaign_id", ""),
                            changed_fields=body_json.get("changed_fields"),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/prompts/character/update":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        res = pp.update_character_prompt(
                            body_json.get("brand_id", ""),
                            body_json.get("campaign_id", ""),
                            body_json.get("character_id", ""),
                            body_json.get("updates", {}),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/prompts/product/update":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        res = pp.update_product_prompt(
                            body_json.get("brand_id", ""),
                            body_json.get("campaign_id", ""),
                            body_json.get("product_id", ""),
                            body_json.get("updates", {}),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/prompts/scene/update":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        res = pp.update_scene_prompt(
                            body_json.get("brand_id", ""),
                            body_json.get("campaign_id", ""),
                            body_json.get("scene_id", ""),
                            body_json.get("updates", {}),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/prompts/scene/regenerate":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        res = pp.regenerate_single_scene(
                            body_json.get("brand_id", ""),
                            body_json.get("campaign_id", ""),
                            body_json.get("scene_id", ""),
                            directive=body_json.get("directive", ""),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/prompts/rollback":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        res = pp.rollback_prompt_version(
                            body_json.get("brand_id", ""),
                            body_json.get("campaign_id", ""),
                            body_json.get("target", ""),
                            int(body_json.get("to_version", 1)),
                            workspace_root=root,
                        )
                elif parsed.path == "/api/prompts/qc":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        _, _, cdir, pline = pp._load_pipeline(body_json.get("brand_id", ""), body_json.get("campaign_id", ""), workspace_root=root)
                        res = pp.evaluate_prompt_pipeline_qc(pline, auto_revise=bool(body_json.get("auto_revise", True)))
                        pp._save_pipeline(cdir, pline)
                elif parsed.path == "/api/prompts/export":
                    pp = _load_mod("prompt_pipeline", "prompt_pipeline.py")
                    with _BRAND_WRITE_LOCK:
                        res = pp.export_script_package(
                            body_json.get("brand_id", ""),
                            body_json.get("campaign_id", ""),
                            workspace_root=root,
                        )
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
