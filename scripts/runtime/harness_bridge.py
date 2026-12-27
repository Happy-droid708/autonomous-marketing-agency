"""Discover harness capabilities without assuming proprietary APIs or credentials.

This module reports what is detectable. It never claims a tool is usable merely
because an executable exists; live MCP/browser/API access must be probed by the
active harness at execution time.
"""
from __future__ import annotations
import argparse, json, os, shutil, sys
from pathlib import Path
from typing import Any

HARNESS_MARKERS = {
    "claude-code": ("CLAUDE_CODE", "CLAUDE_PROJECT_DIR", "ANTHROPIC_CLAUDE_CODE"),
    "antigravity": ("ANTIGRAVITY_CLI", "ANTIGRAVITY_AGENT"),
    "gemini-cli": ("GEMINI_CLI",),
    "opencode": ("OPENCODE", "OPENCODE_SESSION"),
}
TOOL_BINARIES = {"python": ("python", "python3", "py"), "git": ("git",), "ffmpeg": ("ffmpeg",),
                 "node": ("node",), "npm": ("npm",), "browser": ("chrome", "chromium", "msedge", "google-chrome")}

def detect() -> dict[str, Any]:
    env = os.environ; detected = [name for name, keys in HARNESS_MARKERS.items() if any(env.get(k) for k in keys)]
    root = env.get("GEMINI_CONFIG_DIR") or env.get("CLAUDE_PROJECT_DIR") or env.get("PWD") or str(Path.cwd())
    binaries = {name: next((shutil.which(x) for x in candidates if shutil.which(x)), None)
                for name, candidates in TOOL_BINARIES.items()}
    return {"schema_version": 1, "harnesses": detected or ["generic"], "workspace_hint": str(Path(root).expanduser()),
            "platform": sys.platform, "python": sys.executable, "binaries": binaries,
            "capability_status": {"filesystem": "available", "subprocess": "harness_policy_dependent",
                                  "mcp": "must_be_probed_by_harness", "browser": "binary_only_not_authenticated",
                                  "external_apis": "credentials_and_network_must_be_probed"},
            "safety_defaults": {"publish": "approval_required", "ad_spend": "approval_required",
                                "external_messages": "approval_required", "live_site_changes": "approval_required"}}

def main() -> None:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--json", action="store_true"); a=p.parse_args()
    result=detect(); print(json.dumps(result, indent=2) if a.json else "\\n".join(["Detected: "+", ".join(result["harnesses"]),
        "Workspace hint: "+result["workspace_hint"], "MCP/browser/API access must be probed in the active harness."]))
if __name__ == "__main__": main()
