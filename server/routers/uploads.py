"""Upload a new recipe (file or URL) and parse it in the background.

USE_ANTHROPIC=true runs the parse in-process (no Docker needed, since the
chat scratchpad already requires ANTHROPIC_API_KEY). USE_ANTHROPIC=false
shells out to run_docker.sh, exactly like the CLI does today, passing the
resolved slug explicitly so the result is deterministic.
"""

import logging
import os
import subprocess
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile

from server import jobs
from server.config import DATA_DIR, REPO_ROOT, UPLOADS_DIR
from server.schemas import JobStatus, UploadResponse

from processing.parse_recipe import is_url, load_recipe_source, parse_with_llm, slugify, write_recipe_output

router = APIRouter(prefix="/api/recipes", tags=["uploads"])


def _use_anthropic() -> bool:
    return os.environ.get("USE_ANTHROPIC", "").strip().lower() in ("1", "true", "yes")


def _recipe_exists(slug: str) -> bool:
    # The filesystem, not index.json, is the source of truth for existence —
    # the catalog can be stale or missing entirely.
    return (DATA_DIR / slug / "ingredients.json").exists()


def _resolve_slug(requested: Optional[str], fallback: str) -> str:
    base = slugify(requested) if requested else slugify(fallback)
    if not _recipe_exists(base):
        return base
    n = 2
    while _recipe_exists(f"{base}-{n}"):
        n += 1
    return f"{base}-{n}"


def _run_parse_job(job_id: str, source: str, name: Optional[str], instructions: Optional[str]) -> None:
    jobs.update_job(job_id, status="running")
    try:
        if _use_anthropic():
            loaded = load_recipe_source(source)
            if loaded.get("preparsed") is not None:
                parsed = loaded["preparsed"]
            elif loaded.get("text"):
                parsed = parse_with_llm(text=loaded["text"], custom_instructions=instructions)
            else:
                parsed = parse_with_llm(images=loaded.get("images"), custom_instructions=instructions)
            if parsed.is_empty:
                raise RuntimeError("The parser could not extract a recipe from this input.")
            final_slug = _resolve_slug(name, parsed.slug or "unnamed-recipe")
            write_recipe_output(str(DATA_DIR), final_slug, parsed, source=source)
        else:
            fallback = "unnamed-recipe" if is_url(source) else Path(source).stem
            final_slug = _resolve_slug(name, fallback)
            cmd = [str(REPO_ROOT / "run_docker.sh"), source, final_slug]
            if instructions:
                cmd += ["--instructions", instructions]
            result = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=1800)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-2000:] or "run_docker.sh failed")
        jobs.update_job(job_id, status="done", slug=final_slug)
    except Exception as e:
        logging.exception("Parse job %s failed", job_id)
        jobs.update_job(job_id, status="error", error=str(e))


@router.post("/upload", response_model=UploadResponse, status_code=202)
async def upload_recipe(
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(None),
    url: Optional[str] = Form(None),
    name: Optional[str] = Form(None),
    instructions: Optional[str] = Form(None),
):
    if not file and not url:
        raise HTTPException(status_code=400, detail="Provide a file or a url.")

    job = jobs.create_job()

    if url:
        source = url
    else:
        job_dir = UPLOADS_DIR / job.id
        job_dir.mkdir(parents=True, exist_ok=True)
        dest = job_dir / file.filename
        dest.write_bytes(await file.read())
        source = str(dest)

    background_tasks.add_task(_run_parse_job, job.id, source, name, instructions)
    return UploadResponse(job_id=job.id)


@router.get("/upload/{job_id}", response_model=JobStatus)
def get_upload_status(job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return JobStatus(id=job.id, status=job.status, slug=job.slug, error=job.error)
