"""Unit tests for groceries/aggregate.py — multi-recipe ingredient merging."""

from groceries.aggregate import aggregate, combine_quantities


class TestCombineQuantities:
    def test_sums_same_unit(self):
        # Unit text is preserved verbatim from the source (no auto-pluralization).
        assert combine_quantities(["1 cups", "1/2 cups"]) == "1 1/2 cups"
        assert combine_quantities(["1 cup", "1/2 cup"]) == "1 1/2 cup"

    def test_sums_plain_counts(self):
        assert combine_quantities(["2", "1"]) == "3"

    def test_different_units_kept_separate(self):
        assert combine_quantities(["1 cup", "2 tbsp"]) == "1 cup + 2 tbsp"

    def test_unparseable_appended(self):
        assert combine_quantities(["2 cloves", "to taste"]) == "2 cloves + to taste"

    def test_dedupes_unparseable(self):
        assert combine_quantities(["to taste", "to taste"]) == "to taste"

    def test_sums_ranges(self):
        assert combine_quantities(["1-2 cloves", "2-3 cloves"]) == "3-5 cloves"

    def test_empty(self):
        assert combine_quantities([]) == ""


class TestAggregate:
    def test_merges_same_ingredient(self):
        recipes = [
            ("Soup", [{"name": "Onion", "quantity": "2"}]),
            ("Stew", [{"name": "onion", "quantity": "1"}]),
        ]
        merged = aggregate(recipes)
        assert len(merged) == 1
        assert merged[0].name == "Onion"
        assert merged[0].quantity == "3"
        assert merged[0].recipes == ["Soup", "Stew"]

    def test_distinct_ingredients_preserved(self):
        recipes = [
            ("Soup", [{"name": "Onion", "quantity": "2"}, {"name": "Carrot", "quantity": "3"}]),
            ("Salad", [{"name": "Lettuce", "quantity": "1 head"}]),
        ]
        merged = aggregate(recipes)
        assert [m.name for m in merged] == ["Onion", "Carrot", "Lettuce"]

    def test_skips_optional_by_default(self):
        recipes = [("Soup", [
            {"name": "Salt", "quantity": "1 tsp"},
            {"name": "Parsley", "quantity": "1 tbsp", "optional": True},
        ])]
        merged = aggregate(recipes)
        assert [m.name for m in merged] == ["Salt"]

    def test_includes_optional_when_requested(self):
        recipes = [("Soup", [{"name": "Parsley", "quantity": "1 tbsp", "optional": True}])]
        merged = aggregate(recipes, include_optional=True)
        assert [m.name for m in merged] == ["Parsley"]

    def test_applies_scale_factors_per_recipe(self):
        recipes = [
            ("A", [{"name": "Flour", "quantity": "1 cup"}]),
            ("B", [{"name": "Flour", "quantity": "1 cup"}]),
        ]
        merged = aggregate(recipes, scale_factors=[2, 1])
        # A doubled (2 cup) + B (1 cup) = 3 cup
        assert merged[0].quantity == "3 cup"

    def test_empty_quantities_merge_to_blank(self):
        recipes = [("A", [{"name": "Pepper", "quantity": ""}])]
        merged = aggregate(recipes)
        assert merged[0].quantity == ""

    def test_skips_nameless_items(self):
        recipes = [("A", [{"name": "", "quantity": "1"}, {"name": "Egg", "quantity": "2"}])]
        merged = aggregate(recipes)
        assert [m.name for m in merged] == ["Egg"]
