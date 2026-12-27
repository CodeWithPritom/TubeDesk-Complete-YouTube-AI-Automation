# TubeDesk — Open-Source YouTube Automation Studio for Windows

**Open-Source YouTube Automation Studio — Local Whisper GPU, AI SEO, Thumbnails & Cloud Creator Skills**

[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL%203.0-blue.svg)](LICENSE)
[![Windows x64](https://img.shields.io/badge/Windows-x64-0078D4.svg)](build/BUILD_WINDOWS.md)
[![Local Whisper + Cloud Skills](https://img.shields.io/badge/Local%20Whisper%20%2B%20Cloud%20Skills-1473e6.svg)](#features)

TubeDesk is a Windows desktop studio for **youtube automation**. Connect your own channel, transcribe with **faster-whisper windows** GPU or CPU, generate an **AI YouTube SEO** package, create thumbnails with a **youtube thumbnail generator**, then batch upload and schedule. Local / BYOK stays free. Optional TubeDesk Cloud Key adds hosted compute and Creator Skills.

---

## Why TubeDesk?

Creators should own their pipeline. Identity comes from **your YouTube OAuth account and channel memory** — never a fake demo brand.

| Mode | Best for | What you bring | Where compute runs |
|------|----------|----------------|--------------------|
| **TubeDesk Local (Free / BYOK)** | GPU PCs, privacy, full control | Groq API key + optional Google OAuth client | Your machine (Whisper / optional Playwright) |
| **TubeDesk Cloud Key** | Low-spec PCs, zero local model setup | `td_live_...` key ([3-day / 100-credit trial](https://tubedesk-cloud.vercel.app/auth) → paid) | [TubeDesk Cloud](https://tubedesk-cloud.vercel.app) (transcribe / SEO / thumbs / skills) |
| **Traditional tools (vidIQ / TubeBuddy)** | Browser analytics overlays | Browser extension account | Extension + YouTube Studio |

This repository is the **open-source creator studio** desktop app (`tubedesk-desktop`). Cloud backend and hosted web app stay in a separate private repo.

---

## Features

- **Batch youtube uploader** — queue, drag-drop, privacy, playlists, and scheduling
- **Local Whisper GPU** — faster-whisper with CUDA when available; CPU fallback
- **AI YouTube SEO** — title, description + chapters, tags, thumbnail prompt from Groq + channel memory
- **YouTube thumbnail generator** — ChatGPT / Gemini on source installs → Pollinations → branded fallback. Frozen exe uses Cloud / Pollinations / Pillow
- **Global multilingual transcription** — Auto-Detect and 99+ world languages with Whisper language-compatibility guidance
- **Intro merger** — trigger-phrase detect + NVENC/ffmpeg merge
- **Insights portal** — local FastAPI SPA at `http://127.0.0.1:8000`
- **Cloud Creator Skills** — Viral SEO Pack, Retention Hook Doctor, Shorts Clip Finder, and more with a Cloud Key
- **Captions** — every processed video writes local `.srt` and `.vtt`. Optional YouTube caption upload is off by default (about 400 quota units, `youtube.force-ssl`)
- **CTR Preview** — offline Dark/Light YouTube feed mock for title + thumbnail, with Apply Title
- **Shorts Cutter** — local FFmpeg 9:16 cuts from Queue or Shorts Clip Finder; flags clips over 60s / 180s without blocking export

---

## Quick install (Windows)

### Release installer

1. Download **`TubeDesk-Setup-x64.exe`** from [GitHub Releases](https://github.com/CodeWithPritom/tubedesk-Complete-Automation-/releases/latest).
2. Install per-user. The app launches as **TubeDesk**.
3. Frozen copies store user data in `%LOCALAPPDATA%\TubeDesk`.

### Developer source

1. Install **Python 3.11 or 3.12** from [python.org](https://www.python.org/downloads/) (tick **Add to PATH**).
2. Double-click **`SETUP.bat`** (creates `venv`, installs deps, Desktop shortcut `TubeDesk.lnk`).
3. Copy `.env.example` → `.env` and set `GROQ_API_KEY=...` ([console.groq.com](https://console.groq.com/keys)).
4. Double-click the Desktop **TubeDesk** shortcut or **`START.bat`**. Use **`START_DEBUG.bat`** if you need a console. Logs: `logs/tubedesk.log`.

```powershell
.\venv\Scripts\python.exe main.py
```

Release builds: `build/BUILD_WINDOWS.md` (`.\build\build_exe.ps1` → `dist\TubeDesk\TubeDesk.exe`).

If launch fails after a Python upgrade, run **`SETUP.bat`** again. More detail: `START_HERE.txt`.

### YouTube connect

1. Create a Google Cloud **OAuth Desktop** client.
2. Download JSON → save as `client_secrets.json` in the project root (`client_secrets.example.json`).
3. In the app top bar → **Connect** or **+ Add Channel**. The cards are Work Offline, Connect Your Own Google App, and optional 1-Click TubeDesk Cloud.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  TubeDesk Desktop (PyQt6)                                   │
│  TopBar · NavRail · Workspaces · StatusBar                  │
│  Queue · SEO · Publish · Insights · Settings                │
│  CTR Preview · Shorts Cutter dialogs                        │
└──────────────┬──────────────────┬───────────────────────────┘
               │                  │
        ┌──────▼──────┐    ┌──────▼──────┐
        │  core/*     │    │  portal/*   │
        │  Whisper    │    │  FastAPI    │
        │  Groq SEO   │    │  Analytics  │
        │  Thumbs     │    │  AI strat.  │
        │  YouTube API│    └─────────────┘
        └─────────────┘
```

Design system: Spectrum-inspired dark charcoal + accent `#1473e6`. Engine/API controls live in **Settings** (no right Properties rail).

Deep docs: `AI_CONTEXT_PACK.md`, `current_state.md`, `architecture.md`, `agent.md`, `docs/GITHUB_SEO_GUIDE.md`.

---

## FAQ

**Can I run TubeDesk free without a GPU?**  
Yes. Local / BYOK is free and open-source. Whisper can run on CPU; CUDA is faster. A 3-day Cloud Key trial covers low-spec PCs.

**How is TubeDesk different from vidIQ or TubeBuddy?**  
Those products are mainly browser extensions. TubeDesk is a Windows studio that transcribes locally, writes SEO packages, generates thumbnails, and uploads or schedules from your machine.

**Does it support multiple languages?**  
Yes. Local Whisper and Cloud transcription support 99+ languages globally (English, Spanish, French, German, Portuguese, Hindi, Bengali, Arabic, Japanese, Korean, Chinese, Indonesian, Russian, Turkish, Urdu, and more).

**Are my YouTube OAuth tokens private?**  
On Local / BYOK, tokens stay on your PC. TubeDesk never invents a channel brand.

**How does the Cloud API trial work?**  
Start a trial at [tubedesk-cloud.vercel.app/auth](https://tubedesk-cloud.vercel.app/auth), paste one `td_live_` key into Settings, and use Cloud until 3 days or 100 credits expire.

---

## Configuration

| File | Purpose |
|------|---------|
| `.env` | Secrets & defaults (from `.env.example`) — **gitignored** |
| `client_secrets.json` | Google OAuth client — **gitignored** |
| `data/channel_memory.json` | Your channel profile — **gitignored** |
| `data/description_footer.txt` | Optional YouTube description footer — **gitignored** |
| `character/character.jpg` | Thumbnail avatar — **gitignored** |
| `%LOCALAPPDATA%\TubeDesk` | Writable data for the installed `.exe` |

Desktop env names: `TUBEDESK_CLOUD_URL`, `TUBEDESK_API_KEY`, `TUBEDESK_EXECUTION_MODE`. Legacy `VIDSTUDIO_*` names still work as fallbacks.

---

## License

**GNU Affero General Public License v3.0** — see [`LICENSE`](LICENSE). Contributions: [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Security note for operators

- Never commit `.env`, OAuth JSON, tokens, or personal channel memory.
- If a previous fork embedded Groq keys in source, **rotate those keys**.
- This public tree reads API keys only from environment / Settings UI.
