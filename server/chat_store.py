"""Per-session persistence for the recipe chat scratchpad.

Each session is one JSON file under data/scratch/ (already covered by the
project-wide `data` entry in .gitignore) — no database needed for a single
local user. A session holds the raw Anthropic message history (so a
synthetic tool_result can be appended after a tool call, keeping the
transcript valid for the next turn) plus the current structured draft
recipe, in the same shape RecipeStructure/ParsedRecipe use.
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from server.config import SCRATCH_DIR

EMPTY_DRAFT: Dict[str, Any] = {
    "recipe_name_slug": "",
    "title": "",
    "servings": "",
    "prep_time": "",
    "cook_time": "",
    "cuisine": "",
    "tags": [],
    "ingredients": [],
    "steps": "",
}


def _session_path(session_id: str) -> Path:
    # session_id is always a uuid4 hex string we generated ourselves — never
    # taken from client input directly into a filesystem path unvalidated.
    if not session_id or "/" in session_id or ".." in session_id:
        raise ValueError("Invalid session id.")
    return SCRATCH_DIR / f"{session_id}.json"


def create_session(seed: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    session_id = uuid.uuid4().hex
    draft = dict(EMPTY_DRAFT)
    if seed:
        draft.update(seed)
    session = {
        "session_id": session_id,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "messages": [],
        "draft": draft,
    }
    save_session(session)
    return session


def load_session(session_id: str) -> Optional[Dict[str, Any]]:
    path = _session_path(session_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        logging.warning("Could not read chat session %s: %s", session_id, e)
        return None


def save_session(session: Dict[str, Any]) -> None:
    path = _session_path(session["session_id"])
    path.write_text(json.dumps(session, indent=2, ensure_ascii=False), encoding="utf-8")


def delete_session(session_id: str) -> None:
    path = _session_path(session_id)
    if path.exists():
        path.unlink()


def append_turn(session_id: str, user_message: Dict[str, Any], assistant_message: Dict[str, Any],
                 draft: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    session = load_session(session_id)
    if session is None:
        raise FileNotFoundError(f"No chat session '{session_id}'.")
    session["messages"].append(user_message)
    session["messages"].append(assistant_message)
    if draft is not None:
        session["draft"] = draft
    save_session(session)
    return session
