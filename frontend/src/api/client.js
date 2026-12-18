const RAW_BASE = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '')
const ORIGIN_BASE = RAW_BASE.replace(/\/api$/i, '')
const API_BASE = ORIGIN_BASE ? `${ORIGIN_BASE}/api` : '/api'

export function resolveApiUrl(path) {
  if (!path) return ''
  if (/^https?:\/\//i.test(path)) return path
  return ORIGIN_BASE ? `${ORIGIN_BASE}${path.startsWith('/') ? '' : '/'}${path}` : path
}

async function handleResponse(res) {
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(data.detail || data.message || `Request failed (${res.status})`)
  }
  return data
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE}/health`)
  return handleResponse(res)
}

export async function fetchVoices() {
  const res = await fetch(`${API_BASE}/voices`)
  return handleResponse(res)
}

export async function fetchVideoModels() {
  const res = await fetch(`${API_BASE}/video-models`)
  return handleResponse(res)
}

export async function fetchSamples() {
  const res = await fetch(`${API_BASE}/samples`)
  return handleResponse(res)
}

export async function generateStoryboard(payload) {
  const res = await fetch(`${API_BASE}/storyboard`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return handleResponse(res)
}

export async function startRenderJob(payload) {
  const res = await fetch(`${API_BASE}/render`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  return handleResponse(res)
}

export async function fetchJobStatus(jobId) {
  const res = await fetch(`${API_BASE}/jobs/${encodeURIComponent(jobId)}`)
  return handleResponse(res)
}
