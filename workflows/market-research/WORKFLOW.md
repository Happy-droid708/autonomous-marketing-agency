# Workflow: Market Research

## Purpose
Understand a brand's industry landscape, buyer motivations, positioning whitespace, and differentiation before creating any strategy or creative assets.

## Agents Activated
- Agent 1: Market Research Strategist
- Agent 6: Customer Intent & Community Researcher
- Agent 7: Marketing Strategist (synthesis)

## Steps
1. **Check Brand & Freshness**:
   - Run `workspace_manager.py get-brand-context --brand-id <brand>` and `check-staleness --brand-id <brand> --key market_research`.
   - Reuse existing findings if fresh unless the user requested a refresh.
2. **Parallel Discovery**:
   - Run `search_web` queries for industry trends, buyer concerns, certifications/trust factors, and category leaders.
   - Run `Customer Intent & Community Researcher` on Quora/Reddit/Google PAA language.
3. **Synthesis & Epistemic Tagging**:
   - Distinguish `VERIFIED_FACT`, `DIRECT_OBSERVATION`, `THIRD_PARTY_ESTIMATE`, and `STRATEGIC_HYPOTHESIS`.
   - Save report to `brands/<brand_id>/intelligence/markets/market-intelligence.md` and update `record_research_date`.
