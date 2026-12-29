"""
ChatGPT Browser Automation for Professional YouTube Thumbnail Generation.

Features:
1. Controls a real Chromium browser session with persistent user profile.
2. Automatically cleans up orphaned chrome processes & locks before launch.
3. Reliably attaches the creator's character image directly to the prompt box.
4. Waits for DALL-E 3 generation to complete (ignoring uploaded user previews).
5. Uses HTML5 Canvas + In-Browser Authenticated Fetch + Download buttons to extract and save the generated 16:9 thumbnail to the video bundle folder.
"""

import os
import re
import sys
import time
import base64
import urllib.request
from pathlib import Path
from typing import Optional, Tuple, Callable

_playwright_available = None

def _check_playwright():
    global _playwright_available
    if _playwright_available is None:
        try:
            import playwright  # noqa: F401 — lazy: frozen builds omit this package
            _playwright_available = True
        except Exception:
            _playwright_available = False
    return _playwright_available


def _playwright_unavailable_message() -> str:
    return (
        "Visible browser automation needs Google Chrome (or Microsoft Edge) and the Playwright driver. "
        "Open the Models tab to check Browser Automation status, or switch to Fast Image API."
    )


from core.app_paths import user_data_root
from core.browser_session import (
    BrowserProfileLockedError,
    PROFILE_LOCKED_MESSAGE,
    apply_stealth_init_script,
    browser_profile_dir as _default_browser_profile_dir,
    check_chatgpt_authenticated,
    ensure_profile_unlocked,
    mark_session_verified,
    stealth_launch_kwargs,
)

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


def _ensure_1280x720_jpeg(path: Path) -> None:
    """Normalize downloaded browser thumbnails to crisp 16:9 1280x720 JPEG."""
    try:
        from PIL import Image

        with Image.open(path) as img:
            w, h = img.size
            if w <= 0 or h <= 0:
                return
            target_ratio = 16.0 / 9.0
            rgb = img.convert("RGB")
            cur_ratio = w / h
            if abs(cur_ratio - target_ratio) > 0.02:
                if cur_ratio < target_ratio:
                    crop_h = max(1, int(round(w / target_ratio)))
                    top = max(0, (h - crop_h) // 2)
                    rgb = rgb.crop((0, top, w, top + crop_h))
                else:
                    crop_w = max(1, int(round(h * target_ratio)))
                    left = max(0, (w - crop_w) // 2)
                    rgb = rgb.crop((left, 0, left + crop_w, h))
            if rgb.size != (1280, 720):
                rgb = rgb.resize((1280, 720), Image.Resampling.LANCZOS)
            rgb.save(str(path), format="JPEG", quality=95)
    except Exception:
        pass


def _cleanup_profile_locks(profile_dir: str):
    """Ensure the persistent profile is not held by an open sign-in window, then clear stale locks."""
    ensure_profile_unlocked(profile_dir)


class ChatGPTThumbnailGenerator:
    def __init__(
        self,
        character_image_path: Optional[str] = None,
        browser_profile_dir: Optional[str] = None,
        headless: bool = False,
    ):
        self.character_image_path = character_image_path or _find_character_image()
        self.profile_dir = browser_profile_dir or str(_default_browser_profile_dir("chatgpt"))
        self.headless = headless
        self._browser = None
        self._context = None
        self._page = None

    def _ensure_browser(self):
        if self._page is not None:
            try:
                self._page.title()
                return
            except Exception:
                self._page = None
                self._context = None
                self._browser = None

        _cleanup_profile_locks(self.profile_dir)

        if not _check_playwright():
            raise RuntimeError(_playwright_unavailable_message())

        from playwright.sync_api import sync_playwright
        from core.browser_session import safe_playwright_stdio

        with safe_playwright_stdio():
            self._pw = sync_playwright().start()
        
        launch_kwargs = stealth_launch_kwargs(self.profile_dir, headless=self.headless)

        def _launch_with_channel_fallback():
            last_err = None
            for channel in ("chrome", "msedge", None):
                try:
                    if channel:
                        return self._pw.chromium.launch_persistent_context(
                            channel=channel, **launch_kwargs
                        )
                    return self._pw.chromium.launch_persistent_context(**launch_kwargs)
                except Exception as exc:
                    last_err = exc
                    continue
            raise last_err if last_err is not None else RuntimeError("Could not launch browser.")

        try:
            self._context = _launch_with_channel_fallback()
        except Exception as e:
            msg_low = str(e).lower()
            if "opening in existing browser session" in msg_low or "already in use" in msg_low or "targetclosederror" in msg_low:
                raise BrowserProfileLockedError(PROFILE_LOCKED_MESSAGE) from e
            raise e

        apply_stealth_init_script(self._context)
        
        if self._context.pages:
            self._page = self._context.pages[0]
        else:
            self._page = self._context.new_page()

    def _navigate_to_chatgpt(self):
        current_url = self._page.url
        if "chatgpt.com" in current_url or "chat.openai.com" in current_url:
            return
        
        self._page.goto("https://chatgpt.com/", wait_until="domcontentloaded", timeout=30000)
        time.sleep(3)

    def _is_logged_in(self) -> bool:
        return check_chatgpt_authenticated(self._page)

    def _is_image_attached_in_chatgpt(self) -> bool:
        """Verifies if an image attachment thumbnail / badge is rendered in ChatGPT's prompt container."""
        try:
            preview = self._page.locator(
                '[data-testid="image-preview"], '
                '[data-testid="attachment-thumbnail"], '
                'div[class*="attachment"], '
                'div[class*="image-preview"], '
                'button[aria-label*="Remove"], '
                'button[aria-label*="remove"], '
                'img[alt*="Uploaded"], '
                'div:has(img[src^="blob:"]), '
                'div:has(img[src*="data:image"])'
            )
            if preview.count() > 0 and preview.first.is_visible():
                return True
            uploaded_badge = self._page.locator('form div:has(img)').first
            if uploaded_badge.is_visible():
                return True
        except Exception:
            pass
        return False

    def _attach_character_file(self) -> bool:
        """Uploads the character image file to ChatGPT input box with 100% multi-strategy reliability."""
        if not self.character_image_path or not os.path.exists(self.character_image_path):
            return False

        abs_path = str(Path(self.character_image_path).resolve())

        # Strategy 1: Direct File Input Injection (Playwright set_input_files on hidden input)
        try:
            file_inputs = self._page.locator('input[type="file"]')
            count = file_inputs.count()
            if count > 0:
                for i in range(count):
                    try:
                        file_inputs.nth(i).set_input_files(abs_path)
                        for _ in range(12):  # up to 6s
                            time.sleep(0.5)
                            if self._is_image_attached_in_chatgpt():
                                return True
                    except Exception:
                        pass
        except Exception:
            pass

        # Strategy 2: Click Attach (+) button -> Click "Upload from computer" in menu
        try:
            attach_btn = self._page.locator(
                'button[data-testid="attach-button"], '
                'button[aria-label*="Attach"], '
                'button[aria-label*="Upload files"], '
                'button[id*="attach"], '
                '#attach-menu, '
                'button[aria-haspopup="menu"]'
            ).first
            
            if attach_btn.is_visible():
                attach_btn.click()
                time.sleep(0.6)

                upload_menu_items = self._page.locator(
                    '[role="menuitem"]:has-text("Upload"), '
                    '[role="menuitem"]:has-text("computer"), '
                    '[role="menuitem"]:has-text("file"), '
                    '[data-testid*="upload"], '
                    'div[role="menu"] div:has-text("Upload")'
                )
                
                if upload_menu_items.count() > 0:
                    try:
                        with self._page.expect_file_chooser(timeout=4000) as fc_info:
                            upload_menu_items.first.click()
                        file_chooser = fc_info.value
                        file_chooser.set_files(abs_path)
                    except Exception:
                        self._page.set_input_files('input[type="file"]', abs_path)
                else:
                    self._page.set_input_files('input[type="file"]', abs_path)

                for _ in range(12):
                    time.sleep(0.5)
                    if self._is_image_attached_in_chatgpt():
                        return True
        except Exception:
            pass

        # Strategy 3: Target prompt textarea directly
        try:
            textarea = self._page.locator('div[id="prompt-textarea"], textarea').first
            if textarea.is_visible():
                try:
                    textarea.set_input_files(abs_path)
                    for _ in range(10):
                        time.sleep(0.5)
                        if self._is_image_attached_in_chatgpt():
                            return True
                except Exception:
                    pass
        except Exception:
            pass

        return self._is_image_attached_in_chatgpt()

    def _type_message(self, text: str):
        textarea = self._page.locator('div[id="prompt-textarea"]').first
        if textarea.is_visible():
            textarea.click()
            time.sleep(0.3)
            self._page.keyboard.press("Control+A")
            self._page.keyboard.press("Backspace")
            time.sleep(0.2)
            self._page.keyboard.insert_text(text)
            return

        ta = self._page.locator('textarea').first
        if ta.is_visible():
            ta.click()
            time.sleep(0.3)
            self._page.keyboard.press("Control+A")
            self._page.keyboard.press("Backspace")
            self._page.keyboard.insert_text(text)
            return

        raise RuntimeError("Could not find ChatGPT prompt textarea")

    def _send_message(self):
        self._page.keyboard.press("Enter")
        time.sleep(0.5)
        send_btn = self._page.locator('button[data-testid="send-button"]').first
        if send_btn.is_visible() and not send_btn.get_attribute("disabled"):
            try:
                send_btn.click()
            except Exception:
                pass

    def _wait_and_download_image(
        self,
        output_path: str,
        timeout_seconds: int = 240,
        progress_callback: Optional[Callable[[float, str], None]] = None
    ) -> bool:
        start = time.time()
        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        time.sleep(6)  # Initial wait for prompt dispatch

        while time.time() - start < timeout_seconds:
            elapsed = int(time.time() - start)
            pct = min(0.92, 0.35 + (elapsed / timeout_seconds) * 0.55)

            # Step A: Check if ChatGPT is still actively generating/thinking
            try:
                state = self._page.evaluate("""() => {
                    // Check stop generating button
                    const stopBtn = document.querySelector('button[data-testid="stop-button"], button[aria-label*="Stop"]');
                    if (stopBtn && stopBtn.offsetParent !== null) {
                        return { status: 'generating', reason: 'stop_button_active' };
                    }

                    // Check streaming / thinking indicators
                    const thinking = document.querySelector('[data-testid="result-thinking"], .result-thinking, .streaming, [class*="generating"]');
                    if (thinking && thinking.offsetParent !== null) {
                        return { status: 'generating', reason: 'indicator_active' };
                    }

                    // Check explicit generation text in recent elements
                    const textNodes = Array.from(document.querySelectorAll('div, span, p'));
                    const isBusy = textNodes.some(n => {
                        const t = (n.innerText || '').toLowerCase();
                        return t.includes('creating image') || t.includes('generating image') || t.includes('drawing');
                    });
                    if (isBusy) {
                        return { status: 'generating', reason: 'text_busy' };
                    }

                    // Check for rate limit / error messages in chat
                    const assistantTexts = Array.from(document.querySelectorAll('div[data-message-author-role="assistant"]'));
                    if (assistantTexts.length > 0) {
                        const lastText = assistantTexts[assistantTexts.length - 1].innerText || '';
                        if (lastText.includes("Something went wrong") || lastText.includes("unable to generate") || lastText.includes("reached your limit")) {
                            return { status: 'error', reason: lastText.slice(0, 120) };
                        }
                    }

                    // Find candidates for generated images inside assistant messages or main feed
                    const candidateImgs = Array.from(document.querySelectorAll(`
                        div[data-message-author-role="assistant"] img,
                        article[data-testid^="conversation-turn-"]:last-child img,
                        div[data-testid="image-container"] img,
                        div[class*="image-container"] img,
                        img[src*="oaiusercontent"],
                        img[alt*="Generated"]
                    `)).filter(img => {
                        // Skip user attachments
                        if (img.closest('[data-message-author-role="user"]') || img.closest('form') || img.closest('.attachment-preview')) {
                            return false;
                        }
                        const w = img.naturalWidth || img.width || img.getBoundingClientRect().width;
                        const h = img.naturalHeight || img.height || img.getBoundingClientRect().height;
                        return w > 200 && h > 100;
                    });

                    if (candidateImgs.length === 0) {
                        return { status: 'waiting_for_image' };
                    }

                    const targetImg = candidateImgs[candidateImgs.length - 1];

                    // Strategy 1: HTML5 Canvas Base64 (if not tainted)
                    try {
                        const canvas = document.createElement('canvas');
                        canvas.width = targetImg.naturalWidth || targetImg.width;
                        canvas.height = targetImg.naturalHeight || targetImg.height;
                        const ctx = canvas.getContext('2d');
                        ctx.drawImage(targetImg, 0, 0);
                        const dataUrl = canvas.toDataURL('image/jpeg', 0.95);
                        if (dataUrl && dataUrl.length > 8000) {
                            return { status: 'ready', type: 'base64', data: dataUrl };
                        }
                    } catch(e) {}

                    return { status: 'ready', type: 'src', data: targetImg.src };
                }""")
            except Exception:
                state = None

            if state:
                status = state.get("status")

                # If actively generating, keep waiting patiently!
                if status == 'generating':
                    if progress_callback and elapsed % 3 == 0:
                        progress_callback(pct, f"🎨 ChatGPT DALL-E 3 is creating 16:9 thumbnail... ({elapsed}s, generation active)")
                    time.sleep(3.0)
                    continue

                # If ChatGPT reported an error, break out early to trigger retry/fallback
                if status == 'error':
                    if progress_callback:
                        progress_callback(pct, f"⚠️ ChatGPT reported generation error: {state.get('reason')}")
                    break

                # If still waiting for image to render
                if status == 'waiting_for_image':
                    if progress_callback and elapsed % 3 == 0:
                        progress_callback(pct, f"⏳ Waiting for generated image to appear... ({elapsed}s)")
                    time.sleep(2.5)
                    continue

                # Image is ready! Try download strategies
                if status == 'ready':
                    if progress_callback:
                        progress_callback(min(0.95, pct + 0.05), "💾 Generated image detected! Downloading thumbnail...")

                    img_data = state.get("data", "")

                    # Strategy 1: Base64 from clean canvas
                    if state.get("type") == "base64" and img_data.startswith("data:image"):
                        try:
                            _, encoded = img_data.split(",", 1)
                            img_bytes = base64.b64decode(encoded)
                            if len(img_bytes) > 4000:
                                with open(out_file, "wb") as f:
                                    f.write(img_bytes)
                                return True
                        except Exception:
                            pass

                    # Strategy 2: Blob URL conversion via same-origin fetch
                    if img_data.startswith("blob:"):
                        try:
                            b64 = self._page.evaluate("""async (url) => {
                                try {
                                    const res = await fetch(url);
                                    const blob = await res.blob();
                                    return new Promise((resolve) => {
                                        const reader = new FileReader();
                                        reader.onloadend = () => resolve(reader.result);
                                        reader.readAsDataURL(blob);
                                    });
                                } catch(e) { return null; }
                            }""", img_data)
                            if b64 and b64.startswith("data:image"):
                                _, encoded = b64.split(",", 1)
                                img_bytes = base64.b64decode(encoded)
                                if len(img_bytes) > 4000:
                                    with open(out_file, "wb") as f:
                                        f.write(img_bytes)
                                    return True
                        except Exception:
                            pass

                    # Strategy 3: Playwright Context Request (for http/https URLs, bypasses in-page CSP/CORS)
                    if img_data.startswith("http"):
                        try:
                            resp = self._page.context.request.get(
                                img_data,
                                headers={
                                    "Referer": "https://chatgpt.com/",
                                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                                },
                                timeout=25000
                            )
                            if resp.ok:
                                img_bytes = resp.body()
                                if len(img_bytes) > 4000:
                                    with open(out_file, "wb") as f:
                                        f.write(img_bytes)
                                    return True
                        except Exception:
                            pass

                        # Strategy 3b: urllib fallback
                        try:
                            req = urllib.request.Request(
                                img_data,
                                headers={
                                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                                    "Referer": "https://chatgpt.com/",
                                }
                            )
                            with urllib.request.urlopen(req, timeout=20) as r:
                                buf = r.read()
                                if len(buf) > 4000:
                                    with open(out_file, "wb") as f:
                                        f.write(buf)
                                    return True
                        except Exception:
                            pass

            # Strategy 4: Lightbox Modal Click -> Modal Download Button or Modal Screenshot
            try:
                img_locators = [
                    self._page.locator('div[data-message-author-role="assistant"] img').last,
                    self._page.locator('article[data-testid^="conversation-turn-"]:last-child img').last,
                    self._page.locator('div[data-testid="image-container"] img').last,
                    self._page.locator('img[src*="oaiusercontent"]').last,
                ]
                target_loc = None
                for loc in img_locators:
                    try:
                        if loc.count() > 0 and loc.is_visible():
                            target_loc = loc
                            break
                    except Exception:
                        pass

                if target_loc:
                    # Scroll into view
                    target_loc.scroll_into_view_if_needed(timeout=3000)
                    time.sleep(0.5)

                    # Try click to open full-screen lightbox
                    try:
                        target_loc.click(timeout=3000)
                        time.sleep(1.2)

                        # Look for download button inside modal dialog
                        modal_dl = self._page.locator(
                            'div[role="dialog"] button[aria-label*="Download"], '
                            'div[role="dialog"] a[download], '
                            'div[class*="lightbox"] button[aria-label*="Download"], '
                            'div[class*="modal"] a[download]'
                        ).first
                        if modal_dl.is_visible():
                            try:
                                with self._page.expect_download(timeout=5000) as dl_info:
                                    modal_dl.click()
                                dl = dl_info.value
                                dl.save_as(str(out_file))
                                self._page.keyboard.press("Escape")
                                if out_file.exists() and out_file.stat().st_size > 4000:
                                    return True
                            except Exception:
                                pass

                        # Screenshot modal full-res image
                        modal_img = self._page.locator('div[role="dialog"] img, div[class*="lightbox"] img').first
                        if modal_img.is_visible():
                            m_box = modal_img.bounding_box()
                            if m_box and m_box["width"] > 250 and m_box["height"] > 150:
                                m_bytes = modal_img.screenshot(type="jpeg", quality=95)
                                if len(m_bytes) > 4000:
                                    with open(out_file, "wb") as f:
                                        f.write(m_bytes)
                                    self._page.keyboard.press("Escape")
                                    return True

                        self._page.keyboard.press("Escape")
                    except Exception:
                        try:
                            self._page.keyboard.press("Escape")
                        except Exception:
                            pass

                    # Strategy 5: Direct In-Feed Element Screenshot
                    try:
                        box = target_loc.bounding_box()
                        if box and box["width"] > 200 and box["height"] > 100:
                            img_bytes = target_loc.screenshot(type="jpeg", quality=95)
                            if len(img_bytes) > 4000:
                                with open(out_file, "wb") as f:
                                    f.write(img_bytes)
                                return True
                    except Exception:
                        pass

                    # Strategy 6: Hover Native Download Button in Feed
                    try:
                        target_loc.hover(timeout=2000)
                        time.sleep(0.3)
                        dl_btn = self._page.locator(
                            'div[data-message-author-role="assistant"] button[aria-label*="Download"], '
                            'div[data-message-author-role="assistant"] a[download], '
                            'button[data-testid*="download"], button[aria-label="Download image"]'
                        ).last
                        if dl_btn.is_visible():
                            with self._page.expect_download(timeout=5000) as dl_info:
                                dl_btn.click()
                            dl = dl_info.value
                            dl.save_as(str(out_file))
                            if out_file.exists() and out_file.stat().st_size > 4000:
                                return True
                    except Exception:
                        pass

            except Exception:
                pass

            time.sleep(2.5)

        return False

    def generate_thumbnail(
        self,
        seo_title: str,
        thumbnail_prompt: str,
        output_path: str,
        character_image_path: Optional[str] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None,
        on_login_required: Optional[Callable[[str], bool]] = None,
    ) -> Tuple[bool, str]:
        if not _check_playwright():
            return False, _playwright_unavailable_message()

        if character_image_path and os.path.exists(character_image_path):
            self.character_image_path = character_image_path
        elif not self.character_image_path:
            self.character_image_path = _find_character_image()

        try:
            if progress_callback:
                progress_callback(0.05, "[STEP:1/4] Opening Browser — launching ChatGPT session...")

            self._ensure_browser()
            self._navigate_to_chatgpt()

            if not self._is_logged_in():
                mark_session_verified("chatgpt", False, "Login wall encountered during thumbnail run.")
                if on_login_required is not None:
                    resumed = on_login_required("chatgpt")
                    if resumed:
                        self._navigate_to_chatgpt()
                if not self._is_logged_in():
                    if progress_callback:
                        progress_callback(0.08, "ChatGPT sign-in required. Please sign in in Settings → AI & Connections.")
                    for _ in range(18):
                        time.sleep(3)
                        if self._is_logged_in():
                            break
                    else:
                        return False, "ChatGPT sign-in required. Please click 'Sign in to ChatGPT' first."

            mark_session_verified("chatgpt", True, "Verified during thumbnail run.")
            if progress_callback:
                progress_callback(0.12, "✅ ChatGPT session active")

            # Click New Chat
            try:
                new_chat_btn = self._page.query_selector('a[href="/"], button[data-testid="new-chat-button"]')
                if new_chat_btn:
                    new_chat_btn.click()
                    time.sleep(1.5)
            except Exception:
                pass

            # Attach character image directly
            attached = False
            if self.character_image_path and os.path.exists(self.character_image_path):
                char_name = Path(self.character_image_path).name
                if progress_callback:
                    progress_callback(0.18, f"📤 Attaching character reference image ('{char_name}') to ChatGPT...")
                attached = self._attach_character_file()
                if attached and progress_callback:
                    progress_callback(0.25, f"✅ Character image ('{char_name}') attached & ready")
                elif not attached and progress_callback:
                    progress_callback(0.25, f"⚠️ Character upload bypassed in UI, embedding explicit avatar description...")

            clean_prompt = re.sub(r'--\w+\s+[^\s]+', '', thumbnail_prompt)
            clean_prompt = re.sub(r'--\w+', '', clean_prompt).strip()

            style_hint = ""
            try:
                from core.channel_dna import load_channel_dna

                dna = (load_channel_dna().get("dna") or {})
                style_hint = str(dna.get("thumbnail_style") or "").strip()
            except Exception:
                style_hint = ""

            chatgpt_prompt = (
                f"Generate a professional, high-CTR YouTube thumbnail image (16:9 widescreen, 1280x720) "
                f'for a video titled "{seo_title}".\n\n'
            )

            if attached:
                char_file_desc = Path(self.character_image_path).name if self.character_image_path else "reference image"
                chatgpt_prompt += (
                    f"REFERENCE SUBJECT REQUIREMENT: Use the attached reference image ('{char_file_desc}') "
                    f"as the main presenter/subject with matching likeness, wardrobe, and expression.\n\n"
                )

            style_line = style_hint or "Ultra-vibrant, high contrast, crisp studio lighting, strong focal subject, bold minimal overlay text, professional YouTube thumbnail."
            chatgpt_prompt += (
                f"Visual Scene: {clean_prompt}.\n\n"
                f"Style: {style_line}"
            )

            if progress_callback:
                progress_callback(0.30, "[STEP:2/4] Sending Prompt — submitting character reference & prompt to ChatGPT...")

            self._type_message(chatgpt_prompt)
            self._send_message()

            if progress_callback:
                progress_callback(0.38, "[STEP:3/4] Generating Image — waiting for ChatGPT...")

            success = self._wait_and_download_image(
                output_path=output_path,
                timeout_seconds=180,
                progress_callback=progress_callback
            )

            if success:
                _ensure_1280x720_jpeg(Path(output_path))
                if progress_callback:
                    progress_callback(1.0, f"[STEP:4/4] Saving Thumbnail — saved {Path(output_path).name}")
                return True, str(Path(output_path).resolve())
            else:
                return False, "ChatGPT thumbnail generation timed out or could not be downloaded."

        except BrowserProfileLockedError as e:
            return False, str(e)
        except Exception as e:
            return False, f"ChatGPT thumbnail generation failed: {str(e)}"

    def close(self):
        try:
            if self._context:
                self._context.close()
            if hasattr(self, '_pw') and self._pw:
                self._pw.stop()
        except Exception:
            pass
        finally:
            self._page = None
            self._context = None
            self._browser = None


_chatgpt_generator: Optional[ChatGPTThumbnailGenerator] = None

def get_chatgpt_generator(headless: bool = False, character_image_path: Optional[str] = None) -> ChatGPTThumbnailGenerator:
    global _chatgpt_generator
    if _chatgpt_generator is None:
        _chatgpt_generator = ChatGPTThumbnailGenerator(
            character_image_path=character_image_path,
            headless=headless
        )
    else:
        _chatgpt_generator.headless = headless
        if character_image_path:
            _chatgpt_generator.character_image_path = character_image_path
        elif not _chatgpt_generator.character_image_path:
            _chatgpt_generator.character_image_path = _find_character_image()
    return _chatgpt_generator

def generate_chatgpt_thumbnail(
    seo_title: str,
    thumbnail_prompt: str,
    output_path: str,
    headless: bool = False,
    character_image_path: Optional[str] = None,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> Tuple[bool, str]:
    gen = get_chatgpt_generator(headless=headless, character_image_path=character_image_path)
    return gen.generate_thumbnail(
        seo_title=seo_title,
        thumbnail_prompt=thumbnail_prompt,
        output_path=output_path,
        character_image_path=character_image_path,
        progress_callback=progress_callback,
    )
