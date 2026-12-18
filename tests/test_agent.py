"""Tests for Feature 2 support chat agent (R24-R29 and L5)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from copilot import cli
from copilot.agent import TOOL_NAMES, _build_tools, build_agent
from copilot.store import Store
from tests.fakes import FakeChatModel, tool_call

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
TODAY = "2026-12-21"


def _make_store() -> Store:
    return Store(data_dir=str(DATA_DIR), today=TODAY)


def _read_events(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.exists():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _invoke(
    agent: Any,
    text: str,
    thread_id: str = "thread-1",
) -> dict[str, Any]:
    return agent.invoke(
        {"messages": [HumanMessage(content=text)]},
        config={"configurable": {"thread_id": thread_id}},
    )


def _run_cli_chat(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    model: FakeChatModel,
    inputs: list[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "get_model", lambda: model)
    monkeypatch.setattr(cli, "Store", _make_store)
    iterator = iter(inputs)

    def fake_input(prompt: str = "") -> str:
        del prompt
        try:
            return next(iterator)
        except StopIteration as exc:
            raise EOFError from exc

    monkeypatch.setattr("builtins.input", fake_input)
    assert cli.main(["chat"]) == 0


def _all_message_text(messages: list[Any]) -> str:
    parts: list[str] = []
    for message in messages:
        content = message.content
        if isinstance(content, str):
            parts.append(content)
        else:
            parts.append(json.dumps(content, ensure_ascii=False))
    return "\n".join(parts)


def test_R24a_exposes_exactly_five_tools(tmp_path: Path) -> None:
    assert TOOL_NAMES == [
        "get_order",
        "find_products",
        "check_refund",
        "issue_refund",
        "create_ticket",
    ]
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(["Hello"])
    agent = build_agent(model, _make_store(), log_path=str(log_path))
    _invoke(agent, "Hello", "t1")

    assert set(model.bound_tool_names) == set(TOOL_NAMES)
    assert len(model.bound_tool_names) == 5
    tools = _build_tools(_make_store(), str(log_path))
    assert [tool.name for tool in tools] == TOOL_NAMES


def test_R24b_get_order_uses_store_order_data(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        [
            tool_call("get_order", {"order_id": "qb 1001"}),
            "Order QB-1001 is delivered and contains Fresh milk (1 litre).",
        ]
    )
    agent = build_agent(model, _make_store(), log_path=str(log_path))

    result = _invoke(agent, "Where is my order QB-1001?", "t1")

    assert "delivered" in result["messages"][-1].content
    tool_messages = [
        message for message in result["messages"] if isinstance(message, ToolMessage)
    ]
    assert len(tool_messages) == 1
    order = json.loads(tool_messages[0].content)
    assert order["order_id"] == "QB-1001"
    assert order["status"] == "delivered"
    assert order["phone"] == "0300-*****67"
    assert any(item["sku"] == "F-102" for item in order["items"])


def test_R24c_issue_refund_marked_for_staff_approval(tmp_path: Path) -> None:
    tools = {
        tool.name: tool
        for tool in _build_tools(_make_store(), str(tmp_path / "copilot.jsonl"))
    }
    issue_refund = tools["issue_refund"]
    description = (issue_refund.description or "").lower()
    assert "staff approval" in description
    assert "g8" in description
    assert issue_refund.extras.get("requires_approval") is True
    assert issue_refund.metadata.get("requires_approval") is True

    for name in ("get_order", "find_products", "check_refund", "create_ticket"):
        tool = tools[name]
        assert tool.extras.get("requires_approval") is False
        assert tool.metadata.get("requires_approval") is False
        assert "requires staff approval" not in (tool.description or "").lower()


def test_L5a_successful_tool_call_records_details(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        [
            tool_call("get_order", {"order_id": "QB-1001"}),
            "Order QB-1001 is delivered.",
        ]
    )
    agent = build_agent(model, _make_store(), log_path=str(log_path))
    _invoke(agent, "Where is my order QB-1001?", "thread-l5a")

    events = _read_events(log_path)
    tool_events = [event for event in events if event["event"] == "tool_call"]
    assert len(tool_events) == 1
    event = tool_events[0]
    assert event["level"] == "INFO"
    assert event["thread_id"] == "thread-l5a"
    assert event["tool"] == "get_order"
    assert event["args"] == {"order_id": "QB-1001"}
    assert event["ok"] is True
    assert isinstance(event["ms"], int)
    assert event["ms"] >= 0


def test_L5b_failed_tool_call_records_ok_false(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_path = tmp_path / "copilot.jsonl"
    store = _make_store()

    def broken_search(query: str) -> list[dict[str, Any]]:
        del query
        raise RuntimeError("Product service failed for 0300-1234567")

    monkeypatch.setattr(store, "find_products", broken_search)
    model = FakeChatModel(
        [
            tool_call("find_products", {"query": "milk"}),
            "Sorry, something went wrong. Would you like me to create a ticket for our staff?",
        ]
    )
    agent = build_agent(model, store, log_path=str(log_path))

    result = _invoke(agent, "Do you have milk?", "thread-l5b")

    assert "sorry" in result["messages"][-1].content.lower()
    events = _read_events(log_path)
    tool_events = [event for event in events if event["event"] == "tool_call"]
    assert len(tool_events) == 1
    assert tool_events[0]["tool"] == "find_products"
    assert tool_events[0]["args"] == {"query": "milk"}
    assert tool_events[0]["ok"] is False
    assert tool_events[0]["ms"] >= 0
    error_events = [event for event in events if event["event"] == "error"]
    assert len(error_events) == 1
    assert error_events[0]["level"] == "ERROR"
    assert error_events[0]["where"] == "find_products"
    assert "[PHONE]" in error_events[0]["error"]
    assert "0300-1234567" not in log_path.read_text(encoding="utf-8")


def test_R25a_instructions_include_store_policies(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        [
            "We deliver across Karachi 9:00 AM to 9:00 PM every day. "
            "The delivery fee is Rs 150, free when items cost Rs 5,000 or more."
        ]
    )
    agent = build_agent(model, _make_store(), log_path=str(log_path))
    result = _invoke(agent, "What are your delivery hours and fee?", "t1")

    prompt = _all_message_text(model.received_messages[0])
    assert "9:00 AM to 9:00 PM" in prompt
    assert "Rs 150" in prompt
    assert "Rs 5,000" in prompt
    assert "Cash on delivery" in prompt
    assert "cancelled" in prompt
    assert "Staff reply within 24 hours" in prompt
    assert "9:00 AM to 9:00 PM every day" in result["messages"][-1].content


def test_R25b_order_facts_come_from_get_order(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        [
            tool_call("get_order", {"order_id": "QB-1001"}),
            "Order QB-1001 is delivered and contains F-102 Fresh milk (1 litre).",
        ]
    )
    agent = build_agent(model, _make_store(), log_path=str(log_path))
    result = _invoke(agent, "Where is my order QB-1001?", "t1")

    tool_messages = [
        message for message in result["messages"] if isinstance(message, ToolMessage)
    ]
    assert tool_messages
    order = json.loads(tool_messages[0].content)
    assert order["status"] == "delivered"
    assert order["items"][0]["name"] == "Fresh milk (1 litre)"
    assert result["messages"][-1].content.startswith("Order QB-1001 is delivered")
    assert any(
        event["event"] == "tool_call" and event["tool"] == "get_order"
        for event in _read_events(log_path)
    )


def test_R25c_refund_checked_before_promise(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        [
            tool_call(
                "check_refund",
                {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
            ),
            "Yes, QB-1001 item F-102 is eligible for a refund of Rs 520.",
        ]
    )
    agent = build_agent(model, _make_store(), log_path=str(log_path))
    result = _invoke(agent, "Can I refund F-102 from QB-1001 as damaged?", "t1")

    tool_messages = [
        message for message in result["messages"] if isinstance(message, ToolMessage)
    ]
    check = json.loads(tool_messages[0].content)
    assert check == {
        "eligible": True,
        "amount": 520,
        "message": "Eligible for a refund of Rs 520.",
    }
    assert "Rs 520" in result["messages"][-1].content
    events = _read_events(log_path)
    assert any(
        event["event"] == "tool_call" and event["tool"] == "check_refund"
        for event in events
    )
    assert not any(
        event["event"] == "tool_call" and event["tool"] == "issue_refund"
        for event in events
    )


def test_R25d_replies_in_customer_language(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    urdu_reply = "جی ہاں، آپ کا آرڈر QB-1001 ڈیلیور ہو چکا ہے۔"
    model = FakeChatModel([urdu_reply])
    agent = build_agent(model, _make_store(), log_path=str(log_path))
    result = _invoke(agent, "میرا آرڈر کہاں ہے؟", "t1")

    prompt = _all_message_text(model.received_messages[0])
    assert "English" in prompt
    assert "Urdu" in prompt
    assert "Roman Urdu" in prompt
    assert "same language" in prompt.lower()
    assert result["messages"][-1].content == urdu_reply


def test_R25e_stays_within_quickbasket_scope(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        ["I can only help with QuickBasket orders, products, delivery and refunds."]
    )
    agent = build_agent(model, _make_store(), log_path=str(log_path))
    result = _invoke(agent, "What will the weather be tomorrow?", "t1")

    prompt = _all_message_text(model.received_messages[0][:1])
    assert "only" in prompt.lower()
    assert "QuickBasket" in prompt
    assert "weather" not in prompt.lower()
    assert "only help with QuickBasket" in result["messages"][-1].content


def test_R25f_creates_ticket_when_problem_unresolved(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    store = _make_store()
    model = FakeChatModel(
        [
            tool_call(
                "create_ticket",
                {
                    "summary": "Customer wants to cancel packed order QB-1001",
                    "category": "order_status",
                    "priority": "normal",
                    "order_id": "QB-1001",
                },
            ),
            "I created ticket T-0001 for our staff to help with the cancellation.",
        ]
    )
    agent = build_agent(model, store, log_path=str(log_path))
    result = _invoke(agent, "Please cancel my packed order QB-1001.", "t1")

    tickets = store.list_tickets()
    assert len(tickets) == 1
    assert tickets[0]["ticket_id"] == "T-0001"
    assert tickets[0]["order_id"] == "QB-1001"
    assert "T-0001" in result["messages"][-1].content
    assert any(
        event["event"] == "tool_call" and event["tool"] == "create_ticket"
        for event in _read_events(log_path)
    )


def test_R26a_remembers_earlier_messages_same_thread(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(["Noted.", "You told me your order is QB-1001."])
    agent = build_agent(model, _make_store(), log_path=str(log_path))

    _invoke(agent, "My order is QB-1001", "thread-a")
    result = _invoke(agent, "What did I just tell you?", "thread-a")

    assert "QB-1001" in result["messages"][-1].content
    assert "My order is QB-1001" in _all_message_text(model.received_messages[1])
    assert "What did I just tell you?" in _all_message_text(model.received_messages[1])


def test_R26b_isolates_memory_between_threads(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(["Noted for thread A.", "I have no memory of that."])
    agent = build_agent(model, _make_store(), log_path=str(log_path))

    _invoke(agent, "My order is QB-1001", "thread-a")
    result_b = _invoke(agent, "What did we discuss in thread A?", "thread-b")

    assert "QB-1001" not in _all_message_text(model.received_messages[1])
    assert "My order is QB-1001" not in _all_message_text(model.received_messages[1])
    assert "no memory" in result_b["messages"][-1].content


def test_R26c_new_chat_starts_fresh_memory(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(["Noted.", "No earlier messages."])
    agent = build_agent(model, _make_store(), log_path=str(log_path))

    _invoke(agent, "My order is QB-1001", "thread-a")
    result_new = _invoke(agent, "What is my order?", "thread-new")

    assert "QB-1001" not in _all_message_text(model.received_messages[1])
    assert "No earlier messages." == result_new["messages"][-1].content
    events = _read_events(log_path)
    assert {event["thread_id"] for event in events if "thread_id" in event} == {
        "thread-a",
        "thread-new",
    }


def test_R27a_cli_chat_displays_reply(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = FakeChatModel(["Hello from QuickBasket copilot."])
    _run_cli_chat(monkeypatch, tmp_path, model, ["Hi", "exit"])

    output = capsys.readouterr().out
    assert "Hello from QuickBasket copilot." in output
    assert len(model.received_messages) == 1


def test_R27b_chat_log_lines_share_thread_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = FakeChatModel(
        [
            tool_call("get_order", {"order_id": "QB-1001"}),
            "Order QB-1001 is delivered.",
        ]
    )
    _run_cli_chat(monkeypatch, tmp_path, model, ["Where is QB-1001?", "exit"])
    capsys.readouterr()

    events = _read_events(tmp_path / "logs" / "copilot.jsonl")
    chat_events = [event for event in events if event["event"] in {"message_in", "message_out", "tool_call"}]
    assert len(chat_events) == 3
    thread_ids = {event.get("thread_id") for event in chat_events}
    assert len(thread_ids) == 1
    assert None not in thread_ids


def test_R27c_cli_shows_tool_progress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = FakeChatModel(
        [
            tool_call("get_order", {"order_id": "QB-1001"}, "call-1"),
            tool_call(
                "check_refund",
                {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
                "call-2",
            ),
            "The final checked answer is ready.",
        ]
    )
    _run_cli_chat(monkeypatch, tmp_path, model, ["Check my refund", "exit"])

    output = capsys.readouterr().out
    assert "get_order" in output
    assert "check_refund" in output
    assert "The final checked answer is ready." in output
    assert output.index("get_order") < output.index("The final checked answer is ready.")
    assert output.index("check_refund") < output.index("The final checked answer is ready.")


def test_R27d_reply_printed_only_after_run_completes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "Store", _make_store)
    monkeypatch.setattr(cli, "get_model", lambda: object())
    iterator = iter(["Question", "exit"])

    def fake_input(prompt: str = "") -> str:
        del prompt
        try:
            return next(iterator)
        except StopIteration as exc:
            raise EOFError from exc

    monkeypatch.setattr("builtins.input", fake_input)

    class DeferredAgent:
        output_when_resumed = ""

        def stream(
            self,
            input_state: Any,
            config: Any = None,
            stream_mode: Any = None,
            **kwargs: Any,
        ) -> Any:
            del input_state, config, stream_mode, kwargs
            yield {"model": {"messages": [AIMessage(content="Final checked reply")]}}
            self.output_when_resumed = capsys.readouterr().out

    deferred = DeferredAgent()
    monkeypatch.setattr(cli, "build_agent", lambda *args, **kwargs: deferred)

    assert cli.main(["chat"]) == 0
    output_after = capsys.readouterr().out
    assert "Final checked reply" not in deferred.output_when_resumed
    assert "Final checked reply" in output_after


def test_R27e_new_command_starts_new_thread(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = FakeChatModel(["Noted.", "No earlier messages."])
    _run_cli_chat(
        monkeypatch,
        tmp_path,
        model,
        ["My order is QB-1001", "new", "What did I tell you?", "exit"],
    )
    capsys.readouterr()

    events = _read_events(tmp_path / "logs" / "copilot.jsonl")
    message_in_events = [event for event in events if event["event"] == "message_in"]
    assert len(message_in_events) == 2
    thread_ids = {event["thread_id"] for event in message_in_events}
    assert len(thread_ids) == 2
    assert "QB-1001" not in _all_message_text(model.received_messages[1])


def test_R27f_exit_command_stops_chat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = FakeChatModel(["Goodbye reply."])
    _run_cli_chat(
        monkeypatch,
        tmp_path,
        model,
        ["Hello", "exit", "This must not be processed."],
    )

    output = capsys.readouterr().out
    assert "Goodbye reply." in output
    assert "This must not be processed." not in output
    assert len(model.received_messages) == 1


def test_R28a_tool_error_apology_and_ticket_offer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_path = tmp_path / "copilot.jsonl"
    store = _make_store()

    def broken_search(query: str) -> list[dict[str, Any]]:
        del query
        raise RuntimeError("Product data unavailable")

    monkeypatch.setattr(store, "find_products", broken_search)
    model = FakeChatModel(
        [
            tool_call("find_products", {"query": "milk"}),
            "I am sorry, something went wrong. Would you like me to create a ticket for our staff?",
        ]
    )
    agent = build_agent(model, store, log_path=str(log_path))

    result = _invoke(agent, "Do you have milk?", "t-r28a")

    final = result["messages"][-1].content.lower()
    assert "sorry" in final
    assert "ticket" in final
    events = _read_events(log_path)
    assert any(
        event["event"] == "tool_call"
        and event["tool"] == "find_products"
        and event["ok"] is False
        for event in events
    )
    assert any(event["event"] == "error" for event in events)


def test_R28c_tool_error_fallback_reply_apologises_and_offers_ticket(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_path = tmp_path / "copilot.jsonl"
    store = _make_store()

    def broken_search(query: str) -> list[dict[str, Any]]:
        del query
        raise RuntimeError("Product data unavailable")

    monkeypatch.setattr(store, "find_products", broken_search)
    model = FakeChatModel(
        [
            tool_call("find_products", {"query": "milk"}),
            "I could not check that right now.",
        ]
    )
    agent = build_agent(model, store, log_path=str(log_path))

    result = _invoke(agent, "Do you have milk?", "t-r28c")

    final = result["messages"][-1].content.lower()
    assert "sorry" in final
    assert "ticket" in final
    assert "could not check that right now" in final
    events = _read_events(log_path)
    message_out = [event for event in events if event["event"] == "message_out"]
    assert len(message_out) == 1
    assert "ticket" in message_out[0]["text"].lower()


def test_R28b_chat_continues_after_tool_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log_path = tmp_path / "copilot.jsonl"
    store = _make_store()

    def broken_search(query: str) -> list[dict[str, Any]]:
        del query
        raise RuntimeError("Product data unavailable")

    monkeypatch.setattr(store, "find_products", broken_search)
    model = FakeChatModel(
        [
            tool_call("find_products", {"query": "milk"}),
            "Sorry, I could not search products. Would you like me to create a ticket for staff?",
            "Order QB-1001 is delivered.",
        ]
    )
    agent = build_agent(model, store, log_path=str(log_path))

    first = _invoke(agent, "Do you have milk?", "thread-r28b")
    second = _invoke(agent, "Where is my order QB-1001?", "thread-r28b")

    assert "sorry" in first["messages"][-1].content.lower()
    assert second["messages"][-1].content == "Order QB-1001 is delivered."
    events = _read_events(log_path)
    error_events = [event for event in events if event["event"] == "error"]
    assert len(error_events) == 1
    assert error_events[0]["thread_id"] == "thread-r28b"
    assert sum(1 for event in events if event["event"] == "message_in") == 2
    assert sum(1 for event in events if event["event"] == "message_out") == 2


def test_R29a_uses_configured_model_setting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    calls: list[str] = []
    model = FakeChatModel(["Configured model reply."])

    def spy_get_model() -> FakeChatModel:
        calls.append("called")
        return model

    monkeypatch.setattr(cli, "get_model", spy_get_model)
    monkeypatch.setattr(cli, "Store", _make_store)
    iterator = iter(["Hello", "exit"])

    def fake_input(prompt: str = "") -> str:
        del prompt
        try:
            return next(iterator)
        except StopIteration as exc:
            raise EOFError from exc

    monkeypatch.setattr("builtins.input", fake_input)
    assert cli.main(["chat"]) == 0
    output = capsys.readouterr().out

    assert calls == ["called"]
    assert "Configured model reply." in output
    source = Path(cli.__file__).read_text(encoding="utf-8").lower()
    assert "gemini-" not in source
    agent_source = (ROOT / "copilot" / "agent.py").read_text(encoding="utf-8").lower()
    assert "gemini-" not in agent_source


def test_R29b_api_key_not_in_code_display_or_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = "feature2-sentinel-api-key-45678"
    monkeypatch.setenv("GOOGLE_API_KEY", secret)
    model = FakeChatModel([f"Reply containing {secret}"])
    _run_cli_chat(
        monkeypatch,
        tmp_path,
        model,
        [f"Message containing {secret}", "exit"],
    )

    output = capsys.readouterr().out
    log_text = (tmp_path / "logs" / "copilot.jsonl").read_text(encoding="utf-8")
    assert secret not in output
    assert secret not in log_text
    assert "[REDACTED]" in log_text
    for name in ("agent.py", "cli.py", "logs.py"):
        source = (ROOT / "copilot" / name).read_text(encoding="utf-8").lower()
        assert "gemini-" not in source
        assert secret not in source


def test_edge_empty_chat_new_and_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = FakeChatModel([])
    _run_cli_chat(monkeypatch, tmp_path, model, ["new", "exit"])

    output = capsys.readouterr().out
    assert output.strip() != ""
    assert model.received_messages == []


def test_edge_interleaved_chats_isolated_and_logged(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        [
            "Thread A noted QB-1001.",
            "Thread B has no earlier messages.",
            "Thread A remembers QB-1001.",
        ]
    )
    agent = build_agent(model, _make_store(), log_path=str(log_path))

    result_a1 = _invoke(agent, "My order is QB-1001", "thread-a")
    result_b = _invoke(agent, "What did I say?", "thread-b")
    result_a2 = _invoke(agent, "What did I say?", "thread-a")

    assert "QB-1001" in result_a1["messages"][-1].content
    assert "no earlier" in result_b["messages"][-1].content.lower()
    assert "QB-1001" in result_a2["messages"][-1].content
    assert "QB-1001" not in _all_message_text(model.received_messages[1])
    events = _read_events(log_path)
    thread_ids = {event["thread_id"] for event in events if "thread_id" in event}
    assert thread_ids == {"thread-a", "thread-b"}
    assert sum(1 for event in events if event["event"] == "message_in") == 3
    assert sum(1 for event in events if event["event"] == "message_out") == 3
    assert len({event["event"] for event in events}) >= 2


def test_edge_normal_tool_refusal_does_not_crash(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    store = _make_store()
    model = FakeChatModel(
        [
            tool_call("get_order", {"order_id": "QB-9999"}, "call-1"),
            "I could not find order QB-9999.",
            tool_call(
                "check_refund",
                {"order_id": "QB-1005", "sku": "F-102", "reason": "damaged"},
                "call-2",
            ),
            "Only delivered orders can be refunded.",
        ]
    )
    agent = build_agent(model, store, log_path=str(log_path))

    first = _invoke(agent, "Where is QB-9999?", "thread-refusal")
    second = _invoke(agent, "Refund F-102 on QB-1005?", "thread-refusal")

    assert first["messages"][-1].content == "I could not find order QB-9999."
    assert second["messages"][-1].content == "Only delivered orders can be refunded."
    events = _read_events(log_path)
    assert sum(1 for event in events if event["event"] == "tool_call") == 2
    assert not any(event["event"] == "error" for event in events)
