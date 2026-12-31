"""
AI Thumbnail Generation Module.

Primary Engine:  ChatGPT Browser Automation (@createimage with DALL-E)
Fallback Engine: Pollinations AI Free API (Flux / SDXL)

The ChatGPT engine generates far superior thumbnails with the creator's
cartoon character. Pollinations is used as an automatic fallback if
ChatGPT is unavailable or rate-limited.
"""

import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional, Tuple, Callable

try:
    from core.chatgpt_thumbnail import (
        generate_chatgpt_thumbnail,
        _cleanup_profile_locks as _cleanup_chatgpt_locks,
        _check_playwright as _chatgpt_playwright,
        _playwright_unavailable_message as _chatgpt_playwright_msg,
    )
    HAS_CHATGPT_ENGINE = True
except ImportError:
    HAS_CHATGPT_ENGINE = False
    _cleanup_chatgpt_locks = lambda p: None
    _chatgpt_playwright = lambda: False
    _chatgpt_playwright_msg = lambda: "ChatGPT browser engine is not available (Playwright missing)."

try:
    from core.gemini_thumbnail import (
        generate_gemini_thumbnail,
        _cleanup_profile_locks as _cleanup_gemini_locks,
        _check_playwright as _gemini_playwright,
        _playwright_unavailable_message as _gemini_playwright_msg,
    )
    HAS_GEMINI_ENGINE = True
except ImportError:
    HAS_GEMINI_ENGINE = False
    _cleanup_gemini_locks = lambda p: None
    _gemini_playwright = lambda: False
    _gemini_playwright_msg = lambda: "Gemini browser engine is not available (Playwright missing)."


from core.app_paths import user_data_root
from core.browser_session import PROFILE_LOCKED_MESSAGE, browser_profile_dir

_CHARACTER_IMAGE_DIR = str(user_data_root() / "character")

def _find_character_image() -> Optional[str]:
    try:
        from core.channel_workspace import find_workspace_character
        found = find_workspace_character()
        if found:
            return found
    except Exception:
        pass
    char_dir = Path(_CHARACTER_IMAGE_DIR)
    if not char_dir.exists():
        return None
    # Prefer canonical names; keep typo fallback for older installs (characeter.jpg)
    for exact in (
        "character.jpg", "character.jpeg", "character.png", "character.webp",
        "characeter.jpg", "characeter.jpeg",
        "cartoonize image.jpeg", "cartoonize image.jpg", "cartoonize image.png",
    ):
        candidate = char_dir / exact
        if candidate.is_file():
            return str(candidate.resolve())
    for name_pattern in ("cartoonize image.*", "*cartoon*", "*character*", "*avatar*"):
        for f in char_dir.glob(name_pattern):
            if f.is_file() and f.suffix.lower() in (".jpeg", ".jpg", ".png", ".webp"):
                return str(f.resolve())
    for ext in ("*.jpeg", "*.jpg", "*.png", "*.webp"):
        for f in char_dir.glob(ext):
            if f.is_file():
                return str(f.resolve())
    return None


def generate_branded_fallback_thumbnail(
    title: str = "Educational Guide",
    output_path: str = "",
    character_image_path: Optional[str] = None,
    badge_text: str = "FULL TUTORIAL",
) -> Tuple[bool, str]:
    """
    Generates a high-definition 16:9 YouTube thumbnail locally using Pillow.
    Features:
    - 1280x720 widescreen canvas
    - Dark YouTube Studio ambient gradient backdrop with luminous glow
    - Composite of the creator's cartoon avatar on the side
    - High-CTR badge overlay & crisp, bold typography with drop shadow
    Guarantees that a stunning thumbnail is ALWAYS available even if cloud APIs fail or rate limit.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont
        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)

        width, height = 1280, 720
        img = Image.new("RGB", (width, height), color=(15, 23, 42))
        draw = ImageDraw.Draw(img)

        # 1. Dark Studio Gradient Background
        for y in range(height):
            factor = y / height
            r = int(10 + factor * 25)
            g = int(15 + factor * 25)
            b = int(35 + factor * 50)
            draw.line([(0, y), (width, y)], fill=(r, g, b))

        # 2. Ambient Lighting Glow Orbs
        orb = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        orb_draw = ImageDraw.Draw(orb)
        orb_draw.ellipse([(-120, -120), (520, 520)], fill=(59, 130, 246, 50))
        orb_draw.ellipse([(200, 380), (850, 920)], fill=(168, 85, 247, 40))
        img.paste(orb, (0, 0), orb)

        # 3. Composite Creator's Cartoon Avatar Character
        char_p = character_image_path or _find_character_image()
        if char_p and os.path.exists(char_p):
            try:
                char = Image.open(char_p).convert("RGBA")
                c_aspect = char.width / char.height
                c_h = 600
                c_w = int(c_h * c_aspect)
                char_resized = char.resize((c_w, c_h), Image.Resampling.LANCZOS)
                char_x = width - c_w - 40
                char_y = height - c_h
                img.paste(char_resized, (char_x, char_y), char_resized)
            except Exception:
                pass

        # 4. Accent Category Badge
        badge_x, badge_y = 60, 55
        draw.rounded_rectangle([(badge_x, badge_y), (badge_x + 230, badge_y + 44)], radius=8, fill=(239, 68, 68))

        # Font Selection (searches Windows, macOS, and Linux bold fonts cleanly)
        font_bold = None
        font_badge = None
        font_candidates = [
            Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / f_name
            for f_name in ("arialbd.ttf", "impact.ttf", "segoeuib.ttf", "tahoma.ttf")
        ] + [
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Impact.ttf"),
            Path("/Library/Fonts/Arial Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        ]
        for fp in font_candidates:
            if fp.is_file():
                try:
                    font_bold = ImageFont.truetype(str(fp), 52)
                    font_badge = ImageFont.truetype(str(fp), 20)
                    break
                except Exception:
                    pass

        if not font_bold:
            font_bold = ImageFont.load_default()
            font_badge = font_bold

        draw.text((badge_x + 25, badge_y + 11), badge_text, fill=(255, 255, 255), font=font_badge)

        # 5. Word-wrapped Title with High-CTR Drop Shadow
        clean_title = re.sub(r'["\'\(\)\[\]]', '', title).strip()
        words = clean_title.split()
        lines = []
        curr = []
        for w in words:
            curr.append(w)
            if len(" ".join(curr)) > 22:
                lines.append(" ".join(curr))
                curr = []
        if curr:
            lines.append(" ".join(curr))

        y_pos = 140
        for idx, line in enumerate(lines[:3]):
            # First line can have yellow accent, others pure white
            color = (253, 224, 71) if idx == 0 else (255, 255, 255)
            # Drop shadow
            draw.text((63, y_pos + 3), line, fill=(0, 0, 0), font=font_bold)
            draw.text((60, y_pos), line, fill=color, font=font_bold)
            y_pos += 72

        img.save(str(out_file), quality=95)
        if out_file.exists() and out_file.stat().st_size > 3000:
            return True, str(out_file.resolve())
        return False, "Failed to save local fallback thumbnail"
    except Exception as e:
        return False, f"Local fallback thumbnail error: {str(e)}"


def clean_prompt_for_image_api(prompt: str) -> str:
    """
    Cleans Midjourney/DALL-E prompt flags and conflicting text-overlay phrases
    for direct web diffusion image generation APIs.
    """
    if not prompt or not isinstance(prompt, str):
        return "Educational YouTube thumbnail, professional studio lighting, 16:9 widescreen"

    from core.cloud_client import sanitize_diffusion_prompt

    cleaned = sanitize_diffusion_prompt(prompt)

    # Limit to 360 characters to prevent URL 414 URI Too Long errors on GET image APIs
    if len(cleaned) > 360:
        cleaned = cleaned[:360].rsplit(' ', 1)[0]

    return cleaned


def generate_pollinations_thumbnail(
    prompt: str,
    output_path: str,
    width: int = 1280,
    height: int = 720,
    model: str = "sana",
    timeout: int = 45,
    progress_callback: Optional[Callable[[float, str], None]] = None,
    fallback_title: str = "Educational Guide",
    character_image_path: Optional[str] = None,
) -> Tuple[bool, str]:
    """
    Generates a thumbnail using Pollinations AI (free Sana / Turbo models)
    with automatic local branded fallback if online APIs return 402 or fail.
    """
    clean_p = clean_prompt_for_image_api(prompt)
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    # Strategy cascade: (model_name, timeout_sec)
    attempts = [
        (model or "sana", timeout),
        ("turbo", 30),
        ("flux", 30),
    ]

    last_error = "Unknown error"
    for idx, (m_name, t_sec) in enumerate(attempts):
        try:
            if progress_callback:
                progress_callback(
                    0.20 + (idx * 0.15),
                    f"🎨 Generating thumbnail via online AI (Model: {m_name or 'default'}, Attempt {idx + 1}/3)..."
                )

            encoded_prompt = urllib.parse.quote(clean_p)
            params = [f"width={width}", f"height={height}", "nologo=true"]
            if m_name:
                params.append(f"model={m_name}")

            api_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?" + "&".join(params)
            req = urllib.request.Request(
                api_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                }
            )

            with urllib.request.urlopen(req, timeout=t_sec) as response:
                max_img_bytes = 15 * 1024 * 1024
                image_data = response.read(max_img_bytes + 1)
                if len(image_data) > max_img_bytes:
                    raise ValueError("Downloaded image exceeded 15 MB safety limit.")
                if len(image_data) > 1500:
                    with open(out_file, "wb") as f:
                        f.write(image_data)
                    return True, str(out_file.resolve())
                else:
                    last_error = f"Response data too small ({len(image_data)} bytes)"
        except Exception as e:
            last_error = str(e)
            time.sleep(1.5)

    # If online APIs failed or rate-limited (e.g. 402 Payment Required), generate local branded thumbnail
    if progress_callback:
        progress_callback(0.80, f"🎨 Online AI notice: {last_error}. Generating high-definition branded 16:9 thumbnail...")

    loc_ok, loc_path = generate_branded_fallback_thumbnail(
        title=fallback_title or clean_p,
        output_path=output_path,
        character_image_path=character_image_path
    )
    if loc_ok:
        return True, loc_path

    return False, f"Thumbnail generation failed: {last_error}"


def generate_fast_api_thumbnail(
    provider: str,
    prompt: str,
    output_path: str,
    *,
    api_key: str = "",
    seo_title: str = "",
    character_image_path: Optional[str] = None,
    progress_callback: Optional[Callable[[float, str], None]] = None,
    timeout: float = 60.0,
) -> Tuple[bool, str]:
    """Generate a 16:9 thumbnail via Fal.ai, Google Gemini Image API, or OpenAI Image API."""
    import base64
    import json
    import httpx
    from core.cloud_client import sanitize_header_ascii

    prov = str(provider or "").strip().lower()
    clean_key = sanitize_header_ascii(str(api_key or "").strip(), max_len=512)
    if not clean_key:
        from core.ai_gate import get_image_api_key

        clean_key = sanitize_header_ascii(get_image_api_key(prov), max_len=512)
    if not clean_key:
        return False, f"No API key configured for {prov or 'image API'}. Save a key in Settings -> AI & Connections."

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    clean_p = clean_prompt_for_image_api(prompt)

    try:
        if progress_callback:
            progress_callback(0.25, f"[STEP:2/4] Sending Prompt — generating thumbnail via {prov}...")

        if prov == "fal":
            resp = httpx.post(
                "https://fal.run/fal-ai/flux/schnell",
                headers={"Authorization": f"Key {clean_key}", "Content-Type": "application/json; charset=utf-8"},
                content=json.dumps({"prompt": clean_p, "image_size": "landscape_16_9", "num_images": 1}, ensure_ascii=False).encode("utf-8"),
                timeout=timeout,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Fal.ai HTTP {resp.status_code}: {resp.text[:180]}")
            images = resp.json().get("images") or []
            img_url = str(images[0].get("url") or "") if images else ""
            if not img_url:
                raise RuntimeError("Fal.ai returned no image URL.")
            from core.net_guard import download_capped_bytes

            img_bytes = download_capped_bytes(img_url, max_bytes=15 * 1024 * 1024, timeout=30.0)
        elif prov == "openai":
            resp = httpx.post(
                "https://api.openai.com/v1/images/generations",
                headers={"Authorization": f"Bearer {clean_key}", "Content-Type": "application/json; charset=utf-8"},
                content=json.dumps({"model": "gpt-image-1", "prompt": clean_p, "size": "1536x1024", "n": 1}, ensure_ascii=False).encode("utf-8"),
                timeout=timeout,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"OpenAI Images HTTP {resp.status_code}: {resp.text[:180]}")
            item = (resp.json().get("data") or [{}])[0]
            if item.get("b64_json"):
                img_bytes = base64.b64decode(item["b64_json"])
            elif item.get("url"):
                from core.net_guard import download_capped_bytes

                img_bytes = download_capped_bytes(str(item["url"]), max_bytes=15 * 1024 * 1024, timeout=30.0)
            else:
                raise RuntimeError("OpenAI returned no image data.")
        elif prov == "gemini":
            resp = httpx.post(
                "https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict",
                headers={"x-goog-api-key": clean_key, "Content-Type": "application/json; charset=utf-8"},
                content=json.dumps({"instances": [{"prompt": clean_p}], "parameters": {"sampleCount": 1, "aspectRatio": "16:9"}}, ensure_ascii=False).encode("utf-8"),
                timeout=timeout,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Gemini Imagen HTTP {resp.status_code}: {resp.text[:180]}")
            preds = resp.json().get("predictions") or []
            b64 = str(preds[0].get("bytesBase64Encoded") or "") if preds else ""
            if not b64:
                raise RuntimeError("Gemini Imagen returned no image data.")
            img_bytes = base64.b64decode(b64)
        else:
            return False, f"Unsupported image API provider: {prov}"

        if len(img_bytes) < 1000:
            raise RuntimeError("Image response was too small.")
        out_file.write_bytes(img_bytes)
        if progress_callback:
            progress_callback(1.0, f"[STEP:4/4] Saving Thumbnail — saved {out_file.name}")
        return True, str(out_file.resolve())
    except Exception as exc:
        if progress_callback:
            progress_callback(0.85, f"Image API error ({exc}). Falling back to branded thumbnail...")
        return generate_branded_fallback_thumbnail(
            title=seo_title or clean_p,
            output_path=output_path,
            character_image_path=character_image_path,
        )


def generate_local_image_thumbnail(
    prompt: str,
    output_path: str,
    *,
    backend: str = "auto",
    seo_title: str = "",
    character_image_path: Optional[str] = None,
    progress_callback: Optional[Callable[[float, str], None]] = None,
    timeout: float = 90.0,
) -> Tuple[bool, str]:
    """Generate a 16:9 thumbnail via local SD WebUI/Forge (127.0.0.1:7860) or ComfyUI (8188)."""
    import base64
    import json
    import httpx

    target = str(backend or "auto").strip().lower()
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    clean_p = clean_prompt_for_image_api(prompt)

    def _probe(url: str) -> bool:
        try:
            return httpx.get(url, timeout=0.8).status_code < 500
        except Exception:
            return False

    chosen = target
    if chosen == "auto":
        if _probe("http://127.0.0.1:7860/sdapi/v1/sd-models"):
            chosen = "sd_forge"
        elif _probe("http://127.0.0.1:8188/system_stats"):
            chosen = "comfyui"
        else:
            return False, "No local image engine detected. Start SD Forge (127.0.0.1:7860) or ComfyUI (127.0.0.1:8188)."

    try:
        if progress_callback:
            progress_callback(0.25, f"[STEP:3/4] Generating Image — rendering locally via {chosen}...")
        if chosen == "sd_forge":
            resp = httpx.post(
                "http://127.0.0.1:7860/sdapi/v1/txt2img",
                headers={"Content-Type": "application/json; charset=utf-8"},
                content=json.dumps({"prompt": clean_p, "width": 1280, "height": 720, "steps": 20}, ensure_ascii=False).encode("utf-8"),
                timeout=timeout,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"SD Forge HTTP {resp.status_code}")
            images = resp.json().get("images") or []
            if not images:
                raise RuntimeError("SD Forge returned no images.")
            raw_b64 = str(images[0]).split(",", 1)[-1]
            out_file.write_bytes(base64.b64decode(raw_b64))
            if progress_callback:
                progress_callback(1.0, f"[STEP:4/4] Saving Thumbnail — saved {out_file.name}")
            return True, str(out_file.resolve())
        if chosen == "comfyui":
            # Verify ComfyUI server is reachable; workflow JSON varies by installed models
            if not _probe("http://127.0.0.1:8188/system_stats"):
                raise RuntimeError("ComfyUI is not running on 127.0.0.1:8188.")
            return False, (
                "ComfyUI is running on 127.0.0.1:8188. Export or configure your workflow template, "
                "or switch to SD WebUI / Forge or Visible Browser Automation."
            )
        return False, f"Unsupported local image backend: {chosen}"
    except Exception as exc:
        if progress_callback:
            progress_callback(0.85, f"Local image engine notice ({exc}). Creating branded thumbnail...")
        return generate_branded_fallback_thumbnail(
            title=seo_title or clean_p,
            output_path=output_path,
            character_image_path=character_image_path,
        )


def generate_ai_thumbnail(
    prompt: Optional[str] = None,
    output_path: str = "",
    width: int = 1280,
    height: int = 720,
    model: str = "flux",
    timeout: int = 60,
    seo_title: str = "",
    engine: str = "chatgpt",
    thumbnail_prompt: Optional[str] = None,
    engine_choice: Optional[str] = None,
    headless: bool = False,
    character_image_path: Optional[str] = None,
    progress_callback: Optional[Callable[[float, str], None]] = None,
    allow_fallback: bool = True,
) -> Tuple[bool, str]:
    """
    Generates a high-quality 16:9 YouTube thumbnail with multi-tier retries and automatic fallbacks.
    
    Resilient Architecture:
    1. Primary Engine Attempt 1 (ChatGPT or Gemini browser)
    2. Primary Engine Attempt 2 (Auto-Retry on glitch / timeout)
    3. Automatic Fallback Engine: Pollinations AI (Flux / SDXL) if Primary is rate-limited or unavailable.
    """
    effective_prompt = prompt or thumbnail_prompt or "Educational YouTube thumbnail, professional studio lighting, 16:9 widescreen"
    effective_engine = (engine_choice or engine or "chatgpt").lower()

    if "chatgpt" in effective_engine:
        selected_engine = "chatgpt"
    elif "gemini" in effective_engine:
        selected_engine = "gemini"
    else:
        selected_engine = "pollinations"

    out_file = Path(output_path) if output_path else None

    # =========================================================================
    # 1. CHATGPT BROWSER ENGINE (with Retry + Fallback to Pollinations)
    # =========================================================================
    if selected_engine == "chatgpt":
        if HAS_CHATGPT_ENGINE and _chatgpt_playwright():
            # Primary Attempt 1
            if progress_callback:
                progress_callback(0.05, "🤖 Attempting ChatGPT thumbnail generation (Attempt 1/2)...")

            ok, result = generate_chatgpt_thumbnail(
                seo_title=seo_title or "Educational Video",
                thumbnail_prompt=effective_prompt,
                output_path=output_path,
                headless=headless,
                character_image_path=character_image_path,
                progress_callback=progress_callback,
            )

            if ok and out_file and out_file.exists() and out_file.stat().st_size > 2000:
                return True, result

            if result == PROFILE_LOCKED_MESSAGE:
                return False, result

            # Primary Attempt 2 (Auto-Retry after lock cleanup)
            if progress_callback:
                progress_callback(0.08, f"⚠️ ChatGPT attempt 1 notice: {result}. Retrying ChatGPT in 4 seconds (Attempt 2/2)...")

            time.sleep(4.0)
            try:
                profile_dir = str(browser_profile_dir("chatgpt"))
                _cleanup_chatgpt_locks(profile_dir)
            except Exception:
                pass

            ok2, result2 = generate_chatgpt_thumbnail(
                seo_title=seo_title or "Educational Video",
                thumbnail_prompt=effective_prompt,
                output_path=output_path,
                headless=headless,
                character_image_path=character_image_path,
                progress_callback=progress_callback,
            )

            if ok2 and out_file and out_file.exists() and out_file.stat().st_size > 2000:
                return True, result2

            last_msg = result2
        else:
            last_msg = _chatgpt_playwright_msg()

        if not allow_fallback:
            return False, last_msg

        # AUTOMATIC FALLBACK: Pollinations AI
        if progress_callback:
            progress_callback(0.15, f"🔄 ChatGPT unavailable ({last_msg}). Automatically falling back to online AI / branded generator to guarantee thumbnail...")

        return generate_pollinations_thumbnail(
            prompt=effective_prompt,
            output_path=output_path,
            width=width,
            height=height,
            model=model or "sana",
            timeout=timeout,
            progress_callback=progress_callback,
            fallback_title=seo_title or effective_prompt,
            character_image_path=character_image_path,
        )

    # =========================================================================
    # 2. GEMINI BROWSER ENGINE (with Retry + Fallback to Pollinations)
    # =========================================================================
    elif selected_engine == "gemini":
        if HAS_GEMINI_ENGINE and _gemini_playwright():
            # Primary Attempt 1
            if progress_callback:
                progress_callback(0.05, "🤖 Attempting Gemini Imagen 3 thumbnail generation (Attempt 1/2)...")

            ok, result = generate_gemini_thumbnail(
                seo_title=seo_title or "Educational Video",
                thumbnail_prompt=effective_prompt,
                output_path=output_path,
                headless=headless,
                character_image_path=character_image_path,
                progress_callback=progress_callback,
            )

            if ok and out_file and out_file.exists() and out_file.stat().st_size > 2000:
                return True, result

            if result == PROFILE_LOCKED_MESSAGE:
                return False, result

            # Primary Attempt 2 (Auto-Retry after lock cleanup)
            if progress_callback:
                progress_callback(0.08, f"⚠️ Gemini attempt 1 notice: {result}. Retrying Gemini in 4 seconds (Attempt 2/2)...")

            time.sleep(4.0)
            try:
                profile_dir = str(browser_profile_dir("gemini"))
                _cleanup_gemini_locks(profile_dir)
            except Exception:
                pass

            ok2, result2 = generate_gemini_thumbnail(
                seo_title=seo_title or "Educational Video",
                thumbnail_prompt=effective_prompt,
                output_path=output_path,
                headless=headless,
                character_image_path=character_image_path,
                progress_callback=progress_callback,
            )

            if ok2 and out_file and out_file.exists() and out_file.stat().st_size > 2000:
                return True, result2

            last_msg = result2
        else:
            last_msg = _gemini_playwright_msg()

        if not allow_fallback:
            return False, last_msg

        # AUTOMATIC FALLBACK: Pollinations AI
        if progress_callback:
            progress_callback(0.15, f"🔄 Gemini unavailable ({last_msg}). Automatically falling back to online AI / branded generator to guarantee thumbnail...")

        return generate_pollinations_thumbnail(
            prompt=effective_prompt,
            output_path=output_path,
            width=width,
            height=height,
            model=model or "sana",
            timeout=timeout,
            progress_callback=progress_callback,
            fallback_title=seo_title or effective_prompt,
            character_image_path=character_image_path,
        )

    # =========================================================================
    # 3. POLLINATIONS AI (Direct Selection)
    # =========================================================================
    if progress_callback:
        progress_callback(0.20, "🎨 Generating thumbnail via online AI generator...")

    return generate_pollinations_thumbnail(
        prompt=effective_prompt,
        output_path=output_path,
        width=width,
        height=height,
        model=model or "sana",
        timeout=timeout,
        progress_callback=progress_callback,
        fallback_title=seo_title or effective_prompt,
        character_image_path=character_image_path,
    )

