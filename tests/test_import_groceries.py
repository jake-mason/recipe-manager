"""Unit tests for import_groceries.py — no osascript or filesystem side effects."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from groceries.import_groceries import (
    IngredientItem,
    _applescript_escape,
    add_to_reminders,
    aggregated_items,
    parse_ingredients_json,
    recipe_display_name,
    resolve_ingredients_file,
    resolve_scale_factor,
)


# ---------------------------------------------------------------------------
# parse_ingredients_json
# ---------------------------------------------------------------------------

class TestParseIngredientsJson:
    def _write(self, tmp_path: Path, data: list) -> Path:
        p = tmp_path / "ingredients.json"
        p.write_text(json.dumps(data), encoding="utf-8")
        return p

    def test_basic_parsing(self, tmp_path):
        path = self._write(tmp_path, [
            {"name": "Chicken breast", "quantity": "1 lb", "prep_note": "", "section": "", "optional": False},
            {"name": "Garlic", "quantity": "3 cloves", "prep_note": "", "section": "", "optional": False},
        ])
        items = parse_ingredients_json(path)
        assert [i.name for i in items] == ["Chicken breast (1 lb)", "Garlic (3 cloves)"]

    def test_scale_factor_scales_quantities(self, tmp_path):
        path = self._write(tmp_path, [
            {"name": "Flour", "quantity": "1 1/2 cups", "prep_note": "", "section": "", "optional": False},
            {"name": "Egg", "quantity": "2", "prep_note": "", "section": "", "optional": False},
            {"name": "Salt", "quantity": "to taste", "prep_note": "", "section": "", "optional": False},
        ])
        items = parse_ingredients_json(path, scale_factor=2)
        assert [i.name for i in items] == ["Flour (3 cups)", "Egg (4)", "Salt (to taste)"]

    def test_omits_quantity_when_empty(self, tmp_path):
        path = self._write(tmp_path, [
            {"name": "Salt", "quantity": "", "prep_note": "to taste", "section": "", "optional": False},
        ])
        items = parse_ingredients_json(path)
        assert [i.name for i in items] == ["Salt"]

    def test_skips_optional_by_default(self, tmp_path):
        path = self._write(tmp_path, [
            {"name": "Parsley", "quantity": "1 tbsp", "prep_note": "", "section": "", "optional": True},
            {"name": "Garlic", "quantity": "2 cloves", "prep_note": "", "section": "", "optional": False},
        ])
        items = parse_ingredients_json(path)
        assert [i.name for i in items] == ["Garlic (2 cloves)"]

    def test_includes_optional_when_flag_set(self, tmp_path):
        path = self._write(tmp_path, [
            {"name": "Parsley", "quantity": "1 tbsp", "prep_note": "", "section": "", "optional": True},
        ])
        items = parse_ingredients_json(path, include_optional=True)
        assert [i.name for i in items] == ["Parsley (1 tbsp)"]

    def test_skips_empty_name(self, tmp_path):
        path = self._write(tmp_path, [
            {"name": "", "quantity": "1 cup", "prep_note": "", "section": "", "optional": False},
            {"name": "Flour", "quantity": "2 cups", "prep_note": "", "section": "", "optional": False},
        ])
        items = parse_ingredients_json(path)
        assert [i.name for i in items] == ["Flour (2 cups)"]

    def test_empty_list(self, tmp_path):
        path = self._write(tmp_path, [])
        assert parse_ingredients_json(path) == []

    def test_fixture(self, ingredients_json_path):
        names = [i.name for i in parse_ingredients_json(ingredients_json_path)]
        assert "Chicken breast (1 lb)" in names
        assert "Garlic (3 cloves)" in names
        assert "Heavy cream (1 cup)" in names
        assert "Sun-dried tomatoes (1/2 cup)" in names


# ---------------------------------------------------------------------------
# _applescript_escape
# ---------------------------------------------------------------------------

class TestApplescriptEscape:
    def test_clean_string(self):
        assert _applescript_escape("Chicken breast") == "Chicken breast"

    def test_double_quote_escaped(self):
        assert _applescript_escape('Say "hello"') == 'Say \\"hello\\"'

    def test_backslash_escaped(self):
        assert _applescript_escape("back\\slash") == "back\\\\slash"

    def test_both_escaped(self):
        result = _applescript_escape('path\\to\\"file"')
        assert "\\\\" in result
        assert '\\"' in result


# ---------------------------------------------------------------------------
# resolve_ingredients_file
# ---------------------------------------------------------------------------

class TestResolveIngredientsFile:
    def test_slug_resolves_via_recipes_formatted(self, recipe_data_dir):
        path = resolve_ingredients_file("tuscan-chicken", None, recipe_data_dir)
        assert path.name == "ingredients.json"
        assert path.exists()

    def test_explicit_file_path(self, ingredients_json_path):
        path = resolve_ingredients_file(None, ingredients_json_path, Path("/unused"))
        assert path == ingredients_json_path.resolve()

    def test_explicit_dir_path_appends_filename(self, ingredients_json_path):
        dir_path = ingredients_json_path.parent
        path = resolve_ingredients_file(None, dir_path, Path("/unused"))
        assert path.name == "ingredients.json"

    def test_missing_slug_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            resolve_ingredients_file("nonexistent-recipe", None, tmp_path)

    def test_missing_both_raises_value_error(self, tmp_path):
        with pytest.raises(ValueError):
            resolve_ingredients_file(None, None, tmp_path)

    def test_missing_file_path_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            resolve_ingredients_file(None, tmp_path / "does_not_exist.json", tmp_path)


# ---------------------------------------------------------------------------
# resolve_scale_factor
# ---------------------------------------------------------------------------

class TestResolveScaleFactor:
    def _recipe(self, tmp_path, servings=None):
        path = tmp_path / "ingredients.json"
        path.write_text("[]", encoding="utf-8")
        if servings is not None:
            (tmp_path / "metadata.json").write_text(
                json.dumps({"servings": servings}), encoding="utf-8")
        return path

    def test_explicit_scale_wins(self, tmp_path):
        path = self._recipe(tmp_path, servings="4")
        assert resolve_scale_factor(path, 3.0, None) == 3.0

    def test_neither_returns_one(self, tmp_path):
        path = self._recipe(tmp_path)
        assert resolve_scale_factor(path, None, None) == 1.0

    def test_servings_uses_metadata_base(self, tmp_path):
        path = self._recipe(tmp_path, servings="4 servings")
        assert resolve_scale_factor(path, None, 8.0) == 2.0

    def test_servings_without_metadata_falls_back_to_one(self, tmp_path):
        path = self._recipe(tmp_path)  # no metadata.json
        assert resolve_scale_factor(path, None, 8.0) == 1.0

    def test_servings_with_unparseable_base_falls_back(self, tmp_path):
        path = self._recipe(tmp_path, servings="a lot")
        assert resolve_scale_factor(path, None, 8.0) == 1.0


# ---------------------------------------------------------------------------
# recipe_display_name / aggregated_items
# ---------------------------------------------------------------------------

class TestRecipeDisplayName:
    def test_uses_metadata_title(self, tmp_path):
        rdir = tmp_path / "tuscan-chicken"
        rdir.mkdir()
        (rdir / "ingredients.json").write_text("[]", encoding="utf-8")
        (rdir / "metadata.json").write_text(json.dumps({"title": "Tuscan Chicken"}), encoding="utf-8")
        assert recipe_display_name(rdir / "ingredients.json", "tuscan-chicken") == "Tuscan Chicken"

    def test_falls_back_to_humanized_slug(self, tmp_path):
        rdir = tmp_path / "shrimp-and-grits"
        rdir.mkdir()
        (rdir / "ingredients.json").write_text("[]", encoding="utf-8")
        assert recipe_display_name(rdir / "ingredients.json", "shrimp-and-grits") == "Shrimp and Grits"


class TestAggregatedItems:
    def _recipe(self, tmp_path, slug, ingredients, title=None):
        rdir = tmp_path / slug
        rdir.mkdir()
        (rdir / "ingredients.json").write_text(json.dumps(ingredients), encoding="utf-8")
        if title:
            (rdir / "metadata.json").write_text(json.dumps({"title": title}), encoding="utf-8")
        return rdir / "ingredients.json"

    def test_merges_two_recipes(self, tmp_path):
        p1 = self._recipe(tmp_path, "soup", [{"name": "Onion", "quantity": "2"}], title="Soup")
        p2 = self._recipe(tmp_path, "stew", [{"name": "onion", "quantity": "1"}], title="Stew")
        items = aggregated_items([p1, p2], ["soup", "stew"], include_optional=False,
                                 scale=None, servings=None)
        assert len(items) == 1
        assert items[0].name == "Onion (3)"
        assert items[0].recipe_name == "Soup + Stew"

    def test_applies_scale(self, tmp_path):
        p1 = self._recipe(tmp_path, "soup", [{"name": "Broth", "quantity": "2 cups"}], title="Soup")
        items = aggregated_items([p1], ["soup"], include_optional=False, scale=2, servings=None)
        assert items[0].name == "Broth (4 cups)"


# ---------------------------------------------------------------------------
# add_to_reminders — dry-run (no osascript)
# ---------------------------------------------------------------------------

class TestAddToRemindersDryRun:
    def test_dry_run_returns_zero(self, capsys):
        count = add_to_reminders(
            [IngredientItem(name="Egg (2)"), IngredientItem(name="Butter (1 tbsp)")],
            dry_run=True,
        )
        assert count == 0

    def test_dry_run_prints_items(self, capsys):
        add_to_reminders(
            [IngredientItem(name="Egg (2)"), IngredientItem(name="Milk (1 cup)")],
            dry_run=True,
        )
        captured = capsys.readouterr()
        assert "Egg (2)" in captured.out
        assert "Milk (1 cup)" in captured.out

    def test_empty_items_returns_zero(self):
        count = add_to_reminders([], dry_run=True)
        assert count == 0

    def test_dry_run_never_calls_osascript(self):
        with patch("groceries.import_groceries._run_osascript") as mock_osa:
            add_to_reminders([IngredientItem(name="Egg (2)")], dry_run=True)
            mock_osa.assert_not_called()
