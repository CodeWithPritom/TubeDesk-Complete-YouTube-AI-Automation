# Agent Guide — TubeDesk YouTube Automation Studio

> Instructions for any AI/human agent continuing work on this repo.
> Read `present_state.md` + `architecture.md` before editing UI or pipelines.
> Last updated: 2026-12-19 (Cloud OTP + channel cards + leak guard; keep nav rail clean; never import `_vidstudio_cloud/` into desktop)

---

## Mission

Ship a **professional, Adobe Creative Cloud–class desktop experience** for an already feature-rich YouTube automation studio — without breaking transcription, SEO, thumbnails, intro merge, OAuth, upload/schedule, or the AI portal.

Features are largely good. **Polish, structure, and UX** are the gap.

---

## Non-negotiables

1. **Do not break pipelines.** Workers in `ui/` call `core/*`. Prefer UI/shell changes over rewriting Whisper/Groq/YouTube logic.  
2. **Preserve widget attribute names** used by handlers (`self.table`, `self.key_input`, `self.insp_title`, workers, etc.) unless you update every reference.  
3. **Never commit secrets.** Do not put API keys, tokens, or OAuth JSON into docs or new source defaults. Prefer `.env`.  
4. **Update living docs** after each milestone: `present_state.md` (what is true now), this file (how to work), `architecture.md` (how it is shaped).  
5. **No drive-by refactors** of unrelated core modules unless required for the UI shell.  
6. **Default theme is dark** (creative-suite convention). Light mode remains supported.  

---

## Product UX principles (Adobe-like)

| Principle | Application |
|-----------|-------------|
| Dark-first chrome | Charcoal panels, Spectrum blue accent — not purple SaaS gradients |
| Workspace navigation | Left **icon rail** switches major tools (Queue, SEO, Publish, Insights, Settings) |
| Settings workspace | All engine/API/automation controls live only in **Settings** (no permanent right rail) |
| Always-visible account | Channel connection status in the **top bar** |
| Quiet UI | Minimal emoji; short professional labels; clear primary actions |
| Status bar | Persistent GPU/CPU/RAM + job progress hints at bottom |
| One job per view | Queue processes; Inspector edits SEO; Publish uploads/schedules; Insights opens portal |

---

## Code ownership map

| Path | Own for |
|------|---------|
| `ui/theme.py` | Design tokens + QSS |
| `ui/shell.py` | Top bar, nav rail, status bar helpers |
| `ui/desktop_app.py` | Main window orchestration, still holds most view builders/handlers |
| `ui/splash.py` / `ui/setup_wizard.py` / `ui/model_manager_widget.py` | 4A boot splash, first-run wizard, Settings model manager |
| `ui/cloud_skills_widget.py` / `ui/cloud_dialogs.py` | Cloud Creator Skills panel, 401/402/429 dialogs, usage ledger |
| `ui/ctr_preview_dialog.py` / `ui/shorts_cutter_widget.py` | Offline CTR Preview; Shorts Cutter dialog (no new nav item) |
| `core/subtitle_exporter.py` / `core/shorts_cutter.py` | Caption files + 9:16 FFmpeg cutter; keep FFmpeg off the GUI thread |
| `ui/workers.py` | (Target) QThread workers extracted from desktop_app |
| `core/app_paths.py` | Frozen vs dev bundle/user-data roots |
| `build/` | PyInstaller spec, Inno script, Windows build docs. Default freeze excludes torch/Streamlit/pandas/pyarrow/Playwright |
| `core/win_process.py` / `core/app_logging.py` | No-window subprocess + pythonw logging |
| `core/hardware_profiler.py` / `core/model_manager.py` | Hardware recommend + local Whisper downloads |
| `core/*` | Stable domain engines — change only with tests |
| `portal/*` | Web analytics SPA — keep API contracts stable |
| `config.py` | Paths, prompts, defaults — no new hardcoded secrets |

---

## Safe edit workflow

1. Skim `present_state.md` for current milestone.  
2. If touching layout, load `architecture.md` workspace map.  
3. Prefer extending `theme.py` / `shell.py` over pasting raw hex into widgets.  
4. After UI edits, smoke-check: launch → theme toggle → switch workspaces → Connect YouTube chip → open Settings.  
5. Update `present_state.md` Update log.  

## Avoid

- Reintroducing indigo/purple marketing gradients and emoji-heavy chrome  
- Growing `desktop_app.py` further without extracting modules  
- Changing YouTube OAuth scopes casually  
- Editing `venv/` or browser profile folders  

---

## Quick commands

```powershell
# Launch
.\venv\Scripts\python.exe main.py

# Deps
.\venv\Scripts\pip.exe install -r requirements.txt

# Targeted QA (existing harnesses)
.\venv\Scripts\python.exe qa_ui_test.py
```

---

## Current agent task focus

Milestones **1–3 starter** are **done**. Prefer next (after founder approval):

1. Move `_vidstudio_cloud/` → private `tubedesk-cloud` repo; harden MoR webhooks + Google restricted OAuth  
2. Extract workers/dialogs from `desktop_app.py` (Phase B)  
3. Align portal SPA with Spectrum tokens + show memory panel in SPA  
4. Wire auto-pilot to Publish scheduler/playlist options  
5. When changing SEO/AI prompts, always read the **active** workspace via `get_channel_memory_store()` (not a cached import-time path)  
6. Desktop must never import `_vidstudio_cloud/` or ship `GOOGLE_CLIENT_SECRET`. Cloud OAuth uses contract field `state`.  
7. First-run Whisper language is **Auto-Detect**; Bangla/Banglish stay in the dropdown. Upload privacy defaults to Private.  
8. **Never** commit `_vidstudio_cloud/` into the public desktop tree  
9. Always write local `captions.srt` / `captions.vtt`. Keep YouTube caption upload OFF unless the Publish checkbox is on (400 quota / `force-ssl`).  
10. Shorts Cutter is a dialog from Queue and Shorts Clip Finder — do not add a nav-rail item. CTR Preview lives on the SEO toolbar and Settings thumbnail card.  
11. Publish Pack `transcript.txt` must extract dict `text` or joined `segments`. Normalize caption language before `youtube.captions().insert`.  
12. Cloud auth must create sessions with the server API key and store the returned secret. OTP must use `token.userId` from `createEmailToken`. Keep Google website sign-in behind `NEXT_PUBLIC_ENABLE_GOOGLE_AUTH`.  
13. `--fresh-profile <dir>` must set `USER_DATA_ROOT` before `config` import and skip the repo `.env`. `build/build_exe.ps1` Leak Guard must fail the build on personal files or founder secrets. Channel UI must never show `publish_pack` / `byo_oauth` / `cloud_oauth`. 

When unsure, prefer **visual/architecture consistency** over adding new features.
