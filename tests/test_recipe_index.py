"""Unit tests for recipe_index.py — catalog build/rebuild/update."""

import json

from processing.recipe_index import (
    build_entry,
    load_index,
    rebuild_index,
    update_index,
)


def _make_recipe(formatted_dir, slug, ingredients, metadata=None):
    rdir = formatted_dir / slug
    rdir.mkdir(parents=True)
    (rdir / "ingredients.json").write_text(json.dumps(ingredients), encoding="utf-8")
    (rdir / "steps.md").write_text("# Steps\n\n1. Do it.\n", encoding="utf-8")
    if metadata is not None:
        (rdir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    return rdir


class TestBuildEntry:
    def test_reads_metadata_and_ingredients(self, tmp_path):
        rdir = _make_recipe(
            tmp_path, "tuscan-chicken",
            [{"name": "Chicken breast"}, {"name": "Garlic"}],
            {"title": "Tuscan Chicken", "cuisine": "Italian", "tags": ["weeknight"],
             "servings": "4", "ingredient_count": 2},
        )
        entry = build_entry(rdir)
        assert entry["slug"] == "tuscan-chicken"
        assert entry["title"] == "Tuscan Chicken"
        assert entry["cuisine"] == "Italian"
        assert entry["tags"] == ["weeknight"]
        assert entry["ingredient_names"] == ["chicken breast", "garlic"]

    def test_returns_none_without_ingredients(self, tmp_path):
        rdir = tmp_path / "empty"
        rdir.mkdir()
        assert build_entry(rdir) is None

    def test_legacy_recipe_backfills_title_from_slug(self, tmp_path):
        rdir = _make_recipe(tmp_path, "shrimp-and-grits", [{"name": "Shrimp"}])
        entry = build_entry(rdir)
        assert entry["title"] == "Shrimp and Grits"
        assert entry["tags"] == []
        assert entry["ingredient_count"] == 1

    def test_dedupes_ingredient_names(self, tmp_path):
        rdir = _make_recipe(tmp_path, "x", [{"name": "Salt"}, {"name": "salt"}, {"name": "Pepper"}])
        assert build_entry(rdir)["ingredient_names"] == ["salt", "pepper"]


class TestRebuildIndex:
    def test_indexes_all_recipes_sorted(self, tmp_path):
        _make_recipe(tmp_path, "zucchini-bread", [{"name": "Zucchini"}])
        _make_recipe(tmp_path, "apple-pie", [{"name": "Apple"}])
        index = rebuild_index(tmp_path)
        slugs = [r["slug"] for r in index["recipes"]]
        assert slugs == ["apple-pie", "zucchini-bread"]
        assert (tmp_path / "index.json").exists()

    def test_skips_dirs_without_ingredients(self, tmp_path):
        _make_recipe(tmp_path, "real", [{"name": "Egg"}])
        (tmp_path / "junk").mkdir()
        index = rebuild_index(tmp_path)
        assert [r["slug"] for r in index["recipes"]] == ["real"]

    def test_empty_dir_produces_empty_index(self, tmp_path):
        index = rebuild_index(tmp_path)
        assert index["recipes"] == []


class TestUpdateIndex:
    def test_adds_new_entry(self, tmp_path):
        _make_recipe(tmp_path, "soup", [{"name": "Broth"}])
        rebuild_index(tmp_path)
        _make_recipe(tmp_path, "salad", [{"name": "Lettuce"}])
        update_index(tmp_path, "salad")
        index = load_index(tmp_path)
        assert [r["slug"] for r in index["recipes"]] == ["salad", "soup"]

    def test_replaces_existing_entry(self, tmp_path):
        _make_recipe(tmp_path, "soup", [{"name": "Broth"}], {"title": "Old", "ingredient_count": 1})
        rebuild_index(tmp_path)
        # Re-parse with new content.
        (tmp_path / "soup" / "ingredients.json").write_text(
            json.dumps([{"name": "Broth"}, {"name": "Carrot"}]), encoding="utf-8")
        (tmp_path / "soup" / "metadata.json").write_text(
            json.dumps({"title": "New Soup", "ingredient_count": 2}), encoding="utf-8")
        update_index(tmp_path, "soup")
        index = load_index(tmp_path)
        assert len(index["recipes"]) == 1
        assert index["recipes"][0]["title"] == "New Soup"
        assert index["recipes"][0]["ingredient_names"] == ["broth", "carrot"]

    def test_rebuilds_when_index_missing(self, tmp_path):
        _make_recipe(tmp_path, "soup", [{"name": "Broth"}])
        assert load_index(tmp_path) is None
        update_index(tmp_path, "soup")
        index = load_index(tmp_path)
        assert [r["slug"] for r in index["recipes"]] == ["soup"]


class TestLoadIndex:
    def test_missing_returns_none(self, tmp_path):
        assert load_index(tmp_path) is None

    def test_corrupt_returns_none(self, tmp_path):
        (tmp_path / "index.json").write_text("{not json", encoding="utf-8")
        assert load_index(tmp_path) is None
