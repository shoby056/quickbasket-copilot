"""Offline API tests for Feature 5 customer backend (A1-A12)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.store import Store
from tests.fakes import FakeChatModel, tool_call

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
TODAY = "2026-12-21"


class FakeDesk:
    """Small offline ticket desk for API tests."""

    _PRIORITIES = {
        "safety": "urgent",
        "legal": "high",
        "refund_review": "high",
    }

    def __init__(self) -> None:
        self.tickets: dict[str, dict[str, Any]] = {}
        self._next = 1

    def create(
        self,
        customer_id: str,
        reason: str,
        summary: str,
        category: str = "other",
        priority: str | None = None,
        order_id: str | None = None,
        chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ticket_id = f"T-{self._next:04d}"
        self._next += 1
        self.tickets[ticket_id] = {
            "ticket_id": ticket_id,
            "customer_id": customer_id,
            "reason": reason,
            "summary": summary,
            "category": category,
            "priority": priority or self._PRIORITIES.get(reason, "normal"),
            "status": "open",
            "order_id": order_id,
            "chat_summary": chat_summary,
            "staff_reply": None,
            "refund": refund,
        }
        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "open",
            "existing": False,
        }

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        return self.tickets.get(ticket_id)

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        keys = ("ticket_id", "status", "summary", "order_id", "staff_reply")
        return [
            {key: ticket[key] for key in keys}
            for ticket in self.tickets.values()
            if ticket["customer_id"] == customer_id
        ]


class FakeSearch:
    """Offline search stub."""

    def __init__(self, result: dict[str, Any] | Exception) -> None:
        self.result = result
        self.queries: list[str] = []

    def search(self, query: str) -> dict[str, Any]:
        self.queries.append(query)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _make_store() -> Store:
    return Store(data_dir=str(DATA_DIR), today=TODAY)


def _make_client(
    tmp_path: Path,
    model: FakeChatModel | None = None,
    *,
    desk: FakeDesk | None = None,
    search: FakeSearch | None = None,
    frontend_origin: str = "http://localhost:3000",
    max_messages: int = 20,
) -> tuple[TestClient, FakeDesk, Path]:
    active_desk = desk or FakeDesk()
    log_path = tmp_path / "copilot.jsonl"
    app = create_app(
        model=model or FakeChatModel(["Hello"]),
        store=_make_store(),
        desk=active_desk,
        search=search or FakeSearch({"found": False, "results": [], "error": None}),
        customers=load_customers(DATA_DIR / "customers.json"),
        log_path=str(log_path),
        frontend_origin=frontend_origin,
        max_messages=max_messages,
    )
    return TestClient(app), active_desk, log_path


def _login(client: TestClient, customer_id: str = "C-101", last4: str = "4567") -> str:
    response = client.post(
        "/api/login", json={"customer_id": customer_id, "last4": last4}
    )
    assert response.status_code == 200
    return response.json()["token"]


def _events(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.exists():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_A8a_health() -> None:
    client, _, _ = _make_client(Path("."))
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_A1_A2_A8b_login_wrong_and_token_shape(tmp_path: Path) -> None:
    client, _, log_path = _make_client(tmp_path)

    first = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "4567"}
    )
    assert first.status_code == 200
    body = first.json()
    assert body["customer_id"] == "C-101"
    assert body["name"] == "Ayesha Siddiqui"
    token = body["token"]
    assert isinstance(token, str) and len(token) >= 32

    second = _login(client)
    assert second != token

    wrong_digits = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "0000"}
    )
    wrong_id = client.post(
        "/api/login", json={"customer_id": "C-999", "last4": "4567"}
    )
    for response in (wrong_digits, wrong_id):
        assert response.status_code == 401
        assert response.json() == {"detail": "Wrong customer ID or digits."}

    log_text = log_path.read_text(encoding="utf-8")
    assert token not in log_text
    assert second not in log_text
    events = _events(log_path)
    logins = [event for event in events if event["event"] == "login"]
    assert any(event["ok"] is True and event["level"] == "INFO" for event in logins)
    assert any(
        event["ok"] is False
        and event["level"] == "WARNING"
        and event["customer_id"] == "C-101"
        for event in logins
    )
    assert all("customer_id" in event for event in logins)


def test_A1b_login_lockout_after_five_wrong_attempts(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)

    for _ in range(5):
        response = client.post(
            "/api/login", json={"customer_id": "C-101", "last4": "0000"}
        )
        assert response.status_code == 401

    locked = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "4567"}
    )
    assert locked.status_code == 429

    other = client.post(
        "/api/login", json={"customer_id": "C-102", "last4": "5678"}
    )
    assert other.status_code == 200


def test_A2_A10_auth_and_logout(tmp_path: Path) -> None:
    client, _, _ = _make_client(tmp_path)

    for method, path, body in (
        ("post", "/api/chat", {"chat_id": "c1", "message": "hi"}),
        ("get", "/api/tickets", None),
        ("post", "/api/logout", None),
    ):
        kwargs = {"headers": {"Authorization": "Bearer bad-token"}}
        if body is not None:
            kwargs["json"] = body
        response = getattr(client, method)(path, **kwargs)
        assert response.status_code == 401

    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/tickets", headers=headers).status_code == 200
    logout = client.post("/api/logout", headers=headers)
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}
    assert client.get("/api/tickets", headers=headers).status_code == 401


def test_A8c_tickets_endpoint_is_isolated_per_customer(tmp_path: Path) -> None:
    desk = FakeDesk()
    desk.create("C-101", "not_found", "Ayesha ticket")
    desk.create("C-102", "not_found", "Bilal ticket")
    client, _, _ = _make_client(tmp_path, desk=desk)
    headers = {"Authorization": f"Bearer {_login(client)}"}

    response = client.get("/api/tickets", headers=headers)

    assert response.status_code == 200
    tickets = response.json()["tickets"]
    assert [ticket["summary"] for ticket in tickets] == ["Ayesha ticket"]
    assert "customer_id" not in tickets[0]


def test_A8d_A9_chat_with_search_sources(tmp_path: Path) -> None:
    search = FakeSearch(
        {
            "found": True,
            "results": [
                {
                    "text": "Refunds take 3 to 5 working days.",
                    "source": "Refund policy › How refunds are paid",
                    "file": "07-refund-policy.md",
                    "score": 0.9,
                }
            ],
            "error": None,
        }
    )
    model = FakeChatModel(
        [
            tool_call("search_help", {"query": "refund days"}),
            "From: Refund policy, refunds take 3 to 5 working days.",
        ]
    )
    client, _, _ = _make_client(tmp_path, model=model, search=search)
    headers = {"Authorization": f"Bearer {_login(client)}"}

    response = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "How long do refunds take?"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["chat_id"] == "chat-1"
    assert body["reply"].startswith("From: Refund policy")
    assert body["sources"] == ["Refund policy › How refunds are paid"]
    assert body["ticket"] is None


def test_A9_chat_ticket_suffix(tmp_path: Path) -> None:
    model = FakeChatModel(
        [
            tool_call(
                "create_ticket",
                {
                    "summary": "Customer needs staff",
                    "reason": "asked_for_human",
                    "order_id": None,
                },
            ),
            "I have passed this to our team.",
        ]
    )
    client, desk, _ = _make_client(tmp_path, model=model)
    headers = {"Authorization": f"Bearer {_login(client)}"}

    response = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "I need a human"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert "T-0001" in body["reply"]
    assert "open" in body["reply"]
    assert body["reply"].rstrip().endswith("Our team replies within 24 hours.")


def test_A9_handover_before_agent_creates_ticket(tmp_path: Path) -> None:
    model = FakeChatModel(["A support ticket has been opened."])
    client, desk, _ = _make_client(tmp_path, model=model)
    headers = {"Authorization": f"Bearer {_login(client)}"}

    response = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "Please let me talk to a real person"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ticket"]["ticket_id"] == "T-0001"
    assert body["ticket"]["status"] == "open"
    assert "Our team replies within 24 hours." in body["reply"]
    ticket = desk.get("T-0001")
    assert ticket is not None
    assert ticket["reason"] == "asked_for_human"
    assert ticket["customer_id"] == "C-101"


def test_A10b_cors_allows_only_frontend_origin(tmp_path: Path) -> None:
    client, _, _ = _make_client(
        tmp_path, frontend_origin="http://localhost:3000"
    )

    allowed = client.get(
        "/api/health", headers={"Origin": "http://localhost:3000"}
    )
    denied = client.get("/api/health", headers={"Origin": "http://evil.example"})

    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "access-control-allow-origin" not in denied.headers


def test_A10c_rate_limit_chat_and_warning_log(tmp_path: Path) -> None:
    model = FakeChatModel(["First", "Second"])
    client, _, log_path = _make_client(tmp_path, model=model, max_messages=2)
    headers = {"Authorization": f"Bearer {_login(client)}"}

    for message in ("one", "two"):
        response = client.post(
            "/api/chat",
            headers=headers,
            json={"chat_id": "chat-1", "message": message},
        )
        assert response.status_code == 200

    limited = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "three"},
    )
    assert limited.status_code == 429
    events = [e for e in _events(log_path) if e["event"] == "rate_limited"]
    assert len(events) == 1
    assert events[0]["level"] == "WARNING"
    assert events[0]["customer_id"] == "C-101"


def test_A11_agent_failure_returns_safe_apology(tmp_path: Path) -> None:
    model = FakeChatModel([])
    client, _, log_path = _make_client(tmp_path, model=model)
    headers = {"Authorization": f"Bearer {_login(client)}"}

    response = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "hello"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["chat_id"] == "chat-1"
    lowered = body["reply"].lower()
    assert "sorry" in lowered or "apolog" in lowered
    assert "ticket" in lowered
    assert body["sources"] == []
    assert body["ticket"] is None
    events = _events(log_path)
    assert any(event["event"] == "error" for event in events)
    assert all("customer_id" in event for event in events)


def test_A12_chat_logs_include_customer_id_and_no_secrets(tmp_path: Path) -> None:
    desk = FakeDesk()
    model = FakeChatModel(
        [
            tool_call(
                "create_ticket",
                {
                    "summary": "Need help",
                    "reason": "not_found",
                    "order_id": None,
                },
            ),
            "Ticket created.",
        ]
    )
    client, _, log_path = _make_client(tmp_path, model=model, desk=desk)
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "chat-1", "message": "My phone is 0300-1234567"},
    )

    log_text = log_path.read_text(encoding="utf-8")
    assert token not in log_text
    assert "0300-1234567" not in log_text
    events = _events(log_path)
    customer_events = [e for e in events if e["event"] != "error"]
    assert customer_events
    assert all("customer_id" in event for event in events)
    assert any(event["event"] == "ticket_created" for event in events)
