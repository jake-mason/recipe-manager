"""Recipe catalog, search, detail, and scaling-preview endpoints."""

import json
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException

from server.config import DATA_DIR
from server.schemas import RecipeDetail, RecipeSummary, RecipeUpdateRequest, ScaledIngredient, ScaleResponse

from processing.parse_recipe import Ingredient, ParsedRecipe, write_recipe_output
from processing.recipe_index import load_index, rebuild_index
from processing.search_recipes import search
from processing.quantity import scale_quantity
from groceries.import_groceries import resolve_scale_factor

router = APIRouter(prefix="/api/recipes", tags=["recipes"])


def _load_or_rebuild_index() -> dict:
    index = load_index(DATA_DIR)
    if index is None:
        index = rebuild_index(DATA_DIR)
    return index


@router.get("", response_model=list[RecipeSummary])
def list_recipes(q: str = ""):
    index = _load_or_rebuild_index()
    results = search(index.get("recipes", []), q)
    return results


@router.post("/reindex", response_model=list[RecipeSummary])
def reindex():
    index = rebuild_index(DATA_DIR)
    return index.get("recipes", [])


@router.get("/{slug}", response_model=RecipeDetail)
def get_recipe(slug: str):
    recipe_dir = DATA_DIR / slug
    ingredients_path = recipe_dir / "ingredients.json"
    if not ingredients_path.exists():
        raise HTTPException(status_code=404, detail=f"No recipe found for '{slug}'.")

    ingredients = json.loads(ingredients_path.read_text(encoding="utf-8"))

    steps_path = recipe_dir / "steps.md"
    steps = ""
    if steps_path.exists():
        steps = steps_path.read_text(encoding="utf-8")
        # write_recipe_output always prefixes the file with "# Steps\n\n" — strip
        # it here so the body round-trips cleanly through an edit-and-save.
        if steps.startswith("# Steps"):
            _, _, steps = steps.partition("\n\n")

    metadata_path = recipe_dir / "metadata.json"
    metadata = {}
    if metadata_path.exists():
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            logging.warning("Could not read metadata for '%s': %s", slug, e)

    return RecipeDetail(
        slug=slug,
        title=metadata.get("title", ""),
        servings=metadata.get("servings", ""),
        prep_time=metadata.get("prep_time", ""),
        cook_time=metadata.get("cook_time", ""),
        cuisine=metadata.get("cuisine", ""),
        tags=metadata.get("tags", []),
        source=metadata.get("source", ""),
        parsed_at=metadata.get("parsed_at", ""),
        ingredients=ingredients,
        steps=steps,
    )


@router.put("/{slug}", response_model=RecipeDetail)
def update_recipe(slug: str, payload: RecipeUpdateRequest):
    recipe_dir = DATA_DIR / slug
    if not (recipe_dir / "ingredients.json").exists():
        raise HTTPException(status_code=404, detail=f"No recipe found for '{slug}'.")

    # Preserve original provenance — an edit isn't a re-parse from a new source.
    existing_source = ""
    metadata_path = recipe_dir / "metadata.json"
    if metadata_path.exists():
        try:
            existing_source = json.loads(metadata_path.read_text(encoding="utf-8")).get("source", "")
        except (OSError, ValueError):
            pass

    parsed = ParsedRecipe(
        slug=slug,
        ingredients=[Ingredient(**i.model_dump()) for i in payload.ingredients],
        steps=payload.steps,
        title=payload.title,
        servings=payload.servings,
        prep_time=payload.prep_time,
        cook_time=payload.cook_time,
        cuisine=payload.cuisine,
        tags=payload.tags,
    )
    write_recipe_output(str(DATA_DIR), slug, parsed, source=existing_source)
    return get_recipe(slug)


@router.get("/{slug}/scale", response_model=ScaleResponse)
def scale_recipe(slug: str, servings: Optional[float] = None, factor: Optional[float] = None):
    ingredients_path = DATA_DIR / slug / "ingredients.json"
    if not ingredients_path.exists():
        raise HTTPException(status_code=404, detail=f"No recipe found for '{slug}'.")

    resolved_factor = resolve_scale_factor(ingredients_path, factor, servings)
    ingredients = json.loads(ingredients_path.read_text(encoding="utf-8"))

    scaled = []
    for item in ingredients:
        quantity = item.get("quantity", "")
        if resolved_factor != 1.0 and quantity:
            quantity = scale_quantity(quantity, resolved_factor)
        scaled.append(ScaledIngredient(
            name=item.get("name", ""),
            quantity=quantity,
            prep_note=item.get("prep_note", ""),
            section=item.get("section", ""),
            optional=item.get("optional", False),
        ))

    return ScaleResponse(factor=resolved_factor, ingredients=scaled)
