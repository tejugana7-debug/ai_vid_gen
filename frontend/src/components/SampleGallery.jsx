import { Download, PlaySquare } from 'lucide-react'
import { resolveApiUrl } from '../api/client'

export default function SampleGallery({ samples }) {
  return (
    <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6 shadow-xl">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-indigo-400">
            <PlaySquare className="h-4 w-4" />
            Original Showcase
          </div>
          <h2 className="mt-1 text-xl font-bold text-white">Sample Gallery</h2>
          <p className="text-sm text-slate-400">
            Three original 15–30 second short videos generated end-to-end with this studio.
          </p>
        </div>
      </div>

      {samples.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-700 bg-slate-950/60 p-8 text-center text-sm text-slate-400">
          Sample showcase videos will appear here once generated in{' '}
          <code className="text-indigo-300">backend/samples/</code>.
        </div>
      ) : (
        <div className="grid gap-5 md:grid-cols-3">
          {samples.map((sample) => (
            <article
              key={sample.id}
              className="flex flex-col justify-between overflow-hidden rounded-2xl border border-slate-800 bg-slate-950/80"
            >
              <div>
                <video
                  src={resolveApiUrl(sample.video_url)}
                  controls
                  preload="metadata"
                  playsInline
                  className="aspect-video w-full bg-black"
                />
                <div className="p-4">
                  <div className="mb-2 flex items-center justify-between gap-2 text-xs">
                    <span className="rounded-full bg-indigo-500/15 px-2.5 py-0.5 font-medium text-indigo-300">
                      {sample.scene_count} scenes • {sample.duration_seconds.toFixed(1)}s
                    </span>
                    <span className="text-slate-500">{sample.voice}</span>
                  </div>
                  <h3 className="text-base font-semibold text-white">{sample.title}</h3>
                  <p className="mt-1 text-xs text-slate-400">{sample.description}</p>
                </div>
              </div>

              <div className="border-t border-slate-800/80 px-4 py-3">
                <a
                  href={resolveApiUrl(sample.download_url)}
                  download
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-semibold text-slate-200 transition hover:border-indigo-500 hover:text-white"
                >
                  <Download className="h-3.5 w-3.5" />
                  Download Sample MP4
                </a>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  )
}
