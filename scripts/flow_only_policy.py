"""Fail-closed policy for Google Flow-only creative generation and editing.

Local scripts may plan, checkpoint, inspect, validate and archive. They must not
generate, synthesize, composite, edit, mix, master, or render campaign media.
All creative media operations are executed in the authenticated Google Flow UI.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

FLOW_PROVIDER = "google_flow"
CREATIVE_OPERATIONS = {
    "generate_image", "generate_video", "generate_voice", "generate_music",
    "generate_sfx", "edit_image", "edit_video", "edit_audio", "assemble_scene",
    "create_motion_graphics", "create_captions", "mix_audio", "master_audio",
    "colour_grade", "composite", "render_final", "export_final",
}
LOCAL_ALLOWED_OPERATIONS = {
    "research", "plan", "prompt_validate", "checkpoint", "inventory",
    "inspect_media", "measure_media", "qa_review", "archive", "report",
}
PROHIBITED_CREATIVE_TOOLS = {
    "ffmpeg", "ffprobe_render", "moviepy", "opencv_writer", "pillow_generator",
    "numpy_audio_synth", "local_tts", "external_video_editor", "external_audio_daw",
}
DEFAULT_VIDEO_CAMPAIGN_CAPABILITIES = (
    "image_generation", "video_generation", "video_editing", "scene_builder",
    "voice_generation", "music_generation", "sound_design", "motion_graphics",
    "captioning", "audio_mix_master", "final_export",
)


class FlowOnlyViolation(ValueError):
    """Raised when creative generation/editing is routed outside Google Flow."""


def assert_flow_only_operation(
    operation: str,
    *,
    destination: str | None = None,
    tool: str | None = None,
) -> dict[str, str]:
    op = str(operation).strip().lower()
    tool_name = str(tool or "").strip().lower()
    dest = str(destination or "").strip().lower().replace("-", "_").replace(" ", "_")
    if op in CREATIVE_OPERATIONS:
        if dest not in {"google_flow", "flow"} and not dest.startswith("google_flow_"):
            raise FlowOnlyViolation(
                f"FLOW_ONLY_VIOLATION: {op} must execute inside Google Flow; "
                f"received destination={destination!r}. No external editor/provider fallback is allowed."
            )
        if tool_name in PROHIBITED_CREATIVE_TOOLS:
            raise FlowOnlyViolation(
                f"FLOW_ONLY_VIOLATION: {tool_name} cannot perform creative media operations."
            )
        return {"operation": op, "destination": FLOW_PROVIDER}
    if op in LOCAL_ALLOWED_OPERATIONS:
        return {"operation": op, "destination": "local_harness"}
    raise FlowOnlyViolation(f"Unknown operation {operation!r}; refusing unclassified media work.")


def validate_flow_capabilities(
    report: dict[str, Any],
    required: tuple[str, ...] | list[str] = DEFAULT_VIDEO_CAMPAIGN_CAPABILITIES,
) -> dict[str, Any]:
    """Validate UI-observed Flow capabilities; never infer access from plan or account tier."""
    if str(report.get("provider", "")).lower().replace("-", "_") not in {"google_flow", "flow"}:
        raise FlowOnlyViolation("Capability evidence must identify Google Flow as the active provider.")
    observed_at = report.get("observed_at")
    evidence_ref = report.get("evidence_ref")
    if not observed_at or not evidence_ref:
        raise FlowOnlyViolation("Flow capability report requires observed_at and screenshot/UI evidence_ref.")
    available = report.get("capabilities") or {}
    missing = [name for name in required if available.get(name) is not True]
    mode = "flow_agent" if available.get("flow_agent") is True else "flow_classic"
    return {
        "provider": FLOW_PROVIDER,
        "mode": mode,
        "required": list(required),
        "available": [name for name in required if available.get(name) is True],
        "missing": missing,
        "status": "READY" if not missing else "BLOCKED_FLOW_CAPABILITY_MISSING",
        "observed_at": observed_at,
        "evidence_ref": evidence_ref,
    }


def build_flow_execution_plan(
    campaign_id: str,
    requested_assets: list[str],
    capability_report: dict[str, Any],
    *,
    required_capabilities: tuple[str, ...] | list[str] = DEFAULT_VIDEO_CAMPAIGN_CAPABILITIES,
) -> dict[str, Any]:
    """Create a local execution manifest; the actual creative work remains in Flow."""
    cap = validate_flow_capabilities(capability_report, required_capabilities)
    tasks = []
    for index, asset in enumerate(requested_assets, start=1):
        tasks.append({
            "task_id": f"flow-{index:03d}",
            "asset": asset,
            "provider": FLOW_PROVIDER,
            "status": "READY" if cap["status"] == "READY" else "BLOCKED",
            "prompt_source": "GPT",
            "edit_location": FLOW_PROVIDER,
        })
    return {
        "schema_version": "1.0",
        "campaign_id": campaign_id,
        "creative_provider": FLOW_PROVIDER,
        "creative_edit_location": FLOW_PROVIDER,
        "mode": cap["mode"],
        "capability_check": cap,
        "tasks": tasks,
        "status": "READY" if cap["status"] == "READY" else "BLOCKED",
        "local_runtime_scope": ["planning", "prompt_hashing", "checkpointing", "media_inspection", "qa", "archival"],
        "prohibited_fallbacks": ["external_media_generation", "ffmpeg_render", "local_audio_synthesis", "external_video_editor"],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def verify_flow_result(result: dict[str, Any]) -> dict[str, Any]:
    """Only a Flow asset/history reference plus observed UI evidence can verify a result."""
    required = ("flow_asset_id", "history_version", "evidence_ref", "observed_at")
    missing = [key for key in required if not result.get(key)]
    if missing:
        return {"verified": False, "status": "UNVERIFIED", "missing_evidence": missing}
    return {
        "verified": True,
        "status": "FLOW_RESULT_VERIFIED",
        "flow_asset_id": result["flow_asset_id"],
        "history_version": result["history_version"],
        "evidence_ref": result["evidence_ref"],
        "observed_at": result["observed_at"],
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capabilities-file", required=True, help="JSON captured from the authenticated Flow desktop UI")
    parser.add_argument("--required", default=",".join(DEFAULT_VIDEO_CAMPAIGN_CAPABILITIES),
                        help="Comma-separated Flow capabilities required for this deliverable")
    args = parser.parse_args(argv)
    report = json.loads(Path(args.capabilities_file).read_text(encoding="utf-8"))
    required = [item.strip() for item in args.required.split(",") if item.strip()]
    result = validate_flow_capabilities(report, required)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "READY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
