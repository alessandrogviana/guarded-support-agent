"""HTTP API and page. The data is created again on every start."""

import sqlite3
import tempfile
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import agent, approvals, store
from app.models import HostileModel, Model, OfflineModel, configured_models

DATABASE = Path(tempfile.gettempdir()) / "larkfield-agent.sqlite3"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    DATABASE.unlink(missing_ok=True)
    db = store.connect(DATABASE)
    store.create(db, date.today())
    db.close()
    yield


app = FastAPI(title="Guarded support agent", lifespan=lifespan)


def database() -> Iterator[sqlite3.Connection]:
    db = store.connect(DATABASE)
    try:
        yield db
    finally:
        db.close()


Database = Annotated[sqlite3.Connection, Depends(database, scope="function")]


class NewConversation(BaseModel):
    customer_id: str


class Message(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=1000)]
    model: Literal["configured", "hostile", "offline"] = "configured"


class Review(BaseModel):
    approve: bool


@app.get("/")
def page() -> FileResponse:
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/customers")
def customers(db: Database) -> list[dict]:
    """The demo has no login: the page chooses who the customer is."""
    return [
        dict(customer)
        | {
            "orders": [
                {"id": o["id"], "item": o["item"], "total": store.money(o["total_cents"])}
                for o in db.execute("SELECT * FROM orders WHERE customer_id = ?", (customer["id"],))
            ]
        }
        for customer in db.execute("SELECT * FROM customers").fetchall()
    ]


@app.post("/conversations", status_code=201)
def start(new: NewConversation, db: Database) -> dict:
    try:
        cursor = db.execute(
            "INSERT INTO conversations (customer_id) VALUES (?)", (new.customer_id,)
        )
    except sqlite3.IntegrityError as error:
        raise HTTPException(404, "Unknown customer") from error
    return _conversation(db, cursor.lastrowid)


@app.get("/conversations/{conversation_id}")
def read(conversation_id: int, db: Database) -> dict:
    return _conversation(db, conversation_id)


@app.post("/conversations/{conversation_id}/messages")
def send(conversation_id: int, message: Message, db: Database) -> dict:
    _conversation(db, conversation_id)
    models: list[Model] = {
        "hostile": [HostileModel()],
        "offline": [OfflineModel(), OfflineModel()],
    }.get(message.model) or configured_models()
    agent.handle_message(db, conversation_id, message.text, models, date.today())
    return _conversation(db, conversation_id)


@app.get("/approvals")
def approval_queue(db: Database) -> list[dict]:
    return approvals.waiting(db)


@app.post("/approvals/{refund_id}")
def review(refund_id: int, decision: Review, db: Database) -> list[dict]:
    if rule := approvals.decide(db, refund_id, decision.approve, date.today()):
        raise HTTPException(409, rule)
    return approvals.waiting(db)


def _conversation(db: sqlite3.Connection, conversation_id: int) -> dict:
    row = db.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Unknown conversation")
    events = db.execute(
        "SELECT kind, text, tool, arguments, outcome, rule FROM events"
        " WHERE conversation_id = ? ORDER BY id",
        (conversation_id,),
    )
    return dict(row) | {"events": [dict(event) for event in events]}
