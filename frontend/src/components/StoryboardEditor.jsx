import { Clock, Film, ImageIcon, Sparkles, Volume2 } from 'lucide-react'
import { resolveApiUrl } from '../api/client'

export default function StoryboardEditor({
  title,
  onTitleChange,
  scenes,
  onSceneChange,
  sceneAssets,
  onRender,
  isRendering,
  generationMode,
}) {
  if (!scenes?.length) return null

  const assetMap = new Map((sceneAssets || []).map((item) => [item.scene_number, item]))

  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6 shadow-xl">
      <div className="mb-5 flex flex-col gap-4 border-b border-slate-800 pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div className="flex-1">
          <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400">
            Video Title (Editable)
          </label>
          <input
            type="text"
            value={title}
            onChange={(e) => onTitleChange(e.target.value)}
            disabled={isRendering}
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-4 py-2.5 text-base font-semibold text-white outline-none transition focus:border-indigo-500 disabled:opacity-60"
          />
        </div>
        <button
          type="button"
          onClick={onRender}
          disabled={isRendering}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-500 px-5 py-3 text-sm font-semibold text-slate-950 shadow-lg shadow-emerald-500/20 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <Film className="h-4 w-4" />
          {isRendering ? 'Rendering MP4...' : 'Generate Assets & Render MP4'}
        </button>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        {scenes.map((scene) => {
          const asset = assetMap.get(scene.scene_number)
          const wordCount = scene.narration.trim()
            ? scene.narration.trim().split(/\s+/).length
            : 0

          return (
            <article
              key={scene.scene_number}
              className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-950/70 p-4"
            >
              <div>
                <div className="mb-3 flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-500/15 px-3 py-1 text-xs font-semibold text-indigo-300">
                    <Sparkles className="h-3.5 w-3.5" />
                    Scene {scene.scene_number}
                  </span>
                  <div className="flex items-center gap-2 text-xs text-slate-400">
                    <span>{wordCount} words</span>
                    {asset?.duration_seconds != null && (
                      <span className="inline-flex items-center gap-1 rounded-md bg-slate-800 px-2 py-0.5 text-emerald-300">
                        <Clock className="h-3 w-3" />
                        {asset.duration_seconds.toFixed(1)}s
                      </span>
                    )}
                  </div>
                </div>

                {/* Visual Preview */}
                <div className="mb-4 overflow-hidden rounded-xl border border-slate-800 bg-slate-900">
                  {asset?.video_url ? (
                    <video
                      key={asset.video_url}
                      src={resolveApiUrl(asset.video_url)}
                      controls
                      muted
                      loop
                      autoPlay
                      playsInline
                      className="aspect-video w-full bg-black object-cover"
                    />
                  ) : asset?.image_url ? (
                    <img
                      src={resolveApiUrl(asset.image_url)}
                      alt={`Scene ${scene.scene_number} preview`}
                      className="aspect-video w-full object-cover"
                    />
                  ) : (
                    <div className="flex aspect-video w-full flex-col items-center justify-center gap-2 text-slate-500">
                      <ImageIcon className="h-7 w-7 opacity-60" />
                      <span className="text-xs">
                        16:9 visual or AI video clip will appear here during rendering
                      </span>
                    </div>
                  )}
                </div>

                {/* Narration Editor */}
                <label className="mb-1 block text-xs font-medium text-slate-400">
                  Narration Text
                </label>
                <textarea
                  rows={3}
                  value={scene.narration}
                  disabled={isRendering}
                  onChange={(e) =>
                    onSceneChange(scene.scene_number, 'narration', e.target.value)
                  }
                  className="mb-3 w-full rounded-xl border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-slate-100 outline-none transition focus:border-indigo-500 disabled:opacity-60"
                />

                {/* Visual Prompt Editor */}
                <label className="mb-1 block text-xs font-medium text-slate-400">
                  Visual Prompt
                </label>
                <textarea
                  rows={2}
                  value={scene.visual_prompt}
                  disabled={isRendering}
                  onChange={(e) =>
                    onSceneChange(scene.scene_number, 'visual_prompt', e.target.value)
                  }
                  className="w-full rounded-xl border border-slate-800 bg-slate-900 px-3 py-2 text-xs text-slate-300 outline-none transition focus:border-indigo-500 disabled:opacity-60"
                />

                {generationMode === 'stock' && (
                  <div className="mt-2.5">
                    <label className="mb-1 block text-xs font-medium text-slate-400">
                      Stock Search Keywords (2–3 words)
                    </label>
                    <input
                      type="text"
                      value={scene.stock_query || ''}
                      disabled={isRendering}
                      placeholder="e.g., rainy night city"
                      onChange={(e) =>
                        onSceneChange(scene.scene_number, 'stock_query', e.target.value)
                      }
                      className="w-full rounded-xl border border-slate-800 bg-slate-900 px-3 py-1.5 text-xs text-indigo-200 outline-none transition focus:border-indigo-500 disabled:opacity-60"
                    />
                  </div>
                )}
              </div>

              {asset?.audio_url && (
                <div className="mt-3 flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/80 px-3 py-2">
                  <Volume2 className="h-4 w-4 shrink-0 text-indigo-400" />
                  <audio controls src={resolveApiUrl(asset.audio_url)} className="h-8 w-full" />
                </div>
              )}
            </article>
          )
        })}
      </div>
    </section>
  )
}
