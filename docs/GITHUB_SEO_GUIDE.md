# GitHub SEO kit — TubeDesk Desktop

Copy-paste values for the public `tubedesk-desktop` repository, About box, Topics, Release, and social preview.

## Repository name

```
tubedesk-desktop
```

Keep the private cloud repo name as `tubedesk-cloud`. Do not publish `_vidstudio_cloud/` in this public tree.

## About description (under 160 characters)

```
Open-source YouTube automation studio for Windows: local Whisper GPU, AI SEO, thumbnails, batch upload, and Cloud Creator Skills.
```

Character count: 129.

Website field (when the Cloud portal is live):

```
https://tubedesk-cloud.vercel.app
```

## GitHub Topics (18, ordered by search demand)

Paste these exact topic slugs:

```
youtube-automation
youtube
faster-whisper
whisper
youtube-seo
thumbnail-generator
open-source
python
pyqt6
video-processing
youtube-uploader
batch-processing
content-creation
ai
groq
windows
transcription
creator-tools
```

## GitHub Release `v0.7.1`

**Release title**

```
TubeDesk v0.7.1 — Global Creator-First YouTube Automation Studio for Windows
```

**Tag**

```
v0.7.1
```

**Assets**

- `TubeDesk-Setup-x64.exe` (preferred installer)
- Optional: zip of `dist\TubeDesk\` if you publish a portable onedir build

**Release notes template**

```markdown
## TubeDesk v0.5.0

TubeDesk is an open-source YouTube automation studio for Windows.

### Highlights
- Local faster-whisper GPU/CPU transcription across 99+ languages with compatibility guidance
- AI YouTube SEO packages from Groq + your channel memory
- YouTube thumbnail generator with Cloud / Pollinations / Pillow fallbacks
- Batch upload, playlists, and scheduling
- Optional TubeDesk Cloud Key (`td_live_…`) with a 3-day / 100-credit trial
- Cloud Creator Skills for SEO, retention hooks, Shorts, and more

### Install
1. Download `TubeDesk-Setup-x64.exe`
2. Run the per-user installer
3. Launch **TubeDesk** from Start Menu or Desktop
4. User data lives in `%LOCALAPPDATA%\TubeDesk`

### Developer source
```powershell
.\SETUP.bat
copy .env.example .env
# set GROQ_API_KEY
.\START.bat
```

### Checksums
- SHA256 `TubeDesk-Setup-x64.exe`: `<paste after build>`

### Notes
- Local / BYOK remains free and default
- Do not upload `.env`, OAuth JSON, tokens, or `_vidstudio_cloud/`
```

## Social Preview checklist

GitHub → Settings → General → Social preview:

1. Use a **1280×640** (or 1200×630) dark charcoal image with TubeDesk + `#1473e6`
2. Show the tagline: `Open-Source YouTube Automation Studio — Local Whisper GPU, AI SEO, Thumbnails & Cloud Creator Skills`
3. Include `Free Open-Source Desktop + 3-Day Cloud Key Trial`
4. Confirm the README H1 matches the repo About description
5. After the first public Release, open the repo URL in an X/LinkedIn/Discord preview debugger and confirm the image, title, and description

## Discoverability extras

- Pin this repo on the founder GitHub profile
- Link the Cloud landing page from the README (live at `https://tubedesk-cloud.vercel.app`)
- Public repository: `https://github.com/CodeWithPritom/tubedesk-Complete-Automation-`
- Keep `docs/CLOUD_API_CONTRACT.md` public; keep Appwrite keys private
