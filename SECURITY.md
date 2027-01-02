# Security Policy

Thank you for helping keep **TubeDesk Desktop** and its creator community safe.

## Supported Versions

| Version | Supported |
| ------- | --------- |
| `0.8.x` | Yes |
| `0.7.x` | Yes |
| `< 0.7.0` | No (please upgrade to the latest release) |

## Reporting a Vulnerability

**Please do not open a public GitHub issue for exploitable security vulnerabilities.**

Instead, report vulnerabilities privately via:

- **GitHub Security Advisories (preferred):**  
  https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/security/advisories/new

Please include:
1. TubeDesk version and operating system (Windows, macOS, or Linux).
2. Clear reproduction steps or a minimal proof of concept.
3. Affected file(s) or endpoint(s) (desktop core, local portal, updater, or packaging).
4. Impact assessment (e.g., local privilege issue, token exposure, SSRF, XSS, or checksum bypass).

### Response Timeline

- **Acknowledgement:** Within **72 hours**.
- **Assessment & Fix Target:** **7–14 days** for confirmed vulnerabilities, depending on severity.
- **Disclosure:** Once a patched release is published, we will coordinate credit if desired.

## Security Design Overview

- **Encrypted Local Secret Vault:** On Windows, BYO AI keys (`ai_keys.dpapi`) and YouTube OAuth tokens (`token.dpapi`) are encrypted per-user via **DPAPI**. On macOS/Linux, secrets use **AES-256-GCM** authenticated encryption with an atomically created `0600` per-user key. Plaintext keys are never written into git or the local browser portal.
- **Loopback-Only Local Services:** Both the local Growth Studio portal (`127.0.0.1`) and local OAuth loopback callbacks bind exclusively to loopback interfaces with strict `Origin`/`Referer`/`Sec-Fetch-Site` CSRF protection and `Cache-Control: no-store`.
- **Hardened Auto-Updater:** Downloads only over HTTPS from the official `github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/download/` prefix with per-hop redirect host allowlisting, 450 MB size cap, PE `MZ` header check, and streaming SHA-256 verification (temp files deleted immediately on mismatch).
- **Privacy-First Opt-Out Telemetry:** Anonymous product analytics are opt-out in **Settings → Advanced**, use a purely random UUIDv4 `install_id`, and strictly forbid video titles, transcripts, channel names, file paths, emails, or API keys.
- **Automated Leak Guard:** Every release build runs `build/scan_release.py` to fail packaging if `.env`, OAuth secrets, token files, browser profiles, or personal strings appear in `dist/`.

## Scope

This policy covers the open-source **TubeDesk Desktop** repository (`TubeDesk-Complete-YouTube-AI-Automation`). Optional hosted services (such as TubeDesk Cloud) are maintained in a separate private repository; you may still report suspected Cloud security issues privately through GitHub Security Advisories above.
