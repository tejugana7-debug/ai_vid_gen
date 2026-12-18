"""AI Storyboard Generator powered by Google Gemini (gemini-2.5-flash)."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.config import GEMINI_MODEL, get_gemini_api_key
from app.schemas import SceneItem, StoryboardResponse

logger = logging.getLogger(__name__)
_FALLBACK_GEMINI_MODELS = (
    GEMINI_MODEL,
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-flash-latest",
)


def _is_transient_gemini_error(exc: Exception) -> bool:
    msg = str(exc).upper()
    return any(
        token in msg
        for token in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "OVERLOADED", "TIMEOUT")
    )


def _is_model_unavailable_error(exc: Exception) -> bool:
    msg = str(exc).upper()
    return "404" in msg or "NOT_FOUND" in msg


class _GeminiScene(BaseModel):
    scene_number: int = Field(..., ge=1)
    narration: str
    visual_prompt: str
    stock_query: str = ""


class _GeminiStoryboard(BaseModel):
    title: str
    scenes: list[_GeminiScene]


class StoryboardGenerationError(RuntimeError):
    """Raised when Gemini storyboard generation fails or is misconfigured."""


def generate_storyboard(
    topic: str,
    scene_count: int = 4,
    voice: str = "en-US-AriaNeural",
    style: str = "Cinematic Documentary",
) -> StoryboardResponse:
    """Generate a structured multi-scene storyboard JSON from a user topic."""
    api_key = get_gemini_api_key()
    if not api_key:
        raise StoryboardGenerationError(
            "GEMINI_API_KEY is not configured in backend/.env. "
            "Add a free key from Google AI Studio and retry."
        )

    prompt = f"""You are an expert short-form video director and scriptwriter.
Create an engaging, cohesive {scene_count}-scene short video storyboard for the topic below.

Topic: {topic}
Visual Style: {style}

Requirements:
1. Return an inspiring, concise video title (max 8 words).
2. Return EXACTLY {scene_count} scenes numbered sequentially from 1 to {scene_count}.
3. Maintain strict visual continuity across ALL {scene_count} scenes: establish one consistent setting, color palette, lighting, and recurring subject/character description (if applicable) so the scenes flow as one connected story rather than unrelated clips.
4. For each scene, write:
   - "narration": Natural spoken voiceover text, crisp and engaging, 12 to 20 words per scene (so the full {scene_count}-scene video lasts roughly 15 to 30 seconds). No stage directions, no markdown, no speaker labels.
   - "visual_prompt": Rich, vivid widescreen (16:9) visual and motion description matching the "{style}" style. Repeat key character, outfit, setting, and lighting details so every scene flows as one connected video, and describe active movement and natural ambient sounds/action. Do NOT request text overlays, subtitles, watermarks, or split panels.
   - "stock_query": A concise 2 to 3 word concrete stock-video search phrase anchored to the shared setting/subject (e.g., "rainy night city", "dark alley running", "city rooftop night") suitable for Pixabay/Pexels footage search.
"""

    client = genai.Client(api_key=api_key)
    response = None
    last_exc: Exception | None = None
    for model_idx, model_name in enumerate(_FALLBACK_GEMINI_MODELS):
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=_GeminiStoryboard,
                        temperature=0.7,
                    ),
                )
                break
            except Exception as exc:
                last_exc = exc
                if _is_model_unavailable_error(exc):
                    logger.warning("Gemini model %s unavailable (404), trying next fallback.", model_name)
                    break
                if not _is_transient_gemini_error(exc):
                    raise StoryboardGenerationError(f"Gemini API request failed: {exc}") from exc
                logger.warning(
                    "Gemini model %s attempt %s failed transiently: %s",
                    model_name,
                    attempt + 1,
                    exc,
                )
                if attempt == 0:
                    time.sleep(1.5)
        if response is not None:
            break
        if model_idx < len(_FALLBACK_GEMINI_MODELS) - 1:
            time.sleep(0.5)

    if response is None:
        raise StoryboardGenerationError(f"Gemini API request failed: {last_exc}") from last_exc

    parsed: Any = getattr(response, "parsed", None)
    if parsed is None:
        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise StoryboardGenerationError("Gemini returned an empty response.")
        try:
            payload = json.loads(raw_text)
            parsed = _GeminiStoryboard.model_validate(payload)
        except Exception as exc:
            raise StoryboardGenerationError(
                f"Gemini returned invalid JSON storyboard structure: {exc}"
            ) from exc

    scenes: list[SceneItem] = []
    for idx, scene in enumerate(parsed.scenes[:scene_count], start=1):
        narration = " ".join(scene.narration.split())
        visual_prompt = " ".join(scene.visual_prompt.split())
        stock_query = " ".join((getattr(scene, "stock_query", "") or "").split())[:120]
        scenes.append(
            SceneItem(
                scene_number=idx,
                narration=narration,
                visual_prompt=visual_prompt,
                stock_query=stock_query,
            )
        )

    if len(scenes) != scene_count:
        raise StoryboardGenerationError(
            f"Expected {scene_count} scenes from Gemini, received {len(scenes)}."
        )

    title = " ".join(parsed.title.split()) or topic[:60]
    return StoryboardResponse(
        title=title,
        topic=topic,
        voice=voice,
        scenes=scenes,
    )
