"""FastAPI backend for the QuickBasket customer assistant."""

from __future__ import annotations

import os
import re
import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from copilot.config import get_embeddings, get_model, get_vector_client
from copilot.customer_agent import (
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.knowledge import HelpSearch
from copilot.logs import log_event, sanitize_text
from copilot.store import Store

_WINDOW_SECONDS = 600
_MAX_WRONG_LOGINS = 5
_LOCKOUT_SECONDS = 600
_SAFETY_PATTERN = re.compile(
    r"(?i)\b(?:fire|smoke|spark|sparks|shock|burn|burnt|poison|poisoning|"
    r"vomit|vomiting|sick|hospital|aag|dhuan|dhuaan|bimar|bimaar|ulti)\b"
)
_LEGAL_PATTERN = re.compile(
    r"(?i)\b(?:lawyer|wakeel|court|police|legal|viral|social media|facebook|"
    r"tiktok)\b"
)
_HUMAN_PHRASES = (
    "human",
    "real person",
    "talk to someone",
    "talk to a person",
    "customer care",
    "manager",
    "agent se baat",
    "insaan se baat",
    "kisi se baat",
    "banday se baat",
)
_REASON_PRIORITIES = {
    "safety": "urgent",
    "legal": "high",
    "refund_review": "high",
    "chat_flagged": "high",
}


class LoginRequest(BaseModel):
    """Login request body."""

    customer_id: str
    last4: str


class ChatRequest(BaseModel):
    """Chat request body."""

    chat_id: str
    message: str


class _MinimalDesk:
    """Small in-memory desk fallback until Feature 6 supplies TicketDesk."""

    def __init__(self) -> None:
        self._tickets: dict[str, dict[str, Any]] = {}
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
        for ticket in self._tickets.values():
            if ticket["customer_id"] != customer_id:
                continue
            if ticket["status"] in {"resolved", "closed"}:
                continue
            same_order = order_id is not None and ticket["order_id"] == order_id
            same_reason_without_order = (
                order_id is None
                and ticket["order_id"] is None
                and ticket["reason"] == reason
            )
            if same_order or same_reason_without_order:
                return {
                    "ok": True,
                    "ticket_id": ticket["ticket_id"],
                    "status": ticket["status"],
                    "existing": True,
                }
        ticket_id = f"T-{self._next:04d}"
        self._next += 1
        self._tickets[ticket_id] = {
            "ticket_id": ticket_id,
            "customer_id": customer_id,
            "order_id": order_id,
            "category": category,
            "priority": priority or _REASON_PRIORITIES.get(reason, "normal"),
            "status": "open",
            "reason": reason,
            "summary": summary,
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
        ticket = self._tickets.get(ticket_id)
        return dict(ticket) if ticket is not None else None

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        keys = ("ticket_id", "status", "summary", "order_id", "staff_reply")
        return [
            {key: ticket.get(key) for key in keys}
            for ticket in self._tickets.values()
            if ticket["customer_id"] == customer_id
        ]


class _LazyHelpSearch:
    """Create the real help search from settings only on first use."""

    def __init__(self) -> None:
        self._search: HelpSearch | None = None

    def search(self, query: str) -> dict[str, Any]:
        if self._search is None:
            collection = (
                os.environ.get("QDRANT_COLLECTION", "").strip()
                or "quickbasket_help"
            )
            raw_min_score = os.environ.get("MIN_SCORE", "").strip()
            try:
                min_score = float(raw_min_score) if raw_min_score else 0.6
            except ValueError:
                min_score = 0.6
            self._search = HelpSearch(
                get_vector_client(),
                get_embeddings(),
                collection=collection,
                min_score=min_score,
            )
        return self._search.search(query)


def _default_desk() -> Any:
    """Use Feature 6 TicketDesk when present, else a minimal fallback."""
    try:
        from copilot.tickets import TicketDesk  # type: ignore[import-not-found]
    except Exception:
        return _MinimalDesk()
    return TicketDesk(":memory:")


def _normalize_message(text: str) -> str:
    """Lowercase and collapse whitespace for handover matching."""
    return re.sub(r"\s+", " ", text.casefold()).strip()


def detect_handover(message: str) -> str | None:
    """Return the T4 handover reason for a customer message, if any."""
    try:
        from copilot.tickets import detect_handover as desk_detect_handover
    except Exception:
        desk_detect_handover = None
    if desk_detect_handover is not None:
        try:
            return desk_detect_handover(message)
        except Exception:
            pass
    if not isinstance(message, str) or not message.strip():
        return None
    if _SAFETY_PATTERN.search(message):
        return "safety"
    if _LEGAL_PATTERN.search(message):
        return "legal"
    normalized = _normalize_message(message)
    if any(phrase in normalized for phrase in _HUMAN_PHRASES):
        return "asked_for_human"
    return None


def _extract_bearer_token(request: Request) -> str | None:
    """Read the Bearer token from Authorization without logging it."""
    header = request.headers.get("authorization", "")
    parts = header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def _masked_summary(message: str) -> str:
    """Return a safe 1-200 character ticket summary from a message."""
    text = sanitize_text(message)
    text = " ".join(text.split()).strip()
    if not text:
        return "Customer requested assistance"
    return text[:200]


def create_app(
    model: Any = None,
    store: Store | None = None,
    desk: Any = None,
    search: Any = None,
    customers: dict[str, dict[str, Any]] | None = None,
    log_path: str | Path = "logs/copilot.jsonl",
    frontend_origin: str | None = None,
    max_messages: int | None = None,
) -> FastAPI:
    """Create the customer assistant FastAPI application."""
    active_model = model if model is not None else get_model()
    active_store = store if store is not None else Store()
    active_desk = desk if desk is not None else _default_desk()
    active_search = search if search is not None else _LazyHelpSearch()
    active_customers = (
        customers if customers is not None else load_customers()
    )
    log_path_text = str(log_path)
    if frontend_origin is None:
        frontend_origin = os.environ.get(
            "FRONTEND_ORIGIN", "http://localhost:3000"
        )
    if max_messages is None:
        raw_max = os.environ.get("MAX_MESSAGES_PER_10_MIN", "").strip()
        try:
            max_messages = int(raw_max) if raw_max else 20
        except ValueError:
            max_messages = 20
    if max_messages <= 0:
        max_messages = 20

    agent = build_customer_agent(
        active_model,
        active_store,
        active_desk,
        active_search,
        active_customers,
        log_path=log_path_text,
    )

    sessions: dict[str, str] = {}
    wrong_logins: dict[str, list[float]] = {}
    locked_until: dict[str, float] = {}
    chat_messages: dict[str, list[float]] = {}

    def require_customer(request: Request) -> tuple[str, str]:
        token = _extract_bearer_token(request)
        if token is None or token not in sessions:
            raise HTTPException(status_code=401, detail="Not authenticated.")
        return sessions[token], token

    def is_locked(customer_id: str, now: float) -> bool:
        expiry = locked_until.get(customer_id)
        if expiry is None:
            return False
        if expiry <= now:
            locked_until.pop(customer_id, None)
            return False
        return True

    def consume_chat_quota(customer_id: str, now: float) -> None:
        recent = [
            stamp
            for stamp in chat_messages.get(customer_id, [])
            if now - stamp < _WINDOW_SECONDS
        ]
        if len(recent) >= int(max_messages):
            log_event(
                log_path_text,
                "rate_limited",
                level="WARNING",
                customer_id=customer_id,
            )
            raise HTTPException(
                status_code=429,
                detail="Too many messages. Please try again later.",
            )
        recent.append(now)
        chat_messages[customer_id] = recent

    app = FastAPI(title="QuickBasket Customer Assistant")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[frontend_origin] if frontend_origin else [],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        """Report backend health."""
        return {"status": "ok"}

    @app.post("/api/login")
    def login(payload: LoginRequest) -> dict[str, str]:
        """Authenticate a customer with ID and last four phone digits."""
        now = time.time()
        customer_id = (
            payload.customer_id.strip()
            if isinstance(payload.customer_id, str)
            else ""
        )
        if customer_id and is_locked(customer_id, now):
            log_event(
                log_path_text,
                "login",
                level="WARNING",
                customer_id=customer_id,
                ok=False,
            )
            raise HTTPException(
                status_code=429,
                detail="Too many login attempts. Please try again later.",
            )

        valid = check_login(
            active_customers, payload.customer_id, payload.last4
        )
        if not valid:
            if customer_id:
                attempts = [
                    stamp
                    for stamp in wrong_logins.get(customer_id, [])
                    if now - stamp < _WINDOW_SECONDS
                ]
                attempts.append(now)
                if len(attempts) >= _MAX_WRONG_LOGINS:
                    locked_until[customer_id] = now + _LOCKOUT_SECONDS
                    wrong_logins[customer_id] = []
                else:
                    wrong_logins[customer_id] = attempts
            log_event(
                log_path_text,
                "login",
                level="WARNING",
                customer_id=customer_id or "unknown",
                ok=False,
            )
            raise HTTPException(
                status_code=401, detail="Wrong customer ID or digits."
            )

        wrong_logins.pop(customer_id, None)
        locked_until.pop(customer_id, None)
        token = secrets.token_urlsafe(32)
        sessions[token] = customer_id
        customer = active_customers[customer_id]
        log_event(
            log_path_text,
            "login",
            level="INFO",
            customer_id=customer_id,
            ok=True,
        )
        return {
            "token": token,
            "customer_id": customer_id,
            "name": str(customer.get("name", "")),
        }

    @app.post("/api/logout")
    def logout(request: Request) -> dict[str, bool]:
        """Invalidate the current session token."""
        _customer_id, token = require_customer(request)
        sessions.pop(token, None)
        return {"ok": True}

    @app.get("/api/tickets")
    def tickets(request: Request) -> dict[str, list[dict[str, Any]]]:
        """List the logged-in customer's own tickets."""
        customer_id, _token = require_customer(request)
        try:
            customer_tickets = active_desk.for_customer(customer_id)
        except Exception as exc:
            log_event(
                log_path_text,
                "error",
                level="ERROR",
                where="tickets",
                customer_id=customer_id,
                error=sanitize_text(str(exc) or exc.__class__.__name__),
            )
            customer_tickets = []
        return {"tickets": list(customer_tickets)}

    @app.post("/api/chat")
    def chat(payload: ChatRequest, request: Request) -> dict[str, Any]:
        """Run one customer chat message with handover and safe fallback."""
        customer_id, _token = require_customer(request)
        now = time.time()
        consume_chat_quota(customer_id, now)
        chat_id = payload.chat_id.strip() if isinstance(payload.chat_id, str) else ""
        if not chat_id:
            raise HTTPException(status_code=400, detail="chat_id is required.")
        message = payload.message

        handover_ticket: dict[str, Any] | None = None
        reason = detect_handover(message)
        if reason is not None:
            try:
                summary = _masked_summary(message)
                result = active_desk.create(
                    customer_id=customer_id,
                    reason=reason,
                    summary=summary,
                    category="other",
                    priority=_REASON_PRIORITIES.get(reason, "normal"),
                    order_id=None,
                    chat_summary=sanitize_text(message)[:500],
                )
                if (
                    isinstance(result, dict)
                    and result.get("ok")
                    and result.get("ticket_id")
                ):
                    handover_ticket = {
                        "ticket_id": str(result["ticket_id"]),
                        "status": str(result.get("status", "open")),
                    }
                    log_event(
                        log_path_text,
                        "escalated",
                        level="INFO",
                        customer_id=customer_id,
                        reason=reason,
                        ticket_id=handover_ticket["ticket_id"],
                    )
                    log_event(
                        log_path_text,
                        "ticket_created",
                        level="INFO",
                        customer_id=customer_id,
                        ticket_id=handover_ticket["ticket_id"],
                        reason=reason,
                        priority=_REASON_PRIORITIES.get(reason, "normal"),
                    )
            except Exception as exc:
                log_event(
                    log_path_text,
                    "error",
                    level="ERROR",
                    where="handover",
                    customer_id=customer_id,
                    error=sanitize_text(str(exc) or exc.__class__.__name__),
                )

        try:
            result = chat_once(agent, customer_id, chat_id, message)
            reply = str(result.get("reply", ""))
            sources = list(result.get("sources", []))
            ticket = handover_ticket or result.get("ticket")
        except Exception as exc:
            log_event(
                log_path_text,
                "error",
                level="ERROR",
                where="chat",
                customer_id=customer_id,
                error=sanitize_text(str(exc) or exc.__class__.__name__),
            )
            reply = (
                "Sorry, something went wrong. "
                "Would you like me to create a ticket for our staff?"
            )
            sources = []
            ticket = handover_ticket

        if isinstance(ticket, dict) and ticket.get("ticket_id"):
            ticket_id = str(ticket["ticket_id"])
            status = str(ticket.get("status", "open"))
            closing = "Our team replies within 24 hours."
            if not (
                reply.rstrip().endswith(closing)
                and ticket_id in reply
                and status in reply
            ):
                suffix = f"Ticket {ticket_id} is {status}. {closing}"
                reply = f"{reply.rstrip()} {suffix}".strip()

        return {
            "chat_id": chat_id,
            "reply": reply,
            "sources": sources,
            "ticket": ticket,
        }

    return app
