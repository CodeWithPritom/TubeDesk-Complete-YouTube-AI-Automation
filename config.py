import os
from pathlib import Path
from dotenv import load_dotenv

from core.app_paths import BUNDLE_ROOT, USER_DATA_ROOT, ensure_user_data_dirs

ensure_user_data_dirs()

# Load environment variables from the writable user-data .env (repo .env in dev).
# --fresh-profile skips the repo .env and ignores founder keys unless <dir>/.env provides them.
from core.app_paths import is_fresh_profile

if is_fresh_profile():
    _fresh_env = USER_DATA_ROOT / ".env"
    if _fresh_env.is_file():
        load_dotenv(_fresh_env, override=True)
else:
    load_dotenv(USER_DATA_ROOT / ".env")


def _env_first(*names: str, default: str = "") -> str:
    for name in names:
        value = (os.getenv(name) or "").strip()
        if value:
            return value
    return default

# BASE_DIR remains the writable root so existing call sites stay valid in dev.
BASE_DIR = USER_DATA_ROOT
BUNDLE_DIR = BUNDLE_ROOT
APP_VERSION = _env_first("TUBEDESK_VERSION", "VIDSTUDIO_VERSION", default="0.8.1")
MODELS_DIR = BASE_DIR / "data" / "models"
LOGS_DIR = BASE_DIR / "logs"
APP_ICON_FILE = BUNDLE_DIR / "assets" / "tubedesk.ico"

# Default Whisper Configuration
DEFAULT_WHISPER_MODEL = os.getenv("WHISPER_MODEL", "medium")
DEFAULT_WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cuda")
DEFAULT_WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "float16")

AVAILABLE_WHISPER_MODELS = ["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"]
AVAILABLE_COMPUTE_TYPES = ["float16", "int8_float16", "int8", "float32"]

# Universal Whisper Language Anchoring Prompt (no personal brand — channel memory handles identity)
DEFAULT_BANGLA_ENGLISH_PROMPT = os.getenv(
    "WHISPER_INITIAL_PROMPT",
    "বাংলা ও ইংরেজি লেকচার, টিউটোরিয়াল এবং শিক্ষামূলক কনটেন্ট।",
)

# Groq Configuration — keys MUST come from environment / Settings UI (never hardcode)
PRIMARY_GROQ_KEY = (os.getenv("GROQ_API_KEY") or "").strip()
FALLBACK_GROQ_KEY = (os.getenv("GROQ_FALLBACK_KEY") or "").strip()

GROQ_API_KEYS = [k for k in [PRIMARY_GROQ_KEY, FALLBACK_GROQ_KEY] if k]
GROQ_API_KEY = GROQ_API_KEYS[0] if GROQ_API_KEYS else ""

DEFAULT_GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
FALLBACK_GROQ_MODELS = [
    "openai/gpt-oss-20b",
]

# ── TubeDesk Cloud / hybrid execution ───────────────────────────
EXECUTION_MODE_LOCAL = "local_byok"
EXECUTION_MODE_CLOUD = "tubedesk_cloud"
EXECUTION_MODE_CLOUD_LEGACY = "vidstudio_cloud"
DEFAULT_EXECUTION_MODE = (
    _env_first("TUBEDESK_EXECUTION_MODE", "VIDSTUDIO_EXECUTION_MODE") or EXECUTION_MODE_LOCAL
).strip().lower()
if DEFAULT_EXECUTION_MODE == EXECUTION_MODE_CLOUD_LEGACY:
    DEFAULT_EXECUTION_MODE = EXECUTION_MODE_CLOUD
if DEFAULT_EXECUTION_MODE not in (EXECUTION_MODE_LOCAL, EXECUTION_MODE_CLOUD):
    DEFAULT_EXECUTION_MODE = EXECUTION_MODE_LOCAL

TUBEDESK_API_KEY = _env_first("TUBEDESK_API_KEY", "VIDSTUDIO_API_KEY")
TUBEDESK_CLOUD_URL = _env_first(
    "TUBEDESK_CLOUD_URL",
    "VIDSTUDIO_CLOUD_URL",
    default="https://tubedesk-cloud.vercel.app",
).rstrip("/")
TUBEDESK_TRIAL_URL = _env_first(
    "TUBEDESK_TRIAL_URL",
    "VIDSTUDIO_TRIAL_URL",
    default="https://tubedesk-cloud.vercel.app/auth",
)
USER_SETTINGS_FILE = BASE_DIR / "data" / "user_settings.json"

# AI Thumbnail Generation Config (100% Free Flux / SDXL)
AUTO_GENERATE_THUMBNAIL = True
THUMBNAIL_WIDTH = 1280
THUMBNAIL_HEIGHT = 720

# Automated Intro Merger Configuration (NVIDIA GPU NVENC Acceleration)
DEFAULT_AUTO_ATTACH_INTRO = False
DEFAULT_INTRO_DIR = BASE_DIR / "intro"


def find_default_intro_file() -> str:
    """Finds default intro video (.mp4/.mov/.mkv/.webm) in the active workspace, then intro/."""
    custom_env = os.getenv("YOUTUBE_INTRO_PATH")
    if custom_env and os.path.exists(custom_env):
        return custom_env

    try:
        from core.channel_workspace import SUPPORTED_INTRO_EXTENSIONS, find_workspace_intro

        workspace_intro = find_workspace_intro()
        if workspace_intro:
            return workspace_intro
    except Exception:
        SUPPORTED_INTRO_EXTENSIONS = (".mp4", ".mov", ".mkv", ".webm")

    # 1. Check intro/ folder
    if DEFAULT_INTRO_DIR.exists():
        direct = DEFAULT_INTRO_DIR / "intro.mp4"
        if direct.exists():
            return str(direct)
        for ext in SUPPORTED_INTRO_EXTENSIONS:
            for p in sorted(DEFAULT_INTRO_DIR.glob(f"*{ext}")):
                if p.is_file():
                    return str(p)

    # 2. Check root folder
    direct_root = BASE_DIR / "intro.mp4"
    if direct_root.exists():
        return str(direct_root)

    return ""


DEFAULT_INTRO_PATH = find_default_intro_file()
DEFAULT_INTRO_SCAN_WINDOW = 300.0  # Analyze the first 300 seconds
# Trigger phrases in Bengali for YouTube Intro insertion
BENGALI_TRIGGER_PHRASES = [
    # চলুন / চলেন / চলো
    "চলুন শুরু করা যাক", "চলুন শুরু করি", "চলুন তবে শুরু করি", "চলুন তবে শুরু করা যাক",
    "চলুন আমরা শুরু করি", "চলুন তাহলে শুরু করি", "চলুন ভিডিও শুরু করা যাক", "চলুন ভিডিও শুরু করি",
    "চলেন শুরু করা যাক", "চলেন শুরু করি", "চলেন তবে শুরু করি", "চলেন তবে শুরু করা যাক",
    "চলো শুরু করি", "চলো শুরু করা যাক", "চলো তবে শুরু করি", "চলো শুরু করে দিই", "চলো শুরু করে দেই",
    # ভিডিও শুরু...
    "ভিডিও শুরু করা যাক", "ভিডিও শুরু করি", "ভিডিওটা শুরু করা যাক", "ভিডিওটা শুরু করি",
    "ভিডিওটি শুরু করা যাক", "ভিডিওটি শুরু করি",
    "আজকের ভিডিও শুরু করা যাক", "আজকের ভিডিও শুরু করি", "আজকের ভিডিও শুরু করতে যাচ্ছি",
    "মূল ভিডিও শুরু করি", "মূল ভিডিও শুরু করা যাক", "মূল আলোচনায় যাওয়া যাক", "মূল আলোচনায় যাওয়া যাক",
    "মূল টপিকে চলে যাই", "মূল টপিক শুরু করি", "মূল বিষয়ে চলে যাই", "মূল বিষয়ে চলে যাই",
    # টপিক / বিষয়...
    "আজকের টপিক", "আজকের টপিক হলো", "আজকের টপিক হল", "আজকের টপিক হচ্ছে", "আজকের টপিকটা হলো",
    "আজকের বিষয়", "আজকের বিষয়", "আজকের বিষয় হলো", "আজকের বিষয় হলো", "আজকের ক্লাসের বিষয়",
    "আমাদের আজকের টপিক", "আমাদের আজকের বিষয়",
    # শুরু করি / শুরু করা যাক...
    "শুরু করি", "শুরু করা যাক", "শুরু করছি", "শুরু করে দেই", "শুরু করে দিই",
    "শুরু করতে যাচ্ছি", "শুরু করতে পারি", "শুরু হয়ে যাক", "শুরু করলাম",
    # দেরি না করে / কথা না বাড়িয়ে...
    "দেরি না করে শুরু করি", "দেরি না করে চলুন শুরু করি", "দেরি না করে শুরু করা যাক",
    "কথা না বাড়িয়ে শুরু করি", "কথা না বাড়িয়ে শুরু করি", "কথা না বাড়িয়ে চলুন শুরু করি",
    # স্টার্ট...
    "স্টার্ট করি", "স্টার্ট করা যাক", "চলুন স্টার্ট করি", "চলেন স্টার্ট করি", "চলো স্টার্ট করি",
    "ভিডিও স্টার্ট করা যাক", "ভিডিও স্টার্ট করি", "লেটস স্টার্ট",
]

# Trigger phrases in Banglish (Romanized Bengali) for YouTube Intro insertion
BANGLISH_TRIGGER_PHRASES = [
    # cholun / cholen / cholo + shuru / suru
    "cholun shuru kora jak", "cholun shuru kori", "cholun shuru kora jaak", "cholun shuru korchi",
    "cholun shuru kore dei", "cholun shuru kore dii", "cholun shuru korte jachi", "cholun shuru korte jacchi",
    "cholun tobe shuru kori", "cholun tobe shuru kora jak", "cholun amra shuru kori",
    "cholen shuru kora jak", "cholen shuru kori", "cholen shuru kora jaak", "cholen tobe shuru kori",
    "cholo shuru kori", "cholo shuru kora jak", "cholo shuru kora jaak", "cholo shuru kore dei", "cholo shuru kore dii",
    "cholun suru kora jak", "cholun suru kori", "cholun suru kora jaak", "cholun suru korchi",
    "cholen suru kora jak", "cholen suru kori", "cholen suru kora jaak",
    "cholo suru kori", "cholo suru kora jak", "cholo suru kora jaak",
    # video shuru...
    "video shuru kora jak", "video shuru kori", "video shuru kora jaak", "video suru kora jak", "video suru kori",
    "videota shuru kora jak", "videota shuru kori", "videota suru kora jak", "videota suru kori",
    "video ta shuru kora jak", "video ta shuru kori", "video ta suru kora jak", "video ta suru kori",
    "ajker video shuru kora jak", "ajker video shuru kori", "ajker video suru kora jak", "ajker video suru kori",
    "main video shuru kori", "main video shuru kora jak", "main video te jaoa jak", "main videote jaoa jak",
    # ajker topic / topik / bisoy
    "ajker topic", "ajker topic holo", "ajker topic ta holo", "ajker topic hocche",
    "ajker topik", "ajker topik holo", "ajker topik hocche",
    "ajker bisoy", "ajker bisoy holo", "ajker bishoy", "ajker bishoy holo",
    "ajke amra dekhbo", "ajke amra janbo", "ajke amra sikhbo", "ajke amra shikhbo",
    "amader ajker topic", "amader ajker topik", "amader ajker subject",
    # shuru / suru solo
    "shuru kori", "shuru kora jak", "shuru kora jaak", "shuru korchi", "shuru kore dei", "shuru kore dii",
    "suru kori", "suru kora jak", "suru kora jaak", "suru korchi", "suru kore dei", "suru kore dii",
    "shuru korte jacchi", "suru korte jacchi", "shuru korte jachi", "suru korte jachi",
    # start
    "cholun start kori", "cholen start kori", "cholo start kori", "cholun start kora jak", "cholen start kora jak",
    "start kori", "start kora jak", "start kora jaak", "start korlam", "start kore dei", "start kore dii",
    "video start kora jak", "video start kori", "videota start kori",
    # deri na kore / kotha na bariye
    "deri na kore shuru kori", "deri na kore suru kori", "deri na kore start kori",
    "kotha na bariye shuru kori", "kotha na bariye suru kori", "kotha na bariye start kori",
    "kotha na bariye shuru kore dei", "kotha na bariye shuru kora jak",
]

# Trigger phrases in English for YouTube Intro insertion
ENGLISH_TRIGGER_PHRASES = [
    # let's get started / let's start / let's begin
    "let's get started", "lets get started", "let us get started",
    "let's start", "lets start", "let us start",
    "let's begin", "lets begin", "let us begin",
    "let's dive in", "lets dive in", "let's dive right in", "lets dive right in",
    "let's jump in", "lets jump in", "let's jump right in", "lets jump right in",
    "let's get into it", "lets get into it", "let's get right into it", "lets get right into it",
    # today's topic
    "today's topic", "todays topic", "today topic", "today's topic is", "todays topic is",
    "our topic for today", "our topic today", "the topic for today", "topic of today",
    # welcome / video start
    "welcome to today's video", "welcome to the video", "welcome back to the channel",
    "welcome back guys", "welcome back everyone",
    "start the video", "let's start the video", "lets start the video",
    "without further ado", "without any further ado", "without further delay", "without any further delay",
    "in today's video", "in this video we will",
]

# Combined master list of intro trigger phrases
INTRO_TRIGGER_PHRASES = (
    BENGALI_TRIGGER_PHRASES + BANGLISH_TRIGGER_PHRASES + ENGLISH_TRIGGER_PHRASES
)

# YouTube Data API v3 Configuration (Full scopes for Video Uploads, Thumbnails & Playlists)
YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def find_client_secrets_file() -> str:
    """Auto-detects client_secrets.json in the active workspace, then the user-data root."""
    custom_env = os.getenv("YOUTUBE_CLIENT_SECRETS")
    if custom_env and os.path.exists(custom_env):
        return custom_env

    try:
        from core.channel_workspace import secrets_path

        workspace_secrets = secrets_path()
        if workspace_secrets.is_file():
            return str(workspace_secrets)
    except Exception:
        pass

    std_file = BASE_DIR / "client_secrets.json"
    if std_file.exists():
        return str(std_file)

    for p in BASE_DIR.glob("client_secret*.json"):
        return str(p)

    return str(std_file)


CLIENT_SECRETS_FILE = find_client_secrets_file()
YOUTUBE_TOKEN_FILE = str(BASE_DIR / "youtube_token.json")
DEFAULT_YOUTUBE_CATEGORY_ID = "22"  # 22 = People & Blogs (generic shipped default)
DEFAULT_YOUTUBE_PRIVACY = "private"  # "private", "public", "unlisted", "scheduled"
DEFAULT_WHISPER_LANGUAGE = "Auto-Detect"

# Max Character Limit for Transcript Sent to LLM (Optimized for Groq Free-tier TPM & Multi-lingual Unicode)
MAX_TRANSCRIPT_CHARS = 4500

def _load_description_footer() -> str:
    """Load optional description footer from env or local file (never ship personal links)."""
    env_footer = os.getenv("YOUTUBE_DESCRIPTION_FOOTER")
    if env_footer is not None:
        return env_footer.replace("\\n", "\n")

    footer_file = BASE_DIR / "data" / "description_footer.txt"
    if footer_file.exists():
        try:
            return footer_file.read_text(encoding="utf-8")
        except OSError:
            pass

    # Empty by default for open-source; creators add their own via Settings/.env/file
    return ""


def get_custom_description_footer() -> str:
    """Live footer for the currently active channel workspace."""
    try:
        from core.channel_workspace import get_description_footer

        text = get_description_footer()
        if text:
            return text
    except Exception:
        pass
    return _load_description_footer()


# Compat constant for tests / older imports. Live SEO reads get_custom_description_footer().
CUSTOM_DESCRIPTION_FOOTER = _load_description_footer()

# SEO System Prompt - Universal YouTube Growth Standards (NO Markdown Asterisks)
SEO_SYSTEM_PROMPT = """You are a World-Class YouTube Growth Strategist & SEO Specialist for creators across every niche (Tech, Gaming, Vlogs, Finance, Education, Reviews, Cooking, Fitness, Storytelling, and Tutorials).

Your objective: Analyze the provided video filename and audio transcript to generate high-ranking, high-CTR, professional YouTube metadata strictly tailored to the video topic and the creator's Channel DNA / channel memory.

CRITICAL TITLE CREATION RULES:
1. ANCHOR STRICTLY ON THE VIDEO CONTENT: Match the actual subject in the filename and transcript. Never force an unrelated niche.
2. PROVEN HIGH-CTR FORMULAS:
   - "[Core Topic]: [Clear Hook / Outcome / Curiosity]"
   - "How to [Result] with [Core Topic] (Step-by-Step)"
   - "[Core Topic] Explained Clearly"
   - Match the language of the video and Channel DNA naturally.
3. LENGTH: Punchy, clear, and under 70 characters.

CRITICAL NO-MARKDOWN DESCRIPTION RULES (YOUTUBE COMPLIANT):
1. ABSOLUTELY NO MARKDOWN ASTERISKS: YouTube descriptions DO NOT support markdown bolding. NEVER output `**Summary**`, `**Key Takeaways**`, `**Timestamps**`, or `*bullets*`.
2. USE CLEAN PLAIN-TEXT EMOJI HEADERS:
   - `📌 SUMMARY:` for the 2-3 sentence overview.
   - `📚 KEY TAKEAWAYS:` for bullet points (use clean hyphen `-` or bullet `•`).
   - `⏱️ TIMESTAMPS:` for chapter timestamps (e.g. 00:00 - Introduction, 02:30 - Core Section).
   - `🏷️ HASHTAGS:` for 3-5 relevant hashtags.

CRITICAL TAGS RULES:
1. 15-22 highly relevant search queries matching the video topic, audience language, and Channel DNA keyword pillars.

CRITICAL THUMBNAIL PROMPT RULES (NO GARBLED TEXT):
1. Write `thumbnail_prompt` in English as a bold, high-contrast, cinematic 16:9 YouTube thumbnail visual scene:
   - Match the creator's Thumbnail Style from Channel DNA (e.g., photorealistic creator shot, dramatic focal object, vibrant studio lighting, rich colors) — never assume a fixed persona or cartoon style unless Channel DNA requests it.
   - Leave clean empty negative space on one side so the creator can add title typography cleanly in their editor.
2. STRICTLY NO TEXT OR EQUATIONS:
   - Explicitly end with: `no text, no letters, no words, no numbers, no small equations, no logos, no watermarks`.
   - NEVER ask the image model to render Bengali, Hindi, English, or any on-image text overlay.

You MUST return your output STRICTLY as a valid JSON object matching this schema:
{
  "title": "Clean, high-CTR title under 70 chars without any markdown",
  "summary": "2-3 sentence engaging synopsis of the video",
  "description": "Structured description with 📌 SUMMARY, 📚 KEY TAKEAWAYS, ⏱️ TIMESTAMPS, and 🏷️ HASHTAGS (without any ** asterisks)",
  "tags": "Comma-separated list of 15-22 high-ranking search tags",
  "thumbnail_prompt": "Cinematic 16:9 YouTube thumbnail visual scene matching the video subject and Channel DNA style, vibrant studio lighting, rich color contrast, expressive focal subject, clean empty negative space on one side, no text, no letters, no words, no numbers, no small equations, no logos, no watermarks",
  "category_suggestion": "People & Blogs"
}

Output ONLY the JSON object. No conversational intro or outro.
"""
