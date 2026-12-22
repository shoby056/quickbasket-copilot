"""JSON Lines logging and log summaries for QuickBasket Support Copilot."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.safety import CANARY, mask_pii

_ALLOWED_LEVELS = {"INFO", "WARNING", "ERROR"}
_EVENT_LEVELS = {
    "message_in": "INFO",
    "message_out": "INFO",
    "tool_call": "INFO",
    "approval": "INFO",
    "guardrail_blocked": "WARNING",
    "prompt_leak_blocked": "WARNING",
    "chat_flagged": "WARNING",
    "error": "ERROR",
    "login": "INFO",
    "escalated": "INFO",
    "ticket_created": "INFO",
    "ticket_updated": "INFO",
    "refund_paid": "INFO",
    "refund_ticket": "INFO",
    "rate_limited": "WARNING",
}
_SUMMARY_KEYS = (
    "messages_in",
    "messages_out",
    "tool_calls",
    "tool_errors",
    "blocked",
    "refunds_approved",
    "refunds_rejected",
    "errors",
)
_SECRET_ENV_NAMES = ("GOOGLE_API_KEY", "GEMINI_API_KEY", "QDRANT_API_KEY")


def redact_secrets(text: str) -> str:
    """Remove configured API key values from text."""
    redacted = text
    for name in _SECRET_ENV_NAMES:
        secret = os.environ.get(name, "").strip()
        if secret:
            redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


def sanitize_text(text: str) -> str:
    """Mask personal data, remove configured secrets and hide the canary."""
    sanitized = redact_secrets(mask_pii(text))
    return sanitized.replace(CANARY, "[REDACTED]")


def _sanitize_value(value: Any) -> Any:
    """Recursively mask strings in values, including dictionaries and lists."""
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, dict):
        return {key: _sanitize_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value]
    return value


def log_event(
    path: str | Path,
    event: str,
    level: str = "INFO",
    **fields: Any,
) -> dict[str, Any]:
    """Append one privacy-safe JSON event line and return the written record."""
    if event not in _EVENT_LEVELS:
        raise ValueError(f"Unsupported log event: {event}")
    if level not in _ALLOWED_LEVELS:
        raise ValueError(f"Unsupported log level: {level}")

    raw_fields = dict(fields)
    if event == "message_in" and "chars" not in raw_fields:
        text = raw_fields.get("text")
        raw_fields["chars"] = len(text) if isinstance(text, str) else 0

    event_level = _EVENT_LEVELS[event]
    if event == "login":
        event_level = "WARNING" if raw_fields.get("ok") is False else "INFO"
    elif event == "rate_limited":
        event_level = "WARNING"
    record: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": event_level,
        "event": event,
    }
    sanitized_fields = _sanitize_value(raw_fields)
    for key, value in sanitized_fields.items():
        if key in {"time", "level", "event"}:
            continue
        if key == "text" and isinstance(value, str):
            if event in {"message_in", "message_out"}:
                value = value[:500]
            elif event == "guardrail_blocked":
                value = value[:200]
        if key == "thread_id" and value is None:
            continue
        record[key] = value

    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def summarize_logs(path: str | Path) -> dict[str, int]:
    """Count the required summary fields from a JSON Lines log file."""
    summary = {key: 0 for key in _SUMMARY_KEYS}
    log_path = Path(path)
    if not log_path.exists():
        return summary

    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(record, dict):
            continue

        event = record.get("event")
        if event == "message_in":
            summary["messages_in"] += 1
        elif event == "message_out":
            summary["messages_out"] += 1
        elif event == "tool_call":
            summary["tool_calls"] += 1
            if record.get("ok") is False:
                summary["tool_errors"] += 1
        elif event in {"guardrail_blocked", "prompt_leak_blocked"}:
            summary["blocked"] += 1
        elif event == "approval" and record.get("tool") == "issue_refund":
            decision = record.get("decision")
            if decision in {"approve", "auto"}:
                summary["refunds_approved"] += 1
            elif decision == "reject":
                summary["refunds_rejected"] += 1

        if record.get("level") == "ERROR":
            summary["errors"] += 1

    return summary
