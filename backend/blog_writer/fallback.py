"""Gemini backup for text requests after retryable Groq failures."""

import json
import os

from google import genai
from google.genai import types
from groq import APIConnectionError, InternalServerError, RateLimitError
from langchain_core.messages import SystemMessage

import config
from .prompt import STRUCTURED_RETRY_PROMPT
from .section_markdown import has_section_body, section_parser
from .trace import operation, model_task

TRANSIENT_GROQ_ERRORS = (APIConnectionError, InternalServerError, RateLimitError)


class EmptyTextError(ValueError):
    """A generation returned no usable text."""


def gemini_text(messages, schema=None):
    """Preserve system instructions separately from topic and evidence data."""
    with operation(f"use backup model Gemini ({config.GEMINI_TEXT_FALLBACK_MODEL}) to {model_task(schema) if schema else 'write the section'}"):
        return _gemini_response(messages, schema)


def _gemini_response(messages, schema):
    instructions = [m.content for m in messages if isinstance(m, SystemMessage)]
    contents = [m.content for m in messages if not isinstance(m, SystemMessage)]
    if schema is not None:
        instructions.append(STRUCTURED_RETRY_PROMPT + json.dumps(schema.model_json_schema()))
    with genai.Client(api_key=os.environ["GOOGLE_API_KEY"], http_options=types.HttpOptions(
        timeout=60000, retry_options=types.HttpRetryOptions(attempts=1),
    )) as client:
        response = client.models.generate_content(
            model=config.GEMINI_TEXT_FALLBACK_MODEL, contents=contents,
            config=types.GenerateContentConfig(system_instruction="\n".join(instructions),
                response_mime_type="application/json" if schema is not None else "text/plain"),
        )
        text = (response.text or "").strip()
    if not text:
        raise EmptyTextError("Gemini fallback returned no text.")
    return schema.model_validate_json(text) if schema is not None else text


def invoke_text(client, messages):
    try:
        with operation(f"ask Groq ({config.GROQ_MODEL}) to write the section"):
            text = client.invoke(messages).text.strip()
            if not has_section_body(section_parser.parse(text)):
                raise EmptyTextError("Groq returned no section body.")
            return text
    except TRANSIENT_GROQ_ERRORS + (EmptyTextError,):
        text = gemini_text(messages)
        if not has_section_body(section_parser.parse(text)):
            raise EmptyTextError("Gemini fallback returned no section body.")
        return text
