# Command: `/quora-answer`

Discover high-intent Quora/Reddit questions and create approval-gated `.json` + `.txt` answer drafts inside `brands/<brand_id>/quora-marketing/`. Supports `/brands -> <Brand> -> /quora-answer` and `/quora-answer -> /new-brand`.

## Execution Steps
1. Prepare brand context, memory, and `quora-answer` reference gaps:
   ```powershell
   python "scripts/research-utils/reference_engine.py" prepare-workflow --workflow quora-answer [--brand-id "<id>" | --new-brand "<Name>" --industry "<Industry>"]
   ```
2. Follow [workflows/quora-marketing/WORKFLOW.md](../workflows/quora-marketing/WORKFLOW.md): save discovered questions + `-reference.txt` files via `save_community_question`, draft educational non-pushy answers via `save_answer_draft` (`DRAFT_AWAITING_APPROVAL`), and pause at the human approval gate before moving to `approved-answers/`.
