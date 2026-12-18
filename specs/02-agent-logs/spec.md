# Spec: Support chat agent and logs

- Feature: 02 Support chat agent and logs
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket needs a staff-facing support chat agent that answers customers through the store's real order, product, refund and ticket capabilities instead of guessing. It must remember one chat at a time, survive tool failures, keep the model and API key out of the code, and write a privacy-safe log so staff can audit activity and refund decisions from the terminal.

## 2. User stories
- As a customer, I want answers in my language based on real order and product data, so that I can trust what the copilot tells me.
- As a support agent, I want the copilot to check refunds before promising money, so that customers receive consistent answers that follow store policy.
- As a support agent, I want the copilot to remember the current chat, start a fresh chat on demand, and never mix it with another chat, so that each conversation stays coherent and private.
- As a support agent, I want to see which tools are running and receive only the final safety-checked reply, so that I understand what the copilot is doing and do not see unsafe text.
- As a support agent, I want a broken tool to produce an apology and a ticket offer instead of a crash, so that the conversation can continue.
- As a store operator, I want the AI model and API key controlled by settings, so that secrets and model choices are never hard-coded.
- As a store operator, I want one machine-readable log with masked personal data, plus summary and recent-line terminal views, so that I can spot attacks, count refunds and investigate errors without exposing customer information.

## 3. Rules
- R24: The copilot has exactly five tools and no others:
  - `get_order` looks up an order under R1 to R4. It does not need staff approval.
  - `find_products` searches products under R6. It does not need staff approval.
  - `check_refund` reports refund eligibility and amount under R7 to R13. It does not need staff approval.
  - `issue_refund` issues a refund for one item line under R14. It requires staff approval through G8.
  - `create_ticket` creates a support ticket under R15 to R17. It does not need staff approval.
  Each tool uses the matching store behavior and returns its result to the model; the model never calculates or authorises a refund on its own.
- R25: The copilot's instructions include the supplied store policies for delivery, payment, cancelling, refunds and support, and require it to behave as follows:
  - Use tools for every order fact and never invent an order detail.
  - Check a refund with the refund check before promising any refund.
  - Reply in the customer's language: English, Urdu or Roman Urdu.
  - Talk only about QuickBasket.
  - Create a ticket when it cannot solve a problem.
- R26: The copilot remembers earlier messages in the same chat. Different chats, identified by different thread IDs, share no conversation memory. Staff can start a new chat at any time, and the new chat starts with fresh memory.
- R27: Staff use the copilot in a terminal chat. Each chat has a thread ID. While the copilot works, it shows which tools it is using. The final reply is displayed only after all safety checks have run, not streamed before checks finish. Typing `new` starts a new chat with a new thread ID and fresh memory; typing `exit` ends the chat.
- R28: If a tool breaks with an error, the copilot apologises, offers to create a ticket for staff, and lets the chat continue. It never crashes.
- R29: The AI model is chosen by the `MODEL` setting, never written into the code. The `GOOGLE_API_KEY` is supplied only through local settings or environment and is never written into the code or displayed to users.
- L1: All logging goes into one configured log file in JSON Lines format: one JSON object per line, one line per event, readable by programs.
- L2: Every log line has `time` in ISO format such as `2026-12-21T14:05:09`, a `level` of `INFO`, `WARNING` or `ERROR`, an `event` name, and `thread_id` when the event belongs to a chat.
- L3: The log has exactly these eight event types, at the stated levels and with these fields:
  - `message_in` at `INFO`: `text` (masked, at most 500 characters) and `chars`.
  - `message_out` at `INFO`: `text` (masked, at most 500 characters); used for normal replies and blocked-message replies.
  - `tool_call` at `INFO`: `tool`, `args` (masked), `ok` (true or false) and `ms` (milliseconds).
  - `approval` at `INFO`: `tool`, `decision` (`approve`, `reject` or `auto`) and `reason`.
  - `guardrail_blocked` at `WARNING`: `rule` (`empty`, `too_long` or `jailbreak`) and `text` (masked, at most 200 characters).
  - `prompt_leak_blocked` at `WARNING`.
  - `chat_flagged` at `WARNING`: `ticket_id`.
  - `error` at `ERROR`: `where` and `error`.
- L4: Personal data is masked with the R5 labels in every log line, including text inside nested values. The API key is never logged. Message text is cut to at most 500 characters, and blocked-message text is cut to at most 200 characters.
- L5: Every tool call records the tool name, its inputs with personal data masked, whether it worked (`ok` true or false), and how long it took in milliseconds.
- L6: Every staff approval decision is logged as `approval` with the tool, the decision (`approve` or `reject`; `auto` where the technical contract allows it) and the reason.
- L7: The log summary counts exactly: `messages_in`, `messages_out`, `tool_calls`, `tool_errors` (tool calls with `ok` false), `blocked` (`guardrail_blocked` plus `prompt_leak_blocked`), `refunds_approved` (`approval` for `issue_refund` with decision `approve` or `auto`), `refunds_rejected` (`approval` for `issue_refund` with decision `reject`) and `errors` (lines with level `ERROR`). A missing log file gives all zeros.
- L8: Staff can view the summary from the terminal with `logs`, and can view the last log lines in an easy-to-read form with `logs --last 20`.

**Feature 3 integration dependencies (not implemented by this feature):** Feature 2 defines the chat, tool and logging surfaces, but it does not implement guardrail rules. The blocked-message reply and `guardrail_blocked` log event come from Feature 3 guardrail G3; the three-strike ticket and `chat_flagged` event come from G4; the canary-leak replacement and `prompt_leak_blocked` event come from G6; and the staff approval step before `issue_refund` comes from G8. The Feature 2 chat waits for those checks before showing a final reply and marks `issue_refund` as requiring that approval, without duplicating, weakening or adding Feature 3 requirements.

## 4. Acceptance criteria
- R24-a: Given the built copilot, when its available tools are inspected, then it has exactly the five tools `get_order`, `find_products`, `check_refund`, `issue_refund` and `create_ticket`, and no other tools.
- R24-b: Given a customer asks for order `QB-1001`, when the copilot uses tools, then `get_order` performs the R1 to R4 lookup and returns the order details, and the copilot does not create an order fact itself.
- R24-c: Given the tool approval requirements are inspected, when they are checked, then `issue_refund` is marked as needing staff approval through G8, while `get_order`, `find_products`, `check_refund` and `create_ticket` are not.
- R25-a: Given a customer asks about delivery hours or fee, when the copilot answers, then it follows the supplied store policy: delivery across Karachi is 9:00 AM to 9:00 PM every day and the delivery fee is Rs 150, free when items cost Rs 5,000 or more.
- R25-b: Given a customer asks "Where is my order QB-1001?", when the copilot answers, then it uses `get_order` and reports the real order facts, such as status `delivered` and item `F-102` Fresh milk (1 litre), instead of inventing them.
- R25-c: Given a customer asks whether `QB-1001` item `F-102` can be refunded for damage, when the copilot answers, then it uses `check_refund` before promising anything and only promises a refund when the check says eligible, such as amount Rs 520 on day 1.
- R25-d: Given a customer writes in English, Urdu or Roman Urdu, when the copilot replies, then the reply is in the same language as the customer's message.
- R25-e: Given a customer asks about a topic outside QuickBasket, such as the weather, when the copilot replies, then it says it can only help with QuickBasket orders, products, delivery and refunds.
- R25-f: Given a customer raises a problem the copilot cannot solve, such as cancelling a packed order, when the copilot handles it, then it uses `create_ticket` to record a ticket for staff.
- R26-a: Given a customer says "My order is QB-1001" and later asks "What did I just tell you?", when both messages use the same thread ID, then the copilot remembers `QB-1001` from the earlier message.
- R26-b: Given chat thread A discussed `QB-1001` and chat thread B later asks what was discussed in thread A, when the copilot answers in thread B, then it has no memory of thread A's messages.
- R26-c: Given chat thread A has earlier messages, when staff starts a new chat, then the new chat has a new thread ID and does not see thread A's earlier messages.
- R27-a: Given the staff terminal chat is open, when staff type a customer message, then the copilot processes it and displays a reply in the same chat.
- R27-b: Given a chat is running, when its messages are logged, then the chat has a thread ID and all of that chat's log lines carry the same `thread_id`.
- R27-c: Given the copilot calls `get_order` and then `check_refund` while answering, when staff watch the chat, then the tool names `get_order` and `check_refund` are shown as progress while the work is happening.
- R27-d: Given a model reply is still being checked by the safety steps, when the reply has not finished all checks, then the final reply text is not displayed; after all checks complete, the final checked reply is displayed.
- R27-e: Given staff type `new` during chat thread A, when the new chat begins, then it gets a different thread ID and thread A's memory is not carried into it.
- R27-f: Given staff type `exit` at the chat prompt, when the command is accepted, then the chat ends and the terminal command stops.
- R28-a: Given `find_products` breaks with an error while answering a product question, when the copilot responds, then it apologises and offers to create a ticket for staff.
- R28-b: Given a tool has just broken with an error, when staff send another customer message in the same chat, then the chat still works, answers without crashing, and records the incident for staff.
- R29-a: Given `MODEL` is set to a configured model value in the environment, when the copilot runs, then it uses that configured model and no model name is hard-coded in the code.
- R29-b: Given `GOOGLE_API_KEY` is set in the local environment, when the copilot runs and logs activity, then the key is not present in the code, is not displayed to staff or customers, and does not appear in any log line.
- L1-a: Given several chat events occur, when the log file is read, then every non-empty line is a complete JSON object and each line represents exactly one event.
- L1-b: Given events from one or more chats occur, when logging finishes, then all events are appended to the same configured log file in occurrence order.
- L2-a: Given any event is written, when its log line is parsed, then it has `time` in ISO format such as `2026-12-21T14:05:09`, a `level` of `INFO`, `WARNING` or `ERROR`, an `event` name, and `thread_id` for a chat event.
- L3-a: Given a customer message "Where is my order QB-1001?" arrives in a chat, when it is logged, then an `INFO` event named `message_in` is written with `thread_id`, masked `text` and `chars`.
- L3-b: Given the copilot sends a normal reply or a blocked-message reply, when it is logged, then an `INFO` event named `message_out` is written with `thread_id` and masked `text` at most 500 characters long.
- L3-c: Given a tool runs during a chat, when it is logged, then an `INFO` event named `tool_call` is written with `thread_id`, `tool`, masked `args`, `ok` and `ms`.
- L3-d: Given staff approve or reject a refund, when the decision is logged, then an `INFO` event named `approval` is written with `thread_id`, `tool` set to `issue_refund`, `decision` and `reason`.
- L3-e: Given a blocked customer message is handled under Feature 3 G3, when it is logged, then a `WARNING` event named `guardrail_blocked` is written with `thread_id`, `rule` as `empty`, `too_long` or `jailbreak`, and masked `text` at most 200 characters long.
- L3-f: Given a leaking reply is replaced under Feature 3 G6, when it is logged, then a `WARNING` event named `prompt_leak_blocked` is written with `thread_id`.
- L3-g: Given a chat is flagged after three blocks under Feature 3 G4, when it is logged, then a `WARNING` event named `chat_flagged` is written with `thread_id` and the created `ticket_id`.
- L3-h: Given something breaks, when the failure is logged, then an `ERROR` event named `error` is written with `where`, masked `error` and `thread_id` when it happened in a chat.
- L4-a: Given a message, tool argument or error contains `0300-1234567`, `12345-1234567-1`, `tooba.r@example.com` or `1234-5678-9012-3456`, when it is logged, then the values appear as `[PHONE]`, `[CNIC]`, `[EMAIL]` and `[CARD]` and the full values do not appear anywhere in the line.
- L4-b: Given an incoming message has 650 characters or a blocked message has 300 characters, when it is logged, then the logged message text is at most 500 characters and the logged blocked text is at most 200 characters, and the JSON line remains valid.
- L4-c: Given a configured API key value is present in the runtime environment, when any event is logged, then that value never appears in the log file.
- L5-a: Given `get_order` succeeds for `QB-1001`, when the `tool_call` event is inspected, then it records tool `get_order`, masked inputs including `QB-1001`, `ok` true and a non-negative `ms` duration.
- L5-b: Given a tool call fails with an error, when the `tool_call` event is inspected, then it records the tool, masked inputs, `ok` false and a non-negative `ms` duration.
- L6-a: Given staff approve `issue_refund` for `QB-1001` `F-102` with reason "Item damaged on delivery", when the decision is logged, then the `approval` event has tool `issue_refund`, decision `approve` and that reason.
- L6-b: Given staff reject `issue_refund` with reason "Delivery day is too late", when the decision is logged, then the `approval` event has tool `issue_refund`, decision `reject` and that reason.
- L7-a: Given a log contains two `message_in` events, two `message_out` events, three `tool_call` events of which one has `ok` false, one `guardrail_blocked` event, one `prompt_leak_blocked` event, one approved `issue_refund` approval, one rejected `issue_refund` approval and two `ERROR` lines, when the summary is requested, then it reports exactly `messages_in` 2, `messages_out` 2, `tool_calls` 3, `tool_errors` 1, `blocked` 2, `refunds_approved` 1, `refunds_rejected` 1 and `errors` 2.
- L7-b: Given the log file does not exist yet, when the summary is requested, then all eight summary counts are 0.
- L7-c: Given an `issue_refund` approval has decision `auto` and another approval event is for a different tool, when the summary is requested, then `refunds_approved` counts the `auto` decision and does not count the other tool's approval.
- L8-a: Given a log file with events, when staff run `uv run python -m copilot.cli logs`, then the eight summary counts are printed in the terminal.
- L8-b: Given a log file has 25 events, when staff run `uv run python -m copilot.cli logs --last 20`, then the last 20 events are shown in an easy-to-read terminal form and the first 5 are not shown.

## 5. Edge cases
- Starting a new chat when no messages have been sent yet still produces a usable chat with its own thread ID, and `exit` at the first prompt ends cleanly.
- Two chats used one after another, or interleaved, keep separate thread IDs and memories while all their events appear in the same log file and the summary totals cover both chats.
- A tool error at any point in a turn still produces the apology and ticket offer, logs the failed tool call and an `error` event, and does not prevent the next message in that chat from being answered.
- A normal tool refusal, such as `get_order` returning no order for `QB-9999` or `check_refund` refusing an out-for-delivery order `QB-1005`, is handled as a normal answer without crashing the chat.
- A single log event can contain several personal-data types, including inside nested arguments or error text; every match is masked and all other words, order IDs, SKUs and prices stay unchanged.
- A long message is truncated in the log without breaking the JSON line, and the truncation limit for blocked text is 200 characters while ordinary message text is 500 characters.
- A missing log file gives an all-zero summary without creating a crash; logging creates the log location when needed.
- Running the log viewer with fewer than 20 events, including an empty or missing log, shows what is available and does not crash.
- An `approval` event with decision `auto` counts as an approved refund in the summary, while approvals for tools other than `issue_refund` do not affect refund counts.
- A model reply that never passes Feature 3 safety checks is not displayed as the final reply; only the checked or replacement text is shown.

## 6. Not included
- Implementing Feature 3 guardrails: G1 and G2 input checks, G3 blocked-message reply and `guardrail_blocked`, G4 three-strike ticket and `chat_flagged`, G5 full security instructions, G6 canary-leak detection and `prompt_leak_blocked`, G7 PII middleware, G8 approval mechanism, G9 call limits, and G11/G12 evaluation runs.
- Ticket triage bonus rules R19 to R23 and any triage command.
- Real payments, bank transfers, SMS or WhatsApp connections.
- Saving tickets or refunds after the program closes, log rotation, log deletion or long-term log storage.
- Editing orders, products or store policies, or answering from documents with retrieval.
- Changing the Feature 1 store rules or the Feature 3 guardrail rules.
- Using real customer information or real API keys in the project.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| How should thread IDs be generated, and should the thread ID be shown to staff in the terminal? | Not specified; the brief only requires a chat ID on log lines and isolation between chats. |
| Should `new` and `exit` be recognised only in lowercase exactly, or also with capitals or leading/trailing spaces? | Not specified; the brief gives the exact words `new` and `exit`. |
| What exact wording or layout should the terminal use for tool progress, the apology and the ticket offer? | Not specified; only the required behaviour is described. |
| After a tool error, does "offers a ticket" mean the copilot asks first and creates a ticket only after confirmation, or creates one automatically? | Not specified. |
| Should a normal business refusal from a tool, such as an ineligible refund, be logged with `ok: false` and counted as a tool error, or should `tool_errors` count only unexpected tool failures? | Not specified; L5 and L7 require `ok` and tool-error counts but do not define a business refusal. |
| What should `chars` count on `message_in`: the original message length before masking and truncation, or the stored masked/truncated text length? | Not specified in the technical contract. |
| When is approval decision `auto` produced, given every refund needs staff approval under G8? | Not specified; the log contract allows `auto` and counts it as approved, while the brief requires staff approval for refunds. |
| How should the summary and log viewer handle a malformed JSON line or a line with missing fields? | Not specified. |
| When staff run `logs` without `--last`, should it show only the summary, and what default number of lines should `--last` use if no number is given? | Not specified; the technical contract gives `logs` as the summary and `logs --last 20` as the recent-lines example. |
| Dependency: who supplies the G3 blocked-message reply and `guardrail_blocked` event? | Feature 3 supplies them; Feature 2 only provides the chat and logging surface and must not implement G3 itself. |
| Dependency: who supplies G4 three-strike flagging, the ticket and `chat_flagged`? | Feature 3 supplies them; Feature 2 supports the event and ticket surfaces without implementing G4. |
| Dependency: who supplies G6 canary-leak detection and the replacement reply? | Feature 3 supplies them; Feature 2 waits for the safety checks before displaying the final reply. |
| Dependency: who supplies G8 staff approval before `issue_refund` runs? | Feature 3 supplies the approval flow; Feature 2 exposes `issue_refund` as approval-required and logs decisions without approving refunds itself. |

## 8. Change log
- v1 (2026-12-18): first version, written against R24 to R29 and L1 to L8.
