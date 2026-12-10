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
