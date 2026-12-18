# Tasks: Project setup

- Plan: specs/00-project-setup/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (S1-S7): Review the setup spec, plan and tasks against AGENTS.md and TECH-REQUIREMENTS.md, then commit them on `setup/project` before any implementation | Files: specs/00-project-setup/spec.md, specs/00-project-setup/plan.md, specs/00-project-setup/tasks.md | Done when: reviewed, committed alone, and the working tree contains no implementation files
- [x] 2 (S1): Verify the branch, initialise the uv project for Python 3.12 and add the approved dependencies only | Files: pyproject.toml, uv.lock, .python-version | Done when: `uv sync` succeeds, LangChain is at least 1.7 and below 2, pytest settings are present, and there is no `src/` or `main.py`
- [x] 3 (S2): Create the package and test folders | Files: copilot/__init__.py, tests/ | Done when: `copilot` imports from the repository root and no feature module or committed log folder exists
- [x] 4 (S3): Confirm environment and ignore handling without reading `.env` | Files: `.env.example`, `.gitignore` (check only, no changes) | Done when: ignore checks exclude `.env`, `.venv/` and logs while keeping `.env.example`, and no secret is displayed
- [x] 5 (S7): Write the setup tests first | Files: tests/test_setup.py | Done when: the data-count test passes and the tests for not-yet-built config and fake model fail for the expected missing implementation
- [x] 6 (S4, S5): Inspect the installed LangChain documentation/signature, then implement configuration | Files: copilot/config.py | Done when: config tests pass, the spy confirms `google_api_key`, retries and rate limiter with no temperature, missing settings fail clearly, invalid rate-limit values fail, and the module entry point is ready for one manual real call
- [x] 7 (S6): Implement the offline scripted fake chat model | Files: tests/fakes.py | Done when: agent tool-call, message recording, structured-output and exhausted-script setup tests pass without a key or network
- [x] 8 (S7): Run all setup checks and review the complete diff | Files: none new | Done when: `uv run pytest` passes offline, the manual S5 command is documented for the user but not run by tests, protected files are unchanged and `.env` is not staged
- [x] Last: Review the final diff and make the approved implementation commit, then set the spec status to Done | Files: all approved setup files | Done when: all tests are green, status and diff show only approved files, and the actual test results are reported
