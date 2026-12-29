# Contributing to TubeDesk

Thanks for helping improve TubeDesk! This repo is the **open-source desktop app** (Local Ollama / Free BYOK / optional Cloud client). Hosted Cloud backend services live outside this public tree.

Please review our [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) and [`SECURITY.md`](SECURITY.md) before contributing.

## Before you start

1. Read [`README.md`](README.md) and [`docs/CLOUD_API_CONTRACT.md`](docs/CLOUD_API_CONTRACT.md).
2. **Never commit secrets or personal data:** `.env`, `client_secrets.json`, `youtube_token.json`, `*.dpapi`, `data/`, `channels/`, `browser_profiles/`, or API keys.
3. Do not break core pipelines (Whisper → SEO → thumbnails → intro → OAuth → upload → local Growth Studio).
4. Keep the **Spectrum Dark / Creator Light** UI system (`#1d1d1d` charcoal / `#1473e6` accent — no purple gradients). Engine controls belong in **Settings** only (no right Properties rail).
5. Always escape literal ampersands as `&&` in Qt button/label/groupbox strings inside `ui/*.py` (guarded by `tests/test_phase1_visual_ux.py`).

## Setup

```powershell
# Python 3.11 or 3.12 recommended
python -m venv venv
.\venv\Scripts\pip install -r requirements.txt
.\venv\Scripts\python.exe main.py
```

Copy `.env.example` → `.env` (optional — you can configure Local Ollama, Free BYOK keys, or Cloud directly inside **Settings → AI & Connections**).

For YouTube upload: create a Google Cloud OAuth **Desktop** client, save as `client_secrets.json` (see `client_secrets.example.json`).

## Development norms

| Area | Guidance |
|------|----------|
| UI | Prefer `ui/theme.py` / `ui/shell.py` / `ui/views.py` over growing `desktop_app.py` further; test both Dark & Light modes |
| Core engines | Change `core/*` only with a clear reason + unit test; use `windows_no_window_kwargs()` (never `shell=True`) |
| Portal | Keep FastAPI contracts stable; bind strictly to `127.0.0.1`; preserve CSRF + `no-store` headers; OAuth-first identity (no fake channel brands) |
| Docs | Keep `README.md` and `docs/CLOUD_API_CONTRACT.md` up to date when behavior changes |

## Verification checklist

Run these before opening a PR:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -q
.\venv\Scripts\python.exe main.py --self-check
.\venv\Scripts\python.exe build\scan_release.py --dist dist\TubeDesk --repo .
```

## Pull requests

1. One focused change per PR when possible.
2. Describe **why**, verification steps you ran, and any risk to pipelines.
3. Do not include personal channel memory, OAuth tokens, or media binaries.
4. Match existing code style; avoid drive-by refactors.

## License

By contributing, you agree your contributions are licensed under the **MIT License** (`LICENSE`).
