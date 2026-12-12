# All HTML-related routes for plants

from datetime import date

from flask import (
    Blueprint,
    abort,
    render_template,
    request,
    redirect,
    send_from_directory,
    url_for,
    flash
)

from .db import (
    get_all_plants,
    get_plant_by_id,
    add_plant,
    update_plant,
    set_plant_image,
    log_watering,
    log_feeding,
    delete_plant_by_id,
    care_status,
)
from .images import save_image, delete_image, upload_folder

# Define the blueprint
web = Blueprint('plants_web', __name__,
                template_folder='templates',
                static_folder='static')

ACTIVE_STATES = ("never", "overdue", "due", "soon")


# --- Helpers ---

def _get_plant_or_404(plant_id):
    plant = get_plant_by_id(plant_id)
    if plant is None:
        abort(404)
    return plant


def _read_form():
    """Parses and validates the add/edit form.

    Returns (data, errors). data holds the plant fields (keyword names of
    add_plant/update_plant); errors is a list of messages to show the user.
    """
    form = request.form
    errors = []

    def text(key):
        return form.get(key, "").strip()

    data = {
        "name": text("name"),
        "genus_latin": text("genus_latin"),
        "genus_english": text("genus_english") or None,
        "genus_danish": text("genus_danish") or None,
        "location": text("location") or None,
        "is_carnivorous": form.get("is_carnivorous") == "1",
        "sunlight": text("sunlight") or None,
        "notes": text("notes") or None,
    }

    if not data["name"]:
        errors.append("Name is required.")
    if not data["genus_latin"]:
        errors.append("Latin genus is required.")

    # Dates: must be real ISO dates, since the due-date maths parses them later
    for key, label, required in (("acquired_date", "Acquired date", True),
                                 ("last_watered_date", "Last watered", False),
                                 ("last_fed_date", "Last fed", False)):
        raw = text(key)
        if not raw:
            if required:
                errors.append(f"{label} is required.")
            data[key] = None
            continue
        try:
            date.fromisoformat(raw)
        except ValueError:
            errors.append(f"{label} must be a valid date.")
        data[key] = raw

    # Intervals: empty watering interval means standing water (stored as NULL)
    for key, label in (("watering_interval_days", "Watering interval"),
                       ("feeding_interval_days", "Feeding interval")):
        raw = text(key)
        if not raw:
            data[key] = None
            continue
        try:
            value = int(raw)
        except ValueError:
            errors.append(f"{label} must be a whole number of days.")
            data[key] = None
            continue
        if value < 1:
            errors.append(f"{label} must be at least 1 day.")
        data[key] = value

    # Feeding only applies to carnivorous plants
    if not data["is_carnivorous"]:
        data["feeding_interval_days"] = None
        data["last_fed_date"] = None

    return data, errors


def _render_form(plant, values, errors, status=200):
    """Renders the add/edit form. `values` pre-fill the fields."""
    return render_template("plants/form.html", plant=plant, v=values, errors=errors), status


def _form_values_from_request():
    values = request.form.to_dict()
    values["is_carnivorous"] = request.form.get("is_carnivorous") == "1"
    return values


def _back(plant_id):
    """Where one-click actions return to: the page the button was on."""
    if request.form.get("back") == "detail":
        return redirect(url_for("plants_web.detail", plant_id=plant_id))
    return redirect(url_for("plants_web.index"))


def _save_plant(plant_id=None):
    """Shared add/edit handler. plant_id=None adds, otherwise updates that plant."""
    plant = _get_plant_or_404(plant_id) if plant_id is not None else None

    data, errors = _read_form()

    photo = request.files.get("image")
    new_image = None
    if not errors and photo and photo.filename:
        try:
            new_image = save_image(photo)
        except ValueError as e:
            errors.append(str(e))

    if errors:
        return _render_form(plant, _form_values_from_request(), errors, status=400)

    try:
        if plant is None:
            plant_id = add_plant(**data, image_filename=new_image)
            flash(f"Added plant: {data['name']}.", "success")
        else:
            update_plant(plant_id, **data)
            if new_image:
                set_plant_image(plant_id, new_image)
                delete_image(plant["image_filename"])
            elif request.form.get("remove_image") == "1":
                set_plant_image(plant_id, None)
                delete_image(plant["image_filename"])
            flash(f"Updated plant: {data['name']}.", "success")
    except Exception as e:
        delete_image(new_image)  # don't leave an orphaned upload behind
        return _render_form(plant, _form_values_from_request(), [f"Error: {e}"], status=500)

    return redirect(url_for("plants_web.detail", plant_id=plant_id))


# --- Pages ---

@web.route("/")
def index():
    """Homepage for plants: a summary of what needs care, then a card per plant."""
    try:
        plants = get_all_plants()
    except Exception as e:
        flash(f"Error: {e}", "error")
        plants = []

    cards = [{"plant": plant, "care": care_status(plant)} for plant in plants]

    needs_water = [c for c in cards if c["care"]["water"]["state"] in ACTIVE_STATES]
    needs_feeding = [c for c in cards if c["care"]["feed"] and c["care"]["feed"]["state"] in ACTIVE_STATES]

    return render_template("plants/index.html",
                           cards=cards,
                           needs_water=needs_water,
                           needs_feeding=needs_feeding)


@web.route("/new")
def new_plant():
    return _render_form(None, {"acquired_date": date.today().isoformat()}, [])


@web.route("/<int:plant_id>")
def detail(plant_id):
    """Wiki-style article page for one plant."""
    plant = _get_plant_or_404(plant_id)
    return render_template("plants/detail.html", plant=plant, care=care_status(plant))


@web.route("/<int:plant_id>/edit")
def edit_plant(plant_id):
    plant = _get_plant_or_404(plant_id)
    values = dict(plant)
    values["is_carnivorous"] = bool(plant["is_carnivorous"])
    return _render_form(plant, values, [])


@web.route("/image/<path:filename>")
def image(filename):
    """Serves a stored plant photo. send_from_directory rejects path traversal."""
    return send_from_directory(upload_folder(), filename, max_age=7 * 24 * 3600)


# --- Actions ---

@web.route("/add", methods=["POST"])
def handle_add_plant():
    return _save_plant()


@web.route("/edit/<int:plant_id>", methods=["POST"])
def handle_edit_plant(plant_id):
    return _save_plant(plant_id)


@web.route("/water/<int:plant_id>", methods=["POST"])
def handle_log_watering(plant_id):
    """One-click watering logger: sets last_watered_date to today."""
    plant = _get_plant_or_404(plant_id)
    try:
        log_watering(plant_id)
        flash(f"Watered {plant['name']} today.", "success")
    except Exception as e:
        flash(f"Error logging watering: {e}", "error")

    return _back(plant_id)


@web.route("/feed/<int:plant_id>", methods=["POST"])
def handle_log_feeding(plant_id):
    """One-click feeding logger: sets last_fed_date to today."""
    plant = _get_plant_or_404(plant_id)
    try:
        log_feeding(plant_id)
        flash(f"Fed {plant['name']} today.", "success")
    except Exception as e:
        flash(f"Error logging feeding: {e}", "error")

    return _back(plant_id)


@web.route("/delete/<int:plant_id>", methods=["POST"])
def handle_delete_plant(plant_id):
    plant = _get_plant_or_404(plant_id)
    try:
        delete_plant_by_id(plant_id)
        delete_image(plant["image_filename"])
        flash("Plant removed.", "success")
    except Exception as e:
        flash(f"Error deleting plant: {e}", "error")

    return redirect(url_for("plants_web.index"))
