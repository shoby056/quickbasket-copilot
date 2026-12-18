# Plan: Store tools and privacy

- Spec: specs/01-store-tools/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build the plain-Python store layer in `copilot/store.py` and the personal-data masking function in `copilot/safety.py`, using the read-only supplied files in `data/`. Each `Store` instance loads orders and products once, keeps its own tickets, refunds and sequence counters, and never uses an AI model. All masking goes through `mask_pii(text)`, and `issue_refund` reuses the same eligibility checks as `check_refund` so refund rules and money calculations exist in one place. Tests are written first in `tests/test_store.py` for every acceptance criterion and listed edge case, then code is added until all tests pass.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/store.py | New | Provides `normalize_order_id(text)`, `Store(data_dir="data", today=None)`, and the store methods for orders, products, refund checks, refund issuing, tickets and lists (R1–R18). |
| copilot/safety.py | New | Provides `mask_pii(text)` to replace personal data with the exact labels in R5; used by store outputs and delivery notes. |
| tests/test_store.py | New | Offline pytest tests, one per acceptance criterion R1–R18 plus edge-case tests; uses only the supplied data and explicit store dates. |
| data/orders.json, data/products.json | Unchanged | Supplied read-only data loaded by `Store`; never modified by the feature or tests. |

## 3. Data
`Store` reads the supplied JSON arrays from `data_dir` as UTF-8 and builds lookup maps by canonical order ID and SKU. It does not write back to the data files.

Returned order shape (example for `QB-1001`, after masking):
```json
{
  "order_id": "QB-1001",
  "customer_name": "Ayesha Siddiqui",
  "phone": "0300-*****67",
  "area": "Gulshan-e-Iqbal",
  "note": "",
  "status": "delivered",
  "placed_on": "2026-12-19",
  "delivered_on": "2026-12-20",
  "items": [
    {"sku": "F-102", "name": "Fresh milk (1 litre)", "category": "fresh", "qty": 2, "price": 260, "line_total": 520},
    {"sku": "G-201", "name": "Basmati rice (5 kg)", "category": "grocery", "qty": 1, "price": 2350, "line_total": 2350}
  ],
  "delivery_fee": 150,
  "total": 3020
}
```

Product shape (example):
```json
{"sku": "F-102", "name": "Fresh milk (1 litre)", "category": "fresh", "price": 260, "in_stock": true}
```

Per-store records and counters (starting empty, counters starting at 1):
```json
// ticket
{"ticket_id": "T-0001", "summary": "Refund not received", "category": "order_status", "priority": "normal", "order_id": "QB-1001"}
// refund
{"refund_id": "RF-0001", "order_id": "QB-1001", "sku": "F-102", "reason": "damaged", "amount": 520}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `mask_pii(text)` | text | Same text with phone, CNIC, email and card data replaced by `[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]`; all other text unchanged | R5 (R5-a, R5-b, R5-c, R5-d, R5-e); used for notes under R4 |
| `normalize_order_id(text)` | text | Canonical `QB-1001`-style ID, or `None` when the input is not an accepted order ID | R1 (R1-a, R1-b) |
| `Store(data_dir="data", today=None)` | data folder; date text like `"2026-12-21"`, or `None` to use `store_today()` | Store instance with its own empty tickets, refunds, sequence counters and loaded order/product data | R18 (R18-a); data loading for R2 and R6 |
| `store.get_order(order_id)` | order ID in any accepted form | Order dictionary with canonical ID, masked phone and masked note, customer details, status, dates, item lines with product name/category/line total, delivery fee and total; or `None` | R1–R4 (R1-a–R4-a) |
| `store.find_products(query)` | search text | List of at most 5 product dictionaries with `sku`, `name`, `category`, `price`, `in_stock`; empty list for a blank query | R6 (R6-a, R6-b, R6-c, R6-d, R6-e) |
| `store.check_refund(order_id, sku, reason)` | order ID, SKU, reason text | `{"eligible": bool, "amount": int, "message": str}`; amount is 0 when not eligible | R7–R13 (R7-a, R7-b, R8-a, R8-b, R9-a, R9-b, R9-c, R10-a–R10-i, R11-a–R11-d, R12-a, R12-b, R13-a, R13-b) |
| `store.issue_refund(order_id, sku, reason)` | order ID, SKU, reason text | `{"ok": True, "refund_id": "RF-0001", "amount": int}` or `{"ok": False, "error": str}`; refused attempts do not change records or consume a number | R14 (R14-a, R14-b, R14-c, R14-d); reuses R7–R13 checks |
| `store.create_ticket(summary, category, priority, order_id=None)` | summary, category, priority and optional order ID | `{"ok": True, "ticket_id": "T-0001"}` or `{"ok": False, "error": str}` | R15 (R15-a, R15-b, R15-c, R15-d), R16 (R16-a, R16-b, R16-c), R17 (R17-a) |
| `store.list_tickets()` | none | List of ticket dictionaries with `ticket_id`, `summary`, `category`, `priority`, `order_id` | R15 (R15-a), R17 (R17-a), R18 (R18-a) |
| `store.list_refunds()` | none | List of refund dictionaries with `refund_id`, `order_id`, `sku`, `reason`, `amount` | R14 (R14-a–R14-d), R18 (R18-a) |

## 5. Screens
No screens. This feature is a plain-Python store and privacy layer; it has no terminal chat, UI or model calls. It is exercised through its functions and methods by tests and later features.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R1a_normalizes_order_id_forms` | R1-a | tests/test_store.py |
| `test_R1b_rejects_invalid_order_ids` | R1-b | tests/test_store.py |
| `test_R2a_lookup_returns_full_order_details` | R2-a | tests/test_store.py |
| `test_R2b_unknown_order_returns_none` | R2-b | tests/test_store.py |
| `test_R3a_masks_phone_on_order` | R3-a | tests/test_store.py |
| `test_R4a_masks_phone_in_delivery_note` | R4-a | tests/test_store.py |
| `test_R5a_masks_phone_number_formats` | R5-a | tests/test_store.py |
| `test_R5b_masks_cnic` | R5-b | tests/test_store.py |
| `test_R5c_masks_email_in_note` | R5-c | tests/test_store.py |
| `test_R5d_masks_card_numbers` | R5-d | tests/test_store.py |
| `test_R5e_preserves_non_personal_text` | R5-e | tests/test_store.py |
| `test_R6a_search_milk` | R6-a | tests/test_store.py |
| `test_R6b_search_sku_case_insensitive` | R6-b | tests/test_store.py |
| `test_R6c_search_out_of_stock_product` | R6-c | tests/test_store.py |
| `test_R6d_search_returns_at_most_five` | R6-d | tests/test_store.py |
| `test_R6e_empty_search_returns_empty` | R6-e | tests/test_store.py |
| `test_R7a_delivered_order_eligible` | R7-a | tests/test_store.py |
| `test_R7b_not_delivered_order_refused` | R7-b | tests/test_store.py |
| `test_R8a_sku_case_insensitive` | R8-a | tests/test_store.py |
| `test_R8b_sku_not_in_order_refused` | R8-b | tests/test_store.py |
| `test_R9a_reason_wrong_item_normalized` | R9-a | tests/test_store.py |
| `test_R9b_reason_not_working_normalized` | R9-b | tests/test_store.py |
| `test_R9c_unknown_reason_refused` | R9-c | tests/test_store.py |
| `test_R10a_damaged_all_categories_eligible` | R10-a | tests/test_store.py |
| `test_R10b_expired_fresh_grocery_eligible` | R10-b | tests/test_store.py |
| `test_R10c_expired_household_electronics_refused` | R10-c | tests/test_store.py |
| `test_R10d_not_working_electronics_eligible` | R10-d | tests/test_store.py |
| `test_R10e_not_working_fresh_refused` | R10-e | tests/test_store.py |
| `test_R10f_changed_mind_grocery_household_eligible` | R10-f | tests/test_store.py |
| `test_R10g_changed_mind_electronics_refused` | R10-g | tests/test_store.py |
| `test_R10h_not_working_grocery_household_refused` | R10-h | tests/test_store.py |
| `test_R10i_changed_mind_fresh_refused` | R10-i | tests/test_store.py |
| `test_R11a_fresh_day_1_allowed` | R11-a | tests/test_store.py |
| `test_R11b_fresh_day_2_refused` | R11-b | tests/test_store.py |
| `test_R11c_electronics_day_7_allowed` | R11-c | tests/test_store.py |
| `test_R11d_household_day_8_refused` | R11-d | tests/test_store.py |
| `test_R12a_refund_amount_excludes_delivery_fee` | R12-a | tests/test_store.py |
| `test_R12b_refund_amount_quantity_times_price` | R12-b | tests/test_store.py |
| `test_R13a_same_item_line_refunded_once` | R13-a | tests/test_store.py |
| `test_R13b_different_item_line_remains_eligible` | R13-b | tests/test_store.py |
| `test_R14a_issue_refund_rechecks_eligibility` | R14-a | tests/test_store.py |
| `test_R14b_refund_numbers_sequential` | R14-b | tests/test_store.py |
| `test_R14c_refused_refund_does_not_consume_number` | R14-c | tests/test_store.py |
| `test_R14d_duplicate_refund_does_not_consume_number` | R14-d | tests/test_store.py |
| `test_R15a_create_ticket_accepted` | R15-a | tests/test_store.py |
| `test_R15b_ticket_summary_length_boundaries` | R15-b | tests/test_store.py |
| `test_R15c_ticket_unknown_order_refused` | R15-c | tests/test_store.py |
| `test_R15d_ticket_without_order_accepted` | R15-d | tests/test_store.py |
| `test_R16a_all_allowed_ticket_categories` | R16-a | tests/test_store.py |
| `test_R16b_all_allowed_ticket_priorities` | R16-b | tests/test_store.py |
| `test_R16c_invalid_ticket_category_or_priority_refused` | R16-c | tests/test_store.py |
| `test_R17a_ticket_numbers_sequential` | R17-a | tests/test_store.py |
| `test_R18a_stores_keep_separate_records_and_sequences` | R18-a | tests/test_store.py |
| `test_edge_day_0_within_fresh_and_other_windows` | Edge case: delivery day is day 0 (`QB-1008` `E-403` `not_working` on `2026-12-21`; R9-b, R10-d, R11) | tests/test_store.py |
| `test_edge_unknown_formatted_order_returns_none` | Edge case: `QB-9999` normalises but lookup returns `None` (R1, R2-b) | tests/test_store.py |
| `test_edge_note_with_multiple_pii_types_masked` | Edge case: multiple personal-data types in one note are all masked and other text is preserved (R4, R5) | tests/test_store.py |

Remaining edge cases from the spec are covered by the criterion tests above:
- SKU valid in another order but absent from `QB-1001` (`E-401`) — `test_R8b_sku_not_in_order_refused`.
- Refused duplicate refund leaves refund count and next number unchanged — `test_R14d_duplicate_refund_does_not_consume_number`.
- Product search with more than five matches returns at most five — `test_R6d_search_returns_at_most_five`.
- Ticket summary of exactly 200 accepted, 201 refused — `test_R15b_ticket_summary_length_boundaries`.
- Ticket with no order ID valid, supplied unknown order invalid — `test_R15d_ticket_without_order_accepted` and `test_R15c_ticket_unknown_order_refused`.
- Two stores never share tickets, refunds or sequences — `test_R18a_stores_keep_separate_records_and_sequences`.

## 7. Risks
- Personal-data patterns may miss a phone format or over-mask normal text; `test_R5a` to `test_R5e` and the multi-PII edge test will show this.
- Day counting may be off by one at day 0, day 1/day 2 and day 7/day 8; `test_R11a` to `test_R11d` and the day-0 edge test will show this.
- `issue_refund` may skip a rule or consume a refund number on a refused attempt; `test_R14a` to `test_R14d` assert the records and next number stay unchanged after refusals.
- Shared module-level data could leak tickets, refunds or sequences between stores; `Store` keeps all state per instance and `test_R18a` checks isolation.
- Calling `Store()` with `today=None` depends on `STORE_TODAY` from the local environment; tests pass `today="2026-12-21"` explicitly and must not need `.env`.
- Open questions in spec section 7 (order-ID spaces, blank searches, summary trimming, ticket order-ID forms, refused ticket numbering, result choice beyond five, category/priority case, SKU trimming, phone grouping) are not decided; do not invent rules for them without client approval.
