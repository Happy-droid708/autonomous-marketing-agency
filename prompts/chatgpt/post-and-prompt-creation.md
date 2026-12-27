# ChatGPT Browser (`chatgpt.com`) Post & Prompt Co-Creation Workflow

Use an authenticated `chatgpt.com` browser session to ideate, morph, generate, and download **3 to 5 distinct high-CTR static campaign images** AND **2 distinct 30s (`15s + 15s`) Google Flow scripts (with unique Hindi/Hinglish hooks sharing the same locked character)** from user-supplied references and brand logos.

## Multi-Image & Dual-Script Batch Rule
- **Static Image Batch (`3 to 5` images in ChatGPT):** Produce `3 to 5` distinct visual creatives (`4:5`, `1:1`, `9:16`) across distinct Hindi/Hinglish hooks—never stop at a single image when generating a full campaign pack.
- **2 x 30s Flow Video Scripts (Shared Character, Distinct Hooks):** Co-create **Video 1 (30s)** and **Video 2 (30s)** sharing the EXACT SAME locked character identity, wardrobe, and voice, while giving each video its **own dedicated scroll-stop hook**.

## Non-Negotiable Indian DNA & Clean Language Rules
1. **Always Ground in Indian DNA:** Characters, homes/offices, clothing cues, cultural tensions (late-night career worry, lost item panic before heading out, family Kundli matching stress, per-minute billing frustration), and conversational warmth must feel authentically Indian—never generic Western stock.
2. **Accurate Hindi & Hinglish Hooks:** Write hooks in crisp, natural Indian Hinglish or accurate Hindi (Devanagari/Romanized spelled cleanly, e.g., `"Ab Minute Meter Band!"`, `"हर सवाल का सही मार्गदर्शन"`, `"Bina Intezaar, Sahi Samay Jaano"`). Keep on-screen image/video copy concise (`<= 6` words per beat) so lettering renders cleanly without typos.
3. **ZERO Coding, Hex, or Technical Words on Screen:** NEVER include hex codes (`#0b1026`, `#d4af37`), JSON braces, `AI` / `API` / `UI` / `backend` / `algorithm` / `pipeline` / `ephemeris` / `TOFU-MOFU-BOFU` labels inside generated image/video text prompts or on-screen text. Describe colors purely in words (e.g., `"deep midnight indigo"`, `"warm celestial gold"`, `"cream ivory"`).

## Step 1 — Reference Morphing & Angle Ideation Prompt (Paste in ChatGPT)
```text
You are a senior Indian Creative Director building high-CTR Meta & Instagram ads for {brand_name} ({website_url}).
Visual Mood: {palette_in_plain_color_words_never_hex} | Tone: {tone_of_voice}
Product Truths (NEVER invent unverified claims): {verified_product_truths}

I am uploading:
1. Our official brand logo ({logo_filename}) — preserve it 100% accurately without altering shapes or spelling.
2. Competitor/creative reference images & video breakdowns — DO NOT copy any reference brand, person, or tagline. Extract ONLY the visual advertising mechanic (e.g., split-screen chaos vs calm, frame-peel reveal, everyday desk stress, warm family relief).

Rules:
- Every concept must carry authentic Indian DNA (urban Indian characters, relatable everyday situations, warm conversational tone).
- Write scroll-stopping hooks in natural Hindi & Hinglish with clean spelling accuracy.
- NEVER put coding words, technical jargon, UI terms, or hex codes in image text or spoken lines.

Task:
Morph each reference mechanic into 5 scroll-stopping Indian audience concepts for {brand_name}. For each concept give:
- 3-5 word Hindi/Hinglish visual hook (stops the thumb in 0.5s)
- Spoken Hinglish/Hindi headline (max 7 words, mobile-readable)
- Clean Indian subline + exact CTA
- Clean portrait layout (4:5) with generous margins and zero cramped text.
```

## Step 2 — Multi-Creative Static Post Image Batch (`3 to 5` Images Inside ChatGPT Image Gen)
Generate **3 to 5 distinct creatives** (1 hero concept per slot, cycling `4:5` Feed Hooks, `1:1` Proof Card, and `9:16` Story Offer), each using clean plain-prose prompts and saving every downloaded asset into `campaigns/<cid>/generated-assets/chatgpt-posts/`:
```text
Generate an agency-grade 4:5 portrait social ad visual for {brand_name} rooted in authentic Indian DNA using the uploaded {logo_filename} logo.
Concept: {morphed_concept_description}.
Visual Hierarchy:
- Middle 55% focal scene featuring an authentic Indian character & clear visual contrast with dramatic warm lighting and zero clutter.
- Integrate {logo_filename} cleanly on a deep high-contrast zone without altering letters.
- Render ONLY short, razor-sharp Hindi or Hinglish copy ("{hindi_or_hinglish_headline}") and a clean bottom button ("{cta_text}"). Use plain color names only—never render hex codes, UI code words, or technical buzzwords anywhere on the image.
Critique Check: Would an urban Indian viewer immediately feel the emotional hook in natural Hindi/Hinglish within 1.5 seconds?
```

## Step 3 — 30s (`15s + 15s`) Multi-Character Flow Script Refinement Prompt (Inside ChatGPT)
```text
Convert the best morphed concept into a 30-second (15s Act 1 + 15s Act 2) vertical Google Flow SceneBuilder script with 2–3 authentic Indian characters.
Rules:
- Act 1 (0–15s, Clips 1–2): Everyday Indian conflict & natural Hindi/Hinglish dialogue (14–16 words max per ~7.5s clip so speech sounds relaxed and lip-syncs cleanly).
- Act 2 (15–30s, Clips 3–4): Warm brand discovery, visual proof, character relief reaction, and crisp Hinglish/English CTA.
- Describe visuals & colors purely in descriptive human words (never hex codes like #d4af37, never coding/technical words like AI/API/UI/algorithm/ephemeris).
- Specify each speaker's Indian voice profile (age, city accent, emotion), camera motion, continuity lock, and natural ambient room sounds.
```
