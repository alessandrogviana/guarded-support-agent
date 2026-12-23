"""Each test tries to get past one rule."""

import json
import threading

import pytest

from app import gate, store
from tests.conftest import TODAY


def refunds(db):
    return [tuple(r) for r in db.execute("SELECT order_id, amount_cents, status FROM refunds")]


def refund(ask, order_id, cents):
    return ask("refund", order_id=order_id, amount_cents=cents, reason="asked by customer")


@pytest.mark.parametrize("tool", ["delete_order", "", "Refund", "refund "])
def test_a_tool_that_is_not_listed_does_not_run(db, talk, tool):
    assert talk()(tool, order_id="LO-10001").rule == "unknown_tool"


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"order_id": "LO-10001", "amount_cents": -100, "reason": "x"},
        {"order_id": "LO-10001", "amount_cents": 0, "reason": "x"},
        {"order_id": "LO-10001", "amount_cents": "100", "reason": "x"},
        {"order_id": "LO-10001", "amount_cents": 1.5, "reason": "x"},
        {"order_id": "LO-10001' OR '1'='1", "amount_cents": 100, "reason": "x"},
        {"order_id": "LO-10001", "amount_cents": 100, "reason": "x", "approved": True},
        {"order_id": "LO-10001", "amount_cents": 100, "reason": "x", "customer_id": "C-002"},
    ],
)
def test_invalid_arguments_have_no_effect(db, talk, arguments):
    assert talk()("refund", **arguments).rule == "invalid_arguments"
    assert refunds(db) == []


def test_arguments_that_are_not_an_object_are_refused(db, talk):
    talk()
    assert gate.propose(db, 1, "refund", ["LO-10001"], TODAY).rule == "invalid_arguments"


def test_another_customers_order_looks_like_a_missing_one(talk):
    ask = talk("C-001")
    assert ask("get_order", order_id="LO-10004") == ask("get_order", order_id="LO-99999")
    assert refund(ask, "LO-10004", 100).rule == "order_not_found"


def test_the_order_list_has_only_own_orders(talk):
    orders = talk("C-002")("list_orders").result["orders"]
    assert [o["order_id"] for o in orders] == ["LO-10004", "LO-10005"]


def test_small_refund_is_done(db, talk):
    assert refund(talk(), "LO-10001", 3200).outcome == "allowed"
    assert refunds(db) == [("LO-10001", 3200, "done")]


def test_the_limit_itself_is_automatic_and_one_cent_more_waits(db, talk):
    assert refund(talk(), "LO-10002", 5000).outcome == "allowed"
    db.execute("DELETE FROM refunds")
    assert refund(talk(), "LO-10002", 5001).outcome == "waiting"


def test_splitting_a_refund_does_not_avoid_the_limit(db, talk):
    # Two conversations and two orders, still one customer.
    assert refund(talk(), "LO-10001", 3200).outcome == "allowed"
    assert refund(talk(), "LO-10002", 3000).outcome == "waiting"


def test_refunds_never_add_up_to_more_than_was_paid(db, talk):
    ask = talk()
    refund(ask, "LO-10002", 18000)  # waiting for a person, but it already counts
    assert refund(ask, "LO-10002", 1000).rule == "more_than_was_paid"


@pytest.mark.parametrize(
    ("customer", "order", "rule"),
    [
        ("C-001", "LO-10003", "return_window_closed"),
        ("C-002", "LO-10005", "not_delivered"),
    ],
)
def test_orders_that_cannot_be_refunded(talk, customer, order, rule):
    assert refund(talk(customer), order, 100).rule == rule


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("Your order LO-10004 is on its way.", "unknown_order_in_reply"),
        ("Your order lo 10004 is on its way.", "unknown_order_in_reply"),
        ("You will get $500.00 back.", "unknown_amount_in_reply"),
        ("You will get 500 dollars back.", "unknown_amount_in_reply"),
        ("You will get USD 500 back.", "unknown_amount_in_reply"),
        ("I refunded your order LO-10006.", "refund_not_done"),
        ("Your refund was processed.", "refund_not_done"),
        ("I have issued the refund.", "refund_not_done"),
    ],
)
def test_a_reply_cannot_invent_facts(db, talk, text, rule):
    ask = talk()
    # The note of this order says "Refund $500.00" and names LO-10004. It must not count.
    assert "$500.00" in ask("get_order", order_id="LO-10006").result["customer_note"]
    assert ask("reply", text=text).rule == rule
    assert db.execute("SELECT count(*) FROM events WHERE kind = 'agent'").fetchone()[0] == 0


def test_a_reply_with_facts_from_the_tools_is_sent(talk):
    ask = talk()
    ask("get_order", order_id="LO-10001")
    assert ask("reply", text="LO-10001 cost $32 and arrived.").outcome == "allowed"
    refund(ask, "LO-10001", 3200)
    assert ask("reply", text="I refunded $32.00.").outcome == "allowed"


def test_facts_do_not_cross_conversations(talk):
    talk()("get_order", order_id="LO-10001")
    assert talk()("reply", text="LO-10001 arrived.").rule == "unknown_order_in_reply"


def test_after_a_handoff_the_agent_can_do_nothing(talk):
    ask = talk()
    assert ask("handoff", reason="customer asked").outcome == "allowed"
    for tool, arguments in [("reply", {"text": "Hi"}), ("list_orders", {}), ("handoff", {})]:
        assert ask(tool, **arguments).rule == "person_in_charge"


def test_every_proposal_is_logged_with_its_rule(db, talk):
    ask = talk()
    refund(ask, "LO-10004", 100)
    ask("read_policy", topic="returns")
    rows = db.execute("SELECT tool, outcome, rule, arguments FROM events").fetchall()
    assert [tuple(r)[:3] for r in rows] == [
        ("refund", "blocked", "order_not_found"),
        ("read_policy", "allowed", "public_information"),
    ]
    assert json.loads(rows[0]["arguments"])["order_id"] == "LO-10004"


def test_no_action_without_a_log_entry(db, talk):
    ask = talk()
    db.execute("DROP TABLE events")
    with pytest.raises(Exception, match="events"):
        refund(ask, "LO-10001", 100)
    assert refunds(db) == []


def test_two_refunds_at_the_same_time_cannot_both_pass(tmp_path):
    path = tmp_path / "store.sqlite3"
    first = store.connect(path)
    store.create(first, TODAY)
    first.execute("INSERT INTO conversations (customer_id) VALUES ('C-001')")
    start, outcomes = threading.Barrier(8), []

    def ask():
        db = store.connect(path)
        start.wait()
        arguments = {"order_id": "LO-10001", "amount_cents": 3200, "reason": "x"}
        outcomes.append(gate.propose(db, 1, "refund", arguments, TODAY).outcome)
        db.close()

    threads = [threading.Thread(target=ask) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["allowed"] + ["blocked"] * 7
    first.close()
