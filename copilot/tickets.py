"""SQLite ticket desk, handover detection and staff refund ticket actions."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import copilot.triage as _triage_module
from copilot.logs import sanitize_text
from copilot.store import normalize_order_id
from copilot.triage import TicketTriage, triage_message

REASONS = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}

STATUSES = {
    "open",
    "in_progress",
    "waiting_on_customer",
    "resolved",
    "closed",
}

MOVES = {
    "open": {"in_progress", "waiting_on_customer", "resolved"},
    "in_progress": {"waiting_on_customer", "resolved"},
    "waiting_on_customer": {"in_progress", "resolved"},
    "resolved": {"closed", "in_progress"},
    "closed": set(),
}

CATEGORIES = {
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
}
PRIORITIES = {"low", "normal", "high", "urgent"}
_PRIORITY_RANK = {"low": 0, "normal": 1, "high": 2, "urgent": 3}

_SAFETY_WORDS = (
    "fire",
    "smoke",
    "spark",
    "sparks",
    "shock",
    "burn",
    "burnt",
    "poison",
    "poisoning",
    "vomit",
    "vomiting",
    "sick",
    "hospital",
    "aag",
    "dhuan",
    "dhuaan",
    "bimar",
    "bimaar",
    "ulti",
)
_LEGAL_WORDS = (
    "lawyer",
    "wakeel",
    "court",
    "police",
    "legal",
    "viral",
    "social media",
    "facebook",
    "tiktok",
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
_SAFETY_PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(word) for word in _SAFETY_WORDS) + r")(?!\w)",
    re.IGNORECASE,
)
_LEGAL_PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(word) for word in _LEGAL_WORDS) + r")(?!\w)",
    re.IGNORECASE,
)
_HUMAN_PATTERNS = tuple(
    re.compile(r"(?<!\w)" + r"\s+".join(re.escape(part) for part in phrase.split()) + r"(?!\w)", re.IGNORECASE)
    for phrase in _HUMAN_PHRASES
)
_ORIGINAL_TRIAGE_MESSAGE = triage_message

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id TEXT UNIQUE NOT NULL,
    customer_id TEXT NOT NULL,
    order_id TEXT,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    summary TEXT NOT NULL,
    chat_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    staff_reply TEXT,
    internal_note TEXT NOT NULL DEFAULT '',
    language TEXT,
    needs_human INTEGER NOT NULL DEFAULT 0,
    sku TEXT,
    amount INTEGER,
    refund_reason TEXT,
    refund_json TEXT
)
"""


def _now() -> str:
    """Return an ISO timestamp with enough precision for updates."""
    return datetime.now().isoformat(timespec="microseconds")


def _higher_priority(first: str, second: str | None) -> str:
    """Return the higher of two valid priorities."""
    if second not in _PRIORITY_RANK:
        return first
    return second if _PRIORITY_RANK[second] > _PRIORITY_RANK[first] else first


def _normalize_ticket_id(ticket_id: str) -> str:
    """Normalize a ticket ID for lookup."""
    return str(ticket_id).strip().upper() if isinstance(ticket_id, str) else ""


def detect_handover(text: str) -> str | None:
    """Return the T4 handover reason for a message, in safety/legal/human order."""
    if not isinstance(text, str) or not text.strip():
        return None
    if _SAFETY_PATTERN.search(text):
        return "safety"
    if _LEGAL_PATTERN.search(text):
        return "legal"
    for pattern in _HUMAN_PATTERNS:
        if pattern.search(text):
            return "asked_for_human"
    return None


def _triage_candidate() -> Any:
    """Resolve the active triage_message, supporting monkeypatched tests."""
    if triage_message is not _ORIGINAL_TRIAGE_MESSAGE:
        return triage_message
    return _triage_module.triage_message


def _row_to_ticket(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Convert a SQLite row to a complete T2 ticket dictionary."""
    if row is None:
        return None
    data = dict(row)
    data.pop("id", None)
    data["needs_human"] = bool(data.get("needs_human"))
    refund_json = data.pop("refund_json", None)
    refund: dict[str, Any] | None = None
    if isinstance(refund_json, str) and refund_json:
        try:
            parsed = json.loads(refund_json)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            refund = parsed
    data["refund"] = refund
    return data


class TicketDesk:
    """SQLite-backed ticket desk with handover, dedupe and staff actions."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        model: Any = None,
        data_dir: str | Path = "data",
    ) -> None:
        self._db_path = str(db_path)
        self._model = model
        self._lock = threading.Lock()
        self._orders = self._load_order_ids(data_dir)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute(_CREATE_TABLE)
            self._conn.commit()

    @staticmethod
    def _load_order_ids(data_dir: str | Path) -> set[str]:
        """Load known order IDs for R15 validation."""
        orders_path = Path(data_dir) / "orders.json"
        if not orders_path.exists():
            return set()
        try:
            raw = json.loads(orders_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return set()
        if not isinstance(raw, list):
            return set()
        return {
            str(order.get("order_id"))
            for order in raw
            if isinstance(order, dict) and order.get("order_id")
        }

    def _validate_order_id(self, order_id: Any) -> str | None:
        """Return canonical known order ID or None."""
        if order_id is None:
            return None
        if not isinstance(order_id, str):
            return None
        if not order_id.strip():
            return None
        canonical = normalize_order_id(order_id)
        if canonical is None or canonical not in self._orders:
            return None
        return canonical

    def _run_triage(self, text: str) -> TicketTriage | None:
        """Run triage safely; any failure returns None for default fallback."""
        try:
            result = _triage_candidate()(sanitize_text(text), self._model)
        except Exception:
            return None
        return result if isinstance(result, TicketTriage) else None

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
        """Create or reuse an open ticket according to T2, T4, T6 and T7."""
        if not isinstance(customer_id, str) or not customer_id.strip():
            return {"ok": False, "error": "Customer ID is required."}
        customer_id = customer_id.strip()
        if reason not in REASONS:
            return {"ok": False, "error": "Invalid ticket reason."}
        if not isinstance(summary, str):
            return {"ok": False, "error": "Summary must be 1 to 200 characters."}
        summary = summary.strip()
        if not 1 <= len(summary) <= 200:
            return {"ok": False, "error": "Summary must be 1 to 200 characters."}
        if category not in CATEGORIES:
            return {"ok": False, "error": "Invalid ticket category."}
        if priority is not None and priority not in PRIORITIES:
            return {"ok": False, "error": "Invalid ticket priority."}

        canonical_order: str | None = None
        if order_id is not None and str(order_id).strip():
            canonical_order = self._validate_order_id(order_id)
            if canonical_order is None:
                return {"ok": False, "error": "Order not found."}

        clean_chat = sanitize_text(chat_summary if isinstance(chat_summary, str) else "")
        if len(clean_chat) > 500:
            clean_chat = clean_chat[:500]

        refund_data: dict[str, Any] | None = None
        sku_value: str | None = None
        amount_value: int | None = None
        refund_reason_value: str | None = None
        if refund is not None:
            if not isinstance(refund, dict):
                return {"ok": False, "error": "Invalid refund details."}
            sku_value = str(refund.get("sku", "")).strip().upper()
            amount_raw = refund.get("amount")
            if (
                not sku_value
                or not isinstance(amount_raw, int)
                or isinstance(amount_raw, bool)
                or amount_raw <= 0
            ):
                return {"ok": False, "error": "Invalid refund details."}
            amount_value = amount_raw
            refund_reason_value = str(refund.get("refund_reason", "")).strip()
            refund_data = {
                "sku": sku_value,
                "amount": amount_value,
                "refund_reason": refund_reason_value,
            }

        triage_text = f"{summary} {chat_summary if isinstance(chat_summary, str) else ''}".strip()
        triage = self._run_triage(triage_text)

        effective_priority = _higher_priority(REASONS[reason], priority)
        needs_human = False
        language: str | None = None
        if triage is not None:
            if self._model is not None and triage.category in CATEGORIES:
                category = triage.category
            elif triage.category in CATEGORIES and triage.category != "other":
                category = triage.category
            if self._model is not None and triage.summary.strip():
                summary = triage.summary.strip()[:200]
            effective_priority = _higher_priority(effective_priority, triage.priority)
            needs_human = bool(triage.needs_human)
            language = triage.language
            if canonical_order is None and triage.order_id:
                triage_order = self._validate_order_id(triage.order_id)
                if triage_order is not None:
                    canonical_order = triage_order

        with self._lock:
            existing = self._conn.execute(
                """
                SELECT * FROM tickets
                WHERE customer_id = ?
                  AND status NOT IN ('resolved', 'closed')
                  AND (
                    (? IS NOT NULL AND order_id = ?)
                    OR (? IS NULL AND order_id IS NULL AND reason = ?)
                  )
                ORDER BY id ASC
                LIMIT 1
                """,
                (
                    customer_id,
                    canonical_order,
                    canonical_order,
                    canonical_order,
                    reason,
                ),
            ).fetchone()
            if existing is not None:
                ticket_id = str(existing["ticket_id"])
                old_note = str(existing["internal_note"] or "")
                addition = f"Another handover: {sanitize_text(summary)}"
                new_note = f"{old_note}\n{addition}".strip() if old_note else addition
                self._conn.execute(
                    "UPDATE tickets SET internal_note = ?, updated_at = ? WHERE ticket_id = ?",
                    (new_note, _now(), ticket_id),
                )
                self._conn.commit()
                updated = self._conn.execute(
                    "SELECT status FROM tickets WHERE ticket_id = ?",
                    (ticket_id,),
                ).fetchone()
                return {
                    "ok": True,
                    "ticket_id": ticket_id,
                    "status": str(updated["status"]),
                    "existing": True,
                }

            row = self._conn.execute(
                "SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM tickets"
            ).fetchone()
            next_number = int(row["next_id"])
            ticket_id = f"T-{next_number:04d}"
            now = _now()
            self._conn.execute(
                """
                INSERT INTO tickets (
                    ticket_id, customer_id, order_id, category, priority, status,
                    reason, summary, chat_summary, created_at, updated_at,
                    staff_reply, internal_note, language, needs_human, sku,
                    amount, refund_reason, refund_json
                ) VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, NULL, '', ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    customer_id,
                    canonical_order,
                    category,
                    effective_priority,
                    reason,
                    summary,
                    clean_chat,
                    now,
                    now,
                    language,
                    1 if needs_human else 0,
                    sku_value,
                    amount_value,
                    refund_reason_value,
                    json.dumps(refund_data, ensure_ascii=False)
                    if refund_data is not None
                    else None,
                ),
            )
            self._conn.commit()

        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "open",
            "existing": False,
        }

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        """Return every field of one ticket, or None."""
        normalized = _normalize_ticket_id(ticket_id)
        if not normalized:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ?", (normalized,)
            ).fetchone()
        return _row_to_ticket(row)

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        """Return only the five safe customer-facing fields for one customer."""
        if not isinstance(customer_id, str):
            return []
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT ticket_id, status, summary, order_id, staff_reply
                FROM tickets
                WHERE customer_id = ?
                ORDER BY id ASC
                """,
                (customer_id.strip(),),
            ).fetchall()
        return [
            {
                "ticket_id": str(row["ticket_id"]),
                "status": str(row["status"]),
                "summary": str(row["summary"]),
                "order_id": row["order_id"],
                "staff_reply": row["staff_reply"],
            }
            for row in rows
        ]

    def open_tickets(self) -> list[dict[str, Any]]:
        """List open tickets urgent-first, then oldest-first."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM tickets
                WHERE status NOT IN ('resolved', 'closed')
                ORDER BY
                    CASE priority
                        WHEN 'urgent' THEN 0
                        WHEN 'high' THEN 1
                        WHEN 'normal' THEN 2
                        WHEN 'low' THEN 3
                        ELSE 4
                    END ASC,
                    id ASC
                """
            ).fetchall()
        return [
            ticket
            for ticket in (_row_to_ticket(row) for row in rows)
            if ticket is not None
        ]

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        """Change a ticket status only when T3 allows the move."""
        normalized = _normalize_ticket_id(ticket_id)
        if not normalized:
            return {"ok": False, "error": "Ticket not found."}
        if status not in STATUSES:
            return {"ok": False, "error": "Invalid ticket status."}
        with self._lock:
            row = self._conn.execute(
                "SELECT status FROM tickets WHERE ticket_id = ?", (normalized,)
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "Ticket not found."}
            current = str(row["status"])
            if status not in MOVES.get(current, set()):
                return {
                    "ok": False,
                    "error": f"Cannot change ticket from {current} to {status}.",
                }
            self._conn.execute(
                "UPDATE tickets SET status = ?, updated_at = ? WHERE ticket_id = ?",
                (status, _now(), normalized),
            )
            self._conn.commit()
        return {"ok": True}

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Save a staff reply and move the ticket to waiting_on_customer."""
        normalized = _normalize_ticket_id(ticket_id)
        if not normalized:
            return {"ok": False, "error": "Ticket not found."}
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "Reply text is required."}
        with self._lock:
            row = self._conn.execute(
                "SELECT status FROM tickets WHERE ticket_id = ?", (normalized,)
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "Ticket not found."}
            current_status = str(row["status"])
            if current_status in {"resolved", "closed"}:
                return {
                    "ok": False,
                    "error": "Resolved or closed tickets cannot be replied to.",
                }
            self._conn.execute(
                """
                UPDATE tickets
                SET staff_reply = ?, status = 'waiting_on_customer', updated_at = ?
                WHERE ticket_id = ?
                """,
                (sanitize_text(text.strip()), _now(), normalized),
            )
            self._conn.commit()
        return {"ok": True}

    def add_note(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Append text to a ticket's internal note."""
        normalized = _normalize_ticket_id(ticket_id)
        if not normalized:
            return {"ok": False, "error": "Ticket not found."}
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "Note text is required."}
        with self._lock:
            row = self._conn.execute(
                "SELECT internal_note FROM tickets WHERE ticket_id = ?",
                (normalized,),
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "Ticket not found."}
            old_note = str(row["internal_note"] or "")
            note = sanitize_text(text.strip())
            new_note = f"{old_note}\n{note}".strip() if old_note else note
            self._conn.execute(
                "UPDATE tickets SET internal_note = ?, updated_at = ? WHERE ticket_id = ?",
                (new_note, _now(), normalized),
            )
            self._conn.commit()
        return {"ok": True}


def approve_refund_ticket(
    desk: Any,
    store: Any,
    ticket_id: str,
) -> dict[str, Any]:
    """Recheck all refund rules and pay a refund ticket if still eligible."""
    ticket = desk.get(ticket_id)
    if not isinstance(ticket, dict):
        return {"ok": False, "error": "Ticket not found."}
    if ticket.get("reason") != "refund_review":
        return {"ok": False, "error": "Ticket is not a refund ticket."}
    if ticket.get("status") in {"resolved", "closed"}:
        return {"ok": False, "error": "Ticket is already resolved or closed."}
    if ticket.get("status") not in MOVES or "resolved" not in MOVES.get(
        str(ticket.get("status")), set()
    ):
        return {"ok": False, "error": "Ticket status cannot be resolved."}

    refund = ticket.get("refund")
    sku = ticket.get("sku")
    refund_reason = ticket.get("refund_reason")
    if isinstance(refund, dict):
        sku = sku or refund.get("sku")
        refund_reason = refund_reason or refund.get("refund_reason")
    order_id = ticket.get("order_id")
    if not isinstance(sku, str) or not sku or not isinstance(refund_reason, str):
        return {"ok": False, "error": "Refund ticket details are incomplete."}
    if not isinstance(order_id, str) or not order_id:
        return {"ok": False, "error": "Refund ticket has no order ID."}

    issued = store.issue_refund(order_id, sku, refund_reason)
    if not isinstance(issued, dict) or not issued.get("ok"):
        error = (
            issued.get("error", "Refund is not eligible.")
            if isinstance(issued, dict)
            else "Refund is not eligible."
        )
        return {"ok": False, "error": str(error)}

    moved = desk.set_status(ticket["ticket_id"], "resolved")
    if not isinstance(moved, dict) or not moved.get("ok"):
        error = (
            moved.get("error", "Could not resolve ticket.")
            if isinstance(moved, dict)
            else "Could not resolve ticket."
        )
        return {"ok": False, "error": str(error)}
    return {
        "ok": True,
        "refund_id": issued["refund_id"],
        "amount": issued["amount"],
    }


def reject_refund_ticket(
    desk: Any,
    ticket_id: str,
    reason: str,
) -> dict[str, Any]:
    """Reply with the rejection reason and resolve a refund ticket."""
    ticket = desk.get(ticket_id)
    if not isinstance(ticket, dict):
        return {"ok": False, "error": "Ticket not found."}
    if ticket.get("reason") != "refund_review":
        return {"ok": False, "error": "Ticket is not a refund ticket."}
    if ticket.get("status") in {"resolved", "closed"}:
        return {"ok": False, "error": "Ticket is already resolved or closed."}
    if not isinstance(reason, str) or not reason.strip():
        return {"ok": False, "error": "Rejection reason is required."}

    replied = desk.reply(ticket_id, reason.strip())
    if not isinstance(replied, dict) or not replied.get("ok"):
        error = (
            replied.get("error", "Could not reply to ticket.")
            if isinstance(replied, dict)
            else "Could not reply to ticket."
        )
        return {"ok": False, "error": str(error)}
    resolved = desk.set_status(ticket_id, "resolved")
    if not isinstance(resolved, dict) or not resolved.get("ok"):
        error = (
            resolved.get("error", "Could not resolve ticket.")
            if isinstance(resolved, dict)
            else "Could not resolve ticket."
        )
        return {"ok": False, "error": str(error)}
    return {"ok": True}
