# TubeDesk Desktop — Current Status Handoff

> **Single source of truth** for continuing work on the open-source **TubeDesk Desktop** repository.
> Last verified from disk: **2026-12-26**
> Visibility: **PUBLIC-SAFE** — contains zero secrets, zero private SaaS internals, and zero personal filesystem paths.

---

## 1. Project Identity & Open-Core Architecture

| Item | Value |
|------|-------|
| Product | **TubeDesk Desktop** (`tubedesk-desktop`) |
| Type | Native Windows desktop studio (PyQt6) + local FastAPI Insights Portal |
| License | **AGPL-3.0** (`LICENSE`) |
| Version | `APP_VERSION = "0.6.1"` (overridable via `TUBEDESK_VERSION` / `VIDSTUDIO_VERSION`) |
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

### `core/` (31 modules)
| Area | Modules |
|------|---------|
| Paths, Logging & Process | `app_paths.py`, `app_logging.py`, `log_redact.py`, `path_guard.py`, `win_process.py`, `system_monitor.py` |
| Hardware & Models | `hardware_profiler.py`, `model_manager.py` |
| Security & Isolation | `secret_store.py` (Windows DPAPI), `channel_workspace.py`, `context_guard.py`, `ai_gate.py` (DPAPI BYO key vault + Groq/Gemini/OpenAI test & chat) |
| YouTube & Publishing | `youtube_oauth.py` (`CloudBrokerCredentials`), `youtube_uploader.py`, `publish_pack.py`, `chapter_validator.py`, `channel_memory.py`, `channel_dna.py` |
| Media & Creator Pipeline | `transcriber.py`, `seo_generator.py`, `file_manager.py`, `bundle_loader.py`, `image_generator.py`, `chatgpt_thumbnail.py`, `gemini_thumbnail.py`, `video_editor.py`, `subtitle_exporter.py`, `shorts_cutter.py` |
| Hybrid Cloud & Settings | `cloud_client.py`, `provider_router.py`, `user_settings.py` |

### `ui/` (18 modules)
- `theme.py` — Spectrum dark/light design tokens & QSS (incl. AI pill, channel switcher, drop zone, 3-tab Settings, Activity Log)
- `shell.py` — Minimal top bar (`AI: Ready / Setup Needed`, `My Channel ▾`, `?`, theme), left icon nav rail, clean status bar
- `views.py` — Empty-state Queue + collapsed Activity Log, SEO with `✨ Optimize Video`, Publish, Insights, 3-tab Settings (`Channel DNA` · `AI & Connections` · `Advanced`)
- `channel_dna_widget.py` — Set-once Channel DNA form + `✨ Optimize Profile with AI` + `VideoOptimizeWorker`
- `ai_connect_dialog.py` — "Connect AI in 30 Seconds" 2-card modal + `ensure_ai_ready()` gate
- `queue_empty_state.py` — Centered Drag & Drop Video Card + live 3-step checklist + `CollapsibleActivityLog`
- `desktop_app.py` — Main window orchestration, QThread workers, thin signal wiring (**monolith pending Phase B extraction**)
- `youtube_connect_dialog.py` — Clean 2-choice YouTube connect modal + collapsed Advanced Google App card
- `ctr_preview_dialog.py` — Offline Dark/Light YouTube feed CTR previewer
- `shorts_cutter_widget.py` — 9:16 FFmpeg Shorts Cutter dialog + worker
- `cloud_skills_widget.py` — SEO Cloud Creator Skills panel (gated through `ensure_ai_ready`)
- `cloud_dialogs.py` — 401/402/429 upgrade prompts & usage ledger
- `setup_wizard.py` (includes optional Channel DNA step), `model_manager_widget.py`, `splash.py`, `hw_scan.py`, `help_guide.py`
- `app.py` — legacy Streamlit fallback (partial feature set)

### `portal/` (Local FastAPI SPA at `http://127.0.0.1:8000`)
- `portal/server.py` (400 lines) — REST API + HTML shell, localhost CORS allowlist, per-request active workspace binding, `no-store` asset headers
- `portal/youtube_analytics.py`, `portal/ai_strategist.py`
- `portal/templates/index.html`, `portal/static/css/portal.css`, `portal/static/js/portal.js`

### `build/` & `docs/`
- `build/tubedesk.spec` — Lean PyInstaller onedir spec (recursively discovers all `core`, `ui` except `ui.app`, and `portal` modules into `hiddenimports` so PEP 562 lazy imports are never dropped; excludes `torch`, `streamlit`, `pandas`, `pyarrow`, `playwright`, unused Qt modules; optional CUDA via `TUBEDESK_BUNDLE_CUDA=1`)
- `build/tubedesk_installer.iss` — Per-user Inno Setup 6 installer (`TubeDesk-Setup-x64.exe`, `PrivilegesRequired=lowest`, optional user-data cleanup on uninstall)
- `build/build_exe.ps1` — Full pipeline: version read → PyInstaller → Leak Guard → `--self-check` → `--fresh-profile` check → Inno Setup `ISCC.exe`
- `build/scan_release.py` — Leak Guard scanner failing builds on personal files, forbidden directories, secret regexes, or local founder strings
- `build/BUILD_WINDOWS.md`
- `docs/CLOUD_API_CONTRACT.md` — Public HTTP contract for Cloud mode
- `docs/GITHUB_SEO_GUIDE.md` — Repo name, About text, 18 topics, Release `v0.5.0` template, social preview checklist

### `tests/` (87 unit tests across 9 files + `mock_cloud_server.py`)
| Test File | Tests | Coverage |
|-----------|-------|----------|
| `tests/test_cloud_mode.py` | 12 | Hybrid mode routing, Cloud client, Creator Skills, usage attribution |
| `tests/test_creator_features.py` | 19 | SRT/VTT captions, CTR Preview, 9:16 Shorts Cutter, Publish Pack |
| `tests/test_creator_ux_and_dna.py` | 9 | Multi-provider key redaction/Leak Guard, DPAPI BYO vault, Channel DNA isolation & v1 upgrade, universal defaults, mock `/v1/channel/optimize-profile` + 404 fallback, empty state/collapsed log/no-jargon launch |
| `tests/test_desktop_4a_smoke.py` | 4 | Launch splash, wizard, smoke checks |
| `tests/test_frozen_paths.py` | 6 | Frozen vs dev `BUNDLE_ROOT` / `USER_DATA_ROOT` isolation |
| `tests/test_hardening.py` | 7 | Log redaction, path guard, context guard, token binding, localhost CORS/bind, channel-switch guard |
| `tests/test_hardware_and_models.py` | 8 | Hardware profiler & model manager downloads |
| `tests/test_multi_channel_and_security.py` | 15 | Per-channel workspaces, DPAPI storage, 3-mode OAuth, Publish Pack |
| `tests/test_release_hygiene.py` | 7 | Leak Guard, `.gitignore`, `--fresh-profile`, `nvidia-smi` parser, clean connect dialog labels |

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
   - **Decluttered Shell & Progressive Disclosure:** minimal top bar (`AI: Ready / Setup Needed`, `My Channel ▾` dropdown, `?`, theme), empty-state Queue drop card + 3-step checklist, collapsed `Activity Log ▴`, `✨ Optimize Video` button on Queue & SEO, 3-tab Settings (`Channel DNA` · `AI & Connections` · `Advanced`), simplified 2-choice YouTube connect modal with collapsed Advanced Google App card, and universal niche-agnostic SEO/memory defaults.

---

## 4. Non-Negotiable Engineering, Security & UI Guardrails

- **Theme:** Dark Spectrum charcoal (`#1d1d1d` / `#262626` / `#2c2c2c`) + `#1473e6` accent. Light toggle remains supported. No purple SaaS gradients.
- **Navigation Layout:** Left icon rail fixed to 5 workspaces (`Queue`, `SEO`, `Publish`, `Insights`, `Settings`). **No right Properties rail** — engine/API controls live in `Settings`. Shorts Cutter stays a dialog; CTR Preview lives on the SEO toolbar and Settings thumbnail card.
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
| Git Branch | `main` (`v0.6.1` hotfix committed & tagged locally — ready to test & push) |
| Latest Base Commit | `38b646d` (`v0.6.0`, already pushed) → superseded by local `v0.6.1` hotfix commit |
| Git Remote / Tags | Public `origin` configured (`v0.5.0`, `v0.6.0` on remote); annotated tag `v0.6.1` created locally (not yet pushed) |
| Unit Tests | **88 / 88 passed** (`0` failures, `0` errors, `0` skipped — 11.7s, incl. recursive spec discovery + full GUI self-check test) |
| Onedir Build | `dist\TubeDesk\TubeDesk.exe` **present** (577.2 MB, 1,566 files; legacy `dist\VidStudio\` removed) |
| Leak Guard & Self-Checks | `LEAK GUARD OK` (`0` hits) · frozen `--self-check` OK (**49 modules + `core.__all__` + `GUI_BOOT=OK`**) · frozen `--fresh-profile` isolation OK |
| Installer (`TubeDesk-Setup-x64.exe`) | **COMPILED (`v0.6.1`)** — `dist\installer\TubeDesk-Setup-x64.exe` (**130.19 MB**, `136,510,415` bytes) |
| Installer SHA256 | `9E5786FB7ABA226EFC900649926F1F6EE9DB19B303CCD9AAD32113BDAB059647` |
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
3. [ ] **Test Locally & Publish Public GitHub Release `v0.6.1`:**
   - Install & launch `dist\installer\TubeDesk-Setup-x64.exe` (`v0.6.1`) locally to confirm clean startup.
   - Push `main` and annotated tag `v0.6.1` to `origin`.
   - Publish GitHub Release `v0.6.1` attaching `TubeDesk-Setup-x64.exe` (130.19 MB) and SHA256 `9E5786FB7ABA226EFC900649926F1F6EE9DB19B303CCD9AAD32113BDAB059647`.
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
