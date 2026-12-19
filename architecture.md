# Architecture & UI/UX — TubeDesk / YouTube SEO Automation Studio

> Target architecture for a professional creative-suite desktop product.
> Last updated: 2026-12-19 (Cloud OTP sessions, channel cards, live hardware status)

---

## 1. System context

```
┌─────────────────────────────────────────────────────────────────┐
│                     Desktop Shell (PyQt6)                        │
│  TopBar │ NavRail │ Workspace Stack (full width) │ StatusBar    │
└────────────┬───────────────┬───────────────────┬────────────────┘
             │               │                   │
     ┌───────▼──────┐ ┌──────▼──────┐   ┌───────▼────────┐
     │  Processing  │ │   YouTube   │   │  AI Portal     │
     │  Pipeline    │ │   Data API  │   │  (FastAPI SPA) │
     └───────┬──────┘ └──────┬──────┘   └───────┬────────┘
             │               │                   │
     Whisper │ Groq │ Thumbs │ OAuth/Upload      │ Analytics/AI
             │ Intro│ Bundles│ Schedule/PL       │ Groq strategist
```

**Desktop is the product.** Portal is an Insights surface launched from the shell.

---

## 2. Target UI package layout

```
ui/
├── theme.py              # Tokens + LIGHT/DARK QSS (Spectrum-inspired)
├── shell.py              # TopBar, NavRail, StatusBar builders
├── desktop_app.py        # DesktopMainWindow + view wiring + handlers
├── splash.py             # Boot splash
├── setup_wizard.py       # First-run setup (X close keeps MainWindow)
├── model_manager_widget.py
├── hw_scan.py            # Background hardware scan
├── cloud_dialogs.py      # 401/402/429 dialogs + usage ledger
├── cloud_skills_widget.py # SEO Cloud Creator Skills panel
├── ctr_preview_dialog.py # Offline YouTube feed CTR preview
├── shorts_cutter_widget.py # Shorts Cutter dialog + QThread worker
├── workers.py            # (next) ProcessingWorker, Auth, Upload threads
├── dialogs/              # (next) SmartAutoSchedulerDialog, etc.
├── app.py                # Streamlit fallback (legacy)
└── __init__.py
```

Core engines stay in `core/`. Config stays in `config.py`. Portal stays in `portal/`. Frozen builds read assets from `BUNDLE_ROOT` (`sys._MEIPASS`) and write user files to `%LOCALAPPDATA%\TubeDesk` via `core/app_paths.py`.

---

## 3. Adobe-inspired shell (chrome)

### 3.1 Visual language (Spectrum-like)

| Token | Dark | Light | Role |
|-------|------|-------|------|
| `bg.app` | `#1d1d1d` | `#f5f5f5` | Window |
| `bg.panel` | `#262626` | `#ffffff` | Rails / properties |
| `bg.elevated` | `#2c2c2c` | `#ffffff` | Cards / tables |
| `border` | `#3e3e3e` | `#d1d1d1` | Hairlines |
| `text.primary` | `#f5f5f5` | `#1d1d1d` | Titles |
| `text.secondary` | `#b1b1b1` | `#6e6e6e` | Hints |
| `accent` | `#1473e6` | `#1473e6` | Primary actions / selection |
| `accent.hover` | `#0d66d0` | `#0d66d0` | Hover |
| `success` | `#2d9d78` | `#12805c` | Connected / OK |
| `danger` | `#e34850` | `#d7373f` | Cancel / error |
| `console.bg` | `#0e0e0e` | `#1d1d1d` | Log surface |

Typography: **Segoe UI** (Windows-native). No Inter/Roboto as primary. Weight hierarchy: 700 titles, 600 section, 400 body.

### 3.2 Layout regions

```
┌──────────────────────────────────────────────────────────────┐
│ TOP BAR: Brand · Workspace title · Channel chip · Theme      │
├────┬─────────────────────────────────────────────────────────┤
│ N  │                                                         │
│ A  │              WORKSPACE (full width)                     │
│ V  │         Queue · SEO · Publish · Insights · Settings     │
│    │                                                         │
│ R  │                                                         │
│ A  │                                                         │
│ I  │                                                         │
│ L  │                                                         │
├────┴─────────────────────────────────────────────────────────┤
│ STATUS BAR: job · queue count · hardware meters              │
└──────────────────────────────────────────────────────────────┘
```

### 3.3 Nav rail workspaces

| ID | Label | Content |
|----|-------|---------|
| `queue` | Queue | Batch table, console, Start/Cancel |
| `seo` | SEO | Deliverables inspector + transcript + CTR Preview |
| `publish` | Publish | Auth (also in top bar), upload table, scheduler, optional caption upload |
| `insights` | Insights | Launch/embed portal guidance + open browser |
| `settings` | Settings | **Full control** — workflow, Groq, Whisper, automation, intro, thumbnails, character |

No permanent right Properties rail — all engine/API settings live only in **Settings**.

### 3.4 Personalized channel memory

| Piece | Role |
|-------|------|
| `core/channel_memory.py` | Build/persist entity, flavour, topics, tags, index terms, agent brief |
| `data/channel_memory.json` | On-disk living memory |
| Insights → Refresh | Rebuild from OAuth uploads playlist / catalogue |
| `SEOGenerator` | Injects memory + SEO directives into prompts |
| `AIStrategist` / portal `/api/memory*` | Uses same brief for strategy, ideas, scripts |

Memory must be refreshed after connecting YouTube so agents stop using generic niche defaults.

### 3.5 Insights portal (vidIQ-class)

| Capability | Implementation |
|------------|----------------|
| Attach account | `POST /api/auth/connect` → OAuth browser |
| Switch account | `POST /api/auth/switch` → delete token + new consent |
| Disconnect | `POST /api/auth/disconnect` → remove token + clear caches |
| Accurate catalogue | OAuth uploads playlist + video statistics |
| Timing intel | Real `published_at` day/hour histograms (no fake peaks) |
| UI | `portal/templates/index.html` + Spectrum charcoal/blue SPA |
| Identity rule | Never invent demo channel brand; empty until OAuth |

---

## 4. UX flows (professional)

### Connect YouTube
1. Top-bar **Channel chip** shows `My Local Workspace (Offline)` or `<title> (YouTube)`. **+ Add Channel** opens the same cards in add mode.  
2. Click → three human cards: **Work Offline**, **Connect Your Own Google App**, **1-Click Connect via TubeDesk Cloud**. Saved channels can Switch or Remove. Internal mode names stay out of the UI.  
3. Tokens live in `channels/<channel_id>/token.dpapi` (Windows DPAPI). Cloud tokens refresh through `CloudBrokerCredentials`.  
4. Success → green status; playlists sync available on Publish. Channel switch reloads the active workspace immediately, including the Insights Portal.
5. Status bar polls `nvidia-smi` + RAM on a worker thread. Missing NVIDIA tools hide VRAM instead of showing `0.0/0.0 GB`.

### Analyze
1. Insights → Open AI Portal (uvicorn + browser).  
2. Uses same OAuth token as desktop.

### Process → Review → Publish
1. Queue: add videos → Start.  
2. SEO: inspect/edit/copy → CTR Preview → Send to uploader. Shorts Cutter opens from Queue or Shorts Clip Finder.  
3. Publish: privacy/schedule/playlist → Upload & Schedule. Local captions always exist; YouTube caption insert stays opt-in.

### Reschedule
1. Publish table → privacy = Scheduled → datetime.  
2. Or **Auto-Scheduler** dialog for recurring patterns.

---

## 5. Domain architecture (unchanged contracts)

| Module | Responsibility |
|--------|----------------|
| `core/transcriber.py` | GPU/CPU Whisper + script cleaning |
| `core/seo_generator.py` | Groq structured SEO |
| `core/file_manager.py` | Scan, rename, bundles, export |
| `core/bundle_loader.py` | Discover bundles for Publish |
| `core/image_generator.py` | Thumbnail orchestration; Cloud mode uses `provider_router`, local cascade is ChatGPT/Gemini → Pollinations → Pillow |
| `core/chatgpt_thumbnail.py` / `gemini_thumbnail.py` | Browser engines; Playwright imported lazily. Frozen default build excludes Playwright and falls back cleanly |
| `core/video_editor.py` | Intro detect/merge |
| `core/youtube_uploader.py` | Workspace `token.dpapi`, upload, schedule, thumbs, playlists, AI disclosure retry |
| `core/secret_store.py` | Windows DPAPI (64-bit ctypes) for OAuth tokens |
| `core/channel_workspace.py` | Per-channel isolation + `active_channel.json` |
| `core/youtube_oauth.py` | Cloud broker + BYO connect; `CloudBrokerCredentials` |
| `core/publish_pack.py` | Zero-login Publish Pack export (off GUI thread); plain transcript + captions copy |
| `core/subtitle_exporter.py` | SRT/VTT from Whisper/Cloud segments; ISO/BCP-47 language normalize |
| `core/shorts_cutter.py` | Bundled FFmpeg 9:16 cut, libass probe, Windows-safe cancel |
| `ui/ctr_preview_dialog.py` | Offline feed mock; local/initials avatar only |
| `ui/shorts_cutter_widget.py` | Clip table, burn-in checkbox, Cancel, Open Shorts Folder |
| `core/system_monitor.py` | Hardware stats |
| `portal/*` | Analytics + AI strategist SPA |

Workers (threads) remain the bridge: UI signals → worker → core → UI slots.

---

## 6. Migration strategy

**Phase A (done — 2026-03-11)**  
- Theme module + Adobe shell chrome  
- Workspaces via nav rail + stack; Properties panel  
- Handlers remain in `DesktopMainWindow`  

**Phase B (next)**  
- Extract `workers.py`, `dialogs/scheduler.py`  
- Further split views if `desktop_app.py` grows again  

**Phase C**  
- Harden secrets/deps/docs  
- Unify auto-pilot with Publish scheduler options  
- Optional: embed portal WebEngine later  
- Align portal SPA with Spectrum tokens  

---

## 7. Quality bar

- Dark default looks intentional (not “inverted light”)  
- Accent used sparingly for selection + primary CTAs  
- No purple-on-white / cream-serif AI cliché look  
- Keyboard-friendly focus; clear disabled states  
- Errors surface in status bar + dialogs (not silent `pass`)  
- All previous features reachable in ≤2 clicks from rail  

---

## 8. Decision log

| Decision | Choice | Why |
|----------|--------|-----|
| Default theme | Dark | Matches Premiere/Photoshop muscle memory |
| Nav model | Icon rail + stack | Clearer than emoji tabs + overloaded sidebar |
| Settings | Own full-width workspace | All controls in one place; no permanent right rail |
| Channel status | Top bar | Connect is a product pillar — always visible |
| Brand | TubeDesk (subtitle: YouTube Automation) | Short, suite-like; keep old name in docs during transition |
| Portal | External browser for now | Avoid WebEngine dependency in Phase A |
