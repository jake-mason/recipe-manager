"""Shared configuration for the web backend.

Every route that touches recipe data must go through DATA_DIR (an absolute
path) rather than a relative string. `write_recipe_output` in
processing/parse_recipe.py does `Path(os.getcwd()) / data_dir / final_name`,
and Path.__truediv__ silently discards the left side if the right side is
already absolute — so passing an absolute DATA_DIR keeps behavior correct
regardless of uvicorn's launch directory, and passing a relative one would
write recipes into whatever the current working directory happens to be.
"""

from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env")

DATA_DIR = REPO_ROOT / "data" / "recipes-formatted"
SCRATCH_DIR = REPO_ROOT / "data" / "scratch"
UPLOADS_DIR = REPO_ROOT / "data" / ".uploads"

DATA_DIR.mkdir(parents=True, exist_ok=True)
SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
