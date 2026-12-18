# AI Short-Video Generator

An end-to-end **Text-to-Video Short Studio** web application built with **FastAPI**, **React (Vite + Tailwind CSS)**, **Google Gemini (`gemini-2.5-flash`)**, **Pollinations.ai** + **Openverse**, **`edge-tts`**, and **MoviePy 2.x + FFmpeg**.

Turn any topic into an editable multi-scene storyboard, synthesize neural voiceovers and matching 16:9 visuals, and compile a synchronized **1280×720, 24 FPS H.264/AAC MP4** with smooth transitions directly in the browser.

---

## Features

- **AI Storyboard Generator (`gemini-2.5-flash`)**: Converts a user topic into a structured 3–5 scene JSON storyboard (`title`, `scene_number`, `narration`, `visual_prompt`) using Google Gemini structured outputs.
- **Visual Style & Voice Selection**:
  - **5 Visual Styles**: `Cinematic Documentary`, `Vibrant 3D Animation`, `Minimalist Editorial`, `Sci-Fi Concept Art`, and `Warm Watercolor Illustration`.
  - **6 Neural Narrator Voices (`edge-tts`)**: `en-US-AriaNeural`, `en-US-GuyNeural`, `en-US-JennyNeural`, `en-GB-SoniaNeural`, `en-GB-RyanNeural`, and `en-AU-NatashaNeural`.
- **Editable Storyboard Editor**: Review and edit the video title, per-scene narration text, and visual prompts before rendering, with live image and audio previews as assets complete.
- **Free Motion Alternatives & Visual Pipeline**:
  - **Ken Burns Motion (Free, Zero-Key Default)**: Every image scene (from Pollinations Images, Openverse CC photography, or Pillow fallback) is animated with smooth alternating FFmpeg `zoompan` camera zoom/pan motion instead of static slides.
  - **Free HD Stock Video (`PIXABAY_API_KEY` / `PEXELS_API_KEY`)**: Optional 100% free stock `.mp4` video clips per scene (no credit card required for Pixabay), automatically matched and normalized to each scene's narration length.
  - **AI Video Mode (Optional Paid Pollinations Key)**: Supports `gen.pollinations.ai/video` models (`prunaai/p-video`, `bytedance/seedance-1-pro-fast`, `lightricks/ltx-2.5-fast`, `alibaba/wan-3.0`, `google/veo-3.1-fast`) with automatic fallback to stock video and Ken Burns motion.
- **Low-Memory 24 FPS MP4 Compilation**: Uses single-threaded FFmpeg per-scene normalization (looping/trimming video clips or encoding image fallbacks to exact `edge-tts` narration durations at `1280×720`, `24` FPS, `libx264`/`aac`) and `concat` stream copy (`-c copy`, `-movflags +faststart`) to stay within Render's 512 MB RAM limit.
- **Live 3-Stage Pipeline Stepper**: Tracks progress across `Generating Script` -> `Generating Visuals & Voiceover` -> `Rendering MP4`, plus an embedded HTML5 `<video>` player and one-click MP4 download.
- **Sample Showcase Gallery**: Includes 3 pre-generated 15–30s showcase MP4s ready for instant playback and download.

---

## Architecture

```text
React + Tailwind Studio (localhost:5173)
  ├── POST /api/storyboard ──▶ Gemini 2.5 Flash (Structured 3–5 Scene JSON)
  ├── POST /api/render     ──▶ Background Render Worker
  │     ├── edge-tts       ──▶ Per-scene .mp3 voiceovers
  │     ├── Pollinations   ──▶ 1280×720 scene .jpg visuals (Openverse / Pillow fallbacks)
  │     └── MoviePy/FFmpeg ──▶ 24 FPS H.264/AAC output.mp4
  ├── GET  /api/jobs/{id}  ──▶ Live progress polling + scene asset previews
  └── GET  /api/samples    ──▶ Curated 3-video Sample Gallery
```

---

## Project Structure

```text
ai_vid_gen/
├── .gitignore
├── README.md
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py                  # Env loading, video defaults, voice presets, FFmpeg discovery
│   │   ├── schemas.py                 # Pydantic request/response & job status models
│   │   ├── main.py                    # FastAPI app, REST endpoints, background render pipeline
│   │   └── services/
│   │       ├── __init__.py
│   │       ├── storyboard.py          # Gemini 2.5 Flash structured storyboard generator
│   │       ├── assets.py              # edge-tts audio + Pollinations/Openverse/Pillow visuals
│   │       └── compiler.py            # MoviePy 2.x + FFmpeg 24 FPS MP4 compiler
│   ├── samples/
│   │   ├── samples.json               # Metadata manifest for the Sample Gallery
│   │   ├── sample_1_bioluminescence.mp4
│   │   ├── sample_2_roman_concrete.mp4
│   │   └── sample_3_jwst_mirrors.mp4
│   ├── tests/
│   │   └── test_pipeline.py           # API, mocked Gemini, edge-tts, and MP4 compilation tests
│   ├── generate_samples.py            # Script to regenerate the 3 sample showcase MP4s
│   ├── .env.example
│   └── requirements.txt
└── frontend/
    ├── src/
    │   ├── api/client.js              # Fetch wrappers for /api/* endpoints
    │   ├── components/
    │   │   ├── PipelineStepper.jsx    # 3-stage pipeline progress UI
    │   │   ├── StoryboardEditor.jsx   # Editable scene cards + asset previews
    │   │   ├── VideoPreview.jsx       # HTML5 video player + Download MP4
    │   │   └── SampleGallery.jsx      # 3-card showcase gallery
    │   ├── App.jsx                    # Studio workspace & polling state
    │   ├── index.css
    │   └── main.jsx
    ├── index.html
    ├── package.json
    ├── postcss.config.js
    ├── tailwind.config.js
    └── vite.config.js                 # Proxies /api requests to http://127.0.0.1:8000
```

---

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Reports `GEMINI_API_KEY`, `POLLINATIONS_API_KEY`, FFmpeg availability, and video specs |
| `GET` | `/api/voices` | Lists supported `edge-tts` narrator voice presets |
| `GET` | `/api/video-models` | Lists supported Pollinations AI video generation models |
| `POST` | `/api/storyboard` | Generates an editable 3–5 scene storyboard via Gemini |
| `POST` | `/api/render` | Queues a background render job and returns `job_id` |
| `GET` | `/api/jobs/{job_id}` | Polls render stage, progress percentage, warnings, and asset/video URLs |
| `GET` | `/api/jobs/{job_id}/assets/{filename}` | Serves generated per-scene `.jpg` and `.mp3` previews |
| `GET` | `/api/jobs/{job_id}/video` | Streams the compiled MP4 (`?download=1` triggers attachment download) |
| `GET` | `/api/samples` | Returns metadata for the 3 curated showcase videos |
| `GET` | `/api/samples/{filename}` | Streams or downloads a curated sample MP4 |

---

## Sample Showcase Videos

Pre-built showcase videos stored in `backend/samples/` and indexed in `backend/samples/samples.json`:

1. **Secrets of the Deep Sea Abyss** (`sample_1_bioluminescence.mp4`) — 4 scenes, `en-US-AriaNeural`, `26.91s`
2. **The Secret Behind Ancient Roman Concrete** (`sample_2_roman_concrete.mp4`) — 4 scenes, `en-GB-RyanNeural`, `27.05s`
3. **Origami Mirrors Unlocking the Cosmic Dawn** (`sample_3_jwst_mirrors.mp4`) — 4 scenes, `en-US-GuyNeural`, `24.76s`

---

## Setup & Local Run

### 1. Prerequisites
- **Python 3.10+**
- **Node.js 18+**
- **FFmpeg** on system `PATH` (Windows: `winget install Gyan.FFmpeg`). The backend also checks the WinGet install directory and falls back to `imageio-ffmpeg`.

### 2. Backend Setup
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `backend/.env.example` to `backend/.env` and add your Google AI Studio API key:
```env
GEMINI_API_KEY=your_google_ai_studio_api_key_here
# Optional: higher Pollinations image rate limits via gen.pollinations.ai
POLLINATIONS_API_KEY=
```

Start the FastAPI server:
```powershell
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup
In a second terminal:
```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Vite proxies `/api` requests automatically to `http://127.0.0.1:8000`.

---

## Testing & Verification

### Run Backend Automated Tests
```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -v
```
Includes tests in `backend/tests/test_pipeline.py` covering `/api/health`, `/api/voices`, `/api/samples`, missing/mocked Gemini storyboard generation, `edge-tts` synthesis, and MoviePy MP4 compilation.

### Build Frontend Production Bundle
```powershell
cd frontend
npm run build
```

### Regenerate Sample Gallery Videos (Optional)
```powershell
cd backend
.\venv\Scripts\python.exe generate_samples.py
```
