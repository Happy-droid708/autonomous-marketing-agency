"""Shared utilities for the Autonomous AI Marketing Agency skill."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SYSTEM_DIR_NAMES = {"system32", "syswow64", "windows", "winnt"}


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def slugify(value: str) -> str:
    """Convert arbitrary text to a lowercase hyphenated identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return cleaned or "item"


def resolve_workspace(explicit_path: str | Path | None = None) -> Path:
    """Resolve the marketing-workspace root safely without touching OS system folders."""
    if explicit_path:
        return Path(explicit_path).expanduser().resolve()

    env_path = os.environ.get("MARKETING_WORKSPACE_DIR")
    if env_path:
        return Path(env_path).expanduser().resolve()

    cwd = Path.cwd().resolve()
    is_system_cwd = (
        cwd == cwd.anchor
        or cwd.name.lower() in SYSTEM_DIR_NAMES
        or any(part.lower() == "system32" for part in cwd.parts)
    )
    if not is_system_cwd:
        return cwd / "marketing-workspace"
    home_ws = Path.home().resolve() / "marketing-workspace"
    desktop_ws = Path.home().resolve() / "Desktop" / "marketing-workspace"
    try:
        if not home_ws.exists() and desktop_ws.exists():
            return desktop_ws
    except OSError:
        pass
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


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    """Append a structured JSON line to an audit or execution log."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
