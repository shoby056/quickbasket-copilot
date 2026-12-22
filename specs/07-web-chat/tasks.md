# Tasks: Customer web chat

- Plan: specs/07-web-chat/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (W1-W8): Write checked spec, plan and tasks on `feature/07-web-chat` before implementation | Files: specs/07-web-chat/spec.md, plan.md, tasks.md | Done when: documents cover every W1-W8 requirement and no feature code exists yet.
- [x] 2 (W1-W8): Write failing offline tests for page serving, login, chat, sources, tickets, handover, new chat/logout, mobile security and text-only rendering | Files: tests/test_web_chat.py | Done when: tests fail RED because the web page/assets and static serving do not exist.
- [x] 3 (W1-W8): Implement the login and chat screens, conversation, composer, pending state, errors and responsive layout | Files: web/index.html, web/styles.css | Done when: the page contains every required control and mobile viewport.
- [x] 4 (W1-W7): Implement session storage, API requests, login, chat, source/ticket rendering, My tickets, Talk to a person, New chat and logout | Files: web/app.js | Done when: the frontend behaviour tests pass and all text is rendered safely.
- [x] 5 (Serving, W8): Serve the `web/` page and assets from the FastAPI app without changing `/api/*` behaviour | Files: copilot/api.py | Done when: TestClient can load the page/assets and all existing API tests pass.
- [x] 6 (W1-W8): Run Feature 7 tests, full `uv run pytest -q`, `git diff --check`, review changed files and confirm no secrets, logs or database files are present | Files: all Feature 7 files | Done when: all tests pass and only intended Feature 7 files are changed.
- [x] 7 (W1-W8): Update the checklist and report without committing, staging, pushing, opening a PR or merging | Files: specs/07-web-chat/tasks.md | Done when: final report is delivered and all changes remain uncommitted and unstaged.
