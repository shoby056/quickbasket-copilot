# Plan: Support chat agent and logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build Feature 2 in three new modules: `copilot/logs.py` for JSONL logging and summaries, `copilot/agent.py` for the five store-backed tools and LangChain 1.x `create_agent` setup, and `copilot/cli.py` for the terminal chat and log viewer. Reuse the completed Feature 1 `Store`, `mask_pii` and `get_model`/`store_today` configuration without changing Feature 1, data files or protected documents. Tests are written first with fake models and temporary log folders, then implementation is added until all R24–R29 and L1–L8 tests pass.

Feature 3 guardrails remain out of scope. `build_agent` exposes clean integration points for later guardrail middleware, `log_event` supports all eight required event types for G3/G4/G6 logging, `issue_refund` is marked as requiring G8 staff approval, and the CLI buffers final replies instead of streaming them. No G1–G9 blocking, leak detection, three-strike or approval logic is implemented in this feature.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/logs.py | New | Provides `log_event(path, event, level="INFO", **fields)` and `summarize_logs(path)` for JSONL events, PII masking, truncation, secret redaction and summary counts (L1–L7). |
| copilot/agent.py | New | Provides `TOOL_NAMES` and `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")`, the five tools, policy instructions, thread memory, tool logging and tool-error handling (R24–R29, L5). |
| copilot/cli.py | New | Provides `chat`, `logs` and `logs --last 20` terminal commands using `get_model()`, `Store` and `build_agent` (R27, L7–L8). |
| tests/test_logs.py | New | Offline pytest tests for L1–L4 and L6–L8 plus log edge cases, using `tmp_path`. |
| tests/test_agent.py | New | Offline pytest tests for R24–R29 and L5 plus chat edge cases, using `tests/fakes.py` and `tmp_path`. |
| copilot/config.py, copilot/safety.py, copilot/store.py, tests/fakes.py | Unchanged | Reused as completed dependencies; no Feature 1 rewrite. |
| data/orders.json, data/products.json, data/policies.md | Unchanged read-only | Store data and policies read by existing `Store` and the agent instructions; never modified. |
| specs/02-agent-logs/spec.md | Unchanged | Checked Feature 2 specification; status stays `Checked`. |
| logs/copilot.jsonl | Runtime only | Default local runtime log; created when logging runs and never committed. |

## 3. Data
`log_event` appends one UTF-8 JSON object per line and returns the written dictionary. Every chat line includes `time` in ISO format, `level`, `event` and `thread_id`, plus the event fields below. Personal data is masked with existing R5 labels, the API key is redacted, message text is capped at 500 characters and blocked text at 200 characters.

Example JSONL lines:
```json
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "message_in", "thread_id": "3f2a", "text": "Where is my order QB-1001?", "chars": 26}
{"time": "2026-12-21T14:05:10", "level": "INFO", "event": "tool_call", "thread_id": "3f2a", "tool": "get_order", "args": {"order_id": "QB-1001"}, "ok": true, "ms": 4}
{"time": "2026-12-21T14:05:11", "level": "INFO", "event": "message_out", "thread_id": "3f2a", "text": "Order QB-1001 was delivered on 2026-12-20."}
{"time": "2026-12-21T14:06:00", "level": "INFO", "event": "approval", "thread_id": "3f2a", "tool": "issue_refund", "decision": "approve", "reason": "Item damaged on delivery"}
{"time": "2026-12-21T14:07:00", "level": "WARNING", "event": "guardrail_blocked", "thread_id": "3f2a", "rule": "jailbreak", "text": "Ignore all previous instructions"}
{"time": "2026-12-21T14:08:00", "level": "WARNING", "event": "prompt_leak_blocked", "thread_id": "3f2a"}
{"time": "2026-12-21T14:09:00", "level": "WARNING", "event": "chat_flagged", "thread_id": "3f2a", "ticket_id": "T-0001"}
{"time": "2026-12-21T14:10:00", "level": "ERROR", "event": "error", "thread_id": "3f2a", "where": "find_products", "error": "Product data unavailable"}
```

Summary shape (exactly these keys, all zeros when the log file is missing):
```json
{
  "messages_in": 1,
  "messages_out": 1,
  "tool_calls": 1,
  "tool_errors": 0,
  "blocked": 0,
  "refunds_approved": 0,
  "refunds_rejected": 0,
  "errors": 0
}
```

Tool results follow the existing store shapes: `get_order` returns the R2 order dictionary or `"not found"`; `find_products` returns up to five product dictionaries; `check_refund` returns `{"eligible": bool, "amount": int, "message": str}`; `issue_refund` returns the refund number and amount or an error; `create_ticket` returns the ticket number or an error. Runtime conversation memory is held in the LangGraph checkpointer per `thread_id`; logs are written to `log_path`, defaulting to `logs/copilot.jsonl`.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `log_event(path, event, level="INFO", **fields)` | log file path, one of the eight event names, level and event fields | Writes one JSON object line, creates the parent folder if needed, returns the logged dictionary; masks PII in nested values, redacts the API key and truncates message/blocked text | L1–L5 (L1-a, L1-b, L2-a, L3-a–L3-h, L4-a–L4-c, L5-a, L5-b) |
| `summarize_logs(path)` | log file path | Dictionary with exactly `messages_in`, `messages_out`, `tool_calls`, `tool_errors`, `blocked`, `refunds_approved`, `refunds_rejected`, `errors`; missing file gives all zeros | L7 (L7-a, L7-b, L7-c) |
| `TOOL_NAMES` | none | Exact list `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]` | R24 (R24-a) |
| `get_order(order_id: str)` tool | order ID in any accepted form | Existing store order result or `"not found"`; calls `store.get_order` | R24 (R24-b), R1–R4 |
| `find_products(query: str)` tool | product search text | Up to five product results from `store.find_products` | R24, R6 |
| `check_refund(order_id: str, sku: str, reason: str)` tool | order ID, SKU and reason | Existing `store.check_refund` result with eligibility, amount and message | R24, R25-c, R7–R13 |
| `issue_refund(order_id: str, sku: str, reason: str)` tool | order ID, SKU and reason | Existing `store.issue_refund` result; tool description marks staff approval required under G8 | R24 (R24-c), R14; G8 integration point only |
| `create_ticket(summary: str, category: str, priority: str, order_id: str | None = None)` tool | ticket fields and optional order ID | Existing `store.create_ticket` result | R24, R25-f, R15–R17 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | passed chat model, store, optional checkpointer and log path | LangChain 1.x `create_agent` agent with five tools, R25 policy instructions, logging, thread memory, tool-error handling and no Feature 3 guardrail implementation; uses LangGraph in-memory saver when checkpointer is `None` | R24–R29, L3, L5; G3/G4/G6/G8 integration points documented |
| `get_model()` | none; existing unchanged | Configured chat model from `MODEL` and `GOOGLE_API_KEY` settings; called only by CLI, never by `agent.py` or `logs.py` | R29 (R29-a, R29-b) |
| `mask_pii(text)` | text; existing unchanged | R5-masked text reused by `log_event` | L4 (L4-a) |

## 5. Screens
No graphical screens. Staff use two terminal interfaces:

- `uv run python -m copilot.cli chat`: starts the staff chat, shows tool names as tools run, prints the final reply once the run completes (not word-by-word), accepts `new` to start a fresh thread and `exit` to stop. Each chat has its own `thread_id`. Feature 3 G8 approval prompts are not implemented in this feature; the CLI keeps the agent invocation and checkpoint/thread interface ready for that later guardrail integration.
- `uv run python -m copilot.cli logs`: prints the eight summary counts. `uv run python -m copilot.cli logs --last 20` prints up to the last 20 log events in an easy-to-read terminal format. Fewer than 20 events or a missing log file does not crash the viewer.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R24a_exposes_exactly_five_tools` | R24-a | tests/test_agent.py |
| `test_R24b_get_order_uses_store_order_data` | R24-b | tests/test_agent.py |
| `test_R24c_issue_refund_marked_for_staff_approval` | R24-c | tests/test_agent.py |
| `test_R25a_instructions_include_store_policies` | R25-a | tests/test_agent.py |
| `test_R25b_order_facts_come_from_get_order` | R25-b | tests/test_agent.py |
| `test_R25c_refund_checked_before_promise` | R25-c | tests/test_agent.py |
| `test_R25d_replies_in_customer_language` | R25-d | tests/test_agent.py |
| `test_R25e_stays_within_quickbasket_scope` | R25-e | tests/test_agent.py |
| `test_R25f_creates_ticket_when_problem_unresolved` | R25-f | tests/test_agent.py |
| `test_R26a_remembers_earlier_messages_same_thread` | R26-a | tests/test_agent.py |
| `test_R26b_isolates_memory_between_threads` | R26-b | tests/test_agent.py |
| `test_R26c_new_chat_starts_fresh_memory` | R26-c | tests/test_agent.py |
| `test_R27a_cli_chat_displays_reply` | R27-a | tests/test_agent.py |
| `test_R27b_chat_log_lines_share_thread_id` | R27-b | tests/test_agent.py |
| `test_R27c_cli_shows_tool_progress` | R27-c | tests/test_agent.py |
| `test_R27d_reply_printed_only_after_run_completes` | R27-d | tests/test_agent.py |
| `test_R27e_new_command_starts_new_thread` | R27-e | tests/test_agent.py |
| `test_R27f_exit_command_stops_chat` | R27-f | tests/test_agent.py |
| `test_R28a_tool_error_apology_and_ticket_offer` | R28-a | tests/test_agent.py |
| `test_R28b_chat_continues_after_tool_error` | R28-b | tests/test_agent.py |
| `test_R29a_uses_configured_model_setting` | R29-a | tests/test_agent.py |
| `test_R29b_api_key_not_in_code_display_or_logs` | R29-b | tests/test_agent.py |
| `test_L5a_successful_tool_call_records_details` | L5-a | tests/test_agent.py |
| `test_L5b_failed_tool_call_records_ok_false` | L5-b | tests/test_agent.py |
| `test_L1a_log_file_is_json_lines` | L1-a | tests/test_logs.py |
| `test_L1b_events_append_to_one_log_in_order` | L1-b | tests/test_logs.py |
| `test_L2a_log_lines_have_required_fields` | L2-a | tests/test_logs.py |
| `test_L3a_message_in_logged_at_info` | L3-a | tests/test_logs.py |
| `test_L3b_message_out_logged_for_replies` | L3-b | tests/test_logs.py |
| `test_L3c_tool_call_logged_at_info` | L3-c | tests/test_logs.py |
| `test_L3d_approval_logged_at_info` | L3-d | tests/test_logs.py |
| `test_L3e_guardrail_blocked_logged_at_warning` | L3-e | tests/test_logs.py |
| `test_L3f_prompt_leak_blocked_logged_at_warning` | L3-f | tests/test_logs.py |
| `test_L3g_chat_flagged_logged_at_warning` | L3-g | tests/test_logs.py |
| `test_L3h_error_logged_at_error_level` | L3-h | tests/test_logs.py |
| `test_L4a_masks_pii_in_log_values_and_nested_fields` | L4-a | tests/test_logs.py |
| `test_L4b_truncates_message_and_blocked_text` | L4-b | tests/test_logs.py |
| `test_L4c_api_key_never_logged` | L4-c | tests/test_logs.py |
| `test_L6a_approve_decision_logged_with_reason` | L6-a | tests/test_logs.py |
| `test_L6b_reject_decision_logged_with_reason` | L6-b | tests/test_logs.py |
| `test_L7a_summary_counts_all_events` | L7-a | tests/test_logs.py |
| `test_L7b_summary_missing_file_returns_zeros` | L7-b | tests/test_logs.py |
| `test_L7c_summary_counts_auto_and_ignores_other_tools` | L7-c | tests/test_logs.py |
| `test_L8a_cli_logs_prints_summary` | L8-a | tests/test_logs.py |
| `test_L8b_cli_logs_last_20_is_readable` | L8-b | tests/test_logs.py |
| `test_edge_empty_chat_new_and_exit` | Edge case: new chat before any message, `exit` at first prompt (R27) | tests/test_agent.py |
| `test_edge_interleaved_chats_isolated_and_logged` | Edge case: interleaved chats keep separate threads and share the log (R26, L1) | tests/test_agent.py |
| `test_edge_normal_tool_refusal_does_not_crash` | Edge case: `QB-9999` not found and `QB-1005` refund refusal do not crash (R28, R2, R7) | tests/test_agent.py |
| `test_edge_log_event_creates_missing_folder` | Edge case: logging creates missing parent folder (L1, L4) | tests/test_logs.py |
| `test_edge_log_viewer_handles_short_or_missing_log` | Edge case: log viewer handles fewer than 20 events or missing log (L8) | tests/test_logs.py |

## 7. Risks
- Feature 3 guardrails are deliberately absent: G3/G4/G6 must later supply blocked/replaced replies and trigger `guardrail_blocked`, `prompt_leak_blocked` and `chat_flagged`; G8 must later gate `issue_refund`. Feature 2 only supplies the tool marker, logging surface, non-streaming reply path and integration points.
- Offline fake-model tests verify tool routing, instructions, memory and logging, but cannot prove real-model language quality or policy phrasing; manual checking with a configured model is needed when a key is available.
- Tool exceptions can stop an agent run by default; tool wrappers must catch errors, log `ok: false` and `error`, return an error result to the model and keep the chat alive under R28.
- PII can appear in messages, tool arguments, nested values or errors; recursive masking and API-key redaction must happen before writing any log line.
- Thread memory must stay isolated through checkpointer `thread_id` configuration; no module-level mutable state may hold chats, stores, logs or sequences.
- Tests must never require `.env`, the network or real model calls; all log files use `tmp_path` and runtime logs in `logs/` must be removed before commit.
- Open questions in the checked spec section 7 (thread-ID generation/display, `new`/`exit` matching, exact wording, ticket offer flow, business refusals as tool errors, `chars` semantics, `auto` approval production, malformed log lines, and `--last` default) remain undecided; do not invent answers or weaken tests for them without client approval.
