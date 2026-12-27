# Google Flow Prompts: Image-to-Video & Browser Execution Checklist

## Image-to-Video Motion Prompt Template
```text
Animate the uploaded reference image of {product_name} with subtle, physically plausible motion:
- Camera: Slow 10-degree orbital push-in over {duration_sec} seconds.
- Lighting: Gentle caustic light sweep across the gemstone facets; soft shimmer on metal setting.
- Background: Keep {background_style} steady and clean so brand headline/logo safe zones remain undisturbed.
- Continuity: Lock product/character geometry, skin/fabric microtexture, lighting direction, and color exactly to the input frame.
- Realism & No-Backstage: Physically accurate grip/contact shadows; zero floating objects, zero plastic smoothing, zero backstage crew/rigs/monitors/equipment reflections.
- Avoid: Morphing facets, melting metal edges, flicker, artificial digital glitches, hex/coding text, or random visual artifacts.
```

## Mandatory Browser Execution Checklist (Gemini & Google Flow)
1. **Inspect State**: Verify active tab URL and authenticated user session (`list_pages` + `take_snapshot`). Never bypass auth or limits.
2. **Upload Verification**: Upload product/reference image -> wait for thumbnail/preview confirmation in DOM before proceeding.
3. **Prompt Verification**: Fill prompt field -> read back field value to verify zero truncation.
4. **Generation Wait**: Click Generate -> verify generation-in-progress state -> wait cleanly until final output renders (handle timeouts by refreshing snapshot, never assuming completion).
5. **Visual Inspection**: Capture screenshot / inspect rendered output for defects before downloading.
6. **Save & Log**: Store asset in `campaigns/<campaign_id>/generated-assets/`, update `usage_metrics` (`browser_operations`, `generation_attempts`, `failed_generations`), and hand off to Quality Assurance Director (different agent).
