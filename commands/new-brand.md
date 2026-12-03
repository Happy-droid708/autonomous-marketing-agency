# Command: `/new-brand`

Create an isolated brand workspace, persist brand configuration & memory, select it as active, and automatically run `/auto-make-references`. Can be invoked standalone or from inside any workflow (`/<workflow> -> /new-brand`).

## Execution Steps
1. Capture Brand Name (and Industry, Website URL, Value Proposition, Colours, Tone if provided; otherwise research via `search_web` after creating the brand).
2. Initialize brand workspace, memory, and reference folders:
   ```powershell
   python "scripts/asset-manager/workspace_manager.py" create-brand --name "<Brand Name>" --industry "<Industry>" --website "<URL>"
   ```
3. If invoked from a specific workflow (e.g., `/blog -> /new-brand`), immediately run:
   ```powershell
   python "scripts/research-utils/reference_engine.py" prepare-workflow --workflow "<workflow>" --brand-id "<brand-id>"
   ```
4. Execute `/auto-make-references` for any missing/stale references, then continue the workflow or display the brand's `/` command menu.
