import io
import os

import pytest

from plants.app.db import add_plant, get_all_plants, get_plant_by_id
from plants.app.images import upload_folder

# Smallest bytes that look like each supported image type
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
GIF = b"GIF89a" + b"\x00" * 32
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 32

BASE_FORM = {
    "name": "Venus",
    "genus_latin": "Dionaea",
    "acquired_date": "2024-03-01",
}


def post_plant(client, url="/plants/add", image=None, **overrides):
    data = {**BASE_FORM, **overrides}
    if image is not None:
        data["image"] = image
    return client.post(url, data=data, content_type="multipart/form-data")


def make_plant(app, **kwargs):
    kwargs.setdefault("name", "Fern")
    kwargs.setdefault("genus_latin", "Nephrolepis")
    kwargs.setdefault("acquired_date", "2024-01-01")
    with app.app_context():
        return add_plant(
            kwargs.pop("name"), kwargs.pop("genus_latin"),
            kwargs.pop("genus_english", None), kwargs.pop("genus_danish", None),
            kwargs.pop("location", None), kwargs.pop("acquired_date"),
            kwargs.pop("is_carnivorous", False), **kwargs,
        )


def uploaded_files(app):
    with app.app_context():
        return os.listdir(upload_folder())


# --- Pages ---

def test_index_empty_state(client):
    response = client.get("/plants/")
    assert response.status_code == 200
    assert "No plants yet" in response.get_data(as_text=True)


def test_index_shows_cards_with_name_and_latin(app, client):
    make_plant(app, name="Venus", genus_latin="Dionaea")

    html = client.get("/plants/").get_data(as_text=True)

    assert "Venus" in html
    assert "Dionaea" in html
    assert 'class="plant-card"' in html


def test_index_card_shows_photo_when_present(app, client):
    plant_id = make_plant(app, image_filename="photo.png")

    html = client.get("/plants/").get_data(as_text=True)

    assert f'src="/plants/image/photo.png"' in html
    assert plant_id


def test_index_summary_lists_plants_needing_care(app, client):
    make_plant(app, name="Thirsty", watering_interval_days=3)  # never watered

    html = client.get("/plants/").get_data(as_text=True)

    assert "Needs attention" in html
    assert "Never watered" in html


def test_index_has_no_summary_when_nothing_is_due(app, client):
    make_plant(app, name="Bog", watering_interval_days=None)

    html = client.get("/plants/").get_data(as_text=True)

    assert "Needs attention" not in html
    assert "Standing water" in html


def test_nav_highlights_plants_tab(client):
    html = client.get("/plants/new").get_data(as_text=True)
    assert 'href="/plants/new" class="active"' in html


def test_detail_page_is_article_with_infobox(app, client):
    plant_id = make_plant(app, name="Venus", genus_latin="Dionaea", genus_danish="Venus-fluefanger",
                          notes="Needs rain water", is_carnivorous=True,
                          feeding_interval_days=14, watering_interval_days=None)

    response = client.get(f"/plants/{plant_id}")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "plant-infobox" in html
    assert "<em>Dionaea</em>" in html
    assert "Venus-fluefanger" in html
    assert "Needs rain water" in html
    assert "Needs constant standing water" in html
    assert "Feed now" in html


def test_unknown_plant_is_404(client):
    assert client.get("/plants/999").status_code == 404
    assert client.get("/plants/999/edit").status_code == 404
    assert client.post("/plants/water/999").status_code == 404
    assert client.post("/plants/delete/999").status_code == 404


# --- Add ---

def test_add_plant_redirects_to_detail(app, client):
    response = post_plant(client, watering_interval_days="7", is_carnivorous="1",
                          feeding_interval_days="14")

    assert response.status_code == 302
    with app.app_context():
        plant = get_all_plants()[0]
    assert response.headers["Location"].endswith(f"/plants/{plant['id']}")
    assert plant["watering_interval_days"] == 7
    assert plant["is_carnivorous"] == 1
    assert plant["feeding_interval_days"] == 14


def test_non_carnivore_discards_feeding_fields(app, client):
    post_plant(client, feeding_interval_days="14", last_fed_date="2024-01-01")

    with app.app_context():
        plant = get_all_plants()[0]
    assert plant["feeding_interval_days"] is None
    assert plant["last_fed_date"] is None


def test_empty_watering_interval_means_standing_water(app, client):
    post_plant(client, watering_interval_days="")

    with app.app_context():
        assert get_all_plants()[0]["watering_interval_days"] is None


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"name": ""}, "Name is required"),
        ({"genus_latin": "  "}, "Latin genus is required"),
        ({"acquired_date": ""}, "Acquired date is required"),
        ({"acquired_date": "not-a-date"}, "Acquired date must be a valid date"),
        ({"last_watered_date": "2024-13-45"}, "Last watered must be a valid date"),
        ({"watering_interval_days": "abc"}, "Watering interval must be a whole number"),
        ({"watering_interval_days": "0"}, "Watering interval must be at least 1"),
        ({"watering_interval_days": "-3"}, "Watering interval must be at least 1"),
    ],
)
def test_invalid_form_is_rejected_and_keeps_input(app, client, overrides, message):
    response = post_plant(client, **overrides)

    assert response.status_code == 400
    assert message in response.get_data(as_text=True)
    with app.app_context():
        assert get_all_plants() == []


def test_failed_validation_refills_the_form(client):
    html = post_plant(client, name="Keep me", genus_latin="").get_data(as_text=True)
    assert 'value="Keep me"' in html


def test_missing_fields_do_not_crash(client):
    response = client.post("/plants/add", data={})
    assert response.status_code == 400


# --- Photos ---

@pytest.mark.parametrize("content, extension", [(PNG, ".png"), (JPEG, ".jpg"), (GIF, ".gif"), (WEBP, ".webp")])
def test_upload_valid_photo(app, client, content, extension):
    post_plant(client, image=(io.BytesIO(content), "whatever.bin"))

    with app.app_context():
        filename = get_all_plants()[0]["image_filename"]
    assert filename.endswith(extension)
    assert filename in uploaded_files(app)

    served = client.get(f"/plants/image/{filename}")
    assert served.status_code == 200
    assert served.data == content


def test_upload_rejects_non_image_even_with_image_name(app, client):
    response = post_plant(client, image=(io.BytesIO(b"<script>alert(1)</script>"), "evil.png"))

    assert response.status_code == 400
    assert "must be a JPEG, PNG, GIF or WebP" in response.get_data(as_text=True)
    assert uploaded_files(app) == []
    with app.app_context():
        assert get_all_plants() == []


def test_upload_rejects_svg(app, client):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
    assert post_plant(client, image=(io.BytesIO(svg), "x.svg")).status_code == 400


def test_upload_rejects_oversized_photo(app, client, monkeypatch):
    monkeypatch.setattr("plants.app.images.MAX_IMAGE_BYTES", 16)

    response = post_plant(client, image=(io.BytesIO(PNG), "big.png"))

    assert response.status_code == 400
    assert "larger than" in response.get_data(as_text=True)
    assert uploaded_files(app) == []


def test_form_without_photo_is_fine(app, client):
    post_plant(client, image=(io.BytesIO(b""), ""))
    with app.app_context():
        assert get_all_plants()[0]["image_filename"] is None


def test_image_route_blocks_path_traversal(client):
    assert client.get("/plants/image/../plants.db").status_code == 404
    assert client.get("/plants/image/%2e%2e/%2e%2e/config.py").status_code == 404


def test_missing_image_is_404(client):
    assert client.get("/plants/image/nope.png").status_code == 404


# --- Edit ---

def test_edit_form_is_prefilled(app, client):
    plant_id = make_plant(app, name="Venus", location="Window")

    html = client.get(f"/plants/{plant_id}/edit").get_data(as_text=True)

    assert 'value="Venus"' in html
    assert 'value="Window"' in html
    assert f'action="/plants/edit/{plant_id}"' in html


def test_edit_updates_fields_and_keeps_photo(app, client):
    plant_id = make_plant(app, image_filename="keep.png")

    response = post_plant(client, f"/plants/edit/{plant_id}", name="Renamed")

    assert response.status_code == 302
    with app.app_context():
        plant = get_plant_by_id(plant_id)
    assert plant["name"] == "Renamed"
    assert plant["image_filename"] == "keep.png"


def test_edit_replacing_photo_deletes_old_file(app, client):
    post_plant(client, image=(io.BytesIO(PNG), "a.png"))
    with app.app_context():
        plant = get_all_plants()[0]
    old = plant["image_filename"]

    post_plant(client, f"/plants/edit/{plant['id']}", image=(io.BytesIO(JPEG), "b.jpg"))

    with app.app_context():
        new = get_plant_by_id(plant["id"])["image_filename"]
    assert new != old and new.endswith(".jpg")
    assert uploaded_files(app) == [new]


def test_edit_can_remove_photo(app, client):
    post_plant(client, image=(io.BytesIO(PNG), "a.png"))
    with app.app_context():
        plant_id = get_all_plants()[0]["id"]

    post_plant(client, f"/plants/edit/{plant_id}", remove_image="1")

    with app.app_context():
        assert get_plant_by_id(plant_id)["image_filename"] is None
    assert uploaded_files(app) == []


def test_edit_validation_error_keeps_existing_data(app, client):
    plant_id = make_plant(app, name="Original")

    response = post_plant(client, f"/plants/edit/{plant_id}", name="")

    assert response.status_code == 400
    with app.app_context():
        assert get_plant_by_id(plant_id)["name"] == "Original"


# --- One-click actions ---

def test_water_button_logs_today_and_returns_to_index(app, client):
    plant_id = make_plant(app, watering_interval_days=3)

    response = client.post(f"/plants/water/{plant_id}")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/plants/")
    with app.app_context():
        assert get_plant_by_id(plant_id)["last_watered_date"] is not None


def test_action_returns_to_detail_page_when_asked(app, client):
    plant_id = make_plant(app, is_carnivorous=True, feeding_interval_days=14)

    response = client.post(f"/plants/feed/{plant_id}", data={"back": "detail"})

    assert response.headers["Location"].endswith(f"/plants/{plant_id}")
    with app.app_context():
        assert get_plant_by_id(plant_id)["last_fed_date"] is not None


def test_back_parameter_cannot_redirect_elsewhere(app, client):
    plant_id = make_plant(app)

    response = client.post(f"/plants/water/{plant_id}", data={"back": "https://evil.example"})

    assert response.headers["Location"].endswith("/plants/")


def test_delete_removes_plant_and_photo(app, client):
    post_plant(client, image=(io.BytesIO(PNG), "a.png"))
    with app.app_context():
        plant_id = get_all_plants()[0]["id"]

    response = client.post(f"/plants/delete/{plant_id}")

    assert response.status_code == 302
    with app.app_context():
        assert get_plant_by_id(plant_id) is None
    assert uploaded_files(app) == []


def test_portal_home_links_to_plants(client):
    assert 'href="/plants/"' in client.get("/").get_data(as_text=True)


def test_card_has_same_photo_box_with_and_without_photo(app, client):
    """The photo is optional, and a card without one keeps the same structure/size."""
    make_plant(app, name="With", image_filename="photo.png")
    make_plant(app, name="Without")

    html = client.get("/plants/").get_data(as_text=True)

    assert html.count('class="plant-photo"') == 2
    assert html.count("<img ") == 1
    assert html.count('class="plant-placeholder"') == 1
