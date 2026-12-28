# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project does

Parses recipe files (PDF, image) or URLs into structured markdown (ingredients + steps) using a local LLM via Ollama, then optionally pushes ingredients into the macOS Reminders app (syncs to iOS) and/or publishes the processed output to a shared iCloud Drive folder.

The code is split into these sections:
- **`processing/`** — generating structured recipes from input (`parse_recipe.py`, `batch_parse_recipes.py`, `sync_to_icloud.py`), maintaining the recipe catalog (`recipe_index.py`), searching it (`search_recipes.py`), and parsing/scaling quantities (`quantity.py`).
- **`groceries/`** — selecting processed recipes and adding ingredients to the grocery list (`import_groceries.py`, `pick_recipe.py`), macOS Reminders access (`reminders.py`), and merging several recipes into one shopping list (`aggregate.py`).
- **`server/`** — FastAPI backend for the local web UI (see "Web UI" below).
- **`frontend/`** — React + Vite SPA for the local web UI.

`processing/` and `groceries/` are Python packages (each has `__init__.py`). Scripts use absolute imports (e.g. `from groceries.import_groceries import ...`) and insert the repo root onto `sys.path` so they also work when run as plain scripts (`python3 processing/parse_recipe.py`).

## Web UI

A locally-hosted web UI (`server/` + `frontend/`) sits on top of the same CLI pipeline and data store, for day-to-day use without remembering CLI flags:

```bash
./run_web.sh          # starts both the backend (:8000) and frontend dev server (:5173) together
# or separately:
make web-backend       # python3 -m uvicorn server.main:app --reload --port 8000
make web-frontend       # cd frontend && npm run dev
```

Open http://localhost:5173 (dev) — Vite proxies `/api/*` to the backend. Requires `npm install` in `frontend/` once, and the same `.venv`/`requirements.txt` + `requirements-web.txt` (`pip install -r requirements-web.txt`) on the host.

- **`server/main.py`** — FastAPI app; mounts `server/routers/{recipes,groceries,chat,uploads}.py`. Runs natively on the Mac host (never in Docker) — required for `osascript`/Reminders access, exactly like `groceries/import_groceries.py` and `processing/sync_to_icloud.py` already do.
- **`server/config.py`** — `DATA_DIR`/`SCRATCH_DIR`/`UPLOADS_DIR` as absolute paths. Every route goes through these rather than a relative string, since `write_recipe_output` silently misbehaves with a relative `data_dir` depending on CWD.
- **Recipes** (`server/routers/recipes.py`) — read-only catalog/search/detail/scale-preview, wrapping `processing/recipe_index.py`, `processing/search_recipes.py`, `processing/quantity.py`.
- **Groceries** (`server/routers/groceries.py`) — live view of, and pushes into, the "Groceries" Reminders list. Reminders is the single source of truth; nothing is cached. Backed by `groceries/reminders.py` (new shared AppleScript module: `list_reminders`, `complete_reminder`, `delete_reminder`, `add_ad_hoc_item`, plus the `_run_osascript`/`_applescript_escape`/`verify_list_exists`/`get_existing_reminder_names` helpers `groceries/import_groceries.py` also uses).
- **Chat scratchpad** (`server/routers/chat.py`, `server/chat_store.py`) — chat with Claude to draft a recipe; the draft recipe is kept structured via a `update_draft_recipe` tool sharing `RecipeStructure`'s schema. Sessions persist as `data/scratch/<id>.json`. Publishing calls the same `write_recipe_output()` the CLI parser uses, with a slug-collision guard (409 + suggested alternatives) that the CLI itself doesn't have.
- **Uploads** (`server/routers/uploads.py`, `server/jobs.py`) — parse a new recipe (file/URL) from the browser. `USE_ANTHROPIC=true` parses in-process (no Docker); `USE_ANTHROPIC=false` shells out to `run_docker.sh` like the CLI does. Job status is a plain in-memory dict (single local user, no queue needed).

Tests: `tests/test_reminders.py`, `tests/test_server_*.py` — the osascript and Anthropic boundaries are always mocked; nothing in the automated suite touches your real Reminders list or spends real API calls.

## Common commands

```bash
# Parse a single recipe via Docker (recommended)
./run_docker.sh /path/to/recipe.pdf [recipe-slug] [--groceries] [--sync] [--overwrite]

# Parse all files in data/recipes-unformatted/ via Docker
python3 processing/batch_parse_recipes.py [--dry-run] [--fail-fast] [--groceries] [--sync] [--overwrite]

# Parse natively (requires local Ollama at localhost:11434)
export OLLAMA_HOST=http://localhost:11434
python3 processing/parse_recipe.py /path/to/recipe.pdf --name my-slug [--import-groceries] [--overwrite]

# Publish a processed recipe to the shared iCloud folder (macOS host, no Docker)
python3 processing/sync_to_icloud.py <recipe-slug>          # needs RECIPE_ICLOUD_DIR or --icloud-dir
python3 processing/sync_to_icloud.py --all --dry-run
python3 processing/sync_to_icloud.py <slug> --icloud-dir "~/Library/Mobile Documents/com~apple~CloudDocs/Recipes"

# Interactive recipe search + import to Reminders (uses fzf if installed, else text fallback)
python3 groceries/pick_recipe.py [--dry-run] [--list <name>] [--scale N | --servings N]

# Search parsed recipes by title / ingredients / tags (reads the index)
python3 processing/search_recipes.py chicken spinach

# Rebuild the recipe catalog (data/recipes-formatted/index.json) from scratch
python3 processing/recipe_index.py

# Import ingredients into Reminders only (macOS host, no Docker)
python3 groceries/import_groceries.py <recipe-slug>
python3 groceries/import_groceries.py <slug-a> <slug-b> ...     # merge multiple recipes into one list
python3 groceries/import_groceries.py --file data/recipes-formatted/<slug>/ingredients.md
python3 groceries/import_groceries.py <slug> --dry-run [--scale 2 | --servings 8]

# Docker maintenance
docker compose down          # stop background services
make docker-cleanup          # full teardown: containers, volumes, images
```

## Architecture

**Parse pipeline** (`processing/parse_recipe.py`):
1. `load_recipe_source()` — loads input as images (PDF→PNG pages via PyMuPDF, or raw image bytes) or text (URL HTML via trafilatura/BeautifulSoup; document files like `.docx`/`.odt`/`.rtf`/`.epub`/`.html` are converted to markdown via `convert_with_pandoc`, which shells out to the `pandoc` binary). URLs with schema.org JSON-LD Recipe data skip the LLM entirely (`recipe_from_json_ld`).
2. `parse_with_llm()` — sends images or text to Ollama (or the Anthropic API when `USE_ANTHROPIC=true`); response is structured via `RecipeStructure` (Pydantic). All extraction paths (LLM, Claude, JSON-LD) return a `ParsedRecipe` dataclass carrying ingredients/steps plus metadata (`title`, `servings`, `prep_time`, `cook_time`, `cuisine`, `tags`).
3. `write_recipe_output()` — writes `data/recipes-formatted/<slug>/ingredients.json`, `steps.md`, and `metadata.json`, then refreshes the catalog via `recipe_index.update_index()`.

**Recipe catalog & search** (`processing/recipe_index.py`, `processing/search_recipes.py`):
- `recipe_index.py` builds `data/recipes-formatted/index.json` — one entry per recipe (metadata + ingredient names). Updated incrementally after each parse; rebuild with the CLI. Legacy recipes lacking `metadata.json` are backfilled (title from slug).
- `search_recipes.search()` matches whitespace-separated terms (AND) across title/slug/cuisine/tags/ingredient names; `pick_recipe.py` loads the index so fzf and the text fallback search by content, not just filename.

**Quantities & scaling** (`processing/quantity.py`):
- `parse_quantity()` handles integers, decimals, fractions (`1/2`), mixed (`1 1/2`), unicode (`½`, `1½`), and ranges (`2-3`, `2 to 3`); unparseable text ("to taste") is left untouched.
- `scale_quantity()` / `Quantity.scaled()` multiply amounts; `format_amount()` renders decimals back to clean fractions. Unit text is preserved verbatim (no auto-pluralization).

**Multi-recipe aggregation** (`groceries/aggregate.py`):
- `aggregate()` merges ingredient dicts from several recipes by case-insensitive name; `combine_quantities()` sums compatible units (`1 cup` + `1/2 cup` → `1 1/2 cup`) and lists incompatible/unparseable ones with ` + `. `import_groceries.py` uses this when given multiple slugs.

**iCloud publish** (`processing/sync_to_icloud.py`):
- Runs on the **Mac host only** — iCloud Drive is not mounted in Docker.
- One-way push: copies `ingredients.json` + `steps.md` from `data/recipes-formatted/<slug>/` to `<RECIPE_ICLOUD_DIR>/<slug>/`. Destination comes from `--icloud-dir` or the `RECIPE_ICLOUD_DIR` env var (no default).

**Grocery import** (`groceries/import_groceries.py`):
- Runs on the **Mac host only** — uses `osascript` to drive the Reminders app via AppleScript. Cannot run inside Docker.
- `parse_ingredients_json()` reads the structured ingredients and builds Reminders titles (`name (quantity)`) with the recipe/section in the note body; `--scale`/`--servings` scale quantities first (`resolve_scale_factor()` reads base servings from `metadata.json`).
- `add_to_reminders()` batches all items into a single AppleScript block, skipping items already present.

**Docker split**: Parsing runs in a container (`recipe-manager-app` service in docker-compose.yml, entrypoint `processing/parse_recipe.py`) alongside an `ollama` service. The `run_docker.sh` script handles model pulling, volume mounts, and post-parse grocery import / iCloud sync on the Mac host (`--groceries`, `--sync`).

**Name resolution**: Recipe slug priority is `--name` CLI arg → `RECIPE_NAME` env var → LLM-inferred `recipe_name_slug` field.

**Overwrite guard**: `parse_recipe.py` refuses to parse into a slug that already has output (`recipe_output_exists()`, checked once eagerly for an explicit `--name`/`RECIPE_NAME` before the LLM call, and again against the resolved slug before `write_recipe_output()`) unless `--overwrite` is passed. `run_docker.sh` and `batch_parse_recipes.py` forward `--overwrite` through to the parser the same way they forward `--groceries`/`--sync`. This guard is CLI-only — `write_recipe_output()` itself stays an unconditional writer, since `server/routers/chat.py` and `server/routers/uploads.py` each layer their own collision policy on top of it (409 + explicit overwrite for chat publish; silent slug-suffixing for uploads).

## Configuration

`.env` in project root (required for Docker mode):
```env
OLLAMA_HOST=http://ollama:11434   # use http://localhost:11434 for native
OLLAMA_MODEL=qwen2.5vl:3b        # vision model (default)
OLLAMA_TEXT_MODEL=qwen2.5:3b     # optional: text-only model for HTML pages
RECIPE_ICLOUD_DIR=~/Library/Mobile Documents/com~apple~CloudDocs/Recipes  # optional: iCloud publish target for sync_to_icloud.py / --sync
```

## Data layout

```
data/
├── recipes-unformatted/   # source PDFs, images, etc. (input for batch_parse_recipes.py)
└── recipes-formatted/
    ├── index.json         # generated catalog of all recipes (recipe_index.py)
    └── <slug>/
        ├── ingredients.json
        ├── steps.md
        └── metadata.json  # title, servings, prep/cook time, cuisine, tags, source, parsed_at
```

`.txt` and `.md` files are passed as plain text directly to the LLM (no vision model). Document formats in `PANDOC_EXTENSIONS` (`.docx`, `.odt`, `.rtf`, `.epub`, `.html`/`.htm`, `.rst`, `.org`, `.tex`, `.textile`, `.fb2`, `.docbook`) are converted to markdown via the `pandoc` binary and then sent as text (no vision model). PDF and images are rendered as PNG pages via PyMuPDF before sending to the vision model.

`pandoc` must be on PATH for the document formats above (`brew install pandoc` on the Mac host; it is installed in the Docker image). If it is missing, `convert_with_pandoc` raises a clear error.

## macOS Reminders setup

The Reminders list must be named **Groceries** exactly (or pass `--list`). On first use, macOS will prompt for Automation permission — grant it under System Settings → Privacy & Security → Automation for your terminal app.
