#!/usr/bin/env python3
"""Build and maintain a catalog of parsed recipes.

Scans ``data/recipes-formatted/<slug>/`` directories and writes a single
``index.json`` summarizing every recipe (title, metadata, and ingredient names)
so the picker, search, and any UI can read one file instead of walking the tree.

The index is refreshed incrementally after each parse (``update_index``) and can
be rebuilt from scratch at any time (``rebuild_index`` / the CLI).
"""

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# Allow running as a plain script while resolving sibling packages.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

INDEX_FILENAME = "index.json"
INDEX_VERSION = 1

# Fields copied from a recipe's metadata.json into its index entry.
_METADATA_FIELDS = ("title", "servings", "prep_time", "cook_time", "cuisine",
                    "tags", "source", "parsed_at", "ingredient_count")


def _humanize(slug: str) -> str:
    """Display title fallback for recipes lacking a metadata.json title."""
    from processing.parse_recipe import humanize_slug  # lazy: avoids import cycle
    return humanize_slug(slug)


def _ingredient_names(recipe_dir: Path) -> List[str]:
    """Read ingredient base names from ingredients.json (lowercased, deduped)."""
    path = recipe_dir / "ingredients.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        logger.debug("Could not read %s: %s", path, e)
        return []
    seen = set()
    names = []
    for item in data if isinstance(data, list) else []:
        name = str(item.get("name", "")).strip().lower()
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def build_entry(recipe_dir: Path) -> Optional[Dict[str, Any]]:
    """Build one index entry from a recipe directory, or None if it has no ingredients.json."""
    if not (recipe_dir / "ingredients.json").exists():
        return None

    slug = recipe_dir.name
    entry: Dict[str, Any] = {"slug": slug}

    metadata_path = recipe_dir / "metadata.json"
    meta: Dict[str, Any] = {}
    if metadata_path.exists():
        try:
            meta = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            logger.warning("Ignoring unreadable metadata for '%s': %s", slug, e)

    for field in _METADATA_FIELDS:
        if field in meta:
            entry[field] = meta[field]

    names = _ingredient_names(recipe_dir)
    entry["ingredient_names"] = names
    # Backfill fields that legacy recipes (parsed before metadata.json existed) lack.
    entry.setdefault("title", _humanize(slug))
    entry.setdefault("tags", [])
    entry.setdefault("ingredient_count", len(names))
    return entry


def rebuild_index(formatted_dir: Path) -> Dict[str, Any]:
    """Scan all recipe directories and (over)write index.json. Returns the index."""
    formatted_dir = Path(formatted_dir)
    recipes: List[Dict[str, Any]] = []
    if formatted_dir.is_dir():
        for recipe_dir in sorted(p for p in formatted_dir.iterdir() if p.is_dir()):
            entry = build_entry(recipe_dir)
            if entry is not None:
                recipes.append(entry)

    index = {
        "version": INDEX_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "recipes": recipes,
    }
    _write_index(formatted_dir, index)
    logger.info("Rebuilt index with %d recipe(s) at %s", len(recipes), formatted_dir / INDEX_FILENAME)
    return index


def update_index(formatted_dir: Path, slug: str) -> None:
    """Upsert a single recipe's entry into index.json (rebuilds if missing/corrupt)."""
    formatted_dir = Path(formatted_dir)
    index = load_index(formatted_dir)
    if index is None:
        rebuild_index(formatted_dir)
        return

    entry = build_entry(formatted_dir / slug)
    if entry is None:
        logger.debug("No ingredients.json for '%s'; not indexing.", slug)
        return

    recipes = [r for r in index.get("recipes", []) if r.get("slug") != slug]
    recipes.append(entry)
    recipes.sort(key=lambda r: r.get("slug", ""))
    index["recipes"] = recipes
    index["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _write_index(formatted_dir, index)
    logger.debug("Updated index entry for '%s'.", slug)


def load_index(formatted_dir: Path) -> Optional[Dict[str, Any]]:
    """Load index.json, or None if absent/unreadable."""
    path = Path(formatted_dir) / INDEX_FILENAME
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("recipes"), list):
            return data
        raise ValueError("index.json has unexpected shape")
    except (OSError, ValueError) as e:
        logger.warning("Ignoring unreadable index.json: %s", e)
        return None


def _write_index(formatted_dir: Path, index: Dict[str, Any]) -> None:
    formatted_dir = Path(formatted_dir)
    try:
        formatted_dir.mkdir(parents=True, exist_ok=True)
        path = formatted_dir / INDEX_FILENAME
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        logger.warning("Could not write index.json: %s", e)


def main() -> int:
    project_dir = Path(__file__).resolve().parent.parent
    default_dir = project_dir / "data" / "recipes-formatted"

    parser = argparse.ArgumentParser(description="Rebuild the parsed-recipe index (index.json).")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_dir,
        help=f"recipes-formatted directory to index (default: {default_dir})",
    )
    args = parser.parse_args()
    index = rebuild_index(args.data_dir.expanduser().resolve())
    print(f"Indexed {len(index['recipes'])} recipe(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
