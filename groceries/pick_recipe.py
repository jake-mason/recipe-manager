#!/usr/bin/env python3
"""Interactive recipe picker — search parsed recipes and add ingredients to Groceries."""

import argparse
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Allow running as a plain script (python groceries/pick_recipe.py) while still
# resolving the `groceries` package via absolute imports.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from processing.search_recipes import _format_line, search

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


def find_recipes(data_dir: Path) -> list[str]:
    formatted = data_dir / "recipes-formatted"
    if not formatted.is_dir():
        return []
    return sorted(
        d.name
        for d in formatted.iterdir()
        if d.is_dir() and (d / "ingredients.json").exists()
    )


def load_recipe_entries(data_dir: Path) -> List[Dict[str, Any]]:
    """Load index entries (rebuilding the index if it's missing/stale)."""
    from processing.recipe_index import load_index, rebuild_index

    formatted = data_dir / "recipes-formatted"
    index = load_index(formatted)
    if index is None:
        index = rebuild_index(formatted)
    return index.get("recipes", [])


def pick_with_fzf(recipes: list[str]) -> Optional[str]:
    try:
        result = subprocess.run(
            ["fzf", "--prompt", "Recipe > ", "--height", "~50%", "--reverse", "--info=hidden"],
            input="\n".join(recipes),
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return result.stdout.strip() or None
        return None  # user cancelled (ESC / Ctrl-C)
    except FileNotFoundError:
        return "FZF_NOT_FOUND"


def pick_with_fallback(entries: List[Dict[str, Any]]) -> Optional[str]:
    """Filter-then-number picker (fzf unavailable); searches title/ingredients/tags."""
    query = input("Search recipes (leave blank to list all): ").strip()
    matches = search(entries, query)

    if not matches:
        print(f"No recipes match '{query}'.")
        return None

    if len(matches) == 1:
        confirm = input(f"Select '{_format_line(matches[0])}'? [Y/n] ").strip().lower()
        return matches[0]["slug"] if confirm in ("", "y", "yes") else None

    for i, entry in enumerate(matches, 1):
        print(f"  {i:2}. {_format_line(entry)}")

    choice = input(f"Pick [1-{len(matches)}]: ").strip()
    try:
        idx = int(choice) - 1
        if 0 <= idx < len(matches):
            return matches[idx]["slug"]
    except ValueError:
        pass

    print("Invalid selection.")
    return None


def pick_recipe(entries: List[Dict[str, Any]]) -> Optional[str]:
    """Interactively choose a recipe; returns its slug or None."""
    # fzf fuzzy-matches the whole display line, which embeds title, cuisine, tags
    # and the slug — so typing an ingredient-ish term still narrows the list.
    lines = [_format_line(e) for e in entries]
    line_to_slug = {line: e["slug"] for line, e in zip(lines, entries)}

    selection = pick_with_fzf(lines)
    if selection == "FZF_NOT_FOUND":
        print("Tip: install fzf for a better search experience:  brew install fzf\n")
        return pick_with_fallback(entries)
    if not selection:
        return None
    return line_to_slug.get(selection, selection)


def main() -> int:
    project_dir = Path(__file__).resolve().parent.parent
    default_data_dir = project_dir / "data"

    parser = argparse.ArgumentParser(
        description="Search parsed recipes and add ingredients to macOS Reminders."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_data_dir,
        help=f"Base data directory (default: {default_data_dir})",
    )
    parser.add_argument(
        "--list",
        default="Groceries",
        help="Reminders list name (default: Groceries)",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=None,
        help="Multiply ingredient quantities by this factor (e.g. 2 to double).",
    )
    parser.add_argument(
        "--servings",
        type=float,
        default=None,
        help="Scale to this many servings (uses the recipe's metadata.json servings as the base).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print ingredients without adding to Reminders.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable DEBUG-level logging.",
    )
    args = parser.parse_args()

    if args.scale is not None and args.servings is not None:
        parser.error("Use either --scale or --servings, not both.")

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
        logging.debug("Verbose logging enabled.")

    data_dir = args.data_dir.expanduser().resolve()
    entries = load_recipe_entries(data_dir)
    logging.debug("Found %d parsed recipe(s) in %s", len(entries), data_dir)

    if not entries:
        logging.error("No parsed recipes found in %s/recipes-formatted/", data_dir)
        logging.error("Parse some recipes first with run_docker.sh or parse_recipe.py.")
        return 1

    slug = pick_recipe(entries)
    if not slug:
        print("No recipe selected.")
        return 0
    logging.debug("Selected recipe '%s'.", slug)

    from groceries.import_groceries import (
        add_to_reminders,
        parse_ingredients_json,
        resolve_ingredients_file,
        resolve_scale_factor,
    )

    try:
        ingredients_path = resolve_ingredients_file(slug, None, data_dir)
        scale_factor = resolve_scale_factor(ingredients_path, args.scale, args.servings)
        items = parse_ingredients_json(ingredients_path, scale_factor=scale_factor)
        logging.info("Found %d ingredient(s) in '%s'.", len(items), slug)
        add_to_reminders(
            items,
            list_name=args.list,
            dry_run=args.dry_run,
        )
        return 0
    except (FileNotFoundError, ValueError, OSError, RuntimeError) as exc:
        logging.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
