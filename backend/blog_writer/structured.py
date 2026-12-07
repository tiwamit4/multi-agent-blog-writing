"""Bounded recovery for provider-side and local JSON validation failures."""

import json

from groq import BadRequestError
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage
from pydantic import ValidationError

from .prompt import STRUCTURED_RETRY_PROMPT
import config
from .trace import operation, model_task
from .fallback import TRANSIENT_GROQ_ERRORS, gemini_text


def _json_rejected(error: BadRequestError) -> bool:
    body = error.body
    if not isinstance(body, dict):
        return False
    detail = body.get("error", body)
    return isinstance(detail, dict) and detail.get("code") == "json_validate_failed"


def invoke_structured(client, schema, messages):
    """Try strict output first, then request plain JSON with local schema validation."""
    try:
        with operation(f"ask Groq ({config.GROQ_MODEL}) to {model_task(schema)}"):
            return client.with_structured_output(schema, method="json_schema", strict=True).invoke(messages)
    except TRANSIENT_GROQ_ERRORS:
        return gemini_text(messages, schema)
    except BadRequestError as error:
        if not _json_rejected(error):
            raise
    except (OutputParserException, ValidationError):
        pass

    retry = HumanMessage(content=STRUCTURED_RETRY_PROMPT + json.dumps(schema.model_json_schema()))
    try:
        with operation(f"ask Groq ({config.GROQ_MODEL}) to {model_task(schema)} again because the first response did not match the required format"):
            return client.with_structured_output(schema, method="json_mode").invoke([*messages, retry])
    except TRANSIENT_GROQ_ERRORS:
        return gemini_text(messages, schema)
    except BadRequestError as error:
        if not _json_rejected(error):
            raise
    except (OutputParserException, ValidationError):
        pass
    return gemini_text(messages, schema)
