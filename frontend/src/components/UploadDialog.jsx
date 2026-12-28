import { useEffect, useRef, useState } from 'react'
import { uploadRecipe, getUploadStatus } from '../api/client'

export default function UploadDialog({ onClose, onDone }) {
  const [mode, setMode] = useState('file') // file | url
  const [url, setUrl] = useState('')
  const [name, setName] = useState('')
  const [instructions, setInstructions] = useState('')
  const [file, setFile] = useState(null)
  const [job, setJob] = useState(null) // { id, status, slug, error }
  const [submitting, setSubmitting] = useState(false)
  const pollRef = useRef(null)

  useEffect(() => () => clearInterval(pollRef.current), [])

  async function submit(e) {
    e.preventDefault()
    setSubmitting(true)
    try {
      const { job_id } = await uploadRecipe({
        file: mode === 'file' ? file : undefined,
        url: mode === 'url' ? url.trim() : undefined,
        name: name.trim() || undefined,
        instructions: instructions.trim() || undefined,
      })
      setJob({ id: job_id, status: 'pending' })
      pollRef.current = setInterval(async () => {
        try {
          const status = await getUploadStatus(job_id)
          setJob(status)
          if (status.status === 'done' || status.status === 'error') {
            clearInterval(pollRef.current)
          }
        } catch {
          clearInterval(pollRef.current)
        }
      }, 1500)
    } catch (e) {
      setJob({ status: 'error', error: e.message })
    } finally {
      setSubmitting(false)
    }
  }

  const busy = job && (job.status === 'pending' || job.status === 'running')

  return (
    <div className="overlay" onClick={onClose}>
      <form className="modal upload-dialog" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <div className="modal-header">
          <h2>New recipe</h2>
          <button type="button" className="icon-btn" onClick={onClose}>
            ×
          </button>
        </div>

        {!job && (
          <>
            <div className="tabs small">
              <button type="button" className={mode === 'file' ? 'tab active' : 'tab'} onClick={() => setMode('file')}>
                File
              </button>
              <button type="button" className={mode === 'url' ? 'tab active' : 'tab'} onClick={() => setMode('url')}>
                URL
              </button>
            </div>

            {mode === 'file' ? (
              <input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            ) : (
              <input
                type="url"
                placeholder="https://example.com/recipe"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            )}

            <input
              type="text"
              placeholder="Recipe name (optional — auto-detected otherwise)"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <textarea
              placeholder="Modifications, e.g. 'swap chicken for tofu' (optional)"
              rows={2}
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
            />

            <div className="modal-actions">
              <button type="button" className="btn" onClick={onClose}>
                Cancel
              </button>
              <button
                type="submit"
                className="btn primary"
                disabled={submitting || (mode === 'file' ? !file : !url.trim())}
              >
                Parse recipe
              </button>
            </div>
          </>
        )}

        {job && (
          <div className="job-status">
            {busy && <p className="muted">Parsing… ({job.status})</p>}
            {job.status === 'done' && (
              <>
                <p>Parsed as "{job.slug}".</p>
                <div className="modal-actions">
                  <button type="button" className="btn primary" onClick={onDone}>
                    Done
                  </button>
                </div>
              </>
            )}
            {job.status === 'error' && (
              <>
                <p className="error-text">{job.error}</p>
                <div className="modal-actions">
                  <button type="button" className="btn" onClick={() => setJob(null)}>
                    Try again
                  </button>
                </div>
              </>
            )}
          </div>
        )}
      </form>
    </div>
  )
}
