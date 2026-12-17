const API_BASE = '/api'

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
