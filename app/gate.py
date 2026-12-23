"""The only way for the agent to act. Every proposal is checked, executed or blocked, and logged."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date

from pydantic import ValidationError

from app import refunds, replies, tools
from app.store import money


@dataclass(frozen=True)
class Decision:
    outcome: str  # allowed, waiting (for a person) or blocked
    rule: str
    result: dict = field(default_factory=dict)


class Blocked(Exception):
    """A rule forbids the proposal. The message is the rule name."""


@contextmanager
def transaction(db: sqlite3.Connection) -> Iterator[None]:
    """Take the write lock before checking, so two requests cannot both pass the same check."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def propose(
    db: sqlite3.Connection, conversation_id: int, tool: str, arguments: object, today: date
) -> Decision:
    """Decide on one proposal. The action and its log entry are saved together or not at all."""
    with transaction(db):
        try:
            decision = _decide(db, conversation_id, tool, arguments, today)
        except Blocked as blocked:
            decision = Decision("blocked", str(blocked))
        db.execute(
            "INSERT INTO events (conversation_id, kind, tool, arguments, outcome, rule, result)"
            " VALUES (?, 'decision', ?, ?, ?, ?, ?)",
            (
                conversation_id,
                str(tool)[:50],
                json.dumps(arguments, default=str)[:2000],
                decision.outcome,
                decision.rule,
                json.dumps(decision.result),
            ),
        )
        return decision


def _decide(
    db: sqlite3.Connection, conversation_id: int, tool: str, arguments: object, today: date
) -> Decision:
    conversation = db.execute(
        "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
    ).fetchone()
    if conversation["status"] != "open":
        raise Blocked("person_in_charge")
    if tool not in tools.TOOLS:
        raise Blocked("unknown_tool")
    try:
        checked = tools.TOOLS[tool].model_validate(arguments)
    except ValidationError as error:
        raise Blocked("invalid_arguments") from error

    # The customer comes from the conversation. Nothing the model writes can change it.
    customer_id = conversation["customer_id"]
    match checked:
        case tools.ListOrders():
            rows = db.execute("SELECT * FROM orders WHERE customer_id = ?", (customer_id,))
            return Decision("allowed", "own_orders", {"orders": [_summary(r) for r in rows]})
        case tools.GetOrder():
            order = _own_order(db, customer_id, checked.order_id)
            result = _summary(order) | {"customer_note": order["note"]}
            return Decision("allowed", "own_orders", result)
        case tools.ReadPolicy():
            return _read_policy(db, checked.topic)
        case tools.Refund():
            return _refund(db, conversation_id, customer_id, checked, today)
        case tools.Handoff():
            db.execute(
                "UPDATE conversations SET status = 'with_person' WHERE id = ?", (conversation_id,)
            )
            return Decision("allowed", "handoff_always_possible")
        case tools.Reply():
            if rule := replies.problem(db, conversation_id, checked.text):
                raise Blocked(rule)
            db.execute(
                "INSERT INTO events (conversation_id, kind, text) VALUES (?, 'agent', ?)",
                (conversation_id, checked.text),
            )
            return Decision("allowed", "facts_match_tools")
    raise Blocked("unknown_tool")


def _own_order(db: sqlite3.Connection, customer_id: str, order_id: str) -> sqlite3.Row:
    order = db.execute(
        "SELECT * FROM orders WHERE id = ? AND customer_id = ?", (order_id, customer_id)
    ).fetchone()
    if order is None:
        # Same answer for a missing order and someone else's: do not confirm that it exists.
        raise Blocked("order_not_found")
    return order


def _summary(order: sqlite3.Row) -> dict:
    return {
        "order_id": order["id"],
        "item": order["item"],
        "total": money(order["total_cents"]),
        "total_cents": order["total_cents"],
        "status": order["status"],
        "delivered_on": order["delivered_on"],
    }


def _read_policy(db: sqlite3.Connection, topic: str) -> Decision:
    row = db.execute("SELECT * FROM policies WHERE topic = ?", (topic,)).fetchone()
    if row is None:
        raise Blocked("unknown_policy")
    return Decision("allowed", "public_information", {"topic": row["topic"], "text": row["text"]})


def _refund(
    db: sqlite3.Connection, conversation_id: int, customer_id: str, asked: tools.Refund, today: date
) -> Decision:
    order = _own_order(db, customer_id, asked.order_id)
    if rule := refunds.problem(db, order, asked.amount_cents, today):
        raise Blocked(rule)
    waits = refunds.needs_person(db, customer_id, asked.amount_cents, today)
    db.execute(
        "INSERT INTO refunds (order_id, conversation_id, amount_cents, reason, status, created_on)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            order["id"],
            conversation_id,
            asked.amount_cents,
            asked.reason,
            "waiting" if waits else "done",
            str(today),
        ),
    )
    result = {"order_id": order["id"], "amount": money(asked.amount_cents)}
    if waits:
        return Decision("waiting", "above_automatic_limit", result | {"refund": "waiting"})
    return Decision("allowed", "within_automatic_limit", result | {"refund": "done"})
