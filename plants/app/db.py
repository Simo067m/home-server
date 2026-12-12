import sqlite3
import os

from contextlib import contextmanager
from datetime import date, timedelta
from flask import current_app, has_app_context

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)
INSTANCE_FOLDER = os.path.join(PROJECT_ROOT, "instance")
DB_FILE = os.path.join(INSTANCE_FOLDER, "plants.db")

CREATE_PLANTS_TABLE = """
CREATE TABLE IF NOT EXISTS plants (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    name                    TEXT    NOT NULL,
    genus_latin             TEXT    NOT NULL,
    genus_english           TEXT,
    genus_danish            TEXT,
    location                TEXT,
    acquired_date           TEXT    NOT NULL,
    is_carnivorous          INTEGER NOT NULL DEFAULT 0,
    watering_interval_days  INTEGER,
    last_watered_date       TEXT,
    feeding_interval_days   INTEGER,
    last_fed_date           TEXT,
    sunlight                TEXT,
    notes                   TEXT,
    image_filename          TEXT
);
"""

# watering_interval_days is nullable:
#   INTEGER  → water on a schedule (reminder fires when due)
#   NULL     → constant/standing water (no schedule reminder; displayed separately in UI)
#
# feeding_interval_days / last_fed_date are only meaningful when is_carnivorous = 1.
# They are stored unconditionally to keep the schema flat, but are only
# populated and displayed for carnivorous plants.


@contextmanager
def get_db_connection():
    """Creates a connection to the plants database.
    Uses context manager to ensure proper closing of connection.
    Usage:
        with get_db_connection() as conn:
            cursor = conn.cursor()
    """

    # Errors are NOT caught here: a try/except around `yield` would swallow any
    # exception raised in the caller's `with` block, hiding failed queries.
    conn = None
    try:
        db_path = current_app.config.get("PLANTS_DATABASE", DB_FILE) if has_app_context() else DB_FILE
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row

        yield conn

    finally:
        if conn:
            conn.close()


def initialize_database():
    """Creates the database file and tables.
    Checks if tables already exist.

    Skips instance folder creation when using an in-memory database,
    since ':memory:' is not a real file path.
    """

    db_path = current_app.config.get("PLANTS_DATABASE", DB_FILE) if has_app_context() else DB_FILE

    if db_path != ":memory:":
        if not os.path.exists(INSTANCE_FOLDER):
            os.makedirs(INSTANCE_FOLDER)
            print(f"Created instance folder at {INSTANCE_FOLDER}.")

    try:
        with get_db_connection() as conn:
            print(f"Checking database at: {db_path}")
            cursor = conn.cursor()
            cursor.execute(CREATE_PLANTS_TABLE)

            # Lightweight migration for databases created before photos existed.
            # Raises OperationalError ("duplicate column") when already migrated.
            try:
                cursor.execute("ALTER TABLE plants ADD COLUMN image_filename TEXT")
            except sqlite3.OperationalError:
                pass

            conn.commit()
            print("Database tables verified/created successfully.")

    except sqlite3.Error as e:
        print(f"Database initialization failed: {e}")


# --- CREATE ---

def add_plant(name: str, genus_latin: str, genus_english: str, genus_danish: str,
              location: str, acquired_date: str, is_carnivorous: bool,
              watering_interval_days: int = None, last_watered_date: str = None,
              feeding_interval_days: int = None, last_fed_date: str = None,
              sunlight: str = None, notes: str = None,
              image_filename: str = None):
    """Adds a plant to the plants table and returns its new ID.

    watering_interval_days=None means the plant requires constant/standing water.
    feeding_interval_days and last_fed_date are only meaningful for carnivorous plants.
    """

    INSERT_PLANT = """
    INSERT INTO plants (name, genus_latin, genus_english, genus_danish,
    location, acquired_date, is_carnivorous,
    watering_interval_days, last_watered_date,
    feeding_interval_days, last_fed_date,
    sunlight, notes, image_filename)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
    """

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            parameters = (name, genus_latin, genus_english, genus_danish,
                          location, acquired_date, int(is_carnivorous),
                          watering_interval_days, last_watered_date,
                          feeding_interval_days, last_fed_date,
                          sunlight, notes, image_filename)
            cursor.execute(INSERT_PLANT, parameters)
            conn.commit()
            print(f"Added plant: {name} ({genus_latin})")
            return cursor.lastrowid

    except sqlite3.Error as e:
        print(f"An error occurred in add_plant: {e}")
        raise


# --- READ ---

def get_all_plants():
    """Read all plants, ordered alphabetically by name."""

    SELECT_ALL = """
    SELECT * FROM plants
    ORDER BY name ASC;
    """

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(SELECT_ALL)
            return cursor.fetchall()

    except sqlite3.Error as e:
        print(f"An error occurred in get_all_plants: {e}")
        return []


def get_plant_by_id(plant_id: int):
    """Read a single plant by its ID."""

    SELECT_BY_ID = """
    SELECT * FROM plants
    WHERE id = ?;
    """

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(SELECT_BY_ID, (plant_id,))
            return cursor.fetchone()

    except sqlite3.Error as e:
        print(f"An error occurred in get_plant_by_id: {e}")
        return None


def get_plants_needing_water(days_ahead: int = 2):
    """Returns scheduled-watering plants that are overdue or due within the next N days.

    Plants with watering_interval_days = NULL are constant-water plants and are
    excluded from this list entirely — they have no watering schedule to remind about.
    Plants with no last_watered_date (but a defined interval) are always included,
    as they have never been watered.

    Each result is enriched with a days_until integer:
        negative → overdue by that many days
        0        → due today
        positive → due in that many days
    Results are sorted most-overdue first.
    """

    today = date.today()
    cutoff = today + timedelta(days=days_ahead)
    plants = get_all_plants()

    needs_water = []
    for plant in plants:
        # Skip constant-water plants — they have no schedule
        if plant["watering_interval_days"] is None:
            continue

        last_watered = plant["last_watered_date"]

        # Has an interval but has never been watered — always flag it
        if not last_watered:
            needs_water.append({"plant": plant, "days_until": None})
            continue

        next_watered = date.fromisoformat(last_watered) + timedelta(days=plant["watering_interval_days"])
        days_until = (next_watered - today).days

        if next_watered <= cutoff:
            needs_water.append({"plant": plant, "days_until": days_until})

    # Sort: never-watered first, then most-overdue, then soonest due
    needs_water.sort(key=lambda x: x["days_until"] if x["days_until"] is not None else -999)
    return needs_water


def get_plants_needing_feeding(days_ahead: int = 2):
    """Returns carnivorous plants that are overdue for feeding or due within the next N days.

    Only plants where is_carnivorous = 1 and feeding_interval_days IS NOT NULL
    are considered. Plants with no last_fed_date are always included.

    Each result is enriched with a days_until integer (same semantics as
    get_plants_needing_water). Results are sorted most-overdue first.
    """

    today = date.today()
    cutoff = today + timedelta(days=days_ahead)
    plants = get_all_plants()

    needs_feeding = []
    for plant in plants:
        # Only process carnivorous plants with a defined feeding schedule
        if not plant["is_carnivorous"] or plant["feeding_interval_days"] is None:
            continue

        last_fed = plant["last_fed_date"]

        # Defined feeding interval but never fed — always flag it
        if not last_fed:
            needs_feeding.append({"plant": plant, "days_until": None})
            continue

        next_feeding = date.fromisoformat(last_fed) + timedelta(days=plant["feeding_interval_days"])
        days_until = (next_feeding - today).days

        if next_feeding <= cutoff:
            needs_feeding.append({"plant": plant, "days_until": days_until})

    needs_feeding.sort(key=lambda x: x["days_until"] if x["days_until"] is not None else -999)
    return needs_feeding


def get_constant_water_plants():
    """Returns all plants that require constant/standing water
    (i.e. watering_interval_days IS NULL). Used by the UI to display
    these separately from scheduled-watering plants.
    """

    SELECT_CONSTANT = """
    SELECT * FROM plants
    WHERE watering_interval_days IS NULL
    ORDER BY name ASC;
    """

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(SELECT_CONSTANT)
            return cursor.fetchall()

    except sqlite3.Error as e:
        print(f"An error occurred in get_constant_water_plants: {e}")
        return []


def _due_state(last_iso, interval_days, today, soon_days):
    """Describes one care task (watering or feeding) as a small dict.

    state: "never" (no last date yet), "overdue", "due" (today), "soon"
           (within soon_days) or "ok".
    days_until: negative when overdue, None when never done.
    next_date: ISO date of the next task, None when never done.
    """

    if not last_iso:
        return {"state": "never", "days_until": None, "next_date": None}

    next_date = date.fromisoformat(last_iso) + timedelta(days=interval_days)
    days_until = (next_date - today).days

    if days_until < 0:
        state = "overdue"
    elif days_until == 0:
        state = "due"
    elif days_until <= soon_days:
        state = "soon"
    else:
        state = "ok"

    return {"state": state, "days_until": days_until, "next_date": next_date.isoformat()}


def care_status(plant, soon_days: int = 2):
    """Watering and feeding status of one plant, for the UI.

    Returns {"water": ..., "feed": ...}. Each value is None when the task does
    not apply (feeding for non-carnivores or without an interval), or a dict as
    described in _due_state. Standing-water plants get {"state": "standing"}.
    """

    today = date.today()

    if plant["watering_interval_days"] is None:
        water = {"state": "standing", "days_until": None, "next_date": None}
    else:
        water = _due_state(plant["last_watered_date"], plant["watering_interval_days"],
                           today, soon_days)

    feed = None
    if plant["is_carnivorous"] and plant["feeding_interval_days"] is not None:
        feed = _due_state(plant["last_fed_date"], plant["feeding_interval_days"],
                          today, soon_days)

    return {"water": water, "feed": feed}


# --- UPDATE ---

def update_plant(plant_id: int, name: str, genus_latin: str, genus_english: str,
                 genus_danish: str, location: str, acquired_date: str,
                 is_carnivorous: bool, watering_interval_days: int = None,
                 last_watered_date: str = None, feeding_interval_days: int = None,
                 last_fed_date: str = None, sunlight: str = None, notes: str = None):
    """Updates all fields of an existing plant by ID."""

    UPDATE_PLANT = """
    UPDATE plants
    SET name = ?, genus_latin = ?, genus_english = ?, genus_danish = ?,
        location = ?, acquired_date = ?, is_carnivorous = ?,
        watering_interval_days = ?, last_watered_date = ?,
        feeding_interval_days = ?, last_fed_date = ?,
        sunlight = ?, notes = ?
    WHERE id = ?;
    """

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            parameters = (name, genus_latin, genus_english, genus_danish,
                          location, acquired_date, int(is_carnivorous),
                          watering_interval_days, last_watered_date,
                          feeding_interval_days, last_fed_date,
                          sunlight, notes, plant_id)
            cursor.execute(UPDATE_PLANT, parameters)
            conn.commit()
            print(f"Updated plant ID {plant_id}.")

    except sqlite3.Error as e:
        print(f"An error occurred in update_plant: {e}")
        raise e


def set_plant_image(plant_id: int, image_filename):
    """Sets (or clears, with None) the stored photo filename of a plant."""

    try:
        with get_db_connection() as conn:
            conn.execute("UPDATE plants SET image_filename = ? WHERE id = ?;",
                         (image_filename, plant_id))
            conn.commit()

    except sqlite3.Error as e:
        print(f"An error occurred in set_plant_image: {e}")
        raise


def log_watering(plant_id: int, watered_date: str = None):
    """Records a watering event by setting last_watered_date to today (or a given date)."""

    watered_on = watered_date or date.today().isoformat()

    LOG_WATERING = """
    UPDATE plants
    SET last_watered_date = ?
    WHERE id = ?;
    """

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(LOG_WATERING, (watered_on, plant_id))
            conn.commit()
            print(f"Logged watering for plant ID {plant_id} on {watered_on}.")

    except sqlite3.Error as e:
        print(f"An error occurred in log_watering: {e}")
        raise e


def log_feeding(plant_id: int, fed_date: str = None):
    """Records a feeding event by setting last_fed_date to today (or a given date).
    Should only be called for carnivorous plants, but is not enforced at the DB layer.
    """

    fed_on = fed_date or date.today().isoformat()

    LOG_FEEDING = """
    UPDATE plants
    SET last_fed_date = ?
    WHERE id = ?;
    """

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(LOG_FEEDING, (fed_on, plant_id))
            conn.commit()
            print(f"Logged feeding for plant ID {plant_id} on {fed_on}.")

    except sqlite3.Error as e:
        print(f"An error occurred in log_feeding: {e}")
        raise e


# --- DELETE ---

def delete_plant_by_id(plant_id: int):
    """Deletes a plant by its ID."""

    DELETE_PLANT = "DELETE FROM plants WHERE id = ?;"

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(DELETE_PLANT, (plant_id,))
            conn.commit()
            print(f"Deleted plant ID {plant_id}.")

    except sqlite3.Error as e:
        print(f"An error occurred in delete_plant_by_id: {e}")
        raise
        raise e