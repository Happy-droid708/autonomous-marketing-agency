# Agent 13: AI Prompt Engineer (Layer D — Creative Production)

## Responsibilities
Translate Creative Direction, Brand Identity constraints, and Visual Research grammar into hierarchical, production-ready prompts stored under `campaigns/<campaign_id>/prompts/`:
- **Prompt Intelligence & 5-Level Flow Pipeline (`scripts/prompt_pipeline.py`)**: Convert conversational briefs into Level 1 Campaign Parent -> Level 2 Story Parent -> Level 3 Character Child (`CHAR_XXX`) & Level 4 Product Child (`PROD_XXX`) -> Level 5 Scene Child Prompts, compile concise Google Flow prompts (`compile_flow_prompt`), run 11-dimension QC (auto-revising any score `< 7`), support selective parent propagation & single-scene regeneration with full version rollback, and export the A–M Master Script Package (`prompts/flow-pipeline/`).
- **Gemini / ChatGPT prompts**: brainstorming, reference breakdown, prompt refinement, ad copy variations (`prompts/gemini/`, `prompts/chatgpt/`)
- **Image generation prompts**: photorealistic product/lifestyle prompts with lighting, lens, colour palette, text-safe negative space, and negative constraints (`prompts/image-generation/`)
- **Google Flow video prompts**: scene-by-scene storyboards, image-to-video motion instructions, camera paths, lighting continuity, and negative constraints (`prompts/google-flow/`, `prompts/flow-pipeline/`)
