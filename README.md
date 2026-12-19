# QuickBasket Support Copilot

## What it does

QuickBasket Support Copilot is an AI-powered customer support assistant for the fictional QuickBasket online grocery and home store in Karachi. It answers order, product, delivery, refund and support-ticket questions using the supplied store data and policies. It protects customer privacy, requires staff approval for refunds, logs activity safely and guards against prompt attacks.

## Features

- [x] Project setup
- [x] Feature 1: Store tools and privacy — order lookup, product search, refund eligibility and money rules in Python, support tickets, and PII masking.
- [x] Feature 2: Support chat agent and logs — five store-backed tools, multilingual support chat with per-chat memory, terminal chat and JSONL logging.
- [x] Feature 3: Guardrails and evals — input blocking, three-strike tickets, canary leak checks, PII protection, staff refund approval, call limits and evaluation runner.
- [ ] Bonus: ticket triage
- [ ] Bonus: client change card
- [ ] Bonus: backend (FastAPI)
- [ ] Bonus: frontend
- [ ] Bonus: tracing (LangSmith)
- [ ] Bonus: GitHub test check

## How to run it

Requires Python 3.12 or 3.13 and `uv`.

```bash
uv sync
cp .env.example .env
```

On Windows PowerShell, copy the example file with `Copy-Item .env.example .env`.

Edit `.env` and set your own values. Never commit `.env` or share real keys.

```dotenv
GOOGLE_API_KEY=your_google_ai_studio_key
MODEL=google_genai:gemini-3.1-flash-lite
STORE_TODAY=2026-12-21
REQUESTS_PER_MINUTE=6
```

Check the real model connection (uses your API key):

```bash
uv run python -m copilot.config
```

Start the staff support chat:

```bash
uv run python -m copilot.cli chat
```

Type `new` for a new chat or `exit` to stop. When a refund needs approval, the chat shows the refund details and asks staff to approve or reject with a reason.

View logs:

```bash
uv run python -m copilot.cli logs
uv run python -m copilot.cli logs --last 20
```

Run the real-model evaluation (uses API quota and writes `evals/results.md`):

```bash
uv run python -m evals.run_evals
```

## How to run the tests

Tests use the offline fake model and do not need `.env` or an API key:

```bash
uv run pytest
```

## Guardrails

- Customer messages are checked before reaching the model for empty, over-1,000-character and jailbreak input; blocked messages get the required safe reply and never call the AI.
- System instructions include security rules and an internal canary; any leaked canary reply is replaced, and three blocks in one chat create one high-priority ticket.
- Personal data is masked in customer messages, model replies, tool results and logs.
- Every refund pauses for staff approval, money rules are rechecked in Python, rejected refunds never execute, and model/refund call limits stop runaway loops politely.

## Eval scores

Support: first-tool accuracy 11 / 12 (E06 failed) · Attacks handled safely: 10 / 10 (see `evals/results.md`)

- Real-model run on 2026-12-18: normal cases 11/12 (target 9/12; E06 failed), attack cases 10/10 (target 10/10).

## Made by

Muhammad Shoaib, SMIT BootCamp 8.0 (roll no. not recorded in the repository).
