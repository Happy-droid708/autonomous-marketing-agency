from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from flow_only_policy import (
    DEFAULT_VIDEO_CAMPAIGN_CAPABILITIES,
    FlowOnlyViolation,
    assert_flow_only_operation,
    build_flow_execution_plan,
    validate_flow_capabilities,
    verify_flow_result,
)
from flow_learning_loop import record_learning_event, summarize_brand_learning, summarize_learning


class FlowOnlyPolicyTests(unittest.TestCase):
    def test_creative_operations_must_route_to_flow(self):
        self.assertEqual(assert_flow_only_operation("generate_video", destination="google_flow")["destination"], "google_flow")
        self.assertEqual(assert_flow_only_operation("render_final", destination="google-flow-video-export")["destination"], "google_flow")
        for destination in ("ffmpeg", "local", "runway", "after_effects", None):
            with self.assertRaises(FlowOnlyViolation):
                assert_flow_only_operation("render_final", destination=destination)
        with self.assertRaises(FlowOnlyViolation):
            assert_flow_only_operation("mix_audio", destination="google_flow", tool="ffmpeg")

    def test_local_qa_and_planning_are_allowed(self):
        self.assertEqual(assert_flow_only_operation("qa_review")["destination"], "local_harness")
        self.assertEqual(assert_flow_only_operation("plan")["destination"], "local_harness")

    def test_capability_report_fails_closed(self):
        with self.assertRaises(FlowOnlyViolation):
            validate_flow_capabilities({"provider": "google_flow", "capabilities": {}})
        report = {"provider": "google_flow", "observed_at": "2026-12-28T00:00:00Z", "evidence_ref": "screens/flow.png",
                  "capabilities": {"flow_agent": True, **{k: True for k in DEFAULT_VIDEO_CAMPAIGN_CAPABILITIES}}}
        self.assertEqual(validate_flow_capabilities(report)["mode"], "flow_agent")
        report["capabilities"]["audio_mix_master"] = False
        self.assertEqual(validate_flow_capabilities(report)["status"], "BLOCKED_FLOW_CAPABILITY_MISSING")

    def test_execution_plan_blocks_missing_flow_features(self):
        report = {"provider": "google_flow", "observed_at": "2026-12-28T00:00:00Z", "evidence_ref": "screens/flow.png",
                  "capabilities": {"video_generation": True}}
        plan = build_flow_execution_plan("camp-1", ["hero-video", "voiceover"], report)
        self.assertEqual(plan["status"], "BLOCKED")
        self.assertTrue(all(t["status"] == "BLOCKED" for t in plan["tasks"]))
        self.assertEqual(plan["creative_edit_location"], "google_flow")

    def test_result_requires_flow_ui_evidence(self):
        self.assertFalse(verify_flow_result({"flow_asset_id": "a"} )["verified"])
        ok = verify_flow_result({"flow_asset_id": "a", "history_version": "v2", "evidence_ref": "screens/result.png", "observed_at": "now"})
        self.assertTrue(ok["verified"])

    def test_learning_loop_requires_evidence_and_does_not_auto_promote(self):
        with tempfile.TemporaryDirectory() as tmp:
            record_learning_event("test-brand", "camp-1", event_type="QA_DEFECT", observation="voice drift",
                                  evidence_refs=["qa/scene-2.json"], workspace_root=tmp)
            record_learning_event("test-brand", "camp-1", event_type="QA_WIN", observation="stable closeup",
                                  evidence_refs=["qa/scene-3.json"], user_approved=True, workspace_root=tmp)
            summary = summarize_learning("test-brand", "camp-1", workspace_root=tmp)["summary"]
            self.assertEqual(summary["event_count"], 2)
            self.assertEqual(summary["approved_learning_count"], 1)
            self.assertEqual(summary["recurring_defects"][0]["pattern"], "voice drift")
            self.assertFalse(summary["auto_prompt_rewrite"])
            self.assertFalse(summary["auto_memory_promotion"])


    def test_brand_learning_rolls_up_multiple_campaigns_without_auto_promoting(self):
        with tempfile.TemporaryDirectory() as tmp:
            record_learning_event("test-brand", "camp-1", event_type="QA_DEFECT", observation="caption too close to edge",
                                  evidence_refs=["qa/c1.json"], workspace_root=tmp)
            record_learning_event("test-brand", "camp-2", event_type="QA_DEFECT", observation="caption too close to edge",
                                  evidence_refs=["qa/c2.json"], workspace_root=tmp)
            record_learning_event("test-brand", "camp-2", event_type="QA_WIN", observation="natural voice performance",
                                  evidence_refs=["qa/c2-win.json"], user_approved=True, workspace_root=tmp)
            summary = summarize_brand_learning("test-brand", workspace_root=tmp)["summary"]
            self.assertEqual(summary["campaign_count_with_learning"], 2)
            self.assertEqual(summary["recurring_defects"][0]["count"], 2)
            self.assertEqual(summary["approved_learning_count"], 1)
            self.assertTrue(summary["performance_comparisons_require_matching_objective_audience_offer_format_and_time_window"])
            self.assertFalse(summary["auto_memory_promotion"])



if __name__ == "__main__":
    unittest.main()
