# Build TubeDesk for Windows

This document builds the lean onedir app (`dist\TubeDesk\TubeDesk.exe`) and the per-user installer (`dist\installer\TubeDesk-Setup-x64.exe`).

## Prerequisites

1. Windows 10/11 x64
2. Project venv (`python -m venv venv` + `.\venv\Scripts\pip install -r requirements.txt`, Python 3.11 or 3.12)
3. [Inno Setup 6](https://jrsoftware.org/isinfo.php) if you want the Setup `.exe` (optional for the onedir build)
4. Disk space: default CPU/Cloud build should stay far below a multi-GB torch bundle

PyInstaller is a **build-only** tool. `build\build_exe.ps1` installs it into the venv when needed.

## One-command build

From the repo root (PowerShell):

```powershell
.\build\build_exe.ps1
```

The script:

1. Reads `APP_VERSION` from `config.py`
2. Installs PyInstaller into `venv` if missing
3. Runs `build\tubedesk.spec` (`--onedir --windowed`)
4. Runs Leak Guard on `dist\TubeDesk\` and fails if personal files or founder secrets are present
5. Executes `dist\TubeDesk\TubeDesk.exe --self-check`
6. Re-runs `--fresh-profile %TEMP%\TubeDeskFresh_* --self-check` and confirms founder keys did not leak into the clean profile
7. If `ISCC.exe` is on `PATH` or in a standard Inno Setup 6 folder, compiles the installer with `/DMyAppVersion=<APP_VERSION>`

Optional GPU DLL bundle (larger):

```powershell
$env:TUBEDESK_BUNDLE_CUDA = "1"
.\build\build_exe.ps1
```

Default builds **exclude** torch, Streamlit, pandas, pyarrow, and Playwright (including the ~95 MB `node.exe` driver). Altair, pydeck, tornado, and unused PyQt6 modules (`QtQml`, `QtQuick`, `QtWebEngine*`, `Qt3D*`, `QtMultimedia*`) are also excluded if they appear. Local ChatGPT/Gemini browser thumbnails remain available on **source** installs with Playwright + Chromium. Frozen copies fall back to Cloud, Pollinations, or a Pillow branded thumbnail.

## Outputs

| Artifact | Path |
|----------|------|
| App folder | `dist\TubeDesk\` |
| Windowed exe | `dist\TubeDesk\TubeDesk.exe` |
| Installer | `dist\installer\TubeDesk-Setup-x64.exe` |
| Work files | `build_temp\` (gitignored) |

User data for installed builds lives in `%LOCALAPPDATA%\TubeDesk` (`data\`, `logs\`, `.env`, `client_secrets.json`, `youtube_token.json`, `character\`, `intro\`). Use Settings → **Open Data Folder**.

## Clean-machine test checklist

1. Copy `TubeDesk-Setup-x64.exe` to a PC **without** the repo or venv.
2. Install as a standard user (UAC prompt only if elevation is requested).
3. Launch from Start Menu / Desktop. Confirm no console window, splash, then MainWindow.
4. Settings → Open Data Folder → `%LOCALAPPDATA%\TubeDesk`.
5. Place `client_secrets.json`, optional `intro\intro.mp4`, and `character\character.jpg` in that folder.
6. Insights Portal opens `http://127.0.0.1:8000` (frozen `--portal-server` child).
7. Download a Whisper `tiny` model and confirm it lands in `%LOCALAPPDATA%\TubeDesk\data\models\tiny\`.
8. Uninstall. Confirm `%LOCALAPPDATA%\TubeDesk` remains unless you opt in to delete it.
9. Reinstall a newer Setup with the same AppId and confirm it upgrades in place.

`--self-check` on the build machine must print/log success and exit 0. It verifies bundle/user roots, `assets\tubedesk.ico`, portal template/CSS, `imageio_ffmpeg`, `portal.server`, and `core.transcriber`.

## GitHub Releases

1. Bump `APP_VERSION` in `config.py`.
2. Run `.\build\build_exe.ps1`.
3. Create a GitHub Release tagged `vX.Y.Z`.
4. Upload `TubeDesk-Setup-x64.exe` (and optionally a zip of `dist\TubeDesk\`).
5. Note the SHA256 of the Setup file in the release notes.

Do **not** upload `.env`, OAuth JSON, tokens, `%LOCALAPPDATA%` data, or `_vidstudio_cloud\`.

## SmartScreen and code signing

Unsigned Setup files often trigger Windows SmartScreen (“Windows protected your PC”). That is expected until the binary is signed and has reputation.

For free OSS signing, apply to [SignPath.io](https://signpath.io/) Foundation / OSS and sign both `TubeDesk.exe` and `TubeDesk-Setup-x64.exe` before publishing a Release. Signing does not replace the SmartScreen reputation warm-up, but it removes the “unknown publisher” warning once the cert is trusted.

Until signing is in place, document SmartScreen **More info → Run anyway** on the Release page.
