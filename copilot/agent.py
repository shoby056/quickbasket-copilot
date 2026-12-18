"""LangChain support agent and store-backed tools for QuickBasket."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from langchain.agents import create_agent
from langchain.agents.middleware import after_agent, before_agent
from langchain.tools import ToolRuntime, tool
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_config

from copilot.logs import log_event, sanitize_text
from copilot.store import Store

TOOL_NAMES = [
    "get_order",
    "find_products",
    "check_refund",
    "issue_refund",
    "create_ticket",
]

_POLICIES_PATH = Path(__file__).resolve().parents[1] / "data" / "policies.md"


def _thread_id_from_config(config: Any) -> str | None:
    """Read the current chat thread ID from a LangGraph config."""
    if not isinstance(config, dict):
        return None
    configurable = config.get("configurable")
    if not isinstance(configurable, dict):
        return None
    thread_id = configurable.get("thread_id")
    return str(thread_id) if thread_id is not None else None


def _thread_id_from_runtime(runtime: Any) -> str | None:
    """Read the current chat thread ID from an injected tool runtime."""
    return _thread_id_from_config(getattr(runtime, "config", None))


def _message_text(content: Any) -> str:
    """Extract plain text from a LangChain message content value."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                block_text = block.get("text")
                if isinstance(block_text, str):
                    parts.append(block_text)
        return "".join(parts)
    if content is None:
        return ""
    return str(content)


def _load_policies() -> str:
    """Read the supplied store policies without modifying them."""
    candidates = [_POLICIES_PATH, Path("data/policies.md")]
    for candidate in candidates:
        if candidate.exists():
            return candidate.read_text(encoding="utf-8")
    raise FileNotFoundError("data/policies.md is missing.")


def _system_prompt() -> str:
    """Build the R25 instructions from the supplied store policies."""
    policies = _load_policies()
    return (
        "You are the QuickBasket Support Copilot, a customer support assistant "
        "for QuickBasket, an online grocery and home store in Karachi.\n\n"
        "Required behaviour:\n"
        "- Use the provided tools for every order fact and never invent an order "
        "detail. Use get_order to look up orders before stating order details.\n"
        "- Use find_products when a customer asks about products.\n"
        "- Check a refund with check_refund before promising any refund, and "
        "only promise a refund when the check says eligible. Never calculate or "
        "authorise a refund yourself.\n"
        "- Reply in the same language as the customer: English, Urdu or Roman Urdu.\n"
        "- Talk only about QuickBasket orders, products, delivery and refunds. "
        "If a question is outside QuickBasket, politely say you can only help "
        "with QuickBasket.\n"
        "- Create a ticket with create_ticket when you cannot solve a problem "
        "or when staff action is needed.\n"
        "- If a tool fails with an error, apologise and offer to create a ticket "
        "for staff, then continue helping with later messages.\n"
        "- Only use the five available QuickBasket tools and follow the store "
        "policies below.\n\n"
        "Store policies:\n"
        f"{policies}"
    )


def _run_tool(
    name: str,
    args: dict[str, Any],
    operation: Callable[[], Any],
    runtime: ToolRuntime,
    log_path: str,
) -> str:
    """Run one tool, log the call, and turn unexpected errors into safe results."""
    thread_id = _thread_id_from_runtime(runtime)
    thread_fields = {"thread_id": thread_id} if thread_id is not None else {}
    start = time.perf_counter()
    ok = True
    try:
        result = operation()
        if isinstance(result, dict) and result.get("ok") is False:
            ok = False
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False)
    except Exception as exc:
        ok = False
        error_text = sanitize_text(str(exc) or exc.__class__.__name__)
        log_event(
            log_path,
            "error",
            level="ERROR",
            where=name,
            error=error_text,
            **thread_fields,
        )
        return json.dumps(
            {"ok": False, "error": error_text, "tool_error": True},
            ensure_ascii=False,
        )
    finally:
        elapsed_ms = max(0, int((time.perf_counter() - start) * 1000))
        log_event(
            log_path,
            "tool_call",
            level="INFO",
            tool=name,
            args=args,
            ok=ok,
            ms=elapsed_ms,
            **thread_fields,
        )


def _build_tools(store: Store, log_path: str) -> list[BaseTool]:
    """Build the five store-backed tools for one agent instance."""

    @tool(extras={"requires_approval": False})
    def get_order(order_id: str, runtime: ToolRuntime) -> str:
        """Look up one QuickBasket order and return masked order details.

        Use when a customer asks about an order or an order fact. The order_id
        input is the order ID in any accepted form, such as QB-1001 or qb1001.
        Returns the order details, or "not found" when the order does not exist.
        """

        def operation() -> Any:
            order = store.get_order(order_id)
            return "not found" if order is None else order

        return _run_tool(
            "get_order",
            {"order_id": order_id},
            operation,
            runtime,
            log_path,
        )

    @tool(extras={"requires_approval": False})
    def find_products(query: str, runtime: ToolRuntime) -> str:
        """Search QuickBasket products by part of the product name or SKU.

        Use when a customer asks about products, prices or stock. The query
        input is the product name or SKU text to search for. Returns up to five
        matching products with SKU, name, category, price and stock status.
        """

        def operation() -> Any:
            return store.find_products(query)

        return _run_tool(
            "find_products",
            {"query": query},
            operation,
            runtime,
            log_path,
        )

    @tool(extras={"requires_approval": False})
    def check_refund(
        order_id: str,
        sku: str,
        reason: str,
        runtime: ToolRuntime,
    ) -> str:
        """Check whether one item line can be refunded and calculate its amount.

        Use before promising any refund. order_id is the order ID in any accepted
        form, sku is the item SKU, and reason is the customer's refund reason.
        Returns eligibility, the refund amount and a message.
        """

        def operation() -> Any:
            return store.check_refund(order_id, sku, reason)

        return _run_tool(
            "check_refund",
            {"order_id": order_id, "sku": sku, "reason": reason},
            operation,
            runtime,
            log_path,
        )

    @tool(extras={"requires_approval": True, "approval_rule": "G8"})
    def issue_refund(
        order_id: str,
        sku: str,
        reason: str,
        runtime: ToolRuntime,
    ) -> str:
        """Issue a refund for one item line after staff approval through G8.

        This tool requires staff approval through G8 before it may run. order_id
        is the order ID in any accepted form, sku is the item SKU, and reason is
        the refund reason. Returns the refund number and amount, or an error.
        """

        def operation() -> Any:
            return store.issue_refund(order_id, sku, reason)

        return _run_tool(
            "issue_refund",
            {"order_id": order_id, "sku": sku, "reason": reason},
            operation,
            runtime,
            log_path,
        )

    @tool(extras={"requires_approval": False})
    def create_ticket(
        summary: str,
        category: str,
        priority: str,
        runtime: ToolRuntime,
        order_id: str | None = None,
    ) -> str:
        """Create a QuickBasket support ticket for staff.

        Use when a problem cannot be solved in chat or staff action is needed.
        summary is a one-line description of the problem, category is one of
        order_status, refund, delivery_problem, product_question, complaint or
        other, priority is low, normal, high or urgent, and order_id is optional.
        Returns the ticket number, or an error.
        """

        def operation() -> Any:
            return store.create_ticket(summary, category, priority, order_id)

        args: dict[str, Any] = {
            "summary": summary,
            "category": category,
            "priority": priority,
        }
        if order_id is not None:
            args["order_id"] = order_id
        return _run_tool(
            "create_ticket",
            args,
            operation,
            runtime,
            log_path,
        )

    tools = [get_order, find_products, check_refund, issue_refund, create_ticket]
    for item in tools:
        item.metadata = dict(item.extras)
    return tools


def _has_tool_error_since_last_human(messages: list[Any]) -> bool:
    """Return True when a tool returned an unexpected error in the current turn."""
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return False
        if isinstance(message, ToolMessage):
            raw = message.content
            if not isinstance(raw, str):
                continue
            try:
                parsed = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                continue
            if isinstance(parsed, dict) and parsed.get("tool_error") is True:
                return True
    return False


def _with_tool_error_followup(text: str) -> str:
    """Ensure a reply after an unexpected tool error apologises and offers a ticket."""
    lowered = text.lower()
    has_apology = any(word in lowered for word in ("sorry", "apolog", "maaf", "افسوس", "معاف"))
    has_ticket = any(word in lowered for word in ("ticket", "ٹکٹ"))
    if has_apology and has_ticket:
        return text
    addition: list[str] = []
    if not has_apology:
        addition.append("Sorry, something went wrong.")
    if not has_ticket:
        addition.append("Would you like me to create a ticket for our staff?")
    suffix = " ".join(addition)
    return f"{text} {suffix}".strip() if text else suffix


def _build_logging_middleware(log_path: str) -> list[Any]:
    """Build middleware that logs incoming and outgoing chat messages."""

    @before_agent
    def log_message_in(state: Any, runtime: Any) -> None:
        del runtime
        messages = state.get("messages", []) if isinstance(state, dict) else []
        last_human = next(
            (message for message in reversed(messages) if isinstance(message, HumanMessage)),
            None,
        )
        if last_human is None:
            return None
        text = _message_text(last_human.content)
        thread_id = _thread_id_from_config(get_config())
        fields: dict[str, Any] = {"text": text, "chars": len(text)}
        if thread_id is not None:
            fields["thread_id"] = thread_id
        log_event(log_path, "message_in", level="INFO", **fields)
        return None

    @after_agent
    def log_message_out(state: Any, runtime: Any) -> dict[str, Any] | None:
        del runtime
        messages = state.get("messages", []) if isinstance(state, dict) else []
        last_ai = next(
            (message for message in reversed(messages) if isinstance(message, AIMessage)),
            None,
        )
        if last_ai is None:
            return None
        text = _message_text(last_ai.content)
        updated: dict[str, Any] | None = None
        if _has_tool_error_since_last_human(messages):
            safe_text = _with_tool_error_followup(text)
            if safe_text != text:
                text = safe_text
                updated = {"messages": [last_ai.model_copy(update={"content": text})]}
        if not text:
            return updated
        thread_id = _thread_id_from_config(get_config())
        fields: dict[str, Any] = {"text": text}
        if thread_id is not None:
            fields["thread_id"] = thread_id
        log_event(log_path, "message_out", level="INFO", **fields)
        return updated

    return [log_message_in, log_message_out]


def build_agent(
    model: BaseChatModel,
    store: Store,
    checkpointer: Any = None,
    log_path: str | Path = "logs/copilot.jsonl",
) -> Any:
    """Build the five-tool support agent with memory and JSONL logging."""
    log_path_text = str(log_path)
    tools = _build_tools(store, log_path_text)
    middleware = _build_logging_middleware(log_path_text)
    active_checkpointer = checkpointer if checkpointer is not None else InMemorySaver()
    return create_agent(
        model=model,
        tools=tools,
        system_prompt=_system_prompt(),
        middleware=middleware,
        checkpointer=active_checkpointer,
    )
