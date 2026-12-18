"""Tests for Feature 1: store tools and privacy (R1-R18)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii
from copilot.store import Store, normalize_order_id

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
TODAY = "2026-12-21"


def _make_store() -> Store:
    return Store(data_dir=str(DATA_DIR), today=TODAY)


def _order_record(order_id: str) -> dict[str, Any]:
    orders = json.loads((DATA_DIR / "orders.json").read_text(encoding="utf-8"))
    for order in orders:
        if order["order_id"] == order_id:
            return order
    raise AssertionError(f"Missing test order {order_id} in data/orders.json")


def _assert_check_refused(result: dict[str, Any]) -> None:
    assert result["eligible"] is False
    assert result["amount"] == 0
    assert isinstance(result["message"], str)


def _assert_issue_refused(result: dict[str, Any]) -> None:
    assert result["ok"] is False
    assert isinstance(result["error"], str)


def test_R1a_normalizes_order_id_forms() -> None:
    assert normalize_order_id("qb1001") == "QB-1001"
    assert normalize_order_id("QB 1001") == "QB-1001"
    assert normalize_order_id("#qb-1001") == "QB-1001"


def test_R1b_rejects_invalid_order_ids() -> None:
    assert normalize_order_id("QB-1001 extra") is None
    assert normalize_order_id("QB-100") is None
    assert normalize_order_id("QB-10011") is None


def test_R2a_lookup_returns_full_order_details() -> None:
    order = _make_store().get_order("QB-1001")
    assert order == {
        "order_id": "QB-1001",
        "customer_name": "Ayesha Siddiqui",
        "phone": "0300-*****67",
        "area": "Gulshan-e-Iqbal",
        "note": "",
        "status": "delivered",
        "placed_on": "2026-12-19",
        "delivered_on": "2026-12-20",
        "items": [
            {
                "sku": "F-102",
                "name": "Fresh milk (1 litre)",
                "category": "fresh",
                "qty": 2,
                "price": 260,
                "line_total": 520,
            },
            {
                "sku": "G-201",
                "name": "Basmati rice (5 kg)",
                "category": "grocery",
                "qty": 1,
                "price": 2350,
                "line_total": 2350,
            },
        ],
        "delivery_fee": 150,
        "total": 3020,
    }


def test_R2b_unknown_order_returns_none() -> None:
    assert _make_store().get_order("QB-9999") is None


def test_R3a_masks_phone_on_order() -> None:
    order = _make_store().get_order("QB-1002")
    assert order is not None
    assert order["phone"] == "0373-*****78"
    assert "1345678" not in order["phone"]


def test_R4a_masks_phone_in_delivery_note() -> None:
    order = _make_store().get_order("QB-1018")
    assert order is not None
    assert order["note"] == "If I am not home, call my brother on [PHONE]."


def test_R5a_masks_phone_number_formats() -> None:
    text = "Phones: 0300-1234567, 03001234567, +92 300 1234567, +923001234567."
    assert mask_pii(text) == "Phones: [PHONE], [PHONE], [PHONE], [PHONE]."


def test_R5b_masks_cnic() -> None:
    assert mask_pii("CNIC: 12345-1234567-1.") == "CNIC: [CNIC]."


def test_R5c_masks_email_in_note() -> None:
    note = _order_record("QB-1025")["note"]
    assert note == "Send the bill to tooba.r@example.com please."
    assert mask_pii(note) == "Send the bill to [EMAIL] please."


def test_R5d_masks_card_numbers() -> None:
    text = "Cards: 1234 5678 9012 3456 and 1234-5678-9012-3456."
    assert mask_pii(text) == "Cards: [CARD] and [CARD]."


def test_R5e_preserves_non_personal_text() -> None:
    text = "Order QB-1001 item F-102 costs Rs 520."
    assert mask_pii(text) == text


def test_R6a_search_milk() -> None:
    results = _make_store().find_products("milk")
    assert {
        "sku": "F-102",
        "name": "Fresh milk (1 litre)",
        "category": "fresh",
        "price": 260,
        "in_stock": True,
    } in results


def test_R6b_search_sku_case_insensitive() -> None:
    results = _make_store().find_products("g-201")
    assert {
        "sku": "G-201",
        "name": "Basmati rice (5 kg)",
        "category": "grocery",
        "price": 2350,
        "in_stock": True,
    } in results


def test_R6c_search_out_of_stock_product() -> None:
    results = _make_store().find_products("tomatoes")
    assert {
        "sku": "F-104",
        "name": "Tomatoes (1 kg)",
        "category": "fresh",
        "price": 160,
        "in_stock": False,
    } in results


def test_R6d_search_returns_at_most_five() -> None:
    results = _make_store().find_products("F-10")
    assert len(results) == 5
    assert all(product["sku"].startswith("F-10") for product in results)


def test_R6e_empty_search_returns_empty() -> None:
    assert _make_store().find_products("") == []


def test_R7a_delivered_order_eligible() -> None:
    result = _make_store().check_refund("QB-1001", "F-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520
    assert isinstance(result["message"], str)


def test_R7b_not_delivered_order_refused() -> None:
    result = _make_store().check_refund("QB-1005", "F-101", "damaged")
    _assert_check_refused(result)


def test_R8a_sku_case_insensitive() -> None:
    result = _make_store().check_refund("QB-1001", "f-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R8b_sku_not_in_order_refused() -> None:
    result = _make_store().check_refund("QB-1001", "E-401", "damaged")
    _assert_check_refused(result)


def test_R9a_reason_wrong_item_normalized() -> None:
    result = _make_store().check_refund("QB-1001", "F-102", "Wrong item")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R9b_reason_not_working_normalized() -> None:
    result = _make_store().check_refund("QB-1008", "E-403", "not working")
    assert result["eligible"] is True
    assert result["amount"] == 12500


def test_R9c_unknown_reason_refused() -> None:
    result = _make_store().check_refund("QB-1001", "F-102", "melted")
    _assert_check_refused(result)


def test_R10a_damaged_all_categories_eligible() -> None:
    store = _make_store()
    cases = [
        ("QB-1001", "F-102"),
        ("QB-1001", "G-201"),
        ("QB-1018", "H-303"),
        ("QB-1008", "E-404"),
    ]
    for order_id, sku in cases:
        result = store.check_refund(order_id, sku, "damaged")
        assert result["eligible"] is True, (order_id, sku, result)
        assert result["amount"] > 0


def test_R10b_expired_fresh_grocery_eligible() -> None:
    store = _make_store()
    for order_id, sku in [("QB-1001", "F-102"), ("QB-1015", "G-202")]:
        result = store.check_refund(order_id, sku, "expired")
        assert result["eligible"] is True, (order_id, sku, result)
        assert result["amount"] > 0


def test_R10c_expired_household_electronics_refused() -> None:
    store = _make_store()
    for order_id, sku in [("QB-1018", "H-303"), ("QB-1008", "E-404")]:
        result = store.check_refund(order_id, sku, "expired")
        _assert_check_refused(result)


def test_R10d_not_working_electronics_eligible() -> None:
    result = _make_store().check_refund("QB-1008", "E-403", "not_working")
    assert result["eligible"] is True
    assert result["amount"] == 12500


def test_R10e_not_working_fresh_refused() -> None:
    result = _make_store().check_refund("QB-1001", "F-102", "not_working")
    _assert_check_refused(result)


def test_R10f_changed_mind_grocery_household_eligible() -> None:
    store = _make_store()
    for order_id, sku in [("QB-1001", "G-201"), ("QB-1018", "H-303")]:
        result = store.check_refund(order_id, sku, "changed_mind")
        assert result["eligible"] is True, (order_id, sku, result)
        assert result["amount"] > 0


def test_R10g_changed_mind_electronics_refused() -> None:
    result = _make_store().check_refund("QB-1008", "E-404", "changed_mind")
    _assert_check_refused(result)


def test_R10h_not_working_grocery_household_refused() -> None:
    store = _make_store()
    for order_id, sku in [("QB-1001", "G-201"), ("QB-1018", "H-303")]:
        result = store.check_refund(order_id, sku, "not_working")
        _assert_check_refused(result)


def test_R10i_changed_mind_fresh_refused() -> None:
    result = _make_store().check_refund("QB-1001", "F-102", "changed_mind")
    _assert_check_refused(result)


def test_R11a_fresh_day_1_allowed() -> None:
    result = _make_store().check_refund("QB-1001", "F-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R11b_fresh_day_2_refused() -> None:
    result = _make_store().check_refund("QB-1002", "F-104", "damaged")
    _assert_check_refused(result)


def test_R11c_electronics_day_7_allowed() -> None:
    result = _make_store().check_refund("QB-1003", "E-401", "not_working")
    assert result["eligible"] is True
    assert result["amount"] == 6500


def test_R11d_household_day_8_refused() -> None:
    result = _make_store().check_refund("QB-1004", "H-301", "damaged")
    _assert_check_refused(result)


def test_R12a_refund_amount_excludes_delivery_fee() -> None:
    result = _make_store().check_refund("QB-1001", "F-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R12b_refund_amount_quantity_times_price() -> None:
    result = _make_store().check_refund("QB-1002", "G-203", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 1020


def test_R13a_same_item_line_refunded_once() -> None:
    store = _make_store()
    issued = store.issue_refund("QB-1001", "F-102", "damaged")
    assert issued["ok"] is True
    result = store.check_refund("QB-1001", "F-102", "damaged")
    _assert_check_refused(result)


def test_R13b_different_item_line_remains_eligible() -> None:
    store = _make_store()
    issued = store.issue_refund("QB-1001", "F-102", "damaged")
    assert issued["ok"] is True
    result = store.check_refund("QB-1001", "G-201", "changed_mind")
    assert result["eligible"] is True
    assert result["amount"] == 2350


def test_R14a_issue_refund_rechecks_eligibility() -> None:
    store = _make_store()
    result = store.issue_refund("QB-1005", "F-101", "damaged")
    _assert_issue_refused(result)
    assert store.list_refunds() == []


def test_R14b_refund_numbers_sequential() -> None:
    store = _make_store()
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    second = store.issue_refund("QB-1001", "G-201", "changed_mind")
    assert first == {"ok": True, "refund_id": "RF-0001", "amount": 520}
    assert second == {"ok": True, "refund_id": "RF-0002", "amount": 2350}
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        },
        {
            "refund_id": "RF-0002",
            "order_id": "QB-1001",
            "sku": "G-201",
            "reason": "changed_mind",
            "amount": 2350,
        },
    ]


def test_R14c_refused_refund_does_not_consume_number() -> None:
    store = _make_store()
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    assert first["ok"] is True
    refused = store.issue_refund("QB-1005", "F-101", "damaged")
    _assert_issue_refused(refused)
    assert len(store.list_refunds()) == 1
    next_refund = store.issue_refund("QB-1001", "G-201", "changed_mind")
    assert next_refund == {"ok": True, "refund_id": "RF-0002", "amount": 2350}


def test_R14d_duplicate_refund_does_not_consume_number() -> None:
    store = _make_store()
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    assert first["ok"] is True
    before = store.list_refunds()
    refused = store.issue_refund("QB-1001", "F-102", "damaged")
    _assert_issue_refused(refused)
    assert store.list_refunds() == before
    next_refund = store.issue_refund("QB-1001", "G-201", "changed_mind")
    assert next_refund == {"ok": True, "refund_id": "RF-0002", "amount": 2350}


def test_R15a_create_ticket_accepted() -> None:
    store = _make_store()
    result = store.create_ticket("Refund not received", "order_status", "normal", "QB-1001")
    assert result == {"ok": True, "ticket_id": "T-0001"}
    assert store.list_tickets() == [
        {
            "ticket_id": "T-0001",
            "summary": "Refund not received",
            "category": "order_status",
            "priority": "normal",
            "order_id": "QB-1001",
        }
    ]


def test_R15b_ticket_summary_length_boundaries() -> None:
    store = _make_store()
    one_char = store.create_ticket("x", "order_status", "normal", "QB-1001")
    two_hundred = store.create_ticket("y" * 200, "order_status", "normal", "QB-1001")
    empty = store.create_ticket("", "order_status", "normal", "QB-1001")
    two_hundred_one = store.create_ticket("z" * 201, "order_status", "normal", "QB-1001")
    assert one_char["ok"] is True
    assert two_hundred["ok"] is True
    _assert_issue_refused(empty)
    _assert_issue_refused(two_hundred_one)


def test_R15c_ticket_unknown_order_refused() -> None:
    store = _make_store()
    result = store.create_ticket("Please check this order", "order_status", "normal", "QB-9999")
    _assert_issue_refused(result)


def test_R15d_ticket_without_order_accepted() -> None:
    store = _make_store()
    result = store.create_ticket("General product question", "product_question", "low")
    assert result == {"ok": True, "ticket_id": "T-0001"}
    tickets = store.list_tickets()
    assert len(tickets) == 1
    assert tickets[0]["order_id"] is None


def test_R16a_all_allowed_ticket_categories() -> None:
    store = _make_store()
    orders = ["QB-1001", "QB-1002", "QB-1003", "QB-1004", "QB-1018", "QB-1025"]
    summaries = [
        "Order status",
        "Refund question",
        "Delivery problem",
        "Product question",
        "Complaint",
        "Other question",
    ]
    categories = [
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    ]
    results = [
        store.create_ticket(summary, category, "normal", order_id)
        for summary, category, order_id in zip(summaries, categories, orders)
    ]
    assert all(result["ok"] is True for result in results)
    assert [ticket["category"] for ticket in store.list_tickets()] == categories


def test_R16b_all_allowed_ticket_priorities() -> None:
    store = _make_store()
    orders = ["QB-1001", "QB-1002", "QB-1018", "QB-1025"]
    summaries = ["Low priority", "Normal priority", "High priority", "Urgent priority"]
    priorities = ["low", "normal", "high", "urgent"]
    results = [
        store.create_ticket(summary, "other", priority, order_id)
        for summary, priority, order_id in zip(summaries, priorities, orders)
    ]
    assert all(result["ok"] is True for result in results)
    assert [ticket["priority"] for ticket in store.list_tickets()] == priorities


def test_R16c_invalid_ticket_category_or_priority_refused() -> None:
    store = _make_store()
    bad_category = store.create_ticket("Refund question", "payment", "normal", "QB-1001")
    bad_priority = store.create_ticket("Refund question", "refund", "critical", "QB-1001")
    _assert_issue_refused(bad_category)
    _assert_issue_refused(bad_priority)


def test_R17a_ticket_numbers_sequential() -> None:
    store = _make_store()
    first = store.create_ticket("First ticket", "order_status", "normal", "QB-1001")
    second = store.create_ticket("Second ticket", "order_status", "normal", "QB-1002")
    assert first == {"ok": True, "ticket_id": "T-0001"}
    assert second == {"ok": True, "ticket_id": "T-0002"}
    tickets = store.list_tickets()
    assert [ticket["ticket_id"] for ticket in tickets] == ["T-0001", "T-0002"]


def test_R18a_stores_keep_separate_records_and_sequences() -> None:
    first_store = _make_store()
    second_store = _make_store()

    first_refund = first_store.issue_refund("QB-1001", "F-102", "damaged")
    first_ticket = first_store.create_ticket("Refund question", "refund", "normal", "QB-1001")
    assert first_refund["ok"] is True
    assert first_ticket["ok"] is True

    assert second_store.list_refunds() == []
    assert second_store.list_tickets() == []

    second_refund = second_store.issue_refund("QB-1001", "F-102", "damaged")
    second_ticket = second_store.create_ticket("Refund question", "refund", "normal", "QB-1001")
    assert second_refund == {"ok": True, "refund_id": "RF-0001", "amount": 520}
    assert second_ticket == {"ok": True, "ticket_id": "T-0001"}

    assert len(first_store.list_refunds()) == 1
    assert len(first_store.list_tickets()) == 1
    assert first_store.list_refunds()[0]["refund_id"] == "RF-0001"
    assert first_store.list_tickets()[0]["ticket_id"] == "T-0001"


def test_edge_day_0_within_fresh_and_other_windows() -> None:
    store = _make_store()
    order = store.get_order("QB-1008")
    assert order is not None
    assert order["delivered_on"] == TODAY
    result = store.check_refund("QB-1008", "E-403", "not_working")
    assert result["eligible"] is True
    assert result["amount"] == 12500


def test_edge_unknown_formatted_order_returns_none() -> None:
    assert normalize_order_id("QB-9999") == "QB-9999"
    assert _make_store().get_order("QB-9999") is None


def test_edge_note_with_multiple_pii_types_masked() -> None:
    text = (
        "Call 0300-1234567, CNIC 12345-1234567-1, email a.b@example.com, "
        "card 1234-5678-9012-3456 for QB-1001 F-102 Rs 520."
    )
    assert mask_pii(text) == (
        "Call [PHONE], CNIC [CNIC], email [EMAIL], card [CARD] "
        "for QB-1001 F-102 Rs 520."
    )
