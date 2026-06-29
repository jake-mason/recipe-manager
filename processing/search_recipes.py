#!/usr/bin/env python3
"""Search parsed recipes by title, ingredients, tags, and cuisine.

Reads the catalog produced by ``recipe_index.py`` so a query like
``"chicken spinach"`` matches recipes containing both terms anywhere in their
title or ingredient list — not just the filename/slug.
"""

import argparse
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

# Allow running as a plain script while resolving sibling packages.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def recipe_haystack(entry: Dict[str, Any]) -> str:
    """Flatten an index entry's searchable fields into one lowercase string."""
    parts: List[str] = [
        str(entry.get("slug", "")),
        str(entry.get("title", "")),
        str(entry.get("cuisine", "")),
    ]
    parts.extend(str(t) for t in entry.get("tags", []) or [])
    parts.extend(str(n) for n in entry.get("ingredient_names", []) or [])
    return " ".join(parts).lower()


def search(recipes: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    """Return recipes matching every whitespace-separated term in ``query``.

    Matching is case-insensitive substring across title, slug, cuisine, tags and
    ingredient names. An empty query returns all recipes. Results are ranked by
    match strength (title/slug hits weigh more than ingredient hits), then title.
    """
    terms = [t for t in query.lower().split() if t]
    if not terms:
        return sorted(recipes, key=lambda r: str(r.get("title") or r.get("slug", "")).lower())

    scored = []
    for entry in recipes:
        haystack = recipe_haystack(entry)
        if not all(term in haystack for term in terms):
            continue
        name = (str(entry.get("title", "")) + " " + str(entry.get("slug", ""))).lower()
        # Prefer matches that land in the name over ingredient-only matches.
        score = sum(2 if term in name else 1 for term in terms)
        scored.append((score, str(entry.get("title") or entry.get("slug", "")).lower(), entry))

    scored.sort(key=lambda s: (-s[0], s[1]))
    return [entry for _, _, entry in scored]


def search_index(formatted_dir: Path, query: str) -> List[Dict[str, Any]]:
    """Load the recipe index (rebuilding if needed) and search it."""
    from processing.recipe_index import load_index, rebuild_index

    index = load_index(formatted_dir)
    if index is None:
        index = rebuild_index(formatted_dir)
    return search(index.get("recipes", []), query)


def _format_line(entry: Dict[str, Any]) -> str:
    title = entry.get("title") or entry.get("slug", "")
    bits = []
    if entry.get("cuisine"):
        bits.append(str(entry["cuisine"]))
    if entry.get("servings"):
        bits.append(f"serves {entry['servings']}")
    tags = entry.get("tags") or []
    if tags:
        bits.append(", ".join(str(t) for t in tags[:3]))
    suffix = f"  [{' · '.join(bits)}]" if bits else ""
    return f"{title}  ({entry.get('slug', '')}){suffix}"


def main() -> int:
    project_dir = Path(__file__).resolve().parent.parent
    default_dir = project_dir / "data" / "recipes-formatted"

    parser = argparse.ArgumentParser(description="Search parsed recipes by content.")
    parser.add_argument("query", nargs="*", help="Search terms (matched against title, ingredients, tags).")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_dir,
        help=f"recipes-formatted directory (default: {default_dir})",
    )
    args = parser.parse_args()

    results = search_index(args.data_dir.expanduser().resolve(), " ".join(args.query))
    if not results:
        print("No matching recipes.")
        return 1
    for entry in results:
        print(_format_line(entry))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
