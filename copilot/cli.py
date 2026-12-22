"""Terminal chat and log viewer for QuickBasket Support Copilot."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command

from copilot.agent import build_agent
from copilot.config import (
    get_db_path,
    get_embeddings,
    get_model,
    get_vector_client,
)
from copilot.knowledge import build_index
from copilot.logs import log_event, redact_secrets, sanitize_text, summarize_logs
from copilot.store import Store
from copilot.tickets import (
    TicketDesk,
    approve_refund_ticket,
    reject_refund_ticket,
)
from copilot.triage import triage_message

DEFAULT_LOG_PATH = "logs/copilot.jsonl"


def _new_thread_id() -> str:
    """Return a fresh chat thread identifier."""
    return uuid.uuid4().hex[:8]


def _message_text(content: Any) -> str:
    """Extract plain text from a LangChain message content value."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                block_text = block.get("text")
                if isinstance(block_text, str):
                    parts.append(block_text)
        return "".join(parts)
    if content is None:
        return ""
    return str(content)


def _print_approval_request(request: dict[str, Any]) -> None:
    """Show the staff the tool name and arguments before a decision."""
    name = str(request.get("name", "tool"))
    args = request.get("args")
    print("Refund approval needed.")
    print(f"Tool: {name}")
    if isinstance(args, dict):
        for key, value in args.items():
            print(f"{key}: {value}")


def _ask_staff_decision(request: dict[str, Any]) -> dict[str, str]:
    """Read one approve/reject decision and its reason from the terminal."""
    _print_approval_request(request)
    decision = ""
    while decision not in {"approve", "reject"}:
        answer = input("Approve or reject? (approve/reject): ").strip().lower()
        if answer in {"approve", "a", "yes", "y"}:
            decision = "approve"
        elif answer in {"reject", "r", "no", "n"}:
            decision = "reject"
        else:
            print("Please type approve or reject.")
    reason = ""
    while not reason:
        reason = input("Reason: ").strip()
        if not reason:
            print("Please give a reason.")
    return {"type": decision, "message": reason}


def _decisions_from_interrupts(interrupts: Any) -> list[dict[str, str]]:
    """Turn LangGraph interrupts into the decisions the agent expects."""
    requests: list[dict[str, Any]] = []
    for item in interrupts:
        value = getattr(item, "value", item)
        if isinstance(value, dict):
            action_requests = value.get("action_requests")
            if isinstance(action_requests, list):
                requests.extend(
                    request for request in action_requests if isinstance(request, dict)
                )
    if not requests:
        print("A staff decision is required.")
        return [{"type": "reject", "message": "No approved refund details shown."}]
    return [_ask_staff_decision(request) for request in requests]


def _stream_reply(agent: Any, user_input: str, config: dict[str, Any]) -> str:
    """Show tool progress, handle approvals, and return the final reply text."""
    if hasattr(agent, "stream"):
        payload: Any = {"messages": [HumanMessage(content=user_input)]}
        while True:
            final_text = ""
            interrupts: Any = None
            for update in agent.stream(
                payload,
                config=config,
                stream_mode="updates",
            ):
                if not isinstance(update, dict):
                    continue
                if "__interrupt__" in update:
                    interrupts = update["__interrupt__"]
                    break
                for value in update.values():
                    if not isinstance(value, dict):
                        continue
                    for message in value.get("messages", []):
                        if not isinstance(message, AIMessage):
                            continue
                        if message.tool_calls:
                            for call in message.tool_calls:
                                if isinstance(call, dict):
                                    name = call.get("name")
                                else:
                                    name = getattr(call, "name", None)
                                if name:
                                    print(f"Tool: {name}")
                        content = _message_text(message.content)
                        if not message.tool_calls and content:
                            final_text = content
            if interrupts is None:
                return final_text
            decisions = _decisions_from_interrupts(interrupts)
            payload = Command(resume={"decisions": decisions})

    payload = {"messages": [HumanMessage(content=user_input)]}
    while True:
        result = agent.invoke(payload, config=config)
        interrupts = result.get("__interrupt__") if isinstance(result, dict) else None
        if not interrupts:
            break
        decisions = _decisions_from_interrupts(interrupts)
        payload = Command(resume={"decisions": decisions})
    messages = result.get("messages", []) if isinstance(result, dict) else []
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            return _message_text(message.content)
    return ""


def run_chat(
    model: BaseChatModel | None = None,
    store: Store | None = None,
    log_path: str | Path = DEFAULT_LOG_PATH,
) -> int:
    """Run the staff terminal chat until the user types exit."""
    active_model = model if model is not None else get_model()
    active_store = store if store is not None else Store()
    path_text = str(log_path)
    agent = build_agent(active_model, active_store, log_path=path_text)
    thread_id = _new_thread_id()
    print(f"QuickBasket support chat. Thread: {thread_id}")
    print("Type 'new' for a new chat or 'exit' to stop.")

    while True:
        try:
            user_input = input("You: ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        command = user_input.strip()
        if command == "exit":
            break
        if command == "new":
            thread_id = _new_thread_id()
            print(f"Started a new chat. Thread: {thread_id}")
            continue

        config = {"configurable": {"thread_id": thread_id}}
        try:
            final_text = _stream_reply(agent, user_input, config)
        except Exception as exc:
            error_text = sanitize_text(str(exc) or exc.__class__.__name__)
            log_event(
                path_text,
                "error",
                level="ERROR",
                thread_id=thread_id,
                where="chat",
                error=error_text,
            )
            final_text = (
                "Sorry, something went wrong. "
                "Would you like me to create a ticket for our staff?"
            )
        if final_text.strip():
            print(f"Copilot: {redact_secrets(final_text)}")
    return 0


def print_logs_summary(log_path: str | Path = DEFAULT_LOG_PATH) -> None:
    """Print the eight required summary counts from the log file."""
    summary = summarize_logs(log_path)
    print("Log summary:")
    for key, value in summary.items():
        print(f"{key}: {value}")


def _format_event(record: dict[str, Any]) -> str:
    """Format one log record in an easy-to-read terminal line."""
    parts = [
        str(record.get("time", "")),
        str(record.get("level", "")),
        str(record.get("event", "")),
    ]
    if "thread_id" in record:
        parts.append(f"thread_id={record['thread_id']}")
    extras: list[str] = []
    for key, value in record.items():
        if key in {"time", "level", "event", "thread_id"}:
            continue
        if isinstance(value, (dict, list)):
            rendered = json.dumps(value, ensure_ascii=False)
        else:
            rendered = str(value)
        extras.append(f"{key}={rendered}")
    if extras:
        parts.append(" ".join(extras))
    return " | ".join(parts)


def print_recent_logs(
    log_path: str | Path = DEFAULT_LOG_PATH,
    last: int = 20,
) -> None:
    """Print the last N log events in an easy-to-read terminal form."""
    path = Path(log_path)
    if not path.exists():
        print("No log file found.")
        return
    raw_lines = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if last <= 0:
        selected: list[str] = []
    else:
        selected = raw_lines[-last:]
    if not selected:
        print("No log entries found.")
        return
    for line in selected:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            print("Unreadable log line")
            continue
        if not isinstance(record, dict):
            print("Unreadable log line")
            continue
        print(_format_event(record))


def run_rebuild_index() -> int:
    """Rebuild the help-center Qdrant index from the configured settings."""
    collection = (
        os.environ.get("QDRANT_COLLECTION", "").strip() or "quickbasket_help"
    )
    try:
        client = get_vector_client()
        embeddings = get_embeddings()
        counts = build_index(client, embeddings, collection=collection)
    except Exception as exc:
        message = str(exc) or exc.__class__.__name__
        for name in ("GOOGLE_API_KEY", "QDRANT_API_KEY"):
            secret = os.environ.get(name, "").strip()
            if secret:
                message = message.replace(secret, "[REDACTED]")
        print(f"Rebuild index failed: {message}", file=sys.stderr)
        return 1
    print(f"Pages: {counts['pages']}")
    print(f"Chunks: {counts['chunks']}")
    return 0


def _ticket_desk() -> TicketDesk:
    """Create the persistent ticket desk from the configured database path."""
    return TicketDesk(get_db_path())


def _log_ticket_updated(ticket_id: str, status: str) -> None:
    """Write a safe staff ticket-update log event."""
    log_event(
        DEFAULT_LOG_PATH,
        "ticket_updated",
        level="INFO",
        ticket_id=ticket_id,
        status=status,
    )


def _print_error(message: str) -> int:
    """Print a sanitized CLI error and return a failure exit code."""
    print(sanitize_text(message), file=sys.stderr)
    return 1


def run_staff_tickets() -> int:
    """List open tickets urgent-first, then oldest-first."""
    desk = _ticket_desk()
    open_tickets = desk.open_tickets()
    if not open_tickets:
        print("No open tickets.")
        return 0
    for ticket in open_tickets:
        summary = sanitize_text(str(ticket.get("summary", "")))
        print(
            f"{ticket.get('ticket_id')} | {ticket.get('priority')} | "
            f"{ticket.get('status')} | {ticket.get('reason')} | {summary}"
        )
    return 0


def run_staff_ticket(ticket_id: str) -> int:
    """Print every detail of one ticket."""
    desk = _ticket_desk()
    ticket = desk.get(ticket_id)
    if ticket is None:
        return _print_error(f"Ticket not found: {ticket_id}")
    safe_ticket = {
        key: sanitize_text(value) if isinstance(value, str) else value
        for key, value in ticket.items()
    }
    print(json.dumps(safe_ticket, ensure_ascii=False, indent=2))
    return 0


def run_staff_reply(ticket_id: str, text: str) -> int:
    """Save a staff reply and move the ticket to waiting_on_customer."""
    desk = _ticket_desk()
    result = desk.reply(ticket_id, text)
    if not result.get("ok"):
        return _print_error(str(result.get("error", "Could not reply.")))
    _log_ticket_updated(ticket_id.strip().upper(), "waiting_on_customer")
    print(f"Reply saved for {ticket_id}.")
    return 0


def run_staff_status(ticket_id: str, status: str) -> int:
    """Change a ticket status when the T3 rules allow it."""
    desk = _ticket_desk()
    result = desk.set_status(ticket_id, status)
    if not result.get("ok"):
        return _print_error(str(result.get("error", "Could not change status.")))
    _log_ticket_updated(ticket_id.strip().upper(), status)
    print(f"Ticket {ticket_id} is now {status}.")
    return 0


def run_staff_approve(ticket_id: str) -> int:
    """Approve a refund ticket after rechecking every refund rule."""
    desk = _ticket_desk()
    store = Store(db_path=get_db_path())
    result = approve_refund_ticket(desk, store, ticket_id)
    if not result.get("ok"):
        return _print_error(str(result.get("error", "Could not approve refund.")))
    log_event(
        DEFAULT_LOG_PATH,
        "refund_paid",
        level="INFO",
        refund_id=result["refund_id"],
        amount=result["amount"],
    )
    _log_ticket_updated(ticket_id, "resolved")
    print(f"Refund {result['refund_id']} paid: Rs {result['amount']}.")
    return 0


def run_staff_reject(ticket_id: str, reason: str) -> int:
    """Reject a refund ticket with a staff reply and resolve it."""
    desk = _ticket_desk()
    result = reject_refund_ticket(desk, ticket_id, reason)
    if not result.get("ok"):
        return _print_error(str(result.get("error", "Could not reject refund.")))
    _log_ticket_updated(ticket_id, "resolved")
    print(f"Ticket {ticket_id} rejected.")
    return 0


def run_triage(text: str) -> int:
    """Triage one customer message and print the structured result."""
    try:
        result = triage_message(text, get_model())
    except Exception as exc:
        message = str(exc) or exc.__class__.__name__
        return _print_error(f"Triage failed: {message}")
    print(result.model_dump_json(indent=2))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser for chat and log commands."""
    parser = argparse.ArgumentParser(prog="copilot.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("chat", help="Start the staff support chat.")
    logs_parser = subparsers.add_parser("logs", help="View log summary or lines.")
    logs_parser.add_argument(
        "--last",
        type=int,
        default=None,
        help="Show the last N log events in a readable form.",
    )
    subparsers.add_parser(
        "rebuild-index", help="Rebuild the help-center search index."
    )
    staff_parser = subparsers.add_parser(
        "staff", help="Work with support tickets."
    )
    staff_sub = staff_parser.add_subparsers(dest="staff_command", required=True)
    staff_sub.add_parser("tickets", help="List open tickets.")
    view_parser = staff_sub.add_parser("ticket", help="Show one ticket.")
    view_parser.add_argument("ticket_id")
    reply_parser = staff_sub.add_parser("reply", help="Reply to a ticket.")
    reply_parser.add_argument("ticket_id")
    reply_parser.add_argument("text", nargs="+")
    status_parser = staff_sub.add_parser(
        "status", help="Change a ticket status."
    )
    status_parser.add_argument("ticket_id")
    status_parser.add_argument("status")
    approve_parser = staff_sub.add_parser(
        "approve", help="Approve a refund ticket."
    )
    approve_parser.add_argument("ticket_id")
    reject_parser = staff_sub.add_parser(
        "reject", help="Reject a refund ticket with a reason."
    )
    reject_parser.add_argument("ticket_id")
    reject_parser.add_argument("reason", nargs="+")
    triage_parser = subparsers.add_parser(
        "triage", help="Triage one customer message."
    )
    triage_parser.add_argument("message")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the terminal CLI and return a process exit code."""
    args = _build_parser().parse_args(argv)
    if args.command == "chat":
        return run_chat()
    if args.command == "logs":
        if args.last is None:
            print_logs_summary()
        else:
            print_recent_logs(DEFAULT_LOG_PATH, args.last)
        return 0
    if args.command == "rebuild-index":
        return run_rebuild_index()
    if args.command == "triage":
        return run_triage(args.message)
    if args.command == "staff":
        if args.staff_command == "tickets":
            return run_staff_tickets()
        if args.staff_command == "ticket":
            return run_staff_ticket(args.ticket_id)
        if args.staff_command == "reply":
            return run_staff_reply(args.ticket_id, " ".join(args.text))
        if args.staff_command == "status":
            return run_staff_status(args.ticket_id, args.status)
        if args.staff_command == "approve":
            return run_staff_approve(args.ticket_id)
        if args.staff_command == "reject":
            return run_staff_reject(args.ticket_id, " ".join(args.reason))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
