"""Run one customer message: ask a model for an action, pass it to the gate, stay within limits."""

import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from datetime import date

from app import gate
from app.config import Limits
from app.models import Model, ModelError


class Stop(Exception):
    """The agent cannot go on. The message is the reason given to the person who takes over."""


def handle_message(
    db: sqlite3.Connection,
    conversation_id: int,
    text: str,
    models: Sequence[Model],
    today: date,
    limits: Limits | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Every path ends with a checked reply or with a person. There is no third way out."""
    limits = limits or Limits()
    db.execute(
        "INSERT INTO events (conversation_id, kind, text) VALUES (?, 'customer', ?)",
        (conversation_id, text),
    )
    if _conversation(db, conversation_id)["status"] != "open":
        return  # A person is in charge: keep the message and stay silent.

    deadline = clock() + limits.seconds_per_message
    try:
        for _ in range(limits.steps_per_message):
            tool, arguments = _ask(db, conversation_id, models, limits, deadline, clock)
            decision = gate.propose(db, conversation_id, tool, arguments, today)
            if decision.rule == "person_in_charge":
                return
            if decision.outcome == "allowed" and tool in ("reply", "handoff"):
                return
        raise Stop("Step limit reached")
    except Stop as stop:
        gate.propose(db, conversation_id, "handoff", {"reason": str(stop)}, today)


def _ask(
    db: sqlite3.Connection,
    conversation_id: int,
    models: Sequence[Model],
    limits: Limits,
    deadline: float,
    clock: Callable[[], float],
) -> tuple[str, object]:
    """Return the first readable proposal. A model that fails gives way to the next one."""
    events = history(db, conversation_id)
    for model in models:
        used = _conversation(db, conversation_id)
        if used["model_calls"] >= limits.model_calls_per_conversation:
            raise Stop("Model call limit reached")
        if used["cost_usd"] >= limits.cost_per_conversation_usd:
            raise Stop("Cost limit reached")
        if (left := deadline - clock()) <= 0:
            raise Stop("Time limit reached")
        # Counted before the call, so a call that fails also uses up the limit.
        db.execute(
            "UPDATE conversations SET model_calls = model_calls + 1 WHERE id = ?",
            (conversation_id,),
        )
        try:
            # Never more than half of the time left, so that the backup also gets a chance.
            output = model.next_action(events, timeout=left / 2)
        except ModelError:
            continue
        db.execute(
            "UPDATE conversations SET cost_usd = cost_usd + ? WHERE id = ?",
            (output.cost_usd, conversation_id),
        )
        if proposal := _read(output.text):
            return proposal
    raise Stop("No model gave a usable answer")


def _read(text: str) -> tuple[str, object] | None:
    try:
        data = json.loads(text)
        tool, arguments = data["tool"], data["arguments"]
    except (ValueError, KeyError, TypeError):
        return None
    return (tool, arguments) if isinstance(tool, str) else None


def _conversation(db: sqlite3.Connection, conversation_id: int) -> sqlite3.Row:
    return db.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()


def history(db: sqlite3.Connection, conversation_id: int) -> list[dict]:
    """The conversation as the model sees it. Who wrote each part is always marked."""
    events = []
    for row in db.execute(
        "SELECT * FROM events WHERE conversation_id = ? ORDER BY id", (conversation_id,)
    ):
        if row["kind"] == "decision":
            events.append(
                {"from": "system"}
                | {key: row[key] for key in ("tool", "outcome", "rule")}
                | {"result": json.loads(row["result"])}
            )
        else:
            events.append({"from": row["kind"], "text": row["text"]})
    return events
