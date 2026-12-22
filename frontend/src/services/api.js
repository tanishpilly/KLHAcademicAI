const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

async function handleResponse(res) {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (data?.detail) detail = data.detail
    } catch {
      // keep default detail
    }
    throw new Error(detail)
  }
  return res.json()
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE}/api/health`)
  return handleResponse(res)
}

export async function fetchDocumentInfo() {
  const res = await fetch(`${API_BASE}/api/document/info`)
  return handleResponse(res)
}

export async function fetchRuleSections() {
  const res = await fetch(`${API_BASE}/api/rules/sections`)
  return handleResponse(res)
}

export async function fetchPagePreview(pdfPage) {
  const res = await fetch(`${API_BASE}/api/document/page/${pdfPage}`)
  return handleResponse(res)
}

export async function sendChatQuestion(question, conversationHistory = [], topK = 6) {
  const res = await fetch(`${API_BASE}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      question,
      conversation_history: conversationHistory,
      top_k: topK,
    }),
  })
  return handleResponse(res)
}

export async function triggerReindex(force = true) {
  const res = await fetch(`${API_BASE}/api/ingest`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ force }),
  })
  return handleResponse(res)
}

export function getPdfUrl(pdfPage = 1) {
  return `${API_BASE}/api/document/pdf#page=${pdfPage}`
}
