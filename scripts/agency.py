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
    pe = _load("precision_edit", "video_editor/precision_edit.py")
    root = resolve_workspace(workspace_root)
    record_workspace_hint(root)
    brands = wm.list_brands(workspace_root=root)["brands"]

    ffmpeg_bin = pe.find_ffmpeg_binary("ffmpeg")
    ffprobe_bin = pe.find_ffmpeg_binary("ffprobe")
    tools = {
        "python": True,
        "ffmpeg": bool(ffmpeg_bin),
        "ffprobe": bool(ffprobe_bin),
        "ffmpeg_path": ffmpeg_bin,
        "pillow": False,
    }
    try:
        import PIL  # noqa: F401
        tools["pillow"] = True
    except ImportError:
        pass

    targets = [slugify(brand_id)] if brand_id else [b["brand_id"] for b in brands]
    audits = [evaluate_brand_workspace(bid, workspace_root=root) for bid in targets if (resolve_brand_dir(root, bid) / "brand.json").exists()]
    overall_ok = all(a["passed"] for a in audits) if audits else True
    return {
        "workspace": str(root.resolve()),
        "checked_at": utc_now_iso(),
        "tools": tools,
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
                    plain = f"Question: {obj.get('question_text', '')}\nURL: {obj.get('source_url', '')}\n\n{obj.get('answer_text', '')}\n"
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
