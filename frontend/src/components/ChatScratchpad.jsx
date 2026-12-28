import { useEffect, useRef, useState } from 'react'
import { createChatSession, getChatSession, sendChatMessage, publishChatSession, listRecipes } from '../api/client'

export default function ChatScratchpad({ onPublished }) {
  const [session, setSession] = useState(null)
  const [input, setInput] = useState('')
  const [streamingText, setStreamingText] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState(null)
  const [publishState, setPublishState] = useState(null)
  const [seedOptions, setSeedOptions] = useState([])
  const [seedSlug, setSeedSlug] = useState('')
  const scrollRef = useRef(null)

  useEffect(() => {
    listRecipes('').then(setSeedOptions).catch(() => {})
  }, [])

  async function startSession(seed) {
    setError(null)
    setPublishState(null)
    try {
      setSession(await createChatSession(seed || undefined))
    } catch (e) {
      setError(e.message)
    }
  }

  useEffect(() => {
    startSession()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight })
  }, [session?.messages, streamingText])

  async function send(e) {
    e.preventDefault()
    const message = input.trim()
    if (!message || !session || sending) return
    setInput('')
    setSending(true)
    setStreamingText('')
    setError(null)
    try {
      await sendChatMessage(session.session_id, message, (event) => {
        if (event.type === 'text') setStreamingText((t) => t + event.text)
        if (event.type === 'error') setError(event.message)
      })
      setSession(await getChatSession(session.session_id))
      setStreamingText('')
    } catch (e) {
      setError(e.message)
    } finally {
      setSending(false)
    }
  }

  async function publish(overwrite, slugOverride) {
    try {
      const result = await publishChatSession(session.session_id, { overwrite, slug: slugOverride })
      setPublishState({ status: 'done', slug: result.slug })
      onPublished?.()
    } catch (e) {
      if (e.status === 409 && e.detail) {
        setPublishState({ status: 'conflict', ...e.detail })
      } else {
        setError(e.message)
      }
    }
  }

  const draft = session?.draft
  const textMessages = (session?.messages ?? [])
    .map((m) => {
      const blocks = Array.isArray(m.content) ? m.content : []
      const text = blocks
        .filter((b) => b.type === 'text')
        .map((b) => b.text)
        .join('\n')
      return text ? { role: m.role, text } : null
    })
    .filter(Boolean)

  return (
    <main className="scratchpad-layout">
      <div className="panel chat-panel">
        <div className="scratchpad-header">
          <h2>Recipe scratchpad</h2>
          <div className="seed-picker">
            <select value={seedSlug} onChange={(e) => setSeedSlug(e.target.value)}>
              <option value="">Start blank</option>
              {seedOptions.map((r) => (
                <option key={r.slug} value={r.slug}>
                  Start from: {r.title || r.slug}
                </option>
              ))}
            </select>
            <button className="btn" type="button" onClick={() => startSession(seedSlug)}>
              New session
            </button>
          </div>
        </div>

        <div className="chat-messages" ref={scrollRef}>
          {textMessages.length === 0 && !streamingText && (
            <p className="muted">Tell me what you're in the mood for, or describe changes to make.</p>
          )}
          {textMessages.map((m, i) => (
            <div key={i} className={`chat-bubble ${m.role}`}>
              {m.text}
            </div>
          ))}
          {streamingText && <div className="chat-bubble assistant">{streamingText}</div>}
        </div>

        {error && <p className="error-text">{error}</p>}

        <form className="chat-input-row" onSubmit={send}>
          <input
            type="text"
            placeholder="Describe the recipe you want, or a change to make…"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={sending || !session}
          />
          <button className="btn primary" type="submit" disabled={sending || !session || !input.trim()}>
            {sending ? 'Thinking…' : 'Send'}
          </button>
        </form>
      </div>

      <div className="panel draft-panel">
        <h2>Draft</h2>
        {!draft || (!draft.title && draft.ingredients.length === 0) ? (
          <p className="muted">Nothing drafted yet — chat to build up a recipe.</p>
        ) : (
          <>
            <h3>{draft.title || draft.recipe_name_slug || 'Untitled'}</h3>
            <div className="recipe-meta-row">
              {draft.cuisine && <span>{draft.cuisine}</span>}
              {draft.servings && <span>Serves {draft.servings}</span>}
            </div>
            <ul className="ingredient-list">
              {draft.ingredients.map((ing, i) => (
                <li key={i}>
                  {ing.section && <strong>{ing.section}: </strong>}
                  {ing.name}
                  {ing.quantity ? ` — ${ing.quantity}` : ''}
                  {ing.optional ? ' (optional)' : ''}
                </li>
              ))}
            </ul>
            <pre className="steps-text">{draft.steps}</pre>

            {publishState?.status !== 'done' && (
              <button
                className="btn primary"
                onClick={() => publish(false)}
                disabled={draft.ingredients.length === 0}
              >
                Publish recipe
              </button>
            )}

            {publishState?.status === 'conflict' && (
              <div className="publish-conflict">
                <p>"{publishState.conflict_slug}" already exists.</p>
                <div className="publish-conflict-actions">
                  {publishState.suggestions.map((s) => (
                    <button key={s} type="button" className="btn small" onClick={() => publish(false, s)}>
                      Use "{s}"
                    </button>
                  ))}
                  <button type="button" className="btn small danger" onClick={() => publish(true)}>
                    Overwrite existing
                  </button>
                </div>
              </div>
            )}

            {publishState?.status === 'done' && (
              <p className="success-text">Published as "{publishState.slug}".</p>
            )}
          </>
        )}
      </div>
    </main>
  )
}
