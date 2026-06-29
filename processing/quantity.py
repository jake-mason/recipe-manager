#!/usr/bin/env python3
"""Parse, scale, and format ingredient quantities.

Ingredient quantities are stored as free text ("1/2 cup", "2-3 cloves",
"to taste"). This module turns the numeric ones into structured values so they
can be scaled for different serving sizes or summed when combining recipes, then
formatted back into clean human-readable strings ("1 1/2 cups").

Unparseable quantities (e.g. "to taste", "a pinch") are left untouched.
"""

import re
from dataclasses import dataclass
from fractions import Fraction
from math import gcd
from typing import Optional

# Unicode vulgar fractions -> their ASCII " n/d" equivalents (leading space so
# "1½" becomes "1 1/2" rather than "11/2").
_UNICODE_FRACTIONS = {
    "¼": " 1/4", "½": " 1/2", "¾": " 3/4",
    "⅓": " 1/3", "⅔": " 2/3",
    "⅕": " 1/5", "⅖": " 2/5", "⅗": " 3/5", "⅘": " 4/5",
    "⅙": " 1/6", "⅚": " 5/6", "⅛": " 1/8", "⅜": " 3/8", "⅝": " 5/8", "⅞": " 7/8",
}

# A single number: mixed ("1 1/2"), fraction ("1/2"), or decimal/int ("1", "1.5").
_NUMBER = r"\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?"
# Range separators: hyphen, en dash, or the word "to".
_RANGE = re.compile(rf"^({_NUMBER})\s*(?:-|–|to)\s*({_NUMBER})\b(.*)$", re.IGNORECASE)
_SINGLE = re.compile(rf"^({_NUMBER})\b(.*)$")

# Denominators used when formatting a decimal back into a fraction.
_NICE_DENOMINATORS = (2, 3, 4, 6, 8)
_FRACTION_TOLERANCE = 0.02


@dataclass
class Quantity:
    """A parsed numeric quantity, optionally a range (low..high) with a unit."""
    amount: float
    unit: str = ""
    high: Optional[float] = None

    @property
    def is_range(self) -> bool:
        return self.high is not None

    def scaled(self, factor: float) -> "Quantity":
        return Quantity(
            amount=self.amount * factor,
            unit=self.unit,
            high=self.high * factor if self.high is not None else None,
        )

    def format(self) -> str:
        low = format_amount(self.amount)
        number = f"{low}-{format_amount(self.high)}" if self.high is not None else low
        return f"{number} {self.unit}".strip() if self.unit else number


def _parse_number(token: str) -> Optional[float]:
    """Parse '1', '1.5', '1/2', or '1 1/2' into a float."""
    token = token.strip()
    if not token:
        return None
    try:
        if " " in token:  # mixed number: whole + fraction
            whole, frac = token.split(None, 1)
            return float(int(whole) + Fraction(frac))
        if "/" in token:
            return float(Fraction(token))
        return float(token)
    except (ValueError, ZeroDivisionError):
        return None


def parse_quantity(text: str) -> Optional[Quantity]:
    """Parse a quantity string into a Quantity, or None if it has no leading number."""
    if not text:
        return None
    normalized = text.strip()
    for uni, ascii_frac in _UNICODE_FRACTIONS.items():
        normalized = normalized.replace(uni, ascii_frac)
    normalized = normalized.strip()

    range_match = _RANGE.match(normalized)
    if range_match:
        low = _parse_number(range_match.group(1))
        high = _parse_number(range_match.group(2))
        if low is not None and high is not None:
            return Quantity(amount=low, unit=range_match.group(3).strip(), high=high)

    single_match = _SINGLE.match(normalized)
    if single_match:
        amount = _parse_number(single_match.group(1))
        if amount is not None:
            return Quantity(amount=amount, unit=single_match.group(2).strip())

    return None


def format_amount(value: float) -> str:
    """Format a number as a clean string, preferring common fractions ('1.5' -> '1 1/2')."""
    if value < 0:
        return f"-{format_amount(-value)}"
    rounded = round(value)
    if abs(value - rounded) < 1e-9:
        return str(int(rounded))

    whole = int(value)
    frac = value - whole
    for denom in _NICE_DENOMINATORS:
        num = round(frac * denom)
        if num <= 0 or num >= denom:
            continue
        if abs(num / denom - frac) < _FRACTION_TOLERANCE:
            g = gcd(num, denom)
            num, denom = num // g, denom // g
            return f"{whole} {num}/{denom}" if whole else f"{num}/{denom}"

    # No clean fraction — fall back to a trimmed decimal.
    return f"{value:.2f}".rstrip("0").rstrip(".")


def scale_quantity(text: str, factor: float) -> str:
    """Scale a quantity string by ``factor``. Unparseable text is returned unchanged."""
    if factor == 1:
        return text
    quantity = parse_quantity(text)
    if quantity is None:
        return text
    return quantity.scaled(factor).format()


def scale_factor_for_servings(base_servings: str, target_servings: float) -> Optional[float]:
    """Compute a scale factor from a recipe's stated servings to a target count.

    Returns None when the base servings string has no usable leading number.
    """
    base = parse_quantity(base_servings)
    if base is None or base.amount <= 0:
        return None
    return target_servings / base.amount
