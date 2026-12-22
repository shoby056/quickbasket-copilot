"""Offline tests for Feature 6 ticket triage rules (R19-R23, T6, X4)."""

from __future__ import annotations

import pytest

from copilot.triage import TicketTriage, apply_priority_rules, triage_message
from tests.fakes import FakeChatModel


def _triage(**overrides: object) -> TicketTriage:
    data: dict[str, object] = {
        "category": "other",
        "priority": "normal",
        "language": "english",
        "order_id": None,
        "summary": "Customer needs help",
        "needs_human": False,
    }
    data.update(overrides)
    return TicketTriage.model_validate(data)


def test_R19_triage_model_has_exactly_required_fields() -> None:
    assert list(TicketTriage.model_fields) == [
        "category",
        "priority",
        "language",
        "order_id",
        "summary",
        "needs_human",
    ]


def test_R19_triage_message_calls_structured_output_once() -> None:
    model = FakeChatModel(
        [
            {
                "category": "refund",
                "priority": "normal",
                "language": "roman_urdu",
                "order_id": None,
                "summary": "Refund request",
                "needs_human": False,
            }
        ]
    )

    result = triage_message("Mera refund kab aayega?", model)

    assert isinstance(result, TicketTriage)
    assert result.category == "refund"
    assert result.language == "roman_urdu"
    assert len(model.received_messages) == 1


def test_R20_order_id_is_normalized_or_taken_from_message() -> None:
    normalized = apply_priority_rules(
        _triage(order_id="#qb 1002"),
        "No order id",
    )
    assert normalized.order_id == "QB-1002"

    fallback = apply_priority_rules(
        _triage(order_id=None),
        "Please check order qb-1001 because it is late.",
    )
    assert fallback.order_id == "QB-1001"

    invalid = apply_priority_rules(
        _triage(order_id="not-an-order"),
        "No order in this text",
    )
    assert invalid.order_id is None


def test_R21_safety_words_force_urgent_and_human() -> None:
    for word in ("FIRE", "Smoke", "hospital", "ulti", "bimaar"):
        result = apply_priority_rules(
            _triage(priority="low"),
            f"The customer said {word} happened",
        )
        assert result.priority == "urgent"
        assert result.needs_human is True


def test_R21_safety_words_are_whole_words_only() -> None:
    result = apply_priority_rules(
        _triage(priority="normal"),
        "The firefighter visited the shop",
    )
    assert result.priority == "normal"
    assert result.needs_human is False


def test_R22_legal_words_force_high_and_human_but_keep_urgent() -> None:
    for word in ("lawyer", "Wakeel", "social media", "TikTok"):
        result = apply_priority_rules(
            _triage(priority="low"),
            f"Customer mentioned {word} in the chat",
        )
        assert result.priority == "high"
        assert result.needs_human is True

    high = apply_priority_rules(_triage(priority="high"), "call my lawyer")
    assert high.priority == "high"

    urgent = apply_priority_rules(_triage(priority="urgent"), "call my lawyer")
    assert urgent.priority == "urgent"
    assert urgent.needs_human is True


def test_R23_summary_is_one_line_and_at_most_120_chars() -> None:
    long_summary = "Line one\n" + ("word " * 80)
    result = apply_priority_rules(_triage(summary=long_summary), "message")

    assert "\n" not in result.summary
    assert len(result.summary) <= 120


def test_T6_apply_rules_returns_new_triage_object() -> None:
    original = _triage(priority="normal", summary="A" * 200)
    updated = apply_priority_rules(original, "There was a fire")

    assert updated is not original
    assert original.priority == "normal"
    assert len(original.summary) == 200
    assert updated.priority == "urgent"
    assert updated.needs_human is True


def test_T6_triage_message_surfaces_structured_failure() -> None:
    class BrokenModel:
        def with_structured_output(self, schema: object) -> object:
            del schema

            class Runnable:
                def invoke(self, messages: object) -> object:
                    del messages
                    raise RuntimeError("triage unavailable")

            return Runnable()

    with pytest.raises(RuntimeError):
        triage_message("Something broke", BrokenModel())
