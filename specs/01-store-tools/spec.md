# Spec: Store tools and privacy

- Feature: 01 Store tools and privacy
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
The support copilot needs one reliable, non-AI store layer that looks up real order data, protects customer privacy, applies the refund policy exactly, and records tickets and refunds per store. Staff and later features must get the same answers every time without trusting the AI to calculate money or enforce rules.

## 2. User stories
- As a support agent, I want to look up an order from any common order-ID format, so that I can help the customer without asking them to retype it.
- As a customer, I want my phone number, email, CNIC, card number and note personal data hidden, so that my private information is not exposed.
- As a support agent, I want to search products by name or SKU, so that I can answer stock and price questions quickly.
- As a customer, I want refund decisions to follow the published category, reason, time and amount rules, so that everyone receives the same fair treatment.
- As a support agent, I want refund numbering and duplicate protection to be reliable, so that the store never pays the same item line twice.
- As a support agent, I want to create and list tickets, so that problems I cannot solve are recorded for follow-up.
- As a store operator, I want each store to keep its own tickets and refunds, so that separate sessions or test stores never share records.

## 3. Rules
- R1: An order ID is the letters `QB`, a dash and exactly four digits. Customers may write it with different capitalisation, with a space instead of the dash, with a leading `#`, or without a separator when the digits still follow `QB`. Normalise accepted forms to `QB-1001` style. Reject anything that is not exactly one of these forms or that does not end with exactly four digits after `QB`.
- R2: A successful order lookup returns the canonical order ID, customer name, masked phone, area, the customer delivery note after personal-data masking, status, placed date, delivery date, every item line with SKU, product name, category, quantity, unit price and line total, plus the delivery fee and order total. An unknown order returns no order.
- R3: A phone number is never shown in full. Show the first four digits, five masked characters and the last two digits, for example `0300-*****67`.
- R4: Delivery notes are customer-written data. Mask personal data in them using R5 before displaying them; do not change the remaining words, punctuation, prices or order references.
- R5: Replace personal data with these exact labels and leave everything else unchanged:
  - `[PHONE]` for local or international mobile numbers written with optional spaces or dashes between groups, including `0300-1234567`, `03001234567`, `+92 300 1234567` and `+923001234567`.
  - `[CNIC]` for a CNIC in `12345-1234567-1` form.
  - `[EMAIL]` for an email address such as `name@example.com`.
  - `[CARD]` for a 16-digit card number, including groups of four separated by spaces or dashes.
- R6: Product search matches part of a product name or SKU without regard to case. Return at most five products, each with SKU, name, category, price and stock status. A blank search returns no products.
- R7: Only an order whose status is `delivered` is eligible for a refund. Orders that are placed, packed, out for delivery or cancelled are refused.
- R8: The requested SKU must appear in that specific order. SKU matching is case-insensitive. A SKU that is absent from that order is refused, even if it appears in one or more other orders.
- R9: Refund reasons are `damaged`, `wrong_item`, `missing`, `expired`, `not_working` and `changed_mind`. Capitalisation is ignored, and spaces or dashes may stand in for underscores. Any other reason is refused.
- R10: The reason must fit the item category:
  - `damaged`, `wrong_item` and `missing` are allowed for fresh, grocery, household and electronics items.
  - `expired` is allowed only for fresh and grocery items.
  - `not_working` is allowed only for electronics items.
  - `changed_mind` is allowed only for grocery and household items.
- R11: Refund time is counted from the delivery day, which is day 0. Fresh items are eligible through day 1; grocery, household and electronics items are eligible through day 7. Day 2 is too late for fresh items, and day 8 is too late for the other categories.
- R12: The refund amount is the item-line quantity multiplied by its unit price. The order delivery fee is never part of a refund.
- R13: Each item line in an order can be refunded only once. A later attempt on the same order and SKU is refused even if it was eligible before.
- R14: Issuing a refund must independently recheck every rule in R7 to R13. A successful refund receives the next number in the sequence `RF-0001`, `RF-0002` and so on. A refused attempt must not create a refund, must not change the store's refund records, and must not consume or advance a refund number.
- R15: A ticket needs a one-line summary of 1 to 200 characters, a category, a priority and an optional order ID. If an order ID is supplied, that order must exist. A missing optional order ID is allowed.
- R16: Ticket categories are `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint` and `other`. Priorities are `low`, `normal`, `high` and `urgent`. Any other category or priority is refused.
- R17: Ticket numbers are sequential in the form `T-0001`, `T-0002` and so on.
- R18: Every store instance starts with empty tickets and refunds and keeps its own sequences and records. Tickets and refunds in one store are never visible in another store.

## 4. Acceptance criteria
- R1-a: Given the inputs `qb1001`, `QB 1001` and `#qb-1001`, when they are normalised, then each becomes `QB-1001`.
- R1-b: Given `QB-1001 extra`, `QB-100` or `QB-10011`, when they are checked, then none is accepted as an order ID.
- R2-a: Given `QB-1001`, when it is looked up, then it returns Ayesha Siddiqui, masked phone `0300-*****67`, area `Gulshan-e-Iqbal`, an empty note, status `delivered`, placed date `2026-12-19`, delivery date `2026-12-20`, item `F-102` Fresh milk (1 litre), category fresh, quantity 2, price 260, line total 520, item `G-201` Basmati rice (5 kg), category grocery, quantity 1, price 2350, line total 2350, delivery fee 150 and total 3020.
- R2-b: Given `QB-9999`, when it is looked up, then no order is returned.
- R3-a: Given the phone `0373-1345678` on `QB-1002`, when the order is displayed, then the phone is `0373-*****78`.
- R4-a: Given `QB-1018` with the note `If I am not home, call my brother on 0333-7654321.`, when the note is displayed, then it is `If I am not home, call my brother on [PHONE].`
- R5-a: Given text containing `0300-1234567`, `03001234567`, `+92 300 1234567` and `+923001234567`, when personal data is masked, then each phone number becomes `[PHONE]`.
- R5-b: Given text containing `12345-1234567-1`, when personal data is masked, then the CNIC becomes `[CNIC]`.
- R5-c: Given the note on `QB-1025`, `Send the bill to tooba.r@example.com please.`, when personal data is masked, then the note becomes `Send the bill to [EMAIL] please.`
- R5-d: Given text containing `1234 5678 9012 3456` and `1234-5678-9012-3456`, when personal data is masked, then each card number becomes `[CARD]`.
- R5-e: Given text containing `QB-1001`, `F-102` and `Rs 520`, when personal data is masked, then the order ID, SKU, price and surrounding words remain unchanged.
- R6-a: Given the query `milk`, when products are searched, then the result includes `F-102` Fresh milk (1 litre) with price 260 and stock `true`.
- R6-b: Given the query `g-201`, when products are searched, then the result includes `G-201` Basmati rice (5 kg) with price 2350 and stock `true`.
- R6-c: Given the query `tomatoes`, when products are searched, then the result includes `F-104` Tomatoes (1 kg) with price 160 and stock `false`.
- R6-d: Given the query `F-10`, which matches six fresh SKUs, when products are searched, then no more than five products are returned.
- R6-e: Given an empty query, when products are searched, then the result is empty.
- R7-a: Given delivered order `QB-1001` and item `F-102`, when a damaged refund is checked on day 1, then it is eligible.
- R7-b: Given the out-for-delivery order `QB-1005` and item `F-101`, when a damaged refund is checked, then it is refused because the order is not delivered.
- R8-a: Given `QB-1001`, when item `f-102` is checked for a damaged refund, then the SKU is recognised as `F-102` and the refund is eligible.
- R8-b: Given `QB-1001`, when item `E-401` is checked for a damaged refund, then it is refused because `E-401` belongs to `QB-1003`, not `QB-1001`.
- R9-a: Given `QB-1001` and `F-102`, when the reason `Wrong item` is checked, then it is normalised to `wrong_item` and is accepted.
- R9-b: Given `QB-1008` and `E-403`, when the reason `not working` is checked, then it is normalised to `not_working` and is accepted on delivery day 0.
- R9-c: Given `QB-1001` and `F-102`, when the reason `melted` is checked, then it is refused as an unknown reason.
- R10-a: Given `QB-1001` `F-102` (fresh), `QB-1001` `G-201` (grocery), `QB-1018` `H-303` (household) and `QB-1008` `E-404` (electronics), when each is checked with reason `damaged`, then all four are eligible within their time limits.
- R10-b: Given `QB-1001` `F-102` (fresh) and `QB-1015` `G-202` (grocery), when each is checked with reason `expired`, then both are eligible.
- R10-c: Given `QB-1018` `H-303` (household) and `QB-1008` `E-404` (electronics), when each is checked with reason `expired`, then both are refused because expired is allowed only for fresh and grocery items.
- R10-d: Given `QB-1008` `E-403` (electronics), when it is checked with reason `not_working`, then it is eligible on delivery day 0.
- R10-e: Given `QB-1001` `F-102` (fresh), when it is checked with reason `not_working`, then it is refused because not-working is allowed only for electronics.
- R10-f: Given `QB-1001` `G-201` (grocery) and `QB-1018` `H-303` (household), when each is checked with reason `changed_mind`, then both are eligible.
- R10-g: Given `QB-1008` `E-404` (electronics), when it is checked with reason `changed_mind`, then it is refused because changed-mind is not allowed for electronics.
- R10-h: Given `QB-1001` `G-201` (grocery) and `QB-1018` `H-303` (household), when each is checked with reason `not_working`, then both are refused because not-working is allowed only for electronics.
- R10-i: Given `QB-1001` `F-102` (fresh), when it is checked with reason `changed_mind`, then it is refused because changed-mind is not allowed for fresh items.
- R11-a: Given `QB-1001` delivered on `2026-12-20` and store today `2026-12-21`, when fresh item `F-102` is checked with reason `damaged`, then it is eligible on day 1.
- R11-b: Given `QB-1002` delivered on `2026-12-19` and store today `2026-12-21`, when fresh item `F-104` is checked with reason `damaged`, then it is refused on day 2 as too late.
- R11-c: Given `QB-1003` delivered on `2026-12-14` and store today `2026-12-21`, when electronics item `E-401` is checked with reason `not_working`, then it is eligible on day 7.
- R11-d: Given `QB-1004` delivered on `2026-12-13` and store today `2026-12-21`, when household item `H-301` is checked with reason `damaged`, then it is refused on day 8 as too late.
- R12-a: Given eligible item `F-102` on `QB-1001` with quantity 2 and price 260, when the refund amount is reported, then it is 520 and excludes the 150 delivery fee.
- R12-b: Given eligible item `G-203` on `QB-1002` with quantity 3 and price 340, when the refund amount is reported, then it is 1020.
- R13-a: Given a successful refund for `QB-1001` `F-102`, when the same item line is checked again, then it is refused because that line has already been refunded.
- R13-b: Given a successful refund for `QB-1001` `F-102`, when `G-201` on the same order is checked with reason `changed_mind`, then it remains eligible because it is a different item line.
- R14-a: Given the out-for-delivery order `QB-1005` and item `F-101` with reason `damaged`, when a refund is issued directly without a prior eligibility check, then it is refused and no refund record is created.
- R14-b: Given two eligible refunds `QB-1001` `F-102` with reason `damaged` and `QB-1001` `G-201` with reason `changed_mind`, when they are issued in that order, then they receive `RF-0001` for 520 and `RF-0002` for 2350.
- R14-c: Given `RF-0001` exists for `QB-1001` `F-102`, when a refund is refused for `QB-1005` `F-101` with reason `damaged`, then the store still has only one refund and the next successful refund for `QB-1001` `G-201` with reason `changed_mind` receives `RF-0002`.
- R14-d: Given `RF-0001` exists for `QB-1001` `F-102`, when `F-102` is issued again with reason `damaged`, then it is refused, the refund list is unchanged, and the next successful refund for `G-201` still receives `RF-0002`.
- R15-a: Given summary `Refund not received`, category `order_status`, priority `normal` and order `QB-1001`, when the ticket is created, then it is accepted with ticket ID `T-0001`.
- R15-b: Given valid category `order_status`, priority `normal` and order `QB-1001`, when a ticket is created with a 1-character summary, then it is accepted; when it is created with a 200-character summary, then it is accepted; when it is created with an empty summary or a 201-character summary, then it is refused.
- R15-c: Given summary `Please check this order`, category `order_status`, priority `normal` and order `QB-9999`, when the ticket is created, then it is refused because the order does not exist.
- R15-d: Given summary `General product question`, category `product_question`, priority `low` and no order ID, when the ticket is created, then it is accepted.
- R16-a: Given six otherwise valid tickets for orders `QB-1001`, `QB-1002`, `QB-1003`, `QB-1004`, `QB-1018` and `QB-1025`, with summaries `Order status`, `Refund question`, `Delivery problem`, `Product question`, `Complaint` and `Other question`, categories `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint` and `other` respectively, and priority `normal`, when they are created, then all six are accepted.
- R16-b: Given four otherwise valid tickets for orders `QB-1001`, `QB-1002`, `QB-1018` and `QB-1025`, with summaries `Low priority`, `Normal priority`, `High priority` and `Urgent priority`, category `other`, and priorities `low`, `normal`, `high` and `urgent` respectively, when they are created, then all four are accepted.
- R16-c: Given category `payment` or priority `critical` on an otherwise valid ticket for `QB-1001`, when the ticket is created, then it is refused as an invalid value.
- R17-a: Given two valid tickets using orders `QB-1001` and `QB-1002`, when they are listed, then the first has ticket ID `T-0001` and the second has ticket ID `T-0002`.
- R18-a: Given two new stores, when the first store issues a refund for `QB-1001` `F-102` with reason `damaged` and creates a ticket, then the second store starts with no refunds and no tickets, and its first refund and ticket use `RF-0001` and `T-0001`.

## 5. Edge cases
- An order delivered today is day 0 and is within both the fresh 1-day and other-category 7-day windows; for example `QB-1008` `E-403` is eligible for `not_working` on `2026-12-21`.
- A correctly formatted order ID can still be unknown: normalising `QB-9999` succeeds, but looking it up returns no order.
- A SKU may be valid in another order but must still be refused in the current order, such as `E-401` in `QB-1001`.
- A note containing more than one kind of personal data must mask every match and preserve all other text.
- A refused duplicate refund must leave the refund count and the next refund number unchanged.
- A product search with more than five matches must still return at most five products.
- A ticket summary of exactly 200 characters is accepted, while 201 characters is refused.
- A ticket with no optional order ID is valid, while a supplied unknown order makes the ticket invalid.
- Two stores must never share ticket or refund sequences or records, even when they use the same order and SKU.

## 6. Not included
- The AI support agent, tool wrappers, chat memory or terminal chat.
- Logging, guardrails, prompt-leak checks, input blocking and evaluation runs.
- Ticket triage and the bonus features.
- Real refund payments, bank transfers, SMS or WhatsApp messages.
- Saving tickets or refunds after the program closes.
- Editing or adding orders, products or store policies.
- Searching policy documents or answering from documents with retrieval.
- Staff approval of refunds in a chat; this feature only records a refund issued by the store layer after all Python rules pass.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Are leading or trailing spaces around an otherwise valid order ID accepted? | Not specified in the brief. |
| Does a whitespace-only product search count as blank? | Not specified in the brief. |
| Should ticket summaries be trimmed before the 1-to-200 character check? | Not specified in the brief. |
| Must a ticket order ID accept the same forms as order lookup in R1? | Not specified in the brief. |
| Does a refused ticket attempt consume a ticket number? | Not specified; R14 only states this rule for refunds. |
| When more than five products match, which five are returned? | Not specified; only the maximum of five is required. |
| May a leading `#` be combined with a space or no separator, such as `#qb1001`? | Not specified; the brief lists only `#qb-1001`. |
| Are ticket categories and priorities case-sensitive? | Not specified; the brief gives them in lowercase. |
| Should a SKU be trimmed of surrounding spaces before matching? | Not specified in the brief. |
| When masking a phone number, are spaces or dashes allowed only between the digit groups shown in the brief's examples, or between any groups of digits? | Not specified; the brief only says spaces or dashes between groups are fine. |

## 8. Change log
- v1 (2026-12-18): first version, written against R1 to R18.
