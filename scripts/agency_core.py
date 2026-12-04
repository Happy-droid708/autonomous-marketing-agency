"""Shared utilities for the Autonomous AI Marketing Agency skill."""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


SYSTEM_DIR_NAMES = {"system32", "syswow64", "windows", "winnt"}
SKILL_ROOT = Path(__file__).resolve().parents[1]
_THREAD_LOCKS: dict[str, threading.RLock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


def _get_thread_lock(key: str) -> threading.RLock:
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _THREAD_LOCKS[key] = lock
        return lock


@contextlib.contextmanager
def file_lock(target_path: Path, *, timeout_seconds: float = 10.0) -> Iterator[None]:
    """Cross-process + multi-thread lock using a sidecar .lock file for atomic read-modify-write."""
    resolved = target_path.resolve()
    tlock = _get_thread_lock(str(resolved))
    tlock.acquire()
    lock_file = resolved.parent / f".{resolved.name}.lock"
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    handle = None
    locked = False
    deadline = time.monotonic() + timeout_seconds
    try:
        handle = lock_file.open("a+", encoding="utf-8")
        if os.name == "nt":
            import msvcrt

            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    locked = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out acquiring file lock for {resolved}")
                    time.sleep(0.02)
        else:
            import fcntl

            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out acquiring file lock for {resolved}")
                    time.sleep(0.02)
        yield
    finally:
        try:
            if locked and handle is not None:
                if os.name == "nt":
                    import msvcrt

                    try:
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
                else:
                    import fcntl

                    try:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                    except OSError:
                        pass
        finally:
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    pass
            tlock.release()


def resolve_skill_root(explicit_path: str | Path | None = None) -> Path:
    """Resolve the skill root directory portably across harnesses."""
    if explicit_path:
        return Path(explicit_path).expanduser().resolve()
    env_skill = os.environ.get("MARKETING_SKILL_DIR")
    if env_skill:
        cand = Path(env_skill).expanduser().resolve()
        if _safe_exists(cand / "SKILL.md"):
            return cand
    return SKILL_ROOT.resolve()


def _safe_exists(path: Path) -> bool:
    """Return True if path exists without crashing on OS permission boundaries."""
    try:
        return path.exists()
    except OSError:
        return False


def _workspace_hint_path() -> Path:
    return Path.home().resolve() / ".marketing-agency-workspace.json"


def record_workspace_hint(workspace_root: Path) -> None:
    """Best-effort persistence of the last active non-temporary marketing-workspace path."""
    try:
        resolved = workspace_root.resolve()
        tmp_root = Path(tempfile.gettempdir()).resolve()
        if resolved == tmp_root or resolved.is_relative_to(tmp_root):
            return
        hp = _workspace_hint_path()
        hp.write_text(
            json.dumps({"workspace_root": str(resolved), "updated_at": utc_now_iso()}, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass


def read_workspace_hint() -> Path | None:
    """Return persisted workspace path when valid on disk."""
    try:
        hp = _workspace_hint_path()
        if not hp.exists():
            return None
        data = json.loads(hp.read_text(encoding="utf-8"))
        cand = Path(data.get("workspace_root", "")).expanduser().resolve()
        if _safe_exists(cand / "brands"):
            return cand
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        pass
    return None


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def slugify(value: str) -> str:
    """Convert arbitrary text to a lowercase hyphenated identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return cleaned or "item"


def _find_workspace_config(start_dir: Path) -> Path | None:
    """Inspect CWD and immediate ancestors for .marketing-agency.json or marketing-workspace.json."""
    cur = start_dir
    for _ in range(4):
        for cfg_name in (".marketing-agency.json", "marketing-workspace.json"):
            cfg = cur / cfg_name
            if _safe_exists(cfg):
                try:
                    data = json.loads(cfg.read_text(encoding="utf-8"))
                    ws_val = data.get("workspace_root") or data.get("workspace")
                    if ws_val:
                        cand = Path(ws_val)
                        if not cand.is_absolute():
                            cand = (cur / cand).resolve()
                        return cand.resolve()
                except (OSError, json.JSONDecodeError, TypeError, ValueError):
                    pass
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def resolve_workspace(explicit_path: str | Path | None = None) -> Path:
    """Resolve the marketing-workspace root safely:
    1. Explicit CLI config
    2. Environment variables (MARKETING_WORKSPACE_DIR / MARKETING_AGENCY_WORKSPACE)
    3. Workspace configuration (.marketing-agency.json / marketing-workspace.json)
    4. Relative project paths (excluding OS system folders)
    5. Harness-specific / persisted hint / user-home fallbacks
    """
    if explicit_path:
        return Path(explicit_path).expanduser().resolve()

    for env_var in ("MARKETING_WORKSPACE_DIR", "MARKETING_AGENCY_WORKSPACE"):
        env_path = os.environ.get(env_var)
        if env_path:
            return Path(env_path).expanduser().resolve()

    cwd = Path.cwd().resolve()
    is_system_cwd = (
        cwd == cwd.anchor
        or cwd.name.lower() in SYSTEM_DIR_NAMES
        or any(part.lower() in SYSTEM_DIR_NAMES for part in cwd.parts)
    )
    if not is_system_cwd:
        cfg_ws = _find_workspace_config(cwd)
        if cfg_ws:
            return cfg_ws

    cwd_ws = cwd / "marketing-workspace"
    if not is_system_cwd and _safe_exists(cwd / "brands"):
        return cwd
    if not is_system_cwd and _safe_exists(cwd_ws / "brands"):
        return cwd_ws

    hint = read_workspace_hint()
    if hint:
        return hint

    if not is_system_cwd:
        return cwd_ws

    home = Path.home().resolve()
    home_ws = home / "marketing-workspace"
    desktop_ws = home / "Desktop" / "marketing-workspace"
    if _safe_exists(desktop_ws / "brands") and not _safe_exists(home_ws / "brands"):
        return desktop_ws
    if not _safe_exists(home_ws) and _safe_exists(desktop_ws):
        return desktop_ws
    return home_ws


def resolve_brand_dir(workspace_root: Path, brand_id: str) -> Path:
    """Return the self-contained brand root directory under marketing-workspace/brands/<brand_id>/."""
    return workspace_root / "brands" / slugify(brand_id)


def resolve_campaign_dir(
    workspace_root: Path,
    campaign_id: str,
    brand_id: str | None = None,
) -> Path:
    """Resolve a campaign directory strictly inside its owning brand folder, with legacy fallback."""
    if brand_id:
        return resolve_brand_dir(workspace_root, brand_id) / "campaigns" / campaign_id

    brands_dir = workspace_root / "brands"
    if brands_dir.exists():
        for b_dir in sorted(brands_dir.iterdir()):
            if not b_dir.is_dir():
                continue
            cand = b_dir / "campaigns" / campaign_id
            if cand.exists():
                return cand

    legacy = workspace_root / "campaigns" / campaign_id
    if legacy.exists():
        return legacy
    return workspace_root / "brands" / "shared" / "campaigns" / campaign_id


def read_json(path: Path, default: Any = None) -> Any:
    """Read JSON from path, returning default if file does not exist."""
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json_atomic(path: Path, data: Any) -> Path:
    """Write JSON atomically via a temp file in the target directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".json")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        tmp_path.replace(path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return path


def write_text_atomic(path: Path, text: str) -> Path:
    """Write UTF-8 text atomically via a temp file in the target directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=path.suffix or ".txt")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        tmp_path.replace(path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return path


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    """Append a structured JSON line atomically under a file lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with file_lock(path):
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
