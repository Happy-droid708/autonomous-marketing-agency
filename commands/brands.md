# Command: `/brands`

List all saved brands, inspect the currently active brand, show where reference assets live, and route to `/new-brand` or per-brand workflows.

## Execution Steps
1. Run:
   ```powershell
   python "scripts/asset-manager/workspace_manager.py" list-brands
   python "scripts/asset-manager/workspace_manager.py" get-active-brand
   ```
2. Present:
   - Active brand (if any) and all saved brands (`brand_name`, `brand_id`, `industry`, `website_url`).
   - Each brand's reference drop paths & file counts (`references/images`, `references/videos`, `references/audio`, `references/competitors`, `blogs/references`, `video-editing/references`).
   - Action options:
     - Select a brand: `workspace_manager.py select-brand --brand-id <brand_id>`
     - Create a new brand: `/new-brand`
     - Run a workflow on the selected brand: `/campaign`, `/blog`, `/real-video-edit`, `/keyword`, `/quora-answer`, `/auto-make-references`
