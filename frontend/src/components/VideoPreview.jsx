import { Download, Film } from 'lucide-react'
import { resolveApiUrl } from '../api/client'

export default function VideoPreview({ job }) {
  if (!job || job.stage !== 'completed' || !job.video_url) return null

  return (
    <section className="rounded-2xl border border-emerald-500/30 bg-slate-900/80 p-6 shadow-xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-emerald-400">
            <Film className="h-4 w-4" />
            Final Compiled Short
          </span>
          <h2 className="mt-1 text-xl font-bold text-white">{job.title}</h2>
        </div>

        <div className="flex items-center gap-3">
          <span className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-300">
            1280×720 • 24 FPS • {job.duration_seconds?.toFixed(1)}s
          </span>
          <a
            href={resolveApiUrl(job.download_url)}
            download
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/25 transition hover:bg-indigo-400"
          >
            <Download className="h-4 w-4" />
            Download MP4
          </a>
        </div>
      </div>

      <div className="overflow-hidden rounded-2xl border border-slate-800 bg-black">
        <video
          key={job.video_url}
          src={resolveApiUrl(job.video_url)}
          controls
          playsInline
          className="aspect-video w-full"
        />
      </div>
    </section>
  )
}
