import sqlite3
from datetime import date, timedelta

import pytest

from plants.app import db
from plants.app.db import (
    add_plant,
    care_status,
    delete_plant_by_id,
    get_all_plants,
    get_constant_water_plants,
    get_db_connection,
    get_plant_by_id,
    get_plants_needing_feeding,
    get_plants_needing_water,
    initialize_database,
    log_feeding,
    log_watering,
    set_plant_image,
    update_plant,
)


def days_ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


def _add(name="Fern", genus="Nephrolepis", **kwargs):
    kwargs.setdefault("genus_english", None)
    kwargs.setdefault("genus_danish", None)
    kwargs.setdefault("location", None)
    kwargs.setdefault("acquired_date", "2024-01-01")
    kwargs.setdefault("is_carnivorous", False)
    return add_plant(name, genus, **kwargs)


def test_add_and_read_plant(app):
    with app.app_context():
        plant_id = _add(watering_interval_days=7, notes="Likes humidity")
        plant = get_plant_by_id(plant_id)

    assert plant["name"] == "Fern"
    assert plant["genus_latin"] == "Nephrolepis"
    assert plant["watering_interval_days"] == 7
    assert plant["notes"] == "Likes humidity"
    assert plant["image_filename"] is None


def test_get_all_plants_is_sorted_by_name(app):
    with app.app_context():
        _add("Zebra plant")
        _add("Aloe")
        names = [p["name"] for p in get_all_plants()]

    assert names == ["Aloe", "Zebra plant"]


def test_update_plant_keeps_image(app):
    with app.app_context():
        plant_id = _add()
        set_plant_image(plant_id, "abc.png")
        update_plant(plant_id, "Renamed", "Nephrolepis", None, None, "Kitchen",
                     "2024-01-01", False, watering_interval_days=5)
        plant = get_plant_by_id(plant_id)

    assert plant["name"] == "Renamed"
    assert plant["location"] == "Kitchen"
    assert plant["image_filename"] == "abc.png"


def test_set_plant_image_can_clear(app):
    with app.app_context():
        plant_id = _add(image_filename="x.jpg")
        set_plant_image(plant_id, None)
        assert get_plant_by_id(plant_id)["image_filename"] is None


def test_delete_plant(app):
    with app.app_context():
        plant_id = _add()
        delete_plant_by_id(plant_id)
        assert get_plant_by_id(plant_id) is None


def test_log_watering_and_feeding_set_dates(app):
    with app.app_context():
        plant_id = _add(is_carnivorous=True, watering_interval_days=3, feeding_interval_days=14)
        log_watering(plant_id)
        log_feeding(plant_id, "2024-05-05")
        plant = get_plant_by_id(plant_id)

    assert plant["last_watered_date"] == date.today().isoformat()
    assert plant["last_fed_date"] == "2024-05-05"


def test_constant_water_plants_are_separate_from_scheduled(app):
    with app.app_context():
        _add("Bog plant", watering_interval_days=None)
        _add("Fern", watering_interval_days=7, last_watered_date=days_ago(30))

        assert [p["name"] for p in get_constant_water_plants()] == ["Bog plant"]
        assert [i["plant"]["name"] for i in get_plants_needing_water()] == ["Fern"]


def test_needing_water_sorted_never_then_most_overdue(app):
    with app.app_context():
        _add("Recent", watering_interval_days=10, last_watered_date=days_ago(9))   # due in 1 day
        _add("Late", watering_interval_days=3, last_watered_date=days_ago(10))     # 7 days overdue
        _add("Never", watering_interval_days=3)                                    # never watered
        _add("Fine", watering_interval_days=30, last_watered_date=days_ago(1))     # not due

        result = get_plants_needing_water(days_ahead=2)

    assert [i["plant"]["name"] for i in result] == ["Never", "Late", "Recent"]
    assert result[0]["days_until"] is None
    assert result[1]["days_until"] == -7


def test_needing_feeding_only_includes_carnivores_with_interval(app):
    with app.app_context():
        _add("Venus flytrap", is_carnivorous=True, feeding_interval_days=14, last_fed_date=days_ago(20))
        _add("Sundew", is_carnivorous=True)                                  # no interval
        _add("Fern", feeding_interval_days=14, last_fed_date=days_ago(20))   # not carnivorous

        names = [i["plant"]["name"] for i in get_plants_needing_feeding()]

    assert names == ["Venus flytrap"]


@pytest.mark.parametrize(
    "interval, last_days_ago, state, days_until",
    [
        (7, None, "never", None),
        (7, 10, "overdue", -3),
        (7, 7, "due", 0),
        (7, 6, "soon", 1),
        (7, 0, "ok", 7),
    ],
)
def test_care_status_water_states(app, interval, last_days_ago, state, days_until):
    with app.app_context():
        last = days_ago(last_days_ago) if last_days_ago is not None else None
        plant = get_plant_by_id(_add(watering_interval_days=interval, last_watered_date=last))
        water = care_status(plant)["water"]

    assert water["state"] == state
    assert water["days_until"] == days_until


def test_care_status_standing_water_and_no_feeding(app):
    with app.app_context():
        plant = get_plant_by_id(_add(watering_interval_days=None))
        status = care_status(plant)

    assert status["water"]["state"] == "standing"
    assert status["feed"] is None


def test_init_migrates_database_without_image_column(app):
    """Databases created before photos existed get the column added."""
    with app.app_context():
        with get_db_connection() as conn:
            conn.execute("DROP TABLE plants")
            conn.execute(
                "CREATE TABLE plants (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
                "genus_latin TEXT NOT NULL, genus_english TEXT, genus_danish TEXT, location TEXT, "
                "acquired_date TEXT NOT NULL, is_carnivorous INTEGER NOT NULL DEFAULT 0, "
                "watering_interval_days INTEGER, last_watered_date TEXT, feeding_interval_days INTEGER, "
                "last_fed_date TEXT, sunlight TEXT, notes TEXT)"
            )
            conn.execute("INSERT INTO plants (name, genus_latin, acquired_date) VALUES ('Old', 'Ficus', '2020-01-01')")
            conn.commit()

        initialize_database()
        initialize_database()  # running twice must not fail

        plant = get_all_plants()[0]

    assert plant["name"] == "Old"
    assert plant["image_filename"] is None


def test_plants_connection_does_not_swallow_errors(app):
    with app.app_context():
        with pytest.raises(sqlite3.OperationalError):
            with get_db_connection() as conn:
                conn.execute("SELECT * FROM table_that_does_not_exist")


def test_write_errors_propagate(app):
    with app.app_context():
        with pytest.raises(sqlite3.Error):
            add_plant(None, "Genus", None, None, None, "2024-01-01", False)  # name is NOT NULL
        with pytest.raises(sqlite3.Error):
            with get_db_connection() as conn:
                conn.execute("DROP TABLE plants")
                conn.commit()
            delete_plant_by_id(1)
