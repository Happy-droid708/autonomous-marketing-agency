import json, tempfile, unittest
from pathlib import Path
from scripts.runtime.checkpoint_store import save_checkpoint, load_checkpoint, resume_plan
from scripts.runtime.evidence_registry import add_evidence, audit_evidence
from scripts.runtime.harness_bridge import detect
from scripts.runtime.prompt_registry import register_gpt_prompt, verify_gpt_prompt, manifest_path
from scripts.security.sanitizer import validate_resolved_host

class RuntimeHardeningTests(unittest.TestCase):
 def setUp(self): self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
 def tearDown(self): self.tmp.cleanup()
 def test_checkpoint_round_trip_and_revision(self):
  a=save_checkpoint(self.root,"camp-1",stage="research",completed_tasks=["a"],pending_tasks=["b"])
  b=save_checkpoint(self.root,"camp-1",stage="strategy",completed_tasks=["a","b"],pending_tasks=[])
  self.assertEqual(b["revision"],2); self.assertEqual(load_checkpoint(self.root,"camp-1")["stage"],"strategy")
  self.assertFalse(resume_plan(self.root,"camp-1")["pending_tasks"])
 def test_checkpoint_rejects_overlap(self):
  with self.assertRaises(ValueError): save_checkpoint(self.root,"camp-1",stage="x",completed_tasks=["a"],pending_tasks=["a"])
 def test_checkpoint_approval_state(self):
  save_checkpoint(self.root,"camp-1",stage="publish",completed_tasks=[],pending_tasks=["publish"],status="waiting_for_approval")
  self.assertTrue(resume_plan(self.root,"camp-1")["requires_approval"])
 def test_evidence_audit_flags_unverified(self):
  add_evidence(self.root,"gemtre","launch-1",claim="Organic traffic increased",evidence_type="THIRD_PARTY_ESTIMATE",source_url="https://example.com/report")
  p=self.root/"brands/gemtre/campaigns/launch-1/research/evidence.jsonl"
  self.assertEqual(audit_evidence(p)["unverified_claims"],1)
 def test_evidence_audit_groups_punctuation_variants_as_corroborated(self):
  add_evidence(self.root,"gemtre","launch-2",claim="Market size is $10B.",evidence_type="VERIFIED_FACT",source_url="https://a.example.com/1",verification_status="corroborated",independent_source_group="org-a")
  add_evidence(self.root,"gemtre","launch-2",claim="Market size is $10B!",evidence_type="VERIFIED_FACT",source_url="https://b.example.com/2",verification_status="corroborated",independent_source_group="org-b")
  p=self.root/"brands/gemtre/campaigns/launch-2/research/evidence.jsonl"
  res=audit_evidence(p)
  self.assertEqual(len(res["claims"]),1)
  self.assertEqual(res["claims"][0]["status"],"corroborated")
 def test_evidence_rejects_non_http(self):
  with self.assertRaises(ValueError): add_evidence(self.root,"gemtre","launch-1",claim="x",evidence_type="VERIFIED_FACT",source_url="file:///etc/passwd")
 def test_dns_resolution_blocks_private_address(self):
  fake=lambda host,port,**kw:[(2,1,6,"",("127.0.0.1",0))]
  self.assertFalse(validate_resolved_host("example.test",resolver=fake)[0])
 def test_harness_discovery_is_conservative(self):
  d=detect(); self.assertIn("capability_status",d); self.assertEqual(d["capability_status"]["mcp"],"must_be_probed_by_harness")
 def test_gpt_prompt_registry_requires_gpt_and_detects_tampering(self):
  missing=verify_gpt_prompt(self.root,"rawalphax","camp-1",prompt_id="scene-01",destination="google-flow")
  self.assertFalse(missing["valid"]); self.assertEqual(missing["error"],"GPT_PROMPT_REQUIRED")
  reg=register_gpt_prompt(self.root,"rawalphax","camp-1",prompt_id="scene-01",destination="google-flow",prompt_text="Exact GPT prompt text.")
  self.assertEqual(reg["authoring_source"],"GPT"); self.assertEqual(reg["version"],1)
  ok=verify_gpt_prompt(self.root,"rawalphax","camp-1",prompt_id="scene-01",destination="google-flow")
  self.assertTrue(ok["valid"]); self.assertEqual(ok["prompt_text"],"Exact GPT prompt text.")
  mp=manifest_path(self.root,"rawalphax","camp-1")
  data=json.loads(mp.read_text(encoding="utf-8"))
  data["prompts"][0]["prompt_text"]="Silently rewritten text"
  mp.write_text(json.dumps(data),encoding="utf-8")
  tampered=verify_gpt_prompt(self.root,"rawalphax","camp-1",prompt_id="scene-01",destination="google-flow")
  self.assertFalse(tampered["valid"]); self.assertEqual(tampered["error"],"PROMPT_HASH_MISMATCH")
if __name__=="__main__": unittest.main()
