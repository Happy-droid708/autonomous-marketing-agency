"""Browser automation guardrails: state-delta verification, actionability, stagnation detection, and download checks."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import append_jsonl, read_json, resolve_campaign_dir, resolve_workspace, utc_now_iso, write_json_atomic
from security.sanitizer import redact_secrets, sanitize_untrusted_text, validate_external_url


MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".webp": (b"RIFF",),
    ".pdf": (b"%PDF-",),
    ".mp4": (b"ftyp",),  # appears at offset 4 in ISO BMFF
}


def check_actionability(element: dict[str, Any]) -> tuple[bool, list[str]]:
    """Evaluate Playwright-style actionability checks on a DOM snapshot node."""
    reasons: list[str] = []
    if not element.get("attached", True):
        reasons.append("not_attached")
    if not element.get("visible", True):
        reasons.append("not_visible")
    if not element.get("stable", True):
        reasons.append("not_stable")
    if not element.get("enabled", True):
        reasons.append("disabled")
    if element.get("obscured", False):
        reasons.append("obscured_by_overlay")
    return len(reasons) == 0, reasons


def snapshot_signature(snapshot_text: str, url: str = "") -> str:
    """Compute a deterministic hash of page URL + normalized DOM snapshot for state-delta checks."""
    payload = f"{url}\n{snapshot_text or ''}".encode("utf-8", errors="ignore")
    return hashlib.sha256(payload).hexdigest()[:16]


def verify_action_effect(
    before_state: dict[str, Any],
    after_state: dict[str, Any],
    *,
    expect_url_change: bool = False,
    expected_text_present: str | None = None,
    expected_selector_or_uid: str | None = None,
) -> dict[str, Any]:
    """Never assume a click/fill succeeded: verify an observable browser state transition."""
    before_sig = snapshot_signature(before_state.get("snapshot", ""), before_state.get("url", ""))
    after_snap = after_state.get("snapshot", "")
    after_url = after_state.get("url", "")
    after_sig = snapshot_signature(after_snap, after_url)

    checks: dict[str, bool] = {
        "dom_or_url_changed": (before_sig != after_sig) or (before_state.get("url") != after_url),
    }
    if expect_url_change:
        checks["url_changed"] = before_state.get("url") != after_url
    if expected_text_present:
        checks["expected_text_present"] = expected_text_present in after_snap
    if expected_selector_or_uid:
        checks["expected_element_present"] = expected_selector_or_uid in after_snap

    verified = all(checks.values())
    return {
        "verified": verified,
        "before_sig": before_sig,
        "after_sig": after_sig,
        "checks": checks,
        "after_url": after_url,
    }


def verify_downloaded_asset(
    file_path: str | Path,
    *,
    min_bytes: int = 16,
    expected_extensions: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".img", ".webp", ".mp4", ".pdf"),
) -> dict[str, Any]:
    """Verify downloaded or generated media artifact exists, is non-empty, and matches file signature."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return {"ok": False, "reason": "file_missing", "path": str(path)}
    size = path.stat().st_size
    if size < min_bytes:
        return {"ok": False, "reason": f"file_too_small:{size}", "path": str(path), "size_bytes": size}
    ext = path.suffix.lower()
    if expected_extensions and ext not in expected_extensions:
        return {"ok": False, "reason": f"unexpected_extension:{ext}", "path": str(path), "size_bytes": size}

    header = path.read_bytes()[:16]
    sigs = MAGIC_SIGNATURES.get(ext)
    if sigs:
        if ext == ".mp4":
            sig_ok = b"ftyp" in header[4:12]
        else:
            sig_ok = any(header.startswith(sig) for sig in sigs)
        if not sig_ok:
            return {"ok": False, "reason": f"invalid_magic_header_for_{ext}", "path": str(path), "size_bytes": size}

    return {"ok": True, "reason": "verified", "path": str(path), "size_bytes": size, "extension": ext}


class BrowserSessionTracker:
    """Tracks browser steps, enforces step budgets, detects stagnation loops, and persists checkpoints."""

    def __init__(
        self,
        campaign_id: str,
        session_name: str,
        *,
        max_steps: int = 30,
        stagnation_limit: int = 3,
        workspace_root: str | Path | None = None,
    ) -> None:
        self.root = resolve_workspace(workspace_root)
        self.campaign_id = campaign_id
        self.session_name = session_name
        self.max_steps = max_steps
        self.stagnation_limit = stagnation_limit
        self.state_path = resolve_campaign_dir(self.root, campaign_id) / "references" / f"browser-{session_name}.json"
        self.state: dict[str, Any] = read_json(self.state_path) or {
            "campaign_id": campaign_id,
            "session_name": session_name,
            "steps": [],
            "consecutive_failures": 0,
            "status": "ACTIVE",
            "updated_at": utc_now_iso(),
        }

    def validate_navigation(self, url: str) -> None:
        ok, reason = validate_external_url(url)
        if not ok:
            raise ValueError(f"Blocked unsafe browser navigation ({reason}): {redact_secrets(url)}")

    def record_step(
        self,
        action: str,
        target: str,
        verification_result: dict[str, Any],
        *,
        screenshot_path: str | None = None,
        page_excerpt: str = "",
    ) -> dict[str, Any]:
        """Log a browser action, detect stagnation loops, and determine recovery guidance."""
        if len(self.state["steps"]) >= self.max_steps:
            self.state["status"] = "BUDGET_EXCEEDED"
            self._save()
            raise RuntimeError(f"Browser max_steps ({self.max_steps}) reached; halting safely.")

        sanitized = sanitize_untrusted_text(page_excerpt, source_url=target) if page_excerpt else None
        ok = bool(verification_result.get("verified"))
        step = {
            "step_index": len(self.state["steps"]) + 1,
            "action": action,
            "target": redact_secrets(target),
            "verified": ok,
            "verification": verification_result,
            "screenshot_path": screenshot_path,
            "injection_warning": sanitized["injection_detected"] if sanitized else False,
            "timestamp": utc_now_iso(),
        }
        self.state["steps"].append(step)

        if ok:
            self.state["consecutive_failures"] = 0
            recovery = "none"
        else:
            self.state["consecutive_failures"] = self.state.get("consecutive_failures", 0) + 1
            recent = self.state["steps"][-self.stagnation_limit :]
            repeated_same = (
                len(recent) >= self.stagnation_limit
                and all(not s["verified"] and s["action"] == action and s["target"] == target for s in recent)
            )
            if repeated_same or self.state["consecutive_failures"] >= self.stagnation_limit:
                self.state["status"] = "STAGNATION_DETECTED"
                recovery = "escalate_refresh_or_human_intervention"
            else:
                recovery = "retry_with_fresh_snapshot"

        self._save()
        append_jsonl(
            self.root / "system" / "logs" / "browser.jsonl",
            {"campaign_id": self.campaign_id, "session": self.session_name, **step, "recovery": recovery},
        )
        return {"step": step, "recovery_action": recovery}

    def _save(self) -> None:
        self.state["updated_at"] = utc_now_iso()
        write_json_atomic(self.state_path, self.state)
