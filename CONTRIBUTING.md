# Contributing to TubeDesk

Thanks for helping improve TubeDesk. This repo is the **open-source desktop app** (Local / BYOK). Paid Cloud API and hosted web products live outside this public tree.

## Before you start

1. Read `AI_CONTEXT_PACK.md`, `current_state.md`, `architecture.md`, and `agent.md`.
2. Never commit secrets: `.env`, `client_secrets.json`, `youtube_token.json`, `data/channel_memory.json`, API keys.
3. Do not break core pipelines (Whisper → SEO → thumbnails → intro → OAuth → upload).
4. Keep the dark Spectrum charcoal + `#1473e6` UI system. Engine controls belong in **Settings** only (no right Properties rail).

## Setup

```powershell
# Python 3.11 or 3.12 recommended
.\SETUP.bat
.\START.bat
# or
.\venv\Scripts\python.exe main.py
```

Copy `.env.example` → `.env` and add your Groq key for Local/BYOK SEO.

For YouTube upload: create a Google Cloud OAuth **Desktop** client, save as `client_secrets.json` (see `client_secrets.example.json`).

## Development norms

| Area | Guidance |
|------|----------|
| UI | Prefer `ui/theme.py` / `ui/shell.py` / `ui/views.py` over growing `desktop_app.py` further |
| Core engines | Change `core/*` only with a clear reason + smoke test |
| Portal | Keep FastAPI contracts stable; OAuth-first identity (no fake channel brands) |
| Docs | Update `present_state.md` and `current_state.md` when behavior changes |

## Pull requests

1. One focused change per PR when possible.
2. Describe **why**, smoke steps you ran, and any risk to pipelines.
3. Do not include personal channel memory, OAuth tokens, or media binaries.
4. Match existing code style; avoid drive-by refactors.

## License

By contributing, you agree your contributions are licensed under the **GNU Affero General Public License v3.0** (`LICENSE`).
