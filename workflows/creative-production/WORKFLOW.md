# Workflow: Creative Production & Gemini / Google Flow Browser Engine

## Principle: Research -> Strategy -> Brand Identity -> Approval -> Production -> Independent QA

## Agents Activated
- Agent 10: Creative Director
- Agent 11: Brand Identity Specialist
- Agent 12: Visual Research Specialist
- Agent 13: AI Prompt Engineer
- Agent 14: Production & Continuity Specialist
- Agent 15: Quality Assurance Director (MUST differ from creator agent)

## Steps
1. **Load Isolated Brand Context**:
   - Build compressed brand slice via `workspace_manager.py agent-context --brand-id <id> --campaign-id <cid> --role creative`.
2. **Analyze Supplied References & Ad Intelligence**:
   - Visual Research Specialist inspects user-supplied files in `brands/<brand_id>/references/images/`, `brands/<brand_id>/references/videos/`, `brands/<brand_id>/references/audio/`, and competitor visual references in `brands/<brand_id>/references/competitors/` (`.png`, `.jpg`, `.jpeg`, `.img`) — also surfaced via `agent-context` — to extract composition, lighting, camera angles/movement, pacing, voice/music mood, animation, transitions, VFX, and visual hierarchy.
   - Creative Director queries `research_ops.py query-ads` for category creative angles.
3. **Creative Concept & Approval Gate #1**:
   - Present creative concept, messaging angle, storyboard, and target aspect ratios to the user (`WAITING_FOR_APPROVAL`). Proceed only after approval.
4. **Prompt Engineering (Gemini & Google Flow)**:
   - Generate Gemini brainstorming/refinement prompts (`prompts/gemini/`), image prompts (`prompts/image-generation/`), and scene-by-scene Google Flow video prompts (`prompts/google-flow/`).
5. **Verified Browser Production Execution (Gemini + Google Flow)**:
   - Prefer `chrome-devtools` MCP (when enabled) or user-guided `/browser` session. Confirm before any paid API usage.
   - **Mandatory Browser Guard Loop** ([scripts/browser_engine/browser_guard.py](../../scripts/browser_engine/browser_guard.py)):
     1. **URL & Auth Guard**: Validate URL via `BrowserSessionTracker.validate_navigation` (blocks non-HTTP/internal SSRF URLs); inspect `list_pages` + `take_snapshot` to reuse authenticated session. Never bypass login, CAPTCHA, or usage limits.
     2. **Actionability Check**: Verify target element is attached, visible, stable, enabled, and not obscured (`check_actionability`) before clicking/filling.
     3. **State-Delta Verification**: Never assume a click or upload succeeded. Compare pre/post snapshot signatures via `verify_action_effect` (upload thumbnail confirmed, prompt text read back, generation started).
     4. **Stagnation & Budget Protection**: Log every step in `BrowserSessionTracker.record_step` (`max_steps=30`, `stagnation_limit=3`). Repeated failed actions trigger `escalate_refresh_or_human_intervention` instead of infinite loops.
     5. **Download & Asset Verification**: Wait for actual generation completion, capture screenshot evidence, save into `brands/<brand_id>/campaigns/<campaign_id>/generated-assets/`, and verify file integrity + magic bytes via `verify_downloaded_asset`.
6. **Continuity & Independent QA Review**:
   - Agent 14 checks product/character/logo continuity and aspect ratios.
   - Agent 15 independently scores all 8 criteria (`PASS` / `NEEDS_REVISION` / `FAIL`) and saves `quality-reports/<report_id>.json`.
   - On `NEEDS_REVISION` or `FAIL`, support `"Regenerate selected scene"` without redoing approved scenes.
7. **Final Approval Gate #2**:
   - Present QA-passed assets to the user (`WAITING_FOR_APPROVAL`) before moving to `brands/<brand_id>/campaigns/<campaign_id>/final/`.
