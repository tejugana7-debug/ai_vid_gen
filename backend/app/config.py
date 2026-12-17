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


def get_gemini_api_key() -> str:
    """Return GEMINI_API_KEY from environment (re-reading .env if updated)."""
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    return os.getenv("GEMINI_API_KEY", "").strip()


def get_pollinations_api_key() -> str:
    """Return optional POLLINATIONS_API_KEY from environment."""
    load_dotenv(dotenv_path=ENV_PATH, override=True)
    return os.getenv("POLLINATIONS_API_KEY", "").strip()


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
