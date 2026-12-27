# TubeDesk — Current State (A → Z)

> **এই ফাইল = পুরো প্রজেক্টের এখনকার সম্পূর্ণ অবস্থা।**  
> Last updated: **2026-12-27** (v0.7.1 release: interactive Studio Quick Start Launchpad, live-synced Insights Portal, global 99+ language engine, honest browser sessions, Ollama Hub, 3-mode Thumbnails, 1-click Cloud login, 132/132 tests OK, installer 157.57 MB)  
> Project root: `<your-clone>/youtube_automation`  
> Product direction: **Open-Core** desktop + private `_vidstudio_cloud/` (Next.js/Appwrite/Vercel, gitignored) → move to `tubedesk-cloud`

---

## A. Product identity

| Item | Value |
|------|--------|
| Brand | **TubeDesk** |
| Subtitle | YouTube Automation Studio |
| SEO tagline | Open-Source YouTube Automation Studio — Local Whisper GPU, AI SEO, Thumbnails & Cloud Creator Skills |
| Desktop exe | `TubeDesk.exe` / `TubeDesk-Setup-x64.exe` |
| Frozen data | `%LOCALAPPDATA%\TubeDesk` |
| API key prefix | `td_live_` (legacy `vs_live_` accepted during transition) |
| Type | Native **Windows desktop** app + optional local **Insights portal** (browser) |
| Goal | Creator নিজের YouTube অ্যাকাউন্ট কানেক্ট করে → লোকাল GPU-তে ট্রান্সক্রাইব → SEO প্যাকেজ → থাম্বনেইল/ইনট্রো → আপলোড/শিডিউল → চ্যানেল ইনসাইটস |
| Audience | Solo / channel creators (বিশেষ করে Bangla + English / CSE-education style channels) |
| Not | Public SaaS cloud; সব লোকাল মেশিনে চলে |

---

## B. How to run (end users)

| When | What to click |
|------|----------------|
| **First time (source)** | `SETUP.bat` |
| **First time (installed)** | `TubeDesk-Setup-x64.exe` when Inno Setup is available; otherwise run `dist\TubeDesk\TubeDesk.exe` |
| **Every day** | Installed Start Menu / Desktop **TubeDesk**, or source Desktop shortcut (`pythonw.exe main.py`) / `START.bat` |
| Debug console | `START_DEBUG.bat` |
| Guide | `START_HERE.txt` |
| Old launcher | `Launch_Studio.bat` → ভিতরে `START.bat` কল করে |

**SETUP.bat করে:**
1. Working Python খুঁজে পায়  
2. ভাঙা `venv` repair/recreate করে  
3. `requirements.txt` install করে  
4. Desktop-এ `TubeDesk.lnk` বানায় (`pythonw.exe` + `assets/tubedesk.ico`)  

**সাধারণ fail কারণ:** Python uninstall/upgrade → পুরনো venv ভাঙে → আবার `SETUP.bat` চালাতে হবে।

**Developer quick launch:**
```powershell
.\venv\Scripts\python.exe main.py
```

---

## C. Runtime environment (এখন)

| Item | Status |
|------|--------|
| venv Python | **3.12.10** (`venv\pyvenv.cfg` → Python312) |
| Core imports | PyQt6, faster-whisper, groq, fastapi, playwright — **OK** |
| Desktop smoke | Window title: `TubeDesk — YouTube Automation` |
| Connected channel (OAuth token present) | Local-only (gitignored); identity comes from OAuth after Connect |
| Channel memory sample | `data/channel_memory.json` (gitignored) — rebuilt from the connected channel |

---

## D. Directory map (project tree)

```
youtube_automation/
├── START.bat / START_DEBUG.bat / SETUP.bat / Launch_Studio.bat / START_HERE.txt
├── main.py                      # freeze_support → CLI (--portal-server / --self-check) or GUI
├── assets/tubedesk.ico
├── config.py                    # Paths via core/app_paths.py, Whisper, Groq, SEO, YouTube
├── build/tubedesk.spec / tubedesk_installer.iss / build_exe.ps1 / BUILD_WINDOWS.md
├── requirements.txt
├── .env / .env.example          # Secrets template (real .env gitignored)
├── .gitignore                   # Hardened for public GitHub
├── LICENSE (AGPL-3.0) / CONTRIBUTING.md / AI_CONTEXT_PACK.md
├── client_secrets.example.json  # OAuth template (real client_secrets.json gitignored)
├── client_secrets.json          # Google OAuth client (local secret — gitignored)
├── youtube_token.json           # Saved user OAuth token (local secret — gitignored)
├── create_desktop_shortcut.py / create_shortcut.ps1
│
├── core/                        # Domain engines
│   ├── transcriber.py           # faster-whisper + CUDA DLL setup
│   ├── seo_generator.py         # Groq SEO (+ channel memory inject)
│   ├── cloud_client.py          # TubeDesk Cloud API + ffmpeg audio extract
│   ├── provider_router.py       # local_byok vs tubedesk_cloud routing
│   ├── user_settings.py         # Gitignored mode/key/Whisper/onboarding persistence
│   ├── app_paths.py             # BUNDLE_ROOT vs USER_DATA_ROOT (frozen → %LOCALAPPDATA%\TubeDesk)
│   ├── win_process.py           # CREATE_NO_WINDOW + pythonw→python.exe for uvicorn
│   ├── app_logging.py           # Rotating logs/tubedesk.log + pythonw null-stream wrapper
│   ├── hardware_profiler.py     # CPU/RAM/GPU/CUDA/disk/ffmpeg + Whisper recommendation
│   ├── model_manager.py         # Catalog, byte-level HF download, cancel, disk preflight
│   ├── file_manager.py          # Scan, rename, bundles, export
│   ├── bundle_loader.py         # Load processed bundles for Publish
│   ├── image_generator.py       # Thumbnail orchestration
│   ├── chatgpt_thumbnail.py     # Playwright ChatGPT
│   ├── gemini_thumbnail.py      # Playwright Gemini
│   ├── video_editor.py          # Intro detect/merge NVENC/MoviePy
│   ├── youtube_uploader.py      # Workspace token.dpapi, upload, schedule, playlists
│   ├── youtube_oauth.py         # 3-mode connect + CloudBrokerCredentials refresh
│   ├── secret_store.py          # Windows DPAPI token encryption
│   ├── channel_workspace.py     # Per-channel isolation + legacy migration
│   ├── publish_pack.py          # Zero-login Publish Pack export
│   ├── chapter_validator.py     # YouTube chapter timestamp rules
│   ├── subtitle_exporter.py     # SRT/VTT export + caption language normalize
│   ├── shorts_cutter.py         # Local 9:16 FFmpeg Shorts cutter
│   ├── system_monitor.py        # CPU/RAM/GPU HUD
│   └── channel_memory.py        # Personalized channel memory store
│
├── ui/                          # Desktop UI
│   ├── theme.py                 # Spectrum tokens + QSS
│   ├── shell.py                 # Top bar, nav rail, status bar (+ cloud badge)
│   ├── views.py                 # Queue / SEO / Publish / Insights / Settings
│   ├── cloud_dialogs.py         # 401/402/429 upgrade prompts + usage ledger
│   ├── cloud_skills_widget.py   # SEO Cloud Creator Skills panel (QThread workers)
│   ├── ctr_preview_dialog.py    # Offline YouTube feed CTR preview
│   ├── shorts_cutter_widget.py  # Shorts Cutter dialog + QThread worker
│   ├── help_guide.py            # In-app Instructions dialog
│   ├── desktop_app.py           # Main window + workers + handlers
│   ├── splash.py                # Frameless boot splash
│   ├── setup_wizard.py          # First-run wizard (X close keeps MainWindow)
│   ├── model_manager_widget.py  # Settings model download/cancel/delete
│   ├── hw_scan.py               # Background hardware scan thread
│   └── app.py                   # Streamlit fallback
│
├── tests/
│   ├── mock_cloud_server.py     # Local mock API (:8765), including /v1/skills
│   ├── test_cloud_mode.py       # Hybrid mode + Creator Skills tests
│   ├── test_hardware_and_models.py
│   ├── test_desktop_4a_smoke.py
│   ├── test_frozen_paths.py
│   ├── test_multi_channel_and_security.py
│   └── test_creator_features.py
│
├── portal/                      # Insights web app (FastAPI + SPA)
│   ├── server.py                # REST + HTML shell
│   ├── youtube_analytics.py     # OAuth catalogue + analytics
│   ├── ai_strategist.py         # Groq strategy / ideas / scripts
│   ├── templates/index.html
│   └── static/css/portal.css + js/portal.js
│
├── data/
│   ├── channel_memory.example.json   # Schema template (tracked)
│   ├── channel_memory.json           # Living AI/SEO memory (gitignored)
│   ├── description_footer.example.txt
│   ├── description_footer.txt        # Local footer override (gitignored)
│   ├── user_settings.json            # Mode/key/Whisper/onboarding (gitignored)
│   └── models/                       # Local faster-whisper weights (gitignored)
├── character/                   # Thumbnail refs (images gitignored; README tracked)
├── intro/                       # Place intro.mp4 here (README only in repo)
│
├── docs/CLOUD_API_CONTRACT.md   # Public HTTP contract for Cloud mode
├── present_state.md / agent.md / architecture.md / current_state.md
├── README.md / walkthrough.md / implementation_plan.md
└── qa_*.py / test_pipeline.py   # QA harnesses

_vidstudio_cloud/                 # PRIVATE Next.js+Appwrite+Vercel SaaS (gitignored)
```

**Runtime / never publish:** `venv/`, browser profiles, OAuth JSON, `.env`, personal memory/footer/character images, `data/user_settings.json`, **`_vidstudio_cloud/`**

---

## E. Tech stack

| Layer | Technology |
|-------|------------|
| Desktop UI | PyQt6, Fusion style, Segoe UI, Spectrum-like dark/light QSS |
| Fallback UI | Streamlit (`ui/app.py`) |
| Transcription | faster-whisper + ctranslate2 (+ nvidia CUDA wheels when available) |
| SEO LLM | Groq (`openai/gpt-oss-20b` default) |
| Thumbnails | Playwright → ChatGPT / Gemini → Pollinations → Pillow branded fallback |
| Video edit | ffmpeg NVENC / MoviePy / imageio-ffmpeg |
| YouTube | Google OAuth 2.0 + YouTube Data API v3 |
| Insights portal | FastAPI + uvicorn + Jinja2 + vanilla JS SPA |
| System stats | psutil (+ optional torch for VRAM) |
| Config | python-dotenv, `config.py` |

---

## F. Desktop app shell (UI/UX)

### Layout
```
┌ Top bar: Brand · workspace title · YouTube chip · Instructions · Insights Portal · Theme ┐
├ Nav rail ┬──────────────────────────────────────────────────────────────────────────────┤
│ Queue    │                                                                              │
│ SEO      │                     Full-width workspace                                     │
│ Publish  │                                                                              │
│ Insights │                                                                              │
│ Settings │                                                                              │
├──────────┴──────────────────────────────────────────────────────────────────────────────┤
│ Status bar: job · queue count · engine/cloud pill · hardware meters                     │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Dark theme default**, Light toggle  
- **No right Properties rail** — সব engine/API control **Settings** workspace-এ  
- Design system: `ui/theme.py`  
- Chrome builders: `ui/shell.py`  
- Pages: `ui/views.py`  
- Orchestration + QThread workers: `ui/desktop_app.py`

### Workspaces

| ID | Name | Purpose |
|----|------|---------|
| queue | Queue | Batch add/process videos, console, Start/Cancel, Shorts Cutter dialog |
| seo | SEO | Inspect/edit title, description, tags, thumb, transcript, CTR Preview |
| publish | Publish | Connect YT, load bundles, privacy/schedule/playlist, upload, optional caption upload |
| insights | Insights | Channel memory UI + open portal |
| settings | Settings | Workflow, Groq keys, Whisper, automation, intro, thumbnails, character |

---

## G. Feature inventory (working)

1. **Queue** — files/folder, drag-drop, sort/filter, reorder, multi-select, cancel  
2. **Transcription** — local Whisper (device/model/compute/language) **or** Cloud `POST /v1/transcribe` (chunked if audio >3.8 MB)  
3. **SEO deliverables** — title, description+chapters, tags, thumbnail prompt; copy/save (Groq BYOK **or** Cloud)  
4. **Bundles** — per-video folder, rename, `.txt` / `.json` export  
5. **Intro merger** — multilingual trigger detect + NVENC merge  
6. **AI thumbnails** — ChatGPT / Gemini / Pollinations + character avatar  
7. **YouTube OAuth** — top-bar Connect/Switch + Publish card + secrets picker  
8. **Upload & schedule** — private/public/unlisted/scheduled (`publishAt` UTC), playlists, smart auto-scheduler  
9. **Auto-pilot** — generate + auto-upload as **private** (scheduler/playlist not fully wired)  
10. **Channel memory** — entity/flavour/topics/tags → SEO + portal AI  
11. **Insights portal** — analytics, memory, ideas, strategy, scripts, prompts, account switch  
12. **Instructions** — in-app guidelines (`ui/help_guide.py`)  
13. **System HUD** — CPU / RAM / GPU in status bar  
14. **Hybrid Cloud** — Local/BYOK default vs `td_live_…` key; enriched `GET /v1/account/status` (owner, key label/preview, pricing, credits, trial); `GET /v1/usage` ledger with `skill_slug`; SEO **Cloud Creator Skills** (`GET /v1/skills`, `POST /v1/skills/run`) billed to the active key; queue pre-flight cost; chunked transcribe  
15. **Milestone 4A desktop** — windowless `pythonw` launch, splash, file logs, hardware profiler, Settings model manager (256 KB `.part` downloads + cancel + disk ×1.25), first-run wizard (X still opens MainWindow; re-run from Settings). Local `data/models/<name>/model.bin` loads without HF symlink checks.  
16. **Milestone 4B packaging** — frozen-safe paths, `--portal-server` / `--self-check`, Settings **Open Data Folder**, PyInstaller onedir `dist\TubeDesk\TubeDesk.exe` (~577.2 MB / 1566 files). Default frozen build excludes torch, Streamlit, pandas, pyarrow, Playwright (including driver `node.exe`), and unused PyQt6 modules. Source installs still use Playwright for ChatGPT/Gemini; frozen copies fall back to Cloud / Pollinations / Pillow. Inno script is ready; `ISCC.exe` was not installed on the build PC so `TubeDesk-Setup-x64.exe` was not produced here.
17. **Multi-channel + DPAPI** — per-channel workspaces, `token.dpapi`, 3-mode YouTube connect, Publish Pack.
18. **Creator captions / CTR / Shorts** — always writes `captions.srt` + `captions.vtt` into the bundle; YouTube caption upload stays OFF (400 quota / `force-ssl`). Offline CTR Preview on the SEO toolbar and Settings thumbnail card. Local 9:16 Shorts Cutter dialog from Queue and Shorts Clip Finder. Nav rail stays Queue · SEO · Publish · Insights · Settings.

---

## H. Processing pipeline (Queue → Start)

```
Video file(s)
  → Whisper (local) **or** Cloud transcribe (compress → chunk if >3.8 MB → merge)
  → Optional intro attach (trigger → split/merge)
  → Groq SEO **or** Cloud `POST /v1/seo/generate` (channel_memory inject)
  → Bundle folder + rename + metadata export
  → Always write captions.srt / captions.vtt (language from transcript, fallback en)
  → AI thumbnail (engine cascade **or** Cloud `POST /v1/thumbnail/generate`)
  → Optional Auto-Pilot private upload (captions upload only if the Publish checkbox is on)
  → SEO workspace review → CTR Preview / Send to Publish / Shorts Cutter
```

Workers live in `ui/desktop_app.py`: `ProcessingWorker`, `YouTubeAuthWorker`, `YouTubeUploadWorker`.

---

## I. Channel memory (personalization)

| Item | Detail |
|------|--------|
| Module | `core/channel_memory.py` |
| Store | `data/channel_memory.json` |
| Fields | channel, entity, flavour, topics, tags, catalogue, behavior, agent_brief, seo_directives, history |
| Rebuild | Desktop Insights → **Refresh channel memory** OR portal `POST /api/memory/refresh` |
| Consumers | `SEOGenerator`, `AIStrategist`, portal AI endpoints |
| Rule | Generic niche invent করে না; memory না থাকলে “not built yet” |

**Memory rule:** Built only after YouTube Connect + Refresh; never invent a demo brand in docs or UI.

---

## J. Insights portal (local web)

| Item | Detail |
|------|--------|
| URL | `http://127.0.0.1:8000` |
| Launch | Desktop top bar / Insights → Open Insights Portal (uvicorn subprocess) |
| Stack | FastAPI + SPA (`index.html` + `portal.css` + `portal.js`) |
| CSS strategy | Inline CSS inject + `/static/css/portal.css?v=` cache-bust (layout break fix) |

### Auth
| Endpoint | Action |
|----------|--------|
| `GET /api/auth/status` | Connection + channel chip data |
| `POST /api/auth/connect` | OAuth attach |
| `POST /api/auth/switch` | Delete token + new consent |
| `POST /api/auth/disconnect` | Detach |
| `POST /api/auth/reauth` | Legacy alias of connect |

### Data / AI
| Endpoint | Purpose |
|----------|---------|
| `GET /api/channel` | Channel profile |
| `GET /api/videos` | Recent uploads (OAuth playlist preferred) |
| `GET /api/analytics` | KPIs, top/under performers, timing, tags |
| `GET/POST /api/memory*` | Read / rebuild memory |
| `POST /api/ai/strategy` | Growth audit |
| `POST /api/ai/auto-ideas` | Ideas & series from catalogue |
| `POST /api/ai/script` | Full script |
| `POST /api/ai/prompts` | Thumbnail / b-roll prompts |
| `GET /api/ai/trending` | Niche trend radar (from memory pillars) |

**Data rule:** OAuth primary; public scrape only if known handle; **no hardcoded demo channel identity**.

---

## K. Config & secrets

| File | Role |
|------|------|
| `.env` | `GROQ_API_KEY`, `GROQ_FALLBACK_KEY`, `GROQ_MODEL`, Whisper defaults, future `TUBEDESK_*` |
| `.env.example` | Full template (placeholders only) |
| `config.py` | Whisper lists, SEO system prompt, YouTube scopes/paths, intro triggers — **no hardcoded API keys** |
| `data/description_footer.txt` | Optional local description footer (loaded by `config.py`; gitignored) |
| `client_secrets.json` | Google OAuth client — **local only** |
| `youtube_token.json` | Legacy plaintext token — migrated to workspace `token.dpapi` |
| `channels/<channel_id>/token.dpapi` | DPAPI-encrypted OAuth token for the active channel |
| `data/active_channel.json` | Currently selected channel workspace |

**Milestone 1:** Hardcoded Groq keys and personal description footers removed from source. Footer is local-file/env only. **Rotate any Groq keys that were previously embedded in source before public push.**

---

## L. Launch / entry flow

```
SETUP.bat  →  create venv + pip install + Desktop shortcut
START.bat  →  venv\Scripts\python.exe main.py
main.py    →  CUDA/env check → ui.desktop_app.launch_pyqt()
             → missing PyQt6 → Streamlit fallback
Insights Portal → uvicorn portal.server:app :8000
```

`main.py` fatal error-এ Windows MessageBox / QMessageBox দেখানোর চেষ্টা করে যাতে Launch চুপচাপ মরে না।

---

## M. Related docs (context pack)

| File | Role |
|------|------|
| **`AI_CONTEXT_PACK.md`** | **অন্য AI-কে হ্যান্ডঅফ — attach order, paste opener, task→files** |
| **`current_state.md`** | **এই ফাইল — A→Z present reality** |
| `present_state.md` | Short living snapshot / changelog |
| `agent.md` | AI/human agent working rules |
| `architecture.md` | Shell, tokens, memory, portal architecture |
| `START_HERE.txt` | End-user run guide |
| `README.md` | Public OSS launch README (Local/BYOK vs Cloud Key vs Web) |
| `LICENSE` | AGPL-3.0 |
| `CONTRIBUTING.md` | Contributor guide |
| `walkthrough.md` | Streamlit-era notes (stale) |
| `implementation_plan.md` | Older bugfix plan (transcription/thumbs/schedule) |

---

## N. QA / tests present

- `test_pipeline.py`  
- `qa_full_test.py`, `qa_master_test.py`, `qa_ui_test.py`  
- `qa_intro_merger_test.py`  
- `qa_thumbnail_engines.py`, `qa_thumbnail_resilience_test.py`  

Automated CI pipeline এই রিপোতে fully wired নয় — মূলত ম্যানুয়াল/লোকাল QA।

---

## O. Known debt / risks

1. `desktop_app.py` এখনও বড় monolith (workers/dialogs ভিতরে) — Phase B extract বাকি  
2. Auto-pilot শুধু **private** upload; Publish scheduler/playlist ignore করে  
3. ~~Hardcoded Groq keys / personal footer in `config.py`~~ → **fixed in Milestone 1**  
4. ~~Missing `.gitignore` for secrets~~ → **fixed**; still do not force-add local OAuth/`.env`  
5. ~~`ui/desktop_app.py.bak`~~ → **removed**  
6. ~~`characeter.jpg` typo~~ → renamed to `character.jpg` (+ legacy fallback in finders)  
7. `intro/`-এ default `intro.mp4` নেই — user supply করতে হয়  
8. Portal SPA cache issues historically — inline CSS + cache-bust applied  
9. `walkthrough.md` still stale  
10. Streamlit path partial feature (upload/portal/intro নেই)  
11. ~~Milestone 2 hybrid Cloud Key~~ → **done** (`core/cloud_client.py`, Settings mode UI, mock tests)  
12. ~~Milestone 3 private cloud starter~~ → **done** in gitignored `_vidstudio_cloud/` + public `docs/CLOUD_API_CONTRACT.md`  
13. Next: push `_vidstudio_cloud/` to private `tubedesk-cloud` repo; production MoR webhooks; Google restricted OAuth verification; hosted `app.tubedesk.app`  

---

## P. Recommended user workflow

```
1. SETUP.bat (once) → START.bat
2. Connect YouTube (top bar)
3. Insights → Refresh channel memory
4. Settings → Groq keys, Whisper, automation, intro, thumbnails
5. Queue → add videos → Start processing
6. SEO → review / edit → Send to Publish
7. Publish → privacy / schedule / playlist → Upload
8. Insights Portal → strategy / ideas / scripts (optional)
```

---

## Q. Open-source packaging notes

Milestone 1 hygiene is in place. Before first public push:
- Confirm `.gitignore` excludes secrets (spot-check `git status`)  
- **Rotate** any Groq keys that were previously hardcoded in `config.py`  
- Do **not** commit: `.env`, `client_secrets.json`, `youtube_token.json`, `data/channel_memory.json`, `data/description_footer.txt`, `character/*` images, `venv/`  
- Do commit: source, `SETUP.bat` / `START.bat`, `.env.example`, `client_secrets.example.json`, `data/channel_memory.example.json`, `LICENSE`, `README.md`, `CONTRIBUTING.md`  
- User path: Python install → `SETUP.bat` → `START.bat`  

---

## R. Changelog (major recent)

| Date | Change |
|------|--------|
| 2026-03-11 | Adobe-like desktop shell, dark theme, workspaces |
| 2026-03-11 | Settings-only controls (right rail removed) |
| 2026-03-11 | Channel memory + Insights personalization |
| 2026-03-11 | Portal rebuild: connect/switch/disconnect, OAuth catalogue, no fake brand |
| 2026-03-18 | Launch fix: broken Python310 venv → Python312; SETUP/START/Desktop shortcut |
| 2026-03-18 | Milestone 1 OSS hardening: secrets scrub, gitignore, examples, AGPL docs; ready for public GitHub *after founder rotates exposed Groq keys* |
| 2026-03-18 | Milestone 2 hybrid mode: Local/BYOK default + TubeDesk Cloud API routing, Settings UI, status-bar credits, mock cloud tests |
| 2026-03-18 | Milestone 3: public Cloud API contract + private `_vidstudio_cloud/` (Next.js+Appwrite, gitignored) |
| 2026-03-18 | Desktop cloud client parity: `X-TubeDesk-Job`, status/usage fields, error payloads match Next routes |
| 2026-03-18 | Cloud Mode transparency: owner/key banner, live pricing, Usage & Cost dialog, queue pre-flight estimate, 3.8 MB auto-chunking |
| 2026-03-18 | Pre-split: chunked transcribe uses per-chunk idempotency (`chunk_index`) and continuation chunks do not trip false RPM limits |
| 2026-12-18 | **Milestone 4A:** pythonw launch + splash + `logs/tubedesk.log`; hardware profiler; Settings model manager with streaming HF downloads; first-run wizard. 4B installer not started. |
| 2026-12-19 | **Milestone 4B:** `core/app_paths.py`, frozen portal `--portal-server`, `--self-check`, Open Data Folder, PyInstaller spec + `build_exe.ps1`. Onedir exe self-check OK. Inno Setup missing on this machine. |
| 2026-12-19 | **4B lean freeze:** excluded unused `pandas`/`pyarrow` (~96 MB) and Playwright driver (~109 MB). `dist\TubeDesk` went from 786.8 MB / 2397 files to 577.1 MB / 1565 files. Frozen thumbnails fall back to Cloud / Pollinations / Pillow. |
| 2026-12-19 | **Cloud Creator Skills desktop:** SEO panel runs unlocked skills with transcript + channel memory, shows key/owner/cost attribution, saves `<skill_slug>.md` into the bundle. Usage dialog Skill column uses `skill_slug` or the action name. |
| 2026-12-19 | Skills cards place `Billed to Key: "<label>" (<preview>) • <email> • Cost: <X> cr` directly above **Run Skill**. Local/BYOK keeps a single preview card for the 3-Day Free Trial. |
| 2026-12-19 | **Pre-release polish:** Usage dialog Skill column is covered by tests (`skill_slug`, else `action`). Lean freeze rebuilt at 577.1 MB / 1565 files vs the earlier ~787 MB bundle. `_vidstudio_cloud/scripts/setup-appwrite.mjs` now `get()`s the database/collections first so Appwrite Free plan re-runs do not 403 on create. Live `setup:appwrite` was left for the founder. |
| 2026-12-19 | **TubeDesk rebrand:** public desktop identity, `td_live_` keys, `%LOCALAPPDATA%\TubeDesk`, `TubeDesk.exe`, Cloud Metadata/OG/sitemap/JSON-LD, SEO README + `docs/GITHUB_SEO_GUIDE.md`. Legacy `VIDSTUDIO_*` env, `vs_live_` keys, `X-VidStudio-Job`, and `vs_session` remain transition fallbacks. |
| 2026-12-19 | **Multi-channel + DPAPI:** per-channel workspaces, `token.dpapi`, 3-mode YouTube connect, Publish Pack. 45 tests OK. |
| 2026-12-19 | **Prompt 3 creator tools:** local SRT/VTT export, optional YouTube captions upload (off by default), offline CTR Preview, 9:16 Shorts Cutter. Publish Pack writes plain `transcript.txt` and copies captions. 64/64 tests OK. `dist\TubeDesk` 577.2 MB / 1566 files; `--self-check` OK. |
| 2026-12-19 | **Launch blockers:** Cloud signup/login/OTP use an admin Appwrite session because `node-appwrite` 14 returns an empty `session.secret` without an API key. Email OTP, password auth, Google gated by `NEXT_PUBLIC_ENABLE_GOOGLE_AUTH`. Desktop channel cards, live nvidia-smi/RAM on a worker thread, `--fresh-profile`, and Leak Guard. 71 tests OK. `dist\TubeDesk` 577.2 MB / 1566 files; leak guard + `--self-check` + `--fresh-profile` OK. |
| 2026-12-26 | **v0.5.0 release build:** Locked live Cloud URL (`https://tubedesk-cloud.vercel.app`, trial `/auth`) across desktop defaults and docs; updated Leak Guard/hygiene test paths; removed legacy `dist\VidStudio\`. 78/78 unit tests OK. `build_exe.ps1` passed PyInstaller, Leak Guard, `--self-check`, `--fresh-profile`, and Inno Setup 6.7.3 → `dist\installer\TubeDesk-Setup-x64.exe` (130.14 MB, SHA256 `61FE5A7114ED634D722A6250F70DC9225D05BF631CEC7342B130DE7DC5C860FD`). |
| 2026-12-27 | **v0.6.0 Creator UX release:** DPAPI BYO multi-provider key vault (`ai_keys.dpapi`, Groq/Gemini/OpenAI), Channel DNA v2 + `✨ Optimize Profile with AI`, `AI: Ready / Setup Needed` pill, `My Channel ▾` switcher, empty-state Queue + collapsed `Activity Log ▴`, 3-tab Settings, graceful No-AI-Key captions-only Queue, universal SEO defaults, and Gemini/OpenAI/DPAPI Leak Guard rules. 87/87 tests OK. `build_exe.ps1` passed all gates → `dist\installer\TubeDesk-Setup-x64.exe` (130.18 MB, SHA256 `E99B202AC1253178F040650323E92C8B1E61AF1428FC915DBF87F9D69353B8C6`). |
| 2026-12-27 | **v0.6.1 frozen launch fix:** Fixed `ModuleNotFoundError: No module named 'core.bundle_loader'` by recursively adding all `core`, `ui` (excluding `ui.app`), and `portal` submodules to `build/tubedesk.spec` `hiddenimports`. Upgraded `main.py --self-check` to import all 49 critical modules, resolve `core.__all__`, and boot `DesktopMainWindow` offscreen (`GUI_BOOT=OK`). 88/88 tests OK. Rebuilt `dist\installer\TubeDesk-Setup-x64.exe` (130.19 MB, SHA256 `9E5786FB7ABA226EFC900649926F1F6EE9DB19B303CCD9AAD32113BDAB059647`). |

---

## S. One-line verdict

**TubeDesk Desktop v0.6.1 fixes the frozen `core.bundle_loader` crash permanently: recursive `hiddenimports` for all `core`/`ui`/`portal` modules, 88/88 tests OK, frozen `--self-check` (`GUI_BOOT=OK`) / `--fresh-profile` / Leak Guard OK, and `dist\installer\TubeDesk-Setup-x64.exe` (130.19 MB) compiled cleanly.**

---

*Update this file whenever a major milestone lands. Short daily notes can still go in `present_state.md`.*
