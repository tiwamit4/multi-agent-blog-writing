"""Shared LLM client configuration and startup API-key validation."""

import os

from dotenv import load_dotenv
from langchain_groq import ChatGroq

import config

load_dotenv()

REQUIRED_API_KEYS = ("GROQ_API_KEY", "TAVILY_API_KEY", "GOOGLE_API_KEY")


def validate_api_keys() -> None:
    """Fail early when any external service key required by the app is missing."""
    missing = [key for key in REQUIRED_API_KEYS if not os.getenv(key)]
    if missing:
        names = ", ".join(missing)
        raise RuntimeError(
            f"Missing required API keys: {names}. "
            "Add them to the project .env file before starting the application."
        )


validate_api_keys()

GROQ_MODEL = config.GROQ_MODEL
GROQ_TIMEOUT_SECONDS = float(os.getenv("GROQ_TIMEOUT_SECONDS", config.DEFAULT_GROQ_TIMEOUT_SECONDS))
GROQ_MAX_RETRIES = int(os.getenv("GROQ_MAX_RETRIES", config.DEFAULT_GROQ_MAX_RETRIES))

llm = ChatGroq(
    model=GROQ_MODEL,
    temperature=config.GROQ_TEMPERATURE,
    reasoning_effort=config.GROQ_REASONING_EFFORT,
    model_kwargs={"top_p": config.GROQ_TOP_P},
    timeout=GROQ_TIMEOUT_SECONDS,
    max_retries=GROQ_MAX_RETRIES,
)

__all__ = [
    "GROQ_MAX_RETRIES",
    "GROQ_MODEL",
    "GROQ_TIMEOUT_SECONDS",
    "REQUIRED_API_KEYS",
    "llm",
    "validate_api_keys",
]
