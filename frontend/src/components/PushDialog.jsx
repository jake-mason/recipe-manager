import { useState } from 'react'

export default function PushDialog({ slugs, onConfirm, onCancel }) {
  const [mode, setMode] = useState('none') // none | scale | servings
  const [scale, setScale] = useState(2)
  const [servings, setServings] = useState(4)
  const [includeOptional, setIncludeOptional] = useState(false)

  function submit(e) {
    e.preventDefault()
    const options = { include_optional: includeOptional }
    if (mode === 'scale') options.scale = Number(scale)
    if (mode === 'servings') options.servings = Number(servings)
    onConfirm(options)
  }

  return (
    <div className="overlay" onClick={onCancel}>
      <form className="modal push-dialog" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <div className="modal-header">
          <h2>Push to Groceries</h2>
          <button type="button" className="icon-btn" onClick={onCancel}>
            ×
          </button>
        </div>
        <p className="muted">
          {slugs.length === 1 ? slugs[0] : `${slugs.length} recipes`} will be added to your Groceries list.
        </p>

        <div className="field-group">
          <label>
            <input type="radio" checked={mode === 'none'} onChange={() => setMode('none')} />
            Use recipe amounts as-is
          </label>
          <label>
            <input type="radio" checked={mode === 'scale'} onChange={() => setMode('scale')} />
            Multiply quantities by
            <input
              type="number"
              step="0.5"
              min="0.25"
              disabled={mode !== 'scale'}
              value={scale}
              onChange={(e) => setScale(e.target.value)}
            />
          </label>
          <label>
            <input type="radio" checked={mode === 'servings'} onChange={() => setMode('servings')} />
            Scale to this many servings
            <input
              type="number"
              min="1"
              disabled={mode !== 'servings'}
              value={servings}
              onChange={(e) => setServings(e.target.value)}
            />
          </label>
        </div>

        <label className="checkbox-line">
          <input
            type="checkbox"
            checked={includeOptional}
            onChange={(e) => setIncludeOptional(e.target.checked)}
          />
          Include optional ingredients
        </label>

        <div className="modal-actions">
          <button type="button" className="btn" onClick={onCancel}>
            Cancel
          </button>
          <button type="submit" className="btn primary">
            Push
          </button>
        </div>
      </form>
    </div>
  )
}
