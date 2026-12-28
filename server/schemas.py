"""Pydantic request/response models for the web API."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class RecipeSummary(BaseModel):
    slug: str
    title: str = ""
    servings: str = ""
    prep_time: str = ""
    cook_time: str = ""
    cuisine: str = ""
    tags: List[str] = []
    source: str = ""
    parsed_at: str = ""
    ingredient_count: int = 0
    ingredient_names: List[str] = []


class RecipeDetail(BaseModel):
    slug: str
    title: str = ""
    servings: str = ""
    prep_time: str = ""
    cook_time: str = ""
    cuisine: str = ""
    tags: List[str] = []
    source: str = ""
    parsed_at: str = ""
    ingredients: List[Dict[str, Any]] = []
    steps: str = ""


class ScaledIngredient(BaseModel):
    name: str
    quantity: str = ""
    prep_note: str = ""
    section: str = ""
    optional: bool = False


class ScaleResponse(BaseModel):
    factor: float
    ingredients: List[ScaledIngredient]


class RecipeUpdateRequest(BaseModel):
    title: str = ""
    servings: str = ""
    prep_time: str = ""
    cook_time: str = ""
    cuisine: str = ""
    tags: List[str] = []
    ingredients: List[ScaledIngredient] = []
    steps: str = ""


class ReminderOut(BaseModel):
    id: str
    name: str
    body: str = ""
    completed: bool = False


class GroceriesPushRequest(BaseModel):
    slugs: List[str]
    scale: Optional[float] = None
    servings: Optional[float] = None
    include_optional: bool = False
    list_name: Optional[str] = None


class GroceriesPushResponse(BaseModel):
    added: int
    skipped: int
    items: List[str]


class CompleteRequest(BaseModel):
    id: str
    completed: bool = True
    list_name: Optional[str] = None


class ReminderIdRequest(BaseModel):
    id: str
    list_name: Optional[str] = None


class AdHocRequest(BaseModel):
    name: str
    note: str = ""
    list_name: Optional[str] = None


class AdHocResponse(BaseModel):
    id: str


class ChatSessionCreateRequest(BaseModel):
    seed_slug: Optional[str] = None


class ChatSessionOut(BaseModel):
    session_id: str
    created_at: str
    messages: List[Dict[str, Any]]
    draft: Dict[str, Any]


class ChatMessageRequest(BaseModel):
    message: str


class PublishRequest(BaseModel):
    slug: Optional[str] = None
    overwrite: bool = False


class PublishResponse(BaseModel):
    slug: str


class PublishConflict(BaseModel):
    conflict_slug: str
    suggestions: List[str]


class UploadUrlRequest(BaseModel):
    url: str
    name: Optional[str] = None
    instructions: Optional[str] = None


class UploadResponse(BaseModel):
    job_id: str


class JobStatus(BaseModel):
    id: str
    status: str
    slug: Optional[str] = None
    error: Optional[str] = None
