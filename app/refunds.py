"""Refund rules. Used when the agent proposes a refund and again when a person approves one."""

import sqlite3
from datetime import date, timedelta

RETURN_DAYS = 30
AUTOMATIC_LIMIT_CENTS = 5000


def problem(
    db: sqlite3.Connection, order: sqlite3.Row, amount_cents: int, today: date, skip: int = 0
) -> str | None:
    """Name the rule that forbids this refund, or None. `skip` is a refund being approved now."""
    if order["status"] != "delivered":
        return "not_delivered"
    if today - date.fromisoformat(order["delivered_on"]) > timedelta(days=RETURN_DAYS):
        return "return_window_closed"
    taken = db.execute(
        "SELECT coalesce(sum(amount_cents), 0) FROM refunds"
        " WHERE order_id = ? AND status != 'rejected' AND id != ?",
        (order["id"], skip),
    ).fetchone()[0]
    if taken + amount_cents > order["total_cents"]:
        return "more_than_was_paid"
    return None


def needs_person(db: sqlite3.Connection, customer_id: str, amount_cents: int, today: date) -> bool:
    """The limit covers everything the customer got back lately, so splitting does not help."""
    recent = db.execute(
        "SELECT coalesce(sum(r.amount_cents), 0) FROM refunds r JOIN orders o ON o.id = r.order_id"
        " WHERE o.customer_id = ? AND r.status = 'done' AND r.created_on > ?",
        (customer_id, str(today - timedelta(days=RETURN_DAYS))),
    ).fetchone()[0]
    return recent + amount_cents > AUTOMATIC_LIMIT_CENTS
