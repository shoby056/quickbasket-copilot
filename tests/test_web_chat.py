"""Offline tests for Feature 7 customer web chat (W1-W8)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, tool_call

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
WEB_DIR = ROOT / "web"
TODAY = "2026-12-21"


class FakeSearch:
    """Offline help search returning a scripted result."""

    def __init__(self, result: dict[str, Any]) -> None:
        self.result = result
        self.queries: list[str] = []

    def search(self, query: str) -> dict[str, Any]:
        self.queries.append(query)
        return self.result


def _web(name: str) -> str:
    return (WEB_DIR / name).read_text(encoding="utf-8")


def _make_client(
    tmp_path: Path,
    model: FakeChatModel | None = None,
    *,
    desk: TicketDesk | None = None,
    search: FakeSearch | None = None,
) -> tuple[TestClient, TicketDesk]:
    active_desk = desk or TicketDesk(":memory:")
    app = create_app(
        model=model or FakeChatModel(["Hello from QuickBasket."]),
        store=Store(data_dir=str(DATA_DIR), today=TODAY),
        desk=active_desk,
        search=search
        or FakeSearch({"found": False, "results": [], "error": None}),
        customers=load_customers(DATA_DIR / "customers.json"),
        log_path=str(tmp_path / "copilot.jsonl"),
        frontend_origin="http://localhost:3000",
        max_messages=20,
    )
    return TestClient(app), active_desk


def _login(client: TestClient) -> str:
    response = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "4567"}
    )
    assert response.status_code == 200
    return response.json()["token"]


def test_W8_page_and_assets_are_served_without_secrets(tmp_path: Path) -> None:
    client, _desk = _make_client(tmp_path)

    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "<!doctype html" in page.text.lower()
    assert "viewport" in page.text.lower()

    script = client.get("/app.js")
    styles = client.get("/styles.css")
    assert script.status_code == 200
    assert styles.status_code == 200
    assert "javascript" in script.headers["content-type"]

    combined = (page.text + script.text + styles.text).lower()
    for marker in (
        "google_api_key",
        "qdrant_api_key",
        "qdrant_url",
        "embedding_model",
        "api_key=",
        ".env",
        "sk-",
    ):
        assert marker not in combined
    for document in (page.text, script.text):
        assert "http://" not in document
        assert "https://" not in document

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}


def test_W1_login_screen_and_login_errors(tmp_path: Path) -> None:
    page = _web("index.html")
    script = _web("app.js")

    for token in (
        "login-view",
        "login-form",
        'id="customer-id"',
        'id="last4"',
        'id="login-error"',
        "Last 4",
    ):
        assert token in page
    assert 'maxlength="4"' in page
    assert "/api/login" in script
    assert "sessionStorage" in script
    assert "login-error" in script
    assert "detail" in script

    client, _desk = _make_client(tmp_path)
    wrong = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "0000"}
    )
    assert wrong.status_code == 401
    assert wrong.json() == {"detail": "Wrong customer ID or digits."}

    token = _login(client)
    assert isinstance(token, str) and token


def test_W2_chat_screen_and_loading_state(tmp_path: Path) -> None:
    page = _web("index.html")
    script = _web("app.js")

    for token in (
        "chat-view",
        "conversation",
        "message-input",
        "send-button",
        "typing-indicator",
    ):
        assert token in page
    assert "typing" in page.lower()
    assert "/api/chat" in script
    assert "disabled" in script
    assert "textContent" in script

    client, _desk = _make_client(tmp_path)
    token = _login(client)
    response = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": "chat-1", "message": "Hello"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "Hello from QuickBasket."
    assert body["sources"] == []
    assert body["ticket"] is None


def test_W3_sources_are_displayed_under_answers(tmp_path: Path) -> None:
    script = _web("app.js")
    assert "sources" in script
    assert "source" in script.lower()
    assert "textContent" in script

    search = FakeSearch(
        {
            "found": True,
            "results": [
                {
                    "text": "Refunds are paid within three days.",
                    "source": "Refund policy > How refunds are paid",
                    "file": "07-refund-policy.md",
                    "score": 0.95,
                }
            ],
            "error": None,
        }
    )
    model = FakeChatModel(
        [
            tool_call("search_help", {"query": "refund"}),
            "From: Refund policy, refunds are paid within three days.",
        ]
    )
    client, _desk = _make_client(tmp_path, model=model, search=search)
    token = _login(client)

    response = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": "chat-1", "message": "How do refunds work?"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["sources"] == ["Refund policy > How refunds are paid"]
    assert "Refund policy" in body["reply"]


def test_W4_created_ticket_number_and_status_are_returned(tmp_path: Path) -> None:
    script = _web("app.js")
    assert "ticket" in script.lower()
    assert "ticket_id" in script
    assert "status" in script

    model = FakeChatModel(
        [
            tool_call(
                "create_ticket",
                {
                    "summary": "Customer needs help with an order",
                    "reason": "not_found",
                    "order_id": None,
                },
            ),
            "I have created a ticket for you.",
        ]
    )
    client, desk = _make_client(tmp_path, model=model)
    token = _login(client)

    response = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": "chat-1", "message": "Where is my order?"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert "T-0001" in body["reply"]
    assert "Our team replies within 24 hours." in body["reply"]
    assert desk.get("T-0001") is not None


def test_W5_my_tickets_view_and_customer_isolation(tmp_path: Path) -> None:
    page = _web("index.html")
    script = _web("app.js")
    for token in ("tickets-button", "tickets-panel", "tickets-list"):
        assert token in page
    assert "/api/tickets" in script
    assert "staff_reply" in script
    assert "No tickets" in script or "no tickets" in script

    desk = TicketDesk(":memory:")
    own = desk.create("C-101", "not_found", "My open ticket")
    desk.create("C-102", "not_found", "Another customer's ticket")
    desk.reply(own["ticket_id"], "We are checking this now.")
    client, _desk = _make_client(tmp_path, desk=desk)
    token = _login(client)

    response = client.get(
        "/api/tickets", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    tickets = response.json()["tickets"]
    assert tickets == [
        {
            "ticket_id": own["ticket_id"],
            "status": "waiting_on_customer",
            "summary": "My open ticket",
            "order_id": None,
            "staff_reply": "We are checking this now.",
        }
    ]
    assert "Another customer" not in json.dumps(tickets)


def test_W6_talk_to_person_button_creates_handover(tmp_path: Path) -> None:
    page = _web("index.html")
    script = _web("app.js")
    assert "talk-button" in page
    assert "Talk to a person" in page
    assert "talk to a person" in script.lower()

    client, desk = _make_client(
        tmp_path, model=FakeChatModel(["I am connecting you to our team."])
    )
    token = _login(client)

    response = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"chat_id": "chat-1", "message": "I want to talk to a person"},
    )

    assert response.status_code == 200
    body = response.json()
    ticket_id = body["ticket"]["ticket_id"]
    ticket = desk.get(ticket_id)
    assert ticket is not None
    assert ticket["reason"] == "asked_for_human"
    assert body["ticket"]["status"] == "open"
    assert "Our team replies within 24 hours." in body["reply"]


def test_W7_new_chat_and_logout_behaviour(tmp_path: Path) -> None:
    page = _web("index.html")
    script = _web("app.js")
    assert "new-chat-button" in page
    assert "logout-button" in page
    assert "/api/logout" in script
    assert "sessionStorage.removeItem" in script
    assert "newChat" in script or "new-chat" in script
    assert "chat_id" in script

    client, _desk = _make_client(tmp_path)
    token = _login(client)
    response = client.post(
        "/api/logout", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    expired = client.get(
        "/api/tickets", headers={"Authorization": f"Bearer {token}"}
    )
    assert expired.status_code == 401


def test_W8_mobile_layout_and_safe_text_rendering() -> None:
    page = _web("index.html")
    styles = _web("styles.css")
    script = _web("app.js")

    assert 'name="viewport"' in page
    assert "width=device-width" in page
    assert "@media" in styles
    assert "max-width" in styles
    assert "overflow-wrap" in styles or "word-break" in styles
    assert "innerHTML" not in script
    assert "textContent" in script
    assert "dir" in script.lower()
    assert "/api/" in script
