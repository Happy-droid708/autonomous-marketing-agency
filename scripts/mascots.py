"""Mascot registry and CLI banner printer for Autonomous AI Marketing Agency sub-skills."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class MascotSpec:
    command: str
    skill_name: str
    mascot_name: str
    emoji: str
    title: str
    tagline: str
    art: tuple[str, ...]

    def render_banner(self, ascii_only: bool = False) -> str:
        badge = f"[{self.skill_name}]" if ascii_only else f"{self.emoji}  [/{self.skill_name}]"
        header = f"{badge} {self.mascot_name} -- {self.title}"
        sep = "-" * max(len(header), 56)
        lines = [sep, header, f"Autonomous AI Marketing Agency | {self.tagline}", sep]
        lines.extend(self.art)
        lines.append(sep)
        return "\n".join(lines)


MASCOTS: dict[str, MascotSpec] = {
    "autonomous-marketing-agency": MascotSpec(
        command="/autonomous-marketing-agency",
        skill_name="autonomous-marketing-agency",
        mascot_name="Astra the Agency Commander",
        emoji="🤖",
        title="4-Layer Multi-Agent Orchestrator",
        tagline="Research -> Strategy -> Brand Consistency -> Approval -> Measure",
        art=(
            r"   [o_o]   Astra the Agency Commander",
            r"   /|__|\  Autonomous AI Marketing Agency · Command Center",
            r"    d  b",
        ),
    ),
    "brands": MascotSpec(
        command="/brands",
        skill_name="brands",
        mascot_name="Barnaby the Brand Owl",
        emoji="🦉",
        title="Brand Scout & Vault Keeper",
        tagline="Inspect saved brands, active brand state & reference drop folders",
        art=(
            r"    ,___,",
            r"    (O,O)   Barnaby the Brand Owl",
            r"    /)__)   Autonomous AI Marketing Agency · /brands",
            r'    -"-"-',
        ),
    ),
    "new-brand": MascotSpec(
        command="/new-brand",
        skill_name="new-brand",
        mascot_name="Sparky the Genesis Fox",
        emoji="🦊",
        title="Brand Architect & Onboarding Lead",
        tagline="Create isolated brand workspace, memory & initial auto-references",
        art=(
            r"    /\   /\ ",
            r"   (  ^.^  )  Sparky the Genesis Fox",
            r"    \  w  /   Autonomous AI Marketing Agency · /new-brand",
            r"     `---'",
        ),
    ),
    "campaign": MascotSpec(
        command="/campaign",
        skill_name="campaign",
        mascot_name="Rex the Campaign Lion",
        emoji="🦁",
        title="Chief Campaign Commander",
        tagline="Full-funnel strategy, Meta Ads intelligence & QA-gated creative",
        art=(
            r"    ,wWWw,",
            r"   ( o  o )  Rex the Campaign Lion",
            r"   (  ><  )  Autonomous AI Marketing Agency · /campaign",
            r"    `----'",
        ),
    ),
    "blog": MascotSpec(
        command="/blog",
        skill_name="blog",
        mascot_name="Quill the Editorial Penguin",
        emoji="🐧",
        title="Investigative Storyteller",
        tagline="Humanized, newspaper-referenced, Quora-grounded .md & .txt blogs",
        art=(
            r"    (o_",
            r"    //\    Quill the Editorial Penguin",
            r"    V_/_   Autonomous AI Marketing Agency · /blog",
        ),
    ),
    "real-video-edit": MascotSpec(
        command="/real-video-edit",
        skill_name="real-video-edit",
        mascot_name="Kino the Director Chameleon",
        emoji="🦎",
        title="Precision Video & Motion Director",
        tagline="Real stock/assets, motion-graphic icons, audio ducking & safe captions",
        art=(
            r"    <(o )___",
            r"     ( ._> /  Kino the Director Chameleon",
            r"      `---'   Autonomous AI Marketing Agency · /real-video-edit",
        ),
    ),
    "keyword": MascotSpec(
        command="/keyword",
        skill_name="keyword",
        mascot_name="Scout the SEO Hound",
        emoji="🐕",
        title="Keyword Gap & Roadmap Tracker",
        tagline="9-category keyword gap discovery & 30/60/90-day SEO roadmap",
        art=(
            r"     /^ ^\ ",
            r"    / 0 0 \  Scout the SEO Hound",
            r"    V\ Y /V  Autonomous AI Marketing Agency · /keyword",
            r"     / - \ ",
        ),
    ),
    "quora-answer": MascotSpec(
        command="/quora-answer",
        skill_name="quora-answer",
        mascot_name="Socrates the Community Frog",
        emoji="🐸",
        title="Community Q&A Strategist",
        tagline="High-intent Quora/Reddit discovery & approval-gated answer drafts",
        art=(
            r"     @..@",
            r"    (----)   Socrates the Community Frog",
            r"   ( >__< )  Autonomous AI Marketing Agency · /quora-answer",
            r"   ^^ ~~ ^^",
        ),
    ),
    "auto-make-references": MascotSpec(
        command="/auto-make-references",
        skill_name="auto-make-references",
        mascot_name="Octo the Reference Octopus",
        emoji="🐙",
        title="Multi-Arm Reference Engine",
        tagline="Detect reference gaps, check freshness & merge brand intel cleanly",
        art=(
            r"     .---.",
            r"    ( o o )  Octo the Reference Octopus",
            r"    / /|\ \  Autonomous AI Marketing Agency · /auto-make-references",
            r"   (_/ | \_)",
        ),
    ),
}

ALIASES: dict[str, str] = {
    "quora-answers": "quora-answer",
    "agency": "autonomous-marketing-agency",
}


def resolve_mascot(name: str) -> MascotSpec:
    key = name.strip().lstrip("/").lower()
    key = ALIASES.get(key, key)
    if key not in MASCOTS:
        valid = ", ".join(MASCOTS.keys())
        raise KeyError(f"Unknown mascot/sub-skill '{name}'. Valid options: {valid}")
    return MASCOTS[key]


def _configure_utf8_stdout() -> bool:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            return True
        except Exception:
            return False
    return False


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdout()
    parser = argparse.ArgumentParser(description="Autonomous AI Marketing Agency CLI Mascot Registry")
    sub = parser.add_subparsers(dest="action", required=True)

    p_show = sub.add_parser("show", help="Print the CLI mascot banner for a sub-skill")
    p_show.add_argument("skill", help="Sub-skill name (e.g., brands, new-brand, campaign, blog)")
    p_show.add_argument("--ascii", action="store_true", help="Omit emoji for plain ASCII terminals")

    p_list = sub.add_parser("list", help="List all sub-skills and their CLI mascots")
    p_list.add_argument("--ascii", action="store_true", help="Omit emoji for plain ASCII terminals")

    sub.add_parser("json", help="Print all mascots as JSON")

    args = parser.parse_args(argv)
    if args.action == "show":
        spec = resolve_mascot(args.skill)
        print(spec.render_banner(ascii_only=args.ascii))
        return 0
    if args.action == "list":
        for spec in MASCOTS.values():
            prefix = "" if args.ascii else f"{spec.emoji} "
            print(f"{spec.command:<28} {prefix}{spec.mascot_name} -- {spec.title}")
        return 0
    if args.action == "json":
        payload = {k: {**asdict(v), "banner": v.render_banner()} for k, v in MASCOTS.items()}
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
