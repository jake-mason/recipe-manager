"""Unit tests for search_recipes.py."""

from processing.search_recipes import recipe_haystack, search


def _entry(slug, title="", ingredients=None, tags=None, cuisine=""):
    return {
        "slug": slug,
        "title": title or slug,
        "cuisine": cuisine,
        "tags": tags or [],
        "ingredient_names": ingredients or [],
    }


RECIPES = [
    _entry("tuscan-chicken", "Tuscan Chicken",
           ["chicken breast", "garlic", "spinach", "heavy cream"],
           tags=["weeknight"], cuisine="Italian"),
    _entry("chickpea-curry", "Chickpea Curry",
           ["chickpeas", "coconut milk", "spinach", "curry powder"],
           tags=["vegan", "weeknight"], cuisine="Indian"),
    _entry("apple-pie", "Apple Pie", ["apple", "flour", "butter", "sugar"],
           tags=["dessert"]),
]


class TestRecipeHaystack:
    def test_includes_all_searchable_fields(self):
        hay = recipe_haystack(RECIPES[0])
        assert "tuscan chicken" in hay
        assert "spinach" in hay
        assert "weeknight" in hay
        assert "italian" in hay


class TestSearch:
    def test_empty_query_returns_all_sorted_by_title(self):
        results = search(RECIPES, "")
        assert [r["slug"] for r in results] == ["apple-pie", "chickpea-curry", "tuscan-chicken"]

    def test_matches_ingredient(self):
        results = search(RECIPES, "spinach")
        slugs = {r["slug"] for r in results}
        assert slugs == {"tuscan-chicken", "chickpea-curry"}

    def test_and_semantics_across_terms(self):
        results = search(RECIPES, "chicken spinach")
        assert [r["slug"] for r in results] == ["tuscan-chicken"]

    def test_matches_tag(self):
        results = search(RECIPES, "vegan")
        assert [r["slug"] for r in results] == ["chickpea-curry"]

    def test_matches_cuisine(self):
        results = search(RECIPES, "indian")
        assert [r["slug"] for r in results] == ["chickpea-curry"]

    def test_title_match_ranks_above_ingredient_match(self):
        # "chicken" appears in tuscan-chicken's title and chickpea's... not. Use a term
        # present as a title word in one and an ingredient in another.
        recipes = [
            _entry("garlic-bread", "Garlic Bread", ["bread", "butter"]),
            _entry("roast-chicken", "Roast Chicken", ["chicken", "garlic", "thyme"]),
        ]
        results = search(recipes, "garlic")
        # garlic-bread has it in the title/slug (weight 2); roast-chicken only in ingredients (1).
        assert results[0]["slug"] == "garlic-bread"

    def test_no_match_returns_empty(self):
        assert search(RECIPES, "lobster") == []
