"""Antigravity run_workflow script for bounded-parallel marketing intelligence & strategy."""

# Intended to be executed via Antigravity's `run_workflow` tool with ScriptPath.
# Expected `Args`:
# {
#   "brand_id": "my-gemstone-brand",
#   "campaign_id": "my-gemstone-brand-launch",
#   "brand_summary": "Natural certified astrological & jewellery gemstones in India",
#   "competitor_domains": ["example1.com", "example2.com"],
#   "batch_size": 4,
#   "workspace_root": "C:/Users/Happy/marketing-workspace"
# }

brand_id = args["brand_id"]
campaign_id = args["campaign_id"]
brand_summary = args.get("brand_summary", brand_id)
domains = args.get("competitor_domains", [])
batch_size = max(1, min(int(args.get("batch_size", 4)), 5))
workspace_root = args.get("workspace_root", "")

batches = [domains[i : i + batch_size] for i in range(0, len(domains), batch_size)]

phase("Intelligence: Bounded Parallel Competitor & Market Research")
log(f"Brand={brand_id}, Campaign={campaign_id}, Domains={len(domains)}, Batches={len(batches)}")

competitor_schema = {
    "type": "object",
    "required": ["domain", "positioning", "trust_signals", "gaps"],
    "properties": {
        "domain": {"type": "string"},
        "positioning": {"type": "string"},
        "trust_signals": {"type": "array", "items": {"type": "string"}},
        "gaps": {"type": "array", "items": {"type": "string"}},
    },
}

competitor_batches = await pipeline(
    batches,
    lambda batch: parallel(
        batch,
        lambda dom: agent(
            prompt=(
                f"Competitor Intelligence Analyst for isolated brand '{brand_id}' ({brand_summary}).\n"
                f"Analyze ONLY competitor domain '{dom}'. Inspect positioning, product categories, "
                f"visible SEO structure, trust certifications, pricing presentation, conversion CTAs, "
                f"and opportunity gaps. Never fabricate traffic, backlinks, or Lighthouse/CWV scores. "
                f"Include only directly observed facts and clearly labeled hypotheses."
            ),
            schema=competitor_schema,
            role=f"Competitor Audit: {dom}",
            type_name="research",
            model="flash",
        ),
    ),
)

flat_competitors = [item for grp in competitor_batches for item in grp]

parallel_intel = await parallel(
    [
        "keyword_clusters",
        "customer_intent",
        "meta_ads_angles",
    ],
    lambda track: agent(
        prompt=(
            f"Run intelligence track '{track}' for isolated brand '{brand_id}' ({brand_summary}). "
            f"Workspace: {workspace_root}. Distinguish verified observations from hypotheses and never "
            f"fabricate keyword volumes, rankings, or ad performance metrics."
        ),
        schema={"type": "string"},
        role=f"Intel Track: {track}",
        type_name="research",
        model="flash",
    ),
)

phase("Strategy: Synthesis & Differentiation")
strategy_summary = await agent(
    prompt=(
        f"Marketing Strategist for brand '{brand_id}' (campaign '{campaign_id}').\n"
        f"Synthesize competitor findings: {flat_competitors}\n"
        f"And parallel intelligence tracks: {parallel_intel}\n"
        f"Produce positioning, target personas, messaging framework, SEO priorities, and "
        f"creative testing angles. Label any unmeasured expectations as STRATEGIC_HYPOTHESIS."
    ),
    schema={"type": "string"},
    role="Marketing Strategy Synthesis",
    type_name="research",
    model="inherit",
)

log("Workflow orchestration complete. Proceed to human approval gate before creative production.")
{"competitors_analyzed": len(flat_competitors), "strategy_summary": strategy_summary}
