"""Programmatic MoviePy + FFmpeg video compiler (24 FPS H.264/AAC MP4)."""

from __future__ import annotations

import gc
import os
from pathlib import Path
from typing import Sequence

from app.config import VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH, get_ffmpeg_executable


class VideoCompilationError(RuntimeError):
    """Raised when MoviePy/FFmpeg fails to compile the final MP4."""


def compile_video(
    scene_pairs: Sequence[tuple[Path, Path]],
    output_path: Path,
) -> float:
    """
    Assemble ordered (image_path, audio_path) pairs into a 1280x720 24 FPS MP4.

    Each scene's visual duration matches the exact duration of its MP3 audio track.
    Returns total compiled video duration in seconds.
    """
    if not scene_pairs:
        raise VideoCompilationError("No scenes provided for video compilation.")

    ffmpeg_exe = get_ffmpeg_executable()
    if ffmpeg_exe:
        os.environ.setdefault("IMAGEIO_FFMPEG_EXE", ffmpeg_exe)

    from moviepy import AudioFileClip, ImageClip, concatenate_videoclips, vfx

    output_path.parent.mkdir(parents=True, exist_ok=True)
    audio_clips: list[AudioFileClip] = []
    video_clips: list[ImageClip] = []
    final_clip = None

    try:
        for idx, (img_path, audio_path) in enumerate(scene_pairs):
            if not img_path.exists():
                raise VideoCompilationError(f"Missing visual file: {img_path}")
            if not audio_path.exists():
                raise VideoCompilationError(f"Missing audio file: {audio_path}")

            audio = AudioFileClip(str(audio_path))
            audio_clips.append(audio)
            duration = max(0.5, float(audio.duration or 0.0))

            clip = ImageClip(str(img_path)).with_duration(duration)
            if clip.size != (VIDEO_WIDTH, VIDEO_HEIGHT):
                clip = clip.resized((VIDEO_WIDTH, VIDEO_HEIGHT))

            fade_len = min(0.3, duration / 4.0)
            effects = [vfx.FadeIn(fade_len), vfx.FadeOut(fade_len)]
            if idx == 0:
                effects = [vfx.FadeIn(min(0.4, duration / 4.0)), vfx.FadeOut(fade_len)]
            clip = clip.with_effects(effects).with_audio(audio)
            video_clips.append(clip)

        final_clip = concatenate_videoclips(video_clips, method="chain")
        total_duration = float(final_clip.duration or 0.0)

        final_clip.write_videofile(
            str(output_path),
            fps=VIDEO_FPS,
            codec="libx264",
            audio_codec="aac",
            preset="superfast",
            threads=1,
            ffmpeg_params=["-movflags", "+faststart", "-pix_fmt", "yuv420p", "-threads", "1"],
            logger=None,
        )
        return round(total_duration, 2)
    except VideoCompilationError:
        raise
    except Exception as exc:
        raise VideoCompilationError(f"MoviePy compilation failed: {exc}") from exc
    finally:
        if final_clip is not None:
            try:
                final_clip.close()
            except Exception:
                pass
        for clip in video_clips:
            try:
                clip.close()
            except Exception:
                pass
        for audio in audio_clips:
            try:
                audio.close()
            except Exception:
                pass
        gc.collect()
