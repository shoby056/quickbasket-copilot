# Spec: Customer web chat

- Feature: 07 Customer web chat
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket customers need a simple, safe web page for the Phase 2 customer assistant. They log in with their customer ID and the last four digits of their phone, chat with the assistant, see the help-center sources used for each answer, see any ticket number and status, and can list their own tickets. The page must work on phones, must talk only to the QuickBasket backend, and must never contain API keys or other secrets.

## 2. User stories
- As a customer, I want to log in with my customer ID and last four phone digits, so that I can use the assistant without a password.
- As a customer, I want a clear message when my login fails, so that I know to check my details without learning whether a customer ID exists.
- As a customer, I want to read the conversation, type a message and press Send, so that I can ask for help.
- As a customer, I want the Send button disabled and a typing note while the assistant works, so that I do not send duplicate requests.
- As a customer, I want the sources shown under each answer, so that I can see which help-center page the answer came from.
- As a customer, I want a ticket number and status shown when staff follow-up is created, so that I know my problem was handed over.
- As a customer, I want a "My tickets" view with status and staff reply, so that I can check progress without staff help.
- As a customer, I want a "Talk to a person" button, so that I can ask for staff help immediately.
- As a customer, I want "New chat" and "Log out" buttons, so that I can start over or end my session.
- As a mobile customer, I want the page to fit my phone screen, so that I can chat comfortably.
- As a security reviewer, I want the page to contain no secrets, to send no customer ID in chat requests, and to use only the authenticated backend session.

## 3. Rules
- **W1:** The login screen asks for the customer ID and the last four phone digits and has a submit action. A failed login shows a clear message. The message must use the backend's safe error text and must not reveal whether the customer ID exists.
- **W2:** The chat screen shows the conversation, a message box and a Send button. While an assistant reply is pending, the Send button is disabled and a visible "typing…" note appears. Empty messages are not sent. Network and backend errors are shown safely and the controls return to a usable state.
- **W3:** Sources returned by the backend are shown under the corresponding assistant answer. No sources are invented in the frontend.
- **W4:** When the backend returns a ticket with an assistant answer, the chat shows the ticket number and status.
- **W5:** A "My tickets" view calls the authenticated tickets endpoint and lists the logged-in customer's tickets with number, summary, status and staff reply. It shows loading and empty states and never asks for a customer ID.
- **W6:** A "Talk to a person" button hands the chat to staff. It sends a handover message through the normal chat endpoint so the backend decides the `asked_for_human` reason and creates or finds the ticket. The frontend never chooses the reason, priority or customer identity.
- **W7:** A "New chat" button starts a fresh conversation with a new chat ID and an empty conversation. A "Log out" button calls the backend logout endpoint, removes the stored session token and returns to the login screen.
- **W8:** The page contains no API keys, backend secrets, Qdrant settings or model configuration. It uses only same-origin backend endpoints. It has a mobile viewport and responsive layout for phone-sized screens. It renders English, Urdu and Roman Urdu text safely, including right-to-left Urdu, without treating customer or backend text as HTML.

## 4. Acceptance criteria
- **W1-a:** Opening the web app shows customer ID and last-four login fields, a submit button and an error area.
- **W1-b:** A successful login stores the returned session token only in browser session storage and opens the chat screen.
- **W1-c:** A wrong login displays "Wrong customer ID or digits." and stays on the login screen.
- **W2-a:** The chat screen contains the message list, text input and Send button.
- **W2-b:** While a reply is pending, Send is disabled and the typing note is visible.
- **W2-c:** A successful chat request adds the customer message and assistant reply to the conversation.
- **W2-d:** A network or server failure shows a readable error and re-enables the controls.
- **W3-a:** Assistant messages render each backend source under that answer.
- **W4-a:** An answer with a ticket renders the ticket number and status.
- **W5-a:** "My tickets" fetches the authenticated ticket list and renders status and staff reply.
- **W5-b:** A missing token or expired session returns the customer to the login screen with a safe message.
- **W6-a:** "Talk to a person" sends a message that the backend recognises as `asked_for_human`, and the resulting ticket number and status are shown.
- **W7-a:** "New chat" changes the chat ID, clears the conversation and does not delete the session.
- **W7-b:** "Log out" invalidates the token through the backend, clears browser session storage and shows the login screen.
- **W8-a:** The page references no API keys, secrets or external backend addresses.
- **W8-b:** The HTML includes a mobile viewport and the stylesheet contains a phone-sized responsive layout.
- **W8-c:** Customer text and backend text are inserted with text content, not HTML.
- **Serving:** The FastAPI app serves the web page and its assets while keeping all `/api/*` endpoints and existing CORS, authentication and rate-limit behaviour unchanged.

## 5. Edge cases
- Empty or whitespace-only chat messages are ignored.
- Repeated Send clicks while a reply is pending do not send duplicate requests.
- A message containing HTML, scripts, quotes or Urdu text is displayed as plain text.
- A stale or invalid token on page load or during a request returns the customer to login and never exposes backend details.
- The tickets view handles an empty list, a loading state and a failed request.
- Source and ticket fields are optional; an answer without sources or a ticket still renders correctly.
- Very long messages, summaries and staff replies wrap without breaking the layout.
- The logout request may fail; the browser still clears the local session and returns to login.
- The page works when served by FastAPI at `/` and when only the API endpoints are used directly.

## 6. Not included
- Feature 8 evaluation runner, attack evaluation cases and results.
- Streaming assistant replies, staff web pages, deployment, hybrid search, reply-time targets and tracing bonuses.
- Real authentication, passwords, sign-up or password reset.
- File uploads, help-page editing or new customer data.
- A JavaScript framework, build step or new paid service.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| What should the frontend be built with? | A plain HTML, CSS and JavaScript page in `web/`; no new framework or dependency is required. |
| How are login and chat authorised? | The backend session token is used in the `Authorization` header and customer identity comes only from the session. |
| How does "Talk to a person" work? | The button sends a normal chat message; the backend's handover detection creates the ticket with reason `asked_for_human`. |
| Does the page need its own API server? | No. The existing FastAPI app serves the page and its assets and keeps the existing `/api/*` endpoints. |
| Where is the session token stored? | In browser session storage, never in source code, URLs or logs. |
| Is this the Feature 8 evaluation work? | No. Feature 7 is the customer-facing web chat only. |

## 8. Change log
- v1 (2026-12-22): first version, written against W1 to W8 and the Phase 2 backend contract.
