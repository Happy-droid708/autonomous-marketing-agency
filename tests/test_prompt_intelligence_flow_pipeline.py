"""Tests for Prompt Intelligence Layer, 5-Level Hierarchy, Lock System, Flow Compiler, QC, Versioning, CLI & Dashboard UI."""

from __future__ import annotations

import importlib.util
import contextlib
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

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
dash = _load("dashboard_server", "dashboard/server.py")
import agency
import prompt_pipeline as pp
from agency_core import detect_backstage_or_realism_leaks, detect_creative_tech_leaks
from validation.schema_validator import validate_file


class PromptIntelligenceFlowPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "marketing-workspace"
        wm.init_workspace(self.ws)
        wm.create_brand(
            "Kismatio",
            "AI Vedic Astrology",
            website_url="https://kismatio.com",
            workspace_root=self.ws,
        )
        # Seed a real local product reference image
        ref_dir = self.ws / "brands" / "kismatio" / "references" / "images"
        ref_dir.mkdir(parents=True, exist_ok=True)
        (ref_dir / "product-app-card.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_brief_interpretation_infers_defaults_and_runs_15_steps(self) -> None:
        # Conversational partial brief should infer missing fields cleanly instead of failing
        res = pp.run_autonomous_script_pipeline(
            "kismatio",
            "Launch a warm 30s Instagram Reel showing instant Vedic clarity. CTA: Check Your Timing Free",
            campaign_id="kismatio-flow-launch",
            workspace_root=self.ws,
        )
        self.assertEqual(res["brand_id"], "kismatio")
        self.assertEqual(res["campaign_id"], "kismatio-flow-launch")
        self.assertEqual(len(res["workflow_steps"]), 15)
        self.assertTrue(all(s["status"] == "COMPLETED" for s in res["workflow_steps"]))
        self.assertTrue(len(res["brief"]["inferred_defaults"]) >= 1)

        # Validate persisted JSON against prompt-pipeline.schema.json
        pipe_json = Path(res["exports"]["pipeline_json"])
        self.assertTrue(pipe_json.exists())
        errs = validate_file("prompt-pipeline.schema.json", pipe_json)
        self.assertEqual(errs, [], f"Schema validation errors: {errs}")

        # Verify all 18 Campaign Parent fields + Story Parent + Character & Product Child Prompts + Locks
        cp = res["campaign_parent"]
        for req_field in (
            "campaign_objective",
            "creative_direction",
            "target_audience_psychology",
            "brand_identity_constraints",
            "product_visual_constraints",
            "character_identity_constraints",
            "storytelling_approach",
            "narrative_structure",
            "video_format",
            "scene_structure",
            "voice_and_dialogue_guidelines",
            "camera_direction",
            "lighting",
            "environment",
            "editing_rhythm",
            "cta",
            "negative_constraints",
            "continuity_requirements",
        ):
            self.assertTrue(cp.get(req_field), f"Missing Campaign Parent field: {req_field}")

        self.assertIn("CHAR_001", res["locks"]["characters"])
        self.assertIn("PROD_001", res["locks"]["products"])
        self.assertIn("STYLE_001", res["locks"]["styles"])
        self.assertIn("ENV_001", res["locks"]["environments"])

        # Verify A-M Master Script Package export
        master_md = Path(res["exports"]["master_md"]).read_text(encoding="utf-8")
        master_txt = Path(res["exports"]["master_txt"]).read_text(encoding="utf-8")
        self.assertTrue(master_txt.strip())
        for heading in (
            "## A. Campaign Master Prompt",
            "## B. Story Master Prompt",
            "## C. Character Bible",
            "## D. Product Bible",
            "## E. Visual Style Bible",
            "## F. Complete Storyline",
            "## G. Scene-by-Scene Script",
            "## H. Compiler Drafts — GPT Authoring Required Before Provider Submission",
            "## I. Voice and Dialogue Script",
            "## J. Continuity Checklist",
            "## K. Negative Prompt Library",
            "## L. Campaign CTA",
            "## M. Prompt Dependency Map",
        ):
            self.assertIn(heading, master_md)

    def test_02_flow_compiler_injects_locks_separates_dialogue_and_resolves_contradictions(self) -> None:
        res = pp.run_autonomous_script_pipeline(
            "kismatio",
            {"product_service": "Prashna Horary Card", "duration_sec": 30, "cta": "Ask Now"},
            campaign_id="kismatio-compiler-test",
            workspace_root=self.ws,
        )
        scene = dict(res["scenes"][1])
        # Inject contradictory camera & lighting + hex/tech tokens to verify compiler guard & sanitizer
        scene["camera_movement"] = "Locked static tripod while doing rapid whip pan"
        scene["lighting"] = "Bright midday sun and pitch dark midnight"
        scene["character_actions"] = "Holds #d4af37 card using JSON API pipeline"

        compiled = pp.compile_flow_prompt(scene, res["locks"], res["campaign_parent"], max_chars=1550)
        ptxt = compiled["prompt_text"]
        self.assertLessEqual(len(ptxt), 1550)
        self.assertIn("[VISUAL & ACTION | Duration:", ptxt)
        self.assertIn("[DIALOGUE & VOICE]", ptxt)
        self.assertIn("[SOUND & AMBIENCE]", ptxt)
        self.assertIn("lead-protagonist", ptxt.lower())
        self.assertIn("prashna horary card", ptxt.lower())
        self.assertTrue(compiled["contradictions_resolved"])
        self.assertEqual(detect_creative_tech_leaks(ptxt), [])
        self.assertEqual(detect_backstage_or_realism_leaks(ptxt), [])
        self.assertIn("cannot mathematically guarantee", compiled["reference_preservation_note"])

    def test_03_qc_11_dimensions_and_targeted_auto_revision(self) -> None:
        res = pp.run_autonomous_script_pipeline(
            "kismatio",
            "30s Reel for Prashna Horary",
            campaign_id="kismatio-qc-test",
            workspace_root=self.ws,
        )
        qc = res["quality_control"]
        self.assertTrue(qc["passed"])
        self.assertEqual(set(qc["dimensions"].keys()), set(pp.QC_DIMENSIONS))
        self.assertTrue(all(v >= 7 for v in qc["dimensions"].values()))

        # Break ONLY scene-02 continuity & lighting and verify targeted revision fixes ONLY scene-02
        _, _, cdir, pline = pp._load_pipeline("kismatio", "kismatio-qc-test", workspace_root=self.ws)
        s1_ver_before = pline["scenes"][0]["version"]
        s2_ver_before = pline["scenes"][1]["version"]
        pline["scenes"][1]["previous_scene_continuity"] = ""
        pline["scenes"][1]["lighting"] = ""
        pline["scenes"][1]["camera_movement"] = ""
        new_qc = pp.evaluate_prompt_pipeline_qc(pline, auto_revise=True)
        self.assertTrue(new_qc["passed"])
        self.assertEqual(pline["scenes"][0]["version"], s1_ver_before)
        self.assertGreater(pline["scenes"][1]["version"], s2_ver_before)
        self.assertTrue(any(r["scene_id"] == "scene-02" for r in new_qc["auto_revisions"]))

    def test_04_selective_parent_propagation_single_scene_regen_and_rollback(self) -> None:
        res = pp.run_autonomous_script_pipeline(
            "kismatio",
            {"product_service": "Kundli Clarity", "duration_sec": 30, "cta": "Try Free"},
            campaign_id="kismatio-version-test",
            workspace_root=self.ws,
        )
        initial_versions = {s["scene_id"]: s["version"] for s in res["scenes"]}

        # Update ONLY CTA on Campaign Parent -> propagate should touch ONLY the CTA scene (scene-04), preserving scene-01..03!
        upd = pp.update_parent_prompt(
            "kismatio",
            "kismatio-version-test",
            {"cta": "Claim Free Kundli Now"},
            workspace_root=self.ws,
        )
        self.assertTrue(upd["updated"])
        self.assertEqual(upd["version"], 2)

        prop = pp.propagate_parent_changes("kismatio", "kismatio-version-test", workspace_root=self.ws)
        self.assertTrue(prop["propagated"])
        self.assertEqual(prop["affected_scenes"], ["scene-04"])
        self.assertEqual(sorted(prop["preserved_scenes"]), ["scene-01", "scene-02", "scene-03"])

        after_prop = pp.get_prompt_pipeline("kismatio", "kismatio-version-test", workspace_root=self.ws)
        for sid in ("scene-01", "scene-02", "scene-03"):
            sc = next(s for s in after_prop["scenes"] if s["scene_id"] == sid)
            self.assertEqual(sc["version"], initial_versions[sid])
        sc4 = next(s for s in after_prop["scenes"] if s["scene_id"] == "scene-04")
        self.assertGreater(sc4["version"], initial_versions["scene-04"])
        self.assertIn("Claim Free Kundli Now", sc4["compiled_flow_prompt"]["prompt_text"])

        # Regenerate ONLY scene-02
        regen = pp.regenerate_single_scene(
            "kismatio",
            "kismatio-version-test",
            "scene-02",
            directive="Character leans closer to wooden desk holding phone calmly",
            workspace_root=self.ws,
        )
        self.assertEqual(regen["regenerated_scene_id"], "scene-02")
        self.assertEqual(sorted(regen["unaffected_scene_ids"]), ["scene-01", "scene-03", "scene-04"])

        # Rollback Campaign Parent back to v1
        rb = pp.rollback_prompt_version("kismatio", "kismatio-version-test", "campaign_parent", 1, workspace_root=self.ws)
        self.assertTrue(rb["rolled_back"])
        rolled = pp.get_prompt_pipeline("kismatio", "kismatio-version-test", workspace_root=self.ws)
        self.assertEqual(rolled["campaign_parent"]["cta"], "Try Free")
        self.assertEqual(rolled["campaign_parent"]["version"], 3)

    def test_05_prompt_provenance_and_structural_contract_validation(self) -> None:
        res = pp.run_autonomous_script_pipeline(
            "kismatio",
            {"product_service": "Prashna Horary Card", "duration_sec": 30, "cta": "Ask Now"},
            campaign_id="kismatio-provenance-contract",
            workspace_root=self.ws,
        )
        brief = res["brief"]
        self.assertTrue(brief.get("fact_ledger"))
        sources = {item["field"]: item["source_type"] for item in brief["fact_ledger"]}
        self.assertEqual(sources["product_service"], "user_supplied")
        self.assertIn("assumptions", brief)
        self.assertIn("unknowns", brief)
        self.assertIn("approval_gates", brief)
        self.assertTrue(res["contract_validation"]["passed"])
        contract_errors = validate_file("campaign-prompt-contract.schema.json", Path(res["exports"]["pipeline_json"]))
        self.assertEqual(contract_errors, [], f"Campaign contract schema errors: {contract_errors}")
        self.assertEqual(res["contract_validation"]["scene_count"], len(res["scenes"]))
        cli_out = io.StringIO()
        with contextlib.redirect_stdout(cli_out):
            cli_code = agency.main([
                "--workspace", str(self.ws),
                "validate-prompt-contract",
                "--brand-id", "kismatio",
                "--campaign-id", "kismatio-provenance-contract",
            ])
        self.assertEqual(cli_code, 0)
        self.assertTrue(json.loads(cli_out.getvalue())["passed"])
        for scene in res["scenes"]:
            compiled = scene["compiled_flow_prompt"]
            self.assertIn("parent_versions", compiled)
            self.assertIn("opening_continuity", compiled)
            self.assertIn("ending_continuity", compiled)
            self.assertIn("Purpose:", compiled["prompt_text"])

        broken = json.loads(json.dumps(res))
        broken["scenes"][0]["duration_sec"] += 4
        broken["scenes"][0]["lock_refs"]["character_locks"] = ["CHAR_MISSING"]
        audit = pp.validate_prompt_contract(broken)
        self.assertFalse(audit["passed"])
        self.assertTrue(any(i["check"] == "runtime_reconciliation" for i in audit["issues"]))
        self.assertTrue(any(i["check"] == "character_lock_reference" for i in audit["issues"]))

    def test_06_cli_and_dashboard_prompt_studio_integration(self) -> None:
        # CLI end-to-end
        rc = agency.main([
            "--workspace", str(self.ws),
            "prompt-architect",
            "--brand-id", "kismatio",
            "--campaign-id", "kismatio-cli-flow",
            "--brief", "30s Reel showcasing accurate Vedic chart timing. CTA: Start Now",
        ])
        self.assertEqual(rc, 0)
        rc_qc = agency.main([
            "--workspace", str(self.ws),
            "qc-prompts",
            "--brand-id", "kismatio",
            "--campaign-id", "kismatio-cli-flow",
        ])
        self.assertEqual(rc_qc, 0)

        # Brand isolation check: another brand cannot access kismatio-cli-flow
        wm.create_brand("Gemtre", "Gemstones", workspace_root=self.ws)
        with self.assertRaises(FileNotFoundError):
            pp.get_prompt_pipeline("gemtre", "kismatio-cli-flow", workspace_root=self.ws)

        # Dashboard live server API & UI check
        server = ThreadingHTTPServer(("127.0.0.1", 0), dash.make_handler(self.ws))
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            html = opener.open(f"http://127.0.0.1:{port}/", timeout=5).read().decode("utf-8")
            self.assertIn("Prompt Architect &amp; Flow Studio", html)
            self.assertIn("/api/prompts/generate", html)
            self.assertIn("/api/prompts/parent/propagate", html)
            self.assertIn("/api/prompts/scene/regenerate", html)

            status = json.loads(opener.open(f"http://127.0.0.1:{port}/api/status?brand=kismatio", timeout=5).read().decode("utf-8"))
            self.assertEqual(len(status["prompt_pipelines"]), 1)

            scene_export = json.loads(
                opener.open(
                    f"http://127.0.0.1:{port}/api/prompts/export-scene?brand=kismatio&campaign=kismatio-cli-flow&scene=scene-01",
                    timeout=5,
                ).read().decode("utf-8")
            )
            self.assertEqual(scene_export["scene_id"], "scene-01")

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/prompts/scene/regenerate",
                data=json.dumps({"brand_id": "kismatio", "campaign_id": "kismatio-cli-flow", "scene_id": "scene-01", "directive": "Soft smile"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            regen_resp = json.loads(opener.open(req, timeout=5).read().decode("utf-8"))
            self.assertEqual(regen_resp["regenerated_scene_id"], "scene-01")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
