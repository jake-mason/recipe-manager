# Recipe Manager

Parses recipe photos, PDFs, text files, and URLs into structured data (ingredients + steps) using an LLM — Ollama locally, or Claude — then pushes ingredients into the **Groceries** list in macOS Reminders (syncs to iOS via iCloud). A local web UI wraps the same pipeline for day-to-day use: browsing/editing recipes, a live two-way Groceries view, drag-and-drop shopping list building, and a chat-based recipe scratchpad.

## Prerequisites

- **Docker** + **Docker Compose** (for parsing)
- **macOS**, with a Reminders list named exactly **Groceries** (for grocery sync)
- **Node.js + npm** (web UI only) — `brew install node`
- **Anthropic API key** (web UI chat scratchpad, or `USE_ANTHROPIC=true` parsing)
- **fzf** (optional) — live-filter search for `groceries/pick_recipe.py`
- **pandoc** (optional) — for `.docx`/`.rtf`/`.epub`/`.html`/etc. input; already in the Docker image

## Quick start

**Web UI** (recommended for day-to-day use):

```bash
pip install -r requirements.txt -r requirements-web.txt
cd frontend && npm install && cd ..
./run_web.sh   # backend on :8000, frontend on :5173 — open http://localhost:5173
```

**CLI** (parsing new recipes, batch jobs, scripting):

```bash
cp .env_sample .env   # fill in OLLAMA_HOST, etc.
docker compose build
./run_docker.sh /path/to/recipe.pdf my-recipe --groceries
```

Output lands in `data/recipes-formatted/my-recipe/` (`ingredients.json`, `steps.md`, `metadata.json`).

## Common commands

```bash
./run_docker.sh <file_or_url> [slug] [--groceries] [--sync] [--overwrite]        # parse one recipe (Docker)
python3 processing/batch_parse_recipes.py [--groceries] [--sync] [--overwrite]   # parse everything in data/recipes-unformatted/
python3 groceries/pick_recipe.py                                    # interactive search + import to Reminders
python3 groceries/import_groceries.py <slug> [<slug>...] [--scale N | --servings N]
python3 processing/search_recipes.py <query>
python3 processing/sync_to_icloud.py <slug> | --all
docker compose down            # stop background services
make docker-cleanup             # full teardown
```

## Configuration

Create a `.env` file in the project root:

| Variable | Purpose |
|---|---|
| `OLLAMA_HOST` | `http://ollama:11434` in Docker, `http://localhost:11434` native |
| `OLLAMA_MODEL` / `OLLAMA_TEXT_MODEL` | vision / text model tags |
| `USE_ANTHROPIC`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | parse via Claude instead of Ollama; required for the web UI's chat scratchpad |
| `RECIPE_ICLOUD_DIR` | destination folder for `sync_to_icloud.py` / `--sync` |

## Project layout

- **`processing/`** — parsing (`parse_recipe.py`), catalog/search (`recipe_index.py`, `search_recipes.py`), quantity scaling (`quantity.py`), iCloud publish (`sync_to_icloud.py`)
- **`groceries/`** — Reminders import (`import_groceries.py`), AppleScript access (`reminders.py`), multi-recipe merging (`aggregate.py`), interactive picker (`pick_recipe.py`)
- **`server/`** + **`frontend/`** — local web UI (FastAPI + React), on top of the same data store
- **`data/recipes-formatted/<slug>/`** — one recipe's `ingredients.json`, `steps.md`, `metadata.json`; `index.json` is the generated catalog

## macOS Reminders setup

Create a Reminders list named **Groceries** exactly (or pass `--list`/use a different name in the web UI). First use triggers a one-time macOS **Automation** permission prompt for whichever process is asking (Terminal, iTerm, or the web UI's backend) — grant it under **System Settings → Privacy & Security → Automation**.

## Troubleshooting

| Issue | Fix |
|---|---|
| Hangs after parsing, or Groceries panel errors | Automation permission dialog is waiting — it can hide behind other windows; click **Allow** |
| Parser can't reach Ollama | In Docker, `OLLAMA_HOST` must be `http://ollama:11434`, not `localhost` |
| `--groceries` / web UI push can't find a recipe | Pass the slug explicitly |
| Web UI chat says the API key isn't configured | Set `ANTHROPIC_API_KEY` in `.env`, restart the backend |
| `./run_web.sh` fails immediately | Run `pip install -r requirements-web.txt` and `npm install` in `frontend/` at least once |
