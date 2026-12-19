# Fix Transcription, ChatGPT Thumbnail Automation & YouTube Scheduling

## Problem Analysis

The user has reported **3 critical issues**:

### 1. 🎙️ Transcription Producing Garbage Output
The transcriber is outputting Telugu, Hindi, Kannada, and Khmer script garbage instead of Bengali+English. The root cause: **Whisper `medium` model hallucinates heavily on Bengali (Banglish) audio** despite `language="bn"` and `condition_on_previous_text=False`. The Bangla+English code-switching makes it drift into other Indic scripts.

**Root Cause**: Whisper's `medium` model has poor Bengali accuracy. The model confuses Bengali with Telugu/Hindi/Kannada phonemes. The `initial_prompt` is too short to anchor the script properly.

### 2. 🎨 Thumbnail Generation is Terrible (Pollinations API)
Current Pollinations AI API generates low-quality, irrelevant thumbnails. The user wants **ChatGPT browser automation** using `@createimage` with the cartoon character image from `character/cartoonize image.jpeg`.

### 3. 📅 YouTube Scheduling Not Working Properly
The scheduling from the app's date-time picker isn't being properly translated to YouTube's `publishAt` ISO format, and the privacy status handling has edge cases.

---

## Proposed Changes

### Component 1: Transcription Fix

#### [MODIFY] [transcriber.py](file:///e:/Websites/youtube_automation/core/transcriber.py)

**Strategy**: Upgrade to `large-v3` model (best multilingual accuracy), strengthen the `initial_prompt` with extensive Bengali+English anchor text, and add **post-processing** to filter out non-Bengali/non-English/non-ASCII script characters.

Changes:
- Add a `clean_transcript_script()` function that strips Telugu (ా-ూ), Kannada (ಅ-ೞ), Tamil, Khmer, Devanagari, and other non-target script characters from output segments
- Increase `initial_prompt` to include rich Bengali vocabulary anchors + English terms
- Add `log_prob_threshold=-0.8` to reject low-confidence hallucinated segments
- Add `no_speech_threshold=0.55` to skip silent/noise segments more aggressively

#### [MODIFY] [config.py](file:///e:/Websites/youtube_automation/config.py)

- Change `DEFAULT_WHISPER_MODEL` default to `large-v3` for best accuracy
- Expand `DEFAULT_BANGLA_ENGLISH_PROMPT` with much richer Bengali+English anchor text

---

### Component 2: ChatGPT Browser Automation for Thumbnails

#### [NEW] [chatgpt_thumbnail.py](file:///e:/Websites/youtube_automation/core/chatgpt_thumbnail.py)

Build a **Playwright-based ChatGPT browser automation** module:

1. **First-time setup**: Opens ChatGPT in browser, uploads the character image from `character/cartoonize image.jpeg`, and instructs ChatGPT to use this character in all future `@createimage` generations
2. **Per-video flow**: 
   - Navigate to ChatGPT (or reuse existing session via persistent browser context)
   - Send prompt: `@createimage Generate a professional YouTube thumbnail (16:9, 1280x720) for topic "[SEO Title]". Use the cartoon character I uploaded earlier as the presenter. [thumbnail prompt from SEO]. Style: vibrant, eye-catching, bold text overlay.`
   - Wait for image generation to complete
   - Download the generated image to the video's bundle folder
3. **Multi-account fallback**: Support 2 ChatGPT accounts. If account 1 hits rate limit, auto-switch to account 2
4. **Fallback to Groq API**: If ChatGPT fails, fall back to existing Pollinations API

> [!IMPORTANT]
> **ChatGPT browser automation is inherently fragile** — ChatGPT's DOM/UI changes frequently. The selectors may break with any ChatGPT update. This approach requires:
> - A persistent Playwright browser profile (cookies saved) so you only need to log in once
> - Manual initial login (the first time only — can't automate Google/Microsoft OAuth login)
> - Periodic maintenance if ChatGPT redesigns their UI

#### [MODIFY] [image_generator.py](file:///e:/Websites/youtube_automation/core/image_generator.py)

- Integrate the ChatGPT thumbnail as the **primary** generator
- Keep Pollinations as the **fallback** if ChatGPT fails

#### [MODIFY] [desktop_app.py](file:///e:/Websites/youtube_automation/ui/desktop_app.py)

- Add sidebar option: "🤖 Thumbnail Engine: ChatGPT (Browser) / Pollinations (Fallback)"
- The `ProcessingWorker` will call ChatGPT thumbnail first, then Pollinations on failure

---

### Component 3: YouTube Scheduling Fix

#### [MODIFY] [youtube_uploader.py](file:///e:/Websites/youtube_automation/core/youtube_uploader.py)

- Fix the `publish_at_iso` handling: ensure the datetime from the app's picker is properly converted to UTC ISO 8601 with timezone
- Fix edge case where `privacy_status="scheduled"` but no `publishAt` is set (should default to `private`)

#### [MODIFY] [desktop_app.py](file:///e:/Websites/youtube_automation/ui/desktop_app.py)

- Fix the `_start_youtube_upload` method to properly convert the `QDateTimeEdit` value to UTC ISO
- Ensure "Scheduled" privacy only activates when a valid future datetime is set

---

## Open Questions

> [!IMPORTANT]  
> **ChatGPT Login**: ChatGPT browser automation requires you to **manually log in the first time** in the Playwright browser window. After that, cookies are saved and it stays logged in. Are your 2 ChatGPT accounts regular email+password accounts, or do you log in via Google? (This affects how we handle the persistent session.)

> [!IMPORTANT]
> **Whisper Model Size**: Switching from `medium` to `large-v3` will use ~3GB VRAM (your RTX GPU can handle this), but the first download is ~3GB from HuggingFace. This will significantly improve Bengali transcription quality. Is this acceptable?

> [!WARNING]
> **ChatGPT Rate Limits**: Free ChatGPT accounts have limited image generation credits (~2-3 images per session). With 7 videos per batch, you'll likely need both accounts. If you have ChatGPT Plus, the limits are higher but still present. What kind of accounts do you have?

---

## Verification Plan

### Automated Tests
- Update `qa_full_test.py` with script-cleaning function tests
- Test ChatGPT thumbnail generator with mock browser context

### Manual Verification
1. Run the app with a Bengali educational video → verify transcript is clean Bengali+English (no Telugu/Kannada garbage)
2. Test ChatGPT thumbnail generation → verify the cartoon character appears in the generated thumbnail
3. Test YouTube scheduling → verify the video is scheduled at the correct time on YouTube
