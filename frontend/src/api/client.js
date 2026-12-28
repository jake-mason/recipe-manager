const BASE = '/api'

async function request(path, options = {}) {
  const resp = await fetch(`${BASE}${path}`, {
    headers: options.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!resp.ok) {
    let detail = resp.statusText
    try {
      const body = await resp.json()
      detail = body.detail ?? detail
    } catch {
      // response wasn't JSON — keep statusText
    }
    const error = new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
    error.status = resp.status
    error.detail = detail
    throw error
  }
  if (resp.status === 204) return null
  return resp.json()
}

// Recipes
export const listRecipes = (q = '') =>
  request(`/recipes${q ? `?q=${encodeURIComponent(q)}` : ''}`)

export const getRecipe = (slug) => request(`/recipes/${encodeURIComponent(slug)}`)

export const scaleRecipe = (slug, { servings, factor } = {}) => {
  const params = new URLSearchParams()
  if (servings != null) params.set('servings', servings)
  if (factor != null) params.set('factor', factor)
  const qs = params.toString()
  return request(`/recipes/${encodeURIComponent(slug)}/scale${qs ? `?${qs}` : ''}`)
}

export const reindexRecipes = () => request('/recipes/reindex', { method: 'POST' })

export const updateRecipe = (slug, payload) =>
  request(`/recipes/${encodeURIComponent(slug)}`, { method: 'PUT', body: JSON.stringify(payload) })

// Groceries
export const getGroceriesList = () => request('/groceries/list')

export const pushToGroceries = (payload) =>
  request('/groceries/push', { method: 'POST', body: JSON.stringify(payload) })

// Reminder ids can contain "://" (e.g. "x-apple-reminder://<uuid>"), which
// isn't safe to embed as a URL path segment, so it travels in the body instead.
export const completeReminder = (id, completed) =>
  request('/groceries/complete', { method: 'POST', body: JSON.stringify({ id, completed }) })

export const deleteReminder = (id) =>
  request('/groceries/remove', { method: 'POST', body: JSON.stringify({ id }) })

export const addAdHocItem = (name, note = '') =>
  request('/groceries/adhoc', { method: 'POST', body: JSON.stringify({ name, note }) })

// Chat scratchpad
export const createChatSession = (seedSlug) =>
  request('/chat/sessions', {
    method: 'POST',
    body: JSON.stringify(seedSlug ? { seed_slug: seedSlug } : {}),
  })

export const getChatSession = (id) => request(`/chat/sessions/${id}`)

export const discardChatSession = (id) => request(`/chat/sessions/${id}`, { method: 'DELETE' })

export const publishChatSession = (id, { slug, overwrite } = {}) =>
  request(`/chat/sessions/${id}/publish`, {
    method: 'POST',
    body: JSON.stringify({ slug, overwrite: !!overwrite }),
  })

// Streams Claude's reply for one chat turn. Calls onEvent({type, ...}) for each
// SSE event ('text' deltas, a final 'draft', 'done', or 'error').
export async function sendChatMessage(id, message, onEvent) {
  const resp = await fetch(`${BASE}/chat/sessions/${id}/message`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })
  if (!resp.ok || !resp.body) {
    let detail = resp.statusText
    try {
      detail = (await resp.json()).detail ?? detail
    } catch {
      // ignore
    }
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    let sepIndex
    while ((sepIndex = buffer.indexOf('\n\n')) !== -1) {
      const rawEvent = buffer.slice(0, sepIndex)
      buffer = buffer.slice(sepIndex + 2)
      const line = rawEvent.split('\n').find((l) => l.startsWith('data: '))
      if (!line) continue
      try {
        onEvent(JSON.parse(line.slice('data: '.length)))
      } catch {
        // ignore malformed chunk
      }
    }
  }
}

// Uploads
export const uploadRecipe = ({ file, url, name, instructions }) => {
  const form = new FormData()
  if (file) form.append('file', file)
  if (url) form.append('url', url)
  if (name) form.append('name', name)
  if (instructions) form.append('instructions', instructions)
  return request('/recipes/upload', { method: 'POST', body: form })
}

export const getUploadStatus = (jobId) => request(`/recipes/upload/${jobId}`)
