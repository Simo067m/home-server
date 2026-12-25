"""SQLite plumbing shared by all mini-apps."""
import os
import sqlite3
from contextlib import contextmanager

from flask import current_app, has_app_context


def _path(config_key, default_path):
    if has_app_context():
        return current_app.config.get(config_key, default_path)
    return default_path


@contextmanager
def connect(config_key, default_path):
    # No `except` around yield: the caller's errors must propagate.
    conn = sqlite3.connect(_path(config_key, default_path))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def initialize(config_key, default_path, tables, migrations=()):
    db_path = _path(config_key, default_path)
    if db_path != ":memory:":
        os.makedirs(os.path.dirname(default_path), exist_ok=True)

    try:
        with connect(config_key, default_path) as conn:
            for statement in tables:
                conn.execute(statement)
            for statement in migrations:
                try:
                    conn.execute(statement)
                except sqlite3.OperationalError:
                    pass  # already applied
            conn.commit()
    except sqlite3.Error as e:
        print(f"Database initialization failed: {e}")
