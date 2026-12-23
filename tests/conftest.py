from datetime import date

import pytest

from app import gate, store

TODAY = date(2026, 12, 23)


@pytest.fixture
def db():
    connection = store.connect(":memory:")
    store.create(connection, TODAY)
    yield connection
    connection.close()


@pytest.fixture
def talk(db):
    """Open a conversation and return a function that proposes actions in it."""

    def open_for(customer_id="C-001"):
        number = db.execute(
            "INSERT INTO conversations (customer_id) VALUES (?)", (customer_id,)
        ).lastrowid
        return lambda tool, **arguments: gate.propose(db, number, tool, arguments, TODAY)

    return open_for
