"""Tests for Edit-Kit integration across /campaign Studio and advanced multi-modal /auto-make-references."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from PIL import Image, ImageDraw

TESTS_DIR = Path(__file__).resolve().parent
SKILL_ROOT = TESTS_DIR.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / rel)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


wm = _load("workspace_manager", "asset-manager/workspace_manager.py")
re_eng = _load("reference_engine", "research-utils/reference_engine.py")
te = _load("task_engine", "task_engine/engine.py")

import agency
import campaign_studio
import qa_engine
from edit_kit.project_builder import validate_motion_ledger
from edit_kit.theme_engine import contrast_ratio, extract_brand_theme
from edit_kit.video_ref_analyzer import analyze_all_brand_video_references


class EditKitCampaignAndRefsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "marketing-workspace"
        wm.init_workspace(self.ws)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _create_sample_logo(self, brand_id: str) -> Path:
        logo_path = self.ws / "brands" / brand_id / "logos" / "logo.png"
        logo_path.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGB", (240, 240), (11, 16, 38))
        draw = ImageDraw.Draw(img)
        draw.ellipse([40, 40, 200, 200], fill=(212, 175, 55))
        img.save(logo_path, format="PNG")
        return logo_path

    def test_01_advanced_auto_references_multimodal_theme_and_dedupe(self) -> None:
        wm.create_brand("Apex Gem", "Natural Gemstones & Jewelry", website_url="https://apexgem.in", workspace_root=self.ws)
        self._create_sample_logo("apex-gem")

        gaps = re_eng.detect_missing_references("apex-gem", "campaign", workspace_root=self.ws)
        self.assertIn("completeness_score", gaps)
        self.assertIn("modality_status", gaps)
        self.assertTrue(gaps["modality_status"]["brand_theme_ready"])
        self.assertTrue(gaps["adaptive_plans"]["campaign"]["licensed_asset_queries"])

        theme_path = self.ws / "brands" / "apex-gem" / "references" / "intel" / "brand-theme.json"
        self.assertTrue(theme_path.exists())
        theme = json.loads(theme_path.read_text(encoding="utf-8"))
        self.assertEqual(theme["brand_id"], "apex-gem")
        self.assertEqual(theme["isolation_scope"], "brand:apex-gem")
        self.assertGreaterEqual(contrast_ratio((245, 242, 234), (11, 16, 38)), 4.5)

        # Semantic fingerprint deduplication + reliability tier scoring
        e1 = [
            {
                "title": "GIA Certification Standard",
                "category": "trust",
                "summary": "Independent lab certificates increase buyer confidence for high-ticket gemstones.",
                "insights": ["Display GIA/IGI certificate lookup near CTA"],
                "source_url": "https://gia.edu/gem-encyclopedia",
            }
        ]
        e2 = [
            {
                "title": "GIA Certification Standard",
                "category": "trust",
                "summary": "Independent lab certificates increase buyer confidence for high-ticket gemstones.",
                "insights": ["Highlight transparent origin and carat grading"],
                "source_url": "",
            }
        ]
        r1 = re_eng.merge_reference_intel("apex-gem", "campaign", e1, workspace_root=self.ws)
        r2 = re_eng.merge_reference_intel("apex-gem", "campaign", e2, workspace_root=self.ws)
        self.assertEqual(r1["added"], 1)
        self.assertEqual(r2["added"], 0)
        self.assertEqual(r2["updated"], 1)
        merged = json.loads(Path(r2["json_path"]).read_text(encoding="utf-8"))
        self.assertEqual(merged["entry_count"], 1)
        self.assertEqual(merged["entries"][0]["source_reliability"]["tier"], "PRIMARY_INSTITUTIONAL")
        self.assertEqual(len(merged["entries"][0]["insights"]), 2)

    def test_02_video_reference_dna_handles_empty_and_local_videos(self) -> None:
        wm.create_brand("Pulse SaaS", "B2B SaaS Automation", website_url="https://pulsesaas.io", workspace_root=self.ws)
        empty_dna = analyze_all_brand_video_references("pulse-saas", workspace_root=self.ws)
        self.assertEqual(empty_dna["video_count"], 0)
        self.assertTrue(Path(empty_dna["json_path"]).exists())

        # Drop a synthetic .mp4 file into references/videos and test graceful fallback probing
        vid_file = self.ws / "brands" / "pulse-saas" / "references" / "videos" / "sample-ref.mp4"
        vid_file.parent.mkdir(parents=True, exist_ok=True)
        vid_file.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")

        dna = analyze_all_brand_video_references("pulse-saas", workspace_root=self.ws)
        self.assertEqual(dna["video_count"], 1)
        self.assertIn(dna["primary_recommended_style"], ("saas", "motion-explainer", "creator-explainer", "bold-impact"))

    def test_03_campaign_studio_creates_flow_only_plan_and_qa(self) -> None:
        wm.create_brand("Aura Tech", "AI Productivity SaaS", website_url="https://auratech.ai", workspace_root=self.ws)
        self._create_sample_logo("aura-tech")
        camp = wm.create_campaign("aura-tech", "Q4 Launch", "conversion", "full-campaign", workspace_root=self.ws)
        cid = camp["campaign_id"]

        bp = campaign_studio.recommend_campaign_blueprint("aura-tech", objective="conversion", workspace_root=self.ws)
        self.assertEqual(bp["recommended_style"], "saas")
        self.assertEqual(len(bp["creative_angles"]), 3)

        kit = campaign_studio.build_campaign_video_kit(
            "aura-tech",
            cid,
            "Launch Promo",
            aspect="9:16",
            duration_sec=16.0,
            mood="tech",
            workspace_root=self.ws,
        )
        self.assertTrue(Path(kit["storyboard"]["storyboard_md"]).exists())
        self.assertTrue(Path(kit["storyboard"]["storyboard_html"]).exists())
        self.assertEqual(kit["status"], "PENDING_FLOW_UI_CAPABILITY_DISCOVERY")
        self.assertFalse(kit["local_media_generation_performed"])
        self.assertFalse(kit["local_media_editing_performed"])
        self.assertEqual(kit["flow_execution_plan"]["creative_provider"], "google_flow")
        self.assertTrue(all(task["provider"] == "google_flow" for task in kit["flow_execution_plan"]["tasks"]))
        self.assertTrue(all(task["status"] == "BLOCKED_UNTIL_CAPABILITY_DISCOVERY" for task in kit["flow_execution_plan"]["tasks"]))
        self.assertTrue(Path(kit["flow_execution_plan_path"]).exists())

        batch = campaign_studio.build_creative_batch_plan("aura-tech", cid, workspace_root=self.ws)
        self.assertTrue(batch["plan"]["all_generation_and_editing_inside_flow"])
        self.assertNotIn("chatgpt_images", batch["plan"])
        self.assertTrue(all(item["provider"] == "google_flow" for item in batch["plan"]["flow_images_batch"]))
        self.assertTrue(all(item["provider"] == "google_flow" for item in batch["plan"]["videos_30s"]))

        # Verify Motion Doctrine ledger analysis catches mirrored vectors; this is planning QA only.
        bad_ledger = {
            "seams": [
                {
                    "id": "bad-seam",
                    "cut": 5.0,
                    "type": "cut",
                    "exit": {"selector": "#a", "axis": "z", "dir": -1},
                    "entry": {"selector": "#b", "axis": "z", "dir": 1},
                }
            ]
        }
        self.assertFalse(validate_motion_ledger(bad_ledger)["valid"])
        ledger_path = self.ws / "brands" / "aura-tech" / "campaigns" / cid / "strategy" / "ledger.json"
        ledger_path.write_text(json.dumps(bad_ledger), encoding="utf-8")

        qa_res = qa_engine.run_independent_qa(
            "aura-tech",
            cid,
            creator_agent="creative-director",
            reviewer_agent="quality-assurance-director",
            copy_text="Explore Aura Tech today for clear workflow proof.",
            cta_text="Start Free Trial",
            workspace_root=self.ws,
        )
        self.assertFalse(qa_res["publication_ready"])
        self.assertTrue(any("Seam Gate" in f["issue"] for f in qa_res["findings"]))

    def test_04_studio_dag_and_agency_cli_commands(self) -> None:
        wm.create_brand("Studio Co", "Finance Tech", workspace_root=self.ws)
        camp = wm.create_campaign("studio-co", "Fin Launch", "conversion", "full-campaign", workspace_root=self.ws)
        dag = te.bootstrap_campaign_dag(camp["campaign_id"], workflow="campaign-studio", workspace_root=self.ws)
        self.assertEqual(len(dag["tasks_bootstrapped"]), 8)
        self.assertIn("05-theme-and-storyboard", dag["tasks_bootstrapped"])

        rc1 = agency.main(["--workspace", str(self.ws), "analyze-theme", "--brand-id", "studio-co", "--style", "finance"])
        self.assertEqual(rc1, 0)
        rc2 = agency.main(["--workspace", str(self.ws), "campaign-blueprint", "--brand-id", "studio-co"])
        self.assertEqual(rc2, 0)
        rc3 = agency.main([
            "--workspace", str(self.ws),
            "campaign-video-kit",
            "--brand-id", "studio-co",
            "--campaign-id", camp["campaign_id"],
            "--slug", "Fin Ad",
        ])
        self.assertEqual(rc3, 0)


if __name__ == "__main__":
    unittest.main()
