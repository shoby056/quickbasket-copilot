"""Setup tests for S1 to S7."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from pydantic import BaseModel

from copilot import config
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant, tool_call

ROOT = Path(__file__).resolve().parents[1]


def test_S7a_data_files_load_25_orders_and_20_products() -> None:
    orders = json.loads((ROOT / "data" / "orders.json").read_text(encoding="utf-8"))
    products = json.loads(
        (ROOT / "data" / "products.json").read_text(encoding="utf-8")
    )
    assert isinstance(orders, list)
    assert isinstance(products, list)
    assert len(orders) == 25
    assert len(products) == 20


def test_S7b_fake_model_calls_one_tool_inside_agent() -> None:
    calls: list[str] = []

    @tool
    def lookup(query: str) -> str:
        """Return a fixed result for a test lookup query."""
        calls.append(query)
        return f"found: {query}"

    model = FakeChatModel(
        [
            tool_call("lookup", {"query": "bananas"}),
            "The lookup found bananas.",
        ]
    )
    agent = create_agent(
        model=model,
        tools=[lookup],
        system_prompt="Use the lookup tool when a query is provided.",
    )

    result = agent.invoke({"messages": [HumanMessage(content="Find bananas")]})

    assert calls == ["bananas"]
    assert result["messages"][-1].content == "The lookup found bananas."
    assert len(model.received_messages) == 2
    assert "lookup" in model.bound_tool_names


def _spy_model_factory(calls: dict[str, Any]) -> Any:
    def fake_init_chat_model(**kwargs: Any) -> object:
        calls.update(kwargs)
        return object()

    return fake_init_chat_model


def _set_valid_model_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-test-key")
    monkeypatch.setenv("MODEL", "google_genai:gemini-3.1-flash-lite")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "6")


def test_S7c_settings_are_read_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, Any] = {}
    monkeypatch.setattr(config, "init_chat_model", _spy_model_factory(calls))
    _set_valid_model_env(monkeypatch)
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "12")
    monkeypatch.setenv("STORE_TODAY", " 2026-12-21 ")

    model = config.get_model()

    assert model is not None
    assert calls["model"] == "google_genai:gemini-3.1-flash-lite"
    assert calls["google_api_key"] == "dummy-test-key"
    assert calls["max_retries"] == 3
    assert "temperature" not in calls
    limiter = calls["rate_limiter"]
    assert limiter.requests_per_second == pytest.approx(12 / 60)
    assert config.store_today() == "2026-12-21"


def test_S4a_rate_limit_defaults_and_rejects_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, Any] = {}
    monkeypatch.setattr(config, "init_chat_model", _spy_model_factory(calls))
    _set_valid_model_env(monkeypatch)
    monkeypatch.delenv("REQUESTS_PER_MINUTE", raising=False)

    config.get_model()

    assert calls["rate_limiter"].requests_per_second == pytest.approx(6 / 60)

    for invalid in ("0", "-2", "many"):
        monkeypatch.setenv("REQUESTS_PER_MINUTE", invalid)
        with pytest.raises(ValueError, match="REQUESTS_PER_MINUTE"):
            config.get_model()


def test_S4b_get_model_requires_key_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        config,
        "init_chat_model",
        lambda **kwargs: pytest.fail("Model factory must not be called."),
    )

    _set_valid_model_env(monkeypatch)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        config.get_model()

    _set_valid_model_env(monkeypatch)
    monkeypatch.delenv("MODEL", raising=False)
    with pytest.raises(RuntimeError, match="MODEL"):
        config.get_model()

    _set_valid_model_env(monkeypatch)
    monkeypatch.setenv("MODEL", "   ")
    with pytest.raises(RuntimeError, match="MODEL"):
        config.get_model()


def test_S4d_store_today_validates_date(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STORE_TODAY", " 2026-12-21 ")
    assert config.store_today() == "2026-12-21"

    monkeypatch.delenv("STORE_TODAY", raising=False)
    with pytest.raises(RuntimeError, match="STORE_TODAY"):
        config.store_today()

    for invalid in ("2026-02-30", "21-12-2026", "20261221"):
        monkeypatch.setenv("STORE_TODAY", invalid)
        with pytest.raises(ValueError, match="STORE_TODAY"):
            config.store_today()


class SampleOutput(BaseModel):
    category: str
    priority: str


def test_S6b_fake_model_supports_structured_output() -> None:
    model = FakeChatModel([{"category": "orders", "priority": "high"}])
    structured = model.with_structured_output(SampleOutput)

    result = structured.invoke([HumanMessage(content="Classify this message")])

    assert result == SampleOutput(category="orders", priority="high")
    assert len(model.received_messages) == 1
    assert model.received_messages[0][0].content == "Classify this message"

    bad_model = FakeChatModel([{"category": "orders"}])
    with pytest.raises(ValueError):
        bad_model.with_structured_output(SampleOutput).invoke(
            [HumanMessage(content="Classify this message")]
        )

    wrong_type_model = FakeChatModel(["not an object"])
    with pytest.raises(ValueError, match="structured responses"):
        wrong_type_model.with_structured_output(SampleOutput).invoke(
            [HumanMessage(content="Classify this message")]
        )


def test_S6c_fake_model_fails_when_script_is_exhausted() -> None:
    model = FakeChatModel(["first reply"])

    assert model.invoke([HumanMessage(content="Hello")]).content == "first reply"
    with pytest.raises(RuntimeError, match="exhausted"):
        model.invoke([HumanMessage(content="Again")])


def test_P4_fake_embeddings_are_deterministic_size_64() -> None:
    embeddings = fake_embeddings()
    first = embeddings.embed_query("QuickBasket delivery")
    second = embeddings.embed_query("QuickBasket delivery")

    assert len(first) == 64
    assert len(second) == 64
    assert first == second
    assert all(isinstance(value, float) for value in first)


def test_P4_fake_embeddings_identical_and_different_text() -> None:
    embeddings = fake_embeddings()

    same = embeddings.embed_documents(["refund policy", "refund policy"])
    other = embeddings.embed_query("delivery time")

    assert same[0] == same[1]
    assert same[0] != other


def test_P4_memory_qdrant_is_usable_in_memory() -> None:
    from qdrant_client.models import Distance, PointStruct, VectorParams

    client = memory_qdrant()
    client.create_collection(
        collection_name="test_collection",
        vectors_config=VectorParams(size=4, distance=Distance.COSINE),
    )
    client.upsert(
        collection_name="test_collection",
        points=[
            PointStruct(id=1, vector=[0.1, 0.2, 0.3, 0.4], payload={"text": "hi"})
        ],
    )

    assert client.count("test_collection").count == 1
    assert client.retrieve("test_collection", [1])[0].payload == {"text": "hi"}


def test_P3_get_embeddings_reads_settings_without_task_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, Any] = {}

    class SpyEmbeddings:
        def __init__(self, **kwargs: Any) -> None:
            calls.update(kwargs)

    monkeypatch.setattr(config, "GoogleGenerativeAIEmbeddings", SpyEmbeddings)
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-google-key")
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("EMBEDDING_DIM", raising=False)

    config.get_embeddings()

    assert calls["model"] == "gemini-embedding-001"
    assert calls["google_api_key"] == "dummy-google-key"
    assert calls["output_dimensionality"] == 768
    assert "task_type" not in calls

    monkeypatch.setenv("EMBEDDING_MODEL", "custom-embed-model")
    monkeypatch.setenv("EMBEDDING_DIM", "384")
    config.get_embeddings()

    assert calls["model"] == "custom-embed-model"
    assert calls["output_dimensionality"] == 384
    assert "task_type" not in calls

    monkeypatch.setenv("EMBEDDING_DIM", "bad")
    with pytest.raises(ValueError, match="EMBEDDING_DIM"):
        config.get_embeddings()

    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        config.get_embeddings()


def test_P3_vector_client_selects_local_when_url_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def spy_client(**kwargs: Any) -> object:
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(config, "QdrantClient", spy_client)
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.delenv("QDRANT_PATH", raising=False)

    config.get_vector_client()

    assert calls == [{"path": "qdrant_data"}]

    monkeypatch.setenv("QDRANT_PATH", "custom_qdrant")
    config.get_vector_client()

    assert calls[-1] == {"path": "custom_qdrant"}


def test_P3_vector_client_selects_cloud_when_url_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def spy_client(**kwargs: Any) -> object:
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(config, "QdrantClient", spy_client)
    monkeypatch.setenv("QDRANT_URL", "https://example.cloud.qdrant.io:6333")
    monkeypatch.setenv("QDRANT_API_KEY", "dummy-qdrant-key")

    config.get_vector_client()

    assert calls == [
        {
            "url": "https://example.cloud.qdrant.io:6333",
            "api_key": "dummy-qdrant-key",
        }
    ]
