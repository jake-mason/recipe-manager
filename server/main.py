"""FastAPI app entry point for the recipe-manager web UI.

Run with: python3 -m uvicorn server.main:app --reload --port 8000
(module form, not the bare `uvicorn` console script, so Python puts the
repo root on sys.path and `processing`/`groceries` imports resolve exactly
as they do for every other script in this repo.)
"""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from server.config import REPO_ROOT
from server.routers import chat, groceries, recipes, uploads

app = FastAPI(title="Recipe Manager")

app.include_router(recipes.router)
app.include_router(groceries.router)
app.include_router(chat.router)
app.include_router(uploads.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


_frontend_dist = REPO_ROOT / "frontend" / "dist"
if _frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")
