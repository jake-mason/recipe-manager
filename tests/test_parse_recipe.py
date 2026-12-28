"""Unit tests for parse_recipe.py — pure logic, no network or LLM calls."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from processing.parse_recipe import (
    Ingredient,
    ParsedRecipe,
    _instruction_lines,
    _iso_duration_to_human,
    _json_ld_tags,
    _recipe_objects_from_json_ld,
    build_metadata,
    convert_with_pandoc,
    extract_json_ld_recipe,
    get_images_from_bytes,
    humanize_slug,
    is_url,
    load_recipe_source,
    recipe_from_json_ld,
    recipe_output_exists,
    slugify,
    write_recipe_output,
)
from tests.conftest import SAMPLE_JSON_LD_HTML


# ---------------------------------------------------------------------------
# is_url
# ---------------------------------------------------------------------------

class TestIsUrl:
    def test_http(self):
        assert is_url("http://example.com/recipe") is True

    def test_https(self):
        assert is_url("https://www.food.com/recipe/123") is True

    def test_file_path(self):
        assert is_url("/path/to/recipe.pdf") is False

    def test_relative_path(self):
        assert is_url("recipe.pdf") is False

    def test_ftp(self):
        assert is_url("ftp://example.com/file") is False

    def test_empty(self):
        assert is_url("") is False

    def test_no_netloc(self):
        assert is_url("http://") is False


# ---------------------------------------------------------------------------
# slugify
# ---------------------------------------------------------------------------

class TestSlugify:
    def test_basic(self):
        assert slugify("Tuscan Chicken") == "tuscan-chicken"

    def test_special_chars(self):
        assert slugify("Pasta & Meatballs!") == "pasta-meatballs"

    def test_truncates_to_4_words(self):
        assert slugify("one two three four five six") == "one-two-three-four"

    def test_multiple_spaces(self):
        assert slugify("  spaced   out  ") == "spaced-out"

    def test_already_slug(self):
        assert slugify("tuscan-chicken") == "tuscan-chicken"

    def test_empty(self):
        assert slugify("") == "unknown-recipe"

    def test_only_special_chars(self):
        assert slugify("!!!") == "unknown-recipe"

    def test_numbers_preserved(self):
        assert slugify("3 cheese pizza") == "3-cheese-pizza"


# ---------------------------------------------------------------------------
# _instruction_lines
# ---------------------------------------------------------------------------

class TestInstructionLines:
    def test_plain_string(self):
        assert _instruction_lines("Boil water.") == ["Boil water."]

    def test_empty_string(self):
        assert _instruction_lines("") == []

    def test_whitespace_string(self):
        assert _instruction_lines("   ") == []

    def test_list_of_strings(self):
        assert _instruction_lines(["Step one.", "Step two."]) == ["Step one.", "Step two."]

    def test_list_of_dicts_text_key(self):
        instructions = [{"@type": "HowToStep", "text": "Mix ingredients."}]
        assert _instruction_lines(instructions) == ["Mix ingredients."]

    def test_list_of_dicts_name_key(self):
        instructions = [{"name": "Preheat oven."}]
        assert _instruction_lines(instructions) == ["Preheat oven."]

    def test_mixed_list(self):
        instructions = ["First step.", {"text": "Second step."}, ""]
        assert _instruction_lines(instructions) == ["First step.", "Second step."]

    def test_empty_list(self):
        assert _instruction_lines([]) == []

    def test_dict_empty_text(self):
        assert _instruction_lines([{"text": "  "}]) == []


# ---------------------------------------------------------------------------
# _recipe_objects_from_json_ld
# ---------------------------------------------------------------------------

class TestRecipeObjectsFromJsonLd:
    def test_flat_recipe_dict(self):
        data = {"@type": "Recipe", "name": "Soup"}
        result = _recipe_objects_from_json_ld(data)
        assert len(result) == 1
        assert result[0]["name"] == "Soup"

    def test_type_list(self):
        data = {"@type": ["Recipe", "Thing"], "name": "Cake"}
        result = _recipe_objects_from_json_ld(data)
        assert len(result) == 1

    def test_no_match(self):
        data = {"@type": "WebPage", "name": "Blog"}
        assert _recipe_objects_from_json_ld(data) == []

    def test_graph_nested(self):
        data = {
            "@graph": [
                {"@type": "WebPage"},
                {"@type": "Recipe", "name": "Stew"},
            ]
        }
        result = _recipe_objects_from_json_ld(data)
        assert len(result) == 1
        assert result[0]["name"] == "Stew"

    def test_main_entity(self):
        data = {"mainEntity": {"@type": "Recipe", "name": "Pie"}}
        result = _recipe_objects_from_json_ld(data)
        assert len(result) == 1

    def test_list_input(self):
        data = [{"@type": "Recipe", "name": "Tacos"}, {"@type": "Thing"}]
        result = _recipe_objects_from_json_ld(data)
        assert len(result) == 1
        assert result[0]["name"] == "Tacos"

    def test_empty_dict(self):
        assert _recipe_objects_from_json_ld({}) == []


# ---------------------------------------------------------------------------
# extract_json_ld_recipe
# ---------------------------------------------------------------------------

class TestExtractJsonLdRecipe:
    def test_finds_recipe(self):
        result = extract_json_ld_recipe(SAMPLE_JSON_LD_HTML)
        assert result is not None
        assert result["name"] == "Classic Lasagna"

    def test_returns_none_when_absent(self):
        html = "<html><body><p>No JSON-LD here.</p></body></html>"
        assert extract_json_ld_recipe(html) is None

    def test_skips_malformed_json(self):
        html = '<script type="application/ld+json">{ not json }</script>'
        assert extract_json_ld_recipe(html) is None

    def test_multiple_scripts_returns_first_recipe(self):
        html = """
        <script type="application/ld+json">{"@type": "WebPage"}</script>
        <script type="application/ld+json">{"@type": "Recipe", "name": "First"}</script>
        <script type="application/ld+json">{"@type": "Recipe", "name": "Second"}</script>
        """
        result = extract_json_ld_recipe(html)
        assert result is not None
        assert result["name"] == "First"

    def test_empty_script_skipped(self):
        html = '<script type="application/ld+json">   </script>'
        assert extract_json_ld_recipe(html) is None


# ---------------------------------------------------------------------------
# recipe_from_json_ld
# ---------------------------------------------------------------------------

class TestRecipeFromJsonLd:
    def _base_recipe(self):
        return {
            "name": "Classic Lasagna",
            "recipeIngredient": ["Lasagna noodles (12)", "Ricotta cheese (2 cups)"],
            "recipeInstructions": [
                {"text": "Boil noodles."},
                {"text": "Layer with cheese."},
            ],
        }

    def test_slug(self):
        assert recipe_from_json_ld(self._base_recipe()).slug == "classic-lasagna"

    def test_ingredients_structured(self):
        names = [i.name for i in recipe_from_json_ld(self._base_recipe()).ingredients]
        assert "Lasagna noodles (12)" in names
        assert "Ricotta cheese (2 cups)" in names

    def test_steps_markdown(self):
        steps = recipe_from_json_ld(self._base_recipe()).steps
        assert "1. Boil noodles." in steps
        assert "2. Layer with cheese." in steps

    def test_missing_instructions(self):
        recipe = self._base_recipe()
        del recipe["recipeInstructions"]
        assert recipe_from_json_ld(recipe).steps == ""

    def test_ingredients_as_string(self):
        recipe = self._base_recipe()
        recipe["recipeIngredient"] = "Egg (1)\nButter (2 tbsp)"
        names = [i.name for i in recipe_from_json_ld(recipe).ingredients]
        assert "Egg (1)" in names
        assert "Butter (2 tbsp)" in names

    def test_missing_name_falls_back(self):
        recipe = {"recipeIngredient": [], "recipeInstructions": []}
        assert recipe_from_json_ld(recipe).slug == "unknown-recipe"

    def test_headline_used_when_no_name(self):
        recipe = {
            "headline": "Banana Bread",
            "recipeIngredient": [],
            "recipeInstructions": [],
        }
        assert recipe_from_json_ld(recipe).slug == "banana-bread"

    def test_metadata_extracted(self):
        recipe = self._base_recipe()
        recipe.update({
            "name": "Classic Lasagna",
            "recipeYield": "8 servings",
            "prepTime": "PT30M",
            "cookTime": "PT1H15M",
            "recipeCuisine": "Italian",
            "keywords": "pasta, baked, comfort food",
        })
        parsed = recipe_from_json_ld(recipe)
        assert parsed.title == "Classic Lasagna"
        assert parsed.servings == "8 servings"
        assert parsed.prep_time == "30 minutes"
        assert parsed.cook_time == "1 hour 15 minutes"
        assert parsed.cuisine == "Italian"
        assert parsed.tags == ["pasta", "baked", "comfort food"]


# ---------------------------------------------------------------------------
# get_images_from_bytes
# ---------------------------------------------------------------------------

class TestGetImagesFromBytes:
    def test_raw_png_passthrough(self):
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
        result = get_images_from_bytes(png_bytes, mime_hint="image/png")
        assert result == [png_bytes]

    def test_pdf_magic_bytes_triggers_pdf_path(self):
        fake_page = MagicMock()
        fake_page.get_pixmap.return_value.tobytes.return_value = b"page_png_data"
        fake_doc = MagicMock()
        fake_doc.__iter__ = MagicMock(return_value=iter([fake_page]))

        with patch("processing.parse_recipe.fitz.open", return_value=fake_doc):
            result = get_images_from_bytes(b"%PDF-1.4 fake content")

        assert result == [b"page_png_data"]

    def test_pdf_mime_hint_triggers_pdf_path(self):
        fake_page = MagicMock()
        fake_page.get_pixmap.return_value.tobytes.return_value = b"page_png_data"
        fake_doc = MagicMock()
        fake_doc.__iter__ = MagicMock(return_value=iter([fake_page]))

        with patch("processing.parse_recipe.fitz.open", return_value=fake_doc):
            result = get_images_from_bytes(b"not really pdf", mime_hint="application/pdf")

        assert result == [b"page_png_data"]

    def test_pdf_name_hint_triggers_pdf_path(self):
        fake_doc = MagicMock()
        fake_doc.__iter__ = MagicMock(return_value=iter([]))

        with patch("processing.parse_recipe.fitz.open", return_value=fake_doc):
            result = get_images_from_bytes(b"data", name_hint="recipe.pdf")

        assert result == []

    def test_fitz_error_returns_empty(self):
        with patch("processing.parse_recipe.fitz.open", side_effect=Exception("corrupt")):
            result = get_images_from_bytes(b"%PDF-bad")
        assert result == []


# ---------------------------------------------------------------------------
# write_recipe_output
# ---------------------------------------------------------------------------

def _ing(name: str, quantity: str = "") -> Ingredient:
    return Ingredient(name=name, quantity=quantity, prep_note="", section="", optional=False)


def _recipe(ingredients=None, steps="", **meta) -> ParsedRecipe:
    return ParsedRecipe(slug="test-recipe", ingredients=ingredients or [], steps=steps, **meta)


class TestWriteRecipeOutput:
    def test_creates_files(self, tmp_path):
        ingredients_file, steps_file, metadata_file = write_recipe_output(
            str(tmp_path), "test-recipe", _recipe([_ing("Egg", "2")], "1. Boil water.")
        )
        assert ingredients_file.exists()
        assert steps_file.exists()
        assert metadata_file.exists()

    def test_ingredients_content(self, tmp_path):
        ingredients_file, _, _ = write_recipe_output(
            str(tmp_path), "test-recipe", _recipe([_ing("Egg", "2")], "1. Boil.")
        )
        data = json.loads(ingredients_file.read_text())
        assert any(i["name"] == "Egg" and i["quantity"] == "2" for i in data)

    def test_steps_content(self, tmp_path):
        _, steps_file, _ = write_recipe_output(
            str(tmp_path), "test-recipe", _recipe([_ing("Egg", "2")], "1. Boil.")
        )
        content = steps_file.read_text()
        assert content.startswith("# Steps\n")
        assert "1. Boil." in content

    def test_empty_ingredients_writes_empty_array(self, tmp_path):
        ingredients_file, _, _ = write_recipe_output(str(tmp_path), "test-recipe", _recipe())
        assert json.loads(ingredients_file.read_text()) == []

    def test_empty_steps_writes_fallback(self, tmp_path):
        _, steps_file, _ = write_recipe_output(str(tmp_path), "test-recipe", _recipe())
        assert "No steps/instructions found." in steps_file.read_text()

    def test_creates_nested_directory(self, tmp_path):
        write_recipe_output(str(tmp_path / "output"), "new-recipe", _recipe([_ing("Flour", "1 cup")], "1. Mix."))
        assert (tmp_path / "output" / "new-recipe" / "ingredients.json").exists()

    def test_metadata_content(self, tmp_path):
        parsed = _recipe(
            [_ing("Egg", "2")], "1. Boil.",
            title="Soft Boiled Eggs", servings="2", prep_time="2 minutes",
            cook_time="6 minutes", cuisine="breakfast", tags=["quick", "protein"],
        )
        _, _, metadata_file = write_recipe_output(
            str(tmp_path), "soft-eggs", parsed, source="https://example.com/eggs"
        )
        meta = json.loads(metadata_file.read_text())
        assert meta["slug"] == "soft-eggs"
        assert meta["title"] == "Soft Boiled Eggs"
        assert meta["servings"] == "2"
        assert meta["cook_time"] == "6 minutes"
        assert meta["cuisine"] == "breakfast"
        assert meta["tags"] == ["quick", "protein"]
        assert meta["source"] == "https://example.com/eggs"
        assert meta["ingredient_count"] == 1
        assert "parsed_at" in meta

    def test_metadata_title_falls_back_to_slug(self, tmp_path):
        _, _, metadata_file = write_recipe_output(
            str(tmp_path), "shrimp-and-grits", _recipe([_ing("Shrimp")], "1. Cook.")
        )
        meta = json.loads(metadata_file.read_text())
        assert meta["title"] == "Shrimp and Grits"

    def test_updates_index(self, tmp_path):
        write_recipe_output(
            str(tmp_path), "tuscan-chicken",
            _recipe([_ing("Chicken", "1 lb")], "1. Cook.", title="Tuscan Chicken"),
        )
        index = json.loads((tmp_path / "index.json").read_text())
        assert any(r["slug"] == "tuscan-chicken" and r["title"] == "Tuscan Chicken"
                   for r in index["recipes"])


# ---------------------------------------------------------------------------
# recipe_output_exists
# ---------------------------------------------------------------------------

class TestRecipeOutputExists:
    def test_false_when_never_parsed(self, tmp_path):
        assert recipe_output_exists(str(tmp_path), "tuscan-chicken") is False

    def test_true_after_write_recipe_output(self, tmp_path):
        write_recipe_output(str(tmp_path), "tuscan-chicken", _recipe([_ing("Chicken")], "1. Cook."))
        assert recipe_output_exists(str(tmp_path), "tuscan-chicken") is True

    def test_false_for_directory_missing_ingredients_json(self, tmp_path):
        (tmp_path / "tuscan-chicken").mkdir(parents=True)
        assert recipe_output_exists(str(tmp_path), "tuscan-chicken") is False


# ---------------------------------------------------------------------------
# convert_with_pandoc
# ---------------------------------------------------------------------------

class TestConvertWithPandoc:
    def test_missing_pandoc_raises(self, tmp_path):
        doc = tmp_path / "recipe.docx"
        doc.write_bytes(b"fake")
        with patch("processing.parse_recipe.shutil.which", return_value=None):
            with pytest.raises(ValueError, match="pandoc is required"):
                convert_with_pandoc(doc)

    def test_successful_conversion_returns_text(self, tmp_path):
        doc = tmp_path / "recipe.docx"
        doc.write_bytes(b"fake")
        completed = MagicMock(returncode=0, stdout="# Soup\n\n- Water\n", stderr="")
        with patch("processing.parse_recipe.shutil.which", return_value="/usr/bin/pandoc"), \
             patch("processing.parse_recipe.subprocess.run", return_value=completed):
            assert convert_with_pandoc(doc) == "# Soup\n\n- Water"

    def test_nonzero_returncode_raises(self, tmp_path):
        doc = tmp_path / "recipe.docx"
        doc.write_bytes(b"fake")
        completed = MagicMock(returncode=1, stdout="", stderr="boom")
        with patch("processing.parse_recipe.shutil.which", return_value="/usr/bin/pandoc"), \
             patch("processing.parse_recipe.subprocess.run", return_value=completed):
            with pytest.raises(ValueError, match="pandoc failed"):
                convert_with_pandoc(doc)

    def test_empty_output_raises(self, tmp_path):
        doc = tmp_path / "recipe.docx"
        doc.write_bytes(b"fake")
        completed = MagicMock(returncode=0, stdout="   \n", stderr="")
        with patch("processing.parse_recipe.shutil.which", return_value="/usr/bin/pandoc"), \
             patch("processing.parse_recipe.subprocess.run", return_value=completed):
            with pytest.raises(ValueError, match="no text"):
                convert_with_pandoc(doc)


# ---------------------------------------------------------------------------
# load_recipe_source — pandoc routing
# ---------------------------------------------------------------------------

class TestLoadRecipeSourcePandoc:
    def test_docx_routed_through_pandoc(self, tmp_path):
        doc = tmp_path / "recipe.docx"
        doc.write_bytes(b"fake")
        with patch("processing.parse_recipe.convert_with_pandoc", return_value="converted text") as mock_conv:
            loaded = load_recipe_source(str(doc))
        mock_conv.assert_called_once()
        assert loaded == {"images": [], "text": "converted text"}

    def test_txt_not_routed_through_pandoc(self, tmp_path):
        f = tmp_path / "recipe.txt"
        f.write_text("plain recipe text")
        with patch("processing.parse_recipe.convert_with_pandoc") as mock_conv:
            loaded = load_recipe_source(str(f))
        mock_conv.assert_not_called()
        assert loaded["text"] == "plain recipe text"


# ---------------------------------------------------------------------------
# Metadata helpers
# ---------------------------------------------------------------------------

class TestHumanizeSlug:
    def test_basic(self):
        assert humanize_slug("tuscan-chicken") == "Tuscan Chicken"

    def test_keeps_small_words_lowercase(self):
        assert humanize_slug("shrimp-and-grits") == "Shrimp and Grits"

    def test_leading_small_word_capitalized(self):
        assert humanize_slug("the-best-soup") == "The Best Soup"

    def test_empty(self):
        assert humanize_slug("") == ""


class TestIsoDurationToHuman:
    def test_minutes(self):
        assert _iso_duration_to_human("PT30M") == "30 minutes"

    def test_hours_and_minutes(self):
        assert _iso_duration_to_human("PT1H15M") == "1 hour 15 minutes"

    def test_singular_hour(self):
        assert _iso_duration_to_human("PT1H") == "1 hour"

    def test_days(self):
        assert _iso_duration_to_human("P1DT2H") == "1 day 2 hours"

    def test_non_iso_passthrough(self):
        assert _iso_duration_to_human("about 20 min") == "about 20 min"

    def test_empty(self):
        assert _iso_duration_to_human("") == ""
        assert _iso_duration_to_human(None) == ""


class TestJsonLdTags:
    def test_keywords_string_split(self):
        assert _json_ld_tags({"keywords": "Pasta, Baked, Comfort Food"}) == ["pasta", "baked", "comfort food"]

    def test_keywords_list(self):
        assert _json_ld_tags({"keywords": ["Vegan", "Quick"]}) == ["vegan", "quick"]

    def test_category_merged_and_deduped(self):
        tags = _json_ld_tags({"keywords": "soup", "recipeCategory": ["Soup", "Dinner"]})
        assert tags == ["soup", "dinner"]

    def test_diet_url_trimmed(self):
        tags = _json_ld_tags({"suitableForDiet": "https://schema.org/VeganDiet"})
        assert tags == ["vegandiet"]

    def test_empty(self):
        assert _json_ld_tags({}) == []


class TestBuildMetadata:
    def test_uses_final_name_as_slug(self):
        parsed = ParsedRecipe(slug="llm-slug", title="My Dish")
        meta = build_metadata("override-slug", parsed, source="x")
        assert meta["slug"] == "override-slug"
        assert meta["title"] == "My Dish"

    def test_title_fallback_from_final_name(self):
        meta = build_metadata("banana-bread", ParsedRecipe(slug="banana-bread"))
        assert meta["title"] == "Banana Bread"
