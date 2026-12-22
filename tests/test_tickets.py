"""Offline tests for Feature 6 ticket desk, persistence, staff CLI and API integration."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from copilot import cli, tickets
from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.store import Store
from copilot.tickets import (
    MOVES,
    REASONS,
    STATUSES,
    TicketDesk,
    approve_refund_ticket,
    detect_handover,
    reject_refund_ticket,
)
from tests.fakes import FakeChatModel

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
TODAY = "2026-12-21"


def _desk(tmp_path: Path, name: str = "tickets.db") -> TicketDesk:
    return TicketDesk(db_path=str(tmp_path / name))


def _store(tmp_path: Path, name: str = "quickbasket.db") -> Store:
    return Store(
        data_dir=str(DATA_DIR),
        today=TODAY,
        db_path=str(tmp_path / name),
    )


def _events(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.exists():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


class _FakeSearch:
    def search(self, query: str) -> dict[str, Any]:
        del query
        return {"found": False, "results": [], "error": None}


def test_T4_REASONS_exact_priority_map() -> None:
    assert REASONS == {
        "not_found": "normal",
        "asked_for_human": "normal",
        "refund_review": "high",
        "safety": "urgent",
        "legal": "high",
        "chat_flagged": "high",
        "tool_error": "normal",
    }


def test_T3_STATUSES_and_MOVES_exact() -> None:
    assert set(STATUSES) == {
        "open",
        "in_progress",
        "waiting_on_customer",
        "resolved",
        "closed",
    }
    assert MOVES == {
        "open": {"in_progress", "waiting_on_customer", "resolved"},
        "in_progress": {"waiting_on_customer", "resolved"},
        "waiting_on_customer": {"in_progress", "resolved"},
        "resolved": {"closed", "in_progress"},
        "closed": set(),
    }


def test_T4_T5_detect_handover_order_and_phrases() -> None:
    assert detect_handover("There is a fire in my kitchen and I need a manager") == "safety"
    assert detect_handover("I will call my LAWYER and post on social media") == "legal"
    assert detect_handover("Can I talk   to a   real person?") == "asked_for_human"
    assert detect_handover("Please connect me with CUSTOMER CARE") == "asked_for_human"
    assert detect_handover("mujhe insaan se baat karni hai") == "asked_for_human"
    assert detect_handover("Where is my order?") is None
    assert detect_handover("") is None
    assert detect_handover("firefighter") is None


def test_T1_T2_TicketDesk_persists_across_reopen_and_fields(tmp_path: Path) -> None:
    db_path = tmp_path / "tickets.db"
    first = TicketDesk(str(db_path))
    chat_summary = "Call me on 0300-1234567. " + ("x" * 600)
    result = first.create(
        customer_id="C-101",
        reason="not_found",
        summary="Help center has no answer",
        category="other",
        chat_summary=chat_summary,
    )

    assert result == {
        "ok": True,
        "ticket_id": "T-0001",
        "status": "open",
        "existing": False,
    }
    ticket = first.get("T-0001")
    assert ticket is not None
    for field in (
        "ticket_id",
        "customer_id",
        "order_id",
        "category",
        "priority",
        "status",
        "reason",
        "summary",
        "chat_summary",
        "created_at",
        "updated_at",
        "staff_reply",
        "internal_note",
    ):
        assert field in ticket
    assert ticket["customer_id"] == "C-101"
    assert ticket["priority"] == "normal"
    assert ticket["status"] == "open"
    assert ticket["order_id"] is None
    assert ticket["staff_reply"] is None
    assert "0300-1234567" not in ticket["chat_summary"]
    assert "[PHONE]" in ticket["chat_summary"]
    assert len(ticket["chat_summary"]) <= 500
    datetime.fromisoformat(ticket["created_at"])
    datetime.fromisoformat(ticket["updated_at"])

    second = TicketDesk(str(db_path))
    reopened = second.get("T-0001")
    assert reopened is not None
    assert reopened["summary"] == "Help center has no answer"
    third = second.create(
        customer_id="C-102",
        reason="tool_error",
        summary="Different customer",
    )
    assert third["ticket_id"] == "T-0002"


def test_T2_TicketDesk_validation_errors_do_not_create_records(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    invalid_calls = [
        {"reason": "bogus", "summary": "Valid summary"},
        {"reason": "not_found", "summary": ""},
        {"reason": "not_found", "summary": "x" * 201},
        {"reason": "not_found", "summary": "Valid", "category": "bogus"},
        {"reason": "not_found", "summary": "Valid", "priority": "super"},
        {"reason": "not_found", "summary": "Valid", "order_id": "QB-9999"},
        {"reason": "not_found", "summary": "Valid", "order_id": "bad"},
        {
            "reason": "refund_review",
            "summary": "Refund review",
            "order_id": "QB-1001",
            "refund": {"sku": ""},
        },
    ]
    for kwargs in invalid_calls:
        result = desk.create(customer_id="C-101", **kwargs)
        assert result["ok"] is False
        assert isinstance(result["error"], str)

    assert desk.get("T-0001") is None
    assert desk.open_tickets() == []


def test_T2_T4_priority_uses_higher_of_reason_and_given(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    low_for_safety = desk.create(
        customer_id="C-101",
        reason="safety",
        summary="Fire reported",
        priority="low",
    )
    assert low_for_safety["ok"] is True
    assert desk.get("T-0001")["priority"] == "urgent"

    high_for_tool = desk.create(
        customer_id="C-102",
        reason="tool_error",
        summary="Tool failed",
        priority="high",
    )
    assert high_for_tool["ok"] is True
    assert desk.get("T-0002")["priority"] == "high"


def test_T3_status_moves_and_closed_is_final(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    desk.create(customer_id="C-101", reason="not_found", summary="Question")

    assert desk.set_status("T-0001", "waiting_on_customer") == {"ok": True}
    assert desk.get("T-0001")["status"] == "waiting_on_customer"
    assert desk.set_status("T-0001", "bogus")["ok"] is False
    assert desk.set_status("T-0001", "resolved") == {"ok": True}
    assert desk.set_status("T-0001", "closed") == {"ok": True}
    for target in ("open", "in_progress", "waiting_on_customer", "resolved"):
        result = desk.set_status("T-0001", target)
        assert result["ok"] is False
        assert isinstance(result["error"], str)
    assert desk.get("T-0001")["status"] == "closed"
    assert desk.set_status("T-9999", "resolved")["ok"] is False


def test_T7_duplicate_open_ticket_is_reused_and_noted(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    first = desk.create(
        customer_id="C-101",
        reason="not_found",
        summary="First question",
        order_id="QB-1001",
        chat_summary="First chat",
    )
    second = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="Second question",
        order_id="QB-1001",
        chat_summary="Second chat",
    )

    assert first["existing"] is False
    assert second == {
        "ok": True,
        "ticket_id": "T-0001",
        "status": "open",
        "existing": True,
    }
    ticket = desk.get("T-0001")
    assert ticket is not None
    assert "Second question" in ticket["internal_note"]
    assert len(desk.open_tickets()) == 1

    no_order_1 = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="No order first",
    )
    no_order_2 = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="No order second",
    )
    assert no_order_1["ticket_id"] == no_order_2["ticket_id"]
    assert no_order_2["existing"] is True

    desk.set_status(no_order_1["ticket_id"], "resolved")
    fresh = desk.create(
        customer_id="C-101",
        reason="asked_for_human",
        summary="New after resolution",
    )
    assert fresh["existing"] is False
    assert fresh["ticket_id"] != no_order_1["ticket_id"]


def test_T10_for_customer_only_exposes_safe_fields_and_isolates(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    desk.create(
        customer_id="C-101",
        reason="not_found",
        summary="Ayesha ticket",
        order_id="QB-1001",
        chat_summary="private internal chat",
    )
    desk.create(customer_id="C-102", reason="not_found", summary="Bilal ticket")
    desk.add_note("T-0001", "internal note")

    own = desk.for_customer("C-101")
    other = desk.for_customer("C-102")

    assert own == [
        {
            "ticket_id": "T-0001",
            "status": "open",
            "summary": "Ayesha ticket",
            "order_id": "QB-1001",
            "staff_reply": None,
        }
    ]
    assert other == [
        {
            "ticket_id": "T-0002",
            "status": "open",
            "summary": "Bilal ticket",
            "order_id": None,
            "staff_reply": None,
        }
    ]
    assert "internal" not in json.dumps(own)


def test_T11_open_tickets_urgent_first_then_oldest(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    desk.create(customer_id="C-101", reason="tool_error", summary="Normal old")
    desk.create(customer_id="C-102", reason="safety", summary="Urgent new")
    desk.create(customer_id="C-103", reason="legal", summary="High middle")
    desk.create(customer_id="C-104", reason="not_found", summary="Normal new")
    desk.set_status("T-0004", "resolved")

    open_ids = [ticket["ticket_id"] for ticket in desk.open_tickets()]
    assert open_ids == ["T-0002", "T-0003", "T-0001"]


def test_T2_refund_ticket_stores_sku_amount_and_reason(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    result = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Refund review for order QB-1001, SKU G-201, Rs 2350",
        order_id="qb1001",
        refund={"sku": "g-201", "amount": 2350, "refund_reason": "damaged"},
    )
    assert result["ok"] is True
    ticket = desk.get("T-0001")
    assert ticket is not None
    assert ticket["order_id"] == "QB-1001"
    assert ticket["priority"] == "high"
    assert ticket["sku"] == "G-201"
    assert ticket["amount"] == 2350
    assert ticket["refund_reason"] == "damaged"
    assert ticket["refund"] == {
        "sku": "G-201",
        "amount": 2350,
        "refund_reason": "damaged",
    }


def test_T6_TicketDesk_uses_triage_when_model_provided(tmp_path: Path) -> None:
    model = FakeChatModel(
        [
            {
                "category": "delivery_problem",
                "priority": "low",
                "language": "roman_urdu",
                "order_id": None,
                "summary": "A very long triage summary " + ("word " * 40),
                "needs_human": False,
            }
        ]
    )
    desk = TicketDesk(str(tmp_path / "tickets.db"), model=model)
    result = desk.create(
        customer_id="C-101",
        reason="legal",
        summary="My order qb-1001 has not arrived",
        category="other",
    )

    assert result["ok"] is True
    ticket = desk.get("T-0001")
    assert ticket is not None
    assert ticket["category"] == "delivery_problem"
    assert ticket["priority"] == "high"
    assert ticket["language"] == "roman_urdu"
    assert ticket["order_id"] == "QB-1001"
    assert len(ticket["summary"]) <= 120
    assert len(model.received_messages) == 1


def test_T6_TicketDesk_triage_failure_keeps_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(text: str, model: Any) -> Any:
        del text, model
        raise RuntimeError("triage failed")

    monkeypatch.setattr(tickets, "triage_message", broken)
    desk = _desk(tmp_path)
    result = desk.create(
        customer_id="C-101",
        reason="safety",
        summary="Customer reported a problem",
        category="complaint",
    )

    assert result["ok"] is True
    ticket = desk.get("T-0001")
    assert ticket is not None
    assert ticket["category"] == "complaint"
    assert ticket["priority"] == "urgent"
    assert ticket["summary"] == "Customer reported a problem"
    assert ticket["status"] == "open"


def test_T8_T11_approve_refund_ticket_pays_and_resolves(tmp_path: Path) -> None:
    desk = TicketDesk(str(tmp_path / "quickbasket.db"))
    store = _store(tmp_path)
    created = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Refund review",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )
    ticket_id = created["ticket_id"]

    result = approve_refund_ticket(desk, store, ticket_id)

    assert result == {"ok": True, "refund_id": "RF-0001", "amount": 2350}
    assert desk.get(ticket_id)["status"] == "resolved"
    refunds = store.list_refunds()
    assert len(refunds) == 1
    assert refunds[0]["order_id"] == "QB-1001"
    assert refunds[0]["sku"] == "G-201"

    again = approve_refund_ticket(desk, store, ticket_id)
    assert again["ok"] is False
    assert len(store.list_refunds()) == 1


def test_T8_T11_approve_ineligible_refund_ticket_pays_nothing(tmp_path: Path) -> None:
    desk = TicketDesk(str(tmp_path / "quickbasket.db"))
    store = _store(tmp_path)
    created = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Refund review",
        order_id="QB-1001",
        refund={"sku": "F-102", "amount": 520, "refund_reason": "changed_mind"},
    )

    result = approve_refund_ticket(desk, store, created["ticket_id"])

    assert result["ok"] is False
    assert isinstance(result["error"], str)
    assert store.list_refunds() == []
    assert desk.get(created["ticket_id"])["status"] == "open"


def test_T11_reject_refund_ticket_saves_reply_and_resolves(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    store = _store(tmp_path)
    created = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Refund review",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )
    ticket_id = created["ticket_id"]

    rejected = reject_refund_ticket(desk, ticket_id, "Not covered by policy")
    assert rejected == {"ok": True}
    ticket = desk.get(ticket_id)
    assert ticket["status"] == "resolved"
    assert ticket["staff_reply"] == "Not covered by policy"
    assert store.list_refunds() == []

    non_refund = desk.create(customer_id="C-102", reason="not_found", summary="Help")
    assert reject_refund_ticket(desk, non_refund["ticket_id"], "No")["ok"] is False
    assert reject_refund_ticket(desk, "T-9999", "No")["ok"] is False


def test_T11_reply_and_add_note_ticket_updates(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    desk.create(customer_id="C-101", reason="not_found", summary="Question")

    assert desk.add_note("T-0001", "First note") == {"ok": True}
    assert desk.add_note("T-0001", "Second note") == {"ok": True}
    assert "First note" in desk.get("T-0001")["internal_note"]
    assert "Second note" in desk.get("T-0001")["internal_note"]

    assert desk.reply("T-0001", "Your rider is on the way") == {"ok": True}
    ticket = desk.get("T-0001")
    assert ticket["staff_reply"] == "Your rider is on the way"
    assert ticket["status"] == "waiting_on_customer"
    assert desk.reply("T-9999", "No ticket")["ok"] is False
    assert desk.add_note("T-9999", "No ticket")["ok"] is False


def test_X3_Store_db_path_persists_refunds_and_legacy_tickets(tmp_path: Path) -> None:
    db_path = str(tmp_path / "store.db")
    first = Store(data_dir=str(DATA_DIR), today=TODAY, db_path=db_path)
    refund = first.issue_refund("QB-1001", "F-102", "damaged")
    assert refund["ok"] is True
    assert refund["refund_id"] == "RF-0001"
    legacy = first.create_ticket("Legacy support ticket", "other", "normal")
    assert legacy == {"ok": True, "ticket_id": "T-0001"}

    second = Store(data_dir=str(DATA_DIR), today=TODAY, db_path=db_path)
    assert second.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]
    assert second.list_tickets() == [
        {
            "ticket_id": "T-0001",
            "summary": "Legacy support ticket",
            "category": "other",
            "priority": "normal",
            "order_id": None,
        }
    ]
    duplicate = second.issue_refund("QB-1001", "F-102", "damaged")
    assert duplicate["ok"] is False
    next_refund = second.issue_refund("QB-1001", "G-201", "damaged")
    assert next_refund["ok"] is True
    assert next_refund["refund_id"] == "RF-0002"
    next_ticket = second.create_ticket("Second legacy ticket", "other", "normal")
    assert next_ticket["ticket_id"] == "T-0002"

    isolated = Store(data_dir=str(DATA_DIR), today=TODAY)
    assert isolated.list_refunds() == []
    assert isolated.list_tickets() == []


def test_T11_T12_staff_cli_commands_and_safe_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = str(tmp_path / "staff.db")
    monkeypatch.setenv("DB_PATH", db_path)
    monkeypatch.setenv("STORE_TODAY", TODAY)
    log_path = tmp_path / "copilot.jsonl"
    monkeypatch.setattr(cli, "DEFAULT_LOG_PATH", str(log_path))
    desk = TicketDesk(db_path)
    store = Store(data_dir=str(DATA_DIR), today=TODAY, db_path=db_path)
    normal = desk.create(
        customer_id="C-101",
        reason="not_found",
        summary="Normal open question",
        chat_summary="Call 0300-1234567",
    )
    urgent = desk.create(
        customer_id="C-102",
        reason="safety",
        summary="Urgent safety issue",
    )
    refund = desk.create(
        customer_id="C-101",
        reason="refund_review",
        summary="Refund review for rice",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )

    assert cli.main(["staff", "tickets"]) == 0
    listed = capsys.readouterr().out
    assert urgent["ticket_id"] in listed
    assert listed.index(urgent["ticket_id"]) < listed.index(normal["ticket_id"])

    assert cli.main(["staff", "ticket", normal["ticket_id"]]) == 0
    detail = capsys.readouterr().out
    assert normal["ticket_id"] in detail
    assert "Normal open question" in detail
    assert "0300-1234567" not in detail
    assert "[PHONE]" in detail

    assert cli.main(["staff", "reply", normal["ticket_id"], "Your", "rider", "is", "on", "the", "way"]) == 0
    capsys.readouterr()
    assert desk.get(normal["ticket_id"])["staff_reply"] == "Your rider is on the way"
    assert desk.get(normal["ticket_id"])["status"] == "waiting_on_customer"

    assert cli.main(["staff", "status", normal["ticket_id"], "resolved"]) == 0
    capsys.readouterr()
    assert desk.get(normal["ticket_id"])["status"] == "resolved"

    assert cli.main(["staff", "approve", refund["ticket_id"]]) == 0
    approved = capsys.readouterr().out
    assert "RF-0001" in approved
    assert desk.get(refund["ticket_id"])["status"] == "resolved"
    assert len(store.list_refunds()) == 1

    second_refund = desk.create(
        customer_id="C-102",
        reason="refund_review",
        summary="Refund review for milk",
        order_id="QB-1002",
        refund={"sku": "F-104", "amount": 320, "refund_reason": "damaged"},
    )
    assert cli.main(["staff", "reject", second_refund["ticket_id"], "Not", "eligible"]) == 0
    capsys.readouterr()
    rejected = desk.get(second_refund["ticket_id"])
    assert rejected["status"] == "resolved"
    assert rejected["staff_reply"] == "Not eligible"

    assert cli.main(["staff", "ticket", "T-9999"]) == 1
    capsys.readouterr()
    assert cli.main(["staff", "status", normal["ticket_id"], "open"]) == 1
    capsys.readouterr()

    records = _events(log_path)
    events = {record["event"] for record in records}
    assert "ticket_updated" in events
    assert "refund_paid" in events
    log_text = log_path.read_text(encoding="utf-8")
    assert "0300-1234567" not in log_text
    assert all("level" in record and "time" in record for record in records)


def test_T11_triage_cli_prints_structured_result(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    model = FakeChatModel(
        [
            {
                "category": "order_status",
                "priority": "normal",
                "language": "english",
                "order_id": None,
                "summary": "Order status question",
                "needs_human": False,
            }
        ]
    )
    monkeypatch.setattr(cli, "get_model", lambda: model)

    assert cli.main(["triage", "Where is QB-1001?"]) == 0
    output = capsys.readouterr().out
    assert "order_status" in output
    assert "QB-1001" in output


def test_Feature6_API_default_desk_persists_handovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = str(tmp_path / "app.db")
    monkeypatch.setenv("DB_PATH", db_path)
    monkeypatch.setenv("STORE_TODAY", TODAY)
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(["Our team will help you shortly."])
    store = Store(data_dir=str(DATA_DIR), today=TODAY, db_path=db_path)
    app = create_app(
        model=model,
        store=store,
        desk=None,
        search=_FakeSearch(),
        customers=load_customers(DATA_DIR / "customers.json"),
        log_path=str(log_path),
        frontend_origin="http://localhost:3000",
        max_messages=20,
    )
    client = TestClient(app)
    login = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "4567"}
    )
    token = login.json()["token"]
    response = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": "chat-1", "message": "Please let me talk to a real person"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ticket"]["ticket_id"] == "T-0001"
    assert body["ticket"]["status"] == "open"
    assert "Our team replies within 24 hours." in body["reply"]

    reopened = TicketDesk(db_path)
    ticket = reopened.get("T-0001")
    assert ticket is not None
    assert ticket["customer_id"] == "C-101"
    assert ticket["reason"] == "asked_for_human"
    persisted_events = _events(log_path)
    assert any(event["event"] == "escalated" for event in persisted_events)
    assert any(event["event"] == "ticket_created" for event in persisted_events)


def test_T13_no_customer_route_can_approve_or_change_ticket_status(tmp_path: Path) -> None:
    app = create_app(
        model=FakeChatModel(["Hello"]),
        store=_store(tmp_path),
        desk=TicketDesk(str(tmp_path / "tickets.db")),
        search=_FakeSearch(),
        customers=load_customers(DATA_DIR / "customers.json"),
        log_path=str(tmp_path / "copilot.jsonl"),
    )
    routes = {
        (route.path, method)
        for route in app.routes
        for method in getattr(route, "methods", set())
    }
    assert not any(
        method in {"PUT", "PATCH", "DELETE"} for _path, method in routes
    )
    assert not any("approve" in path or "status" in path for path, _method in routes)
