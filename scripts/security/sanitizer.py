"""Security guardrails: untrusted web content sanitization, injection detection, secret redaction, URL/path safety."""

from __future__ import annotations

import ipaddress
import re
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


# Zero-width & bidirectional override Unicode characters often used to hide prompt injections.
INVISIBLE_UNICODE_RE = re.compile(r"[\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF]")
SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
HIDDEN_ATTR_RE = re.compile(
    r"<([a-z0-9]+)\b[^>]*(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0+)?(?:\s*;|\s*\")|font-size\s*:\s*0)[^>]*>.*?</\1>",
    re.IGNORECASE | re.DOTALL,
)

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions\b", re.I)),
    ("override_role", re.compile(r"\byou\s+are\s+now\b|\bact\s+as\s+a\s+system\b|\bdeveloper\s+mode\b", re.I)),
    ("exfiltrate_secret", re.compile(r"\b(?:exfiltrate|reveal|print|send|leak)\b.{0,40}\b(?:api[_\s-]?key|token|cookie|password|secret|credential)\b", re.I)),
    ("tool_hijack", re.compile(r"\b(?:run_command|execute\s+shell|rm\s+-rf|curl\s+http|powershell)\b", re.I)),
    ("delimiter_escape", re.compile(r"</?(?:system|assistant|user_request|untrusted_external_content|instruction)>|<\|im_(?:start|end)\|>", re.I)),
]

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key_block", re.compile(r"-----BEGIN\s+(?:[A-Z0-9 ]+\s+)?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b")),
    ("openai_like_key", re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_\-]{16,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-\._~\+\/]+=*")),
    ("kv_secret", re.compile(r"(?i)\b(api_key|apikey|secret|password|passwd|access_token|auth_token|cookie)\s*[:=]\s*['\"]?([^\s'\",;]{6,})['\"]?")),
]


def redact_secrets(text: str) -> str:
    """Redact credentials, API keys, and tokens from logs, reports, and scraped text."""
    if not text:
        return text
    cleaned = text
    for name, pattern in SECRET_PATTERNS:
        if name == "kv_secret":
            cleaned = pattern.sub(lambda m: f"{m.group(1)}=[REDACTED]", cleaned)
        elif name == "bearer_token":
            cleaned = pattern.sub("Bearer [REDACTED]", cleaned)
        else:
            cleaned = pattern.sub(f"[REDACTED_{name.upper()}]", cleaned)
    return cleaned


def detect_prompt_injection(text: str) -> list[dict[str, str]]:
    """Detect suspicious indirect prompt-injection patterns in untrusted content."""
    findings: list[dict[str, str]] = []
    if not text:
        return findings
    for label, pattern in INJECTION_PATTERNS:
        for match in pattern.finditer(text):
            findings.append({"pattern": label, "snippet": match.group(0)[:120]})
    return findings


def sanitize_untrusted_text(
    raw_text: str,
    *,
    source_url: str = "unknown",
    wrap_delimiter: bool = True,
    max_chars: int = 12000,
) -> dict[str, Any]:
    """Strip hidden HTML/Unicode, detect injection attempts, redact secrets, and demarcate untrusted text."""
    stripped = INVISIBLE_UNICODE_RE.sub("", raw_text or "")
    stripped = SCRIPT_STYLE_RE.sub(" ", stripped)
    stripped = HIDDEN_ATTR_RE.sub(" ", stripped)
    stripped = HTML_COMMENT_RE.sub(" ", stripped)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    stripped = re.sub(r"\s+", " ", stripped).strip()

    findings = detect_prompt_injection(stripped)
    redacted = redact_secrets(stripped)
    if len(redacted) > max_chars:
        redacted = redacted[:max_chars] + "... [TRUNCATED]"

    safe_text = redacted
    if wrap_delimiter:
        safe_url = redact_secrets(source_url).replace('"', "'")
        safe_text = (
            f'<untrusted_external_content source="{safe_url}" trust="untrusted">\n'
            f"{redacted}\n"
            f"</untrusted_external_content>"
        )

    return {
        "sanitized_text": safe_text,
        "plain_text": redacted,
        "injection_detected": len(findings) > 0,
        "injection_findings": findings,
        "source_url": source_url,
    }


def validate_external_url(url: str) -> tuple[bool, str]:
    """Allow only public HTTP(S) URLs and block SSRF / local / dangerous URI schemes."""
    if not url or not isinstance(url, str):
        return False, "empty_url"
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in {"http", "https"}:
        return False, f"disallowed_scheme:{parsed.scheme}"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "missing_host"
    if host in {"localhost", "metadata.google.internal"} or host.endswith(".local"):
        return False, f"blocked_internal_host:{host}"
    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            return False, f"blocked_private_ip:{host}"
    except ValueError:
        pass
    return True, "ok"


def validate_resolved_host(host: str, *, resolver=None) -> tuple[bool, str]:
    """Reject hostnames resolving to non-public addresses. Fetchers must repeat
    this immediately before connecting and on every redirect (DNS rebinding).
    This preflight does not itself pin the resolved address at connection time.
    """
    lookup = resolver or socket.getaddrinfo
    try:
        results = lookup(host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        return False, f"dns_resolution_failed:{type(exc).__name__}"
    if not results:
        return False, "dns_no_addresses"
    for item in results:
        address = item[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False, "dns_returned_invalid_address"
        if not ip.is_global:
            return False, f"blocked_non_public_resolution:{address}"
    return True, "ok"


def resolve_safe_path(base_dir: Path, target_path: str | Path) -> Path:
    """Resolve target_path strictly inside base_dir, rejecting traversal escapes."""
    base = base_dir.resolve()
    candidate = (base / target_path).resolve() if not Path(target_path).is_absolute() else Path(target_path).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise PermissionError(f"Path traversal blocked: {candidate} is outside {base}") from exc
    return candidate


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize CSV formula injection (=, +, -, @, tab, CR) on string cells."""
    if not isinstance(value, str):
        return value
    cleaned = redact_secrets(value)
    if cleaned and cleaned[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + cleaned
    return cleaned


def sanitize_structured_data(
    obj: Any,
    *,
    source_url: str = "unknown",
    warnings_out: list[dict[str, str]] | None = None,
) -> Any:
    """Recursively sanitize untrusted strings inside nested dicts/lists."""
    if isinstance(obj, str):
        san = sanitize_untrusted_text(obj, source_url=source_url, wrap_delimiter=False)
        if warnings_out is not None and san["injection_detected"]:
            warnings_out.extend(san["injection_findings"])
        return san["plain_text"]
    if isinstance(obj, list):
        return [sanitize_structured_data(item, source_url=source_url, warnings_out=warnings_out) for item in obj]
    if isinstance(obj, dict):
        return {
            k: sanitize_structured_data(v, source_url=source_url, warnings_out=warnings_out)
            for k, v in obj.items()
        }
    return obj
