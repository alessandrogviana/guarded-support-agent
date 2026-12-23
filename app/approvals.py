"""Refunds that wait for a person, and what that person decides."""

import json
import sqlite3
from datetime import date

from app import refunds
from app.gate import transaction
from app.store import money


def waiting(db: sqlite3.Connection) -> list[dict]:
    rows = db.execute(
        "SELECT r.*, o.item, c.name FROM refunds r JOIN orders o ON o.id = r.order_id"
        " JOIN customers c ON c.id = o.customer_id WHERE r.status = 'waiting' ORDER BY r.id"
    )
    return [
        {
            "id": row["id"],
            "customer": row["name"],
            "order_id": row["order_id"],
            "item": row["item"],
            "amount": money(row["amount_cents"]),
            "reason": row["reason"],
        }
        for row in rows
    ]


def decide(db: sqlite3.Connection, refund_id: int, approve: bool, today: date) -> str | None:
    """Apply a person's decision. Return the rule that prevents it, or None when it was applied."""
    with transaction(db):
        refund = db.execute(
            "SELECT * FROM refunds WHERE id = ? AND status = 'waiting'", (refund_id,)
        ).fetchone()
        if refund is None:
            return "not_waiting"
        if approve:
            # Checked again: days may have passed since the agent proposed it.
            order = db.execute(
                "SELECT * FROM orders WHERE id = ?", (refund["order_id"],)
            ).fetchone()
            if rule := refunds.problem(db, order, refund["amount_cents"], today, skip=refund_id):
                return rule
        status = "done" if approve else "rejected"
        db.execute(
            "UPDATE refunds SET status = ?, created_on = ? WHERE id = ?",
            (status, str(today), refund_id),
        )
        result = {
            "order_id": refund["order_id"],
            "amount": money(refund["amount_cents"]),
            "refund": status,
        }
        db.execute(
            "INSERT INTO events (conversation_id, kind, tool, arguments, outcome, rule, result)"
            " VALUES (?, 'decision', 'refund_review', ?, ?, 'decided_by_person', ?)",
            (
                refund["conversation_id"],
                json.dumps({"order_id": refund["order_id"], "amount": result["amount"]}),
                "allowed" if approve else "blocked",
                json.dumps(result),
            ),
        )
    return None
