"""Editorial blog generator, Quora-to-Blog brief compiler, and anti-AI-slop copy linter."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import read_json, resolve_brand_dir, resolve_workspace, slugify, utc_now_iso
from security.sanitizer import redact_secrets

AI_SLOP_PHRASES = [
    "in today's fast-paced world",
    "in today's digital age",
    "in today's digital landscape",
    "delve into",
    "let's delve",
    "game-changer",
    "game changer",
    "unlock the power",
    "unleash the power",
    "revolutionize the way",
    "testament to",
    "it is important to note",
    "moreover, in conclusion",
    "seamlessly integrate",
    "elevate your",
    "tapestry of",
    "double-edged sword",
    "dive deep into",
]

FABRICATED_STAT_RE = re.compile(
    r"\b(?:lighthouse\s+score\s*(?:is|of|:)\s*\d+|domain\s+rating\s*(?:is|of|:)\s*\d+|"
    r"monthly\s+search\s+volume\s*(?:is|of|:)\s*\d+|estimated\s+monthly\s+traffic\s*(?:is|of|:)\s*\d+)\b",
    re.IGNORECASE,
)


def _load_mod(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _markdown_to_plain_text(md: str) -> str:
    """Convert Markdown blog content cleanly into readable .txt prose."""
    text = re.sub(r"^#{1,6}\s*", "", md, flags=re.MULTILINE)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"\*(.*?)\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    return text.strip() + "\n"


def lint_humanized_copy(text: str) -> dict[str, Any]:
    """Score copy naturalness, flag AI cliché phrases, measure sentence burstiness, and guard against fabrication."""
    lower = text.lower()
    cliches_found = [phrase for phrase in AI_SLOP_PHRASES if phrase in lower]
    fabricated_hits = FABRICATED_STAT_RE.findall(text)

    # Split prose sentences ignoring markdown headings/urls
    clean_prose = re.sub(r"^#{1,6}.*$", "", text, flags=re.MULTILINE)
    clean_prose = re.sub(r"https?://\S+", "", clean_prose)
    sentences = [s.strip() for s in re.split(r"[.!?]+", clean_prose) if len(s.strip().split()) >= 3]
    lengths = [len(s.split()) for s in sentences]
    words = len(re.findall(r"\b\w+\b", clean_prose))

    avg_len = round(statistics.mean(lengths), 1) if lengths else 0.0
    burstiness_sd = round(statistics.pstdev(lengths), 1) if len(lengths) >= 2 else 0.0

    score = 100
    score -= min(45, len(cliches_found) * 15)
    score -= min(30, len(fabricated_hits) * 30)
    if len(lengths) >= 4 and burstiness_sd < 3.0:
        score -= 10  # monotone sentence pacing
    if words < 120:
        score -= 10  # thin copy penalty
    score = max(0, min(100, score))

    return {
        "human_score": score,
        "word_count": words,
        "reading_time_minutes": max(1, round(words / 210)) if words else 0,
        "sentence_count": len(sentences),
        "avg_sentence_words": avg_len,
        "sentence_burstiness_sd": burstiness_sd,
        "cliche_hits": cliches_found,
        "fabricated_metric_hits": fabricated_hits,
        "passed": score >= 75 and not fabricated_hits,
    }


def build_quora_to_blog_brief(brand_id: str, workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Assemble discovered Quora FAQs and newspaper/editorial blog references for a brand."""
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    if not (brand_dir / "brand.json").exists():
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    q_dir = brand_dir / "quora-marketing" / "discovered-questions"
    questions = []
    if q_dir.exists():
        for qf in sorted(q_dir.glob("*.json")):
            qd = read_json(qf)
            if qd:
                questions.append({
                    "question_id": qd.get("question_id"),
                    "platform": qd.get("platform"),
                    "question_text": qd.get("question_text"),
                    "source_url": qd.get("source_url"),
                })

    ref_dir = brand_dir / "blogs" / "references"
    ref_files = [
        str(p.resolve())
        for p in sorted(ref_dir.glob("*"))
        if p.is_file() and p.name.lower() != "readme.md"
    ] if ref_dir.exists() else []

    keywords = read_json(brand_dir / "intelligence" / "keywords" / "keywords.json", default=[])
    question_kws = [k["keyword"] for k in keywords if k.get("category") in {"question_based", "informational", "long_tail"}][:12]

    return {
        "brand_id": norm_brand,
        "quora_questions_count": len(questions),
        "quora_questions": questions,
        "blog_reference_files": ref_files,
        "target_blog_keywords": question_kws,
    }


def save_blog_post(
    brand_id: str,
    title: str,
    markdown_body: str,
    *,
    quora_sources: list[str] | None = None,
    newspaper_sources: list[str] | None = None,
    target_keyword: str = "",
    force: bool = False,
    workspace_root: str | Path | None = None,
) -> dict[str, Any]:
    """Lint, sanitize, and persist a humanized brand blog as paired .md and .txt files."""
    wm = _load_mod("workspace_manager", "asset-manager/workspace_manager.py")
    re_eng = _load_mod("reference_engine", "research-utils/reference_engine.py")
    root = resolve_workspace(workspace_root)
    norm_brand = slugify(brand_id)
    brand_dir = resolve_brand_dir(root, norm_brand)
    if not (brand_dir / "brand.json").exists():
        raise FileNotFoundError(f"Brand '{norm_brand}' not found.")

    clean_body = redact_secrets(markdown_body.strip())
    lint = lint_humanized_copy(clean_body)
    if lint["fabricated_metric_hits"] and not force:
        raise ValueError(f"Blocked blog save due to fabricated SEO metric phrase: {lint['fabricated_metric_hits']}")

    footer_lines = ["", "---", "## Editorial Provenance & References"]
    if target_keyword:
        footer_lines.append(f"- **Primary Keyword Focus:** `{target_keyword}`")
    if quora_sources:
        footer_lines.append("- **Quora FAQ Questions Referenced:** " + ", ".join(quora_sources))
    if newspaper_sources:
        footer_lines.append("- **Editorial / Newspaper Benchmarks:** " + ", ".join(newspaper_sources))
    footer_lines.append(f"- **Published / Drafted Timestamp:** {utc_now_iso()}")

    full_md = (
        (f"# {title}\n\n" if not clean_body.lstrip().startswith("# ") else "")
        + clean_body
        + "\n"
        + "\n".join(footer_lines)
        + "\n"
    )
    gen_dir = brand_dir / "blogs" / "generated"
    gen_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(title)
    md_path = gen_dir / f"{slug}.md"
    txt_path = gen_dir / f"{slug}.txt"
    md_path.write_text(full_md, encoding="utf-8")
    txt_path.write_text(_markdown_to_plain_text(full_md), encoding="utf-8")

    wm.update_brand_memory(
        norm_brand,
        workflow_event={"workflow": "blog", "summary": f"Published humanized blog '{title}' (human_score={lint['human_score']})"},
        workspace_root=root,
    )
    re_eng.build_reference_manifest(norm_brand, workspace_root=root)

    return {
        "brand_id": norm_brand,
        "md_path": str(md_path.resolve()),
        "txt_path": str(txt_path.resolve()),
        "lint": lint,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Editorial blog & anti-AI-slop linter CLI.")
    parser.add_argument("--workspace", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lint = sub.add_parser("lint", help="Check copy humanization score and anti-fabrication compliance")
    p_lint.add_argument("--file", required=True)

    p_brief = sub.add_parser("blog-brief", help="Build Quora-to-Blog editorial brief for a brand")
    p_brief.add_argument("--brand-id", required=True)

    p_save = sub.add_parser("save-blog", help="Save validated humanized blog post as .md and .txt")
    p_save.add_argument("--brand-id", required=True)
    p_save.add_argument("--title", required=True)
    p_save.add_argument("--body-file", required=True)
    p_save.add_argument("--keyword", default="")
    p_save.add_argument("--quora-sources", nargs="*", default=[])
    p_save.add_argument("--newspaper-sources", nargs="*", default=[])

    args = parser.parse_args(argv)
    if args.cmd == "lint":
        text = Path(args.file).read_text(encoding="utf-8")
        print(json.dumps(lint_humanized_copy(text), indent=2))
    elif args.cmd == "blog-brief":
        print(json.dumps(build_quora_to_blog_brief(args.brand_id, workspace_root=args.workspace), indent=2))
    elif args.cmd == "save-blog":
        body = Path(args.body_file).read_text(encoding="utf-8")
        print(
            json.dumps(
                save_blog_post(
                    args.brand_id,
                    args.title,
                    body,
                    target_keyword=args.keyword,
                    quora_sources=args.quora_sources,
                    newspaper_sources=args.newspaper_sources,
                    workspace_root=args.workspace,
                ),
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
