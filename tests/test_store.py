import sqlite3

import pytest

from app.store import money


def test_delivery_dates_follow_today(db):
    row = db.execute("SELECT delivered_on FROM orders WHERE id = 'LO-10001'").fetchone()
    assert row["delivered_on"] == "2026-12-18"


def test_every_order_has_a_customer(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO orders VALUES ('LO-1', 'C-999', 'x', 1, 'shipped', NULL, '')")


def test_money():
    assert money(123456) == "$1,234.56"
