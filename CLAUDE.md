# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

A Flask "home server" portal meant to run on a Raspberry Pi. One Flask app (`run.py`) hosts several mini-apps, each a blueprint with its own SQLite database. Python 3.10, Poetry (`package-mode = false`), Gunicorn in production.

## Purpose and direction

- Personal home dashboard for a single user, running on a Raspberry Pi or other home server. LAN-only today; the goal is to make it reachable over the web later.
- Long-term vision: a screen at home showing the app to help keep track of life (finance, plants, health, and whatever else gets added). Expect new mini-apps over time; `health_tracker/` is a placeholder for the next one.
- This is also a learning project. The owner wants to build authentication and other "real" features themselves to practice, so explain trade-offs and design choices rather than only dropping in code. Frameworks and libraries are fine when they fit.
- Because the app will eventually face the internet, treat security as a requirement: there is currently no authentication, and finance data is exposed to anyone who can reach the server.

## Workflow

- Agile, small increments. Work on a feature branch (`feat/...`, `fix/...`) and merge through a PR to `main`. Do not commit directly to `main`.
- Tests must pass (`poetry run pytest tests/ -v`) before a PR is opened. Add or update tests with each change.
- Development happens on both Linux (main) and Windows. Avoid OS-specific scripts or paths; use `os.path`/`pathlib`. Production runs in Docker on Linux.

## Commands

```bash
poetry install                      # install deps (incl. pytest)
cp config.example.py config.py      # required before the app/tests import; gitignored
python run.py                       # dev server, debug, port 5000
poetry run pytest tests/ -v         # all tests
poetry run pytest tests/test_memberships_db.py::test_name -v   # single test
docker compose up -d --build        # production (gunicorn -w 2 run:app); update with `git pull` first
```

There is no linter configured. CI (`.github/workflows/tests.yml`) writes a dummy `config.py` and runs pytest.

## Architecture

- **`run.py`** – `create_app(config_object=None)` factory. It registers all blueprints, then calls each module's `initialize_database()`. With no argument it loads `config.py` (`FLASK_SECRET`, `EXCHANGE_RATE_API_KEY`) and sets each `*_DATABASE` config key to the module's `DB_FILE`. A module-level `app = create_app()` is created at import time for Gunicorn; set `RUN_SKIP_APP_INIT=1` to skip that.
- **Blueprint layout and URL prefixes**
  - `portal/` at `/` (home page plus `/api/system_status` via psutil)
  - `finance/` at `/finance` (landing page only)
  - `investment_tracker/app/` at `/finance/investments` (`routes_web`, plus `routes_api` at `.../api`)
  - `memberships/app/` at `/finance/memberships`
  - `plants/app/` at `/plants`
  - `health_tracker/` is an empty stub and is not registered.
- **Mini-app convention** (`<name>/app/{db.py,routes_web.py,templates/<name>/,static/}`):
  - `db.py` defines `DB_FILE` (`<name>/instance/<name>.db`), schema SQL, and thin `get_db_connection()` / `initialize_database()` wrappers around `core/db.py`. The connection path is `current_app.config["<NAME>_DATABASE"]` when an app context exists, otherwise `DB_FILE`.
  - `initialize_database()` passes the schema and lightweight migrations (for example `ALTER TABLE ADD COLUMN`) to `core.db.initialize`, which ignores `OperationalError` from migrations already applied.
  - Templates are namespaced under `templates/<name>/`. The app's `base.html` extends `templates/app_base.html` (shared sub-nav with active tab, flash messages, `<main>`) and only sets `nav_back`/`nav_links` plus its own CSS/JS; pages fill `{% block app_content %}`. `subnav`, `flashes` and `app_content` are overridable blocks. Reusable macros (`page_header`, `pager`, `num`) are in `templates/_macros.html`. Global CSS is in `static/css/global_style.css`.
- **Plants** – cards on the index, a wiki-style article page per plant (`/plants/<id>`) and add/edit form pages. Photos are uploaded to `plants/instance/uploads/` (inside the existing Docker volume), validated by magic bytes (JPEG/PNG/GIF/WebP, 8 MB), stored under random names and served by `/plants/image/<filename>`; the DB only stores the filename (`image_filename`, added by a migration). `care_status()` in `db.py` turns last-done dates and intervals into states (`never/overdue/due/soon/ok/standing`) for the UI. Tests point `PLANTS_UPLOAD_FOLDER` at a temp dir.
- **Investment tracker** – the history page is paginated (`HISTORY_PAGE_SIZE = 25`, `?page=N`, clamped; `get_all_transactions(limit, offset)` + `count_transactions()`). `external_api.py` fetches exchange rates from exchangerate-api and caches them in a 1h `TTLCache`. `utils.convert_currency` returns `None` on failure. `db.py` imports `utils`, which imports `config`, so `config.py` must exist.
- **Docker** – `docker-compose.yaml` mounts each module's `instance/` folder (the SQLite files, and the plant photo uploads) and `config.py` into the container, and sets `TZ=Europe/Copenhagen`. A new mini-app that stores data needs a matching volume. `.dockerignore` keeps `.git`, `.venv`, `config.py`, `instance/`, DBs and tests out of the image; gunicorn is a Poetry dependency.

## Known gotchas

- DB errors propagate: `core.db.connect()` must not wrap its `yield` in `except` (that silently swallows errors from the caller's `with` block). The `add_*` functions print and re-raise; routes catch `Exception` and `flash()` it. `tests/test_db_errors.py` guards this.
- `config.py` is gitignored but imported at app load, so tests and Docker need it to exist. CI creates a dummy one.
- `investment_tracker` and `memberships` live at the top level but are served under `/finance`.
- Templates: a top-level `{% set nav_links = ... %}` in an app's `base.html` is read by `app_base.html` (this is how the nav is configured); do not nest `{# ... #}` inside a Jinja comment, the first `#}` ends it.
- Plant photos live in `plants/instance/uploads/` and are not in the database, so back up that folder together with `plants.db`.

## Progress

Merged so far (one PR each):

- #17 DB connection helpers no longer swallow errors.
- #18 Investment price chart uses `url_for` for its API path.
- #19 Docker hardening: `.dockerignore`, `TZ`, gunicorn in Poetry.
- #20 Shared app layout (`app_base.html`, `_macros.html`), active nav tab, paginated transaction history, fees column, fractional quantities, stable ordering; the investment Manage page now shows flash messages.
- #21 Plants mini-app: photo cards, wiki-style detail pages, add/edit with validation, photo upload, `care_status()`, DB and route tests, link from the portal home.

## Roadmap and known issues

Planned work, roughly in order (one small PR each, branch from an up-to-date `main`):

1. **Shared DB helper + folder restructure** – the connection helper now lives in `core/db.py`; the add/edit form parsing is duplicated in the memberships routes (plants already has a single `_read_form`). Target layout: shared `core/`, apps grouped to match their URLs (`finance/` containing investments and memberships), no redundant `app/` subfolder. Behaviour must not change; existing tests are the safety net. Each app should also expose a `summary()` for the portal home / wall-screen view (for plants, `get_plants_needing_water`/`get_plants_needing_feeding` are kept for this and are currently unused by the UI).
2. **Validation and route tests** – plants and the history page already have route tests; still open: `request.form.get("name").strip()` crashes on a missing field in the investment and memberships routes; `transaction_type` accepts anything that is not "buy" as a sell; quantities/prices can be negative; sells can exceed holdings; errors are shown as raw `str(e)`. Add route tests with the `client` fixture (memberships has none).
3. **CSRF + authentication** – no CSRF protection on any POST form and no login. The owner wants to build auth themselves; explain trade-offs. Set a long random `FLASK_SECRET` first (the local one is trivially short).
4. **Smaller issues**
   - Inline JS in templates interpolates values into strings (`confirm('Delete {{ m.organization }}?')`, `fillPriceForm('{{ asset.symbol }}')`); use `data-` attributes or `|tojson`. (The plants delete confirm uses fixed text.)
   - Chart.js is loaded from a CDN with no pinned version (`investment/base.html`), and Google Fonts are `@import`ed in `global_style.css`; pin or vendor both (a wall screen may be offline).
   - `:memory:` databases do not work (each connection gets a fresh DB) even though `initialize_database` special-cases them.
   - Some read functions return `None` on error instead of `[]` (`get_price_history`, `get_latest_price`).
   - `app.run(debug=True)` in `run.py` is unsafe if ever bound to `0.0.0.0`.
   - `get_portfolio_value()` re-runs `get_portfolio_summary()`, so the investments index computes it twice.
   - Plant photos are stored at full size (several MB from a phone, many cards on the index); generate thumbnails (needs Pillow) when it gets slow on the Pi. HEIC uploads are rejected.
5. **Storage and backups** – SQLite stays (single user, low write volume); Postgres only if multiple users or heavy concurrent writes arrive.
   - Enable WAL (`PRAGMA journal_mode=WAL`) and a `timeout` on `sqlite3.connect` in the shared DB helper (gunicorn runs 2 workers, one writer at a time).
   - Move the `instance/` volumes to a separate SSD (SD cards wear and corrupt on power loss). Mount by UUID in `/etc/fstab` with `nofail`, so a missing SSD does not make Docker create empty folders on the SD card. Keep the DBs on a local filesystem, never NFS/SMB.
   - Add a backup job that copies the DBs and `plants/instance/uploads/` to another machine (`sqlite3 file.db ".backup out.db"`).
6. **Next mini-app** – `health_tracker/` is still an empty stub; build it on `app_base.html` like plants.

Not yet checked on the Pi: that `TZ` takes effect in the container (`docker exec portal_os date`) and that an uploaded plant photo survives a rebuild.

## Testing

`tests/conftest.py` builds the app with a `TestConfig` that points each `*_DATABASE` key at a temp file, and provides `app` and `client` fixtures. 103 tests at last count. There are DB-layer tests (`test_investment_db.py`, `test_memberships_db.py`, `test_plants_db.py`, `test_db_errors.py`) and route tests for investments, the shared layout and plants (`test_investment_routes.py`, `test_app_chrome.py`, `test_plants_routes.py`); memberships has no route tests yet. DB functions need `with app.app_context():` in tests so they use the temp database. When adding a mini-app, add its `*_DATABASE` key and temp file to the fixture.

## Adding a mini-app

Create the package following the convention above. Then:
1. Register the blueprint and call `initialize_database()` in `run.py`.
2. Set `<NAME>_DATABASE` in the non-test branch of `create_app`.
3. Add it to the `conftest.py` fixture and add a volume in `docker-compose.yaml`.
