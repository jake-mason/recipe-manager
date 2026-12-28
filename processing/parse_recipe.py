import argparse
import json
import logging
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

import mimetypes
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field as dc_field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import base64

import fitz  # PyMuPDF
try:
    import ollama
except ImportError:
    if os.getenv("USE_ANTHROPIC"):
        logging.warning("Could not import ollama, but that is fine since you specified USE_ANTHROPIC=true")
    else:
        logging.debug("ollama import failed and USE_ANTHROPIC is not set.")

import requests
import trafilatura
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field
from dotenv import load_dotenv

# Allow running as a plain script (python processing/parse_recipe.py) while still
# resolving sibling packages like `groceries` via absolute imports.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from processing import cache

load_dotenv()


MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024

# Document formats pandoc can convert to markdown text for the text-only LLM path.
# (PDF and images go through the vision path instead; .txt/.md are read directly.)
PANDOC_EXTENSIONS = {
    ".docx",
    ".odt",
    ".rtf",
    ".epub",
    ".html",
    ".htm",
    ".rst",
    ".org",
    ".tex",
    ".textile",
    ".fb2",
    ".docbook",
}
FETCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/pdf,image/*,*/*;q=0.8",
}

class Ingredient(BaseModel):
    name: str = Field(description="Base ingredient name, normalized (e.g., 'potato', 'chicken breast', 'olive oil')")
    quantity: str = Field(default="", description="Amount and unit as one string (e.g., '2 lbs', '1/2 cup', '3 cloves', 'to taste'). Empty string if unspecified.")
    prep_note: str = Field(default="", description="Preparation instruction for this ingredient (e.g., 'diced', 'finely chopped', 'room temperature'). Empty string if none.")
    section: str = Field(default="", description="Ingredient group/section header if the recipe groups ingredients (e.g., 'sauce', 'marinade'). Empty string if ungrouped.")
    optional: bool = Field(default=False, description="True if the recipe explicitly marks this ingredient as optional.")


class RecipeStructure(BaseModel):
    recipe_name_slug: str = Field(description="A concise, URL-friendly, all-lowercase name for this recipe (e.g., 'tuscan-chicken'). Max 4 words.")
    title: str = Field(default="", description="Human-readable recipe title (e.g., 'Tuscan Chicken'). Empty string if unknown.")
    servings: str = Field(default="", description="Yield/servings as written (e.g., '4', '4-6 servings', '12 muffins'). Empty string if unspecified.")
    prep_time: str = Field(default="", description="Preparation time as written (e.g., '15 minutes'). Empty string if unspecified.")
    cook_time: str = Field(default="", description="Cooking time as written (e.g., '30 minutes', '1 hour'). Empty string if unspecified.")
    cuisine: str = Field(default="", description="Cuisine or category if evident (e.g., 'Italian', 'dessert'). Empty string if unclear.")
    tags: List[str] = Field(default_factory=list, description="A few short lowercase keyword tags (e.g., ['vegetarian', 'one-pot', 'weeknight']). Empty list if none apply.")
    ingredients: List[Ingredient] = Field(description="Structured list of ingredients.")
    steps: str = Field(description="The full markdown text for the steps/instructions section")


@dataclass
class ParsedRecipe:
    """The structured result of parsing one recipe, independent of backend."""
    slug: str
    ingredients: List[Ingredient] = dc_field(default_factory=list)
    steps: str = ""
    title: str = ""
    servings: str = ""
    prep_time: str = ""
    cook_time: str = ""
    cuisine: str = ""
    tags: List[str] = dc_field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.slug or (not self.ingredients and not self.steps)

    def metadata(self) -> Dict[str, Any]:
        """Non-ingredient/step metadata fields, for metadata.json and the index.

        ``title`` is returned as extracted (possibly empty); callers decide the
        display fallback so the output folder name can win over the LLM slug.
        """
        return {
            "slug": self.slug,
            "title": self.title,
            "servings": self.servings,
            "prep_time": self.prep_time,
            "cook_time": self.cook_time,
            "cuisine": self.cuisine,
            "tags": list(self.tags),
        }


# Small words kept lowercase when title-casing a slug (e.g. "shrimp-and-grits" -> "Shrimp and Grits").
_TITLE_LOWERCASE_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "in",
                         "nor", "of", "on", "or", "so", "the", "to", "up", "yet"}


def humanize_slug(slug: str) -> str:
    """Turn a recipe slug into a display title ('tuscan-chicken' -> 'Tuscan Chicken')."""
    words = slug.replace("-", " ").split()
    return " ".join(
        w if (i > 0 and w in _TITLE_LOWERCASE_WORDS) else w.capitalize()
        for i, w in enumerate(words)
    )


def _parsed_recipe_from_dict(data: Dict[str, Any]) -> ParsedRecipe:
    """Build a ParsedRecipe from a raw LLM/JSON output dict matching RecipeStructure."""
    ingredients = [Ingredient(**i) for i in data.get("ingredients", [])]
    return ParsedRecipe(
        slug=data.get("recipe_name_slug") or "unknown-recipe",
        ingredients=ingredients,
        steps=data.get("steps", "") or "",
        title=data.get("title", "") or "",
        servings=data.get("servings", "") or "",
        prep_time=data.get("prep_time", "") or "",
        cook_time=data.get("cook_time", "") or "",
        cuisine=data.get("cuisine", "") or "",
        tags=list(data.get("tags") or []),
    )


def _recipe_to_cache_payload(parsed: ParsedRecipe) -> Dict[str, Any]:
    """Serialize a ParsedRecipe to the dict shape `_parsed_recipe_from_dict` reads back."""
    return {
        "recipe_name_slug": parsed.slug,
        "ingredients": [i.model_dump() for i in parsed.ingredients],
        "steps": parsed.steps,
        "title": parsed.title,
        "servings": parsed.servings,
        "prep_time": parsed.prep_time,
        "cook_time": parsed.cook_time,
        "cuisine": parsed.cuisine,
        "tags": list(parsed.tags),
    }


def is_url(source: str) -> bool:
    try:
        parsed = urlparse(source.strip())
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def slugify(name: str) -> str:
    slug = name.lower().strip()
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    slug = re.sub(r"-+", "-", slug).strip("-")
    words = [w for w in slug.split("-") if w][:4]
    return "-".join(words) if words else "unknown-recipe"


def fetch_url(url: str) -> Tuple[bytes, str]:
    """Download a URL; returns body bytes and a MIME type hint."""
    logging.info("Fetching URL: %s", url)
    response = requests.get(
        url,
        headers=FETCH_HEADERS,
        timeout=60,
        allow_redirects=True,
        stream=True,
    )
    response.raise_for_status()

    content_type = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    chunks = []
    size = 0
    for chunk in response.iter_content(chunk_size=65536):
        if not chunk:
            continue
        size += len(chunk)
        if size > MAX_DOWNLOAD_BYTES:
            raise ValueError(f"Response exceeds {MAX_DOWNLOAD_BYTES} byte limit.")
        chunks.append(chunk)

    body = b"".join(chunks)
    if not body:
        raise ValueError("URL returned an empty response.")

    if not content_type:
        content_type = mimetypes.guess_type(response.url)[0] or ""

    logging.info("Downloaded %d bytes (%s)", len(body), content_type or "unknown type")
    return body, content_type


def get_images_from_bytes(data: bytes, mime_hint: str = "", name_hint: str = "") -> List[bytes]:
    """Convert PDF bytes or raw image bytes into PNG page images for the vision model."""
    images = []
    lower_name = name_hint.lower()
    is_pdf = (
        mime_hint == "application/pdf"
        or lower_name.endswith(".pdf")
        or data[:4] == b"%PDF"
    )

    if is_pdf:
        try:
            logging.info("Converting PDF to images...")
            doc = fitz.open(stream=data, filetype="pdf")
            for page in doc:
                pix = page.get_pixmap(dpi=150)
                images.append(pix.tobytes("png"))
            doc.close()
            logging.info("Rendered %d page(s) from PDF.", len(images))
        except Exception as e:
            logging.error("Error reading PDF: %s", e)
    else:
        logging.debug("Treating %d bytes as a single raw image.", len(data))
        images.append(data)

    return images


def get_images_from_file(file_path: Path) -> List[bytes]:
    file_str = str(file_path)
    mime_type, _ = mimetypes.guess_type(file_str)
    with open(file_str, "rb") as f:
        data = f.read()
    return get_images_from_bytes(data, mime_hint=mime_type or "", name_hint=file_str)


def convert_with_pandoc(file_path: Path) -> str:
    """Convert a document (docx, odt, rtf, epub, html, etc.) to markdown text via pandoc.

    Requires the `pandoc` binary on PATH. Raises ValueError if pandoc is missing,
    the conversion fails, or the result is empty.
    """
    if shutil.which("pandoc") is None:
        raise ValueError(
            "pandoc is required to read this file format but was not found on PATH. "
            "Install it (e.g. `brew install pandoc` or `apt-get install pandoc`)."
        )

    logging.info("Converting %s to markdown via pandoc...", file_path.name)
    try:
        result = subprocess.run(
            ["pandoc", "--to", "gfm", "--wrap", "none", str(file_path)],
            capture_output=True,
            text=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired as e:
        raise ValueError(f"pandoc timed out converting '{file_path}'.") from e

    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        raise ValueError(f"pandoc failed to convert '{file_path}': {stderr}")

    text = (result.stdout or "").strip()
    if not text:
        raise ValueError(f"pandoc produced no text for '{file_path}'.")

    logging.info("pandoc produced %d characters of markdown.", len(text))
    return text


def _recipe_objects_from_json_ld(data: Any) -> List[Dict[str, Any]]:
    """Collect schema.org Recipe dicts from JSON-LD payloads."""
    recipes = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            node_type = node.get("@type", "")
            types = node_type if isinstance(node_type, list) else [node_type]
            if any(str(t).lower() == "recipe" for t in types):
                recipes.append(node)
            for key in ("@graph", "mainEntity", "itemListElement"):
                if key in node:
                    walk(node[key])

    walk(data)
    return recipes


def extract_json_ld_recipe(html: str) -> Optional[Dict[str, Any]]:
    """Return the first schema.org Recipe object found in JSON-LD script tags."""
    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        recipes = _recipe_objects_from_json_ld(data)
        if recipes:
            return recipes[0]
    return None


def _instruction_lines(instructions: Any) -> List[str]:
    lines = []
    if isinstance(instructions, str):
        return [instructions.strip()] if instructions.strip() else []
    if isinstance(instructions, list):
        for item in instructions:
            if isinstance(item, str):
                if item.strip():
                    lines.append(item.strip())
            elif isinstance(item, dict):
                text = item.get("text") or item.get("name") or ""
                if isinstance(text, str) and text.strip():
                    lines.append(text.strip())
    return lines


def _iso_duration_to_human(value: Any) -> str:
    """Convert an ISO-8601 duration (e.g. 'PT1H30M') to '1 hour 30 minutes'.

    Returns non-ISO strings unchanged and empty input as ''.
    """
    if not value:
        return ""
    text = str(value).strip()
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", text)
    if not match:
        return text  # already human-readable
    days, hours, minutes, _seconds = match.groups()
    parts = []
    for amount, unit in ((days, "day"), (hours, "hour"), (minutes, "minute")):
        if amount and int(amount) > 0:
            n = int(amount)
            parts.append(f"{n} {unit}{'s' if n != 1 else ''}")
    return " ".join(parts)


def _json_ld_scalar(value: Any) -> str:
    """Coerce a JSON-LD field (str / list / dict with 'name') to a flat string."""
    if not value:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return ", ".join(_json_ld_scalar(v) for v in value if _json_ld_scalar(v))
    if isinstance(value, dict):
        return _json_ld_scalar(value.get("name") or "")
    return str(value).strip()


def _json_ld_tags(recipe: Dict[str, Any]) -> List[str]:
    tags: List[str] = []
    for key in ("keywords", "recipeCategory", "suitableForDiet"):
        raw = recipe.get(key)
        if isinstance(raw, str):
            tags.extend(t.strip() for t in raw.split(","))
        elif isinstance(raw, list):
            tags.extend(_json_ld_scalar(t) for t in raw)
    # Normalize: lowercase, dedupe, drop blanks/URLs (schema.org diet entries are URLs).
    seen = set()
    out = []
    for tag in tags:
        norm = tag.strip().lower().rsplit("/", 1)[-1]
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def recipe_from_json_ld(recipe: Dict[str, Any]) -> ParsedRecipe:
    """Format a schema.org Recipe dict into a ParsedRecipe."""
    name = recipe.get("name") or recipe.get("headline") or "unknown-recipe"
    slug = slugify(str(name))

    raw_ingredients = recipe.get("recipeIngredient") or recipe.get("ingredients") or []
    if isinstance(raw_ingredients, str):
        raw_lines = [line.strip() for line in raw_ingredients.splitlines() if line.strip()]
    else:
        raw_lines = [str(i).strip() for i in raw_ingredients if str(i).strip()]

    # JSON-LD strings are already human-readable (e.g. "1 cup flour, sifted") — store as-is in name.
    ingredients = [Ingredient(name=line) for line in raw_lines]

    instructions = recipe.get("recipeInstructions") or []
    step_lines = _instruction_lines(instructions)
    steps_md = "\n".join(f"{i}. {line}" for i, line in enumerate(step_lines, 1)) if step_lines else ""

    title = recipe.get("name") or recipe.get("headline") or ""
    return ParsedRecipe(
        slug=slug,
        ingredients=ingredients,
        steps=steps_md,
        title=_json_ld_scalar(title),
        servings=_json_ld_scalar(recipe.get("recipeYield")),
        prep_time=_iso_duration_to_human(recipe.get("prepTime")),
        cook_time=_iso_duration_to_human(recipe.get("cookTime")),
        cuisine=_json_ld_scalar(recipe.get("recipeCuisine")),
        tags=_json_ld_tags(recipe),
    )


def extract_html_text(html: str, url: str) -> str:
    """Extract main text from an HTML recipe / print page."""
    downloaded = trafilatura.extract(
        html,
        url=url,
        include_comments=False,
        include_tables=True,
        favor_precision=True,
    )
    if downloaded and downloaded.strip():
        return downloaded.strip()

    soup = BeautifulSoup(html, "html.parser")
    for selector in (
        "article",
        "[class*='recipe']",
        "[class*='wprm-recipe']",
        "[id*='recipe']",
        "main",
    ):
        node = soup.select_one(selector)
        if node:
            text = node.get_text("\n", strip=True)
            if len(text) > 200:
                return text

    body = soup.body or soup
    return body.get_text("\n", strip=True)


def load_recipe_source(source: str) -> Dict[str, Any]:
    """
    Load a recipe from a local path or URL.
    Returns dict with keys: images (list), text (optional), preparsed (optional tuple).
    """
    if is_url(source):
        body, content_type = fetch_url(source)
        path_hint = urlparse(source).path

        if content_type.startswith("image/") or path_hint.lower().endswith(
            (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic")
        ):
            return {"images": get_images_from_bytes(body, mime_hint=content_type, name_hint=path_hint)}

        if content_type == "application/pdf" or path_hint.lower().endswith(".pdf"):
            return {"images": get_images_from_bytes(body, mime_hint=content_type, name_hint=path_hint)}

        html = body.decode("utf-8", errors="replace")
        recipe = extract_json_ld_recipe(html)
        if recipe:
            logging.info("Found schema.org Recipe JSON-LD; using structured data.")
            parsed = recipe_from_json_ld(recipe)
            if parsed.ingredients or parsed.steps:
                logging.debug(
                    "JSON-LD yielded slug=%s, %d ingredient(s), %d step char(s).",
                    parsed.slug, len(parsed.ingredients), len(parsed.steps),
                )
                return {"images": [], "text": None, "preparsed": parsed}
            logging.debug("JSON-LD Recipe had no usable ingredients/steps; falling back to text extraction.")

        text = extract_html_text(html, source)
        if not text or len(text) < 80:
            raise ValueError("Could not extract enough text from the recipe page.")
        logging.info("Extracted %d characters of text from HTML.", len(text))
        return {"images": [], "text": text}

    input_path = Path(source)
    if not input_path.exists():
        raise FileNotFoundError(f"Input '{source}' does not exist.")

    suffix = input_path.suffix.lower()

    if suffix in (".txt", ".md"):
        text = input_path.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            raise ValueError(f"File '{source}' is empty.")
        return {"images": [], "text": text}

    if suffix in PANDOC_EXTENSIONS:
        return {"images": [], "text": convert_with_pandoc(input_path)}

    return {"images": get_images_from_file(input_path), "text": None}


def _ollama_client():
    ollama_host = os.environ.get("OLLAMA_HOST")
    if not ollama_host:
        raise ValueError(
            "OLLAMA_HOST environment variable not found. Please ensure it is set (e.g., in .env)."
        )
    return ollama.Client(host=ollama_host)


def _use_anthropic() -> bool:
    val = os.environ.get("USE_ANTHROPIC", "").strip().lower()
    return val in ("1", "true", "yes")


def _build_prompt(base_prompt: str, custom_instructions: Optional[str]) -> str:
    if not custom_instructions or not custom_instructions.strip():
        return base_prompt
    modification_block = (
        f"\nMODIFICATIONS: Apply the following changes to the recipe as you extract it "
        f"(swap ingredients, adjust quantities, rename, etc.):\n{custom_instructions.strip()}\n"
    )
    # Insert before the final "Return the final output" line so the schema instruction stays last.
    marker = "Return the final output"
    idx = base_prompt.find(marker)
    if idx != -1:
        return base_prompt[:idx] + modification_block + base_prompt[idx:]
    return base_prompt + modification_block


def parse_with_llm(
    images: Optional[List[bytes]] = None,
    text: Optional[str] = None,
    model_name: Optional[str] = None,
    custom_instructions: Optional[str] = None,
) -> ParsedRecipe:
    """Extract recipe fields from images and/or page text.

    Dispatches to the Anthropic API when USE_ANTHROPIC=true, otherwise uses Ollama.
    Results are cached on disk keyed by a hash of the input, so identical inputs
    skip the (often paid) LLM call entirely.
    """
    if not images and not text:
        logging.error("No images or text to process.")
        return ParsedRecipe(slug="")

    use_anthropic = _use_anthropic()
    backend = "anthropic" if use_anthropic else "ollama"
    if use_anthropic:
        model_id = model_name or os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    else:
        text_model = os.environ.get("OLLAMA_TEXT_MODEL")
        vision_model = model_name or os.environ.get("OLLAMA_MODEL", "qwen2.5vl:3b")
        model_id = vision_model if images else (text_model or vision_model)

    base_prompt = _IMAGE_PROMPT if images else _TEXT_PROMPT
    prompt = _build_prompt(base_prompt, custom_instructions)
    cache_key = cache.compute_key(
        images=images,
        text=text,
        backend=backend,
        model_id=model_id,
        prompt=prompt,
        schema=json.dumps(RecipeStructure.model_json_schema(), sort_keys=True),
    )

    cached = cache.load(cache_key)
    if cached is not None:
        parsed = _parsed_recipe_from_dict(cached)
        logging.info(
            "Cache hit (%s): reusing %d ingredient(s) for slug=%s; skipping LLM call.",
            cache_key[:12], len(parsed.ingredients), parsed.slug,
        )
        return parsed

    if use_anthropic:
        parsed = parse_with_claude(images=images, text=text, model_name=model_id, prompt=prompt)
    else:
        parsed = _parse_with_ollama(images=images, text=text, model_id=model_id, prompt=prompt)

    if not parsed.is_empty:
        cache.store(cache_key, _recipe_to_cache_payload(parsed))
    return parsed


def _parse_with_ollama(
    images: Optional[List[bytes]],
    text: Optional[str],
    model_id: str,
    prompt: Optional[str] = None,
) -> ParsedRecipe:
    image_prompt = prompt or _IMAGE_PROMPT
    text_prompt = prompt or _TEXT_PROMPT
    if images:
        message: Dict[str, Any] = {"role": "user", "content": image_prompt, "images": images}
        log_label = "document images"
    else:
        message = {"role": "user", "content": text_prompt + (text or "")}
        log_label = "page text"

    try:
        client = _ollama_client()
        logging.info("Sending %s to Ollama for extraction (%s)...", log_label, model_id)
        response = client.chat(
            model=model_id,
            messages=[message],
            format=RecipeStructure.model_json_schema(),
            options={"temperature": 0.1},
        )

        result_json = response.message.content
        parsed = _parsed_recipe_from_dict(json.loads(result_json))
        logging.info(
            "Ollama extracted slug=%s, %d ingredient(s), %d step char(s).",
            parsed.slug, len(parsed.ingredients), len(parsed.steps),
        )
        return parsed

    except Exception as e:
        logging.error("Error communicating with Ollama: %s", e)
        return ParsedRecipe(slug="")


_INGREDIENT_FORMAT = """
For each ingredient extract:
- name: the base ingredient, normalized (e.g., "potato", "chicken breast", "olive oil")
- quantity: amount and unit as one string (e.g., "2 lbs", "1/2 cup", "3 cloves", "to taste"). Empty string if unspecified.
- prep_note: preparation instruction for this ingredient (e.g., "diced", "finely chopped", "room temperature"). Empty string if none.
- section: group/section header if the recipe clusters ingredients under headings (e.g., "sauce", "marinade"). Empty string if ungrouped.
- optional: true only if the recipe explicitly marks this ingredient as optional.

Do not write "juice of one lemon" — instead name="lemon", quantity="1", prep_note="juiced"."""

_METADATA_FORMAT = """Also extract recipe metadata when present (leave blank/empty if not stated — do not invent):
- title: the human-readable recipe name
- servings: yield as written (e.g., "4 servings", "12 muffins")
- prep_time / cook_time: as written (e.g., "15 minutes", "1 hour")
- cuisine: cuisine or category if evident (e.g., "Italian", "dessert")
- tags: a few short lowercase keyword tags (e.g., "vegetarian", "one-pot", "weeknight")"""

_IMAGE_PROMPT = f"""You are an expert recipe parser. I have provided you with images of a recipe document.
Extract the recipe into the required fields:
1. A concise, URL-friendly, all-lowercase slug for this recipe (e.g., "tuscan-chicken"). Max 4 words.
2. A structured list of ingredients.
3. The preparation steps / instructions.
{_INGREDIENT_FORMAT}
{_METADATA_FORMAT}
Format the steps section preserving the original detail and structure using markdown.
Return the final output exactly as requested by the schema. Do not add conversational text."""

_TEXT_PROMPT = f"""You are an expert recipe parser. I have provided the text of a recipe web page.
Extract the recipe into the required fields:
1. A concise, URL-friendly, all-lowercase slug for this recipe (e.g., "tuscan-chicken"). Max 4 words.
2. A structured list of ingredients.
3. The preparation steps / instructions.
{_INGREDIENT_FORMAT}
{_METADATA_FORMAT}
Format the steps section preserving the original detail and structure using markdown.
Ignore navigation, ads, comments, and other non-recipe content.
Return the final output exactly as requested by the schema. Do not add conversational text.

Recipe page text:
---
"""

_EXTRACT_RECIPE_TOOL = {
    "name": "extract_recipe",
    "description": "Extract structured recipe data from the provided content.",
    "input_schema": RecipeStructure.model_json_schema(),
}


def parse_with_claude(
    images: Optional[List[bytes]] = None,
    text: Optional[str] = None,
    model_name: Optional[str] = None,
    prompt: Optional[str] = None,
) -> ParsedRecipe:
    """Extract recipe fields using the Anthropic API with forced tool_use for structured output."""
    try:
        import anthropic
    except ImportError:
        logging.error("anthropic package not installed. Run: pip install anthropic")
        return ParsedRecipe(slug="")

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        logging.error("ANTHROPIC_API_KEY not set.")
        return ParsedRecipe(slug="")

    model = model_name or os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    client = anthropic.Anthropic(api_key=api_key)

    image_prompt = prompt or _IMAGE_PROMPT
    text_prompt = prompt or _TEXT_PROMPT
    if images:
        content: List[Any] = []
        for img_bytes in images:
            if img_bytes[:2] == b"\xff\xd8":
                media_type = "image/jpeg"
            elif img_bytes[:4] == b"\x89PNG":
                media_type = "image/png"
            elif img_bytes[:6] in (b"GIF87a", b"GIF89a"):
                media_type = "image/gif"
            elif img_bytes[:4] == b"RIFF" and img_bytes[8:12] == b"WEBP":
                media_type = "image/webp"
            else:
                media_type = "image/png"
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": base64.standard_b64encode(img_bytes).decode("utf-8"),
                },
            })
        content.append({"type": "text", "text": image_prompt})
        log_label = "document images"
    else:
        content = [{"type": "text", "text": text_prompt + (text or "")}]
        log_label = "page text"

    try:
        logging.info("Sending %s to Claude for extraction (%s)...", log_label, model)
        response = client.messages.create(
            model=model,
            max_tokens=4096,
            tools=[_EXTRACT_RECIPE_TOOL],
            tool_choice={"type": "tool", "name": "extract_recipe"},
            messages=[{"role": "user", "content": content}],
        )

        tool_use_block = next(
            (block for block in response.content if block.type == "tool_use"),
            None,
        )
        if not tool_use_block:
            logging.error("Claude did not return a tool_use block.")
            return ParsedRecipe(slug="")

        parsed = _parsed_recipe_from_dict(tool_use_block.input)
        logging.info(
            "Claude extracted slug=%s, %d ingredient(s), %d step char(s).",
            parsed.slug, len(parsed.ingredients), len(parsed.steps),
        )
        return parsed

    except Exception as e:
        logging.error("Error communicating with Anthropic API: %s", e)
        return ParsedRecipe(slug="")


def build_metadata(final_name: str, parsed: ParsedRecipe, source: str = "") -> Dict[str, Any]:
    """Assemble the metadata.json payload for a parsed recipe."""
    meta = parsed.metadata()
    meta["slug"] = final_name
    if not meta.get("title"):
        meta["title"] = humanize_slug(final_name)
    meta["source"] = source
    meta["parsed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta["ingredient_count"] = len(parsed.ingredients)
    return meta


def recipe_output_exists(data_dir: str, slug: str) -> bool:
    """Whether a recipe has already been parsed to <data_dir>/<slug>/ (used to guard --overwrite)."""
    return (Path(os.getcwd()) / data_dir / slug / "ingredients.json").exists()


def write_recipe_output(
    data_dir: str,
    final_name: str,
    parsed: ParsedRecipe,
    source: str = "",
) -> Tuple[Path, Path, Path]:
    recipe_dir = Path(os.getcwd()) / data_dir / final_name
    recipe_dir.mkdir(parents=True, exist_ok=True)

    ingredients_file = recipe_dir / "ingredients.json"
    steps_file = recipe_dir / "steps.md"
    metadata_file = recipe_dir / "metadata.json"

    with open(ingredients_file, "w", encoding="utf-8") as f:
        json.dump([i.model_dump() for i in parsed.ingredients], f, indent=2, ensure_ascii=False)

    with open(steps_file, "w", encoding="utf-8") as f:
        f.write("# Steps\n\n")
        f.write(parsed.steps if parsed.steps else "No steps/instructions found.\n")

    with open(metadata_file, "w", encoding="utf-8") as f:
        json.dump(build_metadata(final_name, parsed, source), f, indent=2, ensure_ascii=False)

    # Refresh the recipe catalog so the picker/search see this recipe immediately.
    try:
        from processing.recipe_index import update_index
        update_index(recipe_dir.parent, final_name)
    except Exception as e:  # indexing is best-effort; never fail a parse over it
        logging.warning("Could not update recipe index: %s", e)

    return ingredients_file, steps_file, metadata_file


def main():
    parser = argparse.ArgumentParser(
        description="Parse a recipe document or URL into ingredients and steps using a local or cloud LLM."
    )
    parser.add_argument(
        "input_source",
        help="Path to a recipe file (PDF, image) or http(s) URL (e.g. a print-friendly recipe page)",
    )
    parser.add_argument(
        "--name",
        required=False,
        help="Optional name of the recipe. If omitted, the LLM or page metadata will suggest one.",
    )
    parser.add_argument(
        "--data-dir",
        default="data/recipes-formatted",
        help="Base directory for output (default: data/recipes-formatted)",
    )

    default_model = os.environ.get("OLLAMA_MODEL", "qwen2.5vl:3b")
    parser.add_argument(
        "--model",
        default=None,
        help=(
            "Override the extraction model. If unset, defaults to OLLAMA_MODEL "
            f"({default_model}) for Ollama, or ANTHROPIC_MODEL for the Anthropic backend."
        ),
    )
    parser.add_argument(
        "--use-anthropic",
        action="store_true",
        default=_use_anthropic(),
        help="Use the Anthropic API instead of local Ollama (requires ANTHROPIC_API_KEY; also set via USE_ANTHROPIC=true).",
    )
    parser.add_argument(
        "--instructions",
        default=None,
        metavar="TEXT",
        help=(
            "Custom modifications to apply while parsing, e.g. "
            "'swap chicken for tofu' or 'make it gluten-free'. "
            "Ignored when the recipe is read directly from structured JSON-LD data (no LLM call)."
        ),
    )
    parser.add_argument(
        "--import-groceries",
        action="store_true",
        help="After parsing, import ingredients into macOS Reminders (Groceries list). macOS only.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite an existing recipe with the same slug. By default, parsing refuses if the output directory already exists.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable DEBUG-level logging.",
    )

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
        logging.debug("Verbose logging enabled.")

    if args.use_anthropic:
        os.environ["USE_ANTHROPIC"] = "true"
        logging.debug("Using Anthropic API backend.")

    env_name = os.environ.get("RECIPE_NAME")
    requested_name = args.name or env_name
    if requested_name and not args.overwrite and recipe_output_exists(args.data_dir, requested_name):
        logging.error(
            "Recipe '%s' already exists in %s. Pass --overwrite to replace it.",
            requested_name, Path(args.data_dir) / requested_name,
        )
        return 1

    try:
        loaded = load_recipe_source(args.input_source)
    except (FileNotFoundError, ValueError, requests.RequestException) as e:
        logging.error("%s", e)
        return

    logging.info("Parsing recipe: %s", args.input_source)

    if loaded.get("preparsed"):
        if args.instructions:
            logging.warning(
                "--instructions ignored: recipe was read from structured JSON-LD data (no LLM call)."
            )
        parsed = loaded["preparsed"]
    elif loaded.get("text"):
        parsed = parse_with_llm(
            text=loaded["text"], model_name=args.model, custom_instructions=args.instructions
        )
    else:
        images = loaded.get("images") or []
        if not images:
            logging.error("Failed to load document imagery. Aborting.")
            return
        parsed = parse_with_llm(
            images=images, model_name=args.model, custom_instructions=args.instructions
        )

    final_name = requested_name or parsed.slug
    if not final_name:
        final_name = "unnamed-recipe"
    logging.debug(
        "Resolved recipe name '%s' (--name=%s, RECIPE_NAME=%s, inferred=%s).",
        final_name, args.name, env_name, parsed.slug,
    )

    if not args.overwrite and recipe_output_exists(args.data_dir, final_name):
        logging.error(
            "Recipe '%s' already exists in %s. Pass --overwrite to replace it.",
            final_name, Path(args.data_dir) / final_name,
        )
        return 1

    ingredients_file, steps_file, metadata_file = write_recipe_output(
        args.data_dir, final_name, parsed, source=args.input_source
    )

    logging.info("Success! Wrote structured recipe files to:")
    logging.info("  - %s", ingredients_file)
    logging.info("  - %s", steps_file)
    logging.info("  - %s", metadata_file)

    if args.import_groceries:
        if sys.platform != "darwin":
            logging.warning("--import-groceries is only supported on macOS; skipping.")
        else:
            from groceries.import_groceries import add_to_reminders, parse_ingredients_json

            items = parse_ingredients_json(ingredients_file, recipe_name=final_name)
            add_to_reminders(items)


if __name__ == "__main__":
    raise SystemExit(main())
