"""Regression tests for mandatory 6-phase generation order, identity inheritance, AV sync, and QC."""

from __future__ import annotations

import importlib.util
import json
import struct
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
te = _load("task_engine", "task_engine/engine.py")
import agency
import campaign_studio
import character_identity as ci
import qa_engine


class CharacterIdentityPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "marketing-workspace"
        wm.init_workspace(self.ws)
        wm.create_brand("Gemtre", "Natural Gemstones & Jewelry", workspace_root=self.ws)
        camp = wm.create_campaign("gemtre", "Identity Story", "conversion", "creative-production", workspace_root=self.ws)
        self.cid = camp["campaign_id"]
        self.camp_dir = self.ws / "brands" / "gemtre" / "campaigns" / self.cid

        # Create all 6 canonical reference views for primary character Rohan + secondary character Meera
        self.rohan_views: dict[str, str] = {}
        for view in ci.REQUIRED_VISUAL_VIEWS:
            rel = f"references/rohan-{view}.png"
            self._draw_character_card(self.camp_dir / rel, hair=(30, 26, 24), skin=(198, 146, 112), shirt=(22, 34, 68))
            self.rohan_views[view] = rel

        self.meera_views: dict[str, str] = {}
        for view in ci.REQUIRED_VISUAL_VIEWS:
            rel = f"references/meera-{view}.png"
            self._draw_character_card(self.camp_dir / rel, hair=(24, 20, 20), skin=(188, 134, 102), shirt=(120, 42, 62))
            self.meera_views[view] = rel

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _draw_character_card(
        self,
        dest: Path,
        *,
        hair: tuple[int, int, int],
        skin: tuple[int, int, int],
        shirt: tuple[int, int, int],
    ) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGB", (128, 128), (16, 18, 24))
        draw = ImageDraw.Draw(img)
        draw.rectangle([24, 4, 104, 32], fill=hair)
        draw.ellipse([32, 24, 96, 74], fill=skin)
        draw.rectangle([16, 74, 112, 124], fill=shirt)
        img.save(dest, format="PNG")
        return dest

    def _rohan_spec(self) -> dict:
        return {
            "character_id": "rohan",
            "display_name": "Rohan",
            "role": "Protagonist buyer questioning gemstone authenticity",
            "personality": "Analytical, cautious, honest",
            "canonical_face_reference": self.rohan_views["front_portrait"],
            "reference_views": dict(self.rohan_views),
            "additional_identity_reference_views": [self.rohan_views["side_profile"], self.rohan_views["three_quarter_view"]],
            "facial_geometry": {"face_shape": "oval", "jawline": "defined", "brow": "medium dark"},
            "age_appearance": "32 years, early 30s",
            "skin_tone": "warm medium wheatish",
            "hair_identity": "short tapered black hair, trimmed beard",
            "body_proportions": "medium athletic build, 5ft10",
            "wardrobe_identity": {
                "outfit": "navy linen overshirt over dark charcoal tee",
                "primary_color_name": "navy",
                "forbidden_color_changes": ["red", "yellow", "white"],
            },
            "voice_characteristics": {
                "voice_identity": "rohan_in_01",
                "accent": "Urban Delhi",
                "pitch": "mid-low",
                "tone": "warm baritone",
                "speaking_rhythm": "measured conversational",
                "emotional_range": ["skeptical", "curious", "relieved", "confident"],
                "language": "Hinglish",
            },
            "character_negative_constraints": ["No mustache removal", "No sunglasses"],
        }

    def _meera_spec(self) -> dict:
        return {
            "character_id": "meera",
            "display_name": "Meera",
            "role": "Senior GIA Gemologist",
            "personality": "Calm, authoritative, warm",
            "canonical_face_reference": self.meera_views["front_portrait"],
            "reference_views": dict(self.meera_views),
            "facial_geometry": {"face_shape": "heart", "jawline": "soft", "brow": "arched dark"},
            "age_appearance": "34 years",
            "skin_tone": "warm caramel",
            "hair_identity": "shoulder-length straight dark brown hair",
            "body_proportions": "slender build, 5ft6",
            "wardrobe_identity": {
                "outfit": "burgundy tailored blazer over cream silk blouse",
                "primary_color_name": "burgundy",
                "forbidden_color_changes": ["neon", "yellow", "green"],
            },
            "voice_characteristics": {
                "voice_identity": "meera_in_02",
                "accent": "Neutral Indian English",
                "pitch": "medium",
                "tone": "crisp reassuring",
                "speaking_rhythm": "steady articulate",
                "emotional_range": ["calm", "reassuring", "authoritative"],
                "language": "Hinglish",
            },
            "character_negative_constraints": ["No heavy gold tiara", "No hair color change"],
        }

    def _build_parent_bible(self, *, approve_visual: bool = True, approve_voice: bool = True, multi: bool = False) -> dict:
        chars = [self._rohan_spec()]
        if multi:
            chars.append(self._meera_spec())
        bible = ci.create_or_lock_character_bible(
            "gemtre",
            self.cid,
            chars,
            visual_style="Karol Bagh luxury editorial dark obsidian",
            relevant_campaign_context="Gemtre certified gemstone authenticity story",
            approve_visual=approve_visual,
            approve_voice=approve_voice,
            workspace_root=self.ws,
        )
        return bible

    def _approve_storyline_and_scenes(self, *, character_ids: list[str] | None = None) -> dict:
        cids = character_ids or ["rohan"]
        ci.develop_campaign_storyline(
            "gemtre",
            self.cid,
            story_arc="From skepticism over fake paper certificates to confidence in lab-tested Gemtre authenticity",
            character_motivation="Protect family milestone investment from treated stones",
            acts={
                "beginning": "Rohan questions heat-treated sapphire at Karol Bagh desk",
                "middle": "Inspection reveals untreated origin & verifiable lab dossier",
                "ending": "Rohan leaves confident with certified Gemtre stone",
            },
            scene_sequence=[
                {
                    "scene_id": "scene-01",
                    "order": 1,
                    "act": "Beginning",
                    "character_ids": cids,
                    "summary": "Rohan asks about thermal treatment on yellow sapphire.",
                    "dialogue": [{"character_id": cids[0], "line": "Wait, how do I know this sapphire is really untreated?"}],
                    "emotion": "skeptical",
                    "location": "Karol Bagh studio desk",
                },
                {
                    "scene_id": "scene-02",
                    "order": 2,
                    "act": "Ending",
                    "character_ids": cids,
                    "summary": "Rohan examines GIA certificate under loupe.",
                    "dialogue": [{"character_id": cids[0], "line": "Every inclusion and lab number matches right here."}],
                    "emotion": "confident",
                    "location": "Karol Bagh studio desk",
                },
            ],
            emotional_progression=["skeptical", "confident"],
            continuity_requirements=["Rohan keeps navy linen overshirt across Act 1 and Act 2", "Velvet ring box stays on studio desk"],
            approve_storyline=True,
            workspace_root=self.ws,
        )
        return ci.plan_campaign_scene_graph(
            "gemtre",
            self.cid,
            [
                {
                    "scene_id": "scene-01",
                    "character_ids": cids,
                    "location": "Karol Bagh studio desk",
                    "action": "Rohan asks about thermal treatment on yellow sapphire.",
                    "dialogue": "Wait, how do I know this sapphire is really untreated?",
                    "camera_instructions": "steady medium shot, subtle 5-degree push-in",
                    "lighting": "warm tungsten key light, obsidian shadows",
                    "character_expression": "skeptical",
                    "starting_continuity_state": "Velvet box closed in hand",
                    "ending_continuity_state": "Velvet box open on studio desk",
                },
                {
                    "scene_id": "scene-02",
                    "character_ids": cids,
                    "location": "Karol Bagh studio desk",
                    "action": "Rohan examines GIA certificate under loupe.",
                    "dialogue": "Every inclusion and lab number matches right here.",
                    "camera_instructions": "gentle close-up pan 9:16 vertical",
                    "lighting": "warm tungsten key light matching scene-01",
                    "character_expression": "confident",
                    "starting_continuity_state": "Velvet box open on studio desk",
                    "ending_continuity_state": "Rohan holds certified stone beside dossier",
                },
            ],
            approve_scene_graph=True,
            workspace_root=self.ws,
        )

    def test_01_mandatory_order_phase_gates_and_immutable_bible(self) -> None:
        # Phase 1 created WITHOUT visual or voice approval -> Phase 2/3/4/storyboard MUST be blocked
        bible = self._build_parent_bible(approve_visual=False, approve_voice=False)
        self.assertTrue(bible["locked"])
        self.assertFalse(bible["phase_state"]["visual_approved"])
        self.assertFalse(bible["phase_state"]["voice_approved"])

        with self.assertRaises(ci.GenerationOrderError):
            ci.develop_campaign_storyline(
                "gemtre",
                self.cid,
                story_arc="Blocked before approval",
                character_motivation="Verify authenticity",
                acts={"beginning": "A", "middle": "B", "ending": "C"},
                scene_sequence=["scene-01"],
                emotional_progression=["skeptical"],
                continuity_requirements=["Keep navy shirt"],
                workspace_root=self.ws,
            )

        with self.assertRaises(ci.GenerationOrderError):
            campaign_studio.build_themed_storyboard("gemtre", self.cid, "Blocked Storyboard", workspace_root=self.ws)

        # Approve visual only -> still blocked without voice approval
        ci.approve_character_phase("gemtre", self.cid, visual_approved=True, voice_approved=False, workspace_root=self.ws)
        with self.assertRaises(ci.GenerationOrderError):
            ci.develop_campaign_storyline(
                "gemtre",
                self.cid,
                story_arc="Still blocked",
                character_motivation="Verify",
                acts={"beginning": "A", "middle": "B", "ending": "C"},
                scene_sequence=["scene-01"],
                emotional_progression=["skeptical"],
                continuity_requirements=["Keep navy shirt"],
                workspace_root=self.ws,
            )

        # Approve voice too -> Phase 2 unlocks
        approved = ci.approve_character_phase("gemtre", self.cid, visual_approved=True, voice_approved=True, workspace_root=self.ws)
        self.assertTrue(approved["phase_state"]["visual_approved"])
        self.assertTrue(approved["phase_state"]["voice_approved"])

        # Attempting Phase 3 before Phase 2 storyline approval MUST fail
        with self.assertRaises(ci.GenerationOrderError):
            ci.plan_campaign_scene_graph(
                "gemtre",
                self.cid,
                [{"scene_id": "scene-01", "character_ids": ["rohan"], "location": "Studio", "action": "Looks at gem", "dialogue": "Test"}],
                workspace_root=self.ws,
            )

        # Attempting unapproved mutation on locked parent Bible must raise PermissionError
        with self.assertRaises(PermissionError):
            self._build_parent_bible()

        # build_agent_context exposes Bible, phase_state, and asset registry
        ctx = wm.build_agent_context("gemtre", self.cid, "production-continuity-specialist", workspace_root=self.ws)
        self.assertIn("character_identity_bible", ctx)
        self.assertIn("phase_state", ctx["character_identity_bible"])
        self.assertIn("rohan", ctx["character_identity_bible"]["character_asset_registry"])

    def test_02_child_inheritance_and_override_prevention(self) -> None:
        bible = self._build_parent_bible()
        sg = self._approve_storyline_and_scenes()
        self.assertEqual(sg["scene_count"], 2)
        s1 = sg["scenes"][0]
        s1_rec = json.loads((self.camp_dir / "strategy" / "scenes" / "scene-01.json").read_text(encoding="utf-8"))
        self.assertEqual(s1["parent_campaign_id"], self.cid)
        self.assertEqual(s1_rec["inherited"]["visual_style"], bible["visual_style"])
        self.assertEqual(s1_rec["inherited"]["approved_wardrobe"]["rohan"]["primary_color_name"], "navy")
        self.assertEqual(s1["voice_reference"]["rohan"]["voice_identity"], "rohan_in_01")

        # Forbidden override key rejected
        with self.assertRaises(ci.IdentityInheritanceError):
            ci.register_child_scene(
                "gemtre",
                self.cid,
                {
                    "scene_id": "scene-03-bad-key",
                    "character_ids": ["rohan"],
                    "scene_action": "Rohan inspects sapphire",
                    "wardrobe_identity": {"outfit": "bright red jacket"},
                },
                workspace_root=self.ws,
            )

        # Conflicting wardrobe color in scene text rejected
        with self.assertRaises(ci.IdentityInheritanceError):
            ci.register_child_scene(
                "gemtre",
                self.cid,
                {
                    "scene_id": "scene-03-bad-text",
                    "character_ids": ["rohan"],
                    "scene_action": "Rohan enters wearing red blazer and inspects stone.",
                },
                workspace_root=self.ws,
            )

    def test_03_generation_context_qc_av_sync_and_targeted_regeneration(self) -> None:
        self._build_parent_bible()
        self._approve_storyline_and_scenes()

        drifted_frame = self._draw_character_card(
            self.camp_dir / "generated-assets" / "s1-attempt1.png",
            hair=(30, 26, 24),
            skin=(198, 146, 112),
            shirt=(225, 30, 30),
        )
        clean_frame_s1 = self._draw_character_card(
            self.camp_dir / "generated-assets" / "s1-attempt2.png",
            hair=(30, 26, 24),
            skin=(198, 146, 112),
            shirt=(23, 35, 69),
        )
        clean_frame_s2 = self._draw_character_card(
            self.camp_dir / "generated-assets" / "s2-attempt1.png",
            hair=(31, 27, 25),
            skin=(197, 145, 111),
            shirt=(22, 34, 68),
        )

        seen_prompts: list[str] = []

        def fake_flow_generator(ctx: dict, attempt: int) -> dict:
            self.assertFalse(ctx["provider_payload"]["supports_hard_identity_lock"])
            self.assertTrue(ctx["provider_payload"]["text_prompts_alone_insufficient"])
            self.assertIn("IMMUTABLE CAMPAIGN IDENTITY LOCK", ctx["provider_payload"]["identity_prompt_section"])
            self.assertIn("SCENE-SPECIFIC ACTION", ctx["provider_payload"]["scene_prompt_section"])
            seen_prompts.append(ctx["provider_payload"]["identity_prompt_section"])
            if attempt == 1:
                return {"frames": [drifted_frame], "ending_frame_path": str(drifted_frame)}
            return {
                "frames": [clean_frame_s1],
                "ending_frame_path": str(clean_frame_s1),
                "observed_metadata": {"voice_profile": {"voice_identity": "rohan_in_01", "accent": "Urban Delhi", "tone": "warm baritone"}},
            }

        res1 = ci.execute_scene_with_identity_qc(
            "gemtre",
            self.cid,
            "scene-01",
            fake_flow_generator,
            provider="google_flow",
            workspace_root=self.ws,
        )
        self.assertEqual(res1["status"], "APPROVED")
        self.assertEqual(res1["attempts"], 2)
        self.assertIn("wardrobe_inconsistencies", res1["attempt_history"][0]["failed_attributes"])
        self.assertIn("approved wardrobe_identity", seen_prompts[1])

        # Scene 2 inherits Scene 1's approved ending frame strictly as supplementary continuity
        ctx2 = ci.build_scene_generation_context("gemtre", self.cid, "scene-02", provider="google_flow", workspace_root=self.ws)
        supp = ctx2["previous_approved_scene_continuity_reference"]
        self.assertIsNotNone(supp)
        self.assertFalse(supp["replaces_canonical_master"])
        self.assertEqual(supp["scene_id"], "scene-01")
        roles = [r["role"] for r in ctx2["provider_payload"]["attached_references"]]
        self.assertIn("canonical_master", roles)
        self.assertIn("supplementary_continuity", roles)

        res2 = ci.execute_scene_with_identity_qc(
            "gemtre",
            self.cid,
            "scene-02",
            lambda ctx, attempt: {"frames": [clean_frame_s2], "ending_frame_path": str(clean_frame_s2)},
            provider="google_flow",
            workspace_root=self.ws,
        )
        self.assertEqual(res2["status"], "APPROVED")

        # Phase 5 AV Sync validation for both scenes
        av1 = ci.validate_scene_audio_video_sync(
            "gemtre",
            self.cid,
            "scene-01",
            delivered_dialogue="Wait, how do I know this sapphire is really untreated?",
            observed_voice_profile={"voice_identity": "rohan_in_01", "accent": "Urban Delhi"},
            lip_sync_offset_ms=24.0,
            observed_emotion="skeptical",
            audio_lufs=-14.0,
            workspace_root=self.ws,
        )
        self.assertTrue(av1["passed"])

        av2 = ci.validate_scene_audio_video_sync(
            "gemtre",
            self.cid,
            "scene-02",
            delivered_dialogue="Every inclusion and lab number matches right here.",
            observed_voice_profile={"voice_identity": "rohan_in_01", "accent": "Urban Delhi"},
            lip_sync_offset_ms=30.0,
            observed_emotion="confident",
            audio_lufs=-14.3,
            previous_scene_lufs=-14.0,
            workspace_root=self.ws,
        )
        self.assertTrue(av2["passed"])

        # Phase 6 full campaign audit requiring AV sync
        final_audit = ci.validate_campaign_identity_consistency("gemtre", self.cid, require_av_sync=True, workspace_root=self.ws)
        self.assertTrue(final_audit["passed"])
        self.assertEqual(final_audit["approved_scenes"], 2)
        self.assertTrue(Path(final_audit["md_path"]).exists())

    def test_04_bounded_retry_human_review_fallback_and_qa_blocker(self) -> None:
        self._build_parent_bible()
        self._approve_storyline_and_scenes()
        bad_frame = self._draw_character_card(
            self.camp_dir / "generated-assets" / "bad.png",
            hair=(230, 230, 230),
            skin=(70, 90, 220),
            shirt=(240, 220, 20),
        )

        out = ci.execute_scene_with_identity_qc(
            "gemtre",
            self.cid,
            "scene-01",
            lambda ctx, attempt: {
                "frames": [bad_frame],
                "observed_metadata": {"voice_profile": {"voice_identity": "other_voice", "accent": "Parisian"}},
            },
            max_attempts=2,
            workspace_root=self.ws,
        )
        self.assertEqual(out["status"], "HUMAN_REVIEW_REQUIRED")
        self.assertTrue(out["requires_human_review"])
        self.assertEqual(out["attempts"], 2)
        self.assertIn("voice_inconsistencies", out["final_qc"]["failed_attributes"])

        qa_res = qa_engine.run_independent_qa(
            "gemtre",
            self.cid,
            creator_agent="creative-director",
            reviewer_agent="quality-assurance-director",
            copy_text="Check your certificate with Gemtre today.",
            cta_text="Book Free Consultation",
            workspace_root=self.ws,
        )
        self.assertFalse(qa_res["publication_ready"])
        self.assertEqual(qa_res["verdict"], "FAIL")

    def test_05_multi_character_reusable_registry_and_versioning(self) -> None:
        bible = self._build_parent_bible(multi=True)
        self.assertEqual(bible["version"], 1)
        self.assertEqual(len(bible["characters"]), 2)

        # Persistent reusable brand-level registry created automatically
        brand_reg = json.loads((self.ws / "brands" / "gemtre" / "references" / "character-registry.json").read_text(encoding="utf-8"))
        self.assertIn("rohan", brand_reg["characters"])
        self.assertIn("meera", brand_reg["characters"])

        # Reuse Meera in a brand-new second campaign
        camp2 = wm.create_campaign("gemtre", "Meera Explainer", "awareness", "creative-production", workspace_root=self.ws)
        imported = ci.import_reusable_character("gemtre", camp2["campaign_id"], "meera", workspace_root=self.ws)
        self.assertEqual(imported["character_id"], "meera")
        camp2_dir = self.ws / "brands" / "gemtre" / "campaigns" / camp2["campaign_id"]
        self.assertTrue((camp2_dir / imported["reference_views"]["wardrobe_reference"]).exists())

        # Explicit character versioning increments version and requires fresh approval
        updated_rohan = self._rohan_spec()
        updated_rohan["wardrobe_identity"] = {
            "outfit": "charcoal wool blazer over black turtleneck",
            "primary_color_name": "charcoal",
            "forbidden_color_changes": ["red", "yellow"],
        }
        v2 = ci.revise_character_version(
            "gemtre",
            self.cid,
            [updated_rohan, self._meera_spec()],
            approve_visual=False,
            approve_voice=False,
            workspace_root=self.ws,
        )
        self.assertEqual(v2["version"], 2)
        self.assertTrue((self.camp_dir / "references" / "character-versions" / "bible-v1.json").exists())
        self.assertFalse(v2["phase_state"]["visual_approved"])

        with self.assertRaises(ci.GenerationOrderError):
            ci.develop_campaign_storyline(
                "gemtre",
                self.cid,
                story_arc="Blocked until v2 approved",
                character_motivation="Test",
                acts={"beginning": "A", "middle": "B", "ending": "C"},
                scene_sequence=["s1"],
                emotional_progression=["calm"],
                continuity_requirements=["Keep charcoal blazer"],
                workspace_root=self.ws,
            )

    def test_06_av_sync_failures_and_character_video_dag(self) -> None:
        self._build_parent_bible()
        self._approve_storyline_and_scenes()

        # Phase 5 cannot run before Phase 4 completes on scene-01
        with self.assertRaises(ci.GenerationOrderError):
            ci.validate_scene_audio_video_sync("gemtre", self.cid, "scene-01", workspace_root=self.ws)

        # Complete Phase 4 on scene-01 cleanly
        clean_frame = self._draw_character_card(
            self.camp_dir / "generated-assets" / "s1-ok.png",
            hair=(30, 26, 24),
            skin=(198, 146, 112),
            shirt=(22, 34, 68),
        )
        ci.execute_scene_with_identity_qc(
            "gemtre",
            self.cid,
            "scene-01",
            lambda ctx, attempt: {"frames": [clean_frame], "ending_frame_path": str(clean_frame)},
            workspace_root=self.ws,
        )

        # Deliberate AV sync mismatch: wrong dialogue, wrong voice, 140ms lip sync lag, 5 LUFS jump
        bad_av = ci.validate_scene_audio_video_sync(
            "gemtre",
            self.cid,
            "scene-01",
            delivered_dialogue="Completely unrelated generic ad line",
            observed_voice_profile={"voice_identity": "wrong_speaker"},
            lip_sync_offset_ms=140.0,
            observed_emotion="angry",
            audio_lufs=-9.0,
            previous_scene_lufs=-14.0,
            workspace_root=self.ws,
        )
        self.assertFalse(bad_av["passed"])
        self.assertFalse(bad_av["checks"]["dialogue_script_match"]["passed"])
        self.assertFalse(bad_av["checks"]["voice_consistency"]["passed"])
        self.assertFalse(bad_av["checks"]["lip_sync"]["passed"])
        self.assertFalse(bad_av["checks"]["emotional_delivery"]["passed"])
        self.assertFalse(bad_av["checks"]["audio_continuity"]["passed"])

        # Mandatory 6-phase DAG boots cleanly alongside existing 8-task standard campaign DAG
        camp_dag = wm.create_campaign("gemtre", "6-Phase Flow", "conversion", "creative-production", workspace_root=self.ws)
        dag_res = te.bootstrap_campaign_dag(camp_dag["campaign_id"], workflow="character-video", workspace_root=self.ws)
        self.assertEqual(
            dag_res["tasks_bootstrapped"],
            [
                "01-character-creation",
                "02-story-development",
                "03-scene-planning",
                "04-video-generation",
                "05-av-sync",
                "06-campaign-qc",
            ],
        )

    def test_07_cli_commands_for_mandatory_6_phase_pipeline(self) -> None:
        cfg_file = self.camp_dir / "bible-input.json"
        cfg_file.write_text(json.dumps({"visual_style": "Dark luxury editorial", "characters": [self._rohan_spec()]}), encoding="utf-8")

        story_file = self.camp_dir / "storyline-input.json"
        story_file.write_text(
            json.dumps({
                "story_arc": "Verified truth beats paper promises",
                "character_motivation": "Avoid fake gem scams",
                "acts": {"beginning": "Doubt", "middle": "Proof", "ending": "Confidence"},
                "scene_sequence": [
                    {
                        "scene_id": "cli-scene-01",
                        "order": 1,
                        "act": "Beginning",
                        "character_ids": ["rohan"],
                        "summary": "Rohan opens the ring box.",
                        "dialogue": [{"character_id": "rohan", "line": "Show me the real lab report."}],
                        "emotion": "curious",
                        "location": "Karol Bagh studio",
                    }
                ],
                "emotional_progression": ["skeptical", "confident"],
                "continuity_requirements": ["Navy linen overshirt stays locked"],
            }),
            encoding="utf-8",
        )

        graph_file = self.camp_dir / "scene-graph-input.json"
        graph_file.write_text(
            json.dumps({
                "scenes": [
                    {
                        "scene_id": "cli-scene-01",
                        "character_ids": ["rohan"],
                        "location": "Karol Bagh studio",
                        "action": "Rohan opens the ring box.",
                        "dialogue": "Show me the real lab report.",
                        "character_expression": "curious",
                    }
                ]
            }),
            encoding="utf-8",
        )

        self.assertEqual(agency.main(["--workspace", str(self.ws), "lock-character-bible", "--brand-id", "gemtre", "--campaign-id", self.cid, "--file", str(cfg_file)]), 0)
        self.assertEqual(agency.main(["--workspace", str(self.ws), "approve-character-phase", "--brand-id", "gemtre", "--campaign-id", self.cid, "--visual", "--voice"]), 0)
        self.assertEqual(agency.main(["--workspace", str(self.ws), "develop-storyline", "--brand-id", "gemtre", "--campaign-id", self.cid, "--file", str(story_file)]), 0)
        self.assertEqual(agency.main(["--workspace", str(self.ws), "plan-scene-graph", "--brand-id", "gemtre", "--campaign-id", self.cid, "--file", str(graph_file)]), 0)
        self.assertEqual(agency.main(["--workspace", str(self.ws), "build-scene-context", "--brand-id", "gemtre", "--campaign-id", self.cid, "--scene-id", "cli-scene-01"]), 0)
        self.assertEqual(agency.main(["--workspace", str(self.ws), "validate-scene-identity", "--brand-id", "gemtre", "--campaign-id", self.cid, "--scene-id", "cli-scene-01", "--frames", self.rohan_views["front_portrait"]]), 0)
        self.assertEqual(agency.main(["--workspace", str(self.ws), "validate-av-sync", "--brand-id", "gemtre", "--campaign-id", self.cid, "--scene-id", "cli-scene-01", "--dialogue", "Show me the real lab report.", "--lip-sync-offset-ms", "15", "--emotion", "curious", "--lufs", "-14.0"]), 0)
        self.assertEqual(agency.main(["--workspace", str(self.ws), "validate-campaign-identity", "--brand-id", "gemtre", "--campaign-id", self.cid, "--require-av-sync"]), 0)
        self.assertEqual(agency.main(["--workspace", str(self.ws), "character-status", "--brand-id", "gemtre", "--campaign-id", self.cid]), 0)

    def _write_tone_wav(self, dest: Path, amplitude: float = 0.25) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        sr = 16000
        n = sr  # 1 second
        import math
        with wave.open(str(dest), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            frames = bytearray()
            for i in range(n):
                val = int(max(-32767, min(32767, amplitude * 32767 * math.sin(2 * math.pi * 440 * i / sr))))
                frames.extend(struct.pack("<h", val))
            wf.writeframes(bytes(frames))
        return dest

    def test_08_multi_character_validation_real_lufs_and_preflight(self) -> None:
        self._build_parent_bible(multi=True)
        self._approve_storyline_and_scenes(character_ids=["rohan", "meera"])
        te.bootstrap_campaign_dag(self.cid, workflow="character-video", workspace_root=self.ws)

        # Multi-character scene: Rohan passes, Meera wears wrong outfit -> must fail specifically on Meera
        meera_bad = self._draw_character_card(
            self.camp_dir / "generated-assets" / "meera-bad.png",
            hair=(24, 20, 20),
            skin=(188, 134, 102),
            shirt=(240, 230, 30),
        )
        multi_fail = ci.validate_scene_identity(
            "gemtre",
            self.cid,
            "scene-01",
            [self.rohan_views["front_portrait"]],
            character_frames={"rohan": [self.rohan_views["front_portrait"]], "meera": [meera_bad]},
            workspace_root=self.ws,
        )
        self.assertFalse(multi_fail["passed"])
        self.assertIn("rohan", multi_fail["per_character_checks"])
        self.assertIn("meera", multi_fail["per_character_checks"])
        self.assertIn("wardrobe_inconsistencies", multi_fail["failed_attributes"])

        # Execute both scenes cleanly
        for sid in ("scene-01", "scene-02"):
            ci.execute_scene_with_identity_qc(
                "gemtre",
                self.cid,
                sid,
                lambda ctx, attempt, s=sid: {
                    "frames": [self.rohan_views["front_portrait"]],
                    "ending_frame_path": self.rohan_views["front_portrait"],
                },
                workspace_root=self.ws,
            )

        # Phase 5 automatic WAV LUFS measurement + previous-scene auto-lookup
        wav1 = self._write_tone_wav(self.camp_dir / "generated-assets" / "s1.wav", amplitude=0.25)
        wav2 = self._write_tone_wav(self.camp_dir / "generated-assets" / "s2.wav", amplitude=0.24)
        av1 = ci.validate_scene_audio_video_sync(
            "gemtre",
            self.cid,
            "scene-01",
            media_path=wav1,
            observed_voice_profiles={
                "rohan": {"voice_identity": "rohan_in_01", "accent": "Urban Delhi"},
                "meera": {"voice_identity": "meera_in_02", "accent": "Neutral Indian English"},
            },
            workspace_root=self.ws,
        )
        self.assertIsNotNone(av1["audio_lufs"])
        av2 = ci.validate_scene_audio_video_sync(
            "gemtre",
            self.cid,
            "scene-02",
            media_path=wav2,
            workspace_root=self.ws,
        )
        self.assertIsNotNone(av2["audio_lufs"])
        self.assertIsNotNone(av2["checks"]["audio_continuity"]["previous_scene_lufs"])
        self.assertTrue(av2["checks"]["audio_continuity"]["passed"])

        # Pipeline status & preflight diagnostics + dashboard integration
        status = ci.get_character_pipeline_status("gemtre", self.cid, workspace_root=self.ws)
        self.assertEqual(status["approved_scenes"], ["scene-01", "scene-02"])
        self.assertEqual(status["av_synced_scenes"], ["scene-01", "scene-02"])

        pre = te.preflight_campaign(self.cid, workspace_root=self.ws)
        self.assertIsNotNone(pre["character_pipeline"])
        self.assertIn("01-character-creation", pre["ready_task_ids"])
        self.assertEqual(agency.main(["--workspace", str(self.ws), "dag-status", "--campaign-id", self.cid]), 0)

        dash = _load("dashboard_server", "dashboard/server.py")
        dstate = dash.build_dashboard_state(self.ws, "gemtre")
        self.assertEqual(len(dstate["character_pipelines"]), 1)
        dag_t1 = next(t for t in dstate["tasks"] if t["task_id"] == "01-character-creation")
        self.assertTrue(dag_t1["output_exists"])

    def test_09_creative_tech_leak_blocking_and_clean_prompts(self) -> None:
        # Provider prompt payload must never contain hex color codes, JSON braces, or HASH lines
        self._build_parent_bible()
        self._approve_storyline_and_scenes()
        ctx = ci.build_scene_generation_context("gemtre", self.cid, "scene-01", provider="google_flow", workspace_root=self.ws)
        id_sec = ctx["provider_payload"]["identity_prompt_section"]
        sc_sec = ctx["provider_payload"]["scene_prompt_section"]
        self.assertNotIn("HASH ", id_sec)
        self.assertNotIn("{", id_sec)
        self.assertNotIn("#", id_sec)
        self.assertNotIn("#", sc_sec)

        # qa_engine must flag hex codes and coding/technical jargon in audience creative copy
        bad_qa = qa_engine.run_independent_qa(
            "gemtre",
            self.cid,
            creator_agent="creative-director",
            reviewer_agent="quality-assurance-director",
            copy_text="Check your stone #d4af37 with our backend JSON API algorithm.",
            cta_text="Verify Now",
            workspace_root=self.ws,
        )
        self.assertEqual(bad_qa["verdict"], "FAIL")
        self.assertTrue(any("Coding/technical/hex token" in f["issue"] for f in bad_qa["findings"]))

    def test_10_master_photorealistic_engine_directives_and_gates(self) -> None:
        self._build_parent_bible()
        self._approve_storyline_and_scenes()

        # Register child scene WITHOUT device/screen -> floating UI must be 'not_needed'
        ci.register_child_scene(
            "gemtre",
            self.cid,
            {
                "scene_id": "scene-no-screen",
                "act": "Act 1",
                "order": 3,
                "duration_sec": 7.5,
                "aspect_ratio": "9:16",
                "character_ids": ["rohan"],
                "scene_action": "Rohan opens a wooden velvet box and inspects the natural sapphire under warm lamp light.",
                "expressions": "focused",
                "location": "Living room table",
                "camera_movement": "slow push-in",
                "dialogue": "Dekho iska rang bilkul natural hai.",
                "props": ["velvet ring box"],
            },
            workspace_root=self.ws,
        )
        ctx_no_ui = ci.build_scene_generation_context("gemtre", self.cid, "scene-no-screen", provider="google_flow", workspace_root=self.ws)
        self.assertEqual(ctx_no_ui["realism_engine_directives"]["floating_ui_policy"], "not_needed")
        self.assertIn("NOT needed", ctx_no_ui["provider_payload"]["scene_prompt_section"])
        self.assertIn("no-backstage", ctx_no_ui["provider_payload"]["scene_prompt_section"].lower())
        self.assertIn("No floating phones", ctx_no_ui["provider_payload"]["negative_prompt_section"])

        # Register child scene WITH phone screen -> conditional floating UI 'required_anchored'
        ci.register_child_scene(
            "gemtre",
            self.cid,
            {
                "scene_id": "scene-with-phone",
                "act": "Act 2",
                "order": 4,
                "duration_sec": 7.5,
                "aspect_ratio": "9:16",
                "character_ids": ["rohan"],
                "scene_action": "Rohan holds his phone securely while checking the live certificate screen.",
                "expressions": "relieved",
                "location": "Living room table",
                "camera_movement": "steady medium close-up",
                "dialogue": "Ab poori tasalli hai.",
                "props": ["smartphone screen"],
            },
            workspace_root=self.ws,
        )
        ctx_with_ui = ci.build_scene_generation_context("gemtre", self.cid, "scene-with-phone", provider="google_flow", workspace_root=self.ws)
        self.assertEqual(ctx_with_ui["realism_engine_directives"]["floating_ui_policy"], "required_anchored")
        self.assertIn("spatially anchored", ctx_with_ui["provider_payload"]["scene_prompt_section"])

        # Strict no-backstage & deformed-grip QC gate
        qc_bad = ci.validate_scene_identity(
            "gemtre",
            self.cid,
            "scene-with-phone",
            [self.rohan_views["front_portrait"]],
            observed_metadata={"backstage_exposure_detected": True, "deformed_device_grip": True},
            workspace_root=self.ws,
        )
        self.assertFalse(qc_bad["passed"])
        self.assertIn("realism_and_no_backstage_violations", qc_bad["failed_attributes"])

        # QA engine rejects backstage equipment exposure terms
        bts_qa = qa_engine.run_independent_qa(
            "gemtre",
            self.cid,
            creator_agent="creative-director",
            reviewer_agent="quality-assurance-director",
            copy_text="Behind-the-scenes lighting rig and director monitor visible beside the actor.",
            cta_text="Watch Now",
            workspace_root=self.ws,
        )
        self.assertEqual(bts_qa["verdict"], "FAIL")
        self.assertTrue(any("no-backstage" in f["issue"] for f in bts_qa["findings"]))

    def test_11_multi_image_and_dual_same_character_video_batch(self) -> None:
        from campaign_studio import build_creative_batch_plan, recommend_campaign_blueprint

        self._build_parent_bible(multi=True)
        bp = recommend_campaign_blueprint("gemtre", workspace_root=self.ws)
        self.assertEqual(bp["creative_deliverables_quota"]["flow_images"]["min_count"], 3)
        self.assertEqual(bp["creative_deliverables_quota"]["flow_images"]["max_count"], 5)
        self.assertEqual(bp["creative_deliverables_quota"]["flow_images"]["default_count"], 5)
        self.assertEqual(bp["creative_deliverables_quota"]["flow_30s_videos"]["count"], 2)
        self.assertEqual(bp["creative_deliverables_quota"]["voice_music_sfx_motion_graphics_and_final_edit"]["provider"], "google_flow")
        self.assertTrue(bp["creative_deliverables_quota"]["flow_30s_videos"]["shared_character_lock"])

        # Reject Flow image batch count outside 3-5
        with self.assertRaises(ValueError):
            build_creative_batch_plan("gemtre", self.cid, chatgpt_image_count=2, workspace_root=self.ws)

        # Reject duplicate hooks across Video 1 & Video 2
        with self.assertRaises(ValueError):
            build_creative_batch_plan(
                "gemtre",
                self.cid,
                chatgpt_image_count=4,
                video_hooks=["Sahi Ratna Kaise Chune", "Sahi Ratna Kaise Chune"],
                workspace_root=self.ws,
            )

        plan = build_creative_batch_plan(
            "gemtre",
            self.cid,
            chatgpt_image_count=4,
            video_hooks=["Nakli Panna Kaise Pehchane?", "Ghar Baithe Asli Ratna Jaanch"],
            character_ids=["rohan", "meera"],
            workspace_root=self.ws,
        )
        self.assertNotIn("chatgpt_images", plan)
        self.assertEqual(len(plan["flow_images_batch"]), 4)
        self.assertTrue(all(item["provider"] == "google_flow" for item in plan["flow_images_batch"]))
        self.assertEqual(len(plan["videos_30s"]), 2)
        self.assertTrue(plan["all_generation_and_editing_inside_flow"])

        val = ci.validate_multi_video_batch_character_lock("gemtre", self.cid, workspace_root=self.ws)
        self.assertTrue(val["passed"], val)
        self.assertEqual(val["shared_character_ids"], ["meera", "rohan"])

        # Fail validation when Video 2 diverges to a different character subset or reuses hook
        bad_val = ci.validate_multi_video_batch_character_lock(
            "gemtre",
            self.cid,
            video_tracks=[
                plan["videos_30s"][0],
                {**plan["videos_30s"][1], "shared_character_ids": ["rohan"]},
            ],
            workspace_root=self.ws,
        )
        self.assertFalse(bad_val["passed"])
        self.assertTrue(any("same character" in e for e in bad_val["errors"]))


if __name__ == "__main__":
    unittest.main()
