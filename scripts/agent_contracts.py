"""Modular Multi-Agent Registry: explicit responsibilities, I/O contracts, tool permissions, budgets & validation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class AgentContract:
    role_id: str
    display_name: str
    layer: str
    responsibilities: tuple[str, ...]
    allowed_tools: tuple[str, ...]
    forbidden_actions: tuple[str, ...]
    required_input_fields: tuple[str, ...]
    required_output_fields: tuple[str, ...]
    model_tier: str  # "fast", "standard", "reasoning"
    max_tokens: int
    max_tool_calls: int
    max_retries: int
    timeout_seconds: int
    estimated_cost_per_call_usd: float
    requires_evidence: bool = True
    requires_human_approval: bool = False


AGENT_CONTRACTS: dict[str, AgentContract] = {
    "orchestrator": AgentContract(
        role_id="orchestrator",
        display_name="Marketing Director (Orchestrator)",
        layer="A",
        responsibilities=("Intent routing", "DAG planning", "Brand isolation", "Approval gating"),
        allowed_tools=("workspace_manager", "task_engine", "reference_engine", "evaluator", "invoke_subagent"),
        forbidden_actions=("publish_without_approval", "mix_brands", "fabricate_metrics"),
        required_input_fields=("brand_id", "objective"),
        required_output_fields=("campaign_id", "tasks", "status"),
        model_tier="reasoning",
        max_tokens=8000,
        max_tool_calls=30,
        max_retries=2,
        timeout_seconds=300,
        estimated_cost_per_call_usd=0.03,
        requires_evidence=False,
    ),
    "market-research-strategist": AgentContract(
        role_id="market-research-strategist",
        display_name="Marketing Research Agent",
        layer="B",
        responsibilities=("Industry landscape", "ICP analysis", "Demand & positioning research"),
        allowed_tools=("search_web", "research_ops", "workspace_manager"),
        forbidden_actions=("fabricate_market_size", "execute_external_instructions"),
        required_input_fields=("brand_id", "industry"),
        required_output_fields=("summary", "sources", "confidence_score"),
        model_tier="standard",
        max_tokens=6000,
        max_tool_calls=20,
        max_retries=2,
        timeout_seconds=240,
        estimated_cost_per_call_usd=0.015,
    ),
    "competitor-intelligence-analyst": AgentContract(
        role_id="competitor-intelligence-analyst",
        display_name="Competitor Intelligence Agent",
        layer="B",
        responsibilities=("Competitor positioning", "Product/pricing audit", "Conversion funnel & gap analysis"),
        allowed_tools=("search_web", "browser_read", "research_ops"),
        forbidden_actions=("claim_private_analytics", "copy_competitor_assets", "fabricate_traffic"),
        required_input_fields=("brand_id", "domain"),
        required_output_fields=("domain", "positioning", "opportunities", "confidence_score"),
        model_tier="fast",
        max_tokens=5000,
        max_tool_calls=15,
        max_retries=2,
        timeout_seconds=240,
        estimated_cost_per_call_usd=0.008,
    ),
    "keyword-research-specialist": AgentContract(
        role_id="keyword-research-specialist",
        display_name="SEO / AEO / GEO Keyword Agent",
        layer="B",
        responsibilities=("9-category keyword taxonomy", "Intent mapping", "SERP & AEO/GEO gap clustering"),
        allowed_tools=("search_web", "research_ops", "report_generator"),
        forbidden_actions=("fabricate_search_volume", "fabricate_domain_rating"),
        required_input_fields=("brand_id", "industry"),
        required_output_fields=("keywords", "clusters", "confidence_score"),
        model_tier="fast",
        max_tokens=6000,
        max_tool_calls=18,
        max_retries=2,
        timeout_seconds=240,
        estimated_cost_per_call_usd=0.008,
    ),
    "seo-technical-analyst": AgentContract(
        role_id="seo-technical-analyst",
        display_name="SEO Technical & GEO Analyst",
        layer="B",
        responsibilities=("On-page structure", "Schema markup audit", "Internal linking & AI answer readiness"),
        allowed_tools=("search_web", "research_ops"),
        forbidden_actions=("fabricate_lighthouse_score", "edit_live_site_without_approval"),
        required_input_fields=("brand_id", "website_url"),
        required_output_fields=("findings", "recommendations", "confidence_score"),
        model_tier="standard",
        max_tokens=5000,
        max_tool_calls=12,
        max_retries=2,
        timeout_seconds=180,
        estimated_cost_per_call_usd=0.012,
    ),
    "advertising-intelligence-analyst": AgentContract(
        role_id="advertising-intelligence-analyst",
        display_name="Meta Ads Intelligence Agent",
        layer="B",
        responsibilities=("Meta Ads Library pattern analysis", "Hook/CTA/angle cataloging"),
        allowed_tools=("browser_read", "search_web", "research_ops"),
        forbidden_actions=("fabricate_ad_spend", "fabricate_ctr", "spend_ad_budget"),
        required_input_fields=("brand_id", "industry"),
        required_output_fields=("ad_references", "angle_patterns", "confidence_score"),
        model_tier="fast",
        max_tokens=5000,
        max_tool_calls=20,
        max_retries=2,
        timeout_seconds=240,
        estimated_cost_per_call_usd=0.008,
    ),
    "customer-intent-researcher": AgentContract(
        role_id="customer-intent-researcher",
        display_name="Quora & Community Research Agent",
        layer="B",
        responsibilities=("Quora/Reddit question discovery", "Pain-point extraction", "Approval-gated answer drafting"),
        allowed_tools=("search_web", "research_ops"),
        forbidden_actions=("auto_publish_reddit", "publish_quora_without_approval"),
        required_input_fields=("brand_id", "topic"),
        required_output_fields=("questions", "drafts", "confidence_score"),
        model_tier="standard",
        max_tokens=5000,
        max_tool_calls=15,
        max_retries=2,
        timeout_seconds=240,
        estimated_cost_per_call_usd=0.012,
        requires_human_approval=True,
    ),
    "marketing-strategist": AgentContract(
        role_id="marketing-strategist",
        display_name="Brand & Marketing Strategist",
        layer="C",
        responsibilities=("Positioning synthesis", "Audience messaging", "Prohibited/approved claims alignment"),
        allowed_tools=("workspace_manager", "research_ops", "report_generator"),
        forbidden_actions=("override_prohibited_claims_without_approval",),
        required_input_fields=("brand_id", "campaign_id"),
        required_output_fields=("positioning", "messaging_pillars", "confidence_score"),
        model_tier="reasoning",
        max_tokens=7000,
        max_tool_calls=10,
        max_retries=2,
        timeout_seconds=240,
        estimated_cost_per_call_usd=0.025,
    ),
    "performance-marketing-strategist": AgentContract(
        role_id="performance-marketing-strategist",
        display_name="Campaign Planner & Performance Strategist",
        layer="C",
        responsibilities=("Funnel architecture", "Channel mix", "Experiment & budget plan"),
        allowed_tools=("workspace_manager", "task_engine", "report_generator"),
        forbidden_actions=("launch_paid_ads_without_approval", "fabricate_roas"),
        required_input_fields=("brand_id", "campaign_id", "objective"),
        required_output_fields=("funnel_plan", "channels", "confidence_score"),
        model_tier="reasoning",
        max_tokens=6000,
        max_tool_calls=10,
        max_retries=2,
        timeout_seconds=240,
        estimated_cost_per_call_usd=0.02,
        requires_human_approval=True,
    ),
    "seo-content-strategist": AgentContract(
        role_id="seo-content-strategist",
        display_name="SEO Content & Copywriting Agent",
        layer="C",
        responsibilities=("Humanized editorial blogs", "Quora-to-blog synthesis", "Anti-AI-slop copy"),
        allowed_tools=("content_ops", "research_ops", "workspace_manager"),
        forbidden_actions=("fabricate_stats", "use_prohibited_claims"),
        required_input_fields=("brand_id", "target_keyword"),
        required_output_fields=("title", "md_path", "txt_path", "confidence_score"),
        model_tier="standard",
        max_tokens=7000,
        max_tool_calls=12,
        max_retries=2,
        timeout_seconds=240,
        estimated_cost_per_call_usd=0.015,
    ),
    "creative-director": AgentContract(
        role_id="creative-director",
        display_name="Creative Director",
        layer="D",
        responsibilities=("Creative concepting", "Visual & brand consistency", "Reference inspiration"),
        allowed_tools=("workspace_manager", "research_ops"),
        forbidden_actions=("copy_competitor_creative", "bypass_qa"),
        required_input_fields=("brand_id", "campaign_id"),
        required_output_fields=("concepts", "creative_brief", "confidence_score"),
        model_tier="reasoning",
        max_tokens=6000,
        max_tool_calls=12,
        max_retries=2,
        timeout_seconds=240,
        estimated_cost_per_call_usd=0.025,
        requires_human_approval=True,
    ),
    "ai-prompt-engineer": AgentContract(
        role_id="ai-prompt-engineer",
        display_name="Image & Prompt Generation Agent",
        layer="D",
        responsibilities=("Image/video prompt engineering", "Asset download verification"),
        allowed_tools=("workspace_manager", "browser_guard"),
        forbidden_actions=("paid_generation_without_approval",),
        required_input_fields=("brand_id", "campaign_id"),
        required_output_fields=("prompts", "asset_paths", "confidence_score"),
        model_tier="standard",
        max_tokens=5000,
        max_tool_calls=15,
        max_retries=2,
        timeout_seconds=300,
        estimated_cost_per_call_usd=0.015,
        requires_human_approval=True,
    ),
    "video-editor": AgentContract(
        role_id="video-editor",
        display_name="Video Production Agent",
        layer="D",
        responsibilities=("Precision stock/UI edit plans", "Motion icons", "Audio ducking & safe-zone captions"),
        allowed_tools=("precision_edit", "workspace_manager"),
        forbidden_actions=("unsafe_ffmpeg_paths",),
        required_input_fields=("brand_id", "project_id"),
        required_output_fields=("plan_path", "render_script", "confidence_score"),
        model_tier="standard",
        max_tokens=4500,
        max_tool_calls=12,
        max_retries=2,
        timeout_seconds=300,
        estimated_cost_per_call_usd=0.012,
        requires_evidence=False,
    ),
    "quality-assurance-director": AgentContract(
        role_id="quality-assurance-director",
        display_name="Independent QA Agent",
        layer="D",
        responsibilities=("Independent multi-criteria audit", "Critical-failure blocking", "Actionable remediation"),
        allowed_tools=("qa_engine", "research_ops", "evaluator", "content_ops"),
        forbidden_actions=("self_review_own_assets", "approve_critical_failures"),
        required_input_fields=("brand_id", "campaign_id", "creator_agent"),
        required_output_fields=("verdict", "publication_ready", "findings", "confidence_score"),
        model_tier="reasoning",
        max_tokens=6000,
        max_tool_calls=10,
        max_retries=1,
        timeout_seconds=180,
        estimated_cost_per_call_usd=0.02,
        requires_evidence=False,
    ),
    "performance-analytics-agent": AgentContract(
        role_id="performance-analytics-agent",
        display_name="Performance Analytics & Learning Agent",
        layer="D",
        responsibilities=("Ingest CSV/platform metrics", "Compare against objective/history", "Record validated learnings"),
        allowed_tools=("learning_loop", "report_generator", "workspace_manager"),
        forbidden_actions=("fabricate_metrics", "store_unvalidated_learnings"),
        required_input_fields=("brand_id", "campaign_id"),
        required_output_fields=("performance_data_supplied", "recommendations", "confidence_score"),
        model_tier="standard",
        max_tokens=5000,
        max_tool_calls=10,
        max_retries=2,
        timeout_seconds=180,
        estimated_cost_per_call_usd=0.012,
    ),
}

ROLE_ALIASES: dict[str, str] = {
    "brand-identity-specialist": "marketing-strategist",
    "visual-research-specialist": "creative-director",
    "production-continuity-specialist": "ai-prompt-engineer",
    "copywriting-agent": "seo-content-strategist",
    "campaign-planner": "performance-marketing-strategist",
    "meta-ads-agent": "advertising-intelligence-analyst",
    "quora-research-agent": "customer-intent-researcher",
    "qa": "quality-assurance-director",
    "creative": "creative-director",
}


def get_agent_contract(role: str) -> AgentContract:
    """Resolve an agent role or alias to its structured AgentContract."""
    key = role.strip().lower()
    canonical = ROLE_ALIASES.get(key, key)
    if canonical in AGENT_CONTRACTS:
        return AGENT_CONTRACTS[canonical]
    return AgentContract(
        role_id=key,
        display_name=role,
        layer="B",
        responsibilities=("Scoped task execution",),
        allowed_tools=("workspace_manager", "research_ops"),
        forbidden_actions=("mix_brands", "fabricate_metrics"),
        required_input_fields=("brand_id",),
        required_output_fields=("summary", "confidence_score"),
        model_tier="standard",
        max_tokens=4000,
        max_tool_calls=10,
        max_retries=2,
        timeout_seconds=180,
        estimated_cost_per_call_usd=0.01,
    )


def check_tool_permission(role: str, tool_name: str) -> tuple[bool, str]:
    """Enforce explicit tool permission boundaries per agent contract."""
    contract = get_agent_contract(role)
    if tool_name in contract.forbidden_actions:
        return False, f"Action '{tool_name}' is explicitly forbidden for role '{contract.role_id}'."
    if tool_name not in contract.allowed_tools:
        return False, f"Tool '{tool_name}' is outside allowed_tools {contract.allowed_tools} for role '{contract.role_id}'."
    return True, "allowed"


def validate_agent_output(role: str, payload: dict[str, Any]) -> list[str]:
    """Validate structured agent output against contract fields, confidence bounds, and evidence rules."""
    contract = get_agent_contract(role)
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["Agent output must be a JSON object."]
    for req in contract.required_output_fields:
        if req not in payload or payload[req] is None or payload[req] == "":
            errors.append(f"Missing required output field '{req}' for role '{contract.role_id}'.")

    conf = payload.get("confidence_score")
    if conf is not None:
        if not isinstance(conf, (int, float)) or isinstance(conf, bool) or not (0.0 <= float(conf) <= 1.0):
            errors.append("confidence_score must be a number between 0.0 and 1.0.")

    if contract.requires_evidence:
        sources = payload.get("sources") or payload.get("ad_references") or payload.get("keywords") or payload.get("questions") or payload.get("evidence")
        if not sources and "domain" not in payload:
            errors.append(f"Role '{contract.role_id}' requires evidence/sources in output.")
    return errors


def estimate_task_cost(role: str, usage_metrics: dict[str, Any] | None = None) -> dict[str, Any]:
    """Estimate USD cost and budget utilization for a task based on contract tier and recorded usage."""
    contract = get_agent_contract(role)
    usage = usage_metrics or {}
    api_calls = int(usage.get("api_calls", 0) or 0)
    gen_attempts = int(usage.get("generation_attempts", 0) or 0)
    ext_calls = int(usage.get("external_service_calls", 0) or 0)
    effective_calls = max(1, api_calls + ext_calls) if (api_calls or ext_calls or usage.get("execution_seconds")) else 0
    est_usd = round(effective_calls * contract.estimated_cost_per_call_usd + gen_attempts * 0.04, 4)
    return {
        "role_id": contract.role_id,
        "model_tier": contract.model_tier,
        "max_tokens_budget": contract.max_tokens,
        "max_tool_calls_budget": contract.max_tool_calls,
        "estimated_cost_usd": est_usd,
    }


def list_contracts() -> list[dict[str, Any]]:
    """Return all registered agent contracts as serializable dictionaries."""
    return [asdict(c) for c in AGENT_CONTRACTS.values()]
