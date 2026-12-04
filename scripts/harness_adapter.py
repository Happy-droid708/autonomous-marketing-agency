"""Cross-harness runtime path resolution and dynamic capability detection."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import resolve_skill_root, resolve_workspace, utc_now_iso


def detect_harness() -> dict[str, Any]:
    """Detect the active AI coding harness environment without assuming proprietary APIs."""
    env = os.environ
    if env.get("CLAUDE_CODE") or env.get("CLAUDE_PROJECT_DIR") or env.get("ANTHROPIC_CLAUDE_CODE"):
        name = "claude-code"
    elif env.get("ANTIGRAVITY_CLI") or env.get("ANTIGRAVITY_AGENT") or ".gemini" in str(resolve_skill_root()).lower():
        if env.get("GEMINI_CLI"):
            name = "gemini-cli"
        elif env.get("ANTIGRAVITY_CLI") or env.get("ANTIGRAVITY_AGENT"):
            name = "antigravity"
        else:
            name = "antigravity-or-gemini"
    elif env.get("GEMINI_CLI"):
        name = "gemini-cli"
    else:
        name = "generic"

    return {
        "harness": name,
        "os": platform.system(),
        "os_release": platform.release(),
        "python_version": platform.python_version(),
        "shell": env.get("SHELL") or env.get("ComSpec") or "unknown",
    }


def _find_binary(name: str) -> str | None:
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
            if cand.exists() and cand.is_file():
                return str(cand.resolve())
    return None


def detect_capabilities() -> dict[str, Any]:
    """Dynamically probe available local tools and optional integrations safely."""
    pillow_ok = False
    try:
        import PIL  # noqa: F401
        pillow_ok = True
    except ImportError:
        pass

    ffmpeg_path = _find_binary("ffmpeg")
    ffprobe_path = _find_binary("ffprobe")
    git_path = _find_binary("git")
    node_path = _find_binary("node")

    # Check only presence (boolean) of optional credential env vars; never read/return values.
    integrations = {
        "google_api_key_configured": bool(os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")),
        "openai_api_key_configured": bool(os.environ.get("OPENAI_API_KEY")),
        "meta_ads_token_configured": bool(os.environ.get("META_ACCESS_TOKEN") or os.environ.get("FB_ACCESS_TOKEN")),
        "search_api_configured": bool(os.environ.get("SERPER_API_KEY") or os.environ.get("TAVILY_API_KEY") or os.environ.get("BRAVE_API_KEY")),
    }

    fallbacks: list[str] = []
    if not ffmpeg_path:
        fallbacks.append("ffmpeg unavailable: precision_edit.py generates edit plans & render scripts safely without rendering .mp4.")
    if not pillow_ok:
        fallbacks.append("Pillow unavailable: motion-graphic icon PNG generation requires 'pip install pillow'.")
    if not integrations["meta_ads_token_configured"]:
        fallbacks.append("Meta Ads API token not configured: use browser MCP / manual Meta Ads Library research + save_ad_reference().")

    return {
        "checked_at": utc_now_iso(),
        "environment": detect_harness(),
        "tools": {
            "python": True,
            "pillow": pillow_ok,
            "ffmpeg": bool(ffmpeg_path),
            "ffprobe": bool(ffprobe_path),
            "git": bool(git_path),
            "node": bool(node_path),
            "ffmpeg_path": ffmpeg_path,
            "ffprobe_path": ffprobe_path,
        },
        "integrations": integrations,
        "fallbacks": fallbacks,
    }


def resolve_runtime_paths(
    *,
    explicit_workspace: str | Path | None = None,
    explicit_skill_root: str | Path | None = None,
) -> dict[str, str]:
    """Resolve skill root, scripts dir, schemas dir, and workspace root portably."""
    skill_root = resolve_skill_root(explicit_skill_root)
    ws_root = resolve_workspace(explicit_workspace)
    return {
        "skill_root": str(skill_root),
        "scripts_dir": str((skill_root / "scripts").resolve()),
        "schemas_dir": str((skill_root / "schemas").resolve()),
        "templates_dir": str((skill_root / "templates").resolve()),
        "workspace_root": str(ws_root),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cross-harness runtime path & capability inspector.")
    parser.add_argument("--workspace", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("capabilities", help="Inspect detected harness, tools, and fallbacks")
    sub.add_parser("paths", help="Resolve portable runtime paths")
    args = parser.parse_args(argv)

    if args.cmd == "capabilities":
        print(json.dumps({"paths": resolve_runtime_paths(explicit_workspace=args.workspace), **detect_capabilities()}, indent=2))
    elif args.cmd == "paths":
        print(json.dumps(resolve_runtime_paths(explicit_workspace=args.workspace), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
