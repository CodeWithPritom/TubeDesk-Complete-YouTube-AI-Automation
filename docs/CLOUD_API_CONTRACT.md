# TubeDesk Cloud API Contract (Public)

> Consumed by the open-source desktop client: `core/cloud_client.py`  
> Base URL (production): `https://tubedesk-cloud.vercel.app`  
> Canonical paths: `/api/v1/*` (Vercel also rewrites `/v1/*` → `/api/v1/*`)  
> Override for local testing: `TUBEDESK_CLOUD_URL`  
> Last updated: 2026-12-19

This document is the **public** HTTP contract. Proprietary billing, anti-abuse internals, and provider credentials live in the private cloud repo — not in this desktop tree.

---

## Authentication

```
Authorization: Bearer td_live_<secret>
Accept: application/json
User-Agent: TubeDesk-Desktop/1.0
X-TubeDesk-Job: <optional job title, max 200 chars>
```

| Rule | Detail |
|------|--------|
| Key format | Prefixed `td_live_…` (test keys may use `td_live_test_…`) |
| Missing / revoked key | `401 Unauthorized` |
| Job attribution | Prefer `X-TubeDesk-Job` (`X-VidStudio-Job` accepted during transition); multipart may also send `job_title`; SEO JSON may include `job_title` |
| Never log full keys | Desktop masks keys in UI; servers store SHA-256 hashes only |

---

## Endpoints

### `GET /health`

Unauthenticated liveness probe.

**200**
```json
{ "ok": true, "service": "tubedesk-cloud", "version": "0.1.0" }
```

---

### `GET /api/v1/account/status`  
(also available as `GET /v1/account/status` via rewrite)

**200**
```json
{
  "owner": { "name": "Ada", "email": "ada@example.com" },
  "key": {
    "id": "…",
    "label": "Desktop",
    "preview": "td_live_…abcd",
    "credits_spent_by_this_key": 12,
    "last_used_at": "2026-03-18T12:00:00Z"
  },
  "plan": "trial",
  "trial_active": true,
  "trial_ends_at": "2026-03-21T12:00:00Z",
  "credits_remaining": 87,
  "credits_limit": 100,
  "total_credits_spent": 13,
  "pricing": {
    "transcribe_per_min": 1,
    "seo_per_video": 2,
    "thumbnail_per_image": 5
  }
}
```

| Field | Type | Notes |
|-------|------|--------|
| `plan` | string | `trial`, `starter`, `pro`, … |
| `trial_active` | bool | Dual-capped trial still usable |
| `trial_ends_at` | ISO-8601 or null | 72h wall-clock end |
| `credits_remaining` | int | Spendable balance |
| `credits_limit` | int | Trial or plan ceiling (informational) |
| `owner.email` / `owner.name` | string | Account identity for the active key |
| `key.label` / `key.preview` | string | Named key shown in desktop Settings / status bar |
| `key.credits_spent_by_this_key` | int | Spend attributed to the presented key |
| `pricing` | object | Live credit costs (`transcribe_per_min`, `seo_per_video`, `thumbnail_per_image`) |

---

### `GET /api/v1/usage?limit=25`  
(also `GET /v1/usage`)

**200**
```json
{
  "events": [
    {
      "id": "…",
      "api_key_id": "…",
      "api_key_label": "Desktop",
      "api_key_preview": "td_live_…abcd",
      "action": "transcribe",
      "job_title": "my-video.mp4",
      "units": 5.2,
      "credits_charged": 6,
      "status": "settled",
      "skill_slug": "",
      "created_at": "2026-03-18T12:00:00Z"
    }
  ],
  "key_breakdown": [
    {
      "id": "…",
      "label": "Desktop",
      "preview": "td_live_…abcd",
      "status": "active",
      "credits_spent": 12,
      "last_used_at": "2026-03-18T12:00:00Z"
    }
  ]
}
```

`limit` is clamped to 1–100 (default 25).  
`skill_slug` is empty for classic transcribe/thumbnail jobs and set when a Creator Skill ran. Customer usage never includes upstream provider key IDs or COGS.

---

### `GET /api/v1/skills`

Authenticated with `td_live_...`. Returns active skills unlocked for the caller’s plan.

Desktop: `TubeDeskCloudClient.list_skills()` caches this payload; pass `force_refresh=True` to reload. The SEO **Cloud Creator Skills** panel renders `name`, `description`, `credit_cost`, plus `key.label` / `key.preview` / `owner.email` before any run.

**200**
```json
{
  "skills": [
    {
      "slug": "viral-seo-pack",
      "name": "Viral SEO Pack",
      "category": "seo",
      "description": "…",
      "credit_cost": 2,
      "version": 1
    }
  ],
  "key": { "label": "Main Editing PC", "preview": "td_live_…abcd" },
  "owner": { "email": "ada@example.com" }
}
```

---

### `POST /api/v1/skills/run`

Desktop: `TubeDeskCloudClient.run_skill(...)` sends `X-TubeDesk-Job` and the JSON body below. Success returns the structured `result`, `credits_charged`, `credits_remaining`, `key`, and `owner`.

`Content-Type: application/json`

```json
{
  "skill_slug": "retention-hook-doctor",
  "transcript": "…",
  "topic": "",
  "language": "bn",
  "channel_memory": {},
  "extra_context": "",
  "job_title": "my-video.mp4"
}
```

**200**
```json
{
  "ok": true,
  "skill_slug": "retention-hook-doctor",
  "result": {},
  "credits_charged": 2,
  "credits_remaining": 98,
  "key": { "label": "Main Editing PC", "preview": "td_live_…abcd" },
  "owner": { "email": "ada@example.com" }
}
```

When `viral-seo-pack` is active, `POST /api/v1/seo/generate` uses that skill’s prompt and `credit_cost`.

---

### `POST /api/v1/channel/optimize-profile`

Optimizes a creator's rough Channel DNA notes into reusable positioning, audience, keyword pillars, hook style, and description footer template.

`Content-Type: application/json`

```json
{
  "channel_name": "My Channel",
  "niche": "Tech & Tutorials",
  "primary_language": "English",
  "target_audience": "Beginners learning practical tools",
  "voice_tone": "Educational",
  "thumbnail_style": "Minimal high-contrast product shot",
  "rough_notes": "Short weekly videos about productivity tools.",
  "job_title": "Channel DNA"
}
```

**200**
```json
{
  "ok": true,
  "profile": {
    "positioning": "…",
    "target_audience": "…",
    "keyword_pillars": ["…"],
    "hook_style": "…",
    "description_template": "…"
  },
  "credits_charged": 2,
  "credits_remaining": 98
}
```

Desktop sends plain pre-capped fields; Cloud owns prompt wrapping and anti-injection guards. If a deployment returns HTTP `404`, Desktop shows a friendly non-crashing fallback notice.

---

### `POST /api/v1/transcribe`

Multipart form upload of **pre-compressed** audio (desktop extracts 16 kHz mono Opus/MP3 at ~16–20 kbps).

| Part / field | Required | Notes |
|--------------|----------|--------|
| `audio` (file) | yes | `audio/opus` or `audio/mpeg`; max **4.2 MB** (Vercel body ~4.5 MB) |
| `language` | no | e.g. `bn`, `en`, empty = auto |
| `job_title` | no | Fallback if `X-TubeDesk-Job` absent |
| `chunk_index` / `chunk_count` / `offset_seconds` | no | Desktop metadata when a long file is auto-split. `chunk_index` is 0-based. |

**Desktop safety:** if extracted audio exceeds **3.8 MB**, the client splits it into sequential chunks under 3.8 MB, posts each chunk, then merges timestamped transcripts (offset by chunk start). Temp audio and chunks are always deleted.

**Chunk billing / limits:** each chunk is an independent transcribe (credits settle on that chunk’s duration). Server idempotency keys include `chunk_index` (`…:c{chunk_index}:reserve|refund|adjust|settle_refund`) so chunk 2 never collides with chunk 1. Continuation chunks (`chunk_index > 0`) of the same `job_title` do **not** consume extra per-minute rate-limit slots after the previous chunk settled, so a 45-minute video sending 3–4 rapid chunks is not treated as 3–4 separate RPM hits.

**200**
```json
{
  "text": "Full transcript…",
  "timestamped_text": "00:00 - …\n00:12 - …",
  "segments": [
    { "start": 0.0, "end": 3.2, "text": "…", "timestamp": "00:00" }
  ],
  "duration": 312.5,
  "language": "bn",
  "credits_charged": 6,
  "credits_remaining": 80,
  "chunk_index": 0,
  "chunk_count": 1,
  "offset_seconds": 0
}
```

**Credit guidance (transparent):** typically **1 credit per minute of audio**, minimum **1** credit per request (server is source of truth).

---

### `POST /api/v1/seo/generate`

`Content-Type: application/json`

```json
{
  "filename": "my-video.mp4",
  "transcript": "timestamped or plain transcript…",
  "channel_memory": {
    "entity": {},
    "flavour": {},
    "topics": { "pillars": [], "frequent_topics": [] },
    "tags": { "top_tags": [], "index_terms": [] },
    "agent_brief": "…",
    "seo_directives": "…"
  },
  "language": "bn",
  "extra_instructions": "",
  "duration_seconds": 600,
  "job_title": "my-video.mp4"
}
```

Also accepts multipart with the same field names + optional `X-TubeDesk-Job`.

**200**
```json
{
  "title": "…",
  "summary": "…",
  "description": "…",
  "tags": "comma,separated,tags",
  "thumbnail_prompt": "…",
  "category_suggestion": "Education",
  "credits_charged": 2,
  "credits_remaining": 78
}
```

**Credit guidance:** when `viral-seo-pack` is active, cost equals that skill’s `credit_cost`. Otherwise the server falls back to system/env SEO credits (typically **2**).

Desktop may append a local description footer after receiving this payload.

---

### `POST /api/v1/thumbnail/generate`

Multipart:

| Part / field | Required | Notes |
|--------------|----------|--------|
| `prompt` | yes | Text prompt |
| `character` (file) | no | Optional compressed character reference image |
| `job_title` | no | Fallback if header absent |

**200** raw image bytes (`Content-Type: image/jpeg` or `image/png`) with headers:

```
X-Credits-Remaining: 73
X-Credits-Charged: 5
```

JSON `{ "image_base64": "…", "credits_remaining": 73 }` remains an optional alternate.

**Credit guidance:** typically **5 credits** per successful image.

Cloud implementations must use commercial image APIs — **not** Playwright browser scraping.

---

## Standard error payloads

All errors return JSON:

```json
{
  "message": "Human-readable explanation",
  "code": "unauthorized|payment_required|quota_exceeded|payload_too_large|error",
  "credits_remaining": 0,
  "upgrade_url": "https://tubedesk-cloud.vercel.app/dashboard"
}
```

| HTTP | When | Desktop behavior |
|------|------|------------------|
| **401** | Invalid / revoked / missing key | Settings → re-enter key |
| **402** | Trial expired, 0 credits, unpaid | Upgrade / Get Key dialog (`upgrade_url` when present) |
| **429** | Rate limit / quota | Retry later or upgrade |
| **413** | Audio/image too large | Compress further / split (4.2 MB audio) |
| **408** / network | Timeout | Retry or switch to Local/BYOK |

---

## Idempotency & safety (client expectations)

- Desktop always deletes temp audio in a `finally` block after `/v1/transcribe`.
- Clients should treat `credits_remaining` in success bodies as advisory and re-check `/v1/account/status` after batches.
- Do not send full raw video files to `/api/v1/transcribe` — audio only.
- Send `X-TubeDesk-Job` on mutate endpoints so usage events show a human-readable title.
- Desktop prefers `/api/v1/*` and falls back to `/v1/*` on HTTP 404 for rewrite-only hosts.
- Files larger than 3.8 MB after compression are chunked client-side before upload.

---

## YouTube OAuth broker

Desktop never ships `GOOGLE_CLIENT_SECRET`. Cloud exchanges Google tokens in memory and does **not** store YouTube access or refresh tokens. Never put a `td_live_` key in a browser URL.

Register this Google redirect URI: `<CLOUD_URL>/api/v1/youtube/oauth/callback`.

### `POST /api/v1/youtube/oauth/init`

Auth: `Authorization: Bearer td_live_…`

```json
{ "callback_port": 17865, "state": "desktop-csrf-state" }
```

`callback_port` must be 1024–65535. `state` is 8–256 characters.

**200**
```json
{ "ok": true, "auth_url": "https://tubedesk-cloud.vercel.app/api/v1/youtube/oauth/start?token=<signed_session>" }
```

**503** `{ "code": "cloud_youtube_oauth_not_configured" }` when Google broker env is missing.

### `GET /api/v1/youtube/oauth/start?token=`

Valid signed session (10 min). Redirects the system browser to Google with `access_type=offline`, `prompt=consent`, and YouTube upload/readonly/force-ssl scopes.

### `GET /api/v1/youtube/oauth/callback`

Google redirects here. Cloud validates `state`, exchanges the code, and loads `channels?part=snippet&mine=true`.

- Success: `http://127.0.0.1:<port>/callback?handoff=<aes_gcm>&state=<desktop_state>` (handoff TTL 120s)
- Google cancel / `error=`: `http://127.0.0.1:<port>/callback?error=<error>&state=<desktop_state>`
- Empty channel list: `error=no_youtube_channel`

### `POST /api/v1/youtube/oauth/redeem`

Auth: Bearer key for the **same** user who started the flow.

```json
{ "handoff": "<value from localhost callback>" }
```

Single-use. Returns channel identity plus `access_token` / `refresh_token` and a permanent `token_binding`. Desktop must store tokens and `token_binding` locally (encrypted). Cloud stores **zero** Google tokens.

`token_binding` is `HMAC-SHA256(ENCRYPTION_MASTER_KEY, "${userId}:${sha256(refresh_token)}")`. It does not expire with the 120-second handoff.

### `POST /api/v1/youtube/oauth/refresh`

```json
{ "refresh_token": "…", "token_binding": "…" }
```

Cloud recomputes the HMAC for the authenticated API-key user and the incoming refresh token, then compares with a timing-safe equality check. A missing or mismatched binding is rejected.

**200** `{ "ok": true, "access_token": "…", "expires_in": 3599 }`

### `POST /api/v1/youtube/oauth/revoke`

```json
{ "token": "<refresh_token>", "refresh_token": "<optional alias>", "token_binding": "…" }
```

**200** `{ "ok": true }`

---

## 1-Click Desktop Browser Login (`/desktop-auth`)

Zero raw `td_live_…` keys are ever placed in browser URLs or history:

### `GET /desktop-auth?port=<1024..65535>&state=<16..128_chars>`

Server page (`Cache-Control: no-store, private`). Redirects signed-out users to `/auth?next=<safe_relative_path>`. Displays account email, plan, and remaining credits with an **Approve & Connect TubeDesk Desktop** button.

### `POST /api/auth/desktop-connect`

CSRF-protected (`Origin` must match host) + active session required. Mints a fresh hashed desktop key (`label: "TubeDesk Desktop"`), seals `{ uid, email, api_key, state, exp: +120s }` into an AES-256-GCM single-use `code`, and returns:

```json
{ "redirectUrl": "http://127.0.0.1:<port>/callback?code=<one_time_code>&state=<state>" }
```

### `POST /api/auth/desktop-redeem`

Body (max 8 KB): `{ "code": "<one_time_code>", "state": "<state>" }`. Verifies AES-256-GCM integrity, expiry (`120s` → HTTP `410`), timing-safe `state` match (`400`), and **atomically consumes** the code (`410` on replay). Returns:

```json
{
  "api_key": "td_live_…",
  "email": "creator@example.com",
  "plan": "trial",
  "credits_remaining": 100,
  "credits_limit": 100,
  "trial_active": true,
  "trial_ends_at": "…"
}
```

---

## Local mock (desktop repo)

For offline tests without the private backend:

```text
python -m tests.mock_cloud_server
# http://127.0.0.1:8765
# Keys: td_live_test_trial | td_live_test_expired
```

Set `TUBEDESK_CLOUD_URL=http://127.0.0.1:8765` and Execution Mode → TubeDesk Cloud API.
