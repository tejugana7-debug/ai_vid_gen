"""FastAPI application entrypoint for AI Short-Video Generator."""

from __future__ import annotations

import asyncio
import json
import random
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.config import (
    JOBS_DIR,
    SAMPLES_DIR,
    VALID_VOICE_IDS,
    VIDEO_FPS,
    VIDEO_HEIGHT,
    VIDEO_WIDTH,
    VOICE_PRESETS,
    get_cors_origins,
    get_ffmpeg_executable,
    get_gemini_api_key,
    get_hf_token,
    get_pexels_api_key,
    get_pixabay_api_key,
    get_pollinations_api_key,
)
from app.schemas import (
    JobStatusResponse,
    RenderRequest,
    SampleVideoItem,
    SceneAssetStatus,
    StoryboardRequest,
    StoryboardResponse,
)
from app.services.assets import (
    extract_last_frame,
    generate_hf_ai_video,
    generate_scene_audio,
    generate_scene_image,
    generate_stock_video,
    probe_video_stream_info,
)
from app.services.compiler import compile_video
from app.services.storyboard import StoryboardGenerationError, generate_storyboard

app = FastAPI(
    title="AI Short-Video Generator API",
    version="1.0.0",
    description="Generate storyboards, neural voiceovers, visuals, and compiled MP4 shorts.",
)

_cors_origins = get_cors_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_JOBS: dict[str, JobStatusResponse] = {}
_JOBS_LOCK = threading.Lock()
_RENDER_SEMAPHORE = threading.Semaphore(1)


def _update_job(job_id: str, **updates) -> None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            return
        _JOBS[job_id] = job.model_copy(update=updates)


def _run_render_pipeline(job_id: str, req: RenderRequest) -> None:
    """Execute TTS, visual retrieval, and MoviePy compilation in a background thread."""
    _RENDER_SEMAPHORE.acquire()
    try:
        _execute_render_pipeline(job_id, req)
    finally:
        _RENDER_SEMAPHORE.release()


def _execute_render_pipeline(job_id: str, req: RenderRequest) -> None:
    """Run asset generation and compilation while holding the single render slot."""
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    total_scenes = len(req.scenes)
    warnings: list[str] = []

    scene_statuses = [
        SceneAssetStatus(
            scene_number=s.scene_number,
            narration=s.narration,
            visual_prompt=s.visual_prompt,
        )
        for s in req.scenes
    ]
    _update_job(
        job_id,
        stage="generating_assets",
        progress_pct=8,
        message=f"Starting asset generation for {total_scenes} scenes...",
        scene_assets=scene_statuses,
    )

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    scene_pairs: list[tuple[Path, Path | None]] = []
    used_urls: set[str] = set()

    try:
        job_seed = random.randint(1000, 999999)
        prev_last_frame: Path | None = None
        skip_hf_video = False

        for idx, scene in enumerate(req.scenes):
            num = scene.scene_number
            base_pct = 10 + int((idx / total_scenes) * 60)
            if req.generation_mode == "ai_video":
                asset_label = "AI video (HF I2V)"
            elif req.generation_mode == "stock":
                asset_label = "stock video clip"
            else:
                asset_label = "AI visual"
            audio_note = "native audio" if req.audio_mode == "native" else "voiceover"
            _update_job(
                job_id,
                progress_pct=base_pct,
                message=f"Scene {idx + 1}/{total_scenes}: Generating {audio_note} & {asset_label}...",
            )

            audio_filename = f"scene_{num}.mp3"
            image_filename = f"scene_{num}.jpg"
            video_filename = f"scene_{num}.mp4"
            audio_path: Path | None = job_dir / audio_filename
            image_path = job_dir / image_filename
            video_path = job_dir / video_filename

            if req.audio_mode == "voiceover":
                duration = loop.run_until_complete(
                    generate_scene_audio(scene.narration, req.voice, audio_path)
                )
            else:
                audio_path = None
                duration = 4.5

            if idx > 0:
                time.sleep(1.0)

            if req.generation_mode == "ai_video":
                media_path, media_type, used_fallback, warning = generate_hf_ai_video(
                    scene.visual_prompt,
                    video_path,
                    image_path,
                    scene_number=num,
                    duration_seconds=duration,
                    seed=job_seed,
                    start_frame_path=prev_last_frame if req.chain_scenes else None,
                    used_urls=used_urls,
                    skip_hf_video=skip_hf_video,
                )
                if warning and "quota" in warning.lower():
                    skip_hf_video = True
                if media_type == "video" and req.chain_scenes:
                    next_start = job_dir / f"last_frame_{num}.jpg"
                    prev_last_frame = extract_last_frame(media_path, next_start)
                else:
                    prev_last_frame = None
            elif req.generation_mode == "stock":
                media_path, media_type, used_fallback, warning = generate_stock_video(
                    scene.visual_prompt,
                    video_path,
                    image_path,
                    scene_number=num,
                    seed=job_seed,
                    used_urls=used_urls,
                    stock_query=scene.stock_query,
                )
            else:
                media_path, used_fallback, warning = generate_scene_image(
                    scene.visual_prompt,
                    image_path,
                    scene_number=num,
                    seed=job_seed,
                    used_urls=used_urls,
                )
                media_type = "image"

            if req.audio_mode == "native":
                if media_type == "video":
                    duration, _ = probe_video_stream_info(media_path)
                else:
                    duration = 4.0

            if warning:
                warnings.append(warning)

            scene_statuses[idx] = scene_statuses[idx].model_copy(
                update={
                    "media_type": media_type,
                    "image_url": f"/api/jobs/{job_id}/assets/{image_filename}" if media_type == "image" else None,
                    "video_url": f"/api/jobs/{job_id}/assets/{video_filename}" if media_type == "video" else None,
                    "audio_url": f"/api/jobs/{job_id}/assets/{audio_filename}" if audio_path else None,
                    "duration_seconds": round(duration, 2),
                    "used_fallback_visual": used_fallback,
                }
            )
            scene_pairs.append((media_path, audio_path))

            done_pct = 10 + int(((idx + 1) / total_scenes) * 60)
            _update_job(
                job_id,
                progress_pct=done_pct,
                message=f"Scene {idx + 1}/{total_scenes} assets ready ({duration:.1f}s).",
                scene_assets=list(scene_statuses),
                warnings=list(warnings),
            )

        _update_job(
            job_id,
            stage="rendering_video",
            progress_pct=78,
            message="Compiling scenes, transitions, and audio into 24 FPS MP4...",
        )

        output_mp4 = job_dir / "output.mp4"
        total_duration = compile_video(
            scene_pairs,
            output_mp4,
            captions=[s.narration for s in req.scenes] if req.audio_mode == "voiceover" else None,
        )

        _update_job(
            job_id,
            stage="completed",
            progress_pct=100,
            message="Video compiled successfully!",
            video_url=f"/api/jobs/{job_id}/video",
            download_url=f"/api/jobs/{job_id}/video?download=1",
            duration_seconds=total_duration,
            warnings=list(warnings),
        )
    except Exception as exc:
        _update_job(
            job_id,
            stage="failed",
            message="Video generation failed.",
            error=str(exc),
            warnings=list(warnings),
        )
    finally:
        loop.close()


@app.get("/api/health")
def health_check():
    """Return environment readiness for Gemini, HF Video, stock video, and FFmpeg."""
    ffmpeg_path = get_ffmpeg_executable()
    gemini_configured = bool(get_gemini_api_key())
    pollinations_configured = bool(get_pollinations_api_key())
    stock_video_configured = bool(get_pixabay_api_key() or get_pexels_api_key())
    hf_video_configured = bool(get_hf_token())
    return {
        "status": "ok",
        "gemini_configured": gemini_configured,
        "pollinations_configured": pollinations_configured,
        "stock_video_configured": stock_video_configured,
        "hf_video_configured": hf_video_configured,
        "ffmpeg_available": bool(ffmpeg_path),
        "video_spec": {
            "width": VIDEO_WIDTH,
            "height": VIDEO_HEIGHT,
            "fps": VIDEO_FPS,
        },
    }


@app.get("/api/voices")
def list_voices():
    """Return available edge-tts narrator voice presets."""
    return {"voices": VOICE_PRESETS}


@app.post("/api/storyboard", response_model=StoryboardResponse)
def create_storyboard(req: StoryboardRequest):
    """Generate an editable multi-scene storyboard using Gemini 2.5 Flash."""
    voice = req.voice if req.voice in VALID_VOICE_IDS else VOICE_PRESETS[0]["id"]
    try:
        return generate_storyboard(
            topic=req.topic,
            scene_count=req.scene_count,
            voice=voice,
            style=req.style,
        )
    except StoryboardGenerationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/render", response_model=JobStatusResponse)
def start_render_job(req: RenderRequest):
    """Start asynchronous audio/visual generation and FFmpeg MP4 compilation."""
    if req.voice not in VALID_VOICE_IDS:
        raise HTTPException(status_code=400, detail=f"Unsupported voice preset: {req.voice}")

    job_id = uuid.uuid4().hex[:12]
    initial_status = JobStatusResponse(
        job_id=job_id,
        title=req.title.strip() or "AI Short Video",
        stage="queued",
        progress_pct=2,
        message="Render job queued...",
        scene_assets=[
            SceneAssetStatus(
                scene_number=s.scene_number,
                narration=s.narration,
                visual_prompt=s.visual_prompt,
            )
            for s in req.scenes
        ],
    )
    with _JOBS_LOCK:
        _JOBS[job_id] = initial_status

    worker = threading.Thread(
        target=_run_render_pipeline,
        args=(job_id, req),
        daemon=True,
    )
    worker.start()
    return initial_status


@app.get("/api/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(job_id: str):
    """Poll render job status and generated asset URLs."""
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@app.get("/api/jobs/{job_id}/assets/{filename}")
def get_job_asset(job_id: str, filename: str):
    """Serve generated scene image, video, or audio files safely."""
    safe_name = Path(filename).name
    if safe_name != filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    asset_path = JOBS_DIR / Path(job_id).name / safe_name
    if not asset_path.is_file():
        raise HTTPException(status_code=404, detail="Asset not found.")
    if safe_name.endswith(".mp4"):
        media_type = "video/mp4"
    elif safe_name.endswith(".jpg"):
        media_type = "image/jpeg"
    else:
        media_type = "audio/mpeg"
    return FileResponse(asset_path, media_type=media_type)


@app.get("/api/jobs/{job_id}/video")
def get_job_video(job_id: str, download: bool = Query(default=False)):
    """Stream or download the compiled MP4 video for a completed job."""
    video_path = JOBS_DIR / Path(job_id).name / "output.mp4"
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="Compiled video not found.")

    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    slug = (
        "".join(ch if ch.isalnum() or ch in "-_ " else "" for ch in (job.title if job else "short"))
        .strip()
        .replace(" ", "_")
        or "ai_short"
    )
    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{slug}.mp4"'
    return FileResponse(video_path, media_type="video/mp4", headers=headers)


@app.get("/api/samples", response_model=list[SampleVideoItem])
def list_samples():
    """Return curated showcase videos stored in backend/samples/."""
    manifest_path = SAMPLES_DIR / "samples.json"
    if not manifest_path.is_file():
        return []
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        items: list[SampleVideoItem] = []
        for entry in raw:
            filename = entry.get("filename", "")
            if (SAMPLES_DIR / filename).is_file():
                items.append(
                    SampleVideoItem(
                        id=entry["id"],
                        title=entry["title"],
                        topic=entry["topic"],
                        voice=entry["voice"],
                        scene_count=int(entry["scene_count"]),
                        duration_seconds=float(entry["duration_seconds"]),
                        video_url=f"/api/samples/{filename}",
                        download_url=f"/api/samples/{filename}?download=1",
                        description=entry["description"],
                    )
                )
        return items
    except Exception:
        return []


@app.get("/api/samples/{filename}")
def get_sample_video(filename: str, download: bool = Query(default=False)):
    """Serve a curated sample MP4 video."""
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.endswith(".mp4"):
        raise HTTPException(status_code=400, detail="Invalid sample filename.")
    sample_path = SAMPLES_DIR / safe_name
    if not sample_path.is_file():
        raise HTTPException(status_code=404, detail="Sample video not found.")
    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{safe_name}"'
    return FileResponse(sample_path, media_type="video/mp4", headers=headers)
