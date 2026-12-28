"""Live view of, and pushes into, the macOS "Groceries" Reminders list.

Reminders is the single source of truth for the shopping list — every
endpoint here talks straight to the Reminders app via AppleScript (see
groceries/reminders.py), with no separate database of list state.
"""

from fastapi import APIRouter, HTTPException

from server.config import DATA_DIR
from server.schemas import (
    AdHocRequest,
    AdHocResponse,
    CompleteRequest,
    GroceriesPushRequest,
    GroceriesPushResponse,
    ReminderIdRequest,
    ReminderOut,
)

from groceries.reminders import (
    DEFAULT_LIST_NAME,
    add_ad_hoc_item,
    complete_reminder,
    delete_reminder,
    list_reminders,
)
from groceries.import_groceries import (
    add_to_reminders,
    aggregated_items,
    parse_ingredients_json,
    resolve_ingredients_file,
    resolve_scale_factor,
)

router = APIRouter(prefix="/api/groceries", tags=["groceries"])


@router.get("/list", response_model=list[ReminderOut])
def get_groceries_list(list_name: str = DEFAULT_LIST_NAME):
    try:
        reminders = list_reminders(list_name=list_name)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return [ReminderOut(id=r.id, name=r.name, body=r.body, completed=r.completed) for r in reminders]


@router.post("/push", response_model=GroceriesPushResponse)
def push_to_groceries(payload: GroceriesPushRequest):
    if not payload.slugs:
        raise HTTPException(status_code=400, detail="At least one recipe slug is required.")

    list_name = payload.list_name or DEFAULT_LIST_NAME

    try:
        if len(payload.slugs) == 1:
            slug = payload.slugs[0]
            ingredients_path = resolve_ingredients_file(slug, None, DATA_DIR.parent)
            scale_factor = resolve_scale_factor(ingredients_path, payload.scale, payload.servings)
            items = parse_ingredients_json(
                ingredients_path,
                include_optional=payload.include_optional,
                recipe_name=slug,
                scale_factor=scale_factor,
            )
        else:
            paths = [resolve_ingredients_file(slug, None, DATA_DIR.parent) for slug in payload.slugs]
            items = aggregated_items(
                paths, payload.slugs, payload.include_optional, payload.scale, payload.servings
            )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))

    try:
        added = add_to_reminders(items, list_name=list_name, dry_run=False)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    return GroceriesPushResponse(
        added=added,
        skipped=len(items) - added,
        items=[item.name for item in items],
    )


@router.post("/complete")
def set_reminder_completed(payload: CompleteRequest):
    # Reminder ids can contain "://" (e.g. "x-apple-reminder://<uuid>"), which
    # doesn't survive being embedded as a URL path segment — percent-encoded
    # slashes get decoded back to literal "/" somewhere in the browser/proxy
    # chain and split into extra path segments. The id travels in the JSON
    # body instead, where it's just an opaque string.
    list_name = payload.list_name or DEFAULT_LIST_NAME
    try:
        complete_reminder(payload.id, completed=payload.completed, list_name=list_name)
    except RuntimeError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"ok": True}


@router.post("/remove")
def remove_reminder(payload: ReminderIdRequest):
    list_name = payload.list_name or DEFAULT_LIST_NAME
    try:
        delete_reminder(payload.id, list_name=list_name)
    except RuntimeError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"ok": True}


@router.post("/adhoc", response_model=AdHocResponse)
def add_ad_hoc(payload: AdHocRequest):
    list_name = payload.list_name or DEFAULT_LIST_NAME
    try:
        new_id = add_ad_hoc_item(payload.name, note=payload.note, list_name=list_name)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return AdHocResponse(id=new_id)
