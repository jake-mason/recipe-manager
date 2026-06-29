"""Unit tests for pick_recipe.py."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from groceries.pick_recipe import (
    find_recipes,
    load_recipe_entries,
    pick_recipe,
    pick_with_fallback,
    pick_with_fzf,
)


# ---------------------------------------------------------------------------
# find_recipes
# ---------------------------------------------------------------------------

class TestFindRecipes:
    def test_returns_sorted_slugs(self, tmp_path):
        for slug in ("zucchini-bread", "apple-pie", "beef-stew"):
            d = tmp_path / "recipes-formatted" / slug
            d.mkdir(parents=True)
            (d / "ingredients.json").write_text('[{"name": "Ingredient", "quantity": "", "prep_note": "", "section": "", "optional": false}]')

        recipes = find_recipes(tmp_path)
        assert recipes == ["apple-pie", "beef-stew", "zucchini-bread"]

    def test_skips_dirs_without_ingredients(self, tmp_path):
        good = tmp_path / "recipes-formatted" / "good-recipe"
        good.mkdir(parents=True)
        (good / "ingredients.json").write_text('[{"name": "Egg", "quantity": "", "prep_note": "", "section": "", "optional": false}]')

        bad = tmp_path / "recipes-formatted" / "bad-recipe"
        bad.mkdir(parents=True)
        # No ingredients.json

        recipes = find_recipes(tmp_path)
        assert recipes == ["good-recipe"]

    def test_returns_empty_when_no_formatted_dir(self, tmp_path):
        assert find_recipes(tmp_path) == []

    def test_returns_empty_when_formatted_dir_empty(self, tmp_path):
        (tmp_path / "recipes-formatted").mkdir()
        assert find_recipes(tmp_path) == []

    def test_uses_fixture_data_dir(self, recipe_data_dir):
        recipes = find_recipes(recipe_data_dir)
        assert recipes == ["tuscan-chicken"]


# ---------------------------------------------------------------------------
# pick_with_fzf
# ---------------------------------------------------------------------------

class TestPickWithFzf:
    def _mock_run(self, returncode, stdout=""):
        result = MagicMock()
        result.returncode = returncode
        result.stdout = stdout
        return result

    def test_returns_selection_on_success(self):
        with patch("groceries.pick_recipe.subprocess.run", return_value=self._mock_run(0, "tuscan-chicken\n")):
            assert pick_with_fzf(["tuscan-chicken", "apple-pie"]) == "tuscan-chicken"

    def test_returns_none_on_cancel(self):
        with patch("groceries.pick_recipe.subprocess.run", return_value=self._mock_run(1, "")):
            assert pick_with_fzf(["tuscan-chicken"]) is None

    def test_returns_none_on_empty_stdout(self):
        with patch("groceries.pick_recipe.subprocess.run", return_value=self._mock_run(0, "  ")):
            assert pick_with_fzf(["tuscan-chicken"]) is None

    def test_returns_sentinel_when_fzf_missing(self):
        with patch("groceries.pick_recipe.subprocess.run", side_effect=FileNotFoundError):
            assert pick_with_fzf(["any-recipe"]) == "FZF_NOT_FOUND"


# ---------------------------------------------------------------------------
# load_recipe_entries
# ---------------------------------------------------------------------------

class TestLoadRecipeEntries:
    def test_builds_entries_from_fixture(self, recipe_data_dir):
        entries = load_recipe_entries(recipe_data_dir)
        slugs = {e["slug"] for e in entries}
        assert slugs == {"tuscan-chicken"}
        entry = entries[0]
        assert entry["title"] == "Tuscan Chicken"
        assert "garlic" in entry["ingredient_names"]

    def test_empty_when_no_recipes(self, tmp_path):
        assert load_recipe_entries(tmp_path) == []


# ---------------------------------------------------------------------------
# pick_recipe — maps the chosen display line back to a slug
# ---------------------------------------------------------------------------

class TestPickRecipe:
    def _entries(self):
        return [
            {"slug": "tuscan-chicken", "title": "Tuscan Chicken", "tags": [], "ingredient_names": []},
            {"slug": "apple-pie", "title": "Apple Pie", "tags": [], "ingredient_names": []},
        ]

    def test_fzf_selection_maps_to_slug(self):
        from processing.search_recipes import _format_line
        entries = self._entries()
        chosen_line = _format_line(entries[0])
        with patch("groceries.pick_recipe.pick_with_fzf", return_value=chosen_line):
            assert pick_recipe(entries) == "tuscan-chicken"

    def test_fzf_cancel_returns_none(self):
        with patch("groceries.pick_recipe.pick_with_fzf", return_value=None):
            assert pick_recipe(self._entries()) is None

    def test_falls_back_when_fzf_missing(self):
        entries = self._entries()
        with patch("groceries.pick_recipe.pick_with_fzf", return_value="FZF_NOT_FOUND"), \
             patch("groceries.pick_recipe.pick_with_fallback", return_value="apple-pie") as fb:
            assert pick_recipe(entries) == "apple-pie"
        fb.assert_called_once_with(entries)


class TestPickWithFallback:
    def test_single_match_confirmed(self):
        entries = [{"slug": "tuscan-chicken", "title": "Tuscan Chicken", "tags": [],
                    "ingredient_names": ["chicken", "spinach"]}]
        with patch("builtins.input", side_effect=["spinach", "y"]):
            assert pick_with_fallback(entries) == "tuscan-chicken"

    def test_numbered_choice(self):
        entries = [
            {"slug": "tuscan-chicken", "title": "Tuscan Chicken", "tags": [], "ingredient_names": ["spinach"]},
            {"slug": "chickpea-curry", "title": "Chickpea Curry", "tags": [], "ingredient_names": ["spinach"]},
        ]
        with patch("builtins.input", side_effect=["spinach", "2"]):
            # search() sorts both equally-scored matches by title: Chickpea, Tuscan
            assert pick_with_fallback(entries) == "tuscan-chicken"

    def test_no_match_returns_none(self):
        entries = [{"slug": "apple-pie", "title": "Apple Pie", "tags": [], "ingredient_names": ["apple"]}]
        with patch("builtins.input", side_effect=["lobster"]):
            assert pick_with_fallback(entries) is None
