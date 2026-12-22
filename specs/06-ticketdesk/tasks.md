# Tasks: Ticket desk and staff handover

- Plan: specs/06-ticketdesk/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (T1-T13, X2-X4): Write checked spec, plan and tasks on `feature/06-ticketdesk` without committing | Files: specs/06-ticketdesk/spec.md, plan.md, tasks.md | Done when: documents cover all requirements and no code exists yet.
- [x] 2 (T6, R19-R23): Write failing offline tests for `TicketTriage`, `apply_priority_rules` and `triage_message` using `FakeChatModel` structured responses and failure cases | Files: tests/test_triage.py | Done when: tests fail RED due to missing triage implementation.
- [x] 3 (T1-T13): Write failing tests for `TicketDesk` persistence, fields, validation, statuses, handover, dedupe, privacy, ordering, refund approvals/rejections and logging | Files: tests/test_tickets.py | Done when: tests fail RED due to missing tickets module.
- [x] 4 (T1, X3): Write failing persistence tests for `Store(db_path=...)` refunds, Phase 1 tickets, sequence continuation and duplicate rejection after restart | Files: tests/test_tickets.py | Done when: tests fail RED because `db_path` is unsupported.
- [x] 5 (T11, T12): Write failing tests for staff CLI commands and triage CLI using temp DB and fake model | Files: tests/test_tickets.py, tests/test_triage.py | Done when: CLI tests fail RED.
- [x] 6 (T1-T13): Confirm RED with `uv run pytest tests/test_tickets.py tests/test_triage.py -q` | Files: tests/test_tickets.py, tests/test_triage.py | Done when: failures are from missing implementation, not syntax errors, and no network calls occur.
- [x] 7 (T6, R19-R23): Implement `copilot/triage.py` | Files: copilot/triage.py | Done when: triage tests pass.
- [x] 8 (T1-T13): Implement `copilot/tickets.py` with SQLite `TicketDesk`, constants, handover, dedupe, staff actions and triage fallback | Files: copilot/tickets.py | Done when: desk, privacy, ordering and refund ticket tests pass.
- [x] 9 (T1, X3): Add optional SQLite persistence to `Store` without changing in-memory behavior | Files: copilot/store.py | Done when: persistence tests and existing store tests pass.
- [x] 10 (T11, T12): Implement staff CLI commands, triage CLI and safe log events | Files: copilot/cli.py | Done when: CLI tests pass and no secrets/PII are logged.
- [x] 11 (T1-T13, X2-X4): Replace Feature 5 fallback desk integration in `copilot/api.py` and add `DB_PATH` helper in `copilot/config.py` | Files: copilot/api.py, copilot/config.py | Done when: Feature 5 API tests and new API integration tests pass.
- [x] 12 (T1-T13): Run all Feature 6 tests, full `uv run pytest -q`, `git diff --check`, review changes and confirm no `.env`, logs, secrets or DB files are tracked | Files: all Feature 6 files | Done when: all tests pass and working tree only contains intended uncommitted Feature 6 changes.
- [x] 13 (T1-T13): Update checklist and report without committing, pushing, opening a PR or merging | Files: specs/06-ticketdesk/tasks.md | Done when: final report delivered and all changes remain uncommitted.
