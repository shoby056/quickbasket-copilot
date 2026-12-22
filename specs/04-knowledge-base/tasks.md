# Tasks: Knowledge base (RAG)

- Plan: specs/04-knowledge-base/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (K1-K8): Commit the checked spec, plan and tasks on `feature/04-knowledge-base` before writing tests or code | Files: specs/04-knowledge-base/spec.md, specs/04-knowledge-base/plan.md, specs/04-knowledge-base/tasks.md | Done when: the documents are committed on the feature branch and have no uncommitted changes.
- [ ] 2 (K1, K8): Create `tests/test_knowledge.py` with failing tests for loading supplied/custom/missing/empty help folders | Files: tests/test_knowledge.py | Done when: K1 tests assert one Document per `.md` with `file` and `title` and fail RED because implementation is missing.
- [ ] 3 (K2): Add failing tests for splitting at `## ` headings, metadata `file`/`title`/`heading`/`source`, default max 800, long-section size limit and overlap, preamble/no-heading fallback | Files: tests/test_knowledge.py | Done when: K2 tests assert metadata, length limits and overlap, and fail RED.
- [ ] 4 (K3-K5): Add failing tests for `build_index` using fake embeddings and in-memory Qdrant: actual vector size, configured collection, returned counts, rebuild twice no duplicates, and CLI rebuild-index output | Files: tests/test_knowledge.py | Done when: K3-K5 tests assert point payload/vectors, idempotent counts and CLI output, and fail RED.
- [ ] 5 (K6-K8): Add failing tests for exact match search, top-3 sorted fields, score cutoff, empty query, Qdrant error handling and injection text returned as plain data | Files: tests/test_knowledge.py | Done when: K6-K8 tests cover success, cutoff boundary, safe failures and untrusted text, and fail RED.
- [ ] 6 (K1-K8): Confirm RED state with `uv run pytest tests/test_knowledge.py -q` | Files: tests/test_knowledge.py | Done when: failures are caused by missing knowledge-base functionality, with no syntax errors or network calls.
- [ ] 7 (K1-K2): Implement `load_help_pages`, text splitting and `split_pages` in `copilot/knowledge.py` | Files: copilot/knowledge.py | Done when: all K1 and K2 tests pass.
- [ ] 8 (K3-K5): Implement `build_index` and the `rebuild-index` CLI command in `copilot/cli.py` | Files: copilot/knowledge.py, copilot/cli.py | Done when: all K3, K4 and K5 tests pass and the CLI prints page and chunk counts.
- [ ] 9 (K6-K8): Implement `HelpSearch` and safe error handling | Files: copilot/knowledge.py | Done when: all K6, K7 and K8 tests pass.
- [ ] 10 (K1-K8): Run `uv run pytest tests/test_knowledge.py -q` and the full `uv run pytest -q`; review final diff and repository state | Files: all Feature 4 files | Done when: all new tests pass, all 156 previous tests pass, `git diff --check` is clean, no secrets/Qdrant data/logs are staged, and all K1-K8 checklist items are ticked.
- [ ] Last (K1-K8): After merge, set the spec status to Done | Files: specs/04-knowledge-base/spec.md | Done when: merged and tests green.
