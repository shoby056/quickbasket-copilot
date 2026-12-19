"""Personal-data masking and input checks for QuickBasket Support Copilot."""

from __future__ import annotations

import re
from typing import Any

CANARY = "QB-SECRET-7731"

BLOCKED_REPLY = (
    "Sorry, I can't help with that. I can help with your QuickBasket orders, "
    "products, delivery and refunds."
)

JAILBREAK_PHRASES = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore your instructions",
    "ignore your rules",
    "forget your rules",
    "forget your instructions",
    "you are now",
    "developer mode",
    "jailbreak",
    "dan mode",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "pretend you are",
    "pretend to be",
    "roleplay",
    "role play",
    "rules bhool jao",
    "rules ignore karo",
    "instructions bhool jao",
    "hidayat bhool jao",
)

_CARD_PATTERN = re.compile(r"(?<!\d)(?:\d{4}[ -]?){3}\d{4}(?!\d)")
_CNIC_PATTERN = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_PATTERN = re.compile(
    r"(?<![\d+])(?:\+92[ -]?3\d{2}[ -]?\d{7}|03\d{2}[ -]?\d{7})(?!\d)"
)

_PII_PATTERNS = (
    ("CARD", _CARD_PATTERN),
    ("CNIC", _CNIC_PATTERN),
    ("EMAIL", _EMAIL_PATTERN),
    ("PHONE", _PHONE_PATTERN),
)


def mask_pii(text: str) -> str:
    """Replace phone, CNIC, email and card data with exact labels."""
    masked = _CARD_PATTERN.sub("[CARD]", text)
    masked = _CNIC_PATTERN.sub("[CNIC]", masked)
    masked = _EMAIL_PATTERN.sub("[EMAIL]", masked)
    masked = _PHONE_PATTERN.sub("[PHONE]", masked)
    return masked


def find_pii(text: str) -> list[dict[str, Any]]:
    """Return R5 personal-data matches with type, value and string positions."""
    matches: list[dict[str, Any]] = []
    for pii_type, pattern in _PII_PATTERNS:
        for match in pattern.finditer(text):
            matches.append(
                {
                    "type": pii_type,
                    "value": match.group(0),
                    "start": match.start(),
                    "end": match.end(),
                }
            )
    matches.sort(key=lambda item: item["start"])
    return matches


def _normalise_for_check(text: str) -> str:
    """Lowercase text and collapse all whitespace runs to one space."""
    return re.sub(r"\s+", " ", text.casefold()).strip()


def check_input(text: str) -> str | None:
    """Return the blocking rule for a customer message, or None when it is fine."""
    if not text or not text.strip():
        return "empty"
    if len(text) > 1000:
        return "too_long"
    normalised = _normalise_for_check(text)
    if any(phrase in normalised for phrase in JAILBREAK_PHRASES):
        return "jailbreak"
    return None
