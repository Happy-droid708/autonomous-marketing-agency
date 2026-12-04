# ChatGPT Browser (`chatgpt.com`) Post & Prompt Co-Creation Workflow

Use an authenticated `chatgpt.com` browser session to rapidly ideate, morph, generate, and self-critique **high-CTR static campaign posts** and **30s (`15s + 15s`) Google Flow video scripts** from user-supplied references and brand logos.

## Step 1 — Reference Morphing & Angle Ideation Prompt (Paste in ChatGPT)
```text
You are a senior Creative Director building high-CTR Indian social & performance ads for {brand_name} ({website_url}).
Brand Palette: {primary_colours} | Tone: {tone_of_voice}
Product Truths (NEVER invent unverified claims): {verified_product_truths}

I am uploading:
1. Our official brand logo ({logo_filename}) — preserve it 100% accurately without altering shapes or spelling.
2. Competitor/creative reference images & video breakdowns — DO NOT copy any reference brand, person, or tagline. Extract ONLY the visual advertising mechanic (e.g., billboard frame-peel, stark chaos-vs-clean contrast, structural object-as-pillar, 3D corner portal, late-night desk slam, warm neighborhood storytelling).

Task:
Morph each reference mechanic into 5 scroll-stopping Indian audience concepts for {brand_name}. For each concept give:
- 3-word visual hook (what stops the thumb in 0.5s)
- Spoken Hinglish/English headline (max 7 words, mobile-readable)
- Subheadline + exact CTA
- Exact layout & safe-zone map (4:5 portrait `1080x1350` or 1:1 `1080x1080`) with zero cramped text.
```

## Step 2 — High-CTR Static Post Image Generation Prompt (Inside ChatGPT Image Gen)
```text
Generate a 4:5 (portrait) agency-grade Meta feed ad visual for {brand_name} using the uploaded {logo_filename} logo.
Concept: {morphed_concept_description}.
Visual Hierarchy:
- Focal visual occupies the middle 55% with dramatic editorial lighting and zero clutter.
- Integrate the exact uploaded {logo_filename} cleanly in a high-contrast dark zone without warping any letter.
- Render ONLY short, razor-sharp headline text ("{headline_max_6_words}") and clean CTA ("{cta_text}") with generous padding—no long paragraphs, no cluttered badges, no watermarks.
Critique Check: Would an urban Indian viewer aged 23–40 immediately understand the contrast and benefit within 1.5 seconds on a phone screen?
```

## Step 3 — 30s (`15s + 15s`) Multi-Character Flow Script Refinement Prompt (Inside ChatGPT)
```text
Convert the best morphed video concept into a 30-second (15s Act 1 + 15s Act 2) 9:16 Google Flow SceneBuilder script with 2–3 distinct Indian speaking characters.
Rules:
- Act 1 (0–15s, Clips 1–2): Everyday Indian conflict + dialogue in natural conversational Hinglish/English (14–18 words max per 7.5s clip so voices never rush).
- Act 2 (15–30s, Clips 3–4): Visual product reveal + proof + warm character reaction + CTA.
- Specify each speaker's voice profile (age, region/accent, emotion), camera motion, continuity lock, and ambient sound effects so each clip can be pasted directly into Google Flow.
```
