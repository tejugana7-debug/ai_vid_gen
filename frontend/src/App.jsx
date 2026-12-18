import { useEffect, useRef, useState } from 'react'
import { AlertCircle, CheckCircle2, Clapperboard, Sparkles, Wand2 } from 'lucide-react'
import {
  fetchHealth,
  fetchJobStatus,
  fetchSamples,
  fetchVoices,
  generateStoryboard,
  startRenderJob,
} from './api/client'
import PipelineStepper from './components/PipelineStepper'
import StoryboardEditor from './components/StoryboardEditor'
import VideoPreview from './components/VideoPreview'
import SampleGallery from './components/SampleGallery'

const TOPIC_SUGGESTIONS = [
  'How bioluminescent deep-sea creatures create living light',
  'The surprising engineering behind James Webb Space Telescope mirrors',
  'Why ancient Roman concrete still survives 2,000 years of ocean waves',
]

const STYLE_OPTIONS = [
  'Cinematic Documentary',
  'Vibrant 3D Animation',
  'Minimalist Editorial',
  'Sci-Fi Concept Art',
  'Warm Watercolor Illustration',
]

export default function App() {
  const [health, setHealth] = useState(null)
  const [voices, setVoices] = useState([])
  const [samples, setSamples] = useState([])

  const [topic, setTopic] = useState('')
  const [sceneCount, setSceneCount] = useState(4)
  const [voice, setVoice] = useState('en-US-AriaNeural')
  const [style, setStyle] = useState(STYLE_OPTIONS[0])
  const [generationMode, setGenerationMode] = useState('ai_video')
  const [audioMode, setAudioMode] = useState('voiceover')

  const [isGeneratingScript, setIsGeneratingScript] = useState(false)
  const [storyboardTitle, setStoryboardTitle] = useState('')
  const [scenes, setScenes] = useState([])
  const [job, setJob] = useState(null)
  const [errorMsg, setErrorMsg] = useState('')

  const pollTimerRef = useRef(null)

  useEffect(() => {
    fetchHealth()
      .then((res) => {
        setHealth(res)
        if (res?.hf_video_configured) {
          setGenerationMode('ai_video')
        } else if (res?.stock_video_configured) {
          setGenerationMode('stock')
        } else {
          setGenerationMode('image')
        }
      })
      .catch(() => {})
    fetchVoices()
      .then((res) => {
        setVoices(res.voices || [])
        if (res.voices?.length) setVoice(res.voices[0].id)
      })
      .catch(() => {})
    fetchSamples().then(setSamples).catch(() => {})

    return () => {
      if (pollTimerRef.current) clearInterval(pollTimerRef.current)
    }
  }, [])

  const isRendering =
    job && (job.stage === 'queued' || job.stage === 'generating_assets' || job.stage === 'rendering_video')

  async function handleGenerateStoryboard(e) {
    e.preventDefault()
    if (topic.trim().length < 3) {
      setErrorMsg('Please enter a topic or prompt (at least 3 characters).')
      return
    }

    if (pollTimerRef.current) clearInterval(pollTimerRef.current)
    setErrorMsg('')
    setJob(null)
    setIsGeneratingScript(true)

    try {
      const data = await generateStoryboard({
        topic: topic.trim(),
        scene_count: sceneCount,
        voice,
        style,
      })
      setStoryboardTitle(data.title)
      setScenes(data.scenes)
    } catch (err) {
      setErrorMsg(err.message || 'Failed to generate storyboard.')
    } finally {
      setIsGeneratingScript(false)
    }
  }

  function handleSceneChange(sceneNumber, field, value) {
    setScenes((prev) =>
      prev.map((scene) =>
        scene.scene_number === sceneNumber ? { ...scene, [field]: value } : scene,
      ),
    )
  }

  async function handleRenderVideo() {
    if (!scenes.length) return
    setErrorMsg('')
    if (pollTimerRef.current) clearInterval(pollTimerRef.current)

    try {
      const created = await startRenderJob({
        title: storyboardTitle.trim() || 'AI Short Video',
        topic: topic.trim(),
        voice,
        generation_mode: generationMode,
        audio_mode: audioMode,
        chain_scenes: true,
        scenes,
      })
      setJob(created)

      pollTimerRef.current = setInterval(async () => {
        try {
          const latest = await fetchJobStatus(created.job_id)
          setJob(latest)
          if (latest.stage === 'completed' || latest.stage === 'failed') {
            clearInterval(pollTimerRef.current)
            pollTimerRef.current = null
          }
        } catch (err) {
          clearInterval(pollTimerRef.current)
          pollTimerRef.current = null
          setErrorMsg(err.message || 'Lost connection while polling render job.')
        }
      }, 1200)
    } catch (err) {
      setErrorMsg(err.message || 'Failed to start render job.')
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-b from-slate-950 via-slate-950 to-slate-900">
      <div className="mx-auto max-w-6xl space-y-8 px-4 py-8 sm:px-6 lg:px-8">
        {/* Header */}
        <header className="flex flex-col justify-between gap-4 border-b border-slate-800/80 pb-6 sm:flex-row sm:items-center">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-xs font-semibold text-indigo-300">
              <Clapperboard className="h-3.5 w-3.5" />
              AI Short-Video Studio
            </div>
            <h1 className="mt-2 text-2xl font-bold tracking-tight text-white sm:text-3xl">
              Text-to-Video Short Generator
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              Turn any topic into an editable storyboard, neural voiceover, AI visuals, and a 24 FPS 16:9 MP4.
            </p>
          </div>

          {health && (
            <div className="flex flex-wrap gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                  health.gemini_configured
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-amber-500/15 text-amber-300'
                }`}
              >
                {health.gemini_configured ? (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                ) : (
                  <AlertCircle className="h-3.5 w-3.5" />
                )}
                Gemini API: {health.gemini_configured ? 'Ready' : 'Key Missing'}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                  health.hf_video_configured
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-indigo-500/15 text-indigo-300'
                }`}
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {health.hf_video_configured
                  ? 'HF AI Video: Ready'
                  : health.stock_video_configured
                    ? 'Stock Video: Ready'
                    : 'AI Visuals + Motion'}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                  health.ffmpeg_available
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-rose-500/15 text-rose-300'
                }`}
              >
                {health.ffmpeg_available ? (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                ) : (
                  <AlertCircle className="h-3.5 w-3.5" />
                )}
                FFmpeg: {health.ffmpeg_available ? 'Ready' : 'Missing'}
              </span>
            </div>
          )}
        </header>

        {/* Prompt & Controls Form */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6 shadow-xl">
          <form onSubmit={handleGenerateStoryboard} className="space-y-5">
            <div>
              <label
                htmlFor="topic-input"
                className="mb-2 block text-sm font-semibold text-slate-200"
              >
                Topic or Creative Prompt
              </label>
              <textarea
                id="topic-input"
                rows={3}
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                disabled={isGeneratingScript || isRendering}
                placeholder="e.g., How tardigrades survive outer space without water or air..."
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-4 py-3 text-sm text-white placeholder-slate-500 outline-none transition focus:border-indigo-500 disabled:opacity-60"
              />
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <span className="text-xs text-slate-500">Try:</span>
                {TOPIC_SUGGESTIONS.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    disabled={isGeneratingScript || isRendering}
                    onClick={() => setTopic(suggestion)}
                    className="rounded-full border border-slate-800 bg-slate-950 px-3 py-1 text-xs text-slate-300 transition hover:border-indigo-500/50 hover:text-indigo-200 disabled:opacity-50"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Scene Count (3–5)
                </label>
                <div className="grid grid-cols-3 gap-2">
                  {[3, 4, 5].map((count) => (
                    <button
                      key={count}
                      type="button"
                      disabled={isGeneratingScript || isRendering}
                      onClick={() => setSceneCount(count)}
                      className={`rounded-xl border py-2.5 text-sm font-semibold transition ${
                        sceneCount === count
                          ? 'border-indigo-500 bg-indigo-500/20 text-indigo-200'
                          : 'border-slate-800 bg-slate-950 text-slate-400 hover:border-slate-700'
                      }`}
                    >
                      {count} Scenes
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label
                  htmlFor="voice-select"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400"
                >
                  Narrator Voice
                </label>
                <select
                  id="voice-select"
                  value={voice}
                  onChange={(e) => setVoice(e.target.value)}
                  disabled={isGeneratingScript || isRendering}
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-white outline-none transition focus:border-indigo-500"
                >
                  {voices.length ? (
                    voices.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.label}
                      </option>
                    ))
                  ) : (
                    <option value="en-US-AriaNeural">Aria (US Female)</option>
                  )}
                </select>
              </div>

              <div>
                <label
                  htmlFor="style-select"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400"
                >
                  Visual Style
                </label>
                <select
                  id="style-select"
                  value={style}
                  onChange={(e) => setStyle(e.target.value)}
                  disabled={isGeneratingScript || isRendering}
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-white outline-none transition focus:border-indigo-500"
                >
                  {STYLE_OPTIONS.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-4 lg:grid-cols-2">
              <div>
                <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Visual Generation Mode (Free APIs)
                </label>
                <div className="grid grid-cols-3 gap-2">
                  {[
                    { id: 'ai_video', label: 'AI Video (HF I2V)' },
                    { id: 'stock', label: 'Stock Video' },
                    { id: 'image', label: 'AI Motion' },
                  ].map((mode) => (
                    <button
                      key={mode.id}
                      type="button"
                      disabled={isGeneratingScript || isRendering}
                      onClick={() => setGenerationMode(mode.id)}
                      className={`rounded-xl border px-2 py-2.5 text-xs font-semibold transition sm:text-sm ${
                        generationMode === mode.id
                          ? 'border-indigo-500 bg-indigo-500/20 text-indigo-200'
                          : 'border-slate-800 bg-slate-950 text-slate-400 hover:border-slate-700'
                      }`}
                    >
                      {mode.label}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Audio Mode
                </label>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { id: 'native', label: 'Native AI Sound (No Narrator)' },
                    { id: 'voiceover', label: 'AI Voiceover + Captions' },
                  ].map((mode) => (
                    <button
                      key={mode.id}
                      type="button"
                      disabled={isGeneratingScript || isRendering}
                      onClick={() => setAudioMode(mode.id)}
                      className={`rounded-xl border px-2 py-2.5 text-xs font-semibold transition sm:text-sm ${
                        audioMode === mode.id
                          ? 'border-indigo-500 bg-indigo-500/20 text-indigo-200'
                          : 'border-slate-800 bg-slate-950 text-slate-400 hover:border-slate-700'
                      }`}
                    >
                      {mode.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {errorMsg && (
              <div className="flex items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{errorMsg}</span>
              </div>
            )}

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={isGeneratingScript || isRendering}
                className="inline-flex items-center gap-2 rounded-xl bg-indigo-500 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-500/25 transition hover:bg-indigo-400 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {isGeneratingScript ? (
                  <>
                    <Sparkles className="h-4 w-4 animate-spin" />
                    Generating Storyboard...
                  </>
                ) : (
                  <>
                    <Wand2 className="h-4 w-4" />
                    Generate Storyboard
                  </>
                )}
              </button>
            </div>
          </form>
        </section>

        {/* Pipeline Progress */}
        <PipelineStepper
          isGeneratingScript={isGeneratingScript}
          job={job}
          hasStoryboard={scenes.length > 0}
          onRender={handleRenderVideo}
        />

        {/* Final Compiled MP4 Preview */}
        <VideoPreview job={job} />

        {/* Editable Storyboard */}
        <StoryboardEditor
          title={storyboardTitle}
          onTitleChange={setStoryboardTitle}
          scenes={scenes}
          onSceneChange={handleSceneChange}
          sceneAssets={job?.scene_assets}
          onRender={handleRenderVideo}
          isRendering={Boolean(isRendering)}
          generationMode={generationMode}
        />

        {/* Sample Showcase Gallery */}
        <SampleGallery samples={samples} />
      </div>
    </div>
  )
}
