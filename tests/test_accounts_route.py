import sys, os
# Add src to path to import metatrader_openapi
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, "src")))

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from metatrader_openapi.main import app
from metatrader_client.exceptions import ConnectionError as MT5ConnectionError

STATISTICS = {
    "balance": 1234.56,
    "equity": 1234.56,
    "profit": 0.0,
    "margin_level": 0.0,
    "free_margin": 1234.56,
    "account_type": "demo",
    "leverage": 100,
    "currency": "USD",
}


@pytest.fixture
def account_client(monkeypatch):
    """Replace the MT5 client the lifespan builds with a mock.

    The app stores its client on ``app.state.client`` inside the lifespan, so
    the seam to patch is the ``init`` call the lifespan makes.
    """
    client = MagicMock()
    monkeypatch.setattr("metatrader_openapi.main.init", lambda *args, **kwargs: client)
    return client


def test_account_info(account_client):
    account_client.account.get_trade_statistics.return_value = STATISTICS

    with TestClient(app) as api_client:
        response = api_client.get("/api/v1/account/info")

    assert response.status_code == 200, response.text
    assert response.json() == STATISTICS


def test_account_info_failure_is_a_500(account_client):
    account_client.account.get_trade_statistics.side_effect = MT5ConnectionError("Terminal not running")

    with TestClient(app) as api_client:
        response = api_client.get("/api/v1/account/info")

    assert response.status_code == 500, response.text
    assert "Terminal not running" in response.json()["detail"]
