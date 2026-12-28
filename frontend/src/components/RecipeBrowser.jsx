import { useEffect, useState } from 'react'
import RecipeCard from './RecipeCard'
import UploadDialog from './UploadDialog'
import { listRecipes } from '../api/client'

export default function RecipeBrowser({ onSelect, onPushSlugs, refreshKey }) {
  const [query, setQuery] = useState('')
  const [recipes, setRecipes] = useState([])
  const [selected, setSelected] = useState(new Set())
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [showUpload, setShowUpload] = useState(false)

  async function refresh() {
    setLoading(true)
    setError(null)
    try {
      setRecipes(await listRecipes(query))
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    const t = setTimeout(refresh, 200)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, refreshKey])

  function toggleSelect(slug) {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(slug)) next.delete(slug)
      else next.add(slug)
      return next
    })
  }

  return (
    <div className="panel recipe-browser">
      <div className="recipe-browser-header">
        <h2>Recipes</h2>
        <button className="btn" onClick={() => setShowUpload(true)}>
          + New recipe
        </button>
      </div>

      <input
        type="text"
        placeholder="Search title, ingredient, tag…"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />

      {selected.size > 0 && (
        <div className="selection-bar">
          <span>{selected.size} selected</span>
          <button className="btn primary" onClick={() => onPushSlugs([...selected])}>
            Push selected to Groceries
          </button>
          <button className="btn" onClick={() => setSelected(new Set())}>
            Clear
          </button>
        </div>
      )}

      {loading && <p className="muted">Loading…</p>}
      {error && <p className="error-text">{error}</p>}
      {!loading && !error && recipes.length === 0 && <p className="muted">No recipes found.</p>}

      <div className="recipe-list">
        {recipes.map((r) => (
          <RecipeCard
            key={r.slug}
            recipe={r}
            selected={selected.has(r.slug)}
            onToggleSelect={toggleSelect}
            onOpen={onSelect}
          />
        ))}
      </div>

      {showUpload && (
        <UploadDialog
          onClose={() => setShowUpload(false)}
          onDone={() => {
            setShowUpload(false)
            refresh()
          }}
        />
      )}
    </div>
  )
}
