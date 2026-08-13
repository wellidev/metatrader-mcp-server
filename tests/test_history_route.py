import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, "src")))

from datetime import datetime
from unittest.mock import MagicMock

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from metatrader_openapi.main import app


@pytest.fixture
def history_client(monkeypatch):
    """Replace the MT5 client the lifespan builds with a mock."""
    client = MagicMock()
    monkeypatch.setattr("metatrader_openapi.main.init", lambda *args, **kwargs: client)
    return client


def test_history_deals(history_client):
    history_client.history.get_deals_as_dataframe.return_value = pd.DataFrame([
        {"ticket": 1, "symbol": "EURUSD", "profit": 5.9},
    ])

    with TestClient(app) as api_client:
        response = api_client.get("/api/v1/history/deals")

    assert response.status_code == 200, response.text
    assert response.json() == [{"ticket": 1, "symbol": "EURUSD", "profit": 5.9}]
    history_client.history.get_deals_as_dataframe.assert_called_once_with(
        from_date=None, to_date=None, group=None
    )


def test_history_deals_passes_the_filters_through(history_client):
    history_client.history.get_deals_as_dataframe.return_value = pd.DataFrame()

    with TestClient(app) as api_client:
        response = api_client.get(
            "/api/v1/history/deals"
            "?from_date=2026-08-01T00:00:00&to_date=2026-08-13T00:00:00&symbol=EURUSD"
        )

    assert response.status_code == 200, response.text
    assert response.json() == []
    history_client.history.get_deals_as_dataframe.assert_called_once_with(
        from_date=datetime.fromisoformat("2026-08-01T00:00:00"),
        to_date=datetime.fromisoformat("2026-08-13T00:00:00"),
        group="EURUSD",
    )


def test_history_orders(history_client):
    history_client.history.get_orders_as_dataframe.return_value = pd.DataFrame([
        {"ticket": 2, "symbol": "USDJPY", "state": 4},
    ])

    with TestClient(app) as api_client:
        response = api_client.get("/api/v1/history/orders")

    assert response.status_code == 200, response.text
    assert response.json() == [{"ticket": 2, "symbol": "USDJPY", "state": 4}]
    history_client.history.get_orders_as_dataframe.assert_called_once_with(
        from_date=None, to_date=None, group=None
    )


def test_history_failure_is_a_500(history_client):
    history_client.history.get_deals_as_dataframe.side_effect = RuntimeError("No history available")

    with TestClient(app) as api_client:
        response = api_client.get("/api/v1/history/deals")

    assert response.status_code == 500, response.text
    assert "No history available" in response.json()["detail"]
