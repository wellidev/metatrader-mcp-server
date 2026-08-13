import sys, os
# Add src to path to import metatrader_openapi
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, "src")))

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from metatrader_openapi.main import app

# The orders router is mounted at /order, not /orders.
MARKET = "/api/v1/order/market"
PENDING = "/api/v1/order/pending"


@pytest.fixture
def order_client(monkeypatch):
    """Replace the MT5 client the lifespan builds with a mock.

    The app stores its client on ``app.state.client`` inside the lifespan, so
    the seam to patch is the ``init`` call the lifespan makes.
    """
    client = MagicMock()
    monkeypatch.setattr("metatrader_openapi.main.init", lambda *args, **kwargs: client)
    return client


def placed(message, order=12345):
    return {
        "error": False,
        "message": message,
        "data": {"symbol": "EURUSD", "volume": 0.01, "price": 1.1000, "order": order},
    }


# --- market orders ----------------------------------------------------------

def test_place_market_order_with_sl_tp(order_client):
    message = "BUY EURUSD 0.01 LOT at 1.1000 success (Position ID: 12345)"
    order_client.order.place_market_order.return_value = placed(message)

    with TestClient(app) as api_client:
        response = api_client.post(MARKET, json={
            "symbol": "EURUSD", "volume": 0.01, "type": "BUY",
            "stop_loss": 1.0990, "take_profit": 1.1010,
        })

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["error"] is False
    assert message in body["message"]
    order_client.order.place_market_order.assert_called_once_with(
        symbol="EURUSD", volume=0.01, type="BUY", stop_loss=1.0990, take_profit=1.1010,
    )


def test_place_market_order_defaults_the_levels_to_zero(order_client):
    order_client.order.place_market_order.return_value = placed("no SL/TP", order=67890)

    with TestClient(app) as api_client:
        response = api_client.post(MARKET, json={
            "symbol": "EURUSD", "volume": 0.01, "type": "BUY",
        })

    assert response.status_code == 200, response.text
    order_client.order.place_market_order.assert_called_once_with(
        symbol="EURUSD", volume=0.01, type="BUY", stop_loss=0.0, take_profit=0.0,
    )


def test_an_invalid_type_comes_back_as_an_error_result(order_client):
    """The client validates the type, so the route returns 200 with error=True."""
    order_client.order.place_market_order.return_value = {
        "error": True,
        "message": "Invalid type, should be BUY or SELL.",
        "data": None,
    }

    with TestClient(app) as api_client:
        response = api_client.post(MARKET, json={
            "symbol": "EURUSD", "volume": 0.01, "type": "INVALID_TYPE",
            "stop_loss": 1.0990, "take_profit": 1.1010,
        })

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["error"] is True
    assert "Invalid type, should be BUY or SELL." in body["message"]


def test_missing_fields_are_rejected_before_the_client_is_called(order_client):
    with TestClient(app) as api_client:
        response = api_client.post(MARKET, json={"symbol": "EURUSD"})

    assert response.status_code == 422, response.text
    missing = {
        tuple(error["loc"]) for error in response.json()["detail"]
        if error["type"] == "missing"
    }
    assert ("body", "volume") in missing
    assert ("body", "type") in missing
    order_client.order.place_market_order.assert_not_called()


def test_a_client_exception_becomes_a_500(order_client):
    order_client.order.place_market_order.side_effect = RuntimeError("Terminal not running")

    with TestClient(app) as api_client:
        response = api_client.post(MARKET, json={
            "symbol": "EURUSD", "volume": 0.01, "type": "BUY",
        })

    assert response.status_code == 500, response.text
    assert "Terminal not running" in response.json()["detail"]


# --- pending orders ---------------------------------------------------------

def test_place_pending_order_forwards_every_field(order_client):
    order_client.order.place_pending_order.return_value = placed("pending set")

    with TestClient(app) as api_client:
        response = api_client.post(PENDING, json={
            "symbol": "EURUSD", "volume": 0.01, "type": "BUY", "price": 1.0950,
            "stop_loss": 1.0900, "take_profit": 1.1050,
        })

    assert response.status_code == 200, response.text
    order_client.order.place_pending_order.assert_called_once_with(
        symbol="EURUSD", volume=0.01, type="BUY", price=1.0950,
        stop_loss=1.0900, take_profit=1.1050,
    )


def test_pending_order_requires_a_price(order_client):
    with TestClient(app) as api_client:
        response = api_client.post(PENDING, json={
            "symbol": "EURUSD", "volume": 0.01, "type": "BUY",
        })

    assert response.status_code == 422, response.text
    missing = {
        tuple(error["loc"]) for error in response.json()["detail"]
        if error["type"] == "missing"
    }
    assert ("body", "price") in missing
