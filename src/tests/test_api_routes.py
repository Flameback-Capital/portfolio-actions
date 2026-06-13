from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes import router


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


@patch("src.api.routes.get_data_client")
def test_optimal_portfolio_success(mock_get_client, client):
    mock_client = MagicMock()
    mock_client.ltp_exchange.return_value = {"INFY": 150.0, "CASH": 100.0}
    mock_get_client.return_value = mock_client

    response = client.post(
        "/optimal-portfolio",
        json={
            "opening_assets": [{"ticker": "INFY", "quantity": 100}],
            "broker_quantities": {"INFY": 100.0},
            "action_type": "ADD_FUNDS",
            "amount": 10000.0,
            "cash_balance": 5000.0,
            "weights": [{"ticker": "INFY", "weight": 1.0}],
            "minimum_investment": 1000.0,
            "cash_parking_ticker": "CASH",
            "cash_parking_last_trade_price": 100.0,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert "records" in data


@patch("src.api.routes.get_data_client")
def test_optimal_portfolio_price_fetch_error(mock_get_client, client):
    mock_client = MagicMock()
    mock_client.ltp_exchange.side_effect = Exception("Network error")
    mock_get_client.return_value = mock_client

    response = client.post(
        "/optimal-portfolio",
        json={
            "opening_assets": [{"ticker": "INFY", "quantity": 100}],
            "broker_quantities": {"INFY": 100.0},
            "action_type": "ADD_FUNDS",
            "amount": 10000.0,
            "cash_balance": 5000.0,
            "weights": [{"ticker": "INFY", "weight": 1.0}],
            "minimum_investment": 1000.0,
            "cash_parking_ticker": "CASH",
            "cash_parking_last_trade_price": 100.0,
        },
    )
    assert response.status_code == 503
    assert "Price data temporarily unavailable" in response.json()["detail"]


def test_compute_nav(client):
    response = client.post(
        "/compute-nav",
        json={
            "net_investment_records": [
                {"Timestamp": 1000, "Addition": 5000.0, "Withdrawl": 0.0}
            ],
            "gains": [{"Timestamp": 1000, "Realised": 0.0, "Unrealised": 100.0}],
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert "rows" in data
