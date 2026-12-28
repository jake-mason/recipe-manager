import { useEffect, useState } from 'react'
import { useDroppable } from '@dnd-kit/core'
import { getGroceriesList, completeReminder, deleteReminder, addAdHocItem } from '../api/client'

export default function GroceriesPanel({ refreshKey }) {
  const { setNodeRef, isOver } = useDroppable({ id: 'groceries-drop-zone' })
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [newItem, setNewItem] = useState('')

  async function refresh() {
    setLoading(true)
    setError(null)
    try {
      setItems(await getGroceriesList())
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshKey])

  async function toggle(item) {
    setItems((prev) => prev.map((i) => (i.id === item.id ? { ...i, completed: !i.completed } : i)))
    try {
      await completeReminder(item.id, !item.completed)
    } catch {
      refresh()
    }
  }

  async function remove(item) {
    setItems((prev) => prev.filter((i) => i.id !== item.id))
    try {
      await deleteReminder(item.id)
    } catch {
      refresh()
    }
  }

  async function addItem(e) {
    e.preventDefault()
    const name = newItem.trim()
    if (!name) return
    setNewItem('')
    try {
      await addAdHocItem(name)
      refresh()
    } catch (e) {
      setError(e.message)
    }
  }

  const incomplete = items.filter((i) => !i.completed)
  const complete = items.filter((i) => i.completed)

  return (
    <div
      ref={setNodeRef}
      className={`panel groceries-panel${isOver ? ' drop-active' : ''}`}
    >
      <h2>Groceries</h2>
      <p className="muted small">Drop a recipe here, or check it off / clear it below — this mirrors your Reminders list live.</p>

      {error && (
        <p className="error-text">
          {error}
          {error.toLowerCase().includes('automation') && ' (grant Automation permission and try again)'}
        </p>
      )}
      {loading && items.length === 0 && <p className="muted">Loading…</p>}

      <form onSubmit={addItem} className="adhoc-form">
        <input
          type="text"
          placeholder="Add an item…"
          value={newItem}
          onChange={(e) => setNewItem(e.target.value)}
        />
        <button className="btn" type="submit">
          Add
        </button>
      </form>

      <ul className="grocery-list">
        {incomplete.map((item) => (
          <li key={item.id}>
            <label>
              <input type="checkbox" checked={false} onChange={() => toggle(item)} />
              <span>{item.name}</span>
            </label>
            <button className="icon-btn" title="Remove" onClick={() => remove(item)}>
              ×
            </button>
          </li>
        ))}
      </ul>

      {complete.length > 0 && (
        <details className="completed-section">
          <summary>{complete.length} checked off</summary>
          <ul className="grocery-list">
            {complete.map((item) => (
              <li key={item.id} className="completed">
                <label>
                  <input type="checkbox" checked={true} onChange={() => toggle(item)} />
                  <span>{item.name}</span>
                </label>
                <button className="icon-btn" title="Remove" onClick={() => remove(item)}>
                  ×
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}

      {!loading && !error && items.length === 0 && <p className="muted">Groceries list is empty.</p>}
    </div>
  )
}
