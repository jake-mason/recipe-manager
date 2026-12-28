"""Recipe scratchpad: chat with Claude to draft a recipe, then publish it.

The draft recipe is kept in sync with the conversation via a Claude tool
(`update_draft_recipe`) that shares its schema with RecipeStructure — the
same structure processing/parse_recipe.py extracts from images/text — so
publishing is just handing that same shape to write_recipe_output.
"""

import json
import logging
import os
from typing import Any, AsyncIterator, Dict, Optional

import anthropic
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from server import chat_store
from server.config import DATA_DIR
from server.schemas import (
    ChatMessageRequest,
    ChatSessionCreateRequest,
    ChatSessionOut,
    PublishRequest,
    PublishResponse,
)

from processing.parse_recipe import (
    RecipeStructure,
    _parsed_recipe_from_dict,
    slugify,
    write_recipe_output,
)

router = APIRouter(prefix="/api/chat", tags=["chat"])

SYSTEM_PROMPT = """You are a friendly recipe development assistant helping the user \
draft a recipe interactively in a scratchpad.

Chat naturally about ingredients, techniques, and steps. Whenever the user agrees to \
a concrete change to the recipe (adding, removing, or adjusting an ingredient, \
quantity, step, or metadata like title/servings/tags), call the `update_draft_recipe` \
tool with the COMPLETE current recipe, not just the change — the call replaces the \
whole draft. Always follow a tool call with a short, friendly confirmation of what \
changed. Keep ingredient entries clean: base name in `name`, amount+unit as one \
string in `quantity`, any prep instruction in `prep_note`, ingredient grouping in \
`section` if relevant, `optional` set appropriately, and `steps` as markdown."""

UPDATE_DRAFT_TOOL = {
    "name": "update_draft_recipe",
    "description": (
        "Replace the current draft recipe with the complete, updated recipe. "
        "Always pass the full recipe, not just the changed fields."
    ),
    "input_schema": RecipeStructure.model_json_schema(),
}


def _recipe_exists(slug: str) -> bool:
    # The filesystem, not index.json, is the source of truth for existence —
    # the catalog can be stale or missing entirely.
    return (DATA_DIR / slug / "ingredients.json").exists()


def _get_client() -> anthropic.AsyncAnthropic:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise HTTPException(status_code=400, detail="ANTHROPIC_API_KEY is not configured.")
    return anthropic.AsyncAnthropic(api_key=api_key)


def _seed_from_recipe(slug: str) -> Optional[Dict[str, Any]]:
    recipe_dir = DATA_DIR / slug
    ingredients_path = recipe_dir / "ingredients.json"
    if not ingredients_path.exists():
        return None

    ingredients = json.loads(ingredients_path.read_text(encoding="utf-8"))

    steps_path = recipe_dir / "steps.md"
    steps_text = steps_path.read_text(encoding="utf-8") if steps_path.exists() else ""
    steps_body = steps_text
    if steps_body.startswith("# Steps"):
        _, _, rest = steps_body.partition("\n\n")
        steps_body = rest

    metadata: Dict[str, Any] = {}
    metadata_path = recipe_dir / "metadata.json"
    if metadata_path.exists():
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            logging.warning("Could not read metadata for '%s': %s", slug, e)

    return {
        "recipe_name_slug": slug,
        "title": metadata.get("title", ""),
        "servings": metadata.get("servings", ""),
        "prep_time": metadata.get("prep_time", ""),
        "cook_time": metadata.get("cook_time", ""),
        "cuisine": metadata.get("cuisine", ""),
        "tags": metadata.get("tags", []),
        "ingredients": ingredients,
        "steps": steps_body,
    }


@router.post("/sessions", response_model=ChatSessionOut)
def create_chat_session(payload: ChatSessionCreateRequest):
    seed = _seed_from_recipe(payload.seed_slug) if payload.seed_slug else None
    if payload.seed_slug and seed is None:
        raise HTTPException(status_code=404, detail=f"No recipe found for '{payload.seed_slug}'.")
    session = chat_store.create_session(seed=seed)
    return session


@router.get("/sessions/{session_id}", response_model=ChatSessionOut)
def get_chat_session(session_id: str):
    session = chat_store.load_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    return session


@router.delete("/sessions/{session_id}")
def discard_chat_session(session_id: str):
    chat_store.delete_session(session_id)
    return {"ok": True}


@router.post("/sessions/{session_id}/message")
async def send_chat_message(session_id: str, payload: ChatMessageRequest):
    session = chat_store.load_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Chat session not found.")

    client = _get_client()
    model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")

    user_message = {"role": "user", "content": [{"type": "text", "text": payload.message}]}
    outgoing_messages = session["messages"] + [user_message]

    async def event_stream() -> AsyncIterator[str]:
        try:
            async with client.messages.stream(
                model=model,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                tools=[UPDATE_DRAFT_TOOL],
                tool_choice={"type": "auto"},
                messages=outgoing_messages,
            ) as stream:
                async for event in stream:
                    if event.type == "content_block_delta" and event.delta.type == "text_delta":
                        yield f"data: {json.dumps({'type': 'text', 'text': event.delta.text})}\n\n"
                final_message = await stream.get_final_message()
        except anthropic.APIError as e:
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
            return

        assistant_blocks = [block.model_dump() for block in final_message.content]
        assistant_message = {"role": "assistant", "content": assistant_blocks}
        new_messages = outgoing_messages + [assistant_message]

        new_draft = session["draft"]
        tool_use_blocks = [b for b in final_message.content if b.type == "tool_use"]
        if tool_use_blocks:
            tool_result_content = []
            for block in tool_use_blocks:
                if block.name == "update_draft_recipe":
                    new_draft = block.input
                tool_result_content.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": "Draft updated.",
                })
            new_messages.append({"role": "user", "content": tool_result_content})

        session["messages"] = new_messages
        session["draft"] = new_draft
        chat_store.save_session(session)

        yield f"data: {json.dumps({'type': 'draft', 'draft': new_draft})}\n\n"
        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/sessions/{session_id}/publish", response_model=PublishResponse)
def publish_chat_session(session_id: str, payload: PublishRequest):
    session = chat_store.load_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Chat session not found.")

    draft = session["draft"]
    try:
        parsed = _parsed_recipe_from_dict(draft)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Draft is not a valid recipe: {e}")

    requested_slug = payload.slug or parsed.slug or "unnamed-recipe"
    final_slug = slugify(requested_slug)

    if _recipe_exists(final_slug) and not payload.overwrite:
        suggestions = []
        n = 2
        while len(suggestions) < 3:
            candidate = f"{final_slug}-{n}"
            if not _recipe_exists(candidate):
                suggestions.append(candidate)
            n += 1
        raise HTTPException(
            status_code=409,
            detail={"conflict_slug": final_slug, "suggestions": suggestions},
        )

    write_recipe_output(str(DATA_DIR), final_slug, parsed, source=f"chat:{session_id}")
    return PublishResponse(slug=final_slug)
