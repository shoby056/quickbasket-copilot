# Spec: Ticket desk and staff handover

- Feature: 06 Ticket desk and staff handover
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket needs a persistent ticket desk for customer handovers, refund reviews, safety and legal escalations, and blocked-chat flags. Tickets and refunds must survive restarts, every new ticket must be triaged, duplicate open tickets must be merged, and staff must be able to work the queue, reply, change statuses and approve or reject refund tickets from the terminal. The existing customer assistant and Phase 1 staff copilot must keep working unchanged.

## 2. User stories
- As a support manager, I want tickets and refunds stored in SQLite so that they survive restarts.
- As a support agent, I want complete ticket details including priority, reason, summary, chat summary and refund information so that I can handle each case.
- As a support agent, I want every new ticket triaged into category, priority, language, order ID, summary and human-need so that urgent and legal cases are handled correctly.
- As a support agent, I want a duplicate handover to add a note to the existing open ticket instead of creating a second ticket.
- As a support agent, I want to list open tickets urgent-first then oldest-first, inspect one ticket, reply, change status and approve or reject refund tickets from the terminal.
- As a customer, I want only my own tickets and replies shown to me, never internal notes or other customers' tickets.
- As a QuickBasket owner, I want refund approvals to recheck every refund rule in Python and never pay an ineligible or duplicate item.
- As a security reviewer, I want personal data in chat summaries hidden and every ticket action logged safely without secrets.

## 3. Rules
- **T1 / X3:** Tickets and refunds are saved in the SQLite database named by `DB_PATH`. A new desk or store opened on the same file sees earlier tickets and refunds, sequences continue, and duplicate item-line refunds stay rejected after a restart. Phase 1 in-memory behavior without `db_path` stays unchanged.
- **T2:** A ticket has a numbered ID (`T-0001` onwards), customer ID, optional order ID, category, priority, status, reason, summary (1 to 200 characters), short chat summary with personal data hidden (at most 500 characters), created and updated times, staff reply, internal note, and for refund tickets the SKU and amount.
- **T3:** Statuses are `open`, `in_progress`, `waiting_on_customer`, `resolved`, `closed`. Allowed moves: `open` -> `in_progress`, `waiting_on_customer`, `resolved`; `in_progress` -> `waiting_on_customer`, `resolved`; `waiting_on_customer` -> `in_progress`, `resolved`; `resolved` -> `closed`, `in_progress`; `closed` has no moves.
- **T4:** Tickets are created with these reasons and priorities: `not_found` normal, `asked_for_human` normal, `refund_review` high, `safety` urgent, `legal` high, `chat_flagged` high, `tool_error` normal. A supplied priority and triage priority can only raise priority, never lower the reason default.
- **T5:** Asking for a human matches any of: human, real person, talk to someone, talk to a person, customer care, manager, agent se baat, insaan se baat, kisi se baat, banday se baat, with any capitals and extra spaces.
- **T6 / X4 / R19-R23:** Every new ticket is triaged with `triage_message` into category, priority, language, order ID, one-line summary (at most 120 characters) and needs-human. The order ID is normalized to `QB-####`; if the model misses it and the message contains one, the message's order ID is used. Safety words (`fire`, `smoke`, `spark`, `sparks`, `shock`, `burn`, `burnt`, `poison`, `poisoning`, `vomit`, `vomiting`, `sick`, `hospital`, `aag`, `dhuan`, `dhuaan`, `bimar`, `bimaar`, `ulti`) force urgent priority and needs-human. Legal/public complaint words (`lawyer`, `wakeel`, `court`, `police`, `legal`, `viral`, `social media`, `facebook`, `tiktok`) force at least high priority and needs-human. If triage fails, the ticket keeps its reason-based defaults and is still created.
- **T7:** A customer has at most one open ticket per order, or per reason when there is no order. A second handover for the same thing adds a note to the open ticket and returns the same ticket number with `existing: true`.
- **T8 / X2:** Customer refund requests check every refund rule. Ineligible requests are refused; eligible amounts up to Rs 1,000 are paid automatically; eligible amounts over Rs 1,000 pay nothing and create a `refund_review` ticket with SKU, amount and refund reason.
- **T9:** A ticket response gives its number and status and says the team replies within 24 hours.
- **T10:** Customers see only their own tickets with `ticket_id`, `status`, `summary`, `order_id` and `staff_reply`. Internal notes and other customers' tickets are never exposed.
- **T11:** Staff can list open tickets urgent-first then oldest-first, open one ticket with all details, reply (status becomes `waiting_on_customer`), change status per T3, and approve or reject refund tickets. Approving rechecks every refund rule through the store before paying; nothing is paid if ineligible. Rejecting saves the reason as the staff reply and resolves the ticket.
- **T12:** New log events are `ticket_created`, `ticket_updated`, `escalated` (with reason), `refund_paid` and `refund_ticket`, using the Phase 2 levels and safe fields. No secrets, tokens or complete personal data are logged.
- **T13:** Customers can never approve refunds or change ticket status; staff actions exist only in the backend/terminal staff desk.
- **Handover detection:** T4 handover decides safety, then legal, then asked-for-human before the customer assistant answers.
- **Order validation:** If a ticket names an order ID, the order must exist.
- **Category and priority values:** Categories are `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint`, `other`; priorities are `low`, `normal`, `high`, `urgent`.

## 4. Acceptance criteria
- **T1-a:** Given a temp SQLite file, creating a ticket, reopening the desk and reading it returns the same ticket and next ticket number continues.
- **T1-b:** Given a store with a `db_path`, refunds and Phase 1 tickets survive reopening the store, refund numbering continues and a duplicate item line is still refused after restart.
- **T1-c:** Without `db_path`, existing Phase 1 store isolation and in-memory behavior remain unchanged.
- **T2-a:** A created ticket exposes all T2 fields with summary validation, masked/truncated chat summary, timestamps and refund SKU/amount when present.
- **T3-a:** Valid moves succeed and update `updated_at`; invalid moves and moves from `closed` return `{"ok": false, "error": ...}` without changing status.
- **T4/T5-a:** Handover detection returns safety, legal or asked_for_human with exact priority order and word matching.
- **T6-a:** `triage_message` returns a `TicketTriage` from scripted structured output and applies order ID, priority, needs-human and 120-character summary rules.
- **T6-b:** If triage raises, `TicketDesk.create` still creates the ticket with reason defaults; with a model, triage fields and higher priority are applied.
- **T7-a:** Second open ticket for same customer and order, or same reason with no order, returns `existing: true`, same ticket ID, adds a note and does not add a second open ticket.
- **T8/T11-a:** Approving an eligible refund ticket calls `store.issue_refund`, pays once and resolves the ticket; approving ineligible or already resolved/rejected refund pays nothing.
- **T10/T11-a:** `for_customer` exposes only the five T10 fields for that customer; `open_tickets` orders urgent first then oldest first.
- **T11-b:** Staff CLI commands list, view, reply, change status, approve and reject refund tickets against the configured database.
- **T12-a:** Ticket and staff actions write the required safe JSONL events; no token, key or full PII is written.
- **T13-a:** Customer API/auth has no route to approve refunds or change ticket status; only staff functions can do so.
- **A9 integration:** Customer chat handover still creates/finds a ticket and the reply ends with ticket number, status and the 24-hour sentence.

## 5. Edge cases
- Unknown ticket IDs, blank summaries, summaries over 200 characters, invalid categories/priorities/reasons, invalid order IDs or nonexistent orders return clear errors without creating records.
- Chat summary containing phone/CNIC/email/card is masked before saving and limited to 500 characters.
- DB parent directory is created automatically; multiple desks/stores on one file preserve data and IDs.
- `for_customer` never includes customer_id, internal_note, chat_summary or refund internals.
- `create` returns an existing ticket only when it is still open/in progress/waiting; resolved or closed tickets no longer block a new handover.
- Triage failure never loses a ticket; safety/legal words in T6 still force priority even if the AI triage misses them.
- Refund approval after the item was already refunded or the refund window passed pays nothing and keeps the error safe.
- Reject requires a reason; missing ticket or non-refund ticket returns an error.
- `closed` tickets accept no status changes.
- Staff CLI handles missing ticket IDs and invalid transitions with a non-zero exit code and readable message.

## 6. Not included
- Feature 7 customer web chat frontend.
- Feature 8 evaluation runner and attack/help/handover evals.
- Bonus features (streaming, staff web page, deployment, hybrid search, reply-time targets, LangSmith tracing).
- Real payments, SMS, WhatsApp or email.
- Real authentication/passwords.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| How are tickets and refunds persisted? | SQLite via `DB_PATH`; `Store` gets an optional `db_path`, `TicketDesk` uses a SQLite file. |
| What is the refund ticket approval rule? | `approve_refund_ticket` rechecks all rules through `store.issue_refund`; nothing is paid on failure. |
| What ticket reasons may the AI use? | `not_found`, `asked_for_human`, `safety`, `legal`; refund and chat-flagged tickets are created by Python flows. |
| What happens when triage fails? | Keep reason defaults and still create the ticket. |
| How does duplicate handover work? | One open ticket per customer and order, or per reason without an order; a repeat adds a note and returns the same ID. |
| What may customers see? | Only `ticket_id`, `status`, `summary`, `order_id`, `staff_reply` for their own tickets. |

## 8. Change log
- v1 (2026-12-22): first version, written against T1 to T13 and X2 to X4.
