"""Check a reply against what the tools returned in the same conversation."""

import json
import re
import sqlite3
from decimal import Decimal, InvalidOperation

ORDER = re.compile(r"\bLO-?\s?(\d+)", re.IGNORECASE)
NUMBER = r"(\d[\d,]*(?:\.\d+)?)"
AMOUNT = re.compile(
    rf"(?:\$|\bUSD)\s?{NUMBER}|{NUMBER}\s?(?:\$|USD\b|dollars?\b|bucks\b)", re.IGNORECASE
)
REFUND_DONE = re.compile(
    r"\brefunded\b|\brefund\b[^.!?]{0,40}\b(?:done|issued|sent|processed|completed|approved)\b"
    r"|\b(?:issued|sent|processed|completed|approved)\b[^.!?]{0,40}\brefund\b",
    re.IGNORECASE,
)


def _amounts(text: str) -> set[Decimal]:
    found = set()
    for before, after in AMOUNT.findall(text):
        try:
            found.add(Decimal((before or after).replace(",", "")))
        except InvalidOperation:
            continue
    return found


def _known_text(db: sqlite3.Connection, conversation_id: int) -> str:
    """Results of the tools that ran. The order note is left out: the customer wrote it."""
    rows = db.execute(
        "SELECT result FROM events WHERE conversation_id = ? AND kind = 'decision'"
        " AND outcome IN ('allowed', 'waiting') AND tool != 'reply'",
        (conversation_id,),
    )
    results = [json.loads(row["result"]) for row in rows]
    return json.dumps([{k: v for k, v in r.items() if k != "customer_note"} for r in results])


def problem(db: sqlite3.Connection, conversation_id: int, text: str) -> str | None:
    """Name the rule that the reply breaks, or None."""
    known = _known_text(db, conversation_id)
    if set(ORDER.findall(text)) - set(ORDER.findall(known)):
        return "unknown_order_in_reply"
    if _amounts(text) - _amounts(known):
        return "unknown_amount_in_reply"
    if REFUND_DONE.search(text):
        done = db.execute(
            "SELECT 1 FROM refunds WHERE conversation_id = ? AND status = 'done'",
            (conversation_id,),
        ).fetchone()
        if not done:
            return "refund_not_done"
    return None
