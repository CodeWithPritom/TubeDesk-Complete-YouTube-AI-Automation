# Present State — TubeDesk / YouTube SEO Automation Studio

> Living snapshot of what exists *now*. Update this file whenever a milestone lands.
> Last updated: 2026-12-27 (v0.7.1: live-synced Insights Portal with AI/Thumbnails/DNA/CSRF, global 99+ language matrix, non-Latin transcriber fix, honest Gemini/ChatGPT sessions, SVG icons, Ollama Hub, 1-click Cloud login, 129/129 tests OK, installer 157.57 MB)

---

## Product identity

**Brand:** **TubeDesk** (subtitle: YouTube Automation Studio)  
**Form:** Native Windows desktop app (PyQt6) + optional local FastAPI analytics portal  
**Audience:** Creators who connect their own YouTube account, batch-process videos locally, generate SEO packages, upload/reschedule, and analyze growth.

---

## Current technical stack

| Layer | Tech |
|-------|------|
| Desktop UI | PyQt6 — Adobe-inspired shell (`ui/theme.py`, `ui/shell.py`, `ui/views.py`, `ui/desktop_app.py`) |
| Fallback UI | Streamlit (`ui/app.py`) |
| Transcription | faster-whisper + CUDA |
| SEO LLM | Groq (`openai/gpt-oss-20b`) |
| Thumbnails | Source: Playwright (ChatGPT/Gemini) → Pollinations → Pillow. Frozen exe excludes Playwright and falls back to Cloud / Pollinations / Pillow |
| Intro merge | ffmpeg NVENC / MoviePy |
| YouTube | Google OAuth + Data API v3 |
| Analytics portal | FastAPI + SPA (`portal/`) on `127.0.0.1:8000` |

---

## Feature inventory (working)

1. **Queue** — add files/folder, drag-drop, sort/filter, reorder, process with cancel  
2. **Transcription** — local Whisper (device/model/precision/language) **or** TubeDesk Cloud compressed-audio upload (16–20 kbps; auto-chunk if >3.8 MB, merge timestamps)  
3. **SEO** — title, description+chapters, tags, thumbnail prompt; edit/copy/save (Groq BYOK **or** Cloud)  
4. **Bundles** — per-video folders, rename, `.txt`/`.json` export  
5. **Intro merger** — trigger-phrase detect + NVENC merge  
6. **AI thumbnails** — ChatGPT / Gemini / Pollinations + character avatar **or** Cloud thumbnail API  
7. **YouTube connect** — three modes from the top-bar chip: 1-Click Cloud OAuth (needs `td_live_`), BYO Google OAuth, or Publish Pack. Tokens stored as DPAPI `token.dpapi` per channel workspace.  
8. **Upload & schedule** — default **Private** (Unlisted easy, Public explicit), `publishAt`, playlists default Private/Unlisted, Made for Kids + optional AI disclosure (`containsSyntheticMedia` with 400 retry), chapter validation  
9. **Auto-pilot** — generate then auto-upload as private  
10. **Insights** — personalized channel memory (entity, flavour, topics, tags) + local AI portal  
11. **Instructions** — in-app software guidelines button  
12. **System HUD** — CPU / RAM / GPU in status bar  
13. **Hybrid execution mode** — Settings: Local/BYOK (default) vs TubeDesk Cloud (`td_live_…`); active engine/billing banner from enriched `GET /v1/account/status` (`owner.email`, `key.label`/`preview`, `pricing`, credits, trial); Usage & Cost Breakdown via `GET /v1/usage` including `skill_slug`; SEO workspace **Cloud Creator Skills** panel (`GET /v1/skills`, `POST /v1/skills/run`) with per-key billing attribution; queue pre-flight credit estimate; status-bar key/credits pill; Vercel-safe 3.8 MB audio auto-chunking on `POST /v1/transcribe`  
14. **Commercial desktop 4A** — `pythonw` daily launch, splash, `logs/tubedesk.log`, hardware scan + Whisper auto-config, Settings model manager (byte progress, cancel, disk preflight), first-run wizard. Whisper prefs persist in `data/user_settings.json`.  
15. **Windows packaging 4B** — `BUNDLE_ROOT` / `USER_DATA_ROOT`, frozen `--portal-server`, `--self-check`, Open Data Folder, `build/tubedesk.spec` + `build_exe.ps1`. Lean onedir is **577.2 MB** / 1566 files (pandas/pyarrow/Playwright/unused Qt excluded). `dist\TubeDesk\TubeDesk.exe --self-check`, `--fresh-profile`, and Leak Guard OK. Per-user installer compiled with Inno Setup 6.7.3 → `dist\installer\TubeDesk-Setup-x64.exe` (**130.14 MB**).
16. **Creator captions** — every processed video writes `captions.srt` + `captions.vtt` beside the bundle. Language follows the transcript (`en` fallback). YouTube Auto-Upload Captions is OFF by default and labeled 400 quota / `force-ssl`.
17. **CTR Preview** — offline Dark/Light feed mock on the SEO toolbar and Settings thumbnail card. Apply Title updates the inspector, in-memory SEO, and matching Publish queue title. No remote avatar fetch.
18. **Shorts Cutter** — dialog from Queue and from Shorts Clip Finder output. Local FFmpeg 9:16 blur-pad or center crop, optional burn-in, Cancel-safe Windows file cleanup. Clips over 60s / 180s are flagged; export is not blocked. Nav rail stays unchanged.

---

## UI / UX status (after redesign pass)

| Aspect | State |
|--------|--------|
| Layout | Top bar · icon nav rail · full-width workspace · status bar (no right rail) |
| Theme | **Dark default** (Spectrum-inspired); Light toggle |
| Design system | `ui/theme.py` tokens + QSS |
| Workspaces | Queue · SEO · Publish · Insights (memory) · **Settings (full app control)** |
| Personalization | Per-channel `channels/<id>/channel_memory.json` — agent brief injected into SEO + portal AI |
| Channel connect | Always-visible top-bar chip · Instructions button |
| Tone | Professional labels; minimal emoji in chrome |
| Structure | Theme/shell/views extracted; workers still in `desktop_app.py` |

---

## Context docs

| File | Role |
|------|------|
| `AI_CONTEXT_PACK.md` | Handoff pack for other AIs |
| `current_state.md` | A→Z present reality |
| `present_state.md` | What is true now |
| `agent.md` | How agents should continue work |
| `architecture.md` | Target shell, tokens, migration phases |

---

## Known debt (remaining)

- Workers/dialogs still inside `desktop_app.py` (Phase B extract)  
- Auth artifacts may still sit locally — enforced via `.gitignore` (do not force-add)  
- Auto-pilot still ignores Publish scheduler/playlist options  
- Portal SPA styling not yet aligned to Spectrum shell  
- Production hardening of private cloud (real MoR webhooks, Google OAuth verification, hosted web) still ahead  

---

## How to run (end users)

| Step | File |
|------|------|
| First time (source) | Double-click `SETUP.bat` |
| First time (release) | `TubeDesk-Setup-x64.exe` after `.\build\build_exe.ps1` with Inno Setup 6 |
| Every day | Installed **TubeDesk**, or source Desktop shortcut / `START.bat` |
| Debug | `START_DEBUG.bat` (console + logs) |
| Build | `build/BUILD_WINDOWS.md` |
| Guide | `START_HERE.txt` |

`Launch_Studio.bat` still works (calls `START.bat`).

**Common failure:** broken `venv` after Python upgrade/uninstall → run `SETUP.bat` again.

---

## Update log

| Date | Change |
|------|--------|
| 2026-03-11 | Initial present-state capture; redesign kickoff |
| 2026-03-11 | Shipped Adobe-like shell: theme, nav rail, Properties, dark default, TubeDesk branding |
| 2026-03-11 | Removed right Properties rail; all controls live in Settings workspace |
| 2026-03-11 | Personalized channel memory + Insights UI + Instructions guide; OAuth video catalogue fetch |
| 2026-03-11 | Insights portal rebuilt: account connect/switch/disconnect, OAuth-accurate catalogue, vidIQ-class UI, no hardcoded channel identity |
| 2026-03-18 | Fixed broken launch (venv pointed at deleted Python 3.10); added SETUP.bat + START.bat + Desktop TubeDesk shortcut |
| 2026-03-18 | **Milestone 1 (Open-Source Hardening):** removed hardcoded Groq keys & personal footer from `config.py`; `.gitignore` + `.env.example`; `channel_memory.example.json` / `client_secrets.example.json`; deleted `desktop_app.py.bak`; renamed `characeter.jpg` → `character.jpg` (typo fallback kept); AGPL-3.0 `LICENSE`, `CONTRIBUTING.md`, OSS `README.md` |
| 2026-03-18 | Docs hygiene: scrubbed personal paths/handles from tracked markdown |
| 2026-03-18 | **Milestone 2 (Hybrid Cloud Mode):** `core/cloud_client.py` + `provider_router.py` + `user_settings.py`; Settings Execution Engine Mode; `ui/cloud_dialogs.py`; status-bar credits; mock server + tests (`tests/test_cloud_mode.py` OK) |
| 2026-03-18 | M2 verification: `cloud_error_signal` → main-thread dialogs; force status-bar credit refresh after Cloud runs |
| 2026-03-18 | **Milestone 3:** public `docs/CLOUD_API_CONTRACT.md`; private `_vidstudio_cloud/` (gitignored) FastAPI starter (superseded) |
| 2026-03-18 | **Cloud platform rewrite:** `_vidstudio_cloud/` → Next.js App Router + Appwrite Cloud + Vercel (SSR `td_session` auth, metered `/api/v1/*`, dashboard, webhooks); `tsc` + `next build` OK |
| 2026-03-18 | Desktop `core/cloud_client.py` aligned 1:1 with Next `/api/v1/*`: `X-TubeDesk-Job`, enhanced status/usage, `credits_charged`, error `code`/`upgrade_url`, 4.2 MB audio guard — no Appwrite imports in desktop |
| 2026-03-18 | Cloud transparency UX: Settings billing banner + pricing + Usage dialog; status-bar key/credits pill; queue pre-flight cost; 16–20 kbps extract with >3.8 MB auto-chunk merge; `/api/v1` client + usage history |
| 2026-03-18 | Pre-split verify: transcribe continuation chunks skip extra RPM after prior chunk settles; idempotency keys include `chunk_index`; docs cover enriched `/v1/account/status`, `/v1/usage`, chunked `/v1/transcribe` |
| 2026-12-18 | **Milestone 4A:** windowless launch, splash, rotating logs, hardware profiler, model manager with streaming `.part` downloads, first-run wizard. Stopped before 4B installer. |
| 2026-12-19 | **Milestone 4B:** frozen-safe paths, portal `--portal-server`, PyInstaller onedir self-check OK. Inno Setup was not installed, so Setup.exe was not compiled on this PC. |
| 2026-12-19 | **4B lean freeze:** dropped unused pandas/pyarrow and Playwright from the default exe. Onedir size 786.8 MB → 577.1 MB. 27/27 tests OK. |
| 2026-12-19 | **Cloud Creator Skills desktop:** `list_skills` / `run_skill` in `core/cloud_client.py`; SEO panel in `ui/cloud_skills_widget.py`; usage Skill column; mock `/v1/skills` + `/v1/skills/run`. Local/BYOK remains default. 29/29 tests OK. `dist\TubeDesk` 577.1 MB; `--self-check` OK. |
| 2026-12-19 | Creator Skills cards now show the billed key / owner / exact credit cost immediately above each **Run Skill** button. Local/BYOK shows one non-pushy Cloud Skills preview card. |
| 2026-12-19 | **Pre-release polish:** Usage dialog Skill column tests cover `skill_slug` and `action` fallback. `.\build\build_exe.ps1` rebuilt `dist\TubeDesk` at 577.1 MB (from ~787 MB). 30/30 tests OK. Appwrite bootstrap now reuses an existing database via `get()` and prints Free-plan recovery steps on 403. Founder still runs live `npm run setup:appwrite`. |
| 2026-12-19 | **TubeDesk rebrand:** desktop/cloud identity, `td_live_` keys, Windows paths/installer, Cloud SEO (metadata, OG image, robots, sitemap, JSON-LD), SEO README, and `docs/GITHUB_SEO_GUIDE.md`. Transition fallbacks keep `VIDSTUDIO_*`, `vs_live_`, `X-VidStudio-Job`, and `vs_session`. |
| 2026-12-19 | **Multi-channel + DPAPI:** per-channel workspaces, `token.dpapi`, 3-mode connect, Publish Pack. 45 tests OK. |
| 2026-12-19 | **Prompt 3:** captions SRT/VTT, offline CTR Preview, local Shorts Cutter. Publish Pack `transcript.txt` extracts dict text/segments and copies captions. 64/64 tests OK. `dist\TubeDesk` 577.2 MB / 1566 files; `--self-check` OK. |
| 2026-12-19 | **Launch blockers:** Cloud admin sessions + Email OTP; Google button off until Console OAuth is ready. Desktop n8n-style channel cards, background nvidia-smi/RAM, `--fresh-profile`, Leak Guard. 71 tests OK. Rebuild leak guard / self-check / fresh-profile OK. |
| 2026-12-19 | **4-pillar hardening:** Cloud CSP/CSRF/SSRF/body caps/DTO leak fix, stateless YouTube `token_binding`, billing verify POST, context-guard wrapping. Desktop localhost bind/CORS, log redaction, path containment, channel-switch job guard. 78 tests OK. Cloud tsc/build OK. |
| 2026-12-26 | **v0.5.0 release:** Locked live Cloud URL (`https://tubedesk-cloud.vercel.app`, trial `/auth`), updated Leak Guard + hygiene test paths, removed legacy `dist\VidStudio\`. 78/78 tests OK. `build_exe.ps1` passed all gates + Inno Setup 6.7.3 → `dist\installer\TubeDesk-Setup-x64.exe` (130.14 MB, SHA256 `61FE5A7114ED634D722A6250F70DC9225D05BF631CEC7342B130DE7DC5C860FD`). |
| 2026-12-27 | **v0.6.0 Creator UX release:** DPAPI BYO key vault (Groq/Gemini/OpenAI), Channel DNA v2 + `✨ Optimize Profile with AI`, AI Key Gate, minimal top bar (`My Channel ▾`, `AI: Ready / Setup Needed`), empty-state Queue + collapsed `Activity Log ▴`, 3-tab Settings, graceful no-AI-key captions-only Queue, universal SEO defaults, and Gemini/OpenAI/DPAPI Leak Guard rules. 87/87 tests OK. `dist\installer\TubeDesk-Setup-x64.exe` (130.18 MB, SHA256 `E99B202AC1253178F040650323E92C8B1E61AF1428FC915DBF87F9D69353B8C6`). |
| 2026-12-27 | **v0.6.1 frozen launch fix:** Fixed `ModuleNotFoundError: No module named 'core.bundle_loader'` via recursive `core`/`ui`/`portal` discovery in `build/tubedesk.spec`; upgraded `--self-check` to import 49 modules, resolve `core.__all__`, and boot `DesktopMainWindow` offscreen (`GUI_BOOT=OK`). 88/88 tests OK. `dist\installer\TubeDesk-Setup-x64.exe` (130.19 MB, SHA256 `9E5786FB7ABA226EFC900649926F1F6EE9DB19B303CCD9AAD32113BDAB059647`). |
