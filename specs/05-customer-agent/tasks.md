# Tasks: Customer agent and backend

- Plan: specs/05-customer-agent/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (A1-A12): Commit checked spec, plan and tasks on `feature/05-customer-agent` before tests or code | Files: specs/05-customer-agent/spec.md, plan.md, tasks.md | Done when: documents are committed with no uncommitted changes.
- [ ] 2 (A1-A3): Write failing tests for `load_customers`, `check_login`, `CustomerContext`, tool-name contract and customer-ID-from-context isolation | Files: tests/test_customer_agent.py | Done when: tests fail RED due to missing customer agent module.
- [ ] 3 (A4-A7): Write failing tests for exactly 8 tools, A5 instructions, tool outputs for orders/products/refunds/tickets, own-order privacy, memory isolation and sources/ticket extraction in `chat_once` | Files: tests/test_customer_agent.py | Done when: tests assert exact contract shapes and fail RED.
- [ ] 4 (A11-A12, guardrails): Write failing tests for tool/search failures, apology/ticket offer, PII masking, canary blocking, model/refund limits and customer_id logs without secrets | Files: tests/test_customer_agent.py | Done when: failure tests are offline and fail RED.
- [ ] 5 (A1-A12 API): Write failing TestClient tests for health, login, wrong login detail, lockout 429, token/logout, tickets isolation, chat response, sources/ticket suffix, handover, 401, CORS, rate limit 429 and safe errors | Files: tests/test_api.py | Done when: API endpoint tests fail RED due to missing api module.
- [ ] 6 (A1-A12): Confirm RED state with `uv run pytest tests/test_customer_agent.py tests/test_api.py -q` | Files: tests/test_customer_agent.py, tests/test_api.py | Done when: failures come from missing implementation, not syntax errors, and no network calls happen.
- [ ] 7 (A1, A3): Implement `load_customers`, `check_login` and `CustomerContext` in `copilot/customer_agent.py` | Files: copilot/customer_agent.py | Done when: login/customer tests pass.
- [ ] 8 (A3-A7, T8): Implement the 8 tools with runtime context ownership checks, refund decision logic and ticket result handling | Files: copilot/customer_agent.py | Done when: tool, ownership, refund and privacy tests pass.
- [ ] 9 (A5, A6, A9, A11, A12, guardrails): Implement A5 instructions, middleware stack, logging with customer_id, `build_customer_agent` and `chat_once` source/ticket parsing | Files: copilot/customer_agent.py, copilot/logs.py | Done when: agent, memory, source/ticket, guardrail and log tests pass.
- [ ] 10 (A8-A12): Implement `copilot/api.py` with `create_app`, sessions, auth, CORS, lockout, rate limiting, handover, ticket suffix and safe error handling | Files: copilot/api.py | Done when: all API tests pass.
- [ ] 11 (A1-A12): Run Feature 5 tests, then full `uv run pytest -q`, review `git diff --check` and status, confirm no secrets/logs/db/qdrant data staged | Files: all Feature 5 files | Done when: all new and previous tests pass and repository state is clean apart from intended Feature 5 files.
- [ ] 12 (A1-A12): Update checklist, review final diff and commit Feature 5 implementation on the feature branch | Files: specs/05-customer-agent/tasks.md and Feature 5 files | Done when: implementation committed, no push/PR/merge, and report prepared.
- [ ] Last (A1-A12): After merge, set the spec status to Done | Files: specs/05-customer-agent/spec.md | Done when: merged and tests green.
