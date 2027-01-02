"""
Central configuration for the Tamil Video Generator pipeline.
All settings, paths, and environment variable handling.
"""

import logging
import os
from pathlib import Path

# ── Directories ──────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).parent

# HTTP request lines can contain resumable-upload session URLs. Keep provider status in resilience logs.
for _transport in ("httpx", "httpx2", "httpcore"):
    logging.getLogger(_transport).setLevel(logging.WARNING)

# ── Pillow/moviepy compatibility shim ─────────────────────────
# moviepy 1.0.3 references Image.ANTIALIAS, which was removed in Pillow 10+
# (renamed to Image.LANCZOS / Image.Resampling.LANCZOS). Restore the alias so
# moviepy's resize fx works with modern Pillow.
try:
    from PIL import Image as _PILImage
    if not hasattr(_PILImage, "ANTIALIAS"):
        _PILImage.ANTIALIAS = getattr(_PILImage, "LANCZOS", 1)
except Exception:
    pass

# ── Load .env if present (local dev convenience) ──────────────
# In CI/CD the environment is populated by the runner, so this is a no-op.
_env_file = PROJECT_ROOT / ".env"
if os.getenv("GITHUB_ACTIONS") != "true" and os.getenv("STUDIO_MODE") != "local" and _env_file.exists():
    try:
        with open(_env_file) as _f:
            for _line in _f:
                _line = _line.strip()
                if not _line or _line.startswith("#") or "=" not in _line:
                    continue
                _k, _, _v = _line.partition("=")
                _k, _v = _k.strip(), _v.strip().strip('"').strip("'")
                # Don't override existing environment variables
                os.environ.setdefault(_k, _v)
    except Exception:
        pass
AUDIO_DIR = PROJECT_ROOT / "audio_output"
VIDEO_DIR = PROJECT_ROOT / "videos"
IMAGE_DIR = PROJECT_ROOT / "images"
STOCK_VIDEO_DIR = PROJECT_ROOT / "stock_videos"
THUMBNAIL_DIR = PROJECT_ROOT / "thumbnails"
TEMP_DIR = PROJECT_ROOT / "temp"
STATE_DIR = Path(os.getenv("AUTOMATION_STATE_DIR") or PROJECT_ROOT / "state")
if os.getenv("STUDIO_MODE") == "local":
    sandbox = "sandbox-" + os.getenv("GITHUB_SHA", "development")
    if os.getenv("ENABLE_SHORTS_REELS") == "false":
        sandbox += "-documentary"
    if os.getenv("STUDIO_DEPLOYMENT") == "cloud":
        sandbox += "-" + os.environ["STUDIO_RUNTIME_ID"]
    STATE_DIR = Path(os.environ["STUDIO_HOME"]) / ("live" if os.getenv("DRY_RUN") == "false" else sandbox)
    STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    AUDIO_DIR, TEMP_DIR = STATE_DIR / "audio", STATE_DIR / "work"
    if os.getenv("STUDIO_DEPLOYMENT") == "cloud":
        STOCK_VIDEO_DIR = STATE_DIR / "stock_videos"
    VIDEO_DIR, IMAGE_DIR, THUMBNAIL_DIR = STATE_DIR / "videos", STATE_DIR / "images", STATE_DIR / "covers"

for _d in [AUDIO_DIR, VIDEO_DIR, IMAGE_DIR, STOCK_VIDEO_DIR, THUMBNAIL_DIR, TEMP_DIR, STATE_DIR]:
    _d.mkdir(exist_ok=True)

# ── API Keys (environment variables, NEVER hardcoded) ────────
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "")
INSTAGRAM_ACCESS_TOKEN = os.getenv("INSTAGRAM_ACCESS_TOKEN", "")
INSTAGRAM_IG_USER_ID = os.getenv("INSTAGRAM_IG_USER_ID", "")

# ── Gemini ───────────────────────────────────────────────────
# Primary model + fallbacks (tried in order if a model is overloaded/unavailable)
# As of late 2026: gemini-3.8-flash is the latest; older 2.x/1.5 models are
# deprecated or shut down, so fallbacks use current generation models.
GEMINI_MODEL = "gemini-3.8-flash" if os.getenv("FREE_TIER_ONLY") == "true" else os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_FALLBACK_MODELS = [] if os.getenv("FREE_TIER_ONLY") == "true" else [
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-flash-latest",
]

# ── Channel branding ─────────────────────────────────────────
# Used consistently in intro/outro cards, thumbnail label, and video watermark.
CHANNEL_NAME = os.getenv("CHANNEL_NAME", "Tamil Facts & History")
CHANNEL_HANDLE = os.getenv("CHANNEL_HANDLE", "@TamilFactsHistory")

# ── Automation schedule ──────────────────────────────────────
# Default: 3:30 PM IST = 10:00 UTC, once daily.
AUTOMATION_TIME_IST = os.getenv("AUTOMATION_TIME_IST", "15:30")
AUTOMATION_TIMEZONE = os.getenv("AUTOMATION_TIMEZONE", "Asia/Kolkata")

# ── Instagram / Reels automation ─────────────────────────────
INSTAGRAM_SERIES_FILE = STATE_DIR / "instagram_series_state.json"
INSTAGRAM_MIN_PARTS = 8
INSTAGRAM_MAX_PARTS = 10
INSTAGRAM_REEL_MIN_SECS = 45
INSTAGRAM_REEL_MAX_SECS = 180
SHORT_MIN_SECS = 35
SHORT_MAX_SECS = 180
EDITORIAL_MIN_SCORE = 8.5
AV_MIN_SCORE = 9
SEO_MIN_SCORE = 9
INSTAGRAM_SHARE_TO_FEED = os.getenv("INSTAGRAM_SHARE_TO_FEED", "true").lower() in ("1", "true", "yes")
INSTAGRAM_STORY_THEMES = [
    "psychological thriller about a familiar memory that two siblings recall differently",
    "atmospheric folk horror with a human secret, no gore",
    "supernatural family mystery with an earned reversal",
    "locked-room mystery in an old family home, solved through an ordinary object",
    "coastal ghost story where a sound from the past exposes a hidden promise",
    "small-town suspense about a message delivered before it was written",
]

# ── Video ────────────────────────────────────────────────────
VIDEO_WIDTH = 1920
VIDEO_HEIGHT = 1080
VIDEO_FPS = 30
VIDEO_TARGET_DURATION_MINS = 7
LONG_OUTRO_SECONDS = 2
PICTURE_VERSION = "cinematic-3d-4-clean"
# Spend more bits on moving detail than on simple title cards.
DELIVERY_VIDEO_PARAMS = ["-crf", "17", "-maxrate", "18M", "-bufsize", "36M",
                         "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
VIDEO_MIN_DURATION_SECS = 5 * 60
VIDEO_MAX_DURATION_SECS = 600
# Publishing requires moving footage for every narrated shot.
REQUIRE_MOTION_FOOTAGE = True

# Use real stock video clips (Pexels Videos API) as backgrounds instead of
# static images. Dramatically improves retention and avoids "low-effort"
# demonetization flags. Falls back to images/gradients if disabled or unavailable.
USE_STOCK_VIDEO = os.getenv("USE_STOCK_VIDEO", "true").lower() in ("1", "true", "yes")
USE_AI_IMAGE_FALLBACK = os.getenv("USE_AI_IMAGE_FALLBACK", "true").lower() in ("1", "true", "yes")
# Max duration of a single stock clip before it loops (seconds).
STOCK_VIDEO_MAX_CLIP_SECS = 30

# ── TTS ──────────────────────────────────────────────────────
TTS_VOICE = os.getenv("TTS_VOICE", "ta-IN-PallaviNeural")
TTS_DEFAULT_RATE = os.getenv("TTS_DEFAULT_RATE", "+0%")
TTS_HOOK_RATE = os.getenv("TTS_HOOK_RATE", "+5%")

# ── Thumbnail ────────────────────────────────────────────────
THUMB_WIDTH = 1280
THUMB_HEIGHT = 720

# ── Content categories (rotated daily) ───────────────────────
PRACTICAL_CATEGORIES = ("Construction", "Agriculture", "Everyday products", "Vehicles", "Engineering")
CONTENT_CATEGORIES = [
    "Tamil History",
    "Indian History",
    "World History",
    "Science Facts",
    "Technology & AI",
    "Space & Astronomy",
    "Psychology",
    "Engineering Marvels",
    "Business successes and failures",
    "Inventions and their origins",
    "Global developments explained for India",
    "Trending Topics",
    "Unknown & Surprising Facts",
    "Mysteries & Unsolved Cases",
]

# ── Topic tracking ───────────────────────────────────────────
USED_TOPICS_FILE = (STATE_DIR if os.getenv("STUDIO_MODE") == "local" else PROJECT_ROOT) / "used_topics.json"

# ── Quality-control thresholds ───────────────────────────────
QC_MIN_FILE_SIZE_MB = 15
QC_MAX_FILE_SIZE_MB = 2000

# ── Font search paths (cross-platform) ──────────────────────
FONT_PATHS = [
    # Linux (GitHub Actions) - Tamil
    "/usr/share/fonts/truetype/noto/NotoSansTamil-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf",
    # Linux - fallback
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    # macOS - Tamil
    "/System/Library/Fonts/Supplemental/Tamil Sangam MN.ttc",
    "/System/Library/Fonts/Supplemental/Tamil MN.ttc",
    "/System/Library/Fonts/Supplemental/InaiMathi-MN.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/SFIndia.ttc",
    # macOS - fallback
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial Bold.ttf",
    # Windows
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
