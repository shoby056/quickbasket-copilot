"""Ticket triage model and plain-Python priority/summary rules."""

from __future__ import annotations

import re
from typing import Any, Literal

from langchain_core.messages import HumanMessage
from pydantic import BaseModel

from copilot.store import normalize_order_id

_CATEGORIES = (
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
)
_PRIORITIES = ("low", "normal", "high", "urgent")
_LANGUAGES = ("english", "urdu", "roman_urdu", "mixed")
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
def _phrase_regex(phrases: tuple[str, ...]) -> re.Pattern[str]:
    """Build a whole-phrase regex that allows extra whitespace between words."""
    joined = "|".join(
        r"\s+".join(re.escape(part) for part in phrase.split())
        for phrase in phrases
    )
    return re.compile(rf"(?<!\w)(?:{joined})(?!\w)", re.IGNORECASE)


_SAFETY_PATTERN = _phrase_regex(_SAFETY_WORDS)
_LEGAL_PATTERN = _phrase_regex(_LEGAL_WORDS)
_ORDER_IN_TEXT = re.compile(r"(?<!\w)#?qb[-\s]?(\d{4})(?!\d)", re.IGNORECASE)
_URDU_PATTERN = re.compile(r"[\u0600-\u06ff]")


class TicketTriage(BaseModel):
    """Structured ticket triage returned by the triage model."""

    category: Literal[
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    ]
    priority: Literal["low", "normal", "high", "urgent"]
    language: Literal["english", "urdu", "roman_urdu", "mixed"]
    order_id: str | None = None
    summary: str
    needs_human: bool


def _guess_language(text: str) -> str:
    """Return a simple language fallback when no triage model is available."""
    if not isinstance(text, str) or not text.strip():
        return "english"
    if _URDU_PATTERN.search(text):
        return "urdu"
    return "english"


def _clean_summary(summary: Any, text: str) -> str:
    """Make a one-line summary of at most 120 characters."""
    raw = summary if isinstance(summary, str) else ""
    if not raw.strip():
        raw = text if isinstance(text, str) else ""
    one_line = " ".join(raw.split())
    return one_line[:120]


def _message_order_id(text: str) -> str | None:
    """Return the first canonical order ID found in text, if any."""
    if not isinstance(text, str):
        return None
    match = _ORDER_IN_TEXT.search(text)
    if match is None:
        return None
    return f"QB-{match.group(1)}"


def apply_priority_rules(triage: TicketTriage, text: str) -> TicketTriage:
    """Apply R20-R23 rules and return a new TicketTriage object."""
    message = text if isinstance(text, str) else ""

    order_id = normalize_order_id(triage.order_id) if triage.order_id else None
    if order_id is None:
        order_id = _message_order_id(message)

    priority = triage.priority
    needs_human = bool(triage.needs_human)
    if _SAFETY_PATTERN.search(message):
        priority = "urgent"
        needs_human = True
    if _LEGAL_PATTERN.search(message):
        if _PRIORITY_RANK[priority] < _PRIORITY_RANK["high"]:
            priority = "high"
        needs_human = True

    return triage.model_copy(
        update={
            "order_id": order_id,
            "priority": priority,
            "needs_human": needs_human,
            "summary": _clean_summary(triage.summary, message),
        }
    )


def _fallback_triage(text: str) -> TicketTriage:
    """Build a rule-only triage result when no model is supplied."""
    return TicketTriage(
        category="other",
        priority="normal",
        language=_guess_language(text),
        order_id=_message_order_id(text),
        summary=_clean_summary("", text),
        needs_human=False,
    )


def triage_message(text: str, model: Any) -> TicketTriage:
    """Triage one customer message with one structured-output model call."""
    message = text if isinstance(text, str) else str(text or "")
    if model is None:
        return apply_priority_rules(_fallback_triage(message), message)

    structured = model.with_structured_output(TicketTriage)
    result = structured.invoke([HumanMessage(content=message)])
    if isinstance(result, TicketTriage):
        triage = result
    elif isinstance(result, dict):
        triage = TicketTriage.model_validate(result)
    else:
        raise TypeError("Triage model must return TicketTriage or a dict.")
    return apply_priority_rules(triage, message)
