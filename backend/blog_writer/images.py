"""Image planning, image generation, placeholder replacement, and article output."""

from __future__ import annotations

import os
import re
import logging
from io import BytesIO
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from PIL import Image
from config import ENABLE_ARTICLE_IMAGES, GEMINI_IMAGE_MODEL

from .clients import llm
from .structured import invoke_structured
from .trace import event, operation
from .models import GlobalImagePlan, State
from .section_markdown import append_cited_sources
from .paths import (
    atomic_write_bytes,
    atomic_write_text,
    blog_images_dir,
    blog_run_dir,
    project_relative,
)
from .prompt import (
    DECIDE_IMAGES_SYSTEM_PROMPT,
    IMAGE_GENERATION_SUFFIX,
    IMAGE_PLANNING_USER_INSTRUCTION,
)

_PLACEHOLDER_RE = re.compile(r"\[\[IMAGE_[123]\]\]")


def _normalized_markdown(markdown: str) -> str:
    """Normalize whitespace before comparing markdown with placeholders removed."""
    return re.sub(r"\s+", " ", markdown).strip()


def validate_image_plan(merged_markdown: str, image_plan: GlobalImagePlan) -> None:
    """Ensure the image planner only inserts declared placeholders."""
    placeholders = [image.placeholder for image in image_plan.images]
    filenames = [image.filename.casefold() for image in image_plan.images]
    if len(placeholders) != len(set(placeholders)):
        raise ValueError("Image plan contains duplicate placeholders.")
    if len(filenames) != len(set(filenames)):
        raise ValueError("Image plan contains duplicate filenames.")

    found_placeholders = _PLACEHOLDER_RE.findall(image_plan.md_with_placeholders)
    if sorted(found_placeholders) != sorted(placeholders):
        raise ValueError(
            "Image placeholders in Markdown must match the declared image specifications."
        )
    if any(image_plan.md_with_placeholders.count(value) != 1 for value in placeholders):
        raise ValueError("Each image placeholder must appear exactly once.")

    without_placeholders = _PLACEHOLDER_RE.sub("", image_plan.md_with_placeholders)
    if _normalized_markdown(without_placeholders) != _normalized_markdown(merged_markdown):
        raise ValueError("Image planning changed article content instead of only adding placeholders.")


def decide_images(state: State) -> dict:
    """Ask whether images are useful and return placeholder-enhanced markdown."""
    merged_md = state["merged_md"]
    if not ENABLE_ARTICLE_IMAGES:
        event("image planning skipped: disabled in config")
        return {"md_with_placeholders": merged_md, "image_specs": []}
    plan = state["plan"]
    if plan is None:
        raise ValueError("Cannot plan images without an approved blog plan.")

    try:
        image_plan = invoke_structured(llm, GlobalImagePlan,
            [
                SystemMessage(content=DECIDE_IMAGES_SYSTEM_PROMPT),
                HumanMessage(
                    content=(
                        f"Blog kind: {plan.blog_kind}\n"
                        f"Topic: {state['topic']}\n\n"
                        f"{IMAGE_PLANNING_USER_INSTRUCTION}\n\n"
                        f"{merged_md}"
                    )
                ),
            ]
        )
        validate_image_plan(merged_md, image_plan)
    except Exception as error:
        # Image planning should not block the article if the markdown was changed.
        event(f"Image planning skipped: {type(error).__name__}", level=logging.WARNING)
        return {
            "md_with_placeholders": merged_md,
            "image_specs": [],
            "image_errors": ["Image planning failed."],
        }

    return {
        "md_with_placeholders": image_plan.md_with_placeholders,
        "image_specs": [image.model_dump() for image in image_plan.images],
    }


def _gemini_generate_image_bytes(
    prompt: str,
    size: str,
    quality: str,
) -> bytes:
    """Generate one PNG image with Gemini and return its raw bytes."""
    from google import genai
    from google.genai import types

    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY is not set.")

    http_options = types.HttpOptions(
        timeout=60_000,
        retry_options=types.HttpRetryOptions(
            attempts=3,
            initial_delay=1.0,
            max_delay=8.0,
            exp_base=2.0,
            jitter=0.2,
            http_status_codes=[408, 500, 502, 503, 504],
        ),
    )
    client = genai.Client(api_key=api_key, http_options=http_options)
    generation_prompt = (
        f"{prompt}\n\nCanvas size: {size}. Output quality: {quality}. "
        f"{IMAGE_GENERATION_SUFFIX}"
    )
    response = client.models.generate_content(
        model=GEMINI_IMAGE_MODEL,
        contents=generation_prompt,
        config=types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            safety_settings=[
                types.SafetySetting(
                    category="HARM_CATEGORY_DANGEROUS_CONTENT",
                    threshold="BLOCK_ONLY_HIGH",
                )
            ],
        ),
    )

    parts = getattr(response, "parts", None)
    if not parts and getattr(response, "candidates", None):
        try:
            parts = response.candidates[0].content.parts
        except (AttributeError, IndexError, TypeError):
            parts = None

    if not parts:
        raise RuntimeError("No image content returned (safety, quota, or SDK response).")

    for part in parts:
        inline = getattr(part, "inline_data", None)
        if inline and getattr(inline, "data", None):
            with Image.open(BytesIO(inline.data), formats=["PNG", "JPEG", "WEBP"]) as image:
                image.load()
                if image.format == "PNG":
                    return inline.data
                output = BytesIO()
                image.convert("RGBA").save(output, format="PNG")
                return output.getvalue()

    raise RuntimeError("No inline image bytes found in the Gemini response.")


def _save_article(markdown: str, article_dir: Path, state: State) -> dict[str, str]:
    """Append sources last, then persist the same Markdown returned to the UI."""
    final = append_cited_sources(markdown, state.get("evidence", []))
    article_path = article_dir / "article.md"
    atomic_write_text(article_path, final)
    return {"artifact_path": project_relative(article_path), "final": final}


def generate_and_place_images(state: State) -> dict:
    """Generate planned images, replace placeholders, and save final markdown."""
    plan = state["plan"]
    if plan is None:
        raise ValueError("Cannot generate images without an approved blog plan.")

    blog_id = state.get("blog_id", "")
    version = state.get("article_version_id")
    article_dir = blog_run_dir(blog_id)
    if version:
        article_dir /= version
    markdown = state.get("md_with_placeholders") or state["merged_md"]
    image_specs = state.get("image_specs", []) or []

    if not image_specs:
        return _save_article(markdown, article_dir, state)

    images_dir = blog_images_dir(plan.blog_title, blog_id)
    if version:
        images_dir /= version
    images_dir.mkdir(parents=True, exist_ok=True)
    image_errors: list[str] = []

    for spec in image_specs:
        placeholder = spec["placeholder"]
        filename = Path(spec["filename"]).name
        output_path = images_dir / filename

        if not output_path.exists():
            try:
                with operation(f"image Gemini/{GEMINI_IMAGE_MODEL} | {filename}"):
                    image_bytes = _gemini_generate_image_bytes(spec["prompt"], spec["size"], spec["quality"])
                atomic_write_bytes(output_path, image_bytes)
            except Exception as error:
                message = f"Could not generate {filename} ({type(error).__name__})."
                image_errors.append(message)
                event(message, level=logging.WARNING)
                markdown = markdown.replace(placeholder, "")
                if getattr(error, "code", None) == 429:
                    event("image quota reached; skipping remaining images", level=logging.WARNING)
                    for remaining in image_specs:
                        markdown = markdown.replace(remaining["placeholder"], "")
                    break
                continue

        image_path = project_relative(output_path)
        image_markdown = f"![{spec['alt']}]({image_path})\n*{spec['caption']}*"
        markdown = markdown.replace(placeholder, image_markdown)

    return {
        **_save_article(markdown, article_dir, state),
        "image_errors": image_errors,
    }
