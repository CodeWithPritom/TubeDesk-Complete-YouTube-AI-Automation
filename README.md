# TubeDesk — Open-Source YouTube Automation & Growth Studio

**Free, open-source VidIQ / 1of10 alternative + Audio-First YouTube Automation Studio**  
Local `faster-whisper`, 100-pt SEO audits, competitor outlier spy, 9:16 Shorts & batch uploader for **Windows, macOS & Linux**.

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Latest Release](https://img.shields.io/github/v/release/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation?color=1473e6&label=Release)](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/latest)
[![CI — 3-OS Tests & Leak Guard](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/actions/workflows/ci.yml/badge.svg)](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/actions/workflows/ci.yml)
[![Windows · macOS · Linux](https://img.shields.io/badge/OS-Windows%20%7C%20macOS%20%7C%20Linux-0078D4.svg)](#quick-install--windows-macos--linux)
[![Python 3.11+ · PyQt6](https://img.shields.io/badge/Python%203.11%2B-PyQt6-3776AB.svg)](requirements.txt)

**TubeDesk** is an open-source **YouTube automation studio** built as a **cross-platform PyQt6 desktop app** for **Windows, macOS, and Linux** — and a **free 1of10 alternative** and **open-source VidIQ alternative** with a built-in **local AI Growth Studio**. Run local **faster-whisper transcription** (GPU or CPU) paired with **Audio-First video intelligence**, generate high-CTR AI YouTube SEO packages, create 16:9 thumbnails, cut 9:16 Shorts, audit uploads with a **100-point packaging scorer**, spy on competitor **outlier videos (≥2.0x)**, and batch upload/schedule to YouTube while keeping your files and API keys under your control.

---

## Visual Tour & Screenshots

![TubeDesk YouTube Automation Studio — PyQt6 Desktop App, Open-Source VidIQ Alternative, and Free 1of10 Alternative Hero Preview](docs/screenshots/tubedesk-hero-preview.png)

<table>
  <tr>
    <td width="50%" align="center">
      <a href="docs/screenshots/01-desktop-queue-home.png">
        <img src="docs/screenshots/01-desktop-queue-home.png" alt="TubeDesk PyQt6 desktop app Queue home screen with Quick Start Launchpad and local AI Growth Studio launcher" width="100%" />
      </a>
      <br /><sub><strong>Desktop Queue &amp; Quick Start Launchpad</strong> — Drop videos, track readiness &amp; launch Growth Studio.</sub>
    </td>
    <td width="50%" align="center">
      <a href="docs/screenshots/08-growth-studio-overview.png">
        <img src="docs/screenshots/08-growth-studio-overview.png" alt="TubeDesk local AI Growth Studio overview showing Channel Health Score 88 Grade A and outlier videos as an open-source VidIQ alternative" width="100%" />
      </a>
      <br /><sub><strong>AI Growth Studio Overview (Free)</strong> — Health Score, outliers, KPIs &amp; best publish length.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="docs/screenshots/09-growth-video-seo-audit.png">
        <img src="docs/screenshots/09-growth-video-seo-audit.png" alt="TubeDesk 100-point video packaging and YouTube SEO audit table with outlier multipliers" width="100%" />
      </a>
      <br /><sub><strong>100-Point Video SEO Audit</strong> — Deterministic packaging scores &amp; outlier multipliers (0 AI credits).</sub>
    </td>
    <td width="50%" align="center">
      <a href="docs/screenshots/10-growth-competitor-spy.png">
        <img src="docs/screenshots/10-growth-competitor-spy.png" alt="TubeDesk free 1of10 alternative Competitor and Outlier Spy interface for discovering breakout YouTube formats" width="100%" />
      </a>
      <br /><sub><strong>Competitor &amp; Outlier Spy</strong> — Spot ≥2.0x breakout formats with 15-min quota-safe caching.</sub>
    </td>
  </tr>
</table>

<details>
<summary><strong>View all screenshots (Desktop, AI Growth Studio &amp; Cloud)</strong></summary>

<br />

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/02-desktop-queue-processing.png" alt="TubeDesk live queue processing with RTX NVENC intro merge progress" width="100%" />
      <br /><sub><strong>Live RTX NVENC Intro Merge</strong> — Progress HUD &amp; Activity Log</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/03-desktop-dark-auto-updater.png" alt="TubeDesk Dark Mode with SHA-256 verified in-app auto-updater dialog" width="100%" />
      <br /><sub><strong>Dark Mode &amp; SHA-256 Auto-Updater</strong> — Verified GitHub releases</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/04-desktop-models-hub.png" alt="TubeDesk Local AI Hub with VRAM RAM bars and Ollama 8B+ models" width="100%" />
      <br /><sub><strong>Local AI Hub (Models Tab)</strong> — Ollama 8B+ &amp; Whisper manager</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/05-desktop-channel-dna.png" alt="TubeDesk Channel DNA profile editor with AI blueprint and intro clip" width="100%" />
      <br /><sub><strong>Channel DNA</strong> — Set-once positioning, language, tone &amp; intro clip</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/06-desktop-connect-ai-modes.png" alt="TubeDesk Connect AI modal showing BYO key, Cloud, and Local Ollama" width="100%" />
      <br /><sub><strong>Connect AI (3 Modes)</strong> — BYO Key, TubeDesk Cloud, or Local Ollama</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/07-desktop-thumbnail-engine.png" alt="TubeDesk 3-mode thumbnail engine settings panel" width="100%" />
      <br /><sub><strong>3-Mode Thumbnail Engine</strong> — Browser, Fast API, or Local ComfyUI/SD</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/11-growth-viral-ideas.png" alt="TubeDesk AI Growth Studio viral ideas, competitor gaps, and series blueprints" width="100%" />
      <br /><sub><strong>Viral Ideas &amp; Series Blueprints</strong> — Competitor gaps &amp; hooks</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/12-growth-strategy-30day.png" alt="TubeDesk 30-day YouTube growth strategy blueprint" width="100%" />
      <br /><sub><strong>30-Day Growth Strategy</strong> — Weekly cadence &amp; action blueprint</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/13-cloud-dashboard-connect.png" alt="TubeDesk Cloud dashboard with 2-step desktop connect and API keys" width="100%" />
      <br /><sub><strong>TubeDesk Cloud Dashboard (Optional)</strong> — 2-step connect &amp; keys</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/14-cloud-usage-breakdown.png" alt="TubeDesk Cloud per-key credit usage and feature breakdown" width="100%" />
      <br /><sub><strong>Cloud Usage Breakdown</strong> — Transparent per-key ledger</sub>
    </td>
  </tr>
</table>

See [`docs/screenshots/README.md`](docs/screenshots/README.md) for the complete gallery index.

</details>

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

## Key Features — PyQt6 Desktop App & Local AI Growth Studio

- **Local AI Growth Studio (Open-Source VidIQ Alternative & Free 1of10 Alternative)** — loopback-only FastAPI web studio at `http://127.0.0.1:8000` with Light/Dark theme sync:
  - **100-Point Packaging & SEO Audit** (0 AI credits) + slide-over Audit Drawer & 1-click AI Fix
  - **Competitor & Outlier Spy** — paste any `@handle` or URL to find `≥2.0x` breakout videos (15-min quota-safe cache)
  - **Title & Hook A/B Lab**, **Channel Health Score**, **Optimal Video Length**, **Growth Strategy**, **Script Studio** (`.md` export), and **Saved Ideas**
- **Batch YouTube Uploader & Scheduler** — queue, drag-drop, privacy, playlists, recurring Auto-Scheduler, and Ready Folder export
- **Local faster-whisper Transcription (GPU / CPU)** — CUDA acceleration, CPU fallback, and 99+ global languages (Auto-Detect, English, Spanish, French, German, Hindi, Bengali, Arabic, Japanese, Korean, Chinese, and more)
- **AI YouTube SEO & Channel DNA** — set-once channel positioning, tone, language, and keyword pillars shared across Desktop and Growth Studio
- **3-Mode Thumbnail Engine** — Visible Browser (Chrome/Edge Gemini or ChatGPT), Fast Image API (Cloud FLUX 16:9 / Fal.ai / Gemini / OpenAI), or Local Engine (ComfyUI / SD Forge)
- **Captions, CTR Preview & 9:16 Shorts Cutter** — automatic `.srt`/`.vtt` export, offline Dark/Light YouTube feed preview, and FFmpeg 9:16 Shorts cutter
- **Intro Merger** — trigger-phrase detection + FFmpeg/NVENC intro attachment
- **In-App Auto-Updater** — SHA-256 verified downloads from official GitHub Releases only

---

## Audio-First Video Intelligence (Zero Installer Bloat)

TubeDesk runs blazingly fast on everyday CPU laptops — even on 2-hour 4K videos and heavy batches — using **only bundled FFmpeg (`-vn`), `faster-whisper` ONNX Silero VAD, NumPy, and Python stdlib** (zero Vision GPU/API required):

- **Adaptive Speech Cleanup (`highpass + afftdn + dynaudnorm`):** Extracts a temporary 16 kHz mono WAV with noise reduction and volume leveling before Whisper runs, then auto-deletes it cleanly.
- **Channel-DNA Whisper Glossary (`initial_prompt`):** Feeds your channel name, keyword pillars, and cleaned filename terms (`<= 220` chars) into both local `faster-whisper` and TubeDesk Cloud Whisper so technical and niche terms stop getting misspelled.
- **0-Credit Acoustic Signals & Audio Health Score (`audio_analysis.json`):** Single-pass `-vn` `silencedetect` + `ebur128` scan reports natural pause boundaries, integrated LUFS, True Peak, dead-air %, vocal excitement peaks, and a 0–100 Audio Health Score vs YouTube's `-14 LUFS` target.
- **Pure-Python TF-IDF Topic Segmentation & Prosody:** Multilingual Unicode sliding-window TF-IDF Cosine Similarity (TextTiling-style) detects topic shifts and snaps them to nearest FFmpeg silence pauses, paired with per-window WPM pacing.
- **Long-Video Hierarchical Map-Reduce SEO:** Videos `>= 12 min` (or `>= 2,200` words) split strictly along topic + silence boundaries into 6–10 minute chunks, synthesizing **3–5 High-CTR Title Variants**, **silence/topic-snapped YouTube Chapters**, and **Top 3 Audio-Energy Viral Shorts Clips**.
- **Resumable Batch Queue Checkpoints:** Atomic `pipeline_state.json` stages (`audio_analyze → transcribe → topic_segment → seo_mapreduce → thumbnail → intro_merge → done`) let interrupted runs resume with zero duplicate work.

---

## Supported Languages & Unsupported-Language Fallback

TubeDesk dynamically detects each video's spoken language by default — so a creator publishing English, Bengali, and Spanish videos on the same channel gets matching captions and SEO automatically.

| Capability | Coverage | Notes |
|------------|----------|-------|
| **Transcription (Whisper)** | **99+ languages** (`faster-whisper` / Cloud Whisper) | **Tier-1 (highest accuracy):** English, Spanish, French, German, Portuguese, Italian, Dutch, Polish, Russian, Turkish, Indonesian, Japanese, Korean, Chinese, Hindi, Arabic. **Tier-2 (regional):** Bengali, Urdu, Tamil, Telugu, Marathi, Gujarati, Punjabi, Nepali, Sinhala, Thai, Vietnamese, Swahili, and 70+ more. |
| **AI SEO, Packaging & Growth Studio** | **50+ languages + mixed styles** | Supports natural regional creator phrasing including Banglish, Hinglish, and Spanglish. |

**What to do if your language is misdetected or unsupported:**
1. Upgrade the local Whisper model to **`large-v3-turbo`** (or switch to **TubeDesk Cloud Whisper**).
2. Set a manual **Video Language** override in **Settings → Advanced** for heavy accents or script confusion.
3. For rare or unsupported languages, **paste or import your own `.srt` / manual transcript** (or a 2–3 line video summary) directly in the **SEO** tab — AI SEO, Thumbnails, Growth Studio, and Batch Upload still work 100%.

---

## Quick Install — Windows, macOS & Linux

### Windows — Release Installer (Recommended)

1. Download **`TubeDesk-Setup-x64.exe`** from [GitHub Releases](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/latest).
2. Run the per-user Windows x64 installer (no admin rights required) to launch the PyQt6 desktop app and local AI Growth Studio.
3. User data lives cleanly in `%LOCALAPPDATA%\TubeDesk`.

#### Windows "Unknown Publisher" SmartScreen & SHA-256 Verification

Because TubeDesk is an independent open-source project without a paid EV code-signing certificate yet, Windows SmartScreen may show **"Windows protected your PC / Unknown publisher"**. You can verify the installer is authentic and unmodified before running it:

```powershell
# Compare this output with the SHA-256 published in the GitHub Release notes:
Get-FileHash .\TubeDesk-Setup-x64.exe -Algorithm SHA256
# Latest v0.8.3 SHA-256:
# AA8717F7250E46BFFF07783BD3569163D254032D18D6B46C61E3FB824B566BC3
```

If the hash matches the official release notes on GitHub, click **More info → Run anyway**.

### Windows — Run from Source (Developer)

```powershell
# Python 3.11 or 3.12 recommended
python -m venv venv
.\venv\Scripts\pip install -r requirements.txt
.\venv\Scripts\python.exe main.py
```

### macOS — 1-Command Installer (`install.sh`)

```bash
# Install system FFmpeg (recommended):
brew install ffmpeg

# Clone & run the 1-command installer:
git clone https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation.git
cd TubeDesk-Complete-YouTube-AI-Automation
chmod +x install.sh && ./install.sh

# Launch anytime:
./run_tubedesk.sh
```

> On macOS, updates open the official GitHub release page or update via `git pull && ./install.sh` (automatic `.exe` downloads are Windows-only). App data lives in `~/Library/Application Support/TubeDesk` when frozen or in the repo folder when run from source.

### Linux — 1-Command Installer (`install.sh`)

```bash
# Install system FFmpeg (Debian/Ubuntu):
sudo apt update && sudo apt install -y ffmpeg python3-venv

# Clone & run the 1-command installer:
git clone https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation.git
cd TubeDesk-Complete-YouTube-AI-Automation
chmod +x install.sh && ./install.sh

# Launch anytime:
./run_tubedesk.sh
```

> On Linux, updates open the official GitHub release page or update via `git pull && ./install.sh`. Secrets are encrypted with AES-256-GCM using a `0600` per-user key file in `~/.config/tubedesk/.machine_key` (no desktop keyring daemon required).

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

- **Encrypted local storage:** API keys and YouTube OAuth tokens are encrypted with **Windows DPAPI** on Windows, and **AES-256-GCM** with a `0600` per-user key file on macOS/Linux (`ai_keys.dpapi`, `token.dpapi`).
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

## Contributing & Community

TubeDesk is built in the open for creators and developers. Contributions of all sizes are welcome!

- **Start contributing:** Read [`CONTRIBUTING.md`](CONTRIBUTING.md) for fork/branch setup, Zero-Bloat & Zero Silent Upload guardrails, and test commands.
- **Good first issues:** Browse open [`good first issue`](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) tasks to make your first PR.
- **Questions & ideas:** Join [GitHub Discussions](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/discussions) or open a structured [Bug Report / Feature Request](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/issues/new/choose).
- **Community & security:** Follow [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) and report vulnerabilities privately per [`SECURITY.md`](SECURITY.md).
- **Never commit secrets:** Release builds and pull-request CI run `build/scan_release.py` automatically to prevent leaking `.env`, OAuth tokens, or personal channel memory.

> If TubeDesk saves you editing, transcription, or SEO time, consider starring the repo so other creators can find it.

## License

**MIT License** — Copyright (c) 2026 Arup Bhowmik Pritom. See [`LICENSE`](LICENSE).

TubeDesk's source code is licensed under the MIT License; prebuilt installers bundle third-party components including **PyQt6 (GPLv3)** and **FFmpeg** under their respective licenses. See [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md) for full details.
