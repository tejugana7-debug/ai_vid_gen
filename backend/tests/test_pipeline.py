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
from app.services.assets import (
    extract_last_frame,
    generate_hf_ai_video,
    generate_scene_audio,
    generate_stock_video,
    probe_video_stream_info,
)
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
    assert called_models == [config.GEMINI_MODEL, config.GEMINI_MODEL, "gemini-3.5-flash"]


def test_storyboard_skips_404_model_to_next_fallback(monkeypatch):
    monkeypatch.setattr(storyboard, "get_gemini_api_key", lambda: "fake-test-key")
    monkeypatch.setattr(storyboard.time, "sleep", lambda _s: None)
    called_models: list[str] = []

    class FakeModels:
        def generate_content(self, **kwargs):
            model = kwargs["model"]
            called_models.append(model)
            if model == config.GEMINI_MODEL:
                raise RuntimeError("404 NOT_FOUND. Model no longer available.")
            parsed = storyboard._GeminiStoryboard(
                title="404 Fallback Success",
                scenes=[
                    storyboard._GeminiScene(
                        scene_number=i,
                        narration=f"Scene {i} narration text.",
                        visual_prompt=f"Cinematic shot {i}",
                    )
                    for i in (1, 2, 3)
                ],
            )
            return SimpleNamespace(parsed=parsed)

    class FakeClient:
        def __init__(self, api_key: str):
            self.models = FakeModels()

    monkeypatch.setattr(storyboard.genai, "Client", FakeClient)
    result = storyboard.generate_storyboard("404 fallback test", scene_count=3)
    assert result.title == "404 Fallback Success"
    assert called_models == [config.GEMINI_MODEL, "gemini-3.5-flash"]


def test_health_reports_free_modes():
    client = TestClient(app)
    health_resp = client.get("/api/health")
    assert health_resp.status_code == 200
    body = health_resp.json()
    assert "pollinations_configured" in body
    assert "stock_video_configured" in body
    assert "hf_video_configured" in body


def test_video_clip_and_audio_compilation_with_captions(tmp_path: Path):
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
    total_duration = compile_video(
        [(vid1, aud1), (img2, aud2)],
        out_mp4,
        captions=["First scene caption line.", "Second scene caption line."],
    )
    assert out_mp4.exists()
    assert out_mp4.stat().st_size > 10000
    assert abs(total_duration - (d1 + d2)) < 0.5


def test_generate_stock_video_prioritizes_stock_query(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(assets, "get_pixabay_api_key", lambda: "free-pixabay-key")
    monkeypatch.setattr(assets, "get_pexels_api_key", lambda: "")
    queried: list[str] = []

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

    def fake_get(url, params=None, **kw):
        queried.append(params["q"])
        return FakeJsonResp()

    monkeypatch.setattr(assets.requests, "get", fake_get)

    def fake_download(url, out_path, headers=None):
        out_path.write_bytes(b"\x00\x00\x00\x20ftypisom" + b"\x02" * 12000)
        return True

    monkeypatch.setattr(assets, "_download_valid_mp4", fake_download)
    mp4_out = tmp_path / "stock_1.mp4"
    path, media_type, used_slide, warning = generate_stock_video(
        "Long descriptive prompt about an agent in rain",
        mp4_out,
        tmp_path / "stock_1.jpg",
        scene_number=1,
        stock_query="rainy night city",
    )
    assert path == mp4_out
    assert media_type == "video"
    assert used_slide is False
    assert warning is None
    assert queried[0] == "rainy night city"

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


def test_hf_ai_video_chaining_and_native_audio_compile(monkeypatch, tmp_path: Path):
    ffmpeg_exe = config.get_ffmpeg_executable()
    assert ffmpeg_exe

    # Create a real 1.5s clip with a native audio stream
    sample_vid = tmp_path / "ltx_sample.mp4"
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=teal:s=640x360:d=1.5:r=24",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(sample_vid),
        ],
        check=True,
        capture_output=True,
    )

    dur, has_aud = probe_video_stream_info(sample_vid)
    assert dur >= 1.4 and has_aud is True

    last_frame = tmp_path / "last_frame.jpg"
    extracted = extract_last_frame(sample_vid, last_frame)
    assert extracted == last_frame and last_frame.exists()

    monkeypatch.setattr(assets, "get_hf_token", lambda: "hf_test_token")
    monkeypatch.setattr(
        assets,
        "_animate_image_ltx23",
        lambda img, prompt, d, s, out_mp4, tok, dl: out_mp4.write_bytes(sample_vid.read_bytes()) and out_mp4,
    )
    out_chained = tmp_path / "scene_2.mp4"
    path, media_type, used_slide, warning = generate_hf_ai_video(
        "Agent leaps across neon rooftop in rain",
        out_chained,
        tmp_path / "scene_2_kf.jpg",
        scene_number=2,
        start_frame_path=last_frame,
    )
    assert path == out_chained
    assert media_type == "video"
    assert used_slide is False
    assert warning is None

    # Test native-audio compilation (audio_path=None) + silent fallback image
    img_fallback = tmp_path / "scene_3.jpg"
    Image.new("RGB", (1280, 720), color=(20, 30, 50)).save(img_fallback)
    out_native = tmp_path / "native_final.mp4"
    total_dur = compile_video([(out_chained, None), (img_fallback, None)], out_native)
    assert out_native.exists() and out_native.stat().st_size > 10000
    final_dur, final_has_aud = probe_video_stream_info(out_native)
    assert final_has_aud is True
    assert abs(total_dur - final_dur) < 0.5
