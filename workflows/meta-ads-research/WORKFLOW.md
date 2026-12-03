# Workflow: Meta Ads Library Research System

## Official Source
`https://www.facebook.com/ads/library/`

## Permanent Visual Research Library Layout
Stored in `marketing-workspace/brands/<brand_id>/meta-ads-library/`:
- `competitor-ads/`
- `gemstone-ads/`
- `jewellery-ads/`
- `astrology-ads/`
- `product-ads/`
- `video-ads/`
- `image-ads/`
- `promotional-ads/`
- `ad-copy/`
- `landing-pages/`
- `ad-intelligence-db.json` (central queryable index)

## Execution Steps
1. **Browser Inspection (Non-Bypass Policy)**:
   - Use Antigravity browser tools (`chrome-devtools` MCP when enabled, or `/browser` guided session) to open `https://www.facebook.com/ads/library/`.
   - Select country and search by competitor brand name or category keyword (e.g., `"natural gemstone"`, `"certified rudraksha"`, `"blue sapphire"`).
   - **Never bypass platform restrictions, login prompts, or CAPTCHAs.** If blocked, report the exact block and ask the user to authenticate or view in their browser.
2. **Extract Structured Ad Intelligence**:
   For every observed ad, record:
   - `ad_id`, `advertiser`, `source_url`, `ad_library_reference`, `date_discovered`
   - `format` (`image` / `video` / `carousel` / `collection`), `category_folder`
   - `creative_assets` (saved screenshot paths if captured), `hook`, `ad_copy`, `headline`, `cta`, `promotional_offer`, `landing_page`, `visual_analysis`, `marketing_angle`, `research_notes`.
3. **Store & Index**:
   - Save via `research_ops.save_ad_reference` (validates against `schemas/advertisement.schema.json` and updates `ad-intelligence-db.json`).
4. **Creative Retrieval (No Copying)**:
   - When creating new campaigns, the Creative Director queries `research_ops.py query-ads` to inspect winning hooks and angles, then builds **original** brand-aligned concepts.
