import { useEffect, useState } from 'react'
import { getRecipe, scaleRecipe, updateRecipe } from '../api/client'

function emptyIngredient() {
  return { name: '', quantity: '', prep_note: '', section: '', optional: false }
}

function formFromRecipe(recipe) {
  return {
    title: recipe.title || '',
    servings: recipe.servings || '',
    prep_time: recipe.prep_time || '',
    cook_time: recipe.cook_time || '',
    cuisine: recipe.cuisine || '',
    tagsText: (recipe.tags || []).join(', '),
    ingredients: (recipe.ingredients || []).map((i) => ({ ...emptyIngredient(), ...i })),
    steps: recipe.steps || '',
  }
}

export default function RecipeDetail({ slug, onClose, onPush, onSaved }) {
  const [recipe, setRecipe] = useState(null)
  const [error, setError] = useState(null)
  const [scaleFactor, setScaleFactor] = useState(1)
  const [scaled, setScaled] = useState(null)

  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState(null)

  function load() {
    setError(null)
    getRecipe(slug)
      .then(setRecipe)
      .catch((e) => setError(e.message))
  }

  useEffect(() => {
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug])

  useEffect(() => {
    if (scaleFactor === 1) {
      setScaled(null)
      return
    }
    let cancelled = false
    scaleRecipe(slug, { factor: scaleFactor })
      .then((r) => !cancelled && setScaled(r))
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [slug, scaleFactor])

  function startEdit() {
    setForm(formFromRecipe(recipe))
    setSaveError(null)
    setEditing(true)
  }

  function updateField(field, value) {
    setForm((f) => ({ ...f, [field]: value }))
  }

  function updateIngredient(index, field, value) {
    setForm((f) => {
      const ingredients = f.ingredients.map((ing, i) => (i === index ? { ...ing, [field]: value } : ing))
      return { ...f, ingredients }
    })
  }

  function addIngredient() {
    setForm((f) => ({ ...f, ingredients: [...f.ingredients, emptyIngredient()] }))
  }

  function removeIngredient(index) {
    setForm((f) => ({ ...f, ingredients: f.ingredients.filter((_, i) => i !== index) }))
  }

  async function save(e) {
    e.preventDefault()
    setSaving(true)
    setSaveError(null)
    try {
      const payload = {
        title: form.title,
        servings: form.servings,
        prep_time: form.prep_time,
        cook_time: form.cook_time,
        cuisine: form.cuisine,
        tags: form.tagsText.split(',').map((t) => t.trim()).filter(Boolean),
        ingredients: form.ingredients.filter((i) => i.name.trim()),
        steps: form.steps,
      }
      const updated = await updateRecipe(slug, payload)
      setRecipe(updated)
      setEditing(false)
      setScaleFactor(1)
      onSaved?.()
    } catch (e) {
      setSaveError(e.message)
    } finally {
      setSaving(false)
    }
  }

  const ingredients = scaled?.ingredients ?? recipe?.ingredients ?? []

  return (
    <div className="overlay" onClick={onClose}>
      <div className="modal recipe-detail" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h2>{editing ? 'Edit recipe' : recipe?.title || slug}</h2>
          <div className="modal-header-actions">
            {recipe && !editing && (
              <button className="btn small" onClick={startEdit}>
                Edit
              </button>
            )}
            <button className="icon-btn" onClick={onClose}>
              ×
            </button>
          </div>
        </div>

        {error && <p className="error-text">{error}</p>}
        {!recipe && !error && <p className="muted">Loading…</p>}

        {recipe && !editing && (
          <>
            <div className="recipe-meta-row">
              {recipe.cuisine && <span>{recipe.cuisine}</span>}
              {recipe.servings && <span>Serves {recipe.servings}</span>}
              {recipe.prep_time && <span>Prep {recipe.prep_time}</span>}
              {recipe.cook_time && <span>Cook {recipe.cook_time}</span>}
            </div>

            {recipe.tags?.length > 0 && (
              <div className="recipe-card-tags">
                {recipe.tags.map((t) => (
                  <span key={t} className="tag">
                    {t}
                  </span>
                ))}
              </div>
            )}

            <div className="scale-row">
              <span>Scale:</span>
              {[1, 2, 3, 0.5].map((f) => (
                <button
                  key={f}
                  className={`btn small${scaleFactor === f ? ' active' : ''}`}
                  onClick={() => setScaleFactor(f)}
                >
                  ×{f}
                </button>
              ))}
            </div>

            <h3>Ingredients</h3>
            <ul className="ingredient-list">
              {ingredients.map((ing, i) => (
                <li key={i}>
                  {ing.section && <strong>{ing.section}: </strong>}
                  {ing.name}
                  {ing.quantity ? ` — ${ing.quantity}` : ''}
                  {ing.prep_note ? `, ${ing.prep_note}` : ''}
                  {ing.optional ? ' (optional)' : ''}
                </li>
              ))}
            </ul>

            <h3>Steps</h3>
            <pre className="steps-text">{recipe.steps}</pre>

            <div className="modal-actions">
              <button className="btn primary" onClick={() => onPush(slug)}>
                Push to Groceries
              </button>
            </div>
          </>
        )}

        {editing && form && (
          <form onSubmit={save} className="recipe-edit-form">
            <div className="field-grid">
              <label>
                Title
                <input type="text" value={form.title} onChange={(e) => updateField('title', e.target.value)} />
              </label>
              <label>
                Cuisine
                <input type="text" value={form.cuisine} onChange={(e) => updateField('cuisine', e.target.value)} />
              </label>
              <label>
                Servings
                <input type="text" value={form.servings} onChange={(e) => updateField('servings', e.target.value)} />
              </label>
              <label>
                Prep time
                <input type="text" value={form.prep_time} onChange={(e) => updateField('prep_time', e.target.value)} />
              </label>
              <label>
                Cook time
                <input type="text" value={form.cook_time} onChange={(e) => updateField('cook_time', e.target.value)} />
              </label>
            </div>

            <label>
              Tags (comma-separated)
              <input type="text" value={form.tagsText} onChange={(e) => updateField('tagsText', e.target.value)} />
            </label>

            <h3>Ingredients</h3>
            <div className="ingredient-edit-list">
              {form.ingredients.map((ing, i) => (
                <div className="ingredient-edit-row" key={i}>
                  <input
                    type="text"
                    placeholder="Name"
                    value={ing.name}
                    onChange={(e) => updateIngredient(i, 'name', e.target.value)}
                    className="ingredient-name"
                  />
                  <input
                    type="text"
                    placeholder="Quantity"
                    value={ing.quantity}
                    onChange={(e) => updateIngredient(i, 'quantity', e.target.value)}
                    className="ingredient-quantity"
                  />
                  <input
                    type="text"
                    placeholder="Prep note"
                    value={ing.prep_note}
                    onChange={(e) => updateIngredient(i, 'prep_note', e.target.value)}
                    className="ingredient-prep"
                  />
                  <input
                    type="text"
                    placeholder="Section"
                    value={ing.section}
                    onChange={(e) => updateIngredient(i, 'section', e.target.value)}
                    className="ingredient-section"
                  />
                  <label className="ingredient-optional">
                    <input
                      type="checkbox"
                      checked={ing.optional}
                      onChange={(e) => updateIngredient(i, 'optional', e.target.checked)}
                    />
                    optional
                  </label>
                  <button type="button" className="icon-btn" onClick={() => removeIngredient(i)} title="Remove">
                    ×
                  </button>
                </div>
              ))}
            </div>
            <button type="button" className="btn small" onClick={addIngredient}>
              + Add ingredient
            </button>

            <h3>Steps</h3>
            <textarea rows={10} value={form.steps} onChange={(e) => updateField('steps', e.target.value)} />

            {saveError && <p className="error-text">{saveError}</p>}

            <div className="modal-actions">
              <button type="button" className="btn" onClick={() => setEditing(false)} disabled={saving}>
                Cancel
              </button>
              <button type="submit" className="btn primary" disabled={saving}>
                {saving ? 'Saving…' : 'Save changes'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
