from investment_tracker.app.db import (
    add_asset,
    add_price_to_history,
    add_transaction,
    get_asset_id_by_symbol,
)


def _add_held_asset(app, symbol="AAPL"):
    """Adds an asset with a buy transaction (no price, so no exchange-rate call)."""
    with app.app_context():
        add_asset(symbol, "Apple Inc.", "Stock", "USD")
        asset_id = get_asset_id_by_symbol(symbol)
        add_transaction(asset_id, "buy", "2024-01-01", 2.0, 100.0, 0.0)
        return asset_id


def test_price_history_api_returns_json(app, client):
    asset_id = _add_held_asset(app)
    with app.app_context():
        add_price_to_history(asset_id, "2024-01-01", 100.0)

    response = client.get(f"/finance/investments/api/price-history/{asset_id}")

    assert response.status_code == 200
    assert response.get_json() == [{"date": "2024-01-01", "price": 100.0}]


def test_index_gives_each_tile_its_price_history_url(app, client):
    """The dashboard JS must use the URL Flask generates, not a hardcoded one."""
    asset_id = _add_held_asset(app)

    response = client.get("/finance/investments/")

    assert response.status_code == 200
    expected = f'data-history-url="/finance/investments/api/price-history/{asset_id}"'
    assert expected in response.get_data(as_text=True)


def test_dashboard_js_does_not_hardcode_api_path():
    with open("investment_tracker/app/static/js/dashboard.js", encoding="utf-8") as f:
        assert "/investments/api" not in f.read()


def _add_many_transactions(app, count):
    with app.app_context():
        add_asset("AAPL", "Apple Inc.", "Stock", "USD")
        asset_id = get_asset_id_by_symbol("AAPL")
        for i in range(count):
            add_transaction(asset_id, "buy", f"2024-01-{i + 1:02d}", 0.25, 100.0, 1.0)


def test_history_is_paginated(app, client):
    _add_many_transactions(app, 30)

    first = client.get("/finance/investments/history").get_data(as_text=True)
    second = client.get("/finance/investments/history?page=2").get_data(as_text=True)

    assert first.count("<td>AAPL</td>") == 25
    assert second.count("<td>AAPL</td>") == 5
    assert "Page 1 of 2" in first
    assert "Page 2 of 2" in second
    # newest first: the last transaction of the month leads page 1
    assert first.index("2024-01-30") < first.index("2024-01-06")


def test_history_out_of_range_page_is_clamped(app, client):
    _add_many_transactions(app, 3)

    for query in ("?page=99", "?page=0", "?page=abc"):
        response = client.get(f"/finance/investments/history{query}")
        assert response.status_code == 200


def test_history_shows_fees_and_fractional_quantity(app, client):
    _add_many_transactions(app, 1)

    html = client.get("/finance/investments/history").get_data(as_text=True)

    assert "<td>0.25</td>" in html
    assert "<td>1.00 USD</td>" in html


def test_history_empty_state(client):
    html = client.get("/finance/investments/history").get_data(as_text=True)
    assert "No transactions yet." in html


def test_nav_highlights_current_tab(client):
    html = client.get("/finance/investments/history").get_data(as_text=True)

    assert 'href="/finance/investments/history" class="active"' in html
    assert html.count('class="active"') == 1


def test_manage_page_shows_flash_messages(client):
    with client.session_transaction() as session:
        session["_flashes"] = [("success", "Saved it")]

    html = client.get("/finance/investments/manage").get_data(as_text=True)

    assert "Saved it" in html
