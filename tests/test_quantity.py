"""Unit tests for quantity.py — parsing, formatting, scaling."""

import pytest

from processing.quantity import (
    Quantity,
    format_amount,
    parse_quantity,
    scale_factor_for_servings,
    scale_quantity,
)


class TestParseQuantity:
    def test_integer(self):
        q = parse_quantity("2 lbs")
        assert q.amount == 2 and q.unit == "lbs" and not q.is_range

    def test_decimal(self):
        q = parse_quantity("1.5 cups")
        assert q.amount == 1.5 and q.unit == "cups"

    def test_simple_fraction(self):
        q = parse_quantity("1/2 cup")
        assert q.amount == 0.5 and q.unit == "cup"

    def test_mixed_number(self):
        q = parse_quantity("1 1/2 cups")
        assert q.amount == 1.5 and q.unit == "cups"

    def test_unicode_fraction(self):
        q = parse_quantity("½ tsp")
        assert q.amount == 0.5 and q.unit == "tsp"

    def test_unicode_mixed(self):
        q = parse_quantity("1½ cups")
        assert q.amount == 1.5 and q.unit == "cups"

    def test_range_hyphen(self):
        q = parse_quantity("2-3 cloves")
        assert q.amount == 2 and q.high == 3 and q.unit == "cloves" and q.is_range

    def test_range_with_to(self):
        q = parse_quantity("2 to 3 cups")
        assert q.amount == 2 and q.high == 3 and q.unit == "cups"

    def test_no_unit(self):
        q = parse_quantity("3")
        assert q.amount == 3 and q.unit == ""

    def test_unparseable_returns_none(self):
        assert parse_quantity("to taste") is None
        assert parse_quantity("a pinch") is None
        assert parse_quantity("") is None

    def test_zero_denominator_is_none(self):
        assert parse_quantity("1/0 cup") is None


class TestFormatAmount:
    @pytest.mark.parametrize("value,expected", [
        (2.0, "2"),
        (0.5, "1/2"),
        (1.5, "1 1/2"),
        (0.25, "1/4"),
        (0.75, "3/4"),
        (2.0 / 3.0, "2/3"),
        (3.0, "3"),
        (0.125, "1/8"),
    ])
    def test_common_values(self, value, expected):
        assert format_amount(value) == expected

    def test_ugly_decimal_falls_back(self):
        assert format_amount(0.07) == "0.07"


class TestQuantityFormat:
    def test_simple(self):
        assert Quantity(1.5, "cups").format() == "1 1/2 cups"

    def test_range(self):
        assert Quantity(2, "cloves", high=3).format() == "2-3 cloves"

    def test_no_unit(self):
        assert Quantity(3, "").format() == "3"


class TestScaleQuantity:
    def test_doubles_fraction(self):
        assert scale_quantity("1/2 cup", 2) == "1 cup"

    def test_doubles_mixed(self):
        assert scale_quantity("1 1/2 cups", 2) == "3 cups"

    def test_halves(self):
        assert scale_quantity("3 cups", 0.5) == "1 1/2 cups"

    def test_scales_range(self):
        assert scale_quantity("2-3 cloves", 2) == "4-6 cloves"

    def test_factor_one_unchanged(self):
        assert scale_quantity("1/2 cup", 1) == "1/2 cup"

    def test_unparseable_unchanged(self):
        assert scale_quantity("to taste", 2) == "to taste"


class TestScaleFactorForServings:
    def test_basic(self):
        assert scale_factor_for_servings("4 servings", 8) == 2.0

    def test_fractional(self):
        assert scale_factor_for_servings("4", 6) == 1.5

    def test_unparseable_returns_none(self):
        assert scale_factor_for_servings("a lot", 8) is None

    def test_zero_base_returns_none(self):
        assert scale_factor_for_servings("0", 8) is None
