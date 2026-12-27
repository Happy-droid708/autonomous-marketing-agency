# Autonomous AI Marketing Agency — Complete Operating Manual

A cross-harness, multi-brand, reference-aware marketing operating system built around five principles:
1. **Research before creating**
2. **Strategy before execution**
3. **Brand consistency before generation**
4. **Human approval before important actions**
5. **Measure, learn, and improve**

## GPT-Only Prompt Authority

GPT is the only author of creative and generative prompts across this skill. It authors every final image, video, Flow, voice, audio, music, SFX, storyboard and regeneration prompt. Browser tools gather evidence only; Gemini/other models may critique but never draft or rewrite prompts. Media providers execute the exact GPT-authored text. Local scripts persist, validate and route it; templates are illustrative scaffolds only and must never be submitted as final prompts. If a GPT-authored prompt is missing, stop with `GPT_PROMPT_REQUIRED`.

---

## 1. Installation & Cross-Harness Discovery

- **Skill Directory:** `C:\Users\Happy\.gemini\config\skills\autonomous-marketing-agency\`
- **Entry Point:** [SKILL.md](./SKILL.md)
- **Portable Command Definitions:** [commands/](./commands) (`brands.md`, `new-brand.md`, `campaign.md`, `blog.md`, `real-video-edit.md`, `keyword.md`, `quora-answer.md`, `auto-make-references.md`)
- **Runtime Requirements:**
  - Python 3.8+ (pure standard library; tested on Python 3.13)
  - Pillow (`PIL`) for read-only QA contact sheets and image inspection only
  - Optional `ffprobe` for read-only export metadata inspection; FFmpeg rendering is disabled
  - Optional `chrome-devtools` MCP (`new_page`, `navigate_page`, `take_snapshot`, `take_screenshot`, `click`, `evaluate_script`) for live browser sessions (Meta Ads Library, Gemini, Google Flow)

### Workspace Resolution Order (`scripts/agency_core.py`)
1. `--workspace <path>` CLI argument
2. `MARKETING_WORKSPACE_DIR` or `MARKETING_AGENCY_WORKSPACE` environment variable
3. `.marketing-agency.json` / `marketing-workspace.json` workspace configuration file
4. `./marketing-workspace` or current project folder when running outside OS system folders
5. Persisted hint (`~/.marketing-agency-workspace.json`) and `~/marketing-workspace` / `~/Desktop/marketing-workspace` fallbacks

*(Note: `workspace_manager.py list-brands` also checks `~/Desktop/marketing-workspace` automatically when `--workspace` is omitted.)*

---

## 2. Workspace & Per-Brand Folder Architecture

Every brand is strictly isolated inside `marketing-workspace/brands/<brand_id>/`—never mix assets, references, or memory across brands:

```text
marketing-workspace/
├── brands/
│   └── <brand_id>/
│       ├── brand.json                    # Core identity, colours, typography, products, research_dates
│       ├── history/                      # Versioned brand snapshots (brand-v1.json, v2...)
│       ├── identity/ logos/ typography/ colours/ products/ guidelines/ approved-assets/
│       ├── memory/
│       │   ├── brand-memory.json         # Persistent positioning, audience, learnings & workflow history
│       │   └── brand-memory.md
│       ├── references/
│       │   ├── README.md
│       │   ├── reference-manifest.json   # Unified index of media + research references
│       │   ├── images/                   # Moodboards, UI screenshots, product photos (.png/.jpg/.jpeg/.img)
│       │   ├── videos/                   # Reference Reels/Shorts & motion examples
│       │   ├── audio/                    # Voiceover tone samples, BGM tracks, sonic cues
│       │   ├── competitors/              # Competitor visual captures (.png/.jpg/.jpeg/.img)
│       │   └── intel/                    # Workflow-adaptive research (<workflow>-references.json & .md)
│       ├── intelligence/
│       │   ├── markets/                  # market-intelligence.md, search-coverage.json, gemstone report
│       │   ├── competitors/              # Validated <domain>.json competitor audits + comparison matrix
│       │   ├── keywords/                 # keywords.json + keywords.csv (9 categories)
│       │   ├── seo-reports/              # seo-30-60-90-roadmap.md
│       │   ├── meta-ads/
│       │   └── customer-research/
│       ├── campaigns/
│       │   └── <campaign_id>/
│       │       ├── campaign.json tasks.json
│       │       ├── brief/ references/ research/ strategy/ prompts/
│       │       ├── generated-assets/ quality-reports/ final/
│       ├── blogs/
│       │   ├── references/               # Newspaper articles, Quora digests, editorial benchmarks
│       │   ├── prompts/                  # Humanized Gemini blog prompts (.md + .txt)
│       │   └── generated/                # Humanized blog articles (.md + .txt)
│       ├── video-editing/
│       │   ├── raw-stock/                # Real stock clips & genuine UI screen recordings
│       │   ├── real-assets/              # Real product photos, screenshots, logos
│       │   ├── motion-graphics/          # Custom transparent PNG icons & badge overlays
│       │   ├── references/               # Video pacing, hook, transition & caption references
│       │   ├── audio/{voiceover,bgm,sfx}/
│       │   ├── captions/                 # Time-coded .srt & safe-zone .ass subtitles
│       │   ├── projects/                 # Edit guide, *-edit-plan.json, *-render.ps1
│       │   └── exports/{instagram-reels,youtube-shorts,youtube-16x9}/
│       ├── meta-ads-library/             # ad-intelligence-db.json + 10 category folders
│       └── quora-marketing/              # discovered-questions/, question-analysis/, answer-drafts/,
│                                         # approved-answers/, published-answers/ (.json + .txt)
├── templates/                            # Shared deliverable templates
└── system/
    ├── active-brand.json                 # Persistent selected brand across sessions/harnesses
    ├── circuit-breakers.json
    ├── logs/                             # workspace.jsonl, execution.jsonl, browser.jsonl
    └── dead-letters/                     # <campaign_id>.jsonl DLQ records
```

---

## 3. Interactive `/` Command Guide

When opening the skill in any harness, start with **`/brands`** or invoke any workflow directly:

| Command | Purpose | Typical Flow |
|---|---|---|
| `/brands` | List all saved brands, show active brand, inspect reference drop folders & counts | `/brands` → pick brand or `/new-brand` |
| `/new-brand` | Create a new brand, persist config & memory, set active, and run `/auto-make-references` | `/new-brand` or `/<workflow> → /new-brand` |
| `/campaign` | Run full-funnel campaign, competitor/ad intel, creative prompts, assets & QA | `/brands → <Brand> → /campaign` |
| `/blog` | Write humanized newspaper + Quora-referenced blogs saved as `.md` & `.txt` | `/brands → <Brand> → /blog` |
| `/real-video-edit` | Precision edit real stock/UI footage with motion-graphic icons, audio ducking & captions | `/brands → <Brand> → /real-video-edit` |
| `/keyword` | Build 9-category keyword taxonomy & 30/60/90-day SEO roadmap | `/brands → <Brand> → /keyword` |
| `/quora-answer` | Discover Quora/Reddit threads & draft approval-gated `.json` + `.txt` answers | `/brands → <Brand> → /quora-answer` |
| `/auto-make-references` | Detect missing/stale references & merge workflow-specific intel non-destructively | Auto-runs on `/new-brand` & every `/` command |

*(Alias: `/quora-answers` maps to `/quora-answer`.)*

---

## 4. Complete CLI Reference

> Replace `--workspace "<path>"` with your workspace path (for example `"C:/Users/Happy/Desktop/marketing-workspace"`).

### A. Brand, Memory & Active Selection (`scripts/asset-manager/workspace_manager.py`)

```powershell
# List all saved brands, active brand, reference counts, and / commands
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" list-brands

# Select active brand persistently (stored in system/active-brand.json)
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" select-brand --brand-id kismatio

# Check currently selected active brand
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" get-active-brand

# Create or update a brand (auto-versions brand.json, scaffolds all folders, sets active)
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" create-brand `
  --name "Brand Name" --industry "Industry" --website "https://example.com" `
  --value-prop "Core proposition" --colours "#0B1026" "#D4AF37" --tone "calm" "scholarly"

# Ensure all reference directories & README drop-guides exist (/auto-make-references scaffold)
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" ensure-references --brand-id kismatio
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" ensure-references --all

# Register logos, products, guidelines, approved assets, media refs, or video-editing assets
# Valid --type values:
#   logo, product, guideline, approved,
#   ref-image, ref-video, ref-audio, ref-competitor, ref-blog,
#   video-stock, video-real-asset, video-motion-gfx, video-ref,
#   video-voiceover, video-bgm, video-sfx, video-caption
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" add-asset `
  --brand-id kismatio --type ref-image --file "path/to/moodboard.jpg"

# Create a brand-isolated campaign
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" create-campaign `
  --brand-id kismatio --name "Q1 Launch" --objective full_launch --workflow full-campaign

# Inspect brand context, role-scoped compressed context, or brand history
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" get-brand-context --brand-id kismatio
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" agent-context --brand-id kismatio --campaign-id <cid> --role creative
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" brand-history --brand-id kismatio

# Update persistent brand memory & check research freshness
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" update-memory `
  --brand-id kismatio --positioning "..." --audience "..." --learning "..."
python scripts/asset-manager/workspace_manager.py --workspace "<ws>" check-staleness --brand-id kismatio --key market_research
```

### B. Workflow-Adaptive Reference Engine (`scripts/research-utils/reference_engine.py`)

```powershell
# Prepare any workflow using active brand OR create a new brand inline (/workflow -> /new-brand)
python scripts/research-utils/reference_engine.py --workspace "<ws>" prepare-workflow --workflow blog
python scripts/research-utils/reference_engine.py --workspace "<ws>" prepare-workflow `
  --workflow campaign --new-brand "Gemtre" --industry "Natural Gemstones" --website "https://gemtre.in"

# Detect missing or stale references for a brand + workflow
python scripts/research-utils/reference_engine.py --workspace "<ws>" detect-gaps --brand-id kismatio --workflow all

# Non-destructively merge deduplicated workflow reference entries (JSON array file)
python scripts/research-utils/reference_engine.py --workspace "<ws>" merge-refs `
  --brand-id kismatio --workflow blog --file "entries.json"
```

### C. Research, Ads, Quora & Reporting (`research_ops.py` & `report_generator.py`)

```powershell
# Deduplicate & batch competitor domains (max batch 4-5)
python scripts/research-utils/research_ops.py --workspace "<ws>" dedupe-domains --urls "https://a.com" "https://b.com" --batch-size 4

# Query stored Meta Ads Library intelligence
python scripts/research-utils/research_ops.py --workspace "<ws>" query-ads --brand-id kismatio

# Approve a Quora answer draft (moves from answer-drafts/ to approved-answers/ in .json + .txt)
python scripts/research-utils/research_ops.py --workspace "<ws>" approve-quora --brand-id kismatio --question-id <qid> --notes "Approved"

# Generate SEO 30/60/90 roadmap or 11-section Gemstone report
python scripts/reporting/report_generator.py --workspace "<ws>" seo-roadmap --brand-id kismatio
python scripts/reporting/report_generator.py --workspace "<ws>" gemstone-report --brand-id kismatio
```

### D. Google Flow-Native Video Production & Editing

All creative image/video/audio generation and all editing, motion graphics, captions, sound design, mix/master, scene assembly and final exports must happen inside Google Flow. The local harness only prepares GPT-authored prompts, checks Flow UI capabilities, checkpoints browser actions, inspects/measures exports, records QA and archives results.

```powershell
# Build a storyboard and Flow-only execution manifest (does not render or synthesize media locally)
python scripts/agency.py --workspace "<ws>" campaign-video-kit `
  --brand-id kismatio --campaign-id <cid> --slug "kismatio-reel-01"

# Validate the exact GPT-authored prompt before each Flow handoff
python scripts/flow_only_policy.py --capabilities-file "<flow-ui-capabilities.json>"
python scripts/gpt_prompt_gate.py check --file "<approved-prompt-record.json>" --destination google-flow-video

# Summarize evidence-backed campaign learnings
python scripts/flow_learning_loop.py --workspace "<ws>" --brand-id kismatio --campaign-id <cid>

# Record explicit user feedback with evidence; add --approved only for a user-approved reusable decision
python scripts/flow_learning_loop.py --workspace "<ws>" --brand-id kismatio --campaign-id <cid> --event-type USER_FEEDBACK --observation "The opening shot needs a clearer product reveal" --evidence-ref "qa/scene-01-review.json"
```

The campaign video kit now writes a storyboard and a pending Flow execution manifest. It does not create MotionKit renders, synthesize music/SFX or mix audio locally. Legacy local render/audio functions fail closed. See [Flow-only production policy](./workflows/creative-production/WORKFLOW.md), [Flow capability reference](./references/google-flow-capability-matrix.md), and [video editing workflow](./workflows/video-editing/WORKFLOW.md).

`precision_edit.py` remains for source inventory and read-only QA/metadata inspection. Its local graphics/caption/render paths are disabled.

### E. Task DAG, Approval Gates & Resilience (`scripts/task_engine/engine.py`)

```powershell
python scripts/task_engine/engine.py --workspace "<ws>" next-ready --campaign-id <cid> --max-concurrency 4
python scripts/task_engine/engine.py --workspace "<ws>" request-approval --campaign-id <cid> --task-id <tid> --stage "<stage>" --summary "<summary>"
python scripts/task_engine/engine.py --workspace "<ws>" resolve-approval --campaign-id <cid> --task-id <tid> --decision APPROVED --notes "..."
python scripts/task_engine/engine.py --workspace "<ws>" resume-campaign --campaign-id <cid>
python scripts/task_engine/engine.py --workspace "<ws>" list-dlq --campaign-id <cid>
python scripts/task_engine/engine.py --workspace "<ws>" replay-dlq --campaign-id <cid> --task-id <tid>
python scripts/task_engine/engine.py --workspace "<ws>" cost-report --campaign-id <cid>
```

### F. Unified OS CLI, Multi-Dimensional Evaluation & Content Engine (`scripts/agency.py`, `scripts/content_ops.py`)

```powershell
# Unified OS entrypoint for all commands (brands, workflows, health check, executive brief, dashboard)
python scripts/agency.py --workspace "<ws>" doctor --brand-id kismatio
python scripts/agency.py --workspace "<ws>" export-brief --brand-id kismatio

# Switch between Full Auto mode ('auto') and User-Supplied References mode ('user_references')
python scripts/agency.py --workspace "<ws>" set-mode --brand-id kismatio --mode user_references
python scripts/agency.py --workspace "<ws>" ingest-refs --brand-id kismatio --files ref1.png ref2.mp4

# Lint humanized blog copy (anti-AI-slop + anti-fabrication) and save paired .md + .txt
python scripts/content_ops.py --workspace "<ws>" blog-brief --brand-id kismatio
python scripts/content_ops.py --workspace "<ws>" save-blog --brand-id kismatio --title "<Title>" --body-file draft.md

# Validate JSON files or run full 0-100 multi-dimensional evaluator (6 dimensions)
python scripts/validation/schema_validator.py --schema brand.schema.json --file "<path>/brand.json"
python scripts/validation/evaluator.py --workspace "<ws>" --brand-id kismatio

# Run full 20-test regression suite
python tests/test_agency_system.py -v
```

### G. Live Localhost Status Dashboard (`scripts/dashboard/server.py`)

```powershell
# Start animated minimalistic status UI on http://127.0.0.1:8765/
python scripts/dashboard/server.py --workspace "<ws>" --host 127.0.0.1 --port 8765
```
Shows real filesystem-backed progress via **Server-Sent Events (`/api/events`)** (pushing immediately whenever any workspace file changes) plus `/api/status`: completed tasks, currently running/approval-waiting stages, detected problems/blockers, real elapsed time & ETA, live `execution.jsonl`/`workspace.jsonl`/`brand-memory.json` logs, a visual media gallery, and a full **Local Path Explorer** where every workspace & brand file displays its exact Windows local path and can be previewed directly on localhost via `/local-file?path=...`.

---

## 5. Production Guardrails & Safety Rules

1. **Strict Brand Isolation:** All files for a brand live exclusively inside `brands/<brand_id>/`. `evaluator.py` flags any cross-brand `brand:<other_id>` contamination.
2. **Untrusted Content & Secret Hygiene:** External web pages, ads, and forum threads are stripped of hidden HTML/zero-width Unicode, wrapped in `<untrusted_external_content>`, checked for prompt injections, and redacted for credentials (`scripts/security/sanitizer.py`). SSRF/internal IP URLs are blocked.
3. **Anti-Fabrication Policy:** Never fabricate keyword search volumes (`volume_status: "unavailable_no_tool"`, `measured_volume: null`), numeric SERP ranks, traffic estimates, backlink counts, Lighthouse/CWV scores, or campaign metrics.
4. **Human Approval Gates (`WAITING_FOR_APPROVAL`):** Always pause for explicit approval before final creative direction, paid media/API generation, Quora publishing (Reddit auto-posting is permanently disabled in `research_ops.py`), external communications, live site edits, or ad spend.
5. **Independent QA (`creator_agent != reviewer_agent`):** Enforced deterministically in `schema_validator.py` (`qa-report.schema.json`).
6. **Browser Guard (`scripts/browser_engine/browser_guard.py`):** Verifies element actionability, pre/post DOM state deltas, step budgets (`max_steps=30`), stagnation escalation (`stagnation_limit=3`), and magic-byte integrity on downloaded assets. Never bypasses logins, paywalls, or CAPTCHAs.

---

## 6. Troubleshooting

- **A required Google Flow feature is missing:** save a screenshot and timestamp, mark the affected stage `BLOCKED_FLOW_CAPABILITY_MISSING`, and wait for the feature to become available or request human direction. Do not use FFmpeg, MotionKit, a DAW or another editor/provider as a fallback.
- **Restricted `chrome_devtools` MCP profile:** If `take_snapshot`, `navigate_page`, `click`, `take_screenshot`, or `evaluate_script` are disabled in your harness, enable those tools in your `chrome_devtools` MCP config or use `search_web` + manual browser review.
- **Circuit breaker tripped (`OPEN`):** Inspect `system/circuit-breakers.json`, `system/logs/execution.jsonl`, and `system/dead-letters/<campaign_id>.jsonl`, then replay via `engine.py replay-dlq`.


## 12. Harness-Neutral Runtime Hardening (Local-Only)

New portable runtime primitives live in `scripts/runtime/`:
- `harness_bridge.py --json`: conservative environment/binary discovery; MCP, browser authentication and API access still require live harness probes.
- `checkpoint_store.py`: atomic campaign checkpoint save/load and resume-plan inspection.
- `evidence_registry.py`: append-only, campaign-scoped research provenance and verification audit.

The runtime does not host anything and does not replace the harness's native agent, browser, or MCP execution. Integration contract: [agents/runtime-execution-contract.md](./agents/runtime-execution-contract.md). Details and limitations: [references/local-runtime-hardening.md](./references/local-runtime-hardening.md).

Offline regression tests:
```powershell
python -m unittest tests.test_runtime_hardening -v
```

## Parent/Child Prompt Intelligence & Multimodal Production

The campaign production architecture is documented in [Campaign Prompt Architect](./prompts/chatgpt/campaign-prompt-architect.md), [Gemini Creative Red-Team](./prompts/gemini/campaign-creative-red-team.md), [Image Identity Reference Engine](./prompts/image-generation/identity-reference-engine.md), [Voice Identity & Dialogue](./prompts/audio/voice-identity-and-dialogue.md), [Google Flow Scene Executor](./prompts/google-flow/scene-execution-contract.md), and [Scene Media Review](./prompts/quality/scene-media-review.md).

The local `scripts/prompt_pipeline.py` creates a source-aware fact ledger, tracks assumptions/unknowns/approval gates, injects opening and ending continuity plus parent-version snapshots into compiled scene prompts, and runs structural contract checks. Product attributes not supported by approved references or brand records are explicitly treated as unknown; generated placeholder descriptions are not product facts.

Use `schemas/multimodal-production-manifest.schema.json` to track reference images, voice assets, scene renders, provider runs and review states. `GENERATED_UNREVIEWED` must not be promoted to `APPROVED` without inspecting the actual asset. The workflow remains local-first and does not require hosting or new infrastructure.


Schemas: [Campaign Prompt Contract](./schemas/campaign-prompt-contract.schema.json), [Multimodal Production Manifest](./schemas/multimodal-production-manifest.schema.json), and the existing [Prompt Pipeline Schema](./schemas/prompt-pipeline.schema.json).


## Creative Production Excellence Standard

The shared production bar is defined in prompts/chatgpt/creative-production-excellence-standard.md. It governs story craft, character performance, realistic skin microtexture, tactile cloth/fabric, layered environments, product accuracy, physical motion, professional motion graphics, sound, edit/finish and evidence-led QA. Review actual rendered media, not prompt wording or thumbnails.

## GPT-only prompt execution gate

Provider-ready prompts must be stored as exact GPT-authored records and pass scripts/gpt_prompt_gate.py before handoff. The gate verifies authoring_source=GPT, APPROVED status, destination, exact-text SHA-256 integrity and provider character limits. It never truncates or rewrites prompts. If a provider limit is exceeded, GPT must author a new version. Run:

    python scripts/gpt_prompt_gate.py check --file path/to/gpt-prompt-record.json --destination google-flow-image-to-video --provider-limit-chars 5000
    python -m unittest discover -s tests -p "test_gpt_prompt_gate.py" -v

Legacy deterministic compiled prompts are scaffolding/drafts only; they are not eligible for provider submission until replaced with an approved GPT-authored prompt record.

## Professional Video & Audio Production Standard
All generated and real-asset campaigns must pass a full post-production stage. Read the [Professional Video Post-Production Contract](prompts/video/professional-video-post-production.md) and [Professional Audio Post-Production Contract](prompts/audio/professional-audio-post-production.md), both enforced by the creative-production and video-editing workflows. Flow clips are raw scene assets, not final masters. Required finishing includes art-directed motion graphics, editorial assembly, colour correction, separate dialogue/ambience/foley/SFX/music layers, professional mix/master, measured loudness/true peak, full export playback review and independent QA. Missing required audio or unverified exports block release.


## Google Flow-Only Creative Production Policy (Highest Priority)
All campaign media generation and editing—images, character/product references, video, voice, dialogue, music, ambience, SFX, motion graphics, captions, colour treatment, compositing, scene assembly, audio mix/master and final export—must happen inside the authenticated Google Flow project. Use Flow Agent when it is visibly available; otherwise use Flow's native image/video editing and Scenebuilder. Verify feature availability in the current UI every campaign. If any required feature is missing, block the stage; never use external media generators, FFmpeg, MotionKit/HyperFrames, local audio synthesis, a DAW or another editor. Local scripts are limited to planning, GPT prompt hashing/validation, checkpointing, evidence, read-only inspection/measurement, QA, learning and archival. See [Flow capability matrix](./references/google-flow-capability-matrix.md) and [Flow-only policy module](./scripts/flow_only_policy.py).


