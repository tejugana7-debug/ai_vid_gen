"""Automated unit and integration tests for AI Short-Video Generator."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image

from app import config
from app.main import app
from app.services import storyboard
from app.services.assets import generate_scene_audio
from app.services.compiler import compile_video


def test_health_and_voices_endpoints():
    client = TestClient(app)
    health_resp = client.get("/api/health")
    assert health_resp.status_code == 200
    body = health_resp.json()
    assert body["status"] == "ok"
    assert body["video_spec"] == {"width": 1280, "height": 720, "fps": 24}

    voices_resp = client.get("/api/voices")
    assert voices_resp.status_code == 200
    voices = voices_resp.json()["voices"]
    assert len(voices) >= 4
    assert any(v["id"] == "en-US-AriaNeural" for v in voices)

    samples_resp = client.get("/api/samples")
    assert samples_resp.status_code == 200
    samples = samples_resp.json()
    assert len(samples) == 3
    for sample in samples:
        assert 15.0 <= sample["duration_seconds"] <= 35.0
        video_resp = client.get(sample["video_url"])
        assert video_resp.status_code == 200
        assert video_resp.headers["content-type"].startswith("video/mp4")


def test_storyboard_missing_api_key(monkeypatch):
    monkeypatch.setattr(storyboard, "get_gemini_api_key", lambda: "")
    try:
        storyboard.generate_storyboard("Ocean bioluminescence", scene_count=3)
        assert False, "Expected StoryboardGenerationError"
    except storyboard.StoryboardGenerationError as exc:
        assert "GEMINI_API_KEY" in str(exc)


def test_storyboard_mocked_gemini_success(monkeypatch):
    monkeypatch.setattr(storyboard, "get_gemini_api_key", lambda: "fake-test-key")

    class FakeModels:
        def generate_content(self, **kwargs):
            parsed = storyboard._GeminiStoryboard(
                title="  Wonders of Deep Ocean Light  ",
                scenes=[
                    storyboard._GeminiScene(
                        scene_number=1,
                        narration="Deep beneath the waves, living creatures create their own eerie blue glow.",
                        visual_prompt="Bioluminescent jellyfish drifting in dark abyssal ocean water, cinematic lighting",
                    ),
                    storyboard._GeminiScene(
                        scene_number=2,
                        narration="Chemical reactions inside specialized cells turn darkness into a hunting signal.",
                        visual_prompt="Close up glowing marine plankton sparkling in midnight sea, macro photography",
                    ),
                    storyboard._GeminiScene(
                        scene_number=3,
                        narration="Nature proves that even in total darkness, life finds a way to shine.",
                        visual_prompt="Wide underwater panorama of glowing coral reef at night, photorealistic",
                    ),
                ],
            )
            return SimpleNamespace(parsed=parsed)

    class FakeClient:
        def __init__(self, api_key: str):
            self.models = FakeModels()

    monkeypatch.setattr(storyboard.genai, "Client", FakeClient)

    result = storyboard.generate_storyboard("Bioluminescence", scene_count=3)
    assert result.title == "Wonders of Deep Ocean Light"
    assert len(result.scenes) == 3
    assert [s.scene_number for s in result.scenes] == [1, 2, 3]


def test_audio_and_video_compilation_end_to_end(tmp_path: Path):
    img1 = tmp_path / "scene_1.jpg"
    img2 = tmp_path / "scene_2.jpg"
    Image.new("RGB", (1280, 720), color=(24, 52, 96)).save(img1)
    Image.new("RGB", (1280, 720), color=(44, 96, 84)).save(img2)

    aud1 = tmp_path / "scene_1.mp3"
    aud2 = tmp_path / "scene_2.mp3"

    d1 = asyncio.run(generate_scene_audio("Scene one narration test.", "en-US-AriaNeural", aud1))
    d2 = asyncio.run(generate_scene_audio("Scene two narration test.", "en-US-GuyNeural", aud2))

    assert aud1.exists() and aud1.stat().st_size > 1000
    assert aud2.exists() and aud2.stat().st_size > 1000
    assert d1 > 0.5 and d2 > 0.5

    out_mp4 = tmp_path / "compiled.mp4"
    total_duration = compile_video([(img1, aud1), (img2, aud2)], out_mp4)

    assert out_mp4.exists()
    assert out_mp4.stat().st_size > 10000
    assert abs(total_duration - (d1 + d2)) < 0.5


def test_cors_origins_parsing(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://demo.vercel.app/, https://custom.example.com ")
    origins = config.get_cors_origins()
    assert "http://localhost:5173" in origins
    assert "https://demo.vercel.app" in origins
    assert "https://custom.example.com" in origins


def test_storyboard_retries_and_falls_back_on_503(monkeypatch):
    monkeypatch.setattr(storyboard, "get_gemini_api_key", lambda: "fake-test-key")
    monkeypatch.setattr(storyboard.time, "sleep", lambda _s: None)
    called_models: list[str] = []

    class FakeModels:
        def generate_content(self, **kwargs):
            model = kwargs["model"]
            called_models.append(model)
            if model == config.GEMINI_MODEL:
                raise RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")
            parsed = storyboard._GeminiStoryboard(
                title="Fallback Model Success",
                scenes=[
                    storyboard._GeminiScene(
                        scene_number=1,
                        narration="Scene one narration text.",
                        visual_prompt="Cinematic wide shot one",
                    ),
                    storyboard._GeminiScene(
                        scene_number=2,
                        narration="Scene two narration text.",
                        visual_prompt="Cinematic wide shot two",
                    ),
                    storyboard._GeminiScene(
                        scene_number=3,
                        narration="Scene three narration text.",
                        visual_prompt="Cinematic wide shot three",
                    ),
                ],
            )
            return SimpleNamespace(parsed=parsed)

    class FakeClient:
        def __init__(self, api_key: str):
            self.models = FakeModels()

    monkeypatch.setattr(storyboard.genai, "Client", FakeClient)

    result = storyboard.generate_storyboard("Resilience test", scene_count=3)
    assert result.title == "Fallback Model Success"
    assert called_models == [config.GEMINI_MODEL, config.GEMINI_MODEL, "gemini-2.5-flash-lite"]
