# Third-Party Licenses & Notices

TubeDesk's original source code in this repository is licensed under the **MIT License** ([`LICENSE`](LICENSE)).

Prebuilt installers and local runtime environments also include third-party open-source components governed by their respective licenses:

| Component | Purpose | License | Notes |
| --- | --- | --- | --- |
| **PyQt6** | Desktop GUI framework | GPLv3 (or commercial Riverbank license) | Binary installers bundling PyQt6 must comply with GPLv3 obligations. |
| **FFmpeg** (via `imageio-ffmpeg`) | Audio/video processing, Shorts cutting & intro merging | LGPLv2.1+ / GPLv2+ (depends on binary build) | Source & license terms are provided by the upstream FFmpeg project and `imageio-ffmpeg`. |
| **faster-whisper / CTranslate2** | Local speech-to-text transcription | MIT | Model weights downloaded separately from Hugging Face follow OpenAI Whisper / provider terms. |
| **Playwright** | Optional visible browser automation (uses system Chrome/Edge) | Apache-2.0 | No Chromium binary is bundled inside the default installer. |
| **FastAPI / Uvicorn / Pydantic / Jinja2 / httpx** | Localhost Growth Studio (`127.0.0.1`) | MIT / BSD-3-Clause | Bound strictly to loopback interfaces. |
| **Pillow / NumPy / psutil** | Image processing, audio DSP & hardware telemetry | HPND / BSD-3-Clause | — |
| **cryptography** | POSIX AES-256-GCM secret vault | Apache-2.0 OR BSD-3-Clause | — |
| **Google API Python Client / google-auth** | Optional YouTube Data API v3 upload & analytics | Apache-2.0 | Requires user-authorized OAuth consent. |
| **NVIDIA CUDA 12 libraries** *(optional)* | Optional GPU acceleration (`requirements-cuda.txt`) | NVIDIA CUDA EULA | Not bundled in the default Windows installer. |

If you redistribute a binary build of TubeDesk that bundles GPL-licensed components (such as PyQt6 or GPL builds of FFmpeg), you must provide corresponding source code access and license notices as required by those licenses.
