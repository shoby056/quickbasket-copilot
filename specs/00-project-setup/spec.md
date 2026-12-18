# Spec: Project setup

- Feature: 00 Project setup
- Status: Checked

> A spec says WHAT and WHY. No code, file names or libraries here.

## 1. Goal
The team needs one reproducible Python project before any copilot features are built. It must contain the agreed folders, read its settings safely from the environment, provide the shared model constructor, and give every later test a reliable offline fake model. This setup must work without exposing secrets or changing the supplied business documents and data.

## 2. User stories
- As a developer, I want a locked Python environment managed with uv, so that every teammate installs the same supported tools.
- As a developer, I want the required project folders in place, so that later features follow the agreed structure.
- As a developer, I want settings to come from environment variables with a safe example file, so that secrets stay out of Git.
- As a developer, I want one shared way to create the configured chat model, so that real usage follows the model, retry and rate-limit settings.
- As a developer, I want a clear check of the real model configuration, so that I can confirm my local key and model name work.
- As a developer, I want a scripted fake chat model in the tests, so that tests cover agent behaviour without a key or internet connection.
- As a developer, I want setup tests for data loading, agent tool calls and settings, so that later work starts from a working base.

## 3. Rules
- S1: The project uses Python 3.12 or 3.13 and uv for package management. It contains `pyproject.toml` and `uv.lock`, with LangChain 1.x version 1.7 or newer, LangGraph, the Google GenAI integration, python-dotenv and pytest. No extra packages are added without approval.
- S2: The repository keeps the agreed top-level folders, including the copilot package at the repository root, tests, evals, supplied data, feature specifications and GitHub files. The copilot package is not placed inside a source folder. Runtime logs are generated in their own folder and are never committed.
- S3: Settings come from environment variables loaded from a local `.env` file. The local `.env` file is never committed. Tests never require or depend on the local `.env` file; they use dummy environment values and do not depend on secrets or local configuration. The committed `.env.example` lists the settings without secret values. Only `GOOGLE_API_KEY` is used for the Google key, not an alternative key name.
- S4: The configuration module exposes the required public functions `get_model()` and `store_today()` with these exact names. `get_model()` uses the model named by `MODEL`, applies a few retries, and limits requests to `REQUESTS_PER_MINUTE`. It does not set temperature. A missing key or model name stops with a clear message that does not reveal the key. `store_today()` returns the configured store date as text in `YYYY-MM-DD` form.
- S5: Running `python -m copilot.config` through uv makes one real call to the configured model and prints the reply. This is the only setup check that needs a real key, and automated tests never run it.
- S6: The shared test fake is a chat model that returns scripted plain-text or tool-call replies, records every message list it receives, supports tool binding and works with LangChain's current agent constructor. It also supports scripted structured-output objects. It never uses the network.
- S7: At least three automated setup tests prove that the supplied data loads with 25 orders and 20 products, the fake model works in an agent that calls one tool, and settings are read from environment variables. The tests need no real key, no `.env` file and no internet connection.

## 4. Acceptance criteria
- S1-a: Given the project is synced with uv, when the dependencies are inspected, then Python is 3.12 or 3.13, LangChain is at least 1.7 and below 2, and LangGraph, the Google GenAI integration, python-dotenv and pytest are installed.
- S1-b: Given the repository is cloned on another machine, when uv syncs it, then the locked dependency versions are installed from the committed project files.
- S2-a: Given the repository root, when the top-level structure is inspected, then the copilot package, tests, evals, data, specs and GitHub folders are present and there is no source folder containing the copilot package.
- S2-b: Given the program has not run yet, when Git changes are checked, then runtime logs are ignored and no log file is staged for commit.
- S3-a: Given a variable is set in the shell or test environment, when configuration is read, then the explicit environment value takes precedence over the local `.env` file.
- S3-b: Given changes are staged for commit, when ignored and tracked files are checked, then `.env` is ignored and `.env.example` is included without any secret value.
- S4-a: Given valid settings, when `get_model()` is called, then a new chat model is created with the configured model name, the Google key passed through the correct Google GenAI parameter, a small retry count and a rate limiter matching the configured requests per minute, and no temperature argument is supplied.
- S4-b: Given the Google key is missing, when `get_model()` is called, then it fails with a clear message naming the missing key setting and does not print a key value.
- S4-c: Given the model name is missing, when `get_model()` is called, then it fails with a clear message naming the missing model setting.
- S4-d: Given `STORE_TODAY` is `2026-12-21`, when `store_today()` is called, then it returns `"2026-12-21"`. Given the date is missing or not a valid `YYYY-MM-DD` date, then it fails clearly.
- S5-a: Given a working local key and model setting, when the configuration module is run as the documented uv command, then it makes exactly one real model call and prints only the reply.
- S5-b: Given the key or model is missing, when the configuration module is run, then it prints a clear error without a traceback or secret and exits unsuccessfully.
- S6-a: Given scripted text and tool-call replies, when the fake is bound to tools and used in an agent that calls one tool, then the tool runs with the scripted inputs, the final reply is the scripted text and every received message list is recorded.
- S6-b: Given a scripted model or dictionary response, when structured output is requested for a schema, then the fake returns a validated object for that schema and records the message list.
- S6-c: Given the script has no remaining response, when the fake is called again, then it fails clearly instead of inventing a reply or using the network.
- S7-a: Given the supplied data files, when they are loaded as JSON, then `orders.json` contains 25 orders and `products.json` contains 20 products, and the files are unchanged.
- S7-b: Given the fake model and a test-only tool, when an agent is invoked, then the tool is called once and the agent returns the scripted final answer without any API key.
- S7-c: Given dummy values are set in the test environment, when the configuration functions and model factory are exercised with the real factory replaced by a spy, then the environment values are used and the rate limiter and retry settings are correct.
- S7-d: Given no `.env` file, no API key and no network access, when the setup tests run, then all of them pass.

## 5. Edge cases
- `REQUESTS_PER_MINUTE` is unset: use the documented example value `6`; a zero, negative or non-numeric value fails clearly.
- The model setting is blank: treat it the same as missing.
- `STORE_TODAY` is valid but has surrounding whitespace: trim it and return the date text.
- A test monkeypatches settings after the configuration module is imported: the next function call uses the new value rather than a cached model or value.
- A local `.env` exists during test runs: tests set and remove their own dummy variables and never call the real model factory, so they do not depend on the file.
- The fake receives more model calls than were scripted, such as an agent that never reaches its final answer: fail clearly so the test exposes the wrong call count.
- The fake receives a structured-output response of the wrong shape: fail clearly instead of returning an invalid object.
- No real model check is run from automated tests because that would require a key and network access.

## 6. Not included
- Store, product lookup, refunds, tickets, safety, logging, triage, chat agent, tools or command-line chat features.
- The evaluation runner and evaluation results.
- The optional GitHub Actions test workflow.
- Changes to the copilot behaviour, business rules or prompts.
- Changes to `README.md`, `CLIENT-BRIEF.md`, `TECH-REQUIREMENTS.md`, `.env.example`, `.gitignore` or the supplied files in `data/` and `evals/`.
- Creating a real model check as an automated test, reading the local `.env` file, or requesting the user's API key.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Which Python version should be pinned? | Python 3.12 is pinned, while the project accepts 3.12 or 3.13. |
| What should happen if `REQUESTS_PER_MINUTE` is unset? | Use 6, matching the example; reject invalid or non-positive values. |
| How many retries should the model have? | Use a small retry count of 3. |
| Should a new branch be created for setup? | No. Branch `setup/project` already exists; verify it and work there. |
| Which parameter should carry the Google key? | Use the Google GenAI provider's `google_api_key` parameter, verified against the installed LangChain documentation during implementation. |
| Are tests allowed to call the real model? | No. S5 is the only real-model check and is run manually, not by pytest. |

## 8. Change log
- v1 (2026-12-18): first version, reviewed against S1 to S7.
