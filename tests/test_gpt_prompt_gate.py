"""Regression tests for the GPT-only provider prompt gate."""
from __future__ import annotations
import hashlib, json, tempfile, unittest, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gpt_prompt_gate import PromptGateError, append_prompt_record, assert_gpt_prompt_ready, load_prompt_record, sha256_text, validate_prompt_record

def make_record(**overrides):
    text = "Photoreal Indian street at dusk.\nNatural skin pores; tactile cotton weave.\n"
    base = {"prompt_id":"scene-01-flow","version":1,"authoring_source":"GPT","destination":"google-flow-image-to-video","prompt_text":text,"content_sha256":sha256_text(text),"status":"APPROVED","parent_versions":["campaign-v1","story-v1"],"reference_asset_ids":["char-01-front"]}
    base.update(overrides)
    return base

class GPTPromptGateTests(unittest.TestCase):
    def test_approved_prompt_returns_exact_text(self):
        item=make_record()
        self.assertEqual(assert_gpt_prompt_ready(item,destination=item["destination"]),item["prompt_text"])
    def test_rejects_non_gpt_author(self):
        with self.assertRaisesRegex(PromptGateError,"GPT_PROMPT_REQUIRED"): assert_gpt_prompt_ready(make_record(authoring_source="Gemini"))
    def test_rejects_non_approved_status(self):
        for status in ("DRAFT","REJECTED","SUBMITTED","SUPERSEDED"):
            with self.subTest(status=status), self.assertRaisesRegex(PromptGateError,"NOT_APPROVED"): assert_gpt_prompt_ready(make_record(status=status))
    def test_detects_tampered_hash(self):
        with self.assertRaisesRegex(PromptGateError,"PROMPT_HASH_MISMATCH"): validate_prompt_record(make_record(prompt_text="silently changed"))
    def test_preserves_unicode_and_newlines_exactly(self):
        exact="  नमस्ते — cotton weave\r\nsecond line  "
        item=make_record(prompt_text=exact,content_sha256=hashlib.sha256(exact.encode("utf-8")).hexdigest())
        self.assertEqual(assert_gpt_prompt_ready(item),exact)
    def test_limit_requires_new_gpt_version_not_truncation(self):
        with self.assertRaisesRegex(PromptGateError,"GPT_PROMPT_REAUTHOR_REQUIRED"): assert_gpt_prompt_ready(make_record(),provider_limit_chars=10)
    def test_rejects_wrong_destination(self):
        with self.assertRaisesRegex(PromptGateError,"DESTINATION_MISMATCH"): assert_gpt_prompt_ready(make_record(),destination="image-model")
    def test_rejects_non_flow_provider_destination(self):
        with self.assertRaisesRegex(PromptGateError,"FLOW_ONLY_VIOLATION"): validate_prompt_record(make_record(destination="image-model"))
    def test_manifest_append_and_duplicate_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"prompts.json"; append_prompt_record(path,make_record())
            self.assertEqual(load_prompt_record(path,"scene-01-flow",1)["prompt_text"],make_record()["prompt_text"])
            with self.assertRaisesRegex(PromptGateError,"PROMPT_VERSION_EXISTS"): append_prompt_record(path,make_record())
    def test_missing_prompt_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"empty.json"; path.write_text(json.dumps({"prompts":[]}),encoding="utf-8")
            with self.assertRaisesRegex(PromptGateError,"GPT_PROMPT_REQUIRED"): load_prompt_record(path,"missing",1)

if __name__=="__main__": unittest.main()
