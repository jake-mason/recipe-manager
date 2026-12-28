import { useEffect, useState } from 'react'
import { DndContext } from '@dnd-kit/core'
import RecipeBrowser from './components/RecipeBrowser'
import RecipeDetail from './components/RecipeDetail'
import GroceriesPanel from './components/GroceriesPanel'
import ChatScratchpad from './components/ChatScratchpad'
import PushDialog from './components/PushDialog'
import { pushToGroceries } from './api/client'
import './App.css'

export default function App() {
  const [tab, setTab] = useState('recipes')
  const [selectedSlug, setSelectedSlug] = useState(null)
  const [groceriesRefreshKey, setGroceriesRefreshKey] = useState(0)
  const [recipesRefreshKey, setRecipesRefreshKey] = useState(0)
  const [pendingPush, setPendingPush] = useState(null) // { slugs: [...] }
  const [toast, setToast] = useState(null)

  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 4000)
    return () => clearTimeout(t)
  }, [toast])

  async function confirmPush(options) {
    const slugs = pendingPush.slugs
    setPendingPush(null)
    try {
      const result = await pushToGroceries({ slugs, ...options })
      setToast({
        kind: 'success',
        text: `Added ${result.added} item(s)${result.skipped ? `, skipped ${result.skipped} already there` : ''}.`,
      })
      setGroceriesRefreshKey((k) => k + 1)
    } catch (e) {
      setToast({ kind: 'error', text: `Couldn't push to Groceries: ${e.message}` })
    }
  }

  function handleDragEnd(event) {
    const { active, over } = event
    if (over && over.id === 'groceries-drop-zone') {
      setPendingPush({ slugs: [String(active.id)] })
    }
  }

  return (
    <div className="app">
      <header className="app-header">
        <h1>Recipe Manager</h1>
        <nav className="tabs">
          <button className={tab === 'recipes' ? 'tab active' : 'tab'} onClick={() => setTab('recipes')}>
            Recipes
          </button>
          <button className={tab === 'scratchpad' ? 'tab active' : 'tab'} onClick={() => setTab('scratchpad')}>
            Scratchpad
          </button>
        </nav>
      </header>

      {tab === 'recipes' && (
        <DndContext onDragEnd={handleDragEnd}>
          <main className="recipes-layout">
            <RecipeBrowser
              onSelect={setSelectedSlug}
              onPushSlugs={(slugs) => setPendingPush({ slugs })}
              refreshKey={recipesRefreshKey}
            />
            <GroceriesPanel refreshKey={groceriesRefreshKey} />
          </main>
        </DndContext>
      )}

      {tab === 'scratchpad' && (
        <ChatScratchpad onPublished={() => setGroceriesRefreshKey((k) => k + 1)} />
      )}

      {selectedSlug && (
        <RecipeDetail
          slug={selectedSlug}
          onClose={() => setSelectedSlug(null)}
          onPush={(slug) => setPendingPush({ slugs: [slug] })}
          onSaved={() => setRecipesRefreshKey((k) => k + 1)}
        />
      )}

      {pendingPush && (
        <PushDialog
          slugs={pendingPush.slugs}
          onConfirm={confirmPush}
          onCancel={() => setPendingPush(null)}
        />
      )}

      {toast && <div className={`toast ${toast.kind}`}>{toast.text}</div>}
    </div>
  )
}
