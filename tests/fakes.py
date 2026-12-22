"""Offline fake chat model for tests."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel, PrivateAttr
from qdrant_client import QdrantClient


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Return deterministic offline embeddings of size 64."""
    return DeterministicFakeEmbedding(size=64)


def memory_qdrant() -> QdrantClient:
    """Return a fresh in-memory Qdrant client for tests."""
    return QdrantClient(":memory:")


class FakeChatModel(BaseChatModel):
    """Chat model that returns scripted responses without using the network."""

    _script: list[Any] = PrivateAttr(default_factory=list)
    _position: int = PrivateAttr(default=0)
    _received_messages: list[list[BaseMessage]] = PrivateAttr(default_factory=list)
    _bound_tool_names: list[str] = PrivateAttr(default_factory=list)

    def __init__(self, responses: Sequence[Any], **kwargs: Any) -> None:
        """Create a fake with a per-instance list of scripted responses."""
        super().__init__(**kwargs)
        self._script = list(responses)

    @property
    def _llm_type(self) -> str:
        """Return the fake model type identifier."""
        return "fake"

    @property
    def received_messages(self) -> list[list[BaseMessage]]:
        """Return a copy of every message list received so far."""
        return [list(messages) for messages in self._received_messages]

    @property
    def bound_tool_names(self) -> list[str]:
        """Return a copy of the tool names offered through bind_tools."""
        return list(self._bound_tool_names)

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> FakeChatModel:
        """Record offered tools and return this fake model for agent use."""
        del kwargs
        self._bound_tool_names.extend(_tool_name(tool) for tool in tools)
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Record messages and return the next scripted chat response."""
        del stop, run_manager, kwargs
        self._received_messages.append(list(messages))
        item = self._next_script_item("chat")
        if isinstance(item, str):
            message = AIMessage(content=item)
        elif isinstance(item, AIMessage):
            message = item
        else:
            raise TypeError(
                "FakeChatModel chat responses must be text or AIMessage objects; "
                "use with_structured_output for scripted structured responses."
            )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def with_structured_output(
        self,
        schema: Any,
        *,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> Runnable[Any, Any]:
        """Return a runnable that validates the next scripted object."""
        del include_raw, kwargs

        def _structured(messages: Any) -> Any:
            if isinstance(messages, list):
                self._received_messages.append(list(messages))
            item = self._next_script_item("structured")
            if isinstance(schema, type) and issubclass(schema, BaseModel):
                if isinstance(item, schema):
                    return item
                if isinstance(item, dict):
                    return schema.model_validate(item)
                raise ValueError(
                    "FakeChatModel structured responses must be a model instance "
                    "or a dictionary matching the requested schema."
                )
            if isinstance(schema, dict):
                if not isinstance(item, dict):
                    raise ValueError(
                        "FakeChatModel structured responses must be dictionaries "
                        "matching the requested schema."
                    )
                return item
            raise TypeError("FakeChatModel supports Pydantic models or dict schemas.")

        return RunnableLambda(_structured)

    def _next_script_item(self, kind: str) -> Any:
        """Return the next scripted item or fail when the script is exhausted."""
        if self._position >= len(self._script):
            raise RuntimeError(
                f"FakeChatModel {kind} script exhausted after "
                f"{self._position} response(s)."
            )
        item = self._script[self._position]
        self._position += 1
        return item


def _tool_name(tool: Any) -> str:
    """Extract a readable tool name from a tool definition."""
    if isinstance(tool, dict):
        name = tool.get("name")
        if isinstance(name, str):
            return name
        function = tool.get("function")
        if isinstance(function, dict) and isinstance(function.get("name"), str):
            return str(function["name"])
    name = getattr(tool, "name", None)
    if isinstance(name, str):
        return name
    fallback = getattr(tool, "__name__", None)
    return str(fallback) if fallback is not None else str(tool)


def tool_call(
    name: str,
    args: dict[str, Any],
    tool_call_id: str = "call_1",
) -> AIMessage:
    """Build an AIMessage containing one valid tool call."""
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": name,
                "args": args,
                "id": tool_call_id,
                "type": "tool_call",
            }
        ],
    )
