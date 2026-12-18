"""Application configuration, paths, environment settings, and voice presets."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=False)

STORAGE_DIR = BASE_DIR / "storage"
JOBS_DIR = STORAGE_DIR / "jobs"
SAMPLES_DIR = BASE_DIR / "samples"

JOBS_DIR.mkdir(parents=True, exist_ok=True)
SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

VIDEO_WIDTH = 1280
VIDEO_HEIGHT = 720
VIDEO_FPS = 24
GEMINI_MODEL = "gemini-2.5-flash"

VOICE_PRESETS = [
    {
        "id": "en-US-AriaNeural",
        "label": "Aria (US Female — Warm & Expressive)",
        "locale": "en-US",
    },
    {
        "id": "en-US-GuyNeural",
        "label": "Guy (US Male — Confident & Clear)",
        "locale": "en-US",
    },
    {
        "id": "en-US-JennyNeural",
        "label": "Jenny (US Female — Friendly Narrator)",
        "locale": "en-US",
    },
    {
        "id": "en-GB-SoniaNeural",
        "label": "Sonia (UK Female — Documentary)",
        "locale": "en-GB",
    },
    {
        "id": "en-GB-RyanNeural",
        "label": "Ryan (UK Male — Storyteller)",
        "locale": "en-GB",
    },
    {
        "id": "en-AU-NatashaNeural",
        "label": "Natasha (AU Female — Bright & Modern)",
        "locale": "en-AU",
    },
]

VALID_VOICE_IDS = {voice["id"] for voice in VOICE_PRESETS}

VIDEO_MODEL_PRESETS = [
    {
        "id": "prunaai/p-video",
        "label": "P-Video 720p (Fast & Budget)",
        "min_duration": 1,
        "max_duration": 10,
        "default_duration": 5,
    },
    {
        "id": "bytedance/seedance-1-pro-fast",
        "label": "Seedance 1 Pro Fast (Smooth Motion)",
        "min_duration": 2,
        "max_duration": 10,
        "default_duration": 5,
    },
    {
        "id": "lightricks/ltx-2.5-fast",
        "label": "LTX 2.5 Fast (6s+ Cinematic)",
        "min_duration": 6,
        "max_duration": 20,
        "default_duration": 6,
    },
    {
        "id": "alibaba/wan-3.0",
        "label": "Wan 3.0 (High Detail Motion)",
        "min_duration": 2,
        "max_duration": 15,
        "default_duration": 5,
    },
    {
        "id": "google/veo-3.1-fast",
        "label": "Google Veo 3.1 Fast (Premium Cinema)",
        "min_duration": 4,
        "max_duration": 8,
        "default_duration": 4,
    },
]

VIDEO_MODEL_BY_ID = {model["id"]: model for model in VIDEO_MODEL_PRESETS}
VALID_VIDEO_MODEL_IDS = set(VIDEO_MODEL_BY_ID.keys())
DEFAULT_VIDEO_MODEL = "prunaai/p-video"


def get_default_video_model() -> str:
    """Return configured POLLINATIONS_VIDEO_MODEL if valid, else DEFAULT_VIDEO_MODEL."""
    load_dotenv(dotenv_path=ENV_PATH, override=False)
    configured = os.getenv("POLLINATIONS_VIDEO_MODEL", "").strip()
    return configured if configured in VALID_VIDEO_MODEL_IDS else DEFAULT_VIDEO_MODEL


def get_gemini_api_key() -> str:
    """Return GEMINI_API_KEY from environment (re-reading .env if updated)."""
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    return os.getenv("GEMINI_API_KEY", "").strip()


def get_pollinations_api_key() -> str:
    """Return optional POLLINATIONS_API_KEY from environment."""
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    return os.getenv("POLLINATIONS_API_KEY", "").strip()


def get_pixabay_api_key() -> str:
    """Return optional free PIXABAY_API_KEY from environment."""
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    return os.getenv("PIXABAY_API_KEY", "").strip()


def get_pexels_api_key() -> str:
    """Return optional free PEXELS_API_KEY from environment."""
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    return os.getenv("PEXELS_API_KEY", "").strip()


def get_cors_origins() -> list[str]:
    """Return allowed CORS origins, combining local dev defaults with CORS_ORIGINS."""
    load_dotenv(dotenv_path=ENV_PATH, override=False)
    defaults = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]
    raw = os.getenv("CORS_ORIGINS", "")
    extra = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    if "*" in extra:
        return ["*"]
    seen: set[str] = set()
    origins: list[str] = []
    for origin in [*defaults, *extra]:
        if origin not in seen:
            seen.add(origin)
            origins.append(origin)
    return origins


def get_ffmpeg_executable() -> str | None:
    """Locate FFmpeg via PATH, WinGet install dir, or imageio-ffmpeg fallback."""
    direct = shutil.which("ffmpeg")
    if direct:
        return direct

    winget_root = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_root.exists():
        for candidate in winget_root.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
            if candidate.is_file():
                return str(candidate)

    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass

    return None
