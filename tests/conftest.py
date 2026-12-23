from datetime import date

import pytest

from app import store

TODAY = date(2026, 12, 23)


@pytest.fixture
def db():
    connection = store.connect(":memory:")
    store.create(connection, TODAY)
    yield connection
    connection.close()
