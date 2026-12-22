# Plan: Customer web chat

- Spec: specs/07-web-chat/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build the customer page as a small plain HTML, CSS and JavaScript application in `web/`. The page uses the existing FastAPI backend for every operation: login, chat, ticket listing and logout. The FastAPI app serves the page and its assets from `/` after the existing API routes, so all current endpoints, authentication, CORS, rate limits, guardrails and logging stay unchanged.

The browser keeps only the session token returned by `/api/login` in `sessionStorage`. Chat requests send only the token, `chat_id` and `message`; the backend gets the customer ID from the session. All customer and backend text is rendered with `textContent`/DOM text nodes rather than HTML. The layout is a single responsive column with a mobile viewport and Urdu-friendly bidirectional text rendering.

The frontend has two main screens: login and chat. The chat screen contains the conversation, a message composer, a source area under each assistant answer, ticket details, a toggleable "My tickets" view and the New chat, Talk to a person and Log out actions. Loading, empty and error states are handled in JavaScript.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `web/index.html` | New | Login screen, chat screen, ticket view and action controls with accessible labels. |
| `web/styles.css` | New | Responsive desktop/phone layout, message bubbles, typing state, sources, tickets and RTL-friendly text. |
| `web/app.js` | New | Session storage, API calls, login, chat, source/ticket rendering, My tickets, New chat, handover and logout. |
| `copilot/api.py` | Changed | Serves the `web/` page and assets from the FastAPI app without changing API routes. |
| `tests/test_web_chat.py` | New | Offline W1-W8 tests for page/assets, security, login/chat/ticket API integration and static frontend behaviour. |
| `specs/07-web-chat/spec.md`, `plan.md`, `tasks.md` | New | Feature 7 specification, plan and task list. |
| `data/*`, `CLIENT-BRIEF*.md`, `TECH-REQUIREMENTS*.md`, `AGENTS.md` | Unchanged | Supplied read-only contracts and data. |

## 3. Data
The frontend stores only:
- `qb_session_token` in `sessionStorage` after a successful login.
- `qb_customer_name` in `sessionStorage` for the welcome label.
- In-memory state for the current chat ID, current customer display name, pending request flag and the list of rendered messages.

The frontend never stores a customer ID as authoritative identity and never sends one with chat or ticket requests. The backend returns the safe login fields `{token, customer_id, name}`, chat fields `{chat_id, reply, sources, ticket}` and tickets `{tickets: [...]}` as defined by Feature 5.

## 4. Functions
| Function/area | Input | Output / behaviour | Rules |
|---|---|---|---|
| `login` | customer ID, last 4 digits | Calls `POST /api/login`; saves token/name; opens chat or shows the backend error | W1 |
| `sendMessage` | message text | Adds the customer bubble, disables Send, shows typing, calls `POST /api/chat`, renders reply/sources/ticket, restores controls | W2-W4 |
| `renderAssistantMessage` | reply, sources, ticket | Creates text-only assistant bubble, source list and ticket status | W3-W4 |
| `loadTickets` | none | Calls `GET /api/tickets` with the bearer token and renders loading/empty/error/list states | W5 |
| `talkToPerson` | none | Sends a normal handover message through the chat endpoint | W6 |
| `newChat` | none | Generates a new chat ID and clears the conversation while keeping the session | W7 |
| `logout` | none | Calls `POST /api/logout`, clears browser storage and shows login | W7 |
| `handleSessionExpired` | none | Clears local state and returns to login with a safe message | W1, W5, W7 |
| FastAPI static mount | `web/` folder | Serves `/` and frontend assets after `/api/*` routes | Serving, W8 |
| Tests | temporary app fakes and static files | Verify W1-W8 offline and preserve existing behaviour | All |

## 5. Screens / API contract
- `GET /` and the frontend assets are served by the FastAPI app from `web/`.
- Existing endpoints used by the page: `POST /api/login`, `POST /api/chat`, `GET /api/tickets`, `POST /api/logout`.
- The login form has customer-ID and last-four fields, an error area and a submit button.
- The chat screen has a scrollable conversation, input, Send button, typing note, source lists under assistant answers, ticket details, My tickets panel, Talk to a person, New chat and Log out.
- The page contains no absolute API URLs, API keys, model names, embedding settings, Qdrant settings or `.env` values.

## 6. Test plan
| Test area | Checks | Test file |
|---|---|---|
| Serving | `GET /` returns HTML; CSS/JS assets are served; `/api/health` still works | tests/test_web_chat.py |
| W1 | Login fields, submit action, error area, successful login, wrong-login message | tests/test_web_chat.py |
| W2 | Conversation/input/Send/typing markers; disabled pending state and safe error handling in script | tests/test_web_chat.py |
| W3-W4 | Source and ticket rendering in the script; chat API returns sources/ticket | tests/test_web_chat.py |
| W5 | My tickets control and authenticated ticket fetch/rendering, session expiry | tests/test_web_chat.py |
| W6 | Talk-to-person control and backend handling of the handover message | tests/test_web_chat.py |
| W7 | New chat resets chat state; logout invalidates token and clears storage | tests/test_web_chat.py |
| W8 | No secrets/external endpoints; mobile viewport and responsive CSS; text-only rendering | tests/test_web_chat.py |
| Regression | Existing API, auth, CORS, rate limits and all Phase 1/4/5/6 tests | full `uv run pytest -q` |

## 7. Risks
- Serving static files at `/` must be added after API routes so `/api/*` is not shadowed.
- Frontend tests must not require a browser, Node, Gemini or Qdrant; they inspect the served page/assets and use FastAPI TestClient with existing fake models and in-memory data.
- Rendering backend text with `textContent` is required to avoid XSS from messages, sources, ticket summaries or staff replies.
- A stale token must not leave the page stuck; every authenticated failure should return the customer to login.
- No API key, token, customer ID or private backend detail may be embedded in source or logged by the frontend.
- The layout must remain usable with long English, Urdu and Roman Urdu text without horizontal overflow.
