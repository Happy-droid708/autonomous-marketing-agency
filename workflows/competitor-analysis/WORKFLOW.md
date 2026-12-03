# Workflow: Competitor Analysis

## Purpose
Discover unique competitor domains via multi-query search and analyze them in bounded parallel batches.

## Agents Activated
- Agent 2: Competitor Intelligence Analyst
- Agent 3: SEO & Technical Intelligence Analyst

## Steps
1. **Multi-Query Organic Discovery**:
   - Execute multiple `search_web` queries covering commercial, informational, and category terms (never stop at a single query or top 3 results).
2. **Domain Normalization & Batching**:
   - Run `research_ops.py dedupe-domains --urls ... --batch-size 4` to strip duplicates and own brand domain.
3. **Bounded Parallel Analysis**:
   - Dispatch batches (max 4-5 concurrent subagents via `run_workflow` or `invoke_subagent`).
   - Extract: positioning, product categories, visible SEO, observed ranking keywords, content/blogs, certifications/trust, pricing presentation, conversion/CTAs, Meta Ads references, weaknesses/gaps.
4. **Validation & Isolated Storage**:
   - Persist each competitor JSON via `save_competitor` (validates against `schemas/competitor.schema.json` and isolates under `brands/<brand_id>/intelligence/competitors/`).
