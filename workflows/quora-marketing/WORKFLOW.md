# Workflow: Quora & Community Answer Marketing

## Workspace Structure
`marketing-workspace/brands/<brand_id>/quora-marketing/`:
- `discovered-questions/`
- `question-analysis/`
- `answer-drafts/`
- `approved-answers/`
- `published-answers/`

## Strict Anti-Spam & Human Approval Policy
- **No automated spam or mass posting.**
- **Reddit**: Research and drafting ONLY (`platform="reddit"`). Automated publishing to Reddit is strictly blocked in `research_ops.py`.
- **Quora**: Every draft MUST sit in `answer-drafts/` (`DRAFT_AWAITING_APPROVAL`) until the user explicitly approves it (`approve_answer_draft` -> `approved-answers/`). `publish_answer` raises `PermissionError` if no approved record exists.

## Execution Steps
1. **Discover Questions**:
   - Search Quora and Reddit via `search_web` (e.g., `site:quora.com "natural gemstones"`, `site:reddit.com "certified blue sapphire"`):
     - How do I identify natural gemstones?
     - Where can I buy certified gemstones?
     - How do I choose a gemstone?
     - What makes a gemstone genuine?
     - What is the difference between treated and untreated stones?
2. **Analyze Existing Answers & Gaps**:
   - Record existing answer patterns and missing factual nuances (`save_community_question`).
3. **Draft Helpful, Original Answers**:
   - Lead with verifiable gemological education, concrete examples (e.g., checking GIA/IGI certificate numbers, treatment disclosure), supporting resources, and a subtle, non-pushy brand mention only where genuinely helpful (`save_answer_draft`).
4. **Human Approval Gate**:
   - Present drafts to the user and create a `WAITING_FOR_APPROVAL` task via `engine.py request-approval`.
   - Only after user approval, run `approve_answer_draft` and assist/record publication (`publish_answer`).
