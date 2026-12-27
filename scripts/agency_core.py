"""Shared utilities for the Autonomous AI Marketing Agency skill."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sys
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


def _replace_with_retry(src: Path, dst: Path) -> None:
    """Atomically replace dst with brief retries for Windows file indexer/watcher contention."""
    for attempt in range(8):
        try:
            src.replace(dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.03 * (attempt + 1))


def strip_creative_tech_tokens(text: str) -> str:
    """Remove raw hex colors, JSON braces, and bracketed code tokens from creative generation prompts."""
    cleaned = re.sub(r"#[0-9a-fA-F]{3,8}\b", "", text or "")
    cleaned = cleaned.replace("{", "").replace("}", "")
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


_CREATIVE_TECH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("hex color code", re.compile(r"#[0-9a-fA-F]{3,8}\b")),
    ("code/template braces", re.compile(r"\{[^{}]{1,80}\}")),
    ("snake_case identifier", re.compile(r"\b[a-z]{2,}_[a-z0-9_]{2,}\b")),
    (
        "technical/coding term",
        re.compile(
            r"\b(?:api|json|html|css|sdk|lufs|fps|backend|frontend|algorithm|ephemeris|database|debug|pipeline|metadata|payload|viewport|localhost|tofu|mofu|bofu)\b",
            re.IGNORECASE,
        ),
    ),
)


def detect_creative_tech_leaks(text: str) -> list[str]:
    """Detect coding, markup, hex, or technical tokens that should never appear in audience creative."""
    hits: list[str] = []
    if not text:
        return hits
    for label, pat in _CREATIVE_TECH_PATTERNS:
        for m in pat.finditer(text):
            token = f"{label}: '{m.group(0)}'"
            if token not in hits:
                hits.append(token)
    return hits


_BACKSTAGE_LEAK_PATTERN = re.compile(
    r"\b(?:clapperboard|clapper\s+board|boom\s+mic|c-stand|lighting\s+rig|softbox|green\s+screen|"
    r"blue\s+screen|camera\s+operator|camera\s+crew|film\s+crew|production\s+crew|director\s+monitor|"
    r"video\s+village|behind[\s-]+the[\s-]+scenes|bts\s+shoot|studio\s+backdrop\s+clamp)\b",
    re.IGNORECASE,
)


def detect_backstage_or_realism_leaks(text: str) -> list[str]:
    """Detect backstage crew/rig/studio-equipment terms violating the strict no-backstage rule."""
    if not text:
        return []
    hits: list[str] = []
    for m in _BACKSTAGE_LEAK_PATTERN.finditer(text):
        tok = f"backstage exposure term: '{m.group(0)}'"
        if tok not in hits:
            hits.append(tok)
    return hits


def write_json_atomic(path: Path, data: Any) -> Path:
    """Write JSON atomically via a temp file in the target directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".json")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        _replace_with_retry(tmp_path, path)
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
        _replace_with_retry(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return path


def find_binary(name: str = "ffmpeg") -> str | None:
    """Locate a CLI binary (e.g. ffmpeg, ffprobe, git, node) across PATH and common Windows/Unix install dirs."""
    direct = shutil.which(name)
    if direct:
        return direct
    if name in {"ffmpeg", "ffprobe"}:
        exe = f"{name}.exe" if sys.platform == "win32" else name
        home = Path.home()
        for cand in (
            Path("C:/ffmpeg/bin") / exe,
            Path("C:/Program Files/ffmpeg/bin") / exe,
            Path("/usr/local/bin") / exe,
            Path("/opt/homebrew/bin") / exe,
            home / "scoop" / "shims" / exe,
            home / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / exe,
        ):
            try:
                if cand.exists() and cand.is_file():
                    return str(cand.resolve())
            except OSError:
                continue
        winget_root = home / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
        if winget_root.exists():
            for found in winget_root.glob(f"*FFmpeg*/**/{exe}"):
                if found.is_file():
                    return str(found.resolve())
        if name == "ffmpeg":
            try:
                import imageio_ffmpeg  # type: ignore
                ff = imageio_ffmpeg.get_ffmpeg_exe()
                if ff and Path(ff).exists():
                    return str(Path(ff).resolve())
            except Exception:
                pass
    return None


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    """Append a structured JSON line atomically under a file lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with file_lock(path):
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
