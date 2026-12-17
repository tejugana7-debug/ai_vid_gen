"""Generate the 3 curated showcase videos in backend/samples/ using the app pipeline."""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from pathlib import Path

from app.config import SAMPLES_DIR, STORAGE_DIR
from app.services.assets import generate_scene_audio, generate_scene_image
from app.services.compiler import compile_video
from app.services.storyboard import generate_storyboard

SAMPLE_SPECS = [
    {
        "id": "bioluminescence",
        "filename": "sample_1_bioluminescence.mp4",
        "topic": "How bioluminescent deep-sea creatures create living light in the abyss",
        "scene_count": 4,
        "voice": "en-US-AriaNeural",
        "style": "Cinematic Documentary",
        "description": "4-scene documentary short exploring deep-sea bioluminescence, narrated by Aria.",
    },
    {
        "id": "roman-concrete",
        "filename": "sample_2_roman_concrete.mp4",
        "topic": "Why ancient Roman concrete self-heals and survives 2,000 years in seawater",
        "scene_count": 4,
        "voice": "en-GB-RyanNeural",
        "style": "Minimalist Editorial",
        "description": "4-scene engineering explainer on self-healing Roman marine concrete, narrated by Ryan.",
    },
    {
        "id": "jwst-mirrors",
        "filename": "sample_3_jwst_mirrors.mp4",
        "topic": "How the James Webb Space Telescope uses origami gold mirrors to see cosmic dawn",
        "scene_count": 4,
        "voice": "en-US-GuyNeural",
        "style": "Sci-Fi Concept Art",
        "description": "4-scene space-tech short on JWST gold-coated mirrors, narrated by Guy.",
    },
]


async def build_all_samples() -> None:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    tmp_root = STORAGE_DIR / "sample_build_tmp"
    if tmp_root.exists():
        shutil.rmtree(tmp_root, ignore_errors=True)
    tmp_root.mkdir(parents=True, exist_ok=True)

    # Remove ad-hoc test image if present
    test_img = STORAGE_DIR / "test_img.jpg"
    if test_img.exists():
        test_img.unlink()

    manifest = []
    for idx, spec in enumerate(SAMPLE_SPECS, start=1):
        print(f"[{idx}/3] Generating storyboard for: {spec['topic']}")
        sb = generate_storyboard(
            topic=spec["topic"],
            scene_count=spec["scene_count"],
            voice=spec["voice"],
            style=spec["style"],
        )
        print(f"  Title: {sb.title} ({len(sb.scenes)} scenes)")

        work_dir = tmp_root / spec["id"]
        work_dir.mkdir(parents=True, exist_ok=True)
        scene_pairs: list[tuple[Path, Path]] = []
        used_urls: set[str] = set()

        for scene in sb.scenes:
            aud_path = work_dir / f"scene_{scene.scene_number}.mp3"
            img_path = work_dir / f"scene_{scene.scene_number}.jpg"

            dur = await generate_scene_audio(scene.narration, spec["voice"], aud_path)
            _, used_fallback, warning = generate_scene_image(
                scene.visual_prompt,
                img_path,
                scene_number=scene.scene_number,
                max_attempts=2,
                used_urls=used_urls,
            )
            print(
                f"  Scene {scene.scene_number}: audio={dur:.2f}s, "
                f"fallback={used_fallback}" + (f" ({warning})" if warning else "")
            )
            scene_pairs.append((img_path, aud_path))

        out_mp4 = SAMPLES_DIR / spec["filename"]
        total_dur = compile_video(scene_pairs, out_mp4)
        print(f"  Compiled -> {out_mp4.name} ({total_dur:.2f}s, {out_mp4.stat().st_size} bytes)")

        manifest.append(
            {
                "id": spec["id"],
                "filename": spec["filename"],
                "title": sb.title,
                "topic": spec["topic"],
                "voice": spec["voice"],
                "scene_count": len(sb.scenes),
                "duration_seconds": total_dur,
                "description": spec["description"],
            }
        )

    manifest_path = SAMPLES_DIR / "samples.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    shutil.rmtree(tmp_root, ignore_errors=True)
    print("All 3 sample videos and samples.json generated successfully.")


if __name__ == "__main__":
    asyncio.run(build_all_samples())
