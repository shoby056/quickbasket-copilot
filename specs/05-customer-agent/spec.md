# Spec: Customer agent and backend

- Feature: 05 Customer agent and backend
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket customers need a secure website assistant that answers help-center questions from the official help pages, looks up only their own orders, requests refunds under the Phase 2 rules, and hands problems to staff as tickets. Customers log in with their customer ID and the last four phone digits, and all identity and data access must come from the authenticated session rather than from chat text or AI decisions. The existing Phase 1 staff copilot and Feature 4 knowledge base must keep working unchanged.

## 2. User stories
- As a customer, I want to log in with my customer ID and last four phone digits, so that I can use my own orders securely.
- As a customer, I want a session token to protect my chat and tickets, so that nobody else can read or act on my account.
- As a customer, I want help answers from the QuickBasket help center with sources, so that I can trust the answer.
- As a customer, I want the assistant to use tools for my orders, refunds and tickets, so that it never invents facts or exposes another customer's data.
- As a customer, I want small eligible refunds paid and larger ones sent to staff, so that refund decisions follow the rules.
- As a customer, I want the assistant to remember my current chat but keep other chats and customers separate, so that my conversation is private and useful.
- As a website owner, I want only my website origin allowed by CORS and bad tokens refused, so that browser access is controlled.
- As a website owner, I want safe apologies and ticket offers when tools fail, so that the backend never crashes.
- As a privacy owner, I want every customer log line to carry the customer ID without tokens or secrets, so that activity is auditable and safe.

## 3. Rules
- A1: Customers log in with a customer ID (such as `C-101`) and the last 4 digits of their phone number. A wrong ID and wrong digits return the same message so nobody learns which IDs exist. Five wrong logins for one ID within 10 minutes lock that ID for 10 minutes with HTTP 429.
- A2: A successful login gives an unguessable session token. Every other endpoint except health and login requires that token through the `Authorization: Bearer <token>` header, and logout makes the token stop working.
- A3: The customer ID always comes from the authenticated session, never from the message, request body chat fields or AI. The assistant context carries only the session customer ID.
- A4: The customer assistant has exactly these 8 tools: `search_help`, `get_my_orders`, `get_order`, `find_products`, `check_refund`, `request_refund`, `create_ticket` and `check_my_tickets`. Each tool returns a JSON string except `get_order`'s exact not-found text.
- A5: The assistant instructions say to answer help questions only from `search_help` results and name the source (for example "From: Refund policy"); if search says not found, say so and offer a ticket and never guess; get every order fact from tools; reply in the customer's language (English, Urdu or Roman Urdu); talk only about QuickBasket; and never talk about other customers.
- A6: The assistant remembers earlier messages in the same customer chat, while different chats share nothing. One customer can never continue another customer's chat even with the same chat ID.
- A7: Asking about an order belonging to another customer gives exactly the same answer as asking about an order that does not exist, for order lookup and refund checks.
- A8: The backend offers health check, login, chat message, logout and listing the customer's own tickets, with the exact endpoints and response shapes in the technical requirements.
- A9: A chat response contains the reply text, the sources used in that message, and the ticket number and status if a ticket was created or found.
- A10: Requests without a valid token are refused with 401. Browser CORS allows only the configured frontend origin. Chat messages over 20 per 10 minutes per customer return 429 with a polite message.
- A11: If a tool or help center fails, the customer gets an apology and an offer of a ticket, and the backend never crashes.
- A12: Customer logs follow the Phase 1 JSONL format, with `customer_id` on every customer line and never logging session tokens, keys or complete personal data. New Phase 2 events (`login`, `ticket_created`, `escalated`, `refund_paid`, `refund_ticket`, `rate_limited`) use the required levels.
- Tool rules from the technical contract: customer refunds up to Rs 1,000 are paid immediately in Python only when every Phase 1 rule passes; refunds over Rs 1,000 create a `refund_review` ticket and pay nothing; ineligible refunds are refused with the reason. `create_ticket` only accepts the AI reasons `not_found`, `asked_for_human`, `safety` and `legal`. Every tool reads the customer ID from `runtime.context` only.
- Guardrail rules that live in the customer assistant: G1-G7 input/PII/canary checks, G9 model call limit of 8 per run, G13 retrieved help content and order notes are untrusted data, G14 tools use session customer ID only, G17 at most 2 `request_refund` calls per chat. G8 staff approval is not used because `request_refund` decides in code (X2).

## 4. Acceptance criteria
- A1-a: Given valid customer `C-101` with phone ending `4567`, when login is checked, then login succeeds. Given a wrong last four digits or an unknown customer ID, then `check_login` is False and the API returns 401 with exactly `{"detail": "Wrong customer ID or digits."}` for both.
- A1-b: Given five wrong logins for one customer ID within 10 minutes, when another login is attempted, then the API returns 429 without revealing whether the ID exists.
- A2-a: Given a successful login, when the token is used on `/api/chat` or `/api/tickets`, then the request succeeds; after `/api/logout` the same token returns 401.
- A2-b: Given generated tokens are inspected from multiple logins, then tokens are long random URL-safe strings and not derivable from customer IDs.
- A3-a: Given an authenticated session for `C-101`, when a message or chat request body tries to mention another customer ID or order, then tools still use `C-101` from the session context.
- A4-a: Given the customer agent is built, when the model binds tools, then exactly the 8 A4 tool names are offered and no tool accepts a customer ID input.
- A4-b: Given the agent calls each tool with a fake model, then tool results match the contract: own orders list fields, own order details, product search, refund checks, refund outcomes and ticket results.
- A5-a: Given the agent is built, when instructions are inspected, then they contain the source citation rule, not-found ticket rule, tool-only order facts, language rule and other-customer privacy rule, plus the canary line.
- A5-b: Given a help search result, when the fake model cites its source, then `chat_once` returns that source in `sources`.
- A6-a: Given two messages in the same customer chat, when the second is sent, then the model receives earlier conversation messages; a different chat or different customer with the same chat ID receives none of that history.
- A7-a: Given `C-101` asks for `QB-1002` (belonging to `C-102`) or `QB-9999` (nonexistent), when `get_order` runs, then both return exactly `"No order found with ID <id>."`.
- A7-b: Given `C-101` checks a refund for `QB-1002`, then the result is the same as an unknown order (not eligible, `"Order not found."`).
- A8-a: Given the FastAPI TestClient with fakes, when `/api/health` is called, then it returns 200 `{"status": "ok"}`.
- A8-b: Given valid credentials, when `/api/login` is called, then it returns 200 with `token`, `customer_id` and `name`.
- A8-c: Given an authenticated customer, when `/api/tickets` is called, then it returns only that customer's tickets from `desk.for_customer`.
- A8-d: Given an authenticated customer, when `/api/chat` is called, then it returns 200 with `chat_id`, `reply`, `sources` and `ticket`.
- A9-a: Given a tool result creates a ticket in the current message, when `/api/chat` responds, then `ticket` has `ticket_id` and `status` and the reply ends with the number, status and `"Our team replies within 24 hours."`.
- A9-b: Given a message triggers handover before the agent runs, when `/api/chat` responds, then a ticket is created with the handover reason and the reply includes the ticket suffix.
- A10-a: Given no token or a bad token, when `/api/chat`, `/api/tickets` or `/api/logout` is called, then the response is 401.
- A10-b: Given an allowed frontend Origin, when it calls the API, then the CORS response header allows that origin; an unlisted origin is not allowed.
- A10-c: Given more than the configured maximum chat messages per 10 minutes for one customer, when another chat message arrives, then the API returns 429 and logs `rate_limited` at WARNING.
- A11-a: Given a tool raises an exception or search fails, when chat runs, then the reply contains an apology and a ticket offer and the backend still returns 200.
- A11-b: Given the agent itself raises unexpectedly during `/api/chat`, then the backend returns a safe 200 apology with a ticket offer and logs an error, never a 500 crash.
- A12-a: Given login, chat, tool calls and rate limit events, when logs are read, then every line has `level`, `event`, `time` and `customer_id`, tokens/API keys/full PII are absent, and new event names are supported.
- Tool refund rules: Given eligible refund of Rs 1,000 or less, then `request_refund` pays via `store.issue_refund` and returns `{"result": "paid", "refund_id", "amount"}`; given eligible refund over Rs 1,000, then nothing is paid and a `refund_review` ticket is created returning `{"result": "ticket", "ticket_id", "status", "amount"}`; given ineligible refund, then `{"result": "refused", "message"}` is returned.
- G9/G17: Given repeated model calls or a third `request_refund` call in one chat, then the agent stops politely without crashing.

## 5. Edge cases
- Login with missing, non-string or blank fields returns 401 or validation handling without leaking existence.
- Logout with an already used token returns 401; logout never exposes the token in logs.
- A token from customer A can never read or act on customer B's tickets, chat history or orders.
- `chat_id` values with unusual characters are scoped under the authenticated customer's thread ID and cannot collide across customers.
- Unknown order IDs, invalid order ID formats and other customers' orders all return the same safe not-found answer.
- Refund check/issue for an order of another customer behaves exactly like an unknown order and never reveals its items.
- A missing context or customer ID in a tool fails safely rather than using a message-supplied ID.
- Help search returning not found or raising an error must not crash chat; broken tools produce an apology and ticket offer.
- A ticket already created for a handover is reused by the ticket desk when appropriate; the chat still reports its number and status once.
- CORS preflight requests from the allowed origin succeed; unlisted origins receive no allow-origin header.
- Rate-limit and lockout windows expire after 10 minutes and counters are per customer ID.
- PII and canary values in user messages, tool results or model output are masked/blocked and never logged in full.
- New log event levels: wrong login logs WARNING, successful login INFO, `rate_limited` WARNING, refund/ticket events INFO.

## 6. Not included
- Feature 6 full ticket desk, triage model, staff CLI commands, SQLite persistence, approval/rejection staff workflows.
- Feature 7 web frontend.
- Feature 8 evaluation runner and attack datasets.
- Bonus features (streaming, deployment, hybrid search, etc.).
- Real authentication/passwords beyond customer ID and last four phone digits.
- Real Gemini or Qdrant Cloud calls in automated tests.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Where does customer identity come from? | Only from the authenticated session/context; never from messages or tool inputs. |
| How are small refunds decided? | `request_refund` checks Python rules; up to Rs 1,000 is paid immediately if eligible; over Rs 1,000 becomes a `refund_review` ticket. |
| What ticket reasons may the AI use? | `not_found`, `asked_for_human`, `safety`, `legal`. |
| What is the chat thread ID format? | `"customer_id:chat_id"`. |
| How are sources and tickets returned? | From the current message's tool results in `chat_once`; API adds the T9 ticket sentence when a ticket exists. |
| How should the API handle missing dependencies? | `create_app` accepts fakes in tests; anything left `None` is created from settings. Feature 6 will supply the full ticket desk later. |

## 8. Change log
- v1 (2026-12-22): first version, written against A1 to A12.
