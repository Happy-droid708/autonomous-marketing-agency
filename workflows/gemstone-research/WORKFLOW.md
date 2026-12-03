# Workflow: Gemstone Brand Intelligence Mode

## Purpose
Specialized intelligence workflow tailored for natural, certified, astrological, and jewellery gemstone brands (e.g., India & global markets).

## Gemstone Research Categories
Cover all relevant categories for the brand:
1. Natural gemstones
2. Certified gemstones (GIA, IGI, GII, AGR, etc.)
3. Precious stones (Blue Sapphire / Neelam, Ruby / Manik, Emerald / Panna, Yellow Sapphire / Pukhraj, Diamond, Pearl, Coral)
4. Semi-precious stones (Amethyst, Garnet, Topaz, Opal, Peridot, Citrine, Turquoise)
5. Astrological gemstones (Vedic Jyotish, Ratti weight, energized/unheated claims)
6. Birthstones
7. Gemstone rings
8. Gemstone pendants
9. Rudraksha
10. Gemstone jewellery
11. Gemstone consultation
12. Gemstone authenticity & treatment disclosure

## Steps
1. **Multi-Query Google Search Intelligence (`search_web`)**:
   Execute broad discovery across commercial, product, astrological, and trust queries:
   - `Buy natural gemstones online`
   - `Best gemstone websites in India`
   - `Certified gemstones online India`
   - `Original blue sapphire online`
   - `Natural ruby gemstone`
   - `Natural emerald stone`
   - `Buy astrological gemstones`
   - `Gemstone certification`
   - `How to identify original gemstones`
   - `Natural versus treated gemstones`
2. **Deduplicate & Batch Competitor Domains**:
   - Run `research_ops.py dedupe-domains` and `batch_items(..., batch_size=4)`.
3. **Parallel Competitor Audit (11-Dimension Framework)**:
   - Audit every domain for: Domain, Positioning, Products, SEO, Keywords, Content, Trust, Pricing, Conversion, Advertising, Opportunities.
   - Save validated JSON per competitor under `brands/<brand_id>/intelligence/competitors/`.
4. **Keyword Master & Gap Analysis**:
   - Classify keywords across all 9 categories (`primary`, `secondary`, `long_tail`, `commercial`, `transactional`, `informational`, `local_seo`, `competitor`, `question_based`).
   - Save via `save_keywords` (`keywords.json` + `keywords.csv`). Set `volume_status: "unavailable_no_tool"` unless a real volume tool is connected.
5. **Meta Ads & Community Intent Enrichment**:
   - Log competitor Meta Ads references in `brands/<brand_id>/meta-ads-library/`.
   - Collect Quora/Reddit/PAA buyer questions in `brands/<brand_id>/quora-marketing/discovered-questions/`.
6. **Generate 11-Section Final Gemstone Research Report**:
   - Run `python scripts/reporting/report_generator.py gemstone-report --brand-id <brand_id>`.
