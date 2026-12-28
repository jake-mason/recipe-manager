import { useDraggable } from '@dnd-kit/core'

export default function RecipeCard({ recipe, selected, onToggleSelect, onOpen }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: recipe.slug,
  })

  const style = transform
    ? { transform: `translate(${transform.x}px, ${transform.y}px)`, zIndex: 5 }
    : undefined

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={`recipe-card${isDragging ? ' dragging' : ''}`}
    >
      <input
        type="checkbox"
        checked={selected}
        onChange={() => onToggleSelect(recipe.slug)}
        onClick={(e) => e.stopPropagation()}
        aria-label={`Select ${recipe.title}`}
      />
      <div
        className="recipe-card-body"
        onClick={() => onOpen(recipe.slug)}
        {...listeners}
        {...attributes}
      >
        <div className="recipe-card-title">{recipe.title || recipe.slug}</div>
        <div className="recipe-card-meta">
          {recipe.cuisine && <span>{recipe.cuisine}</span>}
          {recipe.servings && <span>{recipe.servings}</span>}
          <span>{recipe.ingredient_count} ingredient(s)</span>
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
      </div>
    </div>
  )
}
