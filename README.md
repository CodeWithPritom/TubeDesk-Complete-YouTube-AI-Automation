# TubeDesk — Open-Source YouTube Automation & Growth Studio

**Free VidIQ & 1of10 Alternative + Complete Local/Hybrid YouTube Automation Studio for Windows**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Windows x64](https://img.shields.io/badge/Windows-x64-0078D4.svg)](build/BUILD_WINDOWS.md)
[![Python 3.11+ · PyQt6](https://img.shields.io/badge/Python%203.11%2B-PyQt6-3776AB.svg)](requirements.txt)
[![Tests Passing](https://img.shields.io/badge/Tests-Passing-2d9d78.svg)](tests/)
[![Latest Release](https://img.shields.io/github/v/release/CodeWithPritom/tubedesk-Complete-Automation-?color=1473e6&label=Release)](https://github.com/CodeWithPritom/tubedesk-Complete-Automation-/releases/latest)

**TubeDesk** is a 100% open-source Windows desktop studio and **free local-first alternative to VidIQ & 1of10**. Transcribe with **faster-whisper** (GPU or CPU), generate high-CTR **AI YouTube SEO** packages, create 16:9 thumbnails, cut 9:16 Shorts, audit uploads with a **100-point packaging scorer**, spy on competitor **outlier videos (≥2.0x)**, and batch upload/schedule to YouTube — all while keeping your data and keys under your control.

---

## Why TubeDesk? (3-Mode AI Comparison)

Choose the exact balance of privacy, cost, and hardware convenience you want — switch anytime inside **Settings → AI & Connections**:

| Mode | Cost | What you bring | Where AI runs | Best for |
|------|------|----------------|---------------|----------|
| **Local Ollama** | **100% Free** | Optional local GPU/CPU + [Ollama](https://ollama.com) | Your PC (`127.0.0.1:11434`) | Total privacy, zero API keys, offline workflows |
| **Free BYOK** | **Free / Pay-as-you-use** | Your own Groq, Gemini, or OpenAI key (DPAPI-encrypted on your PC) | Your chosen AI provider | Fast cloud LLMs at free-tier rates with zero middleman |
| **TubeDesk Cloud** *(optional)* | Trial / Credits | One `td_live_…` key ([trial & plans](https://tubedesk-cloud.vercel.app/auth)) | [TubeDesk Cloud](https://tubedesk-cloud.vercel.app) | Low-spec PCs, zero local setup, Creator Skills & 1-click OAuth |

> Local **Whisper captions (`.srt` / `.vtt`)**, **9:16 Shorts Cutter**, **CTR Preview**, **100-Point Video Audit**, and **Outlier Math** always run **free locally** — even without an AI key!

---

## Key Features

- **TubeDesk Growth Studio (Free VidIQ & 1of10 Alternative)** — local FastAPI web studio at `http://127.0.0.1:8000` with Light/Dark theme sync:
  - **100-Point Packaging & SEO Audit** (0 AI credits) + slide-over Audit Drawer & 1-click AI Fix
  - **Competitor & Outlier Spy** — paste any `@handle` or URL to find `≥2.0x` breakout videos (15-min quota-safe cache)
  - **Title & Hook A/B Lab**, **Channel Health Score**, **Optimal Video Length**, **Growth Strategy**, **Script Studio** (`.md` export), and **Saved Ideas**
- **Batch YouTube Uploader & Scheduler** — queue, drag-drop, privacy, playlists, recurring Auto-Scheduler, and Ready Folder export
- **Local Whisper GPU / CPU** — faster-whisper with CUDA acceleration, CPU fallback, and 99+ global languages (Auto-Detect, English, Spanish, French, German, Hindi, Bengali, Arabic, Japanese, Korean, Chinese, and more)
- **AI YouTube SEO & Channel DNA** — set-once channel positioning, tone, language, and keyword pillars shared across Desktop and Growth Studio
- **3-Mode Thumbnail Engine** — Visible Browser (Chrome/Edge Gemini or ChatGPT), Fast Image API (Cloud FLUX 16:9 / Fal.ai / Gemini / OpenAI), or Local Engine (ComfyUI / SD Forge)
- **Captions, CTR Preview & 9:16 Shorts Cutter** — automatic `.srt`/`.vtt` export, offline Dark/Light YouTube feed preview, and FFmpeg 9:16 Shorts cutter
- **Intro Merger** — trigger-phrase detection + FFmpeg/NVENC intro attachment
- **In-App Auto-Updater** — SHA-256 verified downloads from official GitHub Releases only

---

## Quick Install (Windows)

### Option 1: Release Installer (Recommended)

1. Download **`TubeDesk-Setup-x64.exe`** from [GitHub Releases](https://github.com/CodeWithPritom/tubedesk-Complete-Automation-/releases/latest).
2. Run the per-user installer (no admin rights required).
3. User data lives cleanly in `%LOCALAPPDATA%\TubeDesk`.

#### Windows "Unknown Publisher" SmartScreen & SHA-256 Verification

Because TubeDesk is an independent open-source project without a paid EV code-signing certificate yet, Windows SmartScreen may show **"Windows protected your PC / Unknown publisher"**. You can verify the installer is authentic and unmodified before running it:

```powershell
# Compare this output with the SHA-256 published in the GitHub Release notes:
Get-FileHash .\TubeDesk-Setup-x64.exe -Algorithm SHA256
```

If the hash matches the official release notes on GitHub, click **More info → Run anyway**.

### Option 2: Run from Source (Developer)

```powershell
# Python 3.11 or 3.12 recommended
python -m venv venv
.\venv\Scripts\pip install -r requirements.txt
.\venv\Scripts\python.exe main.py
```

Copy `.env.example` → `.env` (optional — keys can be configured directly inside the Desktop UI).

---

## Transparent Network & Privacy

TubeDesk is built for creators who want to know **exactly** where their app connects. Every network call is limited to the domains below:

| Destination | Purpose | When Contacted |
|-------------|---------|----------------|
| `127.0.0.1` (loopback only) | Local Growth Studio portal, local Ollama LLM, local OAuth callback | Only on your PC (never exposed to LAN/Internet) |
| `tubedesk-cloud.vercel.app` | Public `/api/version` update check; optional Cloud AI / Cloud OAuth / Feedback / opt-out anonymous telemetry | Startup update check, or when you use Cloud/Feedback/Telemetry |
| `api.github.com` / `github.com` / `objects.githubusercontent.com` / `release-assets.githubusercontent.com` | Official release checks & SHA-256 verified installer downloads | When checking for or downloading updates |
| `googleapis.com` / `accounts.google.com` / `www.youtube.com` | YouTube Data API uploads, analytics, OAuth sign-in, and public competitor lookups | Only when you connect YouTube or run Competitor Spy |
| `api.groq.com` / `generativelanguage.googleapis.com` / `api.openai.com` | Direct BYOK LLM / SEO requests | Only if you enter your own API key in BYOK mode |

- **Encrypted local storage:** API keys and YouTube OAuth tokens are encrypted with **Windows DPAPI** (`ai_keys.dpapi`, `token.dpapi`).
- **Opt-out anonymous telemetry:** Enabled by default and can be toggled off anytime in **Settings → Advanced → Privacy & Anonymous Analytics** (or by setting `TUBEDESK_DISABLE_TELEMETRY=1`). It uses a random local UUIDv4 and **never** collects video files, titles, transcripts, channel names, file paths, emails, or API keys.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  TubeDesk Desktop (PyQt6 · Dark/Light Spectrum UI)          │
│  Queue · SEO · Publish · Models · Growth · Settings         │
│  CTR Preview · Shorts Cutter · Feedback · Auto-Updater      │
└──────────────┬──────────────────┬───────────────────────────┘
               │                  │
        ┌──────▼──────┐    ┌──────▼──────────┐
        │  core/*     │    │  portal/*       │
        │  Whisper    │    │  FastAPI SPA    │
        │  SEO / DNA  │    │  127.0.0.1:8000 │
        │  Thumbs     │    │  Outliers/Audit │
        │  YouTube API│    │  Competitor Spy │
        └─────────────┘    └─────────────────┘
```

Cloud API contract: [`docs/CLOUD_API_CONTRACT.md`](docs/CLOUD_API_CONTRACT.md) · Windows build guide: [`build/BUILD_WINDOWS.md`](build/BUILD_WINDOWS.md).

---

## Configuration

| File | Purpose |
|------|---------|
| `.env` | Optional defaults (from `.env.example`) — **gitignored** |
| `client_secrets.json` | Google OAuth Desktop client — **gitignored** |
| `data/channel_memory.json` | Your channel DNA & profile — **gitignored** |
| `data/ai_keys.dpapi` | DPAPI-encrypted BYO API keys — **gitignored** |
| `%LOCALAPPDATA%\TubeDesk` | Writable data for the installed `.exe` |

---

## Security & Community

- **Contributing:** See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
- **Security vulnerabilities:** Please report privately per [`SECURITY.md`](SECURITY.md).
- **Never commit secrets** (`.env`, OAuth JSON, tokens, or personal channel memory). Release builds run `build/scan_release.py` automatically to prevent leaks.

## License

**MIT License** — Copyright (c) 2026 Arup Bhowmik Pritom. See [`LICENSE`](LICENSE).

TubeDesk's source code is licensed under the MIT License; the prebuilt Windows installer bundles third-party components including PyQt6 (GPLv3) and FFmpeg under their respective licenses.
