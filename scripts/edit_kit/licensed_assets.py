"""License-safe asset discovery (Openverse CC0/CC-BY, optional Pixabay/Freesound) with ASSETS.md provenance."""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import resolve_brand_dir, resolve_workspace, slugify, utc_now_iso, write_json_atomic, write_text_atomic
from security.sanitizer import resolve_safe_path, validate_external_url

USER_AGENT = {"User-Agent": "autonomous-marketing-agency-editkit/1.0 (license-safe asset search)"}


def _fetch_json(url: str) -> dict[str, Any]:
    ok, reason = validate_external_url(url)
    if not ok:
        raise ValueError(f"Blocked unsafe URL ({reason}): {url}")
    req = urllib.request.Request(url, headers=USER_AGENT)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def search_openverse(kind: str, query: str, *, limit: int = 8, cc0_only: bool = False) -> list[dict[str, Any]]:
    """Query Openverse API for CC0 / CC-BY / CC-BY-SA images or audio (no API key required)."""
    if kind not in {"image", "audio"}:
        raise ValueError("kind must be 'image' or 'audio'")
    lic = "&license=cc0" if cc0_only else "&license_type=commercial,modification"
    ep = "images" if kind == "image" else "audio"
    url = f"https://api.openverse.org/v1/{ep}/?q={urllib.parse.quote(query)}{lic}&page_size={max(1, min(limit, 20))}"
    data = _fetch_json(url)
    results: list[dict[str, Any]] = []
    for r in data.get("results", []):
        lic_code = r.get("license", "")
        lic_name = "CC0" if lic_code == "cc0" else f"CC {str(lic_code).upper()} {r.get('license_version') or ''}".strip()
        results.append({
            "source": f"openverse/{r.get('source', 'unknown')}",
            "kind": kind,
            "title": r.get("title") or "Untitled",
            "url": r.get("url", ""),
            "page": r.get("foreign_landing_url") or "",
            "thumb": r.get("thumbnail") or "",
            "license": lic_name,
            "license_url": r.get("license_url") or "",
            "attribution": r.get("attribution") or r.get("creator") or "",
            "duration_ms": r.get("duration"),
        })
    return results


def search_pixabay(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    key = os.environ.get("PIXABAY_KEY")
    if not key:
        return []
    url = f"https://pixabay.com/api/?key={urllib.parse.quote(key)}&q={urllib.parse.quote(query)}&per_page={max(3, min(limit, 20))}&safesearch=true"
    data = _fetch_json(url)
    return [
        {
            "source": "pixabay",
            "kind": "image",
            "title": h.get("tags") or "Pixabay image",
            "url": h.get("largeImageURL", ""),
            "page": h.get("pageURL", ""),
            "thumb": h.get("previewURL", ""),
            "license": "Pixabay Content License",
            "license_url": "https://pixabay.com/service/license-summary/",
            "attribution": h.get("user") or "",
            "duration_ms": None,
        }
        for h in data.get("hits", [])[:limit]
    ]


def search_freesound(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    key = os.environ.get("FREESOUND_KEY")
    if not key:
        return []
    url = (
        f"https://freesound.org/apiv2/search/text/?query={urllib.parse.quote(query)}"
        f"&filter=license:(\"Creative%20Commons%200\"%20OR%20\"Attribution\")"
        f"&fields=name,url,license,username,previews,duration&page_size={max(1, min(limit, 20))}"
        f"&token={urllib.parse.quote(key)}"
    )
    data = _fetch_json(url)
    return [
        {
            "source": "freesound",
            "kind": "audio",
            "title": r.get("name") or "Freesound audio",
            "url": (r.get("previews") or {}).get("preview-hq-mp3", ""),
            "page": r.get("url", ""),
            "thumb": None,
            "license": "CC0" if "zero" in str(r.get("license", "")).lower() else "CC BY",
            "license_url": r.get("license", ""),
            "attribution": r.get("username") or "",
            "duration_ms": int(float(r.get("duration", 0)) * 1000),
        }
        for r in data.get("results", [])[:limit]
    ]


def search_licensed_assets(
    query: str,
    *,
    kind: str = "image",
    limit: int = 8,
    cc0_only: bool = False,
) -> dict[str, Any]:
    """Search CC0/CC-BY asset providers cleanly with safe fallback on offline/rate-limit errors."""
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        items.extend(search_openverse(kind, query, limit=limit, cc0_only=cc0_only))
    except Exception as exc:
        errors.append(f"openverse: {exc}")
    if kind == "image":
        try:
            items.extend(search_pixabay(query, limit=limit))
        except Exception as exc:
            errors.append(f"pixabay: {exc}")
    else:
        try:
            items.extend(search_freesound(query, limit=limit))
        except Exception as exc:
            errors.append(f"freesound: {exc}")
    return {
        "query": query,
        "kind": kind,
        "cc0_only": cc0_only,
        "count": len(items),
        "results": items[: limit * 2],
        "errors": errors,
    }


def download_licensed_asset(
    brand_id: str,
    url: str,
    filename: str,
    *,
    source: str,
    license_name: str,
    page_url: str = "",
    attribution: str = "",
    kind: str = "image",
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Download a license-verified asset into the isolated brand folder and log provenance in ASSETS.md."""
    ok, reason = validate_external_url(url)
    if not ok:
        raise ValueError(f"Blocked unsafe asset URL ({reason}): {url}")
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    subdir = "references/images" if kind == "image" else "references/audio"
    dest = resolve_safe_path(brand_dir / subdir, Path(filename).name)
    dest.parent.mkdir(parents=True, exist_ok=True)

    req = urllib.request.Request(url, headers=USER_AGENT)
    with urllib.request.urlopen(req, timeout=45) as resp:
        payload = resp.read()
    dest.write_bytes(payload)

    ledger_md = brand_dir / "references" / "ASSETS.md"
    if not ledger_md.exists():
        write_text_atomic(ledger_md, "| File | Source | Page | License | Attribution | Added |\n|---|---|---|---|---|---|\n")
    with ledger_md.open("a", encoding="utf-8") as fh:
        fh.write(f"| {dest.name} | {source} | {page_url or url} | {license_name} | {attribution or 'N/A'} | {utc_now_iso()} |\n")

    intel_json = brand_dir / "references" / "intel" / "licensed-assets.json"
    existing = json.loads(intel_json.read_text(encoding="utf-8")) if intel_json.exists() else {"brand_id": norm_brand, "assets": []}
    existing["updated_at"] = utc_now_iso()
    existing["assets"].append({
        "file": str(dest.relative_to(brand_dir)).replace("\\", "/"),
        "kind": kind,
        "source": source,
        "url": url,
        "page": page_url or url,
        "license": license_name,
        "attribution": attribution,
        "bytes": len(payload),
        "downloaded_at": utc_now_iso(),
    })
    write_json_atomic(intel_json, existing)
    return {
        "brand_id": norm_brand,
        "file": str(dest.resolve()),
        "bytes": len(payload),
        "ledger_md": str(ledger_md.resolve()),
        "intel_json": str(intel_json.resolve()),
    }
