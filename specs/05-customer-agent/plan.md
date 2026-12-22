# Plan: Customer agent and backend

- Spec: specs/05-customer-agent/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Add `copilot/customer_agent.py` for customer loading, login checking, the 8 session-scoped tools, the customer assistant instructions, middleware and `chat_once`. Add `copilot/api.py` with `create_app` and the FastAPI endpoints, in-memory session tokens, CORS, login lockout, chat rate limiting and safe error responses. Extend `copilot/logs.py` to accept the Phase 2 event names/levels without changing existing summary contract. Reuse Phase 1 `Store`, `safety`, `logs` and `HelpSearch` from Feature 4. Feature 6's full `TicketDesk` is not implemented here; the agent and API depend on the desk interface (`create`, `for_customer`) and `create_app` uses a minimal in-memory fallback desk when no desk is passed, so Feature 6 can supply the complete desk later without changing Feature 5 contracts.

Tools get customer identity only from `ToolRuntime.context` (`CustomerContext.customer_id`). Order ownership is checked in Python against the customer's `order_ids` before using Phase 1 store lookups. The agent uses LangChain `create_agent(..., context_schema=CustomerContext)` and thread IDs `"customer_id:chat_id"`. Tool results are parsed in `chat_once` to collect sources and ticket information from the current message only.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/customer_agent.py | New | `load_customers`, `check_login`, `CustomerContext`, `CUSTOMER_TOOL_NAMES`, 8 customer tools, A5 instructions, middleware, `build_customer_agent`, `chat_once`. |
| copilot/api.py | New | `create_app` with FastAPI endpoints, session tokens, CORS, lockout, rate limit, pre-agent handover and safe error handling. |
| copilot/logs.py | Changed | Accept Phase 2 event names and dynamic `login`/`rate_limited` levels while preserving Phase 1 behavior and summary keys. |
| tests/test_customer_agent.py | New | Offline tests for customers/login, tools, instructions, memory/privacy, refunds, guardrails and logging. |
| tests/test_api.py | New | Offline FastAPI TestClient tests for all endpoints, auth, CORS, lockout, rate limits, ticket handover and failures. |
| specs/05-customer-agent/spec.md, plan.md, tasks.md | New | Feature 5 specification, plan and task list. |
| copilot/store.py, copilot/agent.py, copilot/knowledge.py, copilot/config.py, tests/fakes.py | Unchanged | Reused Phase 1 and Feature 4 contracts. |
| data/*, CLIENT-BRIEF*.md, TECH-REQUIREMENTS*.md, AGENTS.md | Unchanged | Read-only supplied data and contracts. |

## 3. Data
Customer records loaded into `{customer_id: customer dict}`:
```json
{"C-101": {"customer_id": "C-101", "name": "Ayesha Siddiqui", "phone": "0300-1234567", "area": "Gulshan-e-Iqbal", "order_ids": ["QB-1001"]}}
```

Agent context:
```python
@dataclass
class CustomerContext:
    customer_id: str
```

In-memory API session store:
```python
token_to_customer: dict[str, str]        # secrets.token_urlsafe(32) -> customer_id
wrong_logins: dict[str, list[float]]     # customer_id -> recent wrong attempt timestamps
locked_until: dict[str, float]           # customer_id -> expiry timestamp
chat_messages: dict[str, list[float]]    # customer_id -> recent chat message timestamps
```

Tool result shapes:
- `search_help`: `HelpSearch.search()` dict.
- `get_my_orders`: list of `{"order_id", "placed_on", "status", "total"}`.
- `get_order`: Phase 1 order dict, or `"No order found with ID <order_id>."`.
- `find_products`: Phase 1 product list.
- `check_refund`: Phase 1 refund-check dict, unknown-order result for other customers' orders.
- `request_refund`: `{"result": "paid", "refund_id", "amount"}`, `{"result": "ticket", "ticket_id", "status", "amount"}` or `{"result": "refused", "message"}`.
- `create_ticket`: desk result dict; accepts only `not_found`, `asked_for_human`, `safety`, `legal`.
- `check_my_tickets`: `desk.for_customer(customer_id)` list.

## 4. Functions
| Function/class | Input | Output | Rules |
|---|---|---|---|
| `load_customers(path="data/customers.json")` | JSON path | `{customer_id: customer dict}` | A1-A3 |
| `check_login(customers, customer_id, last4)` | customers map, ID, digits | True only when ID exists and digits match last 4 phone digits | A1 |
| `CustomerContext` | `customer_id` | dataclass context passed to agent tools | A3, G14 |
| `CUSTOMER_TOOL_NAMES` | none | exact list of 8 A4 names | A4 |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` | model, dependencies, customers, optional checkpointer/log path | `create_agent` with tools, A5 instructions, middleware and `context_schema=CustomerContext` | A3-A7, A11, A12, G1-G7/G9/G13/G14/G17 |
| `chat_once(agent, customer_id, chat_id, message)` | agent, session customer ID, chat ID, message | `{"reply", "sources", "ticket"}` from the current message | A5, A6, A9 |
| `_build_tools(...)` | dependencies and log path | 8 `@tool` functions reading `runtime.context.customer_id` | A4, A7, T8 |
| `_run_tool(...)` | tool metadata, operation, runtime, log path | JSON/string result, masked error and `tool_call`/`error` logs with customer_id | A11, A12 |
| Middleware stack | store, desk, log path | Input guard G1-G4, PII G7, canary G5-G6, model limit G9, request_refund limit G17, tool-error apology A11, message in/out logs A12 | A11, A12, guardrails |
| `create_app(...)` in `copilot/api.py` | optional model, store, desk, search, customers, log_path, frontend_origin, max_messages | FastAPI app with all A8-A12 endpoints | A1-A12 |
| API auth/session helpers | Authorization header, sessions map | 401 for missing/bad token, customer ID from session only | A2, A3, A10 |
| API lockout/rate-limit helpers | customer ID, clock timestamps, limits | 5 wrong logins/10 min lock for 10 min; max chat messages/10 min returns 429 | A1, A10 |
| `_detect_handover(message)` | customer message | `safety`, `legal`, `asked_for_human` or None | A9, T4/T5 |

## 5. Screens / API contract
- `GET /api/health` -> `{"status": "ok"}`.
- `POST /api/login` body `{"customer_id": "C-101", "last4": "4567"}` -> 200 `{"token", "customer_id", "name"}`, wrong 401 `{"detail": "Wrong customer ID or digits."}`, locked 429.
- `POST /api/logout` with Bearer token -> `{"ok": true}` and token invalidation.
- `POST /api/chat` with Bearer token body `{"chat_id": "chat-1", "message": "..."}` -> 200 `{"chat_id", "reply", "sources", "ticket"}`, no/bad token 401, over limit 429.
- `GET /api/tickets` with Bearer token -> `{"tickets": [...]}` from `desk.for_customer`.

Ticket reply suffix when a ticket exists:
```
Ticket T-0001 is open. Our team replies within 24 hours.
```

## 6. Test plan
| Test name area | Checks | Test file |
|---|---|---|
| `load_customers`, `check_login` valid/invalid cases | A1 | tests/test_customer_agent.py |
| agent tool names exactly 8 | A4-a | tests/test_customer_agent.py |
| A5 instructions content and source citation | A5 | tests/test_customer_agent.py |
| tool behavior (orders, products, refunds, tickets) | A4-b, A7, T8 | tests/test_customer_agent.py |
| memory isolation same/different chat and customer | A6 | tests/test_customer_agent.py |
| ownership privacy for get_order/check_refund | A7 | tests/test_customer_agent.py |
| customer ID from context, not message/input | A3 | tests/test_customer_agent.py |
| help search source and broken search/tool error | A5, A11 | tests/test_customer_agent.py |
| guardrails (canary/PII/jailbreak/model/refund limits) | G1-G7/G9/G13/G17 | tests/test_customer_agent.py |
| customer logs include customer_id and no secrets/tokens | A12 | tests/test_customer_agent.py |
| health/login/wrong login/lockout/token/logout | A1, A2, A8, A10 | tests/test_api.py |
| chat reply sources ticket and handover suffix | A8, A9 | tests/test_api.py |
| tickets endpoint isolation | A3, A8 | tests/test_api.py |
| missing/bad token 401, CORS allow/deny | A10 | tests/test_api.py |
| chat rate limit 429 and rate_limited log | A10, A12 | tests/test_api.py |
| agent exception/tool failure safe response | A11 | tests/test_api.py |

## 7. Risks
- ToolRuntime context injection depends on installed LangChain 1.x; verify with a tiny offline agent test before relying on it.
- Checkpointer history isolation must use `"customer_id:chat_id"`; tests cover same chat ID across customers.
- Ticket desk is a Feature 6 dependency; Feature 5 uses an injected desk/fake and a minimal fallback so tests are offline and Feature 6 can replace it cleanly.
- Tool results from earlier messages must not leak into current `sources`/`ticket`; parse only ToolMessages after the latest HumanMessage.
- Logs must never write tokens or full PII; rely on `log_event` sanitization and add `customer_id` to every customer line.
- Rate/lockout state must be per app instance (no global data) and reset cleanly in tests.
