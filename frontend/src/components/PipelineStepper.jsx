import { CheckCircle2, FileText, Film, ImageIcon, Loader2, AlertTriangle } from 'lucide-react'

const STEPS = [
  { key: 'script', label: 'Generating Script', icon: FileText },
  { key: 'assets', label: 'Generating Visuals & Voiceover', icon: ImageIcon },
  { key: 'render', label: 'Rendering MP4', icon: Film },
]

function resolveStepStates({ isGeneratingScript, job }) {
  if (isGeneratingScript) {
    return { script: 'active', assets: 'pending', render: 'pending' }
  }
  if (!job) {
    return { script: 'done', assets: 'pending', render: 'pending' }
  }
  if (job.stage === 'queued' || job.stage === 'generating_assets') {
    return { script: 'done', assets: 'active', render: 'pending' }
  }
  if (job.stage === 'rendering_video') {
    return { script: 'done', assets: 'done', render: 'active' }
  }
  if (job.stage === 'completed') {
    return { script: 'done', assets: 'done', render: 'done' }
  }
  if (job.stage === 'failed') {
    return { script: 'done', assets: 'error', render: 'error' }
  }
  return { script: 'pending', assets: 'pending', render: 'pending' }
}

export default function PipelineStepper({
  isGeneratingScript,
  job,
  hasStoryboard,
  onRender,
}) {
  if (!isGeneratingScript && !hasStoryboard && !job) {
    return null
  }

  const states = resolveStepStates({ isGeneratingScript, job })
  const waitingForRender = !isGeneratingScript && hasStoryboard && !job
  const progressPct = isGeneratingScript ? 15 : job?.progress_pct ?? 33
  const statusMessage = isGeneratingScript
    ? 'Gemini 2.5 Flash is crafting your structured multi-scene storyboard...'
    : job?.message ||
      'Step 1 complete! Review or edit your scenes below, then click "Generate Assets & Render MP4" to continue.'

  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
          Production Pipeline
        </h2>
        <span className="rounded-full bg-slate-800 px-3 py-1 text-xs font-medium text-indigo-300">
          {waitingForRender ? 'Awaiting Review (Step 1/3 Done)' : `${progressPct}% Complete`}
        </span>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        {STEPS.map((step, index) => {
          const state = states[step.key]
          const Icon = step.icon

          let cardClass = 'border-slate-800 bg-slate-950/60 text-slate-400'
          if (state === 'active') {
            cardClass = 'border-indigo-500/60 bg-indigo-950/40 text-indigo-100'
          } else if (state === 'done') {
            cardClass = 'border-emerald-500/40 bg-emerald-950/30 text-emerald-100'
          } else if (state === 'error') {
            cardClass = 'border-rose-500/50 bg-rose-950/30 text-rose-100'
          }

          return (
            <div
              key={step.key}
              className={`flex items-center gap-3 rounded-xl border px-4 py-3 transition ${cardClass}`}
            >
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-900/90">
                {state === 'active' ? (
                  <Loader2 className="h-5 w-5 animate-spin text-indigo-400" />
                ) : state === 'done' ? (
                  <CheckCircle2 className="h-5 w-5 text-emerald-400" />
                ) : state === 'error' ? (
                  <AlertTriangle className="h-5 w-5 text-rose-400" />
                ) : (
                  <Icon className="h-5 w-5 text-slate-500" />
                )}
              </div>
              <div className="min-w-0">
                <p className="text-xs font-medium text-slate-400">Step {index + 1}</p>
                <p className="truncate text-sm font-semibold">{step.label}</p>
              </div>
            </div>
          )
        })}
      </div>

      <div className="mt-4">
        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
          <div
            className={`h-full transition-all duration-500 ${
              job?.stage === 'failed'
                ? 'bg-rose-500'
                : job?.stage === 'completed'
                  ? 'bg-emerald-500'
                  : 'bg-indigo-500'
            }`}
            style={{ width: `${progressPct}%` }}
          />
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-slate-300">{statusMessage}</p>
          {waitingForRender && onRender && (
            <button
              type="button"
              onClick={onRender}
              className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 shadow-lg shadow-emerald-500/20 transition hover:bg-emerald-400"
            >
              <Film className="h-3.5 w-3.5" />
              Generate Assets & Render MP4
            </button>
          )}
        </div>
      </div>

      {job?.warnings?.length > 0 && (
        <div className="mt-3 rounded-xl border border-amber-500/30 bg-amber-950/30 p-3 text-xs text-amber-200">
          <p className="font-semibold">Render Notices:</p>
          <ul className="mt-1 list-disc space-y-1 pl-4">
            {job.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {job?.error && (
        <div className="mt-3 rounded-xl border border-rose-500/40 bg-rose-950/40 p-3 text-sm text-rose-200">
          {job.error}
        </div>
      )}
    </section>
  )
}
