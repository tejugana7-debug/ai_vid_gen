"""Audio (edge-tts) and Visual (Pollinations.ai + Openverse + Pillow) asset generators."""

from __future__ import annotations

import logging
import math
import os
import random
import re
import textwrap
import time
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.config import (
    DEFAULT_VIDEO_MODEL,
    VIDEO_HEIGHT,
    VIDEO_MODEL_BY_ID,
    VIDEO_WIDTH,
    get_default_video_model,
    get_ffmpeg_executable,
    get_pexels_api_key,
    get_pixabay_api_key,
    get_pollinations_api_key,
)

logger = logging.getLogger(__name__)

_STYLE_STOPWORDS = {
    "cinematic",
    "documentary",
    "wide",
    "shot",
    "medium",
    "close",
    "up",
    "closeup",
    "close-up",
    "macro",
    "photorealistic",
    "hyperrealistic",
    "realistic",
    "photograph",
    "photography",
    "photo",
    "highly",
    "detailed",
    "dramatic",
    "lighting",
    "studio",
    "side",
    "high",
    "contrast",
    "editorial",
    "art",
    "direction",
    "minimalist",
    "minimal",
    "composition",
    "aesthetic",
    "vibrant",
    "animation",
    "illustration",
    "watercolor",
    "concept",
    "sci-fi",
    "scifi",
    "breathtaking",
    "stunning",
    "massive",
    "pristine",
    "modern",
    "moody",
    "atmospheric",
    "atmosphere",
    "ethereal",
    "textures",
    "sharp",
    "focus",
    "awe",
    "inspiring",
    "awe-inspiring",
    "creating",
    "effect",
    "rich",
    "revealing",
    "gliding",
    "sweeping",
    "tracking",
    "orbiting",
    "tilting",
    "panning",
    "pan",
    "zoom",
    "zooming",
    "push-in",
    "pull-back",
    "drone",
    "aerial",
    "slow",
    "slowly",
    "gracefully",
    "gently",
    "smooth",
    "smoothly",
    "dynamic",
    "motion",
    "moving",
    "camera",
    "angle",
    "view",
    "style",
    "scene",
    "background",
    "foreground",
    "with",
    "from",
    "into",
    "through",
    "over",
    "under",
    "near",
    "that",
    "this",
    "the",
    "and",
    "for",
}


class AssetGenerationError(RuntimeError):
    """Raised when required audio or visual asset generation fails."""


def _configure_ffmpeg_env() -> None:
    ffmpeg_exe = get_ffmpeg_executable()
    if ffmpeg_exe:
        os.environ.setdefault("IMAGEIO_FFMPEG_EXE", ffmpeg_exe)


def get_audio_duration(audio_path: Path) -> float:
    """Read exact MP3 audio duration in seconds via MoviePy AudioFileClip."""
    _configure_ffmpeg_env()
    from moviepy import AudioFileClip

    clip = AudioFileClip(str(audio_path))
    try:
        duration = float(clip.duration or 0.0)
        if duration <= 0:
            raise AssetGenerationError(f"Generated audio has invalid duration: {audio_path}")
        return duration
    finally:
        clip.close()


async def generate_scene_audio(text: str, voice: str, out_path: Path) -> float:
    """Synthesize spoken narration MP3 using edge-tts and return its duration."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cleaned_text = " ".join(text.split())
    if not cleaned_text:
        raise AssetGenerationError("Scene narration text cannot be empty.")

    try:
        communicator = edge_tts.Communicate(text=cleaned_text, voice=voice)
        await communicator.save(str(out_path))
    except Exception as exc:
        raise AssetGenerationError(f"edge-tts failed for voice '{voice}': {exc}") from exc

    if not out_path.exists() or out_path.stat().st_size < 100:
        raise AssetGenerationError("edge-tts produced an empty audio file.")

    return get_audio_duration(out_path)


def _fit_to_canvas(raw_bytes: bytes, out_path: Path) -> None:
    """Validate downloaded image bytes and resize/crop cleanly to 1280x720 RGB JPEG."""
    with Image.open(BytesIO(raw_bytes)) as img:
        img.load()
        if img.width < 256 or img.height < 256:
            raise ValueError(f"Image too small ({img.width}x{img.height})")
        fitted = ImageOps.fit(
            img.convert("RGB"),
            (VIDEO_WIDTH, VIDEO_HEIGHT),
            method=Image.Resampling.LANCZOS,
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fitted.save(out_path, format="JPEG", quality=92)


def _extract_search_queries(prompt: str) -> list[str]:
    """Build progressively broader search queries from a rich visual prompt."""
    tokens = [
        tok
        for tok in re.findall(r"[A-Za-z0-9-]+", prompt.lower())
        if len(tok) > 2 and tok not in _STYLE_STOPWORDS
    ]
    if not tokens:
        return ["nature landscape"]

    queries: list[str] = []
    for size in (5, 3, 2):
        candidate = " ".join(tokens[:size])
        if candidate and candidate not in queries:
            queries.append(candidate)
    return queries


def _fetch_openverse_image(
    prompt: str,
    out_path: Path,
    used_urls: set[str] | None = None,
) -> str | None:
    """Fetch a high-resolution widescreen CC-licensed image from Openverse (zero API key)."""
    headers = {"User-Agent": "AIVideoStudio/1.0 (student-project)"}
    seen = used_urls if used_urls is not None else set()

    for query in _extract_search_queries(prompt):
        try:
            resp = requests.get(
                "https://api.openverse.org/v1/images/",
                params={"q": query, "page_size": 10, "aspect_ratio": "wide"},
                headers=headers,
                timeout=15,
            )
            if not resp.ok:
                continue
            results = resp.json().get("results", [])
            for item in results:
                img_url = item.get("url") or item.get("thumbnail")
                if not img_url or img_url in seen:
                    continue
                if (item.get("width") or 0) < 400 or (item.get("height") or 0) < 300:
                    continue
                try:
                    img_resp = requests.get(img_url, headers=headers, timeout=20)
                    img_resp.raise_for_status()
                    _fit_to_canvas(img_resp.content, out_path)
                    seen.add(img_url)
                    return query
                except Exception:
                    continue
        except Exception as exc:
            logger.warning("Openverse search failed for '%s': %s", query, exc)
    return None


def _create_fallback_slide(prompt: str, scene_number: int, out_path: Path) -> None:
    """Create a clean 1280x720 gradient slide if all remote visual APIs are unavailable."""
    palettes = [
        ((18, 28, 54), (45, 82, 136)),
        ((32, 24, 58), (104, 58, 132)),
        ((16, 48, 56), (34, 114, 118)),
        ((52, 26, 36), (132, 62, 68)),
        ((24, 42, 34), (58, 110, 80)),
    ]
    top_rgb, bottom_rgb = palettes[(scene_number - 1) % len(palettes)]

    img = Image.new("RGB", (VIDEO_WIDTH, VIDEO_HEIGHT))
    draw = ImageDraw.Draw(img)
    for y in range(VIDEO_HEIGHT):
        t = y / (VIDEO_HEIGHT - 1)
        r = int(top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * t)
        draw.line([(0, y), (VIDEO_WIDTH, y)], fill=(r, g, b))

    draw.rounded_rectangle(
        [(56, 56), (VIDEO_WIDTH - 56, VIDEO_HEIGHT - 56)],
        radius=24,
        outline=(255, 255, 255),
        width=2,
    )

    try:
        title_font = ImageFont.truetype("arial.ttf", 40)
        body_font = ImageFont.truetype("arial.ttf", 28)
    except Exception:
        title_font = ImageFont.load_default()
        body_font = ImageFont.load_default()

    draw.text((96, 110), f"SCENE {scene_number}", fill=(210, 230, 255), font=title_font)
    wrapped = textwrap.wrap(prompt, width=54)[:6]
    y_pos = 210
    for line in wrapped:
        draw.text((96, y_pos), line, fill=(245, 248, 255), font=body_font)
        y_pos += 46

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="JPEG", quality=92)


def generate_scene_image(
    prompt: str,
    out_path: Path,
    scene_number: int,
    seed: int | None = None,
    max_attempts: int = 2,
    used_urls: set[str] | None = None,
) -> tuple[Path, bool, str | None]:
    """
    Fetch a 1280x720 scene visual.

    Tries Pollinations.ai first (authenticated if POLLINATIONS_API_KEY is set, or free
    endpoint otherwise), then falls back to Openverse zero-key CC-licensed imagery,
    and finally a Pillow gradient slide if offline.

    Returns (path, used_fallback_slide, warning_message).
    """
    cleaned_prompt = " ".join(prompt.split())
    encoded_prompt = quote(cleaned_prompt, safe="")
    chosen_seed = seed if seed is not None else random.randint(1000, 999999)
    api_key = get_pollinations_api_key()

    if api_key:
        base_url = f"https://gen.pollinations.ai/image/{encoded_prompt}"
        headers = {"Authorization": f"Bearer {api_key}", "User-Agent": "AIVideoStudio/1.0"}
        params = {
            "width": VIDEO_WIDTH,
            "height": VIDEO_HEIGHT,
            "nologo": "true",
            "seed": chosen_seed,
            "model": "flux",
        }
    else:
        base_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}"
        headers = {"User-Agent": "AIVideoStudio/1.0"}
        params = {
            "width": VIDEO_WIDTH,
            "height": VIDEO_HEIGHT,
            "nologo": "true",
            "seed": chosen_seed,
        }

    last_error: str | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            resp = requests.get(base_url, params=params, headers=headers, timeout=40)
            if resp.status_code == 402:
                last_error = "Pollinations anonymous quota reached (HTTP 402)"
                break
            if resp.status_code == 429:
                last_error = "Pollinations rate-limited (HTTP 429)"
                if attempt < max_attempts:
                    time.sleep(3)
                    continue
                break

            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "").lower()
            if "image" not in content_type and len(resp.content) < 5000:
                raise ValueError(f"Unexpected content type '{content_type}'")

            _fit_to_canvas(resp.content, out_path)
            return out_path, False, None
        except Exception as exc:
            last_error = str(exc)
            logger.warning(
                "Scene %s Pollinations attempt %s/%s failed: %s",
                scene_number,
                attempt,
                max_attempts,
                exc,
            )
            if attempt < max_attempts:
                time.sleep(2)

    matched_query = _fetch_openverse_image(cleaned_prompt, out_path, used_urls=used_urls)
    if matched_query:
        return (
            out_path,
            False,
            f"Scene {scene_number}: Used Openverse CC visual ('{matched_query}') after {last_error}.",
        )

    warning = (
        f"Scene {scene_number}: Remote visuals unavailable ({last_error}); "
        "used generated fallback slide."
    )
    _create_fallback_slide(cleaned_prompt, scene_number, out_path)
    return out_path, True, warning


def _clamp_video_duration(duration_seconds: float, model_id: str) -> int:
    """Clamp requested clip duration to the selected Pollinations video model's bounds."""
    meta = VIDEO_MODEL_BY_ID.get(model_id) or VIDEO_MODEL_BY_ID[DEFAULT_VIDEO_MODEL]
    min_d = int(meta.get("min_duration") or 4)
    max_d = int(meta.get("max_duration") or 10)
    target = max(1, int(math.ceil(duration_seconds)))
    return max(min_d, min(max_d, target))


def _download_valid_mp4(url: str, out_mp4_path: Path, headers: dict[str, str] | None = None) -> bool:
    """Download an MP4 clip up to 30 MB and verify its MP4 header."""
    resp = requests.get(url, headers=headers or {}, timeout=45, stream=True)
    resp.raise_for_status()
    chunks: list[bytes] = []
    total = 0
    for chunk in resp.iter_content(chunk_size=65536):
        if not chunk:
            continue
        total += len(chunk)
        if total > 30 * 1024 * 1024:
            raise ValueError("Video clip exceeds 30 MB safety cap")
        chunks.append(chunk)
    payload = b"".join(chunks)
    if len(payload) < 10000 or b"ftyp" not in payload[:64]:
        raise ValueError("Downloaded stream is not a valid MP4")
    out_mp4_path.parent.mkdir(parents=True, exist_ok=True)
    out_mp4_path.write_bytes(payload)
    return True


def _fetch_pixabay_video(
    prompt: str,
    out_mp4_path: Path,
    used_urls: set[str] | None = None,
) -> str | None:
    """Fetch a free HD stock MP4 clip from Pixabay Video API (requires free PIXABAY_API_KEY)."""
    api_key = get_pixabay_api_key()
    if not api_key:
        return None
    seen = used_urls if used_urls is not None else set()

    for query in _extract_search_queries(prompt):
        try:
            resp = requests.get(
                "https://pixabay.com/api/videos/",
                params={
                    "key": api_key,
                    "q": query,
                    "video_type": "all",
                    "per_page": 8,
                    "safesearch": "true",
                },
                timeout=15,
            )
            if not resp.ok:
                continue
            for hit in resp.json().get("hits", []):
                videos = hit.get("videos") or {}
                candidate = videos.get("medium") or videos.get("large") or videos.get("small") or {}
                vid_url = candidate.get("url")
                if not vid_url or vid_url in seen:
                    continue
                if (candidate.get("size") or 0) > 25 * 1024 * 1024:
                    continue
                try:
                    _download_valid_mp4(vid_url, out_mp4_path)
                    seen.add(vid_url)
                    return f"Pixabay ('{query}')"
                except Exception:
                    continue
        except Exception as exc:
            logger.warning("Pixabay video search failed for '%s': %s", query, exc)
    return None


def _fetch_pexels_video(
    prompt: str,
    out_mp4_path: Path,
    used_urls: set[str] | None = None,
) -> str | None:
    """Fetch a free HD stock MP4 clip from Pexels Video API (requires free PEXELS_API_KEY)."""
    api_key = get_pexels_api_key()
    if not api_key:
        return None
    seen = used_urls if used_urls is not None else set()
    headers = {"Authorization": api_key, "User-Agent": "AIVideoStudio/1.0"}

    for query in _extract_search_queries(prompt):
        try:
            resp = requests.get(
                "https://api.pexels.com/videos/search",
                params={"query": query, "orientation": "landscape", "per_page": 8},
                headers=headers,
                timeout=15,
            )
            if not resp.ok:
                continue
            for video in resp.json().get("videos", []):
                files = sorted(
                    [f for f in video.get("video_files", []) if f.get("file_type") == "video/mp4"],
                    key=lambda f: abs((f.get("width") or 0) - VIDEO_WIDTH),
                )
                for vf in files:
                    vid_url = vf.get("link")
                    if not vid_url or vid_url in seen or (vf.get("width") or 0) < 640:
                        continue
                    try:
                        _download_valid_mp4(vid_url, out_mp4_path, headers=headers)
                        seen.add(vid_url)
                        return f"Pexels ('{query}')"
                    except Exception:
                        continue
        except Exception as exc:
            logger.warning("Pexels video search failed for '%s': %s", query, exc)
    return None


def generate_stock_video(
    prompt: str,
    out_mp4_path: Path,
    fallback_jpg_path: Path,
    scene_number: int,
    seed: int | None = None,
    used_urls: set[str] | None = None,
) -> tuple[Path, str, bool, str | None]:
    """
    Fetch a free HD stock MP4 clip (Pixabay -> Pexels), falling back to an animated-ready image.

    Returns (asset_path, media_type, used_fallback_slide, warning).
    """
    cleaned_prompt = " ".join(prompt.split())
    matched = _fetch_pixabay_video(cleaned_prompt, out_mp4_path, used_urls=used_urls)
    if not matched:
        matched = _fetch_pexels_video(cleaned_prompt, out_mp4_path, used_urls=used_urls)
    if matched:
        return out_mp4_path, "video", False, None

    has_stock_key = bool(get_pixabay_api_key() or get_pexels_api_key())
    img_path, used_slide, img_warning = generate_scene_image(
        cleaned_prompt,
        fallback_jpg_path,
        scene_number=scene_number,
        seed=seed,
        used_urls=used_urls,
    )
    if has_stock_key:
        note = f"Scene {scene_number}: No matching stock clip found; used animated image."
    else:
        note = f"Scene {scene_number}: No PIXABAY_API_KEY/PEXELS_API_KEY set; used animated image."
    if img_warning:
        note = f"{note} ({img_warning})"
    return img_path, "image", used_slide, note


def generate_scene_video(
    prompt: str,
    out_mp4_path: Path,
    fallback_jpg_path: Path,
    scene_number: int,
    duration_seconds: float,
    model: str | None = None,
    seed: int | None = None,
    max_attempts: int = 2,
    used_urls: set[str] | None = None,
    skip_paid_video: bool = False,
) -> tuple[Path, str, bool, str | None]:
    """
    Generate a motion video clip via Pollinations Video API (paid balance), then free
    Pixabay/Pexels stock video, then image + Ken Burns motion fallback.

    Returns (asset_path, media_type, used_fallback_slide, warning).
    """
    cleaned_prompt = " ".join(prompt.split())
    api_key = "" if skip_paid_video else get_pollinations_api_key()
    last_error: str | None = "Pollinations video skipped (paid balance required)" if skip_paid_video else None

    if not api_key and not skip_paid_video:
        last_error = "POLLINATIONS_API_KEY not configured"

    if api_key:
        chosen_model = model if model in VIDEO_MODEL_BY_ID else get_default_video_model()
        clip_duration = _clamp_video_duration(duration_seconds, chosen_model)
        chosen_seed = seed if seed is not None else random.randint(1000, 999999)
        encoded_prompt = quote(cleaned_prompt, safe="")
        url = f"https://gen.pollinations.ai/video/{encoded_prompt}"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "AIVideoStudio/1.0",
        }
        params = {
            "model": chosen_model,
            "duration": clip_duration,
            "aspectRatio": "16:9",
            "seed": chosen_seed,
            "nologo": "true",
        }

        for attempt in range(1, max_attempts + 1):
            try:
                resp = requests.get(url, params=params, headers=headers, timeout=180)
                if resp.status_code in (401, 402, 403):
                    last_error = f"Pollinations video rejected request (HTTP {resp.status_code})"
                    break
                if resp.status_code == 429:
                    last_error = "Pollinations video rate-limited (HTTP 429)"
                    if attempt < max_attempts:
                        time.sleep(4)
                        continue
                    break

                resp.raise_for_status()
                content_type = resp.headers.get("Content-Type", "").lower()
                payload = resp.content
                has_mp4_header = b"ftyp" in payload[:64]
                if ("video" not in content_type and not has_mp4_header) or len(payload) < 10000:
                    raise ValueError(
                        f"Unexpected video response (type='{content_type}', bytes={len(payload)})"
                    )

                out_mp4_path.parent.mkdir(parents=True, exist_ok=True)
                out_mp4_path.write_bytes(payload)
                return out_mp4_path, "video", False, None
            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    "Scene %s Pollinations video attempt %s/%s (%s) failed: %s",
                    scene_number,
                    attempt,
                    max_attempts,
                    chosen_model,
                    exc,
                )
                if attempt < max_attempts:
                    time.sleep(3)

    # Free stock video fallback before image + Ken Burns fallback
    stock_match = _fetch_pixabay_video(cleaned_prompt, out_mp4_path, used_urls=used_urls)
    if not stock_match:
        stock_match = _fetch_pexels_video(cleaned_prompt, out_mp4_path, used_urls=used_urls)
    if stock_match:
        return (
            out_mp4_path,
            "video",
            False,
            f"Scene {scene_number}: Used free {stock_match} clip after {last_error}.",
        )

    img_path, used_slide, img_warning = generate_scene_image(
        cleaned_prompt,
        fallback_jpg_path,
        scene_number=scene_number,
        seed=seed,
        used_urls=used_urls,
    )
    fallback_note = f"Scene {scene_number}: AI video unavailable ({last_error}); used animated image."
    if img_warning:
        fallback_note = f"{fallback_note} ({img_warning})"
    return img_path, "image", used_slide, fallback_note
