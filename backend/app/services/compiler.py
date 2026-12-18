"""Low-memory FFmpeg video compiler supporting AI video clips and image scenes (24 FPS H.264/AAC MP4)."""

from __future__ import annotations

import gc
import math
import subprocess
import tempfile
import textwrap
from pathlib import Path
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

from app.config import VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH, get_ffmpeg_executable
from app.services.assets import get_audio_duration, probe_video_stream_info


class VideoCompilationError(RuntimeError):
    """Raised when FFmpeg fails to compile the final MP4."""


_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}


def _create_caption_overlay(caption_text: str, out_png_path: Path) -> None:
    """Render a crisp semi-transparent caption pill PNG for the bottom of a 1280x720 frame."""
    cleaned = " ".join(caption_text.split())
    lines = textwrap.wrap(cleaned, width=56)[:2]
    ov_height = 148
    img = Image.new("RGBA", (VIDEO_WIDTH, ov_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font = ImageFont.load_default(size=28)
    line_heights = []
    line_widths = []
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        line_widths.append(bbox[2] - bbox[0])
        line_heights.append(bbox[3] - bbox[1])

    max_w = max(line_widths) if line_widths else 200
    total_h = sum(line_heights) + max(0, len(lines) - 1) * 10
    pad_x, pad_y = 32, 16
    box_w = min(VIDEO_WIDTH - 80, max_w + pad_x * 2)
    box_h = total_h + pad_y * 2
    x0 = (VIDEO_WIDTH - box_w) // 2
    y0 = ov_height - box_h - 24
    draw.rounded_rectangle(
        [(x0, y0), (x0 + box_w, y0 + box_h)],
        radius=18,
        fill=(10, 15, 30, 190),
    )

    y_cursor = y0 + pad_y
    for line, lh in zip(lines, line_heights):
        draw.text(
            (VIDEO_WIDTH // 2, y_cursor + lh // 2),
            line,
            fill=(255, 255, 255, 248),
            font=font,
            anchor="mm",
        )
        y_cursor += lh + 10

    img.save(out_png_path, format="PNG")


def _run_ffmpeg(cmd: list[str], context: str) -> None:
    """Execute an FFmpeg command and raise VideoCompilationError on failure."""
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        stderr_tail = (proc.stderr or "").strip()[-800:]
        raise VideoCompilationError(f"FFmpeg {context} failed: {stderr_tail or 'unknown error'}")


def compile_video(
    scene_pairs: Sequence[tuple[Path, Path | None]],
    output_path: Path,
    captions: Sequence[str] | None = None,
) -> float:
    """
    Assemble ordered (media_path, audio_path) pairs into a 1280x720 24 FPS MP4.

    Accepts AI video clips (.mp4), stock video clips (.mp4), or AI images (.jpg/.png,
    animated via 4-pattern Ken Burns). When `audio_path` is None, preserves the clip's
    native audio stream (or synthesizes silent stereo audio if absent).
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
                is_video = media_path.suffix.lower() in _VIDEO_EXTENSIONS

                if audio_path is not None:
                    if not audio_path.exists():
                        raise VideoCompilationError(f"Missing audio file: {audio_path}")
                    duration = max(0.5, float(get_audio_duration(audio_path)))
                    has_native_audio = False
                elif is_video:
                    vid_dur, has_native_audio = probe_video_stream_info(media_path)
                    duration = max(1.0, vid_dur)
                else:
                    duration = 4.0
                    has_native_audio = False

                total_duration += duration

                fade_len = min(0.3, duration / 4.0)
                fade_in = min(0.4, duration / 4.0) if idx == 0 else 0.0
                fade_out = fade_len if idx == len(scene_pairs) - 1 else 0.0
                fade_out_start = max(0.0, duration - fade_out)

                fade_filters = []
                if fade_in > 0:
                    fade_filters.append(f"fade=t=in:st=0:d={fade_in:.3f}")
                if fade_out > 0:
                    fade_filters.append(f"fade=t=out:st={fade_out_start:.3f}:d={fade_out:.3f}")
                fade_chain = ("," + ",".join(fade_filters)) if fade_filters else ""

                seg_path = tmp_path / f"seg_{idx:03d}.mp4"

                if is_video:
                    input_args = (
                        ["-i", str(media_path)]
                        if audio_path is None
                        else ["-stream_loop", "-1", "-i", str(media_path)]
                    )
                    base_filter = (
                        f"[0:v]scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=increase,"
                        f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT},"
                        f"fps={VIDEO_FPS},"
                        f"setsar=1{fade_chain}[base]"
                    )
                else:
                    # Pronounced 4-pattern camera motion (pan + zoom + tilt) across scenes
                    total_frames = max(12, math.ceil(duration * VIDEO_FPS))
                    p_expr = f"(on/{total_frames})"
                    pattern = idx % 4
                    if pattern == 0:
                        # Push-in + pan left-to-right
                        zoom_expr = f"1.06+0.22*{p_expr}"
                        x_expr = f"(iw-iw/zoom)*(0.12+0.76*{p_expr})"
                        y_expr = f"(ih-ih/zoom)*(0.48-0.16*{p_expr})"
                    elif pattern == 1:
                        # Pull-back + pan right-to-left
                        zoom_expr = f"1.28-0.22*{p_expr}"
                        x_expr = f"(iw-iw/zoom)*(0.88-0.76*{p_expr})"
                        y_expr = f"(ih-ih/zoom)*(0.35+0.22*{p_expr})"
                    elif pattern == 2:
                        # Dramatic tilt-up + push-in
                        zoom_expr = f"1.08+0.20*{p_expr}"
                        x_expr = "(iw-iw/zoom)*0.50"
                        y_expr = f"(ih-ih/zoom)*(0.84-0.68*{p_expr})"
                    else:
                        # Sweeping horizontal pan + slight zoom
                        zoom_expr = f"1.18+0.10*{p_expr}"
                        x_expr = f"(iw-iw/zoom)*(0.05+0.90*{p_expr})"
                        y_expr = f"(ih-ih/zoom)*(0.30+0.30*{p_expr})"

                    input_args = ["-i", str(media_path)]
                    base_filter = (
                        "[0:v]scale=3200:1800:force_original_aspect_ratio=increase,"
                        "crop=3200:1800,"
                        f"zoompan=z='{zoom_expr}':x='{x_expr}':y='{y_expr}':"
                        f"d={total_frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS},"
                        f"setsar=1{fade_chain}[base]"
                    )

                extra_inputs: list[str] = []
                next_idx = 1
                if audio_path is not None:
                    extra_inputs.extend(["-i", str(audio_path)])
                    audio_map = f"{next_idx}:a:0"
                    next_idx += 1
                elif is_video and has_native_audio:
                    audio_map = "0:a:0"
                else:
                    extra_inputs.extend(
                        ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
                    )
                    audio_map = f"{next_idx}:a:0"
                    next_idx += 1

                caption_text = (
                    " ".join(captions[idx].split())
                    if captions and idx < len(captions) and captions[idx]
                    else ""
                )
                if caption_text:
                    cap_png = tmp_path / f"cap_{idx:03d}.png"
                    _create_caption_overlay(caption_text, cap_png)
                    extra_inputs.extend(
                        ["-loop", "1", "-framerate", str(VIDEO_FPS), "-i", str(cap_png)]
                    )
                    filter_complex = (
                        f"{base_filter};[base][{next_idx}:v]overlay=0:H-h:shortest=1[vout]"
                    )
                else:
                    filter_complex = f"{base_filter};[base]null[vout]"

                cmd = [
                    ffmpeg_exe,
                    "-y",
                    *input_args,
                    *extra_inputs,
                    "-filter_complex",
                    filter_complex,
                    "-map",
                    "[vout]",
                    "-map",
                    audio_map,
                    "-t",
                    f"{duration:.3f}",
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
