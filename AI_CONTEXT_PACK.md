# TubeDesk — AI Context Pack

> **এই ফাইল = অন্য AI-কে পুরো প্রজেক্ট বোঝানোর একক হ্যান্ডঅফ গাইড।**  
> Last updated: **2026-12-19** (TubeDesk rebrand + Cloud/GitHub SEO kit)  
> Project root: `<your-clone>/youtube_automation`

---

## 0. আপনি কীভাবে ব্যবহার করবেন (human)

### সবচেয়ে ভালো পদ্ধতি (Cursor / Claude / ChatGPT + files)

নতুন চ্যাটে **এই ক্রমে attach / @-mention** করুন:

| Priority | File | কেন |
|----------|------|-----|
| 1 | **`AI_CONTEXT_PACK.md`** (এই ফাইল) | Rules + কী পড়বে + কী করবে না |
| 2 | **`current_state.md`** | A→Z পুরো product snapshot |
| 3 | **`architecture.md`** | Shell, tokens, memory, portal shape |
| 4 | **`agent.md`** | Edit rules / ownership / avoid list |
| 5 | **`present_state.md`** | Short living changelog |
| 6 | কাজ অনুযায়ী **source files** (নিচের §4) | আসল কোড |

Optional (personalization কাজ হলে):
- `data/channel_memory.json`

### শুধু একটা ফাইল দিতে পারলে

অন্তত: **`current_state.md` + এই `AI_CONTEXT_PACK.md`**  
(কোড এডিটের জন্য source ছাড়া যথেষ্ট নয় — শুধু planning/explain-এর জন্য যথেষ্ট।)

### কখনই attach করবেন না (secrets)

- `.env`
- `client_secrets.json`
- `youtube_token.json`
- `venv/`
- `.chatgpt_browser_profile/` / `.gemini_browser_profile/`
- কোনো real API key / OAuth token paste

---

## 1. Ready-to-paste opener (অন্য AI-কে প্রথম মেসেজ)

নিচের ব্লক **কপি করে** নতুন চ্যাটে দিন, তারপর উপরের ফাইলগুলো attach করুন:

```text
You are continuing work on TubeDesk — a Windows PyQt6 YouTube automation desktop app
with a local FastAPI Insights portal.

Read and obey, in order:
1) AI_CONTEXT_PACK.md
2) current_state.md
3) architecture.md
4) agent.md
5) present_state.md

Rules:
- Do not break core pipelines (Whisper / Groq SEO / thumbnails / intro / OAuth / upload).
- Prefer UI/shell changes over rewriting core/* unless required.
- Preserve existing widget attribute names used by handlers unless you update every reference.
- Never invent a demo YouTube channel brand; portal/desktop identity comes from OAuth + channel_memory.
- Never commit or ask me to paste secrets (.env, client_secrets.json, youtube_token.json, API keys).
- Default UI theme is dark Spectrum charcoal/blue — not purple SaaS gradients.
- After milestones, update present_state.md and current_state.md.

My task for you:
<WRITE YOUR TASK HERE>
```

---

## 2. Product in 30 seconds

**TubeDesk** = local Windows desktop studio for creators:

1. Connect own YouTube (OAuth)  
2. Batch-transcribe videos (faster-whisper, ideally CUDA)  
3. Generate SEO package (Groq + channel memory)  
4. Optional intro merge + AI thumbnails (source Playwright; frozen exe falls back to Cloud / Pollinations / Pillow)  
5. Upload / schedule / playlists  
6. Insights portal (`http://127.0.0.1:8000`) for analytics + AI strategy/ideas/scripts  

**Not** a public cloud SaaS. Everything runs on the user's machine.

**Brand:** TubeDesk · **Subtitle:** YouTube Automation Studio · **API prefix:** `td_live_` · **Frozen data:** `%LOCALAPPDATA%\TubeDesk`  
**Shell:** Top bar · left icon nav rail · full-width workspace · status bar  
**Workspaces:** Queue · SEO · Publish · Insights · Settings  
**No right Properties rail** — all engine controls live in Settings.

---

## 3. Living docs map (source of truth)

| File | Trust for | Stale risk |
|------|-----------|------------|
| **`current_state.md`** | Full A→Z “what exists now” | Keep updated on milestones |
| **`present_state.md`** | Short snapshot + changelog | Same |
| **`architecture.md`** | UI/system shape, tokens, phases | Phase notes may lag code slightly |
| **`agent.md`** | How agents must work | Follow always |
| **`AI_CONTEXT_PACK.md`** | Handoff checklist + paste opener | This file |
| `START_HERE.txt` | End-user run instructions | Good |
| `README.md` / `walkthrough.md` | Older | **Partially stale** — prefer current_state |

---

## 4. Task → files to attach (critical)

অন্য AI-কে কাজ দিতে **docs + এই সোর্সগুলো** দিন:

### 4.1 Desktop UI / theme / layout
```
ui/theme.py
ui/shell.py
ui/views.py
ui/desktop_app.py
ui/help_guide.py
architecture.md
```

### 4.2 Processing pipeline (transcribe → SEO → thumbs → intro)
```
ui/desktop_app.py          # ProcessingWorker
core/transcriber.py
core/seo_generator.py
core/file_manager.py
core/image_generator.py
core/chatgpt_thumbnail.py
core/gemini_thumbnail.py
core/video_editor.py
config.py
```

### 4.3 YouTube OAuth / upload / schedule
```
core/youtube_uploader.py
ui/desktop_app.py          # Auth + Upload workers
config.py                  # scopes / paths
```

### 4.4 Channel memory / personalization
```
core/channel_memory.py
data/channel_memory.json
core/seo_generator.py
portal/ai_strategist.py
```

### 4.5 Insights portal
```
portal/server.py
portal/youtube_analytics.py
portal/ai_strategist.py
portal/templates/index.html
portal/static/css/portal.css
portal/static/js/portal.js
```

### 4.6 Launch / install / venv
```
SETUP.bat
START.bat
main.py
START_HERE.txt
requirements.txt
create_desktop_shortcut.py
```

### 4.7 Config / prompts only
```
config.py
.env.example               # never real .env
```

---

## 5. Non-negotiable agent rules (summary)

1. **Do not break pipelines.** UI calls `core/*` via workers — prefer shell/UX changes.  
2. **Preserve widget attribute names** (`self.table`, `self.insp_title`, workers, etc.) unless every reference is updated.  
3. **No secrets** in docs, commits, or new hardcoded defaults — use `.env`.  
4. **Update living docs** after milestones: `present_state.md`, `current_state.md`; architecture/agent if shape/rules change.  
5. **No drive-by refactors** of unrelated core modules.  
6. **Dark theme default**; Spectrum charcoal + `#1473e6` accent — avoid purple/cream AI cliché look.  
7. **Portal identity:** OAuth-first; never invent demo channel brand.  
8. **SEO/AI personalization:** read `ChannelMemoryStore` / `data/channel_memory.json` before changing prompts.  

Full detail → `agent.md`.

---

## 6. Architecture cheat sheet

```
Desktop (PyQt6) ── workers ──► core/* engines
     │
     ├── Theme/shell/views
     ├── Channel memory (data/channel_memory.json)
     └── launches ──► Portal (FastAPI :8000) ── same OAuth token
```

**Pipeline:** Video → Whisper → optional intro → Groq SEO (+ memory) → bundle → thumbnail cascade → optional private auto-upload → SEO review → Publish.

**Workers (currently inside `ui/desktop_app.py`):**
- `ProcessingWorker`
- `YouTubeAuthWorker`
- `YouTubeUploadWorker`

**Phase status:**
- Phase A (Adobe shell + Settings workspace + memory) — **done**
- Phase B (extract workers/dialogs from monolith) — **next**
- Phase C (secrets harden, auto-pilot↔scheduler unify, portal Spectrum align) — **later**

Full detail → `architecture.md` + `current_state.md`.

---

## 7. How to run (for the AI / developer)

```powershell
# End user
SETUP.bat          # first time / broken venv
START.bat          # daily

# Dev
.\venv\Scripts\python.exe main.py
.\venv\Scripts\pip.exe install -r requirements.txt
```

- Runtime now: **Python 3.12.10** venv  
- Portal: `http://127.0.0.1:8000` (from app Insights / top bar)  
- Common fail: Python upgraded → broken venv → run `SETUP.bat` again  

---

## 8. Known debt (don't “rediscover” these)

1. `ui/desktop_app.py` is a large monolith — Phase B extract pending  
2. Auto-pilot uploads **private only**; ignores Publish scheduler/playlist  
3. ~~Hardcoded Groq keys in `config.py`~~ — removed (Milestone 1); rotate any previously leaked keys  
4. Auth JSON may exist locally — enforced by `.gitignore`  
5. ~~`ui/desktop_app.py.bak`~~ — removed  
6. ~~`characeter.jpg`~~ — renamed `character.jpg` (+ legacy fallback)  
7. No default `intro/intro.mp4` — user supplies  
8. Portal CSS cache issues historically — inline CSS + cache-bust already applied  
9. `walkthrough.md` still stale; `README.md` refreshed for OSS  
10. Streamlit fallback is partial feature set  
11. ~~Milestone 2 Cloud Key hybrid~~ — implemented; production cloud backend is Milestone 3+  

---

## 9. Preferred next work (if user doesn't specify)

From `agent.md` current focus:

1. Extract workers/dialogs from `desktop_app.py` (Phase B)  
2. Align portal SPA with Spectrum tokens; keep memory panel accurate  
3. Remove hardcoded Groq / baseline secrets from config/analytics  
4. Wire auto-pilot to Publish scheduler/playlist options  
5. When changing SEO/AI prompts — always consult channel memory first  

When unsure: **visual/architecture consistency > new features**.

---

## 10. Smoke-check checklist (after UI edits)

- [ ] App launches (`START.bat` / `main.py`)  
- [ ] Dark/Light theme toggle works  
- [ ] All 5 workspaces switch (Queue / SEO / Publish / Insights / Settings)  
- [ ] Top-bar YouTube chip + Instructions + Insights Portal buttons respond  
- [ ] Settings still holds Whisper / Groq / automation / intro / thumbnail controls  
- [ ] No right Properties rail reintroduced  

---

## 11. One-shot “minimum attach” packs

### Pack A — Explain / plan only
`AI_CONTEXT_PACK.md` + `current_state.md`

### Pack B — Continue product polish (recommended default)
`AI_CONTEXT_PACK.md` + `current_state.md` + `architecture.md` + `agent.md` + `present_state.md`

### Pack C — Full coding handoff (best)
Pack B + task-specific sources from **§4**

### Pack D — Portal-only work
Pack B + all of **§4.5**

### Pack E — Pipeline-only work
Pack B + all of **§4.2**

---

## 12. Language / channel notes

- Product UI: professional English labels  
- Creator niche often **Banglish** (Bangla + English), CSE/education style  
- Channel identity is OAuth + `channel_memory.json` only — never invent a demo brand  
- Whisper language often set for Banglish / multilingual educational workflows  

---

## 13. After the other AI finishes work

Ask it to update:
1. `present_state.md` (Update log)  
2. `current_state.md` (if A→Z facts changed)  
3. `architecture.md` / `agent.md` if structure or rules changed  
4. This pack’s date + §8/§9 if debt/focus shifted  

---

## 14. Verdict for context quality

| What you give | What the AI can do well |
|---------------|-------------------------|
| Only `current_state.md` | Explain product, suggest roadmap |
| This pack + `current_state.md` | Plan safely with correct rules |
| Pack B (docs set) | High-quality design/architecture decisions |
| Pack C (docs + code) | **Actually edit the project correctly** |

**`current_state.md` = map.  
`AI_CONTEXT_PACK.md` = how to use the map.  
Source code = the territory.**

---

*Keep this file short and actionable. Deep facts live in `current_state.md`; deep shape lives in `architecture.md`; deep rules live in `agent.md`.*
