"""Plain-Python store layer for QuickBasket Support Copilot."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import date
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii

_ORDER_ID_PATTERN = re.compile(r"#?(?i:QB)[- ]?(\d{4})")
_REFUND_REASONS = {
    "damaged",
    "wrong_item",
    "missing",
    "expired",
    "not_working",
    "changed_mind",
}
_ALLOWED_REASONS_BY_CATEGORY = {
    "fresh": {"damaged", "wrong_item", "missing", "expired"},
    "grocery": {
        "damaged",
        "wrong_item",
        "missing",
        "expired",
        "changed_mind",
    },
    "household": {"damaged", "wrong_item", "missing", "changed_mind"},
    "electronics": {"damaged", "wrong_item", "missing", "not_working"},
}
_TICKET_CATEGORIES = {
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
}
_TICKET_PRIORITIES = {"low", "normal", "high", "urgent"}
_STORE_TICKETS_TABLE = """
CREATE TABLE IF NOT EXISTS phase1_tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id TEXT UNIQUE NOT NULL,
    summary TEXT NOT NULL,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    order_id TEXT
)
"""
_STORE_REFUNDS_TABLE = """
CREATE TABLE IF NOT EXISTS phase1_refunds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    refund_id TEXT UNIQUE NOT NULL,
    order_id TEXT NOT NULL,
    sku TEXT NOT NULL,
    reason TEXT NOT NULL,
    amount INTEGER NOT NULL
)
"""


def _next_number_from_ids(ids: list[str], prefix: str) -> int:
    """Return the next sequence number after stored IDs like RF-0001."""
    highest = 0
    for item in ids:
        match = re.fullmatch(rf"{re.escape(prefix)}-(\d+)", item)
        if match:
            highest = max(highest, int(match.group(1)))
    return highest + 1


def normalize_order_id(text: str) -> str | None:
    """Return a canonical QB-#### order ID, or None when it is not valid."""
    if not isinstance(text, str):
        return None
    match = _ORDER_ID_PATTERN.fullmatch(text)
    if match is None:
        return None
    return f"QB-{match.group(1)}"


def _mask_phone(phone: str) -> str:
    """Mask a phone number, keeping its first four and last two digits."""
    digits = "".join(character for character in phone if character.isdigit())
    if len(digits) < 6:
        return "*****"
    return f"{digits[:4]}-*****{digits[-2:]}"


def _normalize_reason(reason: str) -> str:
    """Normalize a refund reason to lowercase underscore form."""
    return reason.strip().lower().replace("-", "_").replace(" ", "_")


def _refused(message: str) -> dict[str, Any]:
    """Build a refused refund-check result."""
    return {"eligible": False, "amount": 0, "message": message}


class Store:
    """Store layer with its own orders view, tickets, refunds and sequences."""

    def __init__(
        self,
        data_dir: str | Path = "data",
        today: str | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        data_path = Path(data_dir)
        self._today = today if today is not None else store_today()
        orders = json.loads(
            (data_path / "orders.json").read_text(encoding="utf-8")
        )
        products = json.loads(
            (data_path / "products.json").read_text(encoding="utf-8")
        )
        self._orders: dict[str, dict[str, Any]] = {
            order["order_id"]: order for order in orders
        }
        self._products: list[dict[str, Any]] = list(products)
        self._products_by_sku: dict[str, dict[str, Any]] = {
            product["sku"]: product for product in products
        }
        self._tickets: list[dict[str, Any]] = []
        self._refunds: list[dict[str, Any]] = []
        self._next_ticket_number = 1
        self._next_refund_number = 1
        self._lock = threading.RLock()
        self._db_path = str(db_path) if db_path is not None else None
        self._conn: sqlite3.Connection | None = None
        if self._db_path is not None:
            if self._db_path != ":memory:":
                Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(
                self._db_path, check_same_thread=False
            )
            self._conn.row_factory = sqlite3.Row
            with self._lock:
                self._conn.execute(_STORE_TICKETS_TABLE)
                self._conn.execute(_STORE_REFUNDS_TABLE)
                self._conn.commit()
            self._load_persisted()

    def _load_persisted(self) -> None:
        """Load this store's SQLite tickets, refunds and sequence counters."""
        if self._conn is None:
            return
        with self._lock:
            ticket_rows = self._conn.execute(
                "SELECT ticket_id, summary, category, priority, order_id "
                "FROM phase1_tickets ORDER BY id ASC"
            ).fetchall()
            refund_rows = self._conn.execute(
                "SELECT refund_id, order_id, sku, reason, amount "
                "FROM phase1_refunds ORDER BY id ASC"
            ).fetchall()
        self._tickets = [
            {
                "ticket_id": row["ticket_id"],
                "summary": row["summary"],
                "category": row["category"],
                "priority": row["priority"],
                "order_id": row["order_id"],
            }
            for row in ticket_rows
        ]
        self._refunds = [
            {
                "refund_id": row["refund_id"],
                "order_id": row["order_id"],
                "sku": row["sku"],
                "reason": row["reason"],
                "amount": row["amount"],
            }
            for row in refund_rows
        ]
        self._next_ticket_number = _next_number_from_ids(
            [ticket["ticket_id"] for ticket in self._tickets], "T"
        )
        self._next_refund_number = _next_number_from_ids(
            [refund["refund_id"] for refund in self._refunds], "RF"
        )

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        """Look up an order and return masked, display-ready details."""
        canonical = normalize_order_id(order_id)
        if canonical is None:
            return None
        raw = self._orders.get(canonical)
        if raw is None:
            return None

        items: list[dict[str, Any]] = []
        for item in raw["items"]:
            product = self._products_by_sku.get(item["sku"], {})
            items.append(
                {
                    "sku": item["sku"],
                    "name": product.get("name", ""),
                    "category": product.get("category", ""),
                    "qty": item["qty"],
                    "price": item["price"],
                    "line_total": item["qty"] * item["price"],
                }
            )

        return {
            "order_id": raw["order_id"],
            "customer_name": raw["customer_name"],
            "phone": _mask_phone(raw["phone"]),
            "area": raw["area"],
            "note": mask_pii(raw.get("note", "")),
            "status": raw["status"],
            "placed_on": raw["placed_on"],
            "delivered_on": raw["delivered_on"],
            "items": items,
            "delivery_fee": raw["delivery_fee"],
            "total": raw["total"],
        }

    def find_products(self, query: str) -> list[dict[str, Any]]:
        """Search products by partial name or SKU, returning at most five."""
        if not isinstance(query, str) or not query.strip():
            return []
        needle = query.strip().lower()
        matches: list[dict[str, Any]] = []
        for product in self._products:
            if (
                needle in product["name"].lower()
                or needle in product["sku"].lower()
            ):
                matches.append(
                    {
                        "sku": product["sku"],
                        "name": product["name"],
                        "category": product["category"],
                        "price": product["price"],
                        "in_stock": product["in_stock"],
                    }
                )
            if len(matches) == 5:
                break
        return matches

    def _sync_from_db(self) -> None:
        """Refresh this store from SQLite so another instance's writes are seen."""
        if self._conn is not None:
            self._load_persisted()

    def check_refund(
        self,
        order_id: str,
        sku: str,
        reason: str,
    ) -> dict[str, Any]:
        """Check refund eligibility and calculate the item-line amount."""
        self._sync_from_db()
        canonical = normalize_order_id(order_id)
        if canonical is None or canonical not in self._orders:
            return _refused("Order not found.")
        raw = self._orders[canonical]
        if raw["status"] != "delivered":
            return _refused("Only delivered orders can be refunded.")
        if not isinstance(sku, str) or not isinstance(reason, str):
            return _refused("Invalid refund request.")

        wanted_sku = sku.strip().upper()
        item = next(
            (
                order_item
                for order_item in raw["items"]
                if order_item["sku"].upper() == wanted_sku
            ),
            None,
        )
        if item is None:
            return _refused("Item is not in this order.")
        product = self._products_by_sku.get(item["sku"])
        if product is None:
            return _refused("Item category is unavailable.")

        normalized_reason = _normalize_reason(reason)
        if normalized_reason not in _REFUND_REASONS:
            return _refused("Unknown refund reason.")
        category = product["category"]
        allowed_reasons = _ALLOWED_REASONS_BY_CATEGORY.get(category, set())
        if normalized_reason not in allowed_reasons:
            return _refused(
                "This reason is not allowed for this item category."
            )

        delivered_on = raw.get("delivered_on")
        if not delivered_on:
            return _refused("Delivery date is unavailable.")
        days_since_delivery = (
            date.fromisoformat(self._today) - date.fromisoformat(delivered_on)
        ).days
        limit = 1 if category == "fresh" else 7
        if days_since_delivery < 0 or days_since_delivery > limit:
            return _refused("Refund time limit has passed.")

        already_refunded = any(
            refund["order_id"] == canonical
            and refund["sku"].upper() == item["sku"].upper()
            for refund in self._refunds
        )
        if already_refunded:
            return _refused("This item line has already been refunded.")

        amount = item["qty"] * item["price"]
        return {
            "eligible": True,
            "amount": amount,
            "message": f"Eligible for a refund of Rs {amount}.",
        }

    def issue_refund(
        self,
        order_id: str,
        sku: str,
        reason: str,
    ) -> dict[str, Any]:
        """Recheck all refund rules, then record a numbered refund."""
        check = self.check_refund(order_id, sku, reason)
        if not check["eligible"]:
            return {"ok": False, "error": check["message"]}

        canonical = normalize_order_id(order_id)
        if canonical is None:
            return {"ok": False, "error": "Order not found."}
        raw = self._orders[canonical]
        wanted_sku = sku.strip().upper()
        item = next(
            order_item
            for order_item in raw["items"]
            if order_item["sku"].upper() == wanted_sku
        )

        refund_id = f"RF-{self._next_refund_number:04d}"
        refund_record = {
            "refund_id": refund_id,
            "order_id": canonical,
            "sku": item["sku"],
            "reason": _normalize_reason(reason),
            "amount": check["amount"],
        }
        with self._lock:
            self._next_refund_number += 1
            self._refunds.append(refund_record)
            if self._conn is not None:
                self._conn.execute(
                    """
                    INSERT INTO phase1_refunds
                        (refund_id, order_id, sku, reason, amount)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        refund_record["refund_id"],
                        refund_record["order_id"],
                        refund_record["sku"],
                        refund_record["reason"],
                        refund_record["amount"],
                    ),
                )
                self._conn.commit()
        return {
            "ok": True,
            "refund_id": refund_id,
            "amount": check["amount"],
        }

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate and create a numbered support ticket."""
        self._sync_from_db()
        if not isinstance(summary, str) or not 1 <= len(summary) <= 200:
            return {"ok": False, "error": "Summary must be 1 to 200 characters."}
        if category not in _TICKET_CATEGORIES:
            return {"ok": False, "error": "Invalid ticket category."}
        if priority not in _TICKET_PRIORITIES:
            return {"ok": False, "error": "Invalid ticket priority."}

        canonical_order_id: str | None = None
        if order_id is not None:
            canonical_order_id = normalize_order_id(order_id)
            if (
                canonical_order_id is None
                or canonical_order_id not in self._orders
            ):
                return {"ok": False, "error": "Order not found."}

        ticket_id = f"T-{self._next_ticket_number:04d}"
        ticket_record = {
            "ticket_id": ticket_id,
            "summary": summary,
            "category": category,
            "priority": priority,
            "order_id": canonical_order_id,
        }
        with self._lock:
            self._next_ticket_number += 1
            self._tickets.append(ticket_record)
            if self._conn is not None:
                self._conn.execute(
                    """
                    INSERT INTO phase1_tickets
                        (ticket_id, summary, category, priority, order_id)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        ticket_record["ticket_id"],
                        ticket_record["summary"],
                        ticket_record["category"],
                        ticket_record["priority"],
                        ticket_record["order_id"],
                    ),
                )
                self._conn.commit()
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return copies of this store's tickets in creation order."""
        self._sync_from_db()
        return [dict(ticket) for ticket in self._tickets]

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return copies of this store's refunds in creation order."""
        self._sync_from_db()
        return [dict(refund) for refund in self._refunds]
