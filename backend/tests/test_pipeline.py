"""Automated unit and integration tests for AI Short-Video Generator."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image

from app import config
from app.main import app
from app.services import assets, storyboard
from app.services.assets import generate_scene_audio, generate_scene_video, generate_stock_video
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


def test_video_models_and_health_endpoint():
    client = TestClient(app)
    health_resp = client.get("/api/health")
    assert health_resp.status_code == 200
    body = health_resp.json()
    assert "pollinations_configured" in body
    assert body["default_video_model"] in config.VALID_VIDEO_MODEL_IDS

    models_resp = client.get("/api/video-models")
    assert models_resp.status_code == 200
    ids = {m["id"] for m in models_resp.json()["models"]}
    assert {"prunaai/p-video", "google/veo-3.1-fast"}.issubset(ids)


def test_generate_scene_video_success_and_fallback(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(assets, "get_pollinations_api_key", lambda: "test-key")
    captured = {}

    class FakeResp:
        def __init__(self, status_code: int, content: bytes, content_type: str):
            self.status_code = status_code
            self.content = content
            self.headers = {"Content-Type": content_type}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    def fake_get_ok(url, params=None, headers=None, timeout=None):
        captured["url"] = url
        captured["params"] = params
        return FakeResp(200, b"\x00\x00\x00\x20ftypisom" + b"\x01" * 15000, "video/mp4")

    monkeypatch.setattr(assets.requests, "get", fake_get_ok)
    mp4_out = tmp_path / "scene_1.mp4"
    jpg_fallback = tmp_path / "scene_1.jpg"
    path, media_type, used_slide, warning = generate_scene_video(
        "Glowing jellyfish drifting through deep ocean",
        mp4_out,
        jpg_fallback,
        scene_number=1,
        duration_seconds=2.4,
        model="google/veo-3.1-fast",
    )
    assert path == mp4_out
    assert media_type == "video"
    assert used_slide is False
    assert warning is None
    assert captured["params"]["duration"] == 4
    assert captured["params"]["aspectRatio"] == "16:9"

    def fake_get_402(url, params=None, headers=None, timeout=None):
        return FakeResp(402, b"quota exceeded", "application/json")

    monkeypatch.setattr(assets.requests, "get", fake_get_402)
    monkeypatch.setattr(
        assets,
        "generate_scene_image",
        lambda prompt, out_path, **kw: (out_path, False, None),
    )
    path2, media_type2, used_slide2, warning2 = generate_scene_video(
        "Fallback test",
        tmp_path / "scene_2.mp4",
        tmp_path / "scene_2.jpg",
        scene_number=2,
        duration_seconds=5.0,
    )
    assert path2 == tmp_path / "scene_2.jpg"
    assert media_type2 == "image"
    assert used_slide2 is False
    assert "402" in (warning2 or "")


def test_video_clip_and_audio_compilation_end_to_end(tmp_path: Path):
    ffmpeg_exe = config.get_ffmpeg_executable()
    assert ffmpeg_exe

    vid1 = tmp_path / "scene_1.mp4"
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=navy:s=640x360:d=1.5:r=24",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(vid1),
        ],
        check=True,
        capture_output=True,
    )
    img2 = tmp_path / "scene_2.jpg"
    Image.new("RGB", (1280, 720), color=(44, 96, 84)).save(img2)

    aud1 = tmp_path / "scene_1.mp3"
    aud2 = tmp_path / "scene_2.mp3"
    d1 = asyncio.run(generate_scene_audio("First scene video loop check.", "en-US-AriaNeural", aud1))
    d2 = asyncio.run(generate_scene_audio("Second scene image check.", "en-US-GuyNeural", aud2))

    out_mp4 = tmp_path / "mixed_compiled.mp4"
    total_duration = compile_video([(vid1, aud1), (img2, aud2)], out_mp4)
    assert out_mp4.exists()
    assert out_mp4.stat().st_size > 10000
    assert abs(total_duration - (d1 + d2)) < 0.5


def test_generate_stock_video_pixabay_and_fallback(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(assets, "get_pixabay_api_key", lambda: "free-pixabay-key")
    monkeypatch.setattr(assets, "get_pexels_api_key", lambda: "")

    class FakeJsonResp:
        ok = True

        def json(self):
            return {
                "hits": [
                    {
                        "videos": {
                            "medium": {
                                "url": "https://cdn.pixabay.com/video/ocean_clip.mp4",
                                "size": 500000,
                            }
                        }
                    }
                ]
            }

    monkeypatch.setattr(assets.requests, "get", lambda *a, **kw: FakeJsonResp())

    def fake_download(url, out_path, headers=None):
        out_path.write_bytes(b"\x00\x00\x00\x20ftypisom" + b"\x02" * 12000)
        return True

    monkeypatch.setattr(assets, "_download_valid_mp4", fake_download)
    mp4_out = tmp_path / "stock_1.mp4"
    path, media_type, used_slide, warning = generate_stock_video(
        "Glowing jellyfish drifting underwater",
        mp4_out,
        tmp_path / "stock_1.jpg",
        scene_number=1,
    )
    assert path == mp4_out
    assert media_type == "video"
    assert used_slide is False
    assert warning is None

    monkeypatch.setattr(assets, "get_pixabay_api_key", lambda: "")
    monkeypatch.setattr(
        assets,
        "generate_scene_image",
        lambda prompt, out_path, **kw: (out_path, False, None),
    )
    path2, media_type2, _, warning2 = generate_stock_video(
        "Deep ocean glow",
        tmp_path / "stock_2.mp4",
        tmp_path / "stock_2.jpg",
        scene_number=2,
    )
    assert path2 == tmp_path / "stock_2.jpg"
    assert media_type2 == "image"
    assert "PIXABAY_API_KEY" in (warning2 or "")
