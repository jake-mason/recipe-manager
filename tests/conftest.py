"""Shared fixtures for the recipe-manager test suite."""

import pytest
from pathlib import Path


@pytest.fixture()
def recipe_data_dir(tmp_path: Path) -> Path:
    """Create a minimal data/ layout with one parsed recipe."""
    slug = "tuscan-chicken"
    recipe_dir = tmp_path / "recipes-formatted" / slug
    recipe_dir.mkdir(parents=True)

    import json
    (recipe_dir / "ingredients.json").write_text(
        json.dumps([
            {"name": "Chicken breast", "quantity": "1 lb", "prep_note": "", "section": "", "optional": False},
            {"name": "Garlic", "quantity": "3 cloves", "prep_note": "", "section": "", "optional": False},
            {"name": "Heavy cream", "quantity": "1 cup", "prep_note": "", "section": "SAUCE", "optional": False},
            {"name": "Sun-dried tomatoes", "quantity": "1/2 cup", "prep_note": "", "section": "SAUCE", "optional": False},
        ], indent=2),
        encoding="utf-8",
    )
    (recipe_dir / "steps.md").write_text(
        "# Steps\n\n1. Season chicken.\n2. Sear in oil.\n3. Add sauce.\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture()
def ingredients_json_path(recipe_data_dir: Path) -> Path:
    return recipe_data_dir / "recipes-formatted" / "tuscan-chicken" / "ingredients.json"


@pytest.fixture()
def web_data_dir(tmp_path: Path, monkeypatch) -> Path:
    """Isolated data/ layout for server tests, with module-level path constants
    in every server.routers.* module (and server.chat_store) patched to point
    at it, so no test ever touches the real data/ directory."""
    import json

    data_dir = tmp_path / "recipes-formatted"
    data_dir.mkdir(parents=True)
    scratch_dir = tmp_path / "scratch"
    scratch_dir.mkdir()
    uploads_dir = tmp_path / ".uploads"
    uploads_dir.mkdir()

    recipe_dir = data_dir / "tuscan-chicken"
    recipe_dir.mkdir()
    (recipe_dir / "ingredients.json").write_text(
        json.dumps([
            {"name": "Chicken breast", "quantity": "1 lb", "prep_note": "", "section": "", "optional": False},
            {"name": "Garlic", "quantity": "3 cloves", "prep_note": "", "section": "", "optional": False},
        ], indent=2),
        encoding="utf-8",
    )
    (recipe_dir / "steps.md").write_text("# Steps\n\n1. Cook chicken.\n", encoding="utf-8")
    (recipe_dir / "metadata.json").write_text(
        json.dumps({"title": "Tuscan Chicken", "servings": "4", "cuisine": "Italian", "tags": ["dinner"]}),
        encoding="utf-8",
    )

    for mod in (
        "server.routers.recipes",
        "server.routers.groceries",
        "server.routers.chat",
        "server.routers.uploads",
    ):
        monkeypatch.setattr(f"{mod}.DATA_DIR", data_dir)
    monkeypatch.setattr("server.routers.uploads.UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr("server.chat_store.SCRATCH_DIR", scratch_dir)

    return data_dir


SAMPLE_JSON_LD_HTML = """
<html><head>
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Recipe",
  "name": "Classic Lasagna",
  "recipeIngredient": ["Lasagna noodles (12)", "Ricotta cheese (2 cups)", "Mozzarella (3 cups)"],
  "recipeInstructions": [
    {"@type": "HowToStep", "text": "Boil noodles until al dente."},
    {"@type": "HowToStep", "text": "Layer with cheese and sauce."},
    {"@type": "HowToStep", "text": "Bake at 375F for 45 minutes."}
  ]
}
</script>
</head><body><p>A great lasagna recipe.</p></body></html>
"""

SAMPLE_PLAIN_HTML = """
<html><body>
<article>
<h1>Simple Pasta</h1>
<p>Ingredients: pasta, olive oil, garlic.</p>
<p>Instructions: Boil pasta. Fry garlic in oil. Combine.</p>
</article>
</body></html>
"""
