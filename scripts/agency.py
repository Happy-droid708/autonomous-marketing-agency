"""Unified cross-harness CLI orchestrator ('Marketing Operating System') for Autonomous Marketing Agency."""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import (
    read_json,
    record_workspace_hint,
    resolve_brand_dir,
    resolve_workspace,
    slugify,
    utc_now_iso,
    write_json_atomic,
    write_text_atomic,
)
from content_ops import _markdown_to_plain_text, build_quora_to_blog_brief, generate_blog_outline
from harness_adapter import detect_capabilities, resolve_runtime_paths
from validation.evaluator import evaluate_brand_workspace


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def run_doctor(brand_id: str | None = None, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Run full environment + workspace + multi-dimensional brand health audit."""
    wm = _load("workspace_manager", "asset-manager/workspace_manager.py")
    root = resolve_workspace(workspace_root)
    record_workspace_hint(root)
    brands = wm.list_brands(workspace_root=root)["brands"]
    caps = detect_capabilities()
    paths = resolve_runtime_paths(explicit_workspace=root)

    targets = [slugify(brand_id)] if brand_id else [b["brand_id"] for b in brands]
    audits = [evaluate_brand_workspace(bid, workspace_root=root) for bid in targets if (resolve_brand_dir(root, bid) / "brand.json").exists()]
    overall_ok = all(a["passed"] for a in audits) if audits else True
    return {
        "workspace": str(root.resolve()),
        "checked_at": utc_now_iso(),
        "environment": caps["environment"],
        "paths": paths,
        "tools": caps["tools"],
        "integrations": caps["integrations"],
        "fallbacks": caps["fallbacks"],
        "brand_count": len(brands),
        "overall_passed": overall_ok,
        "brand_audits": audits,
    }


def export_executive_brief(brand_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Compile a self-contained executive brand brief (.md + .json) in brands/<brand_id>/memory/."""
    wm = _load("workspace_manager", "asset-manager/workspace_manager.py")
    pe = _load("precision_edit", "video_editor/precision_edit.py")
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    ctx = wm.get_brand_context(norm_brand, workspace_root=root)
    audit = evaluate_brand_workspace(norm_brand, workspace_root=root)
    blog_brief = build_quora_to_blog_brief(norm_brand, workspace_root=root)
    vid = pe.discover_video_assets(norm_brand, workspace_root=root)
    brand_dir = resolve_brand_dir(root, norm_brand)
    mem = read_json(brand_dir / "memory" / "brand-memory.json", default={})

    brief_json = {
        "brand": ctx["brand"],
        "generated_at": utc_now_iso(),
        "health": {"score": audit["health_score"], "grade": audit["grade"], "dimensions": audit["dimensions"]},
        "counts": ctx["intelligence_artifact_counts"],
        "campaigns": ctx["campaigns"],
        "video_assets": vid["counts"],
        "quora_to_blog_topics": len(blog_brief["quora_questions"]),
        "recommendations": audit["recommendations"],
    }
    json_path = write_json_atomic(brand_dir / "memory" / "executive-brief.json", brief_json)

    dims_md = "\n".join(f"- **{k}**: {v}/100" for k, v in audit["dimensions"].items())
    recs_md = "\n".join(f"- {r}" for r in audit["recommendations"])
    md = f"""# Executive Brand Brief — {ctx['brand']['brand_name']} (`{norm_brand}`)

Generated: {brief_json['generated_at']}
Workspace Path: `{brand_dir.resolve()}`
Health Score: **{audit['health_score']}/100 (Grade {audit['grade']})**

## Positioning & Audience
- **Industry:** {ctx['brand'].get('industry', '')}
- **Value Proposition:** {ctx['brand'].get('identity', {}).get('value_proposition', 'N/A')}
- **Target Segments:** {', '.join(mem.get('audience_segments', [])) or 'N/A'}

## Multi-Dimensional Readiness
{dims_md}

## Asset & Artifact Inventory
- Campaigns: {len(ctx['campaigns'])}
- Competitor Profiles: {ctx['intelligence_artifact_counts'].get('competitors', 0)}
- Keywords Files: {ctx['intelligence_artifact_counts'].get('keywords', 0)}
- Meta Ad Benchmarks: {ctx['intelligence_artifact_counts'].get('meta-ads', 0)}
- Quora Questions Discovered: {blog_brief['quora_questions_count']}
- Approved Assets: {len(ctx['brand'].get('approved_assets', []))}
- Video Editing Assets (Stock / Icons / BGM): {vid['counts']['raw_stock']} / {vid['counts']['motion_graphics']} / {vid['counts']['bgm']}

## Top Recommendations
{recs_md}
"""
    md_path = brand_dir / "memory" / "executive-brief.md"
    write_text_atomic(md_path, md)
    return {"brand_id": norm_brand, "md_path": str(md_path.resolve()), "json_path": str(json_path.resolve()), "health_score": audit["health_score"]}


def auto_heal_workspace(brand_id: str | None = None, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Repair missing directories, companion .txt exports, reference manifests & brief exports."""
    wm = _load("workspace_manager", "asset-manager/workspace_manager.py")
    re_eng = _load("reference_engine", "research-utils/reference_engine.py")
    root = resolve_workspace(workspace_root)
    wm.init_workspace(root)
    brands = wm.list_brands(workspace_root=root)["brands"]
    targets = [slugify(brand_id)] if brand_id else [b["brand_id"] for b in brands]

    repaired: list[dict[str, Any]] = []
    for bid in targets:
        bdir = resolve_brand_dir(root, bid)
        if not (bdir / "brand.json").exists():
            continue
        wm.init_brand_tree(bdir)
        txt_fixed = 0
        blog_gen = bdir / "blogs" / "generated"
        if blog_gen.exists():
            for md_file in sorted(blog_gen.glob("*.md")):
                txt_p = md_file.with_suffix(".txt")
                if not txt_p.exists():
                    write_text_atomic(txt_p, _markdown_to_plain_text(md_file.read_text(encoding="utf-8", errors="ignore")))
                    txt_fixed += 1
        drafts_dir = bdir / "quora-marketing" / "answer-drafts"
        if drafts_dir.exists():
            for jf in sorted(drafts_dir.glob("*.json")):
                txt_p = jf.with_suffix(".txt")
                if not txt_p.exists():
                    obj = read_json(jf) or {}
                    body_txt = obj.get("draft_markdown") or obj.get("answer_text") or ""
                    if obj.get("question_text") or obj.get("source_url"):
                        plain = f"Question: {obj.get('question_text', '')}\nURL: {obj.get('source_url', '')}\n\n{body_txt}\n"
                    else:
                        plain = f"{body_txt}\n"
                    write_text_atomic(txt_p, plain)
                    txt_fixed += 1
        re_eng.build_reference_manifest(bid, workspace_root=root)
        brief = export_executive_brief(bid, workspace_root=root)
        repaired.append({"brand_id": bid, "companion_txt_repaired": txt_fixed, "health_score": brief["health_score"]})

    return {"workspace": str(root.resolve()), "repaired_at": utc_now_iso(), "brands": repaired}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unified CLI for Autonomous Marketing Agency OS.")
    parser.add_argument("--workspace", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("brands", help="List brands & active brand (/brands)")

    p_nb = sub.add_parser("new-brand", help="Create isolated brand + run /auto-make-references (/new-brand)")
    p_nb.add_argument("--name", required=True)
    p_nb.add_argument("--industry", default="General")
    p_nb.add_argument("--website", default="")
    p_nb.add_argument("--mode", default="auto", choices=["auto", "user_references"])

    p_sel = sub.add_parser("select-brand", help="Switch persistent active brand")
    p_sel.add_argument("--brand-id", required=True)

    p_mode = sub.add_parser("set-mode", help="Switch brand between 'auto' (autonomous) and 'user_references' (your own references)")
    p_mode.add_argument("--brand-id", required=True)
    p_mode.add_argument("--mode", required=True, choices=["auto", "user_references"])

    p_ing = sub.add_parser("ingest-refs", help="Save user-supplied reference files into brands/<id>/references/user-supplied/")
    p_ing.add_argument("--brand-id", required=True)
    p_ing.add_argument("--category", default=None, choices=["images", "videos", "audio", "competitors", "documents"])
    p_ing.add_argument("--files", nargs="+", required=True)

    p_wf = sub.add_parser("workflow", help="Prepare /campaign, /blog, /real-video-edit, /keyword, or /quora-answer")
    p_wf.add_argument("workflow_name")
    p_wf.add_argument("--brand-id", default=None)
    p_wf.add_argument("--new-brand", default=None)
    p_wf.add_argument("--industry", default="General")
    p_wf.add_argument("--website", default="")
    p_wf.add_argument("--mode", default=None, choices=["auto", "user_references"])

    p_ar = sub.add_parser("auto-refs", help="Detect reference gaps & initialize missing trees (/auto-make-references)")
    p_ar.add_argument("--brand-id", required=True)
    p_ar.add_argument("--workflow", default="all")

    p_doc = sub.add_parser("doctor", help="Audit tools, schemas, governance, security & 0-100 health score")
    p_doc.add_argument("--brand-id", default=None)

    p_ex = sub.add_parser("export-brief", help="Generate executive-brief.md + .json inside brand memory")
    p_ex.add_argument("--brand-id", required=True)

    p_dash = sub.add_parser("dashboard", help="Launch localhost dashboard")
    p_dash.add_argument("--host", default="127.0.0.1")
    p_dash.add_argument("--port", type=int, default=8765)

    p_dag = sub.add_parser("init-dag", help="Bootstrap standard multi-channel task DAG for a campaign")
    p_dag.add_argument("--campaign-id", required=True)
    p_dag.add_argument("--workflow", default="campaign")

    p_app = sub.add_parser("approve-task", help="Approve or reject a waiting approval gate task")
    p_app.add_argument("--campaign-id", required=True)
    p_app.add_argument("--task-id", required=True)
    p_app.add_argument("--decision", default="APPROVED", choices=["APPROVED", "REJECTED", "MODIFIED"])
    p_app.add_argument("--notes", default="")

    p_rep = sub.add_parser("replay-dlq", help="Replay a failed task from the Dead-Letter Queue")
    p_rep.add_argument("--campaign-id", required=True)
    p_rep.add_argument("--task-id", required=True)

    p_heal = sub.add_parser("heal", help="Auto-heal brand directories, companion .txt exports & reference manifests")
    p_heal.add_argument("--brand-id", default=None)

    p_bo = sub.add_parser("blog-outline", help="Generate a grounded editorial outline from Quora + keywords")
    p_bo.add_argument("--brand-id", required=True)
    p_bo.add_argument("--topic", required=True)
    p_bo.add_argument("--keyword", default="")

    p_mas = sub.add_parser("mascots", help="Show CLI mascots for Autonomous AI Marketing Agency sub-skills")
    p_mas.add_argument("mascot_action", choices=["list", "show", "json"], default="list", nargs="?")
    p_mas.add_argument("mascot_skill", nargs="?", default=None)
    p_mas.add_argument("--ascii", action="store_true")

    sub.add_parser("capabilities", help="Inspect cross-harness runtime paths, tools, and fallback modes")
    sub.add_parser("contracts", help="List specialized agent I/O contracts, permissions, and budgets")

    p_qa = sub.add_parser("qa", help="Run independent QA pipeline (infra vs creative quality + Critical blocker check)")
    p_qa.add_argument("--brand-id", required=True)
    p_qa.add_argument("--campaign-id", required=True)
    p_qa.add_argument("--creator-agent", required=True)
    p_qa.add_argument("--reviewer-agent", default="quality-assurance-director")
    p_qa.add_argument("--assets", nargs="*", default=[])
    p_qa.add_argument("--cta", default="")
    p_qa.add_argument("--platform", default="instagram-reels")

    p_met = sub.add_parser("record-metrics", help="Ingest verified performance CSV/metrics and update brand learnings")
    p_met.add_argument("--brand-id", required=True)
    p_met.add_argument("--campaign-id", required=True)
    p_met.add_argument("--csv", required=True)
    p_met.add_argument("--cta", default="")
    p_met.add_argument("--angle", default="")

    p_am = sub.add_parser("approve-memory", help="Approve or reject a pending critical brand memory proposal")
    p_am.add_argument("--brand-id", required=True)
    p_am.add_argument("--proposal-id", required=True)
    p_am.add_argument("--decision", default="APPROVED", choices=["APPROVED", "REJECTED"])

    p_stg = sub.add_parser("transition-stage", help="Transition campaign lifecycle stage (BRIEF -> ... -> LEARNING)")
    p_stg.add_argument("--campaign-id", required=True)
    p_stg.add_argument("--stage", required=True)
    p_stg.add_argument("--notes", default="")

    p_thm = sub.add_parser("analyze-theme", help="Extract Edit-Kit brand-theme.json from logo, images, or video")
    p_thm.add_argument("--brand-id", required=True)
    p_thm.add_argument("--style", default=None)
    p_thm.add_argument("--video", default=None)
    p_thm.add_argument("--logo", default=None)

    p_vid = sub.add_parser("analyze-video-ref", help="Deconstruct brand reference videos into video-style-dna.json")
    p_vid.add_argument("--brand-id", required=True)

    p_lic = sub.add_parser("fetch-assets", help="Search/download CC0/CC-BY assets via Openverse/Pixabay/Freesound")
    p_lic.add_argument("--brand-id", required=True)
    p_lic.add_argument("--kind", choices=["image", "audio"], default="image")
    p_lic.add_argument("--query", required=True)
    p_lic.add_argument("--limit", type=int, default=6)
    p_lic.add_argument("--cc0", action="store_true")
    p_lic.add_argument("--download-first", action="store_true")

    p_bp = sub.add_parser("campaign-blueprint", help="Generate multi-track Edit-Kit campaign blueprint")
    p_bp.add_argument("--brand-id", required=True)
    p_bp.add_argument("--objective", default="conversion")
    p_bp.add_argument("--style", default=None)

    p_sb = sub.add_parser("campaign-storyboard", help="Generate themed STORYBOARD.md, storyboard.html, cues.json & ledger.json")
    p_sb.add_argument("--brand-id", required=True)
    p_sb.add_argument("--campaign-id", required=True)
    p_sb.add_argument("--title", required=True)
    p_sb.add_argument("--aspect", default="9:16")
    p_sb.add_argument("--duration", type=float, default=30.0)
    p_sb.add_argument("--style", default=None)

    p_vk = sub.add_parser("campaign-video-kit", help="Scaffold MotionKit/CreatorFX project + frame-synced SFX/music mix")
    p_vk.add_argument("--brand-id", required=True)
    p_vk.add_argument("--campaign-id", required=True)
    p_vk.add_argument("--slug", required=True)
    p_vk.add_argument("--aspect", default="9:16")
    p_vk.add_argument("--duration", type=float, default=30.0)
    p_vk.add_argument("--style", default=None)
    p_vk.add_argument("--bpm", type=float, default=96.0)
    p_vk.add_argument("--mood", default="warm", choices=["warm", "tech", "calm"])
    p_vk.add_argument("--voice", default=None)
    p_vk.add_argument("--headline", default="")

    p_vqa = sub.add_parser("qa-video", help="Run Edit-Kit technical QA (format, -14 LUFS loudness, SFX sync, sheet)")
    p_vqa.add_argument("--video", required=True)
    p_vqa.add_argument("--expect", default=None)
    p_vqa.add_argument("--lufs", type=float, default=-14.0)
    p_vqa.add_argument("--cues", default=None)
    p_vqa.add_argument("--sfx", default=None)
    p_vqa.add_argument("--sheet-out", default=None)

    p_cb = sub.add_parser("lock-character-bible", help="Phase 1: Create & lock immutable campaign-parent Character Identity Bible (6 visual views + 6-field voice)")
    p_cb.add_argument("--brand-id", required=True)
    p_cb.add_argument("--campaign-id", required=True)
    p_cb.add_argument("--file", required=True, help="JSON file with visual_style, relevant_campaign_context, characters, qc_thresholds")
    p_cb.add_argument("--allow-revision", action="store_true")
    p_cb.add_argument("--approve-visual", action="store_true")
    p_cb.add_argument("--approve-voice", action="store_true")

    p_acp = sub.add_parser("approve-character-phase", help="Phase 1 Gate: Record explicit owner approval for visual and voice identity")
    p_acp.add_argument("--brand-id", required=True)
    p_acp.add_argument("--campaign-id", required=True)
    p_acp.add_argument("--visual", action="store_true")
    p_acp.add_argument("--voice", action="store_true")
    p_acp.add_argument("--approver", default="campaign_owner")
    p_acp.add_argument("--notes", default="")

    p_rc = sub.add_parser("revise-character", help="Create explicit new approved version of campaign Character Identity Bible")
    p_rc.add_argument("--brand-id", required=True)
    p_rc.add_argument("--campaign-id", required=True)
    p_rc.add_argument("--file", required=True, help="JSON file with updated characters list")
    p_rc.add_argument("--approve-visual", action="store_true")
    p_rc.add_argument("--approve-voice", action="store_true")

    p_ic = sub.add_parser("import-character", help="Reuse persisted brand-level character asset in another campaign")
    p_ic.add_argument("--brand-id", required=True)
    p_ic.add_argument("--campaign-id", required=True)
    p_ic.add_argument("--character-id", required=True)

    p_ds = sub.add_parser("develop-storyline", help="Phase 2: Develop storyline after Phase 1 visual+voice approval")
    p_ds.add_argument("--brand-id", required=True)
    p_ds.add_argument("--campaign-id", required=True)
    p_ds.add_argument("--file", required=True, help="JSON file with story_arc, character_motivation, acts, scene_sequence, emotional_progression, continuity_requirements")

    p_psg = sub.add_parser("plan-scene-graph", help="Phase 3: Plan inherited scene graph after Phase 2 storyline approval")
    p_psg.add_argument("--brand-id", required=True)
    p_psg.add_argument("--campaign-id", required=True)
    p_psg.add_argument("--file", required=True, help="JSON file with scenes list")

    p_rs = sub.add_parser("register-scene", help="Register a child scene with strict parent identity inheritance validation")
    p_rs.add_argument("--brand-id", required=True)
    p_rs.add_argument("--campaign-id", required=True)
    p_rs.add_argument("--file", required=True, help="JSON file defining child scene")

    p_ctx = sub.add_parser("build-scene-context", help="Phase 4: Build partitioned GenerationContext + provider payload for a scene")
    p_ctx.add_argument("--brand-id", required=True)
    p_ctx.add_argument("--campaign-id", required=True)
    p_ctx.add_argument("--scene-id", required=True)
    p_ctx.add_argument("--provider", default="google_flow")
    p_ctx.add_argument("--prev-scene", default=None)

    p_sid = sub.add_parser("validate-scene-identity", help="Validate generated frames against canonical character references")
    p_sid.add_argument("--brand-id", required=True)
    p_sid.add_argument("--campaign-id", required=True)
    p_sid.add_argument("--scene-id", required=True)
    p_sid.add_argument("--frames", nargs="+", required=True)

    p_av = sub.add_parser("validate-av-sync", help="Phase 5: Validate script dialogue match, voice consistency, lip-sync & audio continuity")
    p_av.add_argument("--brand-id", required=True)
    p_av.add_argument("--campaign-id", required=True)
    p_av.add_argument("--scene-id", required=True)
    p_av.add_argument("--dialogue", default=None)
    p_av.add_argument("--lip-sync-offset-ms", type=float, default=None)
    p_av.add_argument("--emotion", default=None)
    p_av.add_argument("--lufs", type=float, default=None)
    p_av.add_argument("--prev-lufs", type=float, default=None)
    p_av.add_argument("--media", default=None, help="Optional .wav/.mp4 file path for automatic integrated LUFS measurement")

    p_cs = sub.add_parser("character-status", help="Inspect Phases 1-6 character pipeline status & next allowed step")
    p_cs.add_argument("--brand-id", required=True)
    p_cs.add_argument("--campaign-id", required=True)

    p_ds = sub.add_parser("dag-status", help="Run campaign DAG preflight diagnostics, open circuits, & next runnable tasks")
    p_ds.add_argument("--campaign-id", required=True)

    p_res = sub.add_parser("resume-campaign", help="Reset interrupted RUNNING tasks and report resumable campaign state")
    p_res.add_argument("--campaign-id", required=True)

    p_rt = sub.add_parser("reclaim-timeouts", help="Reclaim timed-out RUNNING tasks and schedule backoff retries or DLQ")
    p_rt.add_argument("--campaign-id", required=True)

    p_cid = sub.add_parser("validate-campaign-identity", help="Phase 6: Audit campaign-wide character identity & AV consistency before assembly")
    p_cid.add_argument("--brand-id", required=True)
    p_cid.add_argument("--campaign-id", required=True)
    p_cid.add_argument("--require-av-sync", action="store_true")

    p_pa = sub.add_parser("prompt-architect", help="Run 15-step Prompt Intelligence & Flow Script Pipeline from brief/JSON")
    p_pa.add_argument("--brand-id", required=True)
    p_pa.add_argument("--campaign-id", default=None)
    p_pa.add_argument("--brief", default=None, help="Conversational brief text")
    p_pa.add_argument("--file", default=None, help="Optional JSON brief file")

    p_upp = sub.add_parser("update-prompt-parent", help="Update Campaign Parent or Story Parent prompt with versioning")
    p_upp.add_argument("--brand-id", required=True)
    p_upp.add_argument("--campaign-id", required=True)
    p_upp.add_argument("--target", default="campaign_parent", choices=["campaign_parent", "story_parent"])
    p_upp.add_argument("--file", required=True, help="JSON file of field updates")
    p_upp.add_argument("--reason", default="CLI parent prompt update")

    p_prop = sub.add_parser("propagate-parent", help="Selectively propagate parent/character/product edits to affected scenes only")
    p_prop.add_argument("--brand-id", required=True)
    p_prop.add_argument("--campaign-id", required=True)
    p_prop.add_argument("--fields", nargs="*", default=None)

    p_reg = sub.add_parser("regenerate-scene-prompt", help="Regenerate a single scene child prompt without touching other scenes")
    p_reg.add_argument("--brand-id", required=True)
    p_reg.add_argument("--campaign-id", required=True)
    p_reg.add_argument("--scene-id", required=True)
    p_reg.add_argument("--directive", default="")

    p_rb = sub.add_parser("rollback-prompt", help="Rollback parent, character, product, or scene prompt to a previous version")
    p_rb.add_argument("--brand-id", required=True)
    p_rb.add_argument("--campaign-id", required=True)
    p_rb.add_argument("--target", required=True, help="campaign_parent | story_parent | character:<id> | product:<id> | scene:<id>")
    p_rb.add_argument("--to-version", type=int, required=True)

    p_qcp = sub.add_parser("qc-prompts", help="Run 11-dimension Prompt Pipeline QC (1-10) with targeted auto-revision")
    p_qcp.add_argument("--brand-id", required=True)
    p_qcp.add_argument("--campaign-id", required=True)
    p_qcp.add_argument("--no-auto-revise", action="store_true")

    p_vpc = sub.add_parser("validate-prompt-contract", help="Run structural Parent/Child prompt, runtime, lock and version-snapshot validation")
    p_vpc.add_argument("--brand-id", required=True)
    p_vpc.add_argument("--campaign-id", required=True)

    p_efs = sub.add_parser("export-flow-script", help="Export A-M Master Script Package & Flow-ready scene prompts")
    p_efs.add_argument("--brand-id", required=True)
    p_efs.add_argument("--campaign-id", required=True)

    sub.add_parser("runtime-check", help="Run harness-neutral local runtime capability probe (harness_bridge)")

    p_cp = sub.add_parser("checkpoint-plan", help="Inspect atomic campaign checkpoint & resume plan")
    p_cp.add_argument("--campaign-id", required=True)

    p_ae = sub.add_parser("audit-evidence", help="Audit research evidence JSONL for corroboration & contradictions")
    p_ae.add_argument("--file", required=True)

    p_rgp = sub.add_parser("register-gpt-prompt", help="Register verbatim GPT-authored prompt with SHA-256 hash in production manifest")
    p_rgp.add_argument("--brand-id", required=True)
    p_rgp.add_argument("--campaign-id", required=True)
    p_rgp.add_argument("--prompt-id", required=True)
    p_rgp.add_argument("--destination", required=True)
    p_rgp.add_argument("--text", default=None)
    p_rgp.add_argument("--file", default=None)
    p_rgp.add_argument("--version", type=int, default=None)
    p_rgp.add_argument("--status", default="APPROVED")

    p_vgp = sub.add_parser("verify-gpt-prompt", help="Verify active GPT-authored prompt & SHA-256 integrity (returns GPT_PROMPT_REQUIRED if missing)")
    p_vgp.add_argument("--brand-id", required=True)
    p_vgp.add_argument("--campaign-id", required=True)
    p_vgp.add_argument("--prompt-id", required=True)
    p_vgp.add_argument("--destination", default=None)

    args = parser.parse_args(argv)
    wm = _load("workspace_manager", "asset-manager/workspace_manager.py")
    re_eng = _load("reference_engine", "research-utils/reference_engine.py")

    if args.cmd == "brands":
        print(json.dumps(wm.list_brands(workspace_root=args.workspace), indent=2))
    elif args.cmd == "new-brand":
        res = re_eng.prepare_workflow("campaign", new_brand_name=args.name, industry=args.industry, website_url=args.website, reference_mode=args.mode, workspace_root=args.workspace)
        print(json.dumps(res, indent=2))
    elif args.cmd == "select-brand":
        print(json.dumps(wm.select_brand(args.brand_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "set-mode":
        print(json.dumps(wm.set_brand_mode(args.brand_id, args.mode, workspace_root=args.workspace), indent=2))
    elif args.cmd == "ingest-refs":
        print(json.dumps(wm.ingest_user_references(args.brand_id, args.files, category=args.category, workspace_root=args.workspace), indent=2))
    elif args.cmd == "workflow":
        print(json.dumps(re_eng.prepare_workflow(args.workflow_name, brand_id=args.brand_id, new_brand_name=args.new_brand, industry=args.industry, website_url=args.website, reference_mode=args.mode, workspace_root=args.workspace), indent=2))
    elif args.cmd == "auto-refs":
        print(json.dumps(re_eng.detect_missing_references(args.brand_id, args.workflow, workspace_root=args.workspace), indent=2))
    elif args.cmd == "doctor":
        print(json.dumps(run_doctor(args.brand_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "export-brief":
        print(json.dumps(export_executive_brief(args.brand_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "dashboard":
        dash = _load("dashboard_server", "dashboard/server.py")
        return dash.main(["--host", args.host, "--port", str(args.port)] + (["--workspace", args.workspace] if args.workspace else []))
    elif args.cmd == "init-dag":
        te = _load("task_engine", "task_engine/engine.py")
        print(json.dumps(te.bootstrap_campaign_dag(args.campaign_id, workflow=args.workflow, workspace_root=args.workspace), indent=2))
    elif args.cmd == "approve-task":
        te = _load("task_engine", "task_engine/engine.py")
        print(json.dumps(te.resolve_approval(args.campaign_id, args.task_id, args.decision, args.notes, workspace_root=args.workspace), indent=2))
    elif args.cmd == "replay-dlq":
        te = _load("task_engine", "task_engine/engine.py")
        print(json.dumps(te.replay_dead_letter(args.campaign_id, args.task_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "heal":
        print(json.dumps(auto_heal_workspace(args.brand_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "blog-outline":
        print(json.dumps(generate_blog_outline(args.brand_id, args.topic, target_keyword=args.keyword, workspace_root=args.workspace), indent=2))
    elif args.cmd == "mascots":
        import mascots as mascots_mod

        mascot_argv = [args.mascot_action]
        if args.mascot_action == "show":
            mascot_argv.append(args.mascot_skill or "autonomous-marketing-agency")
        if args.ascii and args.mascot_action in ("list", "show"):
            mascot_argv.append("--ascii")
        return mascots_mod.main(mascot_argv)
    elif args.cmd == "capabilities":
        print(json.dumps({"paths": resolve_runtime_paths(explicit_workspace=args.workspace), **detect_capabilities()}, indent=2))
    elif args.cmd == "contracts":
        from agent_contracts import list_contracts
        print(json.dumps(list_contracts(), indent=2))
    elif args.cmd == "qa":
        from qa_engine import run_independent_qa
        res = run_independent_qa(
            args.brand_id,
            args.campaign_id,
            creator_agent=args.creator_agent,
            reviewer_agent=args.reviewer_agent,
            asset_paths=args.assets,
            cta_text=args.cta,
            platform=args.platform,
            workspace_root=args.workspace,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "record-metrics":
        from learning_loop import analyze_and_record_performance
        res = analyze_and_record_performance(
            args.brand_id,
            args.campaign_id,
            csv_path=args.csv,
            cta_tested=args.cta,
            messaging_angle=args.angle,
            workspace_root=args.workspace,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "approve-memory":
        print(json.dumps(wm.approve_memory_proposal(args.brand_id, args.proposal_id, decision=args.decision, workspace_root=args.workspace), indent=2))
    elif args.cmd == "transition-stage":
        te = _load("task_engine", "task_engine/engine.py")
        print(json.dumps(te.transition_campaign_stage(args.campaign_id, args.stage, notes=args.notes, workspace_root=args.workspace), indent=2))
    elif args.cmd == "analyze-theme":
        from edit_kit.theme_engine import extract_brand_theme
        print(json.dumps(extract_brand_theme(args.brand_id, style=args.style, video_path=args.video, logo_path=args.logo, workspace_root=args.workspace), indent=2))
    elif args.cmd == "analyze-video-ref":
        from edit_kit.video_ref_analyzer import analyze_all_brand_video_references
        print(json.dumps(analyze_all_brand_video_references(args.brand_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "fetch-assets":
        from edit_kit.licensed_assets import download_licensed_asset, search_licensed_assets
        res = search_licensed_assets(args.query, kind=args.kind, limit=args.limit, cc0_only=args.cc0)
        if args.download_first and res["results"]:
            top = res["results"][0]
            ext = ".jpg" if args.kind == "image" else ".mp3"
            res["downloaded"] = download_licensed_asset(
                args.brand_id,
                top["url"],
                f"{slugify(args.query)[:30]}{ext}",
                source=top["source"],
                license_name=top["license"],
                page_url=top.get("page", ""),
                attribution=top.get("attribution", ""),
                kind=args.kind,
                workspace_root=args.workspace,
            )
        print(json.dumps(res, indent=2))
    elif args.cmd == "campaign-blueprint":
        from campaign_studio import recommend_campaign_blueprint
        print(json.dumps(recommend_campaign_blueprint(args.brand_id, objective=args.objective, style=args.style, workspace_root=args.workspace), indent=2))
    elif args.cmd == "campaign-storyboard":
        from campaign_studio import build_themed_storyboard
        print(json.dumps(build_themed_storyboard(args.brand_id, args.campaign_id, args.title, aspect=args.aspect, duration_sec=args.duration, style=args.style, workspace_root=args.workspace), indent=2))
    elif args.cmd == "campaign-video-kit":
        from campaign_studio import build_campaign_video_kit
        print(json.dumps(build_campaign_video_kit(args.brand_id, args.campaign_id, args.slug, aspect=args.aspect, duration_sec=args.duration, style=args.style, bpm=args.bpm, mood=args.mood, voice_path=args.voice, headline=args.headline, workspace_root=args.workspace), indent=2))
    elif args.cmd == "qa-video":
        from edit_kit.project_builder import verify_video_qa
        print(json.dumps(verify_video_qa(args.video, expected_resolution=args.expect, target_lufs=args.lufs, cues_path=args.cues, sfx_path=args.sfx, sheet_out=args.sheet_out), indent=2))
    elif args.cmd == "lock-character-bible":
        from character_identity import create_or_lock_character_bible
        cfg = json.loads(Path(args.file).read_text(encoding="utf-8"))
        res = create_or_lock_character_bible(
            args.brand_id,
            args.campaign_id,
            cfg["characters"],
            visual_style=cfg["visual_style"],
            relevant_campaign_context=cfg.get("relevant_campaign_context", ""),
            qc_thresholds=cfg.get("qc_thresholds"),
            allow_parent_revision=args.allow_revision,
            approve_visual=args.approve_visual,
            approve_voice=args.approve_voice,
            workspace_root=args.workspace,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "approve-character-phase":
        from character_identity import approve_character_phase
        res = approve_character_phase(
            args.brand_id,
            args.campaign_id,
            visual_approved=args.visual,
            voice_approved=args.voice,
            approver=args.approver,
            notes=args.notes,
            workspace_root=args.workspace,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "revise-character":
        from character_identity import revise_character_version
        cfg = json.loads(Path(args.file).read_text(encoding="utf-8"))
        res = revise_character_version(
            args.brand_id,
            args.campaign_id,
            cfg["characters"],
            visual_style=cfg.get("visual_style"),
            relevant_campaign_context=cfg.get("relevant_campaign_context"),
            approve_visual=args.approve_visual,
            approve_voice=args.approve_voice,
            workspace_root=args.workspace,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "import-character":
        from character_identity import import_reusable_character
        print(json.dumps(import_reusable_character(args.brand_id, args.campaign_id, args.character_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "develop-storyline":
        from character_identity import develop_campaign_storyline
        cfg = json.loads(Path(args.file).read_text(encoding="utf-8"))
        res = develop_campaign_storyline(
            args.brand_id,
            args.campaign_id,
            story_arc=cfg["story_arc"],
            character_motivation=cfg["character_motivation"],
            acts=cfg["acts"],
            scene_sequence=cfg["scene_sequence"],
            emotional_progression=cfg["emotional_progression"],
            continuity_requirements=cfg["continuity_requirements"],
            approve_storyline=cfg.get("approve_storyline", True),
            workspace_root=args.workspace,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "plan-scene-graph":
        from character_identity import plan_campaign_scene_graph
        cfg = json.loads(Path(args.file).read_text(encoding="utf-8"))
        scenes = cfg["scenes"] if isinstance(cfg, dict) else cfg
        res = plan_campaign_scene_graph(
            args.brand_id,
            args.campaign_id,
            scenes,
            approve_scene_graph=cfg.get("approve_scene_graph", True) if isinstance(cfg, dict) else True,
            workspace_root=args.workspace,
        )
        print(json.dumps(res, indent=2))
    elif args.cmd == "register-scene":
        from character_identity import register_child_scene
        spec = json.loads(Path(args.file).read_text(encoding="utf-8"))
        print(json.dumps(register_child_scene(args.brand_id, args.campaign_id, spec, workspace_root=args.workspace), indent=2))
    elif args.cmd == "build-scene-context":
        from character_identity import build_scene_generation_context
        print(json.dumps(build_scene_generation_context(args.brand_id, args.campaign_id, args.scene_id, provider=args.provider, previous_approved_scene_id=args.prev_scene, workspace_root=args.workspace), indent=2))
    elif args.cmd == "validate-scene-identity":
        from agency_core import read_json as _rj, slugify as _slug, utc_now_iso as _now
        from character_identity import resolve_campaign_dir as _rcd, resolve_workspace as _rw, update_continuity_ledger, validate_scene_identity
        res = validate_scene_identity(args.brand_id, args.campaign_id, args.scene_id, args.frames, workspace_root=args.workspace)
        root = _rw(args.workspace)
        camp_dir = _rcd(root, args.campaign_id, _slug(args.brand_id))
        sid = _slug(args.scene_id)
        scene_rec = _rj(camp_dir / "strategy" / "scenes" / f"{sid}.json") or {}
        if res["passed"] and scene_rec:
            sdef = scene_rec["scene_definition"]
            update_continuity_ledger(
                args.brand_id,
                args.campaign_id,
                {
                    "scene_id": sid,
                    "order": sdef.get("order", 1),
                    "act": sdef.get("act", "Act 1"),
                    "status": "APPROVED",
                    "character_state": sdef.get("scene_action", ""),
                    "outfit": scene_rec["inherited"]["approved_wardrobe"],
                    "location": sdef.get("location", ""),
                    "props": sdef.get("props", []),
                    "previous_scene_ending": "",
                    "next_scene_starting_conditions": sdef.get("starting_conditions") or sdef.get("ending_state") or "",
                    "ending_frame_path": str(args.frames[-1]),
                    "approved_identity_references": scene_rec["inherited"]["identity_reference_assets"],
                    "generation_metadata": {"provider": "external_cli", "attempts": 1, "last_qc_confidence": res["overall_confidence"], "failed_attributes": res["failed_attributes"], "updated_at": _now()},
                },
                workspace_root=args.workspace,
            )
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1
    elif args.cmd == "validate-av-sync":
        from character_identity import validate_scene_audio_video_sync
        res = validate_scene_audio_video_sync(
            args.brand_id,
            args.campaign_id,
            args.scene_id,
            delivered_dialogue=args.dialogue,
            lip_sync_offset_ms=args.lip_sync_offset_ms,
            observed_emotion=args.emotion,
            audio_lufs=args.lufs,
            previous_scene_lufs=args.prev_lufs,
            media_path=args.media,
            workspace_root=args.workspace,
        )
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1
    elif args.cmd == "character-status":
        from character_identity import get_character_pipeline_status
        print(json.dumps(get_character_pipeline_status(args.brand_id, args.campaign_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "dag-status":
        te = _load("task_engine", "task_engine/engine.py")
        print(json.dumps(te.preflight_campaign(args.campaign_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "resume-campaign":
        te = _load("task_engine", "task_engine/engine.py")
        print(json.dumps(te.resume_campaign(args.campaign_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "reclaim-timeouts":
        te = _load("task_engine", "task_engine/engine.py")
        print(json.dumps({"campaign_id": args.campaign_id, "reclaimed_task_ids": te.reclaim_timed_out_tasks(args.campaign_id, workspace_root=args.workspace)}, indent=2))
    elif args.cmd == "validate-campaign-identity":
        from character_identity import validate_campaign_identity_consistency
        res = validate_campaign_identity_consistency(args.brand_id, args.campaign_id, require_av_sync=args.require_av_sync, workspace_root=args.workspace)
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1
    elif args.cmd == "prompt-architect":
        from prompt_pipeline import run_autonomous_script_pipeline
        brief_arg: Any = json.loads(Path(args.file).read_text(encoding="utf-8")) if args.file else (args.brief or "")
        res = run_autonomous_script_pipeline(args.brand_id, brief_arg, campaign_id=args.campaign_id, workspace_root=args.workspace)
        print(json.dumps({"brand_id": res["brand_id"], "campaign_id": res["campaign_id"], "quality_control": res["quality_control"], "exports": res["exports"]}, indent=2))
    elif args.cmd == "update-prompt-parent":
        from prompt_pipeline import update_parent_prompt
        updates = json.loads(Path(args.file).read_text(encoding="utf-8"))
        print(json.dumps(update_parent_prompt(args.brand_id, args.campaign_id, updates, target=args.target, reason=args.reason, workspace_root=args.workspace), indent=2))
    elif args.cmd == "propagate-parent":
        from prompt_pipeline import propagate_parent_changes
        print(json.dumps(propagate_parent_changes(args.brand_id, args.campaign_id, changed_fields=args.fields, workspace_root=args.workspace), indent=2))
    elif args.cmd == "regenerate-scene-prompt":
        from prompt_pipeline import regenerate_single_scene
        print(json.dumps(regenerate_single_scene(args.brand_id, args.campaign_id, args.scene_id, directive=args.directive, workspace_root=args.workspace), indent=2))
    elif args.cmd == "rollback-prompt":
        from prompt_pipeline import rollback_prompt_version
        print(json.dumps(rollback_prompt_version(args.brand_id, args.campaign_id, args.target, args.to_version, workspace_root=args.workspace), indent=2))
    elif args.cmd == "qc-prompts":
        from prompt_pipeline import _load_pipeline, _save_pipeline, evaluate_prompt_pipeline_qc, validate_prompt_contract
        _, _, cdir, pline = _load_pipeline(args.brand_id, args.campaign_id, workspace_root=args.workspace)
        res = evaluate_prompt_pipeline_qc(pline, auto_revise=not args.no_auto_revise)
        contract = validate_prompt_contract(pline)
        pline["contract_validation"] = contract
        res["contract_validation"] = contract
        res["passed"] = bool(res.get("passed")) and bool(contract.get("passed"))
        _save_pipeline(cdir, pline)
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1
    elif args.cmd == "validate-prompt-contract":
        from prompt_pipeline import _load_pipeline, _save_pipeline, validate_prompt_contract
        _, _, cdir, pline = _load_pipeline(args.brand_id, args.campaign_id, workspace_root=args.workspace)
        res = validate_prompt_contract(pline)
        pline["contract_validation"] = res
        _save_pipeline(cdir, pline)
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1
    elif args.cmd == "export-flow-script":
        from prompt_pipeline import export_script_package
        print(json.dumps(export_script_package(args.brand_id, args.campaign_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "runtime-check":
        from runtime.harness_bridge import detect as detect_runtime
        print(json.dumps(detect_runtime(), indent=2))
    elif args.cmd == "checkpoint-plan":
        from runtime.checkpoint_store import resume_plan
        root = resolve_runtime_paths(explicit_workspace=args.workspace)["workspace_root"]
        print(json.dumps(resume_plan(root, args.campaign_id), indent=2))
    elif args.cmd == "audit-evidence":
        from runtime.evidence_registry import audit_evidence
        print(json.dumps(audit_evidence(args.file), indent=2))
    elif args.cmd == "register-gpt-prompt":
        from runtime.prompt_registry import register_gpt_prompt
        root = resolve_runtime_paths(explicit_workspace=args.workspace)["workspace_root"]
        text = Path(args.file).read_text(encoding="utf-8") if args.file else (args.text or "")
        print(json.dumps(register_gpt_prompt(root, args.brand_id, args.campaign_id, prompt_id=args.prompt_id, destination=args.destination, prompt_text=text, version=args.version, status=args.status), indent=2))
    elif args.cmd == "verify-gpt-prompt":
        from runtime.prompt_registry import verify_gpt_prompt
        root = resolve_runtime_paths(explicit_workspace=args.workspace)["workspace_root"]
        res = verify_gpt_prompt(root, args.brand_id, args.campaign_id, prompt_id=args.prompt_id, destination=args.destination)
        print(json.dumps(res, indent=2))
        return 0 if res["valid"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
