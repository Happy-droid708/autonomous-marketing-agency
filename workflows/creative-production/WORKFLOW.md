# Workflow: Creative Production & Dual-Browser Engine (ChatGPT + Google Flow)

## Principle: Research -> Strategy -> Brand Identity -> Approval -> ChatGPT Co-Creation -> Google Flow 30s Story Production -> Independent QA

## Agents Activated
- Agent 10: Creative Director
- Agent 11: Brand Identity Specialist
- Agent 12: Visual Research Specialist
- Agent 13: AI Prompt Engineer
- Agent 14: Production & Continuity Specialist
- Agent 15: Quality Assurance Director (MUST differ from creator agent)

## Non-Negotiable Quality Standards
1. **No 8-Second Static Slideshows:** Never pass off single-image Ken Burns zoom loops with synthetic sine drones as finished campaign video ads. Real high-CTR video ads MUST be **30 seconds (`15s Act 1 + 15s Act 2`)**, story-edited inside **Google Flow SceneBuilder**, with **multi-character spoken voices** and real visual progression.
2. **No Cramped Generic Post Overlays:** Static campaign posts must look like authentic agency outdoor/editorial/social campaigns—never generic stock backdrops with cramped text. Always place the brand's actual uploaded logo (`brands/<id>/logos/`) cleanly with mobile-first legibility at `4:5` (`1080×1350`) or `1:1` (`1080×1080`).
3. **Strict Anti-Copy Rule:** Extract only the visual grammar, pacing, and psychological hook from user-supplied references; never copy reference brands, actors, slogans, or layouts.

## Steps
1. **Load Isolated Brand Context**:
   - Build compressed brand slice via `workspace_manager.py agent-context --brand-id <id> --campaign-id <cid> --role creative`.
2. **Analyze Supplied References & Morph Into Audience-Native Concepts**:
   - Inspect all user-supplied files in `brands/<brand_id>/references/user-supplied/` (images, videos, audio, documents) and `brands/<brand_id>/logos/`.
   - Extract structural mechanics (frame-peel, chaos-contrast, 3D corner portal, perspective flip, mohalla tour, desk slam, mentor hook) and morph each into culturally resonant, audience-native stories.
3. **Browser Pre-Flight Check (`chrome-devtools` MCP)**:
   - Before attempting browser automation on `chatgpt.com` or `flow.google.com`, verify that `list_pages`, `select_page`, `take_snapshot`, `take_screenshot`, `navigate_page`, `click`, `fill`, `upload_file`, and `evaluate_script` are ALL enabled in `chrome_devtools`.
   - **If any core interaction/inspection tool is disabled**, STOP browser automation immediately and report the exact disabled tools to the user. Never fabricate browser completion or silently downgrade to an 8s static FFmpeg slideshow.
4. **Phase A — ChatGPT Browser (`chatgpt.com`) Post & Prompt Co-Creation**:
   - Open or select the user's authenticated `chatgpt.com` tab (`prompts/chatgpt/post-and-prompt-creation.md`).
   - Upload the brand logo + reference visuals, co-create/iterate:
     - 5+ culturally sharp high-CTR post concepts & visual generations (`4:5` / `1:1`), inspecting every generated image for logo fidelity and mobile scroll-stop contrast.
     - Refined 30-second (`15s + 15s`) two-act video scripts with natural multi-character dialogue and timing beats.
5. **Phase B — Google Flow (`flow.google.com`) 30s (`15s + 15s`) Multi-Voice Story Editing**:
   - Open or select `https://flow.google.com/` (`https://labs.google/fx/tools/flow`).
   - Build each **30-second (`15s + 15s`)** ad inside **Google Flow SceneBuilder**:
     - **Act 1 (0–15s — Hook & Conflict, Clips 1–2):** Pattern-interrupt visual hook (0–2s) + two-character spoken conflict (with explicit `[SPEAKER A]` / `[SPEAKER B]` voice specs, regional accent/tone, and ambient SFX).
     - **Act 2 (15–30s — Turn, Proof & CTA, Clips 3–4):** Extend/jump-cut in Flow SceneBuilder to the brand solution, product UI/proof moment, second character payoff reaction, and clean brand logo + CTA end beat.
   - Edit clip order, transitions, jump-cuts, and audio pacing **inside Google Flow SceneBuilder**, verify playback visually + audibly, and download finished `9:16` MP4s into `brands/<brand_id>/campaigns/<campaign_id>/generated-assets/flow-videos/`.
6. **Continuity & Independent QA Review**:
   - Agent 14 verifies character/wardrobe/voice continuity between Act 1 (0–15s) and Act 2 (15–30s), exact `1080×1920` safe zones, and logo accuracy.
   - Agent 15 independently scores all 8 criteria (`PASS` / `NEEDS_REVISION` / `FAIL`) and rejects any video <28s, single-image zoom loops, or missing multi-character voices.
7. **Final Approval Gate**:
   - Present QA-passed assets (`WAITING_FOR_APPROVAL`) before moving to `brands/<brand_id>/campaigns/<campaign_id>/final/`.
