#!/usr/bin/env python3
"""Combine ingredients across multiple recipes into one deduped shopping list.

Used when planning several meals at once: ingredients with the same name are
merged, and numeric quantities sharing a unit are summed ("2 onion" + "1 onion"
-> "3 onion"). Quantities with different or unparseable units are kept side by
side ("1 cup + 2 tbsp"), so nothing is silently dropped.
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from processing.quantity import Quantity, parse_quantity, scale_quantity


@dataclass
class MergedIngredient:
    name: str
    quantity: str = ""
    recipes: List[str] = field(default_factory=list)


def combine_quantities(quantities: Sequence[str]) -> str:
    """Combine quantity strings: sum compatible units, list the rest with ' + '.

    e.g. ['1 cup', '1/2 cup', '2 tbsp'] -> '1 1/2 cups + 2 tbsp'.
    """
    # Preserve first-seen order of units; sum low/high (for ranges) per unit.
    totals: Dict[str, List[Any]] = {}  # unit_key -> [low_sum, high_sum, display_unit]
    unit_order: List[str] = []
    leftovers: List[str] = []

    for raw in quantities:
        parsed = parse_quantity(raw)
        if parsed is None:
            text = raw.strip()
            if text and text not in leftovers:
                leftovers.append(text)
            continue
        key = parsed.unit.strip().lower()
        if key not in totals:
            totals[key] = [0.0, 0.0, parsed.unit.strip()]
            unit_order.append(key)
        high = parsed.high if parsed.high is not None else parsed.amount
        totals[key][0] += parsed.amount
        totals[key][1] += high

    parts: List[str] = []
    for key in unit_order:
        low, high, unit = totals[key]
        is_range = abs(high - low) > 1e-9
        parts.append(Quantity(low, unit, high if is_range else None).format())
    parts.extend(leftovers)
    return " + ".join(parts)


def aggregate(
    recipes: Sequence[Tuple[str, List[Dict[str, Any]]]],
    include_optional: bool = False,
    scale_factors: Optional[Sequence[float]] = None,
) -> List[MergedIngredient]:
    """Merge ingredient dicts from several recipes into a combined list.

    ``recipes`` is a sequence of (recipe_display_name, ingredient_dicts). Optional
    ``scale_factors`` (one per recipe) scales each recipe's quantities first.
    Ingredients are grouped case-insensitively by name, keeping first-seen order.
    """
    groups: Dict[str, MergedIngredient] = {}
    quantities: Dict[str, List[str]] = {}
    order: List[str] = []

    for idx, (recipe_name, ingredients) in enumerate(recipes):
        factor = scale_factors[idx] if scale_factors is not None else 1.0
        for item in ingredients:
            if item.get("optional") and not include_optional:
                continue
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            key = name.casefold()
            if key not in groups:
                groups[key] = MergedIngredient(name=name)
                quantities[key] = []
                order.append(key)
            quantity = str(item.get("quantity", "")).strip()
            if quantity and factor != 1.0:
                quantity = scale_quantity(quantity, factor)
            if quantity:
                quantities[key].append(quantity)
            if recipe_name and recipe_name not in groups[key].recipes:
                groups[key].recipes.append(recipe_name)

    for key in order:
        groups[key].quantity = combine_quantities(quantities[key])
    return [groups[key] for key in order]
