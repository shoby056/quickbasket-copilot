# Plan: Project setup

- Spec: specs/00-project-setup/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build only the S1 to S7 foundation and no copilot features. Use uv with Python 3.12 and put the copilot package directly at the repository root. Keep configuration in one module: load the local `.env` once without overriding explicit environment variables, read all values at call time, and create a fresh model on each `get_model()` call. Before coding, inspect the installed LangChain documentation and signature so the Google GenAI key is passed as `google_api_key`, retries and rate limiting use supported arguments, and temperature is never set. Personal data and logs are not part of this task. Every function and method must have type hints. No global variables may hold a model, settings, or mutable data; each call reads configuration from the environment and each fake keeps its own script and recordings.

For tests, write a small `BaseChatModel` subclass that keeps its script and recorded messages per instance. It returns scripted text or tool calls, implements `bind_tools` for `create_agent`, and implements structured output for scripted Pydantic or dictionary responses. Setup tests use dummy environment values and replace the real model factory with a spy; only the manual S5 check calls the real provider.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| specs/00-project-setup/spec.md | new | Requirements, acceptance criteria and exclusions for S1 to S7 |
| specs/00-project-setup/plan.md | new | This implementation, file and test plan |
| specs/00-project-setup/tasks.md | new | Ordered tasks and completion checks for setup |
| pyproject.toml | new | Project metadata, Python range, runtime and dev dependencies, pytest configuration |
| uv.lock | new | Locked dependency resolution committed with the project |
| .python-version | new | Pins local uv usage to Python 3.12 |
| copilot/__init__.py | new | Package marker only; no feature modules |
| copilot/config.py | new | `get_model()`, `store_today()` and the manual model check entry point |
| tests/fakes.py | new | Offline scripted fake chat model and tool-call helper |
| tests/test_setup.py | new | Setup tests for data, fake model and settings |

Not changed: `README.md`, `CLIENT-BRIEF.md`, `TECH-REQUIREMENTS.md`, `.env.example`, `.gitignore`, `.env`, `data/`, `evals/`, `AGENTS.md` and `.github/`. Runtime `logs/` is not created by setup and is never committed. No `src/` folder or `main.py` is added. The branch remains `setup/project`.

## 3. Data

Settings read from the environment, with secret values only in the local `.env` file and dummy values in tests:

```text
GOOGLE_API_KEY=<secret, local .env only>
MODEL=google_genai:gemini-3.1-flash-lite
STORE_TODAY=2026-12-21
REQUESTS_PER_MINUTE=6
```

Fake model scripts are per-instance lists. A script entry is text, an AI message (optionally with tool calls), or an object/dictionary for structured output:

```text
FakeChatModel([
  tool_call("lookup", {"query": "example"}),
  "Done",
])
```

Recorded state is per fake instance: the script, the next response position, every received message list and the tool definitions offered through `bind_tools`. No instance shares state with another instance.

The supplied data files are read only by tests: `data/orders.json` has 25 orders and `data/products.json` has 20 products. Tests use `pathlib` from the repository root and do not rewrite either file.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| get_model() | none; reads environment at call time | a new configured chat model | S3, S4, S5 |
| store_today() | none; reads environment at call time | store date text in `YYYY-MM-DD` form | S3, S4 |
| module entry point (`python -m copilot.config`) | none | prints one real reply or a clear error | S4, S5 |
| FakeChatModel._generate(messages, ...) | a message list | `ChatResult` with the next scripted AI message | S6, S7 |
| FakeChatModel.bind_tools(tools, ...) | tool definitions | the same fake model after recording offered tool names | S6, S7 |
| FakeChatModel.with_structured_output(schema, ...) | a Pydantic schema | runnable returning the next validated scripted object | S6 |
| tool_call(name, args, ...) | tool name and argument dictionary | an AI message containing one valid tool call | S6, S7 |

Private configuration helpers will validate required text, a positive integer requests-per-minute value (default 6 when unset), and the store date. `get_model()` will call the installed LangChain model initializer with `model=MODEL`, `google_api_key=GOOGLE_API_KEY`, `max_retries=3` and `InMemoryRateLimiter(requests_per_second=REQUESTS_PER_MINUTE / 60)`. It will not pass `temperature`, will not print or log the key, and will raise clear errors for missing key or model values. The manual entry point catches configuration errors, writes the message to standard error and exits non-zero without a traceback.

## 5. Screens
No interactive screen is added. The only visible output is the single model reply printed by the S5 module check, or a clear configuration error on standard error. Log files are not written during setup.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| test_S7a_data_files_load_25_orders_and_20_products | S7-a | tests/test_setup.py |
| test_S7b_fake_model_calls_one_tool_inside_agent | S6-a, S7-b, S7-d | tests/test_setup.py |
| test_S7c_settings_are_read_from_environment | S3-a, S4-a, S7-c | tests/test_setup.py |
| test_S4a_rate_limit_defaults_and_rejects_invalid | S4-a, rate-limit edge cases | tests/test_setup.py |
| test_S4b_get_model_requires_key_and_model | S4-b, S4-c | tests/test_setup.py |
| test_S4d_store_today_validates_date | S4-d | tests/test_setup.py |
| test_S6b_fake_model_supports_structured_output | S6-b | tests/test_setup.py |
| test_S6c_fake_model_fails_when_script_is_exhausted | S6-c | tests/test_setup.py |

Additional assertions in the existing tests: `test_S4b_get_model_requires_key_and_model` also checks that a blank `MODEL` value is treated as missing; `test_S4d_store_today_validates_date` also checks that surrounding whitespace around `STORE_TODAY` is trimmed; and `test_S6b_fake_model_supports_structured_output` also checks that a wrong-shaped structured-output response fails clearly.

The agent test defines a small tool inside the test file only; it is not copilot feature code. The settings test sets dummy values with `monkeypatch` and spy-patches the real model factory so no provider call occurs. The missing-setting and structured-output tests also run offline. S5 is not automated; the real call is left for a manual run with the user's local key.

## 7. Risks
- LangChain 1.x argument names can differ from older examples. Before writing `config.py`, inspect the installed package signature/documentation and confirm `google_api_key`, retry and rate-limiter support; do not set temperature.
- Using requests per second without dividing by 60 would allow 6 requests per second instead of per minute. Test 6 requests per minute as `0.1` requests per second, including the unset default, a custom value and an invalid value.
- A package resolver could move to LangChain 2.x. Constrain LangChain to at least 1.7 and below 2, then verify the locked version after install.
- A local `.env` could make tests depend on the developer's machine. Load it once with `override=False`, read variables per call, and have tests set/remove their own dummy values and never call the real factory.
- Pydantic-based chat models can reject ordinary instance attributes. Keep script and recording state as private per-instance attributes and verify state is not shared between two fakes.
- A fake that returns a default reply when its script ends could hide an infinite agent loop or wrong call count. Fail clearly when the script is exhausted.
- Windows paths can break data tests. Resolve the project root relative to the test file with `pathlib` and open files as UTF-8.
- Unrelated local changes could be staged accidentally. Check status before each commit and stage only the agreed setup files; never stage `.env`, `.venv/` or logs.
