const BASE = import.meta.env.VITE_API_URL || ''
const API_KEY = import.meta.env.VITE_API_KEY || ''

const wsBase = BASE
  ? BASE.replace(/^http/, 'ws')
  : (typeof window !== 'undefined' ? window.location.origin.replace(/^http/, 'ws') : 'ws://localhost:8000')

// Browsers cannot set headers on WebSocket/<img> requests, so the key travels
// as a query parameter there; REST calls use the X-API-Key header.
const authHeaders = API_KEY ? { 'X-API-Key': API_KEY } : {}

function withKey(url) {
  if (!API_KEY) return url
  const sep = url.includes('?') ? '&' : '?'
  return `${url}${sep}api_key=${encodeURIComponent(API_KEY)}`
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}), ...authHeaders }
  const res = await fetch(`${BASE}${path}`, { ...options, headers })
  if (!res.ok) throw new Error(`API ${res.status}: ${path}`)
  return res.json()
}

// Exposed so components can append the API key to <img>/WebSocket URLs
export const withApiKey = withKey

export const api = {
  getStats:  () => request('/api/stats'),
  getEvents: (params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/events?${q}`)
  },
  getNodes:  () => request('/api/nodes'),
  getRoi:    () => request('/api/config/roi'),
  updateRoi: (body) => request('/api/config/roi', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }),
  // <img> tags cannot send auth headers → key goes in the query string
  getPreviewUrl: (nodeId = 'edge-node-01', ts = Date.now()) =>
    withKey(`${BASE}/api/nodes/${encodeURIComponent(nodeId)}/preview?t=${ts}`),
}

export const WS_URL = withKey(`${wsBase}/ws/dashboard`)