"""Configuration and model creation for QuickBasket Support Copilot."""

from __future__ import annotations

import os
import sys
from datetime import date

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from qdrant_client import QdrantClient

load_dotenv()

_DEFAULT_REQUESTS_PER_MINUTE = 6
_MAX_RETRIES = 3
_DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
_DEFAULT_EMBEDDING_DIM = 768
_DEFAULT_QDRANT_PATH = "qdrant_data"
_DEFAULT_DB_PATH = "db/quickbasket.db"


def _required_env(name: str) -> str:
    """Return a required environment value or fail with a clear message."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(
            f"{name} is missing. Add it to your local .env file or environment."
        )
    return value


def _requests_per_minute() -> int:
    """Read and validate the requests-per-minute setting."""
    raw = os.environ.get("REQUESTS_PER_MINUTE")
    if raw is None or not raw.strip():
        return _DEFAULT_REQUESTS_PER_MINUTE
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError("REQUESTS_PER_MINUTE must be a positive integer.") from exc
    if value <= 0:
        raise ValueError("REQUESTS_PER_MINUTE must be a positive integer.")
    return value


def get_model() -> BaseChatModel:
    """Create a fresh configured Google GenAI chat model."""
    api_key = _required_env("GOOGLE_API_KEY")
    model_name = _required_env("MODEL")
    requests_per_minute = _requests_per_minute()
    rate_limiter = InMemoryRateLimiter(
        requests_per_second=requests_per_minute / 60
    )
    return init_chat_model(
        model=model_name,
        google_api_key=api_key,
        max_retries=_MAX_RETRIES,
        rate_limiter=rate_limiter,
    )


def store_today() -> str:
    """Return the configured store date as YYYY-MM-DD text."""
    raw = os.environ.get("STORE_TODAY")
    if raw is None or not raw.strip():
        raise RuntimeError(
            "STORE_TODAY is missing. Add it to your local .env file or environment."
        )
    value = raw.strip()
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("STORE_TODAY must be a valid YYYY-MM-DD date.") from exc
    if parsed.isoformat() != value:
        raise ValueError("STORE_TODAY must be a valid YYYY-MM-DD date.")
    return value


def get_db_path() -> str:
    """Return the configured SQLite database path."""
    raw = os.environ.get("DB_PATH", "").strip()
    return raw or _DEFAULT_DB_PATH


def _embedding_dim() -> int:
    """Read and validate the embedding dimension setting."""
    raw = os.environ.get("EMBEDDING_DIM")
    if raw is None or not raw.strip():
        return _DEFAULT_EMBEDDING_DIM
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError("EMBEDDING_DIM must be a positive integer.") from exc
    if value <= 0:
        raise ValueError("EMBEDDING_DIM must be a positive integer.")
    return value


def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    """Create the configured Google GenAI embedding model."""
    api_key = _required_env("GOOGLE_API_KEY")
    raw_model = os.environ.get("EMBEDDING_MODEL", "").strip()
    model_name = raw_model or _DEFAULT_EMBEDDING_MODEL
    return GoogleGenerativeAIEmbeddings(
        model=model_name,
        google_api_key=api_key,
        output_dimensionality=_embedding_dim(),
    )


def get_vector_client() -> QdrantClient:
    """Create a Qdrant client for the cloud when configured, else local."""
    url = os.environ.get("QDRANT_URL", "").strip()
    if url:
        api_key = os.environ.get("QDRANT_API_KEY", "").strip()
        return QdrantClient(url=url, api_key=api_key or None)
    path = os.environ.get("QDRANT_PATH", "").strip() or _DEFAULT_QDRANT_PATH
    return QdrantClient(path=path)


def _safe_error_message(exc: Exception) -> str:
    """Return an error message with any configured API key hidden."""
    message = str(exc) or exc.__class__.__name__
    for name in ("GOOGLE_API_KEY", "QDRANT_API_KEY"):
        secret = os.environ.get(name, "").strip()
        if secret:
            message = message.replace(secret, "[REDACTED]")
    return message


def _run_model_check() -> int:
    """Make one real model call and print the reply."""
    try:
        model = get_model()
        response = model.invoke("Reply with the single word: OK")
    except Exception as exc:
        print(f"Model check failed: {_safe_error_message(exc)}", file=sys.stderr)
        return 1
    text = response.text if isinstance(response, AIMessage) else str(response.content)
    print(text)
    return 0


def _run_rag_check() -> int:
    """Check one embedding call and initialize the Qdrant client."""
    try:
        embeddings = get_embeddings()
        vector = embeddings.embed_query("QuickBasket RAG setup check")
        print(f"Embedding length: {len(vector)}")
        get_vector_client()
    except Exception as exc:
        print(f"RAG check failed: {_safe_error_message(exc)}", file=sys.stderr)
        return 1
    print("Qdrant OK")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] and sys.argv[1] == "rag":
        raise SystemExit(_run_rag_check())
    raise SystemExit(_run_model_check())
