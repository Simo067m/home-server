"""Tests for the SQLite helper shared by all mini-apps."""
from core.db import connect, initialize

KEY = "EXAMPLE_DATABASE"
TABLE = "CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY)"
MIGRATION = "ALTER TABLE items ADD COLUMN name TEXT"


def columns(path):
    with connect(KEY, path) as conn:
        return [row["name"] for row in conn.execute("PRAGMA table_info(items)")]


def test_initialize_creates_folder_tables_and_migrations(tmp_path):
    path = str(tmp_path / "instance" / "example.db")
    initialize(KEY, path, [TABLE], migrations=[MIGRATION])
    assert columns(path) == ["id", "name"]


def test_initialize_can_run_twice(tmp_path):
    path = str(tmp_path / "example.db")
    initialize(KEY, path, [TABLE], migrations=[MIGRATION])
    initialize(KEY, path, [TABLE], migrations=[MIGRATION])
    assert columns(path) == ["id", "name"]


def test_app_config_overrides_default_path(app, tmp_path):
    default = str(tmp_path / "default.db")
    configured = tmp_path / "configured.db"
    app.config[KEY] = str(configured)
    with app.app_context():
        initialize(KEY, default, [TABLE])
    assert configured.exists()
    assert not (tmp_path / "default.db").exists()
