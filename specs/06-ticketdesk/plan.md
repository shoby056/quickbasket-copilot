# Plan: Ticket desk and staff handover

- Spec: specs/06-ticketdesk/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Add `copilot/tickets.py` with the SQLite-backed `TicketDesk`, handover detection, constants and staff refund ticket actions. Add `copilot/triage.py` with `TicketTriage`, `apply_priority_rules` and `triage_message`. Add optional SQLite persistence to `Store` through `db_path`, using separate tables so the Phase 1 store and Feature 6 desk can share the configured database. Add staff and triage commands to `copilot/cli.py`. Replace the Feature 5 in-memory fallback desk in `copilot/api.py` with `TicketDesk` backed by the configured database, while keeping injected test fakes working.

Every ticket created through `TicketDesk.create` runs triage safely; triage failures are caught and reason-based defaults remain. Customer identity and privacy stay in existing Feature 5 backend/tools; staff-only actions remain in `TicketDesk` and CLI.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/triage.py` | New | `TicketTriage`, priority/order/summary rules, `triage_message`. |
| `copilot/tickets.py` | New | `REASONS`, `STATUSES`, `MOVES`, `detect_handover`, SQLite `TicketDesk`, `approve_refund_ticket`, `reject_refund_ticket`. |
| `copilot/store.py` | Changed | Optional `db_path` persistence for Phase 1 tickets and refunds, including sequence recovery and duplicates after restart. |
| `copilot/config.py` | Changed | Small `get_db_path()` settings helper for the configured SQLite path. |
| `copilot/api.py` | Changed | Default `Store`/`TicketDesk` use `DB_PATH`; remove in-memory fallback desk usage while preserving injected fakes and Feature 5 behavior. |
| `copilot/cli.py` | Changed | `staff` commands (`tickets`, `ticket`, `reply`, `status`, `approve`, `reject`) and `triage` command. |
| `tests/test_tickets.py` | New | Offline tests for T1-T13, persistence, privacy, staff CLI and API integration. |
| `tests/test_triage.py` | New | Offline tests for R19-R23 triage rules and failure handling. |
| `specs/06-ticketdesk/spec.md`, `plan.md`, `tasks.md` | New | Feature 6 specification, plan and task list. |
| `data/*`, `CLIENT-BRIEF*.md`, `TECH-REQUIREMENTS*.md`, `AGENTS.md` | Unchanged | Supplied read-only contracts and data. |

## 3. Data
SQLite tables for `TicketDesk`:
```
tickets(
  ticket_id TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  order_id TEXT,
  category TEXT NOT NULL,
  priority TEXT NOT NULL,
  status TEXT NOT NULL,
  reason TEXT NOT NULL,
  summary TEXT NOT NULL,
  chat_summary TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  staff_reply TEXT,
  internal_note TEXT NOT NULL,
  language TEXT,
  needs_human INTEGER,
  sku TEXT,
  amount INTEGER,
  refund_reason TEXT,
  refund_json TEXT
)
```
SQLite tables for `Store` persistence:
```
phase1_tickets(id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id TEXT UNIQUE, summary TEXT, category TEXT, priority TEXT, order_id TEXT)
phase1_refunds(id INTEGER PRIMARY KEY AUTOINCREMENT, refund_id TEXT UNIQUE, order_id TEXT, sku TEXT, reason TEXT, amount INTEGER)
```

Ticket dict returned by `TicketDesk.get` contains all T2 fields (`ticket_id`, `customer_id`, `order_id`, `category`, `priority`, `status`, `reason`, `summary`, `chat_summary`, `created_at`, `updated_at`, `staff_reply`, `internal_note`) plus `language`, `needs_human`, `sku`, `amount`, `refund_reason` and `refund` dict when applicable.

`TicketDesk.for_customer` returns exactly:
```json
{"ticket_id": "T-0001", "status": "open", "summary": "...", "order_id": null, "staff_reply": null}
```

Ticket creation result:
```json
{"ok": true, "ticket_id": "T-0001", "status": "open", "existing": false}
```
or `{"ok": false, "error": "..."}`.

## 4. Functions
| Function/class | Input | Output | Rules |
|---|---|---|---|
| `TicketTriage` | Pydantic model fields category, priority, language, order_id, summary, needs_human | Structured triage object | R19 |
| `apply_priority_rules(triage, text)` | triage and message | new `TicketTriage` | R20-R23 |
| `triage_message(text, model)` | message and chat model | `TicketTriage` | One structured-output call, then rules; no real model creation |
| `REASONS` | none | exact reason-to-default-priority map | T4 |
| `STATUSES`, `MOVES` | none | statuses and allowed transitions | T3 |
| `detect_handover(text)` | customer message | `"safety"`, `"legal"`, `"asked_for_human"` or `None` | T4/T5/R21/R22 in order |
| `TicketDesk(db_path=":memory:", model=None)` | SQLite path and optional triage model | persistent desk | T1-T7, T10-T11 |
| `desk.create(customer_id, reason, summary, category="other", priority=None, order_id=None, chat_summary="", refund=None)` | handover fields | creation result with `existing` flag | T2/T4/T6/T7 |
| `desk.get(ticket_id)` | ticket ID | full ticket dict or `None` | T2 |
| `desk.for_customer(customer_id)` | customer ID | list of five-field dicts | T10 |
| `desk.open_tickets()` | none | non-resolved/closed tickets urgent-first, oldest-first | T11 |
| `desk.set_status(ticket_id, status)` | ticket ID, target status | `{"ok": True}` or error | T3 |
| `desk.reply(ticket_id, text)` | ticket ID, reply | ok/error; saves reply and sets `waiting_on_customer` | T11 |
| `desk.add_note(ticket_id, text)` | ticket ID, note | ok/error; appends internal note | T7 |
| `approve_refund_ticket(desk, store, ticket_id)` | desk, store, ticket ID | `{"ok": True, "refund_id", "amount"}` or error | T8/T11; resolves only after payment |
| `reject_refund_ticket(desk, ticket_id, reason)` | desk, ticket ID, reason | ok/error; saves reply and resolves | T11 |
| `Store(..., db_path=None)` | new optional DB path | persistent refunds and Phase 1 tickets | X3, R13, Phase 1 compatibility |
| `get_db_path()` in config | none | `DB_PATH` or `db/quickbasket.db` | Settings |
| CLI `staff ...` commands | argparse args | readable output / exit code | T11 |
| CLI `triage "message"` | message | JSON triage output | R19 |

## 5. Screens / API contract
- No new HTTP endpoints. Existing Feature 5 endpoints remain unchanged.
- Default `create_app` uses `TicketDesk` and `Store` with the configured `DB_PATH` so tickets/refunds persist across app restarts.
- Staff terminal commands:
  - `uv run python -m copilot.cli staff tickets` lists open tickets urgent-first then oldest-first.
  - `uv run python -m copilot.cli staff ticket T-0001` prints all ticket fields.
  - `uv run python -m copilot.cli staff reply T-0001 "Your rider is on the way"` saves reply and sets `waiting_on_customer`.
  - `uv run python -m copilot.cli staff status T-0001 resolved` changes status if T3 allows.
  - `uv run python -m copilot.cli staff approve T-0001` rechecks and pays an eligible refund ticket.
  - `uv run python -m copilot.cli staff reject T-0001 "reason"` saves reply and resolves.
  - `uv run python -m copilot.cli triage "message"` prints triage result.

## 6. Test plan
| Test area | Checks | Test file |
|---|---|---|
| Persistence T1/X3 | TicketDesk reopen, Store refunds/legacy tickets, sequences, duplicate after restart | tests/test_tickets.py |
| Ticket fields/validation T2 | All fields, summary bounds, masked/truncated chat summary, refund fields | tests/test_tickets.py |
| Status moves T3 | Allowed/denied transitions, closed final | tests/test_tickets.py |
| Handover T4/T5 | safety/legal/human order, phrase matching, capitals/spacing | tests/test_tickets.py |
| Dedupe T7 | Same order/reason reuse, note added, resolved allows new | tests/test_tickets.py |
| Privacy T10 | for_customer exact five fields and customer isolation | tests/test_tickets.py |
| Desk order T11 | open tickets urgent-first then oldest-first | tests/test_tickets.py |
| Refund approvals T8/T11 | approve pays and resolves; ineligible/duplicate/rejected no pay; reject resolves | tests/test_tickets.py |
| Triage R19-R23 | structured output, order fallback, safety/legal priority, summary 120, failure fallback | tests/test_triage.py |
| T12 logs | ticket_updated/refund_paid/CLI safe logs and no secrets/PII | tests/test_tickets.py |
| T13 privacy | no customer route to approve/status; staff actions only | tests/test_tickets.py |
| CLI T11 | staff list/view/reply/status/approve/reject and triage output | tests/test_tickets.py |
| API integration | default TicketDesk persists handover via DB_PATH; Feature 5 behavior unchanged | tests/test_tickets.py |

## 7. Risks
- SQLite connections used from FastAPI's threadpool need `check_same_thread=False` and serialized access under a lock.
- Sharing one DB path between `Store` and `TicketDesk` requires separate table names and no conflicting schema changes.
- Triage with a fake model must not consume scripts that belong to customer chat; triage failures must always fall back safely.
- Existing Feature 5 tests inject `FakeDesk`; default API desk replacement must preserve all injected-fake behavior.
- CLI tests must use temp `DB_PATH` and never read or write `.env`, secrets, or real production databases.
- Never allow PII, tokens, API keys or canary values into ticket chat summaries or logs.
