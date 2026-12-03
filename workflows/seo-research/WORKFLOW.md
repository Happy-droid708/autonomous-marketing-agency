# Workflow: SEO & Keyword Gap Research

## Agents Activated
- Agent 3: SEO & Technical Intelligence Analyst
- Agent 4: Keyword Research Specialist
- Agent 8: SEO Content Strategist

## Steps
1. **Technical & Architecture Inspection** (Target brand + top competitors):
   - Inspect observable HTML/site structure (title tags, meta descriptions, H1-H3 hierarchy, internal links, schema markup, canonical/sitemap/robots cues, mobile layout cues).
   - **Strict Epistemic Guard**: Do not report Lighthouse scores, Core Web Vitals numbers, or backlink counts unless an actual measurement source (e.g., DevTools trace / Search Console / SEO API output) was run.
2. **9-Category Keyword Discovery & Clustering**:
   - Gather `primary`, `secondary`, `long_tail`, `commercial`, `transactional`, `informational`, `local_seo`, `competitor`, and `question_based` keywords from SERPs, PAA, autocomplete, and competitor pages.
   - Distinguish `observed_rank_position` (verified SERP observation) from `opportunity_tier` (estimate/hypothesis).
   - Persist via `save_keywords` (`keywords.json` + `keywords.csv`).
3. **Gap Analysis & Page Mapping**:
   - Map each cluster to `homepage`, `category`, `product`, `buying_guide`, `blog`, `faq`, `comparison`, `local_landing`, or `consultation`.
4. **30/60/90-Day Roadmap Generation**:
   - Run `python scripts/reporting/report_generator.py seo-roadmap --brand-id <brand_id>`.
