# TubeDesk Desktop — Current Status Handoff

> **Single source of truth** for continuing work on the open-source **TubeDesk Desktop** repository.
> Last verified from disk: **2026-12-27**
> Visibility: **PUBLIC-SAFE** — contains zero secrets, zero private SaaS internals, and zero personal filesystem paths.

---

## 1. Project Identity & Open-Core Architecture

| Item | Value |
|------|-------|
| Product | **TubeDesk Desktop** (`tubedesk-desktop`) |
| Type | Native Windows desktop studio (PyQt6) + local FastAPI Insights Portal |
| License | **AGPL-3.0** (`LICENSE`) |
| Version | `APP_VERSION = "0.7.1"` (overridable via `TUBEDESK_VERSION` / `VIDSTUDIO_VERSION`) |
| Installed Data Root | `%LOCALAPPDATA%\TubeDesk` (frozen exe) or repo root (source dev) |
| Default Execution Mode | `local_byok` (free, local Whisper GPU/CPU + creator's Groq API key) |
| Optional Hybrid Mode | `tubedesk_cloud` via public HTTP contract (`docs/CLOUD_API_CONTRACT.md`) |
| Cloud API Default | `https://tubedesk-cloud.vercel.app` (trial/signup default: `https://tubedesk-cloud.vercel.app/auth`; API key prefix `td_live_…`; legacy `VIDSTUDIO_*` / `vs_live_…` / `X-VidStudio-Job` kept as transition fallbacks) |

### Strict Open-Core Boundary Rules
- **Public desktop only:** This repository never imports from or bundles any private cloud backend code.
- **No embedded secrets:** Desktop never ships `GOOGLE_CLIENT_SECRET`, API keys, OAuth tokens, or personal channel data.
- **Contract-only integration:** All optional Cloud interactions (transcribe, SEO, thumbnails, Creator Skills, account status, usage, YouTube OAuth broker) follow [`docs/CLOUD_API_CONTRACT.md`](docs/CLOUD_API_CONTRACT.md).
- **No fake brand identity:** Channel identity comes exclusively from user OAuth and per-channel `channel_memory.json`.

---

## 2. Verified Current Codebase Map

### Entry, Launch & Configuration
- `main.py` — `multiprocessing.freeze_support()`, `--fresh-profile <dir>` (must run before `config` import), `--portal-server`, `--self-check`, splash + GUI launch, Streamlit fallback bound to `127.0.0.1`
- `config.py` — paths via `core/app_paths.py`, `APP_VERSION`, Whisper/Groq/Cloud defaults, intro trigger phrases (Bangla/Banglish), YouTube scopes — no hardcoded API keys
- `SETUP.bat`, `START.bat`, `START_DEBUG.bat`, `Launch_Studio.bat`, `START_HERE.txt`, `requirements.txt`
- `create_desktop_shortcut.py`, `create_shortcut.ps1`
- Templates: `.env.example`, `client_secrets.example.json`, `data/channel_memory.example.json`, `data/description_footer.example.txt`

### `core/` (37 modules)
| Area | Modules |
|------|---------|
| Paths, Logging & Process | `app_paths.py`, `app_logging.py`, `log_redact.py`, `path_guard.py`, `win_process.py`, `system_monitor.py` |
| Hardware, System & Models | `hardware_profiler.py`, `system_detector.py`, `model_manager.py`, `runtime_models.py`, `ollama_client.py` (loopback-only local LLM), `language_support.py` (global Whisper/LLM compatibility matrix) |
| Security & Isolation | `secret_store.py` (Windows DPAPI), `channel_workspace.py`, `context_guard.py`, `ai_gate.py` (DPAPI BYO key vault + Groq/Gemini/OpenAI/Ollama + Image API keys) |
| YouTube & Publishing | `youtube_oauth.py` (`CloudBrokerCredentials`), `youtube_uploader.py`, `publish_pack.py`, `chapter_validator.py`, `channel_memory.py`, `channel_dna.py` |
| Media & Creator Pipeline | `transcriber.py`, `seo_generator.py`, `file_manager.py`, `bundle_loader.py`, `image_generator.py`, `browser_session.py` (native Chrome/Edge sign-in + honest DOM verification + profile lock guard), `chatgpt_thumbnail.py`, `gemini_thumbnail.py`, `video_editor.py`, `subtitle_exporter.py`, `shorts_cutter.py` |
| Hybrid Cloud & Settings | `cloud_client.py`, `cloud_browser_auth.py` (ephemeral `127.0.0.1` 1-click browser login), `provider_router.py`, `user_settings.py` |

### `ui/` (22 modules)
- `icons.py` — Embedded Lucide-style SVG icon library (`PyQt6.QtSvg.QSvgRenderer`, 2× HiDPI cached, Dark/Light auto-tinted)
- `theme.py` — Spectrum dark/light design tokens & QSS (incl. `DWMWA_CAPTION_COLOR` / `DWMWA_TEXT_COLOR` BGR `COLORREF` titlebars for Win 10/11, `style_dialog()`, `QToolButton#navBtn`, AI pill, channel switcher, drop zone, 3-tab Settings, Activity Log, wizard step cards)
- `shell.py` — Minimal top bar (`tubedesk_icon.png` brand badge, SVG-tinted `AI: Ready / Setup Needed`, `My Channel ▾`, `?`, theme), 6-item left `QToolButton` SVG icon nav rail (`Queue`, `SEO`, `Publish`, `Models`, `Insights`, `Settings`), clean status bar
- `account_plan_card.py` — Unified TubeDesk Cloud `Account & Plan` card (1-click browser login, Trial 100-credit progress bar, Paid usage breakdown analytics + recent runs, collapsed manual key fallback)
- `models_hub_view.py` — Local AI Hub (`Models` tab): System & Dependency Check, Live Running Models + VRAM/RAM bars + Stop/Unload/Stop All, Ollama 8B+ Manager, and 5-column Whisper model table
- `thumbnail_engine_card.py` — Transparent 3-Mode Thumbnail Engine card (Visible Browser `headless=False` + 4-step live badges · Fast Image API with encrypted DPAPI keys · Local ComfyUI / SD Forge)
- `views.py` — Empty-state Queue + collapsed Activity Log, SEO with `✨ Optimize Video`, Publish, Insights, 3-tab Settings (`Channel DNA` · `AI && Connections` · `Advanced`)
- `channel_dna_widget.py` — Set-once Channel DNA form + `✨ Optimize Profile with AI` + `VideoOptimizeWorker`
- `ai_connect_dialog.py` — "Connect AI in 30 Seconds" 2-card modal + `ensure_ai_ready()` gate
- `queue_empty_state.py` — Centered Drag & Drop Video Card (cobalt drag-over highlight + DPI-safe unclipped headline + SVG icons) + interactive 2×2 **Studio Quick Start Launchpad** (4 live clickable cards, `X of 4 Ready` / `All Set — Ready to Create!`, `4px` progress bar, smart next-step highlight, persisted Hide/Show toggle) + `CollapsibleActivityLog`
- `desktop_app.py` — Main window orchestration, QThread workers, thin signal wiring (**monolith pending Phase B extraction**)
- `youtube_connect_dialog.py` — 3-choice YouTube connect modal (Work Offline · 1-Click Cloud · 4-Step Visual Google App Wizard with JSON drop zone & Private-only callout)
- `ctr_preview_dialog.py` — Offline Dark/Light YouTube feed CTR previewer
- `shorts_cutter_widget.py` — 9:16 FFmpeg Shorts Cutter dialog + worker
- `cloud_skills_widget.py` — SEO Cloud Creator Skills panel (gated through `ensure_ai_ready`)
- `cloud_dialogs.py` — 401/402/429 upgrade prompts & usage ledger
- `setup_wizard.py` (includes optional Channel DNA step), `model_manager_widget.py`, `splash.py`, `hw_scan.py`, `help_guide.py`
- `app.py` — legacy Streamlit fallback (partial feature set)

### `portal/` (Local FastAPI SPA at `http://127.0.0.1:8000` — Live-Synced with Desktop)
- `portal/server.py` — Threadpool (`def`) REST API, strict local-origin CSRF guard (`Sec-Fetch-Site: cross-site`, `Origin: null`, foreign `Origin`/`Referer` → `403`), `no-store, private` across `/`, `/static/*`, and `/api/*`, secret-redacted structured error codes (`ai_not_configured`, `ollama_stopped`, `insufficient_credits`, `cloud_auth_error`, `browser_profile_locked`, `browser_signin_required`), `/brand/icon.png` & `/favicon.ico`, zero-secret `/api/status`, two-way `/api/dna`, `/api/dna/optimize`, `/api/workspaces`, `/api/workspaces/switch`, safe offline `_sync_channel_memory()`, and live 3-mode `POST /api/thumbnails/generate` + `safe_child` preview route
- `portal/youtube_analytics.py`, `portal/ai_strategist.py` (stateless per-request router across Ollama / DPAPI BYO / TubeDesk Cloud skills, global zero-bias prompts, normalized `hot_topics` / `viral_ideas` / script / prompt schemas)
- `portal/templates/index.html`, `portal/static/css/portal.css`, `portal/static/js/portal.js` (new brand logo/favicon, topbar live AI Engine pill + workspace switcher, editable `Channel DNA` tab, dynamic `GLOBAL_LANGUAGES` dropdowns, 3-mode Thumbnail generator + preview, inline AI/credits/lock callout banner)

### `build/` & `docs/`
- `build/tubedesk.spec` — Lean PyInstaller onedir spec (recursively discovers all `core`, `ui` except `ui.app`, and `portal` modules into `hiddenimports` so PEP 562 lazy imports are never dropped; excludes `torch`, `streamlit`, `pandas`, `pyarrow`, `playwright`, unused Qt modules; optional CUDA via `TUBEDESK_BUNDLE_CUDA=1`)
- `build/tubedesk_installer.iss` — Per-user Inno Setup 6 installer (`TubeDesk-Setup-x64.exe`, `PrivilegesRequired=lowest`, optional user-data cleanup on uninstall)
- `build/build_exe.ps1` — Full pipeline: version read → PyInstaller → Leak Guard → `--self-check` → `--fresh-profile` check → Inno Setup `ISCC.exe`
- `build/scan_release.py` — Leak Guard scanner failing builds on personal files, forbidden directories, secret regexes, or local founder strings
- `build/BUILD_WINDOWS.md`
- `docs/CLOUD_API_CONTRACT.md` — Public HTTP contract for Cloud mode
- `docs/GITHUB_SEO_GUIDE.md` — Repo name, About text, 18 topics, Release `v0.5.0` template, social preview checklist

### `tests/` (135 unit tests across 16 files + `mock_cloud_server.py`)
| Test File | Tests | Coverage |
|-----------|-------|----------|
| `tests/test_context_guard.py` | 3 | Model-aware context budgeting (Ollama 7B/8B vs Groq vs Gemini), v2 Channel DNA protection on 100k-char transcripts, 5-tag prompt-injection breakout neutralization |
| `tests/test_cloud_mode.py` | 12 | Hybrid mode routing, Cloud client, Creator Skills, usage attribution |
| `tests/test_creator_features.py` | 19 | SRT/VTT captions, CTR Preview, 9:16 Shorts Cutter, Publish Pack |
| `tests/test_creator_ux_and_dna.py` | 9 | Multi-provider key redaction/Leak Guard, DPAPI BYO vault, Channel DNA isolation & v1 upgrade, universal defaults, mock `/v1/channel/optimize-profile` + 404 fallback, empty state/collapsed log/no-jargon launch |
| `tests/test_desktop_4a_smoke.py` | 4 | Launch splash, wizard, smoke checks |
| `tests/test_frozen_paths.py` | 6 | Frozen vs dev `BUNDLE_ROOT` / `USER_DATA_ROOT` isolation |
| `tests/test_global_language_and_browser.py` | 13 | Non-Latin script preservation (`hi`/`ar`/`ja`/`ko`/`zh`/`ru`/`tr`/`ur`/`auto`), Bengali hallucination filtering, Whisper/LLM compatibility matrix, honest browser session state, profile lock guard, strict DOM checks, ModelsHub/ThumbnailEngineCard/SetupWizard/ModelManager UI states |
| `tests/test_hardening.py` | 7 | Log redaction, path guard, context guard, token binding, localhost CORS/bind, channel-switch guard |
| `tests/test_hardware_and_models.py` | 8 | Hardware profiler & model manager downloads |
| `tests/test_multi_channel_and_security.py` | 15 | Per-channel workspaces, DPAPI storage, 3-mode OAuth, Publish Pack |
| `tests/test_phase1_visual_ux.py` | 5 | AST unescaped `&` guard across `ui/*.py`, SVG icons dark/light 2× DPR, BGR `COLORREF` helper, 5-col Whisper table / `groq_model_combo` placement / `QToolButton` nav icons, 4-step YouTube wizard + Private-only note |
| `tests/test_phase2_models_and_thumbnails.py` | 10 | Loopback-only Ollama HTTP client (tags/ps/pull/cancel/warm/unload/delete/chat), SEO & DNA Ollama integration, SystemDetector, Whisper runtime unload registry, Fal.ai redaction/DPAPI/Leak Guard, 3-mode thumbnail routing, Option A spec check, 6-item nav UI smoke |
| `tests/test_phase3_cloud_auth_and_analytics.py` | 5 | Loopback 1-click browser login happy path + replay 410 + state mismatch + HTTPS guard, usage breakdown analytics, `AccountPlanCard` trial/paid states, brand icon assets |
| `tests/test_portal_sync.py` | 7 | Portal live AI switching (unconfigured/Ollama/BYO/Cloud/`402`/`401`), 3-mode thumbnail gen + `409` lock + `401` sign-in + `safe_child` preview, two-way DNA v2 + offline preservation, zero secret leakage in `/api/status`, strict CSRF guard + `no-store`, brand icons & spec check, `hot_topics` |
| `tests/test_quick_start_launchpad.py` | 3 | 0/4→4/4 status transitions, smart next-step highlight, Hide/Show toggle persistence, drag-over highlight, Dark/Light theme & zero jargon |
| `tests/test_release_hygiene.py` | 8 | Leak Guard (incl. `browser_profiles/`), `.gitignore`, `--fresh-profile`, `nvidia-smi` parser, clean connect dialog labels |

---

## 3. Completed Milestones & Verified Capabilities

1. **Multi-Channel Workspaces & DPAPI Encryption** — Per-channel isolation under `channels/<channel_id>/` with Windows DPAPI-encrypted `token.dpapi` (`core/secret_store.py`), `data/active_channel.json`, legacy single-channel migration, and workspace-scoped intro/character/memory/footer files.
2. **n8n-Style 3-Card Connect UI** — `ui/youtube_connect_dialog.py` presents **Work Offline**, **Connect Your Own Google App**, and **1-Click Connect via TubeDesk Cloud** (with saved-channel Switch/Remove). Zero internal enum strings appear in UI labels. Cloud OAuth persists and sends permanent `token_binding` on refresh/revoke.
3. **Creator Captions, CTR Previewer & 9:16 Shorts Cutter** — Every processed video writes `captions.srt` and `captions.vtt` (ISO/BCP-47 normalized); optional YouTube caption upload stays OFF by default (400 quota / `youtube.force-ssl`). Offline Dark/Light YouTube feed CTR Previewer supports Apply Title. Local FFmpeg Shorts Cutter dialog cuts 9:16 blur-pad or center-crop clips with optional burn-in, cancel-safe Windows cleanup, and >60s / >180s flags (without blocking export).
4. **Cloud Hybrid Mode & Creator Skills** — Settings toggle between Local/BYOK and TubeDesk Cloud (`td_live_…`), enriched status/usage dialogs, >3.8 MB auto-chunked audio transcription, and SEO Cloud Creator Skills panel (`ui/cloud_skills_widget.py`).
5. **Hardening, Observability & Lean Packaging** — Windowless `pythonw` launch, splash, rotating `logs/tubedesk.log` with secret redaction (`core/log_redact.py`), background `nvidia-smi` + RAM HUD, `core/context_guard.py` (tag-breakout neutralization + transcript budgeting for local/portal LLM calls), `core/path_guard.py`, `127.0.0.1`-only local servers/CORS, channel-switch active-job guard (`_guard_active_jobs`), zero `shell=True` calls (verified 0 hits across `main.py`, `core/`, `ui/`, `portal/`), `--fresh-profile <dir>` isolation, Leak Guard (`build/scan_release.py`), and lean 577.2 MB PyInstaller onedir build (`dist/TubeDesk/TubeDesk.exe`).

6. **Creator-First UX Redesign (`v0.6.0` — Built & Verified):**
   - Set-once **Channel DNA** (`core/channel_dna.py`, `ui/channel_dna_widget.py`) persisted per workspace in `channel_memory.json` (v2) with `✨ Optimize Profile with AI` (`POST /api/v1/channel/optimize-profile` contract + graceful 404 fallback + BYO Groq/Gemini/OpenAI support).
   - **AI Key Gate & DPAPI BYO Vault** (`core/ai_gate.py`, `ui/ai_connect_dialog.py`): zero default keys; BYO keys encrypted in `data/ai_keys.dpapi`; Gemini (`AIza...`) and OpenAI (`sk-...`) redaction/Leak Guard rules added.
   - **Graceful No-AI-Key Queue Run:** local Whisper `.srt`/`.vtt` captions, Intro Merge, and bundle export succeed cleanly without any AI key and show `"Captions ready · Click ✨ Optimize Video to generate AI SEO"`.
   - **Decluttered Shell & Progressive Disclosure:** minimal top bar (`AI: Ready / Setup Needed`, `My Channel ▾` dropdown, `?`, theme), empty-state Queue drop card + 3-step checklist, collapsed `Activity Log ▴`, `✨ Optimize Video` button on Queue & SEO, 3-tab Settings (`Channel DNA` · `AI && Connections` · `Advanced`), simplified 2-choice YouTube connect modal with collapsed Advanced Google App card, and universal niche-agnostic SEO/memory defaults.

7. **Phase 1 Visual Polish, SVG Icons & 4-Step YouTube Wizard (In Working Tree — Pending Visual Check):**
   - Added `ui/icons.py` (embedded Lucide-style SVGs via `PyQt6.QtSvg`, 2× DPR cached, Dark/Light auto-tinted); added `"PyQt6.QtSvg"` to `build/tubedesk.spec` and `main.py --self-check`.
   - Upgraded left nav rail (`ui/shell.py`) to `QToolButton` with crisp 20×20 vector icons and live Dark/Light re-tinting across top bar and empty state.
   - Fixed all 13 Qt `&` → `&&` mnemonic bugs across `ui/` and added an AST regression guard in `tests/test_phase1_visual_ux.py`.
   - Fixed clipped empty-state headline in `ui/queue_empty_state.py`.
   - Fixed pale-yellow Windows 11 dialog titlebars via `_hex_to_colorref` (BGR `COLORREF`) + safe `DWMWA_CAPTION_COLOR`/`DWMWA_TEXT_COLOR`/`DWMWA_BORDER_COLOR` (`35`/`36`/`34`) and `style_dialog()` applied across all dialogs (incl. light/dark adaptive `help_guide.py` and Spectrum-styled `SmartAutoSchedulerDialog`).
   - Moved `groq_model_combo` out of `Local Transcription (Whisper Engine)` to AI Provider card, refactored Whisper model table to 5 clean columns (no duplicate `Installed`, no `HF cache`), humanized Whisper processor/memory dropdowns (`itemData` preserved), and scrubbed remaining jargon in `ui/cloud_dialogs.py` and `ui/views.py`.
   - Upgraded `ui/youtube_connect_dialog.py` with the 4-Step Visual Google App Wizard (clickable Console/API/Credentials links, `.json` drag-and-drop zone, and Private-only upload callout).

8. **Phase 2 Local AI Hub (`Models` Tab), First-Class Ollama & 3-Mode Thumbnail Engine (In Working Tree — Pending Review):**
   - Added loopback-only `core/ollama_client.py` (`127.0.0.1:11434`, zero `shell=True`, `windows_no_window_kwargs()`): tags/ps/pull+cancel/delete/warm-up/unload (`keep_alive=0`)/start/stop/chat JSON, integrated across `core/ai_gate.py`, `core/seo_generator.py`, `core/channel_dna.py`, and `ui/ai_connect_dialog.py`.
   - Added `core/runtime_models.py` (Whisper unload registry hooked into `core/transcriber.py`) and `core/system_detector.py` (FFmpeg, GPU/CUDA, Ollama, Chrome/Edge/Playwright, ComfyUI/SD Forge loopback probes).
   - Added `Models` to the left SVG nav rail (6 items: `Queue`, `SEO`, `Publish`, `Models`, `Insights`, `Settings`) backed by `ui/models_hub_view.py` (System Check, Live Running Models + VRAM/RAM bars + Stop/Unload/Stop All, Curated 8B+ Ollama Manager + custom pulled dropdown, and Whisper 5-col table).
   - Added transparent 3-Mode `ui/thumbnail_engine_card.py` in `Settings → AI && Connections` with visible browser mode (`headless=False`, `channel="chrome"` → `"msedge"`, live 4-step progress strip), Fast Image API (Cloud or encrypted Fal.ai/Gemini/OpenAI keys in `data/ai_keys.dpapi` + Fal.ai redaction/Leak Guard), and Local Image Engine (ComfyUI `127.0.0.1:8188` / SD Forge `127.0.0.1:7860`).
   - Updated `build/tubedesk.spec` for Option A: bundles lightweight `playwright` driver via `collect_data_files("playwright")` while filtering out `ms-playwright` / `chromium-` browser binaries and raw `assets/brand/` source PNGs.

9. **Phase 3 — `v0.7.0` 1-Click Cloud Browser Login, Unified Account/Plan Card & Brand Logo (Built & Tagged Locally):**
   - Added pure-Python `core/cloud_browser_auth.py` (`127.0.0.1:0` ephemeral callback, cryptographic `state`, `hmac.compare_digest`, 180s timeout, guaranteed socket close, redeems single-use code via `POST /api/auth/desktop-redeem` — zero raw keys in URLs).
   - Added `ui/account_plan_card.py` consolidating Cloud auth & analytics into ONE card in `Settings → AI && Connections` (1-click sign-in, Trial 100-credit progress bar, Paid usage breakdown by SEO/Thumbnails/Transcription/Skills/Profile Optimize + recent runs, collapsed manual key fallback).
   - Wired inline 1-click Cloud browser login into `ui/youtube_connect_dialog.py` Card 2 and `ui/ai_connect_dialog.py` Card 2.
   - Regenerated multi-resolution `assets/tubedesk.ico` (`16–256px`) and `assets/tubedesk_icon.png` (`256×256`), wired into the top bar brand badge (`ui/shell.py`), window icon, and installer icon.
   - Documented `/desktop-auth` endpoints in `docs/CLOUD_API_CONTRACT.md` and mocked single-use redemption + replay `410` in `tests/mock_cloud_server.py`.

10. **Global Product Upgrade — `v0.7.1` (Built, Verified & Tagged Locally):**
    - **Privacy & Leak Guard:** Added `browser_profiles/` to `.gitignore`, `FORBIDDEN_DIR_PARTS` in `build/scan_release.py`, and regression coverage in `tests/test_release_hygiene.py`.
    - **Global Language Engine & Non-Latin Transcriber Fix:** Created `core/language_support.py` (17 global languages, Whisper accuracy tiers, Meta Llama 3.1 8-lang / Alibaba Qwen 2.5 29+-lang / Google Gemma 3 140+-lang rules). Fixed `core/transcriber.py` so Devanagari, Arabic, Japanese, Korean, Chinese, Cyrillic, Turkish, Urdu, and Auto-Detect preserve native Unicode scripts intact (Bengali hallucination filter scoped strictly to `bn`), and switched `transcribe()` defaults from `"bn"` to `None`/`"auto"`.
    - **Zero-Bias Scrub:** Updated `core/model_manager.py`, `ui/model_manager_widget.py` (`Speed & Accuracy` column), `core/ollama_client.py` (`29+ languages` / `140+ languages`), `core/channel_dna.py`, `core/channel_memory.py` (global script auto-detection), `ui/cloud_skills_widget.py`, `portal/ai_strategist.py`, `README.md`, and `docs/GITHUB_SEO_GUIDE.md`.
    - **Honest Persistent Browser Sessions & Bulletproof Thumbnails:** Created `core/browser_session.py` (two-stage native Chrome→Edge sign-in with zero automation flags, honest `verified + Cookies` session status, strict authenticated DOM checks, `BrowserProfileLockedError` friendly guard). Updated `core/gemini_thumbnail.py` (removed duplicate `_wait_and_download_image`, lazy profile path, updated selectors, Channel-DNA-aware neutral prompt, mid-run login recovery), `core/chatgpt_thumbnail.py` (fixed guest-mode false positive, lazy profile path, removed `@createimage` & hardcoded presenter prompt, mid-run login recovery), and `core/image_generator.py` (uses `browser_profile_dir()`, returns immediately on locked profile).
    - **UI Polish & Compatibility Hints:** Fixed clipped `QGroupBox` titles (`ui/theme.py`), added live Gemini/ChatGPT session badges + `Sign in` / `Verify Session` / `Test Thumbnail` in `ui/thumbnail_engine_card.py`, humanized `groq_model_combo` (`itemData` preserved), wired `_sync_ollama_row_buttons()` + `Check / Sign In` + compatibility hints in `ui/models_hub_view.py`, added editable global language combos + live hints in `ui/channel_dna_widget.py` and `ui/setup_wizard.py` (plus clean installed-model state hiding `btn_dl` and removing raw `int8_float16`), and added `core.browser_session` & `core.language_support` to `main.py --self-check`.
    - **Clean Test Hygiene:** Fixed `ResourceWarning` unclosed file handle in `tests/test_phase3_cloud_auth_and_analytics.py`.

11. **Insights Portal Live Sync (Bundled & Verified in `v0.7.1`):**
    - Replaced startup-cached `AIStrategist` singleton with per-request routing across **Local Ollama**, **DPAPI BYO (`groq`/`gemini`/`openai`)**, and **TubeDesk Cloud** (`run_skill` + structured `402`/`401`/`429` handling), plus `AINotConfiguredError` (`503`).
    - Hardened `portal/server.py` with strict local-origin CSRF guard (`Sec-Fetch-Site: cross-site`, `Origin: null`, foreign `Origin`/`Referer` → `403`), `Cache-Control: no-store, private` on `/`, `/static/*`, and `/api/*`, secret redaction via `redact_secrets()`, and threadpool (`def`) handlers for all blocking I/O.
    - Added `/brand/icon.png`, `/favicon.ico`, zero-secret `/api/status`, two-way `/api/dna` & `/api/dna/optimize`, `/api/workspaces` & `/api/workspaces/switch`, safe offline `_sync_channel_memory()`, live 3-mode `POST /api/thumbnails/generate` + `safe_child` preview, atomic `.tmp`→`fsync`→`os.replace` writes in `core/channel_memory.py` & `core/channel_dna.py`, and external-change reload on `WindowActivate` in `ui/channel_dna_widget.py` / `ui/desktop_app.py`.
    - Updated Portal HTML/CSS/JS with the new brand logo/favicon, topbar AI status pill & workspace switcher, editable `Channel DNA` tab, dynamic `GLOBAL_LANGUAGES`, fixed Trend Radar `hot_topics`, inline AI/credits/lock callout banner, and full jargon scrub.

12. **Interactive Studio Quick Start Launchpad (`v0.7.1` Final Polish):**
    - Replaced the static 3-step Queue strip in `ui/queue_empty_state.py` with a scroll-safe, Dark/Light-adaptive 2×2 **Quick Start Launchpad** featuring live status pills (`X of 4 Ready` / `All Set — Ready to Create!`), `4px` progress bar (cobalt → emerald), persisted Hide/Show toggle (`quick_start_hidden` in `core/user_settings.py`), smart next-step highlight (`Set up →`), tactile drag-over border highlight (`dragActive`), and live auto-refresh on boot, Queue switch, WindowActivate, and Whisper download completion.

---

## 4. Non-Negotiable Engineering, Security & UI Guardrails

- **Theme:** Dark Spectrum charcoal (`#1d1d1d` / `#262626` / `#2c2c2c`) + `#1473e6` accent. Light toggle remains supported. No purple SaaS gradients.
- **Navigation Layout:** Left icon rail with 6 workspaces (`Queue`, `SEO`, `Publish`, `Models`, `Insights`, `Settings`). **No right Properties rail** — engine/API controls live in `Settings`, local models & system checks live in `Models`. Shorts Cutter stays a dialog; CTR Preview lives on the SEO toolbar and Settings thumbnail card.
- **Keep `ui/desktop_app.py` thin:** Do not grow the 3,297-line monolith; extract new dialogs/workers into dedicated modules. Preserve existing widget attribute names unless every reference is updated.
- **Windows Subprocess Discipline:** Always use `windows_no_window_kwargs()` on Windows subprocesses. Never use `shell=True`. Keep FFmpeg, OAuth flows, and hardware polling off the GUI thread.
- **Loopback Only:** FastAPI portal, YouTube OAuth loopback callback, and Streamlit fallback must bind strictly to `127.0.0.1`. Keep portal CORS restricted to localhost origins.
- **Context & Workspace Isolation:** Always read active channel memory via `get_channel_memory_store()` (never a stale import-time path). Wrap local/portal LLM inputs with `core/context_guard.py`. Keep Cloud API payloads plain/unwrapped (Cloud wraps server-side).
- **Zero Secret Leaks:** Never read, print, commit, or bundle `.env`, `client_secrets.json`, `*.dpapi`, `youtube_token.json`, `data/channel_memory.json`, `data/user_settings.json`, or API keys. Keep internal enums (`publish_pack`, `byo_oauth`, `cloud_oauth`) out of UI text.
- **Release Gate:** Always run `build/scan_release.py` (Leak Guard) and `TubeDesk.exe --self-check` before publishing any release artifact.

---

## 5. Git, Build & Deployment Status

| Item | Verified Status |
|------|-----------------|
| Git Branch | `main` (`v0.7.1` committed & tagged locally — ready to test & push) |
| Latest Base Commit | `38b646d` (`v0.6.0`, on remote) → superseded by local `v0.6.1`, `v0.7.0` & `v0.7.1` |
| Git Remote / Tags | Public `origin` configured (`v0.5.0`, `v0.6.0` on remote); annotated tags `v0.7.0`, `v0.7.1` created locally (not yet pushed) |
| Unit Tests | **132 / 132 passed** (`0` failures, `0` errors, `0` skipped, `0` warnings — 16.8s, incl. Quick Start Launchpad + Portal Sync + Global Language/Browser + Phase 1/2/3 + AST `&` guard) |
| Onedir Build | `dist\TubeDesk\TubeDesk.exe` **present** (`687.45 MB`, `1,698` files; portal templates/static & brand icons verified; lightweight Playwright driver `129` files, `0` Chromium/`ms-playwright`, `0` raw `assets/brand/` PNGs, `0` `browser_profiles/` files) |
| Leak Guard & Self-Checks | `LEAK GUARD OK` (`0` hits) · frozen `--self-check` OK (`QtSvg` + `playwright` + `core.browser_session` + `core.language_support` + `GUI_BOOT=OK`) · frozen `--fresh-profile` isolation OK (`GUI_BOOT=OK`) |
| Installer (`TubeDesk-Setup-x64.exe`) | **COMPILED (`v0.7.1`)** — `dist\installer\TubeDesk-Setup-x64.exe` (**157.57 MB**, `165,228,073` bytes) |
| Installer SHA256 | `592D5C069A8866D0CF2739070AEBF8BC9BC80BE0619F2776FA1E7AC3523DB68F` |
| Inno Setup 6 (`ISCC.exe`) | Inno Setup 6.7.3 at `%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe` (detected automatically by `build\build_exe.ps1`) |
| `.env.example` Keys | `GROQ_API_KEY`, `GROQ_FALLBACK_KEY`, `GROQ_MODEL`, `WHISPER_MODEL`, `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE`, `TUBEDESK_API_KEY`, `TUBEDESK_CLOUD_URL`, `TUBEDESK_EXECUTION_MODE`, `TUBEDESK_TRIAL_URL` |

### Known Doc-vs-Disk Drift (Cleanup Backlog)
- Older living docs (`agent.md`, parts of `current_state.md`) still mention `ISCC.exe` missing or older legacy directory names.
- `build/scan_release.py` and `tests/test_release_hygiene.py` were updated on 2026-12-26 to check sibling Cloud `.env.local` needles (if present) without importing or bundling anything.
- Legacy `dist\VidStudio\` directory has been removed.

---

## 6. Exact Next Actions Queue

1. [x] **Lock Live Cloud URL:** Updated defaults in `config.py`, `core/cloud_client.py`, `core/user_settings.py`, `ui/cloud_dialogs.py`, `ui/cloud_skills_widget.py`, `ui/desktop_app.py`, `.env.example`, `README.md`, `docs/GITHUB_SEO_GUIDE.md`, and `docs/CLOUD_API_CONTRACT.md` to `https://tubedesk-cloud.vercel.app` (and `/auth` for trial/signup).
2. [x] **Run Tests & Build Installer:**
   - 78 / 78 unit tests passed (`0` failures, `0` errors, `0` skipped).
   - `.\build\build_exe.ps1` passed PyInstaller, Leak Guard (`LEAK GUARD OK`), `--self-check`, `--fresh-profile`, and Inno Setup 6.7.3 → `dist\installer\TubeDesk-Setup-x64.exe` (**130.14 MB**, SHA256 `61FE5A7114ED634D722A6250F70DC9225D05BF631CEC7342B130DE7DC5C860FD`).
   - Legacy `dist\VidStudio\` removed.
3. [ ] **Test Locally & Publish Public GitHub Release `v0.7.1`:**
   - Install & launch `dist\installer\TubeDesk-Setup-x64.exe` (`v0.7.1`) locally to confirm global 99+ language hints, honest Gemini/ChatGPT session tracking + `Test Thumbnail`, crisp SVG icons, DWM titlebars, `Models` hub, brand icon, and 1-click Cloud browser login.
   - Push `main` and annotated tag `v0.7.1` to `origin`.
   - Publish GitHub Release `v0.7.1` attaching `TubeDesk-Setup-x64.exe` (157.57 MB) and SHA256 `592D5C069A8866D0CF2739070AEBF8BC9BC80BE0619F2776FA1E7AC3523DB68F`.
4. **Post-Launch Backlog:**
   - Phase B: Extract `ProcessingWorker`, `YouTubeAuthWorker`, `YouTubeUploadWorker`, and dialogs out of `ui/desktop_app.py`.
   - Wire Auto-Pilot to Publish scheduler/playlist options.
   - Align Insights Portal SPA styling with Spectrum tokens and clean up stale `_vidstudio_cloud/` references in docs/scripts.

---

## 7. Antigravity Session Operating Protocol

1. **Inspect Before Editing:** Read `current_status.md`, `agent.md`, and `architecture.md`, then verify target source files directly on disk (do not rely solely on older docs).
2. **Verify Every Change:**
   - Tests: `.\venv\Scripts\python.exe -m unittest discover -s tests -v`
   - Packaging / Leak Guard: `.\venv\Scripts\python.exe build\scan_release.py --dist dist\TubeDesk --repo .` and `.\build\build_exe.ps1` for releases.
   - Quick UI smoke check after UI edits: launch app → toggle theme → switch all 5 workspaces → open Connect dialog → check Settings.
3. **Security Hygiene:** Never print or commit `.env` values, OAuth JSON, or tokens. Keep this file strictly public-safe (no private cloud internals or personal paths).
4. **Keep Status Fresh:** Update `current_status.md` (and `present_state.md` on major milestones) after every completed milestone.
