"""Low-memory FFmpeg video compiler supporting AI video clips and image scenes (24 FPS H.264/AAC MP4)."""

from __future__ import annotations

import gc
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from app.config import VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH, get_ffmpeg_executable
from app.services.assets import get_audio_duration


class VideoCompilationError(RuntimeError):
    """Raised when FFmpeg fails to compile the final MP4."""


_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}


def _run_ffmpeg(cmd: list[str], context: str) -> None:
    """Execute an FFmpeg command and raise VideoCompilationError on failure."""
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        stderr_tail = (proc.stderr or "").strip()[-800:]
        raise VideoCompilationError(f"FFmpeg {context} failed: {stderr_tail or 'unknown error'}")


def compile_video(
    scene_pairs: Sequence[tuple[Path, Path]],
    output_path: Path,
) -> float:
    """
    Assemble ordered (media_path, audio_path) pairs into a 1280x720 24 FPS MP4.

    Accepts either AI-generated video clips (.mp4) or still images (.jpg/.png).
    Each scene is normalized independently with single-threaded FFmpeg to match its
    exact audio duration, then joined with concat demuxer stream copy (-c copy) to
    keep peak memory well under 512 MB.
    """
    if not scene_pairs:
        raise VideoCompilationError("No scenes provided for video compilation.")

    ffmpeg_exe = get_ffmpeg_executable()
    if not ffmpeg_exe:
        raise VideoCompilationError("FFmpeg executable not found.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    total_duration = 0.0

    with tempfile.TemporaryDirectory(dir=output_path.parent, prefix="_compile_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        segment_paths: list[Path] = []

        try:
            for idx, (media_path, audio_path) in enumerate(scene_pairs):
                if not media_path.exists():
                    raise VideoCompilationError(f"Missing visual file: {media_path}")
                if not audio_path.exists():
                    raise VideoCompilationError(f"Missing audio file: {audio_path}")

                duration = max(0.5, float(get_audio_duration(audio_path)))
                total_duration += duration

                fade_len = min(0.3, duration / 4.0)
                if idx == 0:
                    fade_in = min(0.4, duration / 4.0)
                else:
                    fade_in = fade_len
                fade_out_start = max(0.0, duration - fade_len)

                seg_path = tmp_path / f"seg_{idx:03d}.mp4"
                is_video = media_path.suffix.lower() in _VIDEO_EXTENSIONS

                if is_video:
                    input_args = ["-stream_loop", "-1", "-i", str(media_path)]
                    vf = (
                        f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=increase,"
                        f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT},"
                        f"fps={VIDEO_FPS},"
                        "setsar=1,"
                        f"fade=t=in:st=0:d={fade_in:.3f},"
                        f"fade=t=out:st={fade_out_start:.3f}:d={fade_len:.3f}"
                    )
                else:
                    # Smooth alternating Ken Burns motion on image scenes so output is never static
                    total_frames = max(12, math.ceil(duration * VIDEO_FPS))
                    if idx % 2 == 0:
                        zoom_expr = f"1+0.12*(on/{total_frames})"
                    else:
                        zoom_expr = f"1.12-0.10*(on/{total_frames})"
                    input_args = ["-i", str(media_path)]
                    vf = (
                        f"scale=2560:1440:force_original_aspect_ratio=increase,"
                        f"crop=2560:1440,"
                        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                        f"d={total_frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS},"
                        "setsar=1,"
                        f"fade=t=in:st=0:d={fade_in:.3f},"
                        f"fade=t=out:st={fade_out_start:.3f}:d={fade_len:.3f}"
                    )

                cmd = [
                    ffmpeg_exe,
                    "-y",
                    *input_args,
                    "-i",
                    str(audio_path),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-t",
                    f"{duration:.3f}",
                    "-vf",
                    vf,
                    "-c:v",
                    "libx264",
                    "-preset",
                    "superfast",
                    "-threads",
                    "1",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    "-b:a",
                    "128k",
                    str(seg_path),
                ]
                _run_ffmpeg(cmd, f"scene {idx + 1} encode")
                segment_paths.append(seg_path)

            concat_file = tmp_path / "concat.txt"
            concat_lines = [f"file '{seg.name}'" for seg in segment_paths]
            concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

            concat_cmd = [
                ffmpeg_exe,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(output_path),
            ]
            _run_ffmpeg(concat_cmd, "concatenation")
            return round(total_duration, 2)
        except VideoCompilationError:
            raise
        except Exception as exc:
            raise VideoCompilationError(f"FFmpeg compilation failed: {exc}") from exc
        finally:
            gc.collect()
