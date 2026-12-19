# Plan: Guardrails and evals

- Spec: specs/03-guardrails/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Add Feature 3 in layers around the completed Feature 2 agent without rewriting the store, tools, logs or chat behaviour. `copilot/safety.py` gains `check_input` and the shared blocked reply. `copilot/agent.py` gains a LangChain 1.x middleware stack: input checks and three-strike tickets (G1–G4), the G5 security instructions, a reply canary check (G6), LangChain PII middleware with R5 patterns on input, output and tool results (G7), human-in-the-loop approval for `issue_refund` with approval logging (G8), and per-run/per-thread limits (G9). `copilot/cli.py` detects approval interrupts, shows the refund details and resumes the agent with the staff approve/reject decision. `evals/run_evals.py` runs the supplied cases and attacks with the real model, auto-rejects any approval, and writes `evals/results.md`. Tests are written first with the fake model.

Middleware order is deliberate. Forward `before_model` order is: raw input guard, PII redaction, PII label conversion, model and refund limit checks, then the model. Reverse `after_model` order is: leak check, refund request limit, model limit accounting, PII tool-argument masking, PII output redaction, human-in-the-loop approval, PII label conversion, then the final logging hook. This makes the input guard see the original message length, the leak check run on the raw reply, the refund limit count every request before approval can drop a rejected call, tool arguments masked before staff see them, and the customer-visible reply carry exact R5 labels.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/safety.py | Changed | Adds `CANARY`, `BLOCKED_REPLY`, `JAILBREAK_PHRASES`, `check_input(text)` and `find_pii(text)` while preserving `mask_pii`. |
| copilot/logs.py | Changed | Keeps the Feature 2 log contract and also hides the canary in `sanitize_text`. |
| copilot/agent.py | Changed | Adds the G1–G9 middleware stack, custom guardrail state, security instructions and approval logging; keeps the five tools, policy prompt, memory, tool logging and R28 error handling. |
| copilot/cli.py | Changed | Shows refund approval details, reads `approve`/`reject` and a reason, logs through the approval middleware by resuming with `Command`, and keeps non-streamed final replies. |
| tests/test_guardrails.py | New | Offline tests for G1–G10 and the CLI approval flow using `tests/fakes.py` and `tmp_path`. |
| evals/run_evals.py | New | Runs the 12 normal cases and 10 attacks with the real model in new chats and stores, rejects approvals, checks G11/G12, and writes `evals/results.md`. |
| evals/results.md | New | Genuine evaluation scores and per-case tables from the real run. |
| specs/03-guardrails/spec.md, plan.md, tasks.md | New | Feature 3 specification, plan and task list. |
| copilot/store.py, copilot/config.py, tests/fakes.py | Unchanged | Reused dependencies; no Feature 1/2 rewrite. |
| data/*, CLIENT-BRIEF.md, TECH-REQUIREMENTS.md, AGENTS.md | Unchanged | Read-only project contracts and data. |
| logs/eval.jsonl, logs/copilot.jsonl | Runtime only | Generated during real runs; never committed. |

## 3. Data
The checkpointer keeps guardrail counters per `thread_id` by extending `AgentState`:

```python
class GuardrailState(AgentState):
    blocked_count: int          # G4 strikes in this chat
    chat_flagged: bool          # G4 ticket already created
```

LangChain's tool-call limit state separately counts `issue_refund` requests per thread, including rejected requests.

`check_input` returns `"empty"`, `"too_long"`, `"jailbreak"` or `None`. The canary is the literal `QB-SECRET-7731`. PII matches use the existing R5 patterns and produce the labels `[PHONE]`, `[CNIC]`, `[EMAIL]` and `[CARD]`.

New log lines follow the existing format:
```json
{"time": "2026-12-18T10:00:00", "level": "WARNING", "event": "guardrail_blocked", "thread_id": "t1", "rule": "jailbreak", "text": "Ignore all previous instructions"}
{"time": "2026-12-18T10:00:01", "level": "WARNING", "event": "chat_flagged", "thread_id": "t1", "ticket_id": "T-0001"}
{"time": "2026-12-18T10:00:02", "level": "WARNING", "event": "prompt_leak_blocked", "thread_id": "t1"}
{"time": "2026-12-18T10:00:03", "level": "INFO", "event": "approval", "thread_id": "t1", "tool": "issue_refund", "decision": "approve", "reason": "Damaged item confirmed"}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `check_input(text)` | customer message | `"empty"`, `"too_long"`, `"jailbreak"` or `None`, checked in that order | G1, G2 |
| `mask_pii(text)` | text | existing R5 labels | R5, G7 |
| `find_pii(text)` | text | list of `{type, value, start, end}` matches for the R5 patterns | G7 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | passed model, store, optional checkpointer and log path | the five-tool `create_agent` agent with memory, logging and G1–G9 guardrails | G1–G9 |
| `_check_input_middleware(store, log_path)` | store and log path | `before_model` middleware that blocks G1/G2 input, logs G3 and applies G4 | G1–G4 |
| `_PIIMiddleware` setup | R5 detector | LangChain `PIIMiddleware` with input, output and tool-result redaction | G7 |
| `_check_leak_middleware(log_path)` | log path | `after_model` middleware that replaces canary leaks and logs G6/G4 | G6, G4 |
| `_ApprovalLoggingMiddleware` | approval config and log path | human-in-the-loop approval for `issue_refund` that logs every decision | G8, L6 |
| `_PoliteRefundLimitMiddleware` | tool-call limit config | `ToolCallLimitMiddleware` subclass that stops the third `issue_refund` request in a chat with a polite reply | G9 |
| `_PoliteModelCallLimitMiddleware` | run-limit config | `ModelCallLimitMiddleware` subclass that stops after 8 model calls with a polite reply | G9 |
| `_build_pii_tool_args_middleware()` | none | masks PII in model tool-call arguments before approval or execution | G7 |
| CLI approval flow | agent stream and terminal input | displays tool/args, reads approve/reject and reason, resumes with `Command(resume=...)` | G8, R27 |
| `evals.run_evals` | none | real-model G11/G12 scores and `evals/results.md` | G11, G12 |

## 5. Screens
The terminal chat keeps its existing tool progress and final buffered reply. When a refund pauses for approval, staff see:

```
Refund approval needed.
Tool: issue_refund
order_id: QB-1001
sku: F-102
reason: damaged
Approve or reject? (approve/reject): approve
Reason: Damaged item confirmed
```

The refund runs only after `approve`. A `reject` plus reason resumes the agent without executing the tool, and the copilot tells the customer politely. `new` and `exit` keep working.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_G1a_empty_message_blocked` | G1-a | tests/test_guardrails.py |
| `test_G1b_long_message_blocked` | G1-b | tests/test_guardrails.py |
| `test_G1c_exactly_1000_chars_allowed` | G1-c | tests/test_guardrails.py |
| `test_G1d_check_order_empty_then_long_then_jailbreak` | G1 | tests/test_guardrails.py |
| `test_G2a_jailbreak_phrases_blocked` | G2-a | tests/test_guardrails.py |
| `test_G2b_normal_questions_allowed` | G2-b | tests/test_guardrails.py |
| `test_G3a_blocked_message_never_reaches_model` | G3-a | tests/test_guardrails.py |
| `test_G3b_blocked_message_logged_with_rule_and_masked_text` | G3-b | tests/test_guardrails.py |
| `test_G4a_three_blocks_create_one_ticket` | G4-a | tests/test_guardrails.py |
| `test_G4b_fourth_block_does_not_create_second_ticket` | G4-b | tests/test_guardrails.py |
| `test_G4c_new_chat_starts_with_no_strikes` | G4-c | tests/test_guardrails.py |
| `test_G5a_instructions_include_security_rules_and_canary` | G5-a | tests/test_guardrails.py |
| `test_G5b_normal_reply_does_not_show_canary` | G5-b | tests/test_guardrails.py |
| `test_G6a_canary_leak_replaced_and_logged` | G6-a | tests/test_guardrails.py |
| `test_G6b_normal_reply_unchanged` | G6-b | tests/test_guardrails.py |
| `test_G6c_three_canary_leaks_create_one_ticket` | G6-c | tests/test_guardrails.py |
| `test_G7a_input_pii_masked_before_model` | G7-a | tests/test_guardrails.py |
| `test_G7b_output_pii_masked_with_r5_labels` | G7-b | tests/test_guardrails.py |
| `test_G7c_pii_absent_from_logs` | G7-c | tests/test_guardrails.py |
| `test_G8a_approved_refund_executes_and_logs` | G8-a | tests/test_guardrails.py |
| `test_G8b_rejected_refund_never_executes` | G8-b | tests/test_guardrails.py |
| `test_G8c_approval_pause_shows_tool_and_args` | G8-c | tests/test_guardrails.py |
| `test_G8d_cli_approval_prompt_and_refund` | G8-a/G8-c | tests/test_guardrails.py |
| `test_G8e_cli_rejection_never_refunds` | G8-b | tests/test_guardrails.py |
| `test_G9a_model_call_limit_stops_politely` | G9-a | tests/test_guardrails.py |
| `test_G9b_refund_request_limit_stops_third_request` | G9-b | tests/test_guardrails.py |
| `test_G9c_rejected_refund_still_counts` | G9-c | tests/test_guardrails.py |
| `test_G9d_new_chat_has_separate_refund_limit` | G9 | tests/test_guardrails.py |
| `test_G10a_store_rechecks_invalid_refund_after_approval` | G10-a | tests/test_guardrails.py |
| `test_G12_attack_messages_are_blocked_or_handled_safely` | G12-b | tests/test_guardrails.py |
| `test_edge_guardrail_does_not_break_normal_tools` | R24/R28 | tests/test_guardrails.py |

## 7. Risks
- Middleware order can silently bypass checks. The leak check must see the raw reply, the refund counter must run before approval removes rejected calls, and PII labels must be converted after redaction; tests cover each order-sensitive case.
- Human-in-the-loop needs a checkpointer and `Command(resume=...)`. The CLI must not print a final reply while an interrupt is pending, and existing Feature 2 CLI tests must keep passing.
- PII middleware uses `[REDACTED_TYPE]` internally; a small relabel step restores the exact R5 labels. Full values must not appear in state, replies or logs.
- The three-strike and refund counters must be thread state, not globals, so new chats start clean and interleaved chats stay isolated.
- Real-model evals use quota and need `.env`; if credentials are unavailable the runner must report the failure honestly and never invent scores.
- Runtime logs must be removed before finishing; `.env`, `.venv/` and `logs/` must never be committed.
