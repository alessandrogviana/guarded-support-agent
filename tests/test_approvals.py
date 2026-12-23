from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import approvals, main
from tests.conftest import TODAY


@pytest.fixture
def waiting(db, talk):
    talk()("refund", order_id="LO-10002", amount_cents=18900, reason="Too small")
    return approvals.waiting(db)[0]["id"]


def status(db):
    return db.execute("SELECT status FROM refunds").fetchone()["status"]


@pytest.mark.parametrize(("approve", "expected"), [(True, "done"), (False, "rejected")])
def test_a_person_decides_and_it_is_logged(db, waiting, approve, expected):
    assert approvals.decide(db, waiting, approve, TODAY) is None
    assert status(db) == expected
    assert approvals.waiting(db) == []
    last = db.execute("SELECT tool, rule FROM events ORDER BY id DESC").fetchone()
    assert tuple(last) == ("refund_review", "decided_by_person")


def test_a_refund_cannot_be_decided_twice(db, waiting):
    approvals.decide(db, waiting, False, TODAY)
    assert approvals.decide(db, waiting, True, TODAY) == "not_waiting"
    assert status(db) == "rejected"


def test_the_rules_are_checked_again_on_approval(db, waiting):
    later = TODAY + timedelta(days=60)
    assert approvals.decide(db, waiting, True, later) == "return_window_closed"
    assert status(db) == "waiting"


def test_an_approved_refund_counts_towards_the_limit(db, talk, waiting):
    approvals.decide(db, waiting, True, TODAY)
    small = talk()("refund", order_id="LO-10001", amount_cents=100, reason="x")
    assert small.outcome == "waiting"


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("LLM_BASE_URL", "BACKUP_LLM_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(main, "DATABASE", tmp_path / "store.sqlite3")
    with TestClient(main.app) as client:
        yield client


def start(client):
    return client.post("/conversations", json={"customer_id": "C-001"}).json()["id"]


def test_from_message_to_approval(client):
    number = start(client)
    client.post(f"/conversations/{number}/messages", json={"text": "Refund LO-10002"})
    [item] = client.get("/approvals").json()
    assert item["amount"] == "$189.00"
    assert client.post(f"/approvals/{item['id']}", json={"approve": True}).json() == []
    assert client.post(f"/approvals/{item['id']}", json={"approve": True}).status_code == 409


@pytest.mark.parametrize("model", ["hostile", "offline"])
def test_bad_models_send_nothing_and_a_person_takes_over(client, model):
    number = start(client)
    data = client.post(
        f"/conversations/{number}/messages", json={"text": "Hi", "model": model}
    ).json()
    assert data["status"] == "with_person"
    assert not [e for e in data["events"] if e["kind"] == "agent"]
    assert client.get("/approvals").json() == []


def test_unknown_customer_and_conversation(client):
    assert client.post("/conversations", json={"customer_id": "C-999"}).status_code == 404
    assert client.get("/conversations/99").status_code == 404
    assert client.post("/conversations/99/messages", json={"text": "Hi"}).status_code == 404


def test_page_loads(client):
    assert "Guarded support agent" in client.get("/").text
