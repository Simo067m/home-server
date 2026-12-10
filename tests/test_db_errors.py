"""Database errors must propagate to the caller instead of being swallowed.

Routes rely on this: e.g. handle_add_price checks for "UNIQUE constraint"
in the exception to tell the user a price already exists.
"""
import sqlite3

import pytest

from investment_tracker.app.db import (
    add_asset,
    add_price_to_history,
    get_asset_id_by_symbol,
    get_db_connection,
)
from memberships.app.db import (
    get_db_connection as memberships_connection,
)


def test_connection_context_manager_does_not_swallow_errors(app):
    with app.app_context():
        with pytest.raises(sqlite3.OperationalError):
            with get_db_connection() as conn:
                conn.execute("SELECT * FROM table_that_does_not_exist")


def test_memberships_connection_does_not_swallow_errors(app):
    with app.app_context():
        with pytest.raises(sqlite3.OperationalError):
            with memberships_connection() as conn:
                conn.execute("SELECT * FROM table_that_does_not_exist")


def test_duplicate_price_for_same_day_raises(app):
    with app.app_context():
        add_asset("AAPL", "Apple Inc.", "Stock", "USD")
        asset_id = get_asset_id_by_symbol("AAPL")
        add_price_to_history(asset_id, "2024-01-01", 100.0)

        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            add_price_to_history(asset_id, "2024-01-01", 101.0)


def test_duplicate_asset_symbol_raises(app):
    with app.app_context():
        add_asset("AAPL", "Apple Inc.", "Stock", "USD")

        with pytest.raises(sqlite3.IntegrityError):
            add_asset("AAPL", "Apple again", "Stock", "USD")
