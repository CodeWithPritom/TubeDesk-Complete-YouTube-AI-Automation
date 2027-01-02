# Contributing to TubeDesk

Thank you for helping build **TubeDesk** — the free, open-source VidIQ / 1of10 alternative and Audio-First YouTube Automation Studio for **Windows, macOS, and Linux**! Every bug report, doc fix, test, and focused PR helps creators worldwide.

Please read our [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) and [`SECURITY.md`](SECURITY.md) before participating.

---

## Quick Start for Contributors

### 1. Find an issue or start a discussion
- Browse [`good first issue`](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) tickets and leave a short comment to claim one before writing code.
- For larger feature ideas, open a [Discussion](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/discussions) or [Feature Request](https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/issues/new/choose) first so we align on scope.

### 2. Fork, clone & branch
```powershell
git clone https://github.com/<your-username>/TubeDesk-Complete-YouTube-AI-Automation.git
cd TubeDesk-Complete-YouTube-AI-Automation
git checkout -b feat/short-description   # or fix/... or docs/...
```

### 3. Set up your local environment (Windows, macOS, or Linux · Python 3.11 or 3.12)
```powershell
# Windows (PowerShell)
python -m venv venv
.\venv\Scripts\pip install --upgrade pip
.\venv\Scripts\pip install -r requirements.txt
.\venv\Scripts\python.exe main.py
```

On macOS/Linux, run `./install.sh` (or create a venv and run `pip install -r requirements.txt`). For optional NVIDIA CUDA 12 GPU acceleration on Windows/Linux x86_64, install `pip install -r requirements-cuda.txt`.

Copy `.env.example` → `.env` if you want env defaults (optional — you can configure Local Ollama, Free BYOK keys, or Cloud directly inside **Settings → AI & Connections**).

### 4. Run all verification checks before opening a PR
GitHub Actions CI runs these automatically on every PR:

```powershell
# Full unit test suite
.\venv\Scripts\python.exe -m unittest discover -s tests -q

# Headless app boot & module self-check
.\venv\Scripts\python.exe main.py --self-check

# Leak Guard (scans shipped files for secrets, tokens, or personal data)
.\venv\Scripts\python.exe build\scan_release.py --dist dist\TubeDesk --repo .
```

*(If you haven't built `dist\TubeDesk` locally, stage `main.py`, `config.py`, `core`, `ui`, `portal`, `assets`, `.env.example`, and `client_secrets.example.json` into a temp folder and pass it to `--dist` — see [`.github/workflows/ci.yml`](.github/workflows/ci.yml).)*

### 5. Open a Pull Request
Fill out the PR template completely, link the related issue (`Closes #...`), and attach Dark & Light mode screenshots for any UI change.

---

## Core Architecture Guardrails

Every PR must preserve these non-negotiable project principles:

| Guardrail | What it means |
|-----------|---------------|
| **Zero-Bloat / CPU-Friendly** | Do **not** add PyTorch, Vision LLMs, or multi-GB ML runtime dependencies to the installer. Stick to bundled FFmpeg (`-vn`), `faster-whisper`, NumPy, and Python stdlib. |
| **Zero Silent Upload Rule** | Never upload or publish videos to YouTube automatically without explicit user confirmation, and always preserve `DEFAULT_YOUTUBE_PRIVACY = "private"`. |
| **Zero Secrets or PII** | Never commit `.env`, `client_secrets.json`, `youtube_token.json`, `*.dpapi`, `data/`, `channels/`, `browser_profiles/`, or real API keys. |
| **Windows & Loopback Safety** | Always use `windows_no_window_kwargs()` on Windows subprocesses (zero `shell=True`). Bind local FastAPI Growth Studio and OAuth callbacks strictly to `127.0.0.1` with CSRF + `no-store`. |
| **Spectrum UI & Qt Hygiene** | Keep Spectrum Dark (`#1d1d1d` / `#1473e6`) and Creator Light themes (no purple gradients). Escape literal ampersands as `&&` in interactive Qt widgets inside `ui/*.py` (enforced by tests). |
| **Open-Core Boundary** | This repository is the public desktop studio only. Keep optional Cloud interactions strictly aligned with [`docs/CLOUD_API_CONTRACT.md`](docs/CLOUD_API_CONTRACT.md). |

---

## AI-Assisted & Spam PR Policy

We welcome contributors who use AI coding assistants responsibly — **however**, low-effort, unreviewed, untested, or drive-by AI-generated spam PRs will be closed without review.

Please make sure that:
1. You have **read and understood every line** in your diff.
2. You actually **ran the code and test suite** on your machine (no fabricated test logs).
3. Your PR solves a **real, focused issue** without unnecessary refactors or invented documentation clutter.

---

## License

By contributing to TubeDesk, you agree that your contributions are licensed under the **MIT License** ([`LICENSE`](LICENSE)).
