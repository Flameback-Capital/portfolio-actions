import pytest

from src.api.models import (
    PortfolioActionsRequest,
    PortfolioActionsResponse,
    StrategyAssetInput,
    StrategyWeightInput,
)
from src.types import ActionType, TransactionType, decimal
from src.types.main import StrategyActionRecord


def test_strategy_asset_input_fields():
    asset = StrategyAssetInput(ticker="INFY", quantity=100)
    assert asset.ticker == "INFY"
    assert asset.quantity == 100


def test_strategy_weight_input_fields():
    weight = StrategyWeightInput(ticker="INFY", weight=decimal(0.5))
    assert weight.ticker == "INFY"
    assert weight.weight == pytest.approx(0.5)


def test_optimal_portfolio_request_fields():
    request = PortfolioActionsRequest(
        current_assets=[StrategyAssetInput(ticker="INFY", quantity=100)],
        action_type=ActionType.ADD_FUNDS,
        amount=decimal(10000.0),
        cash_balance=decimal(5000.0),
        weights=[StrategyWeightInput(ticker="INFY", weight=decimal(1.0))],
        minimum_investment=decimal(1000.0),
        cash_parking_ticker="CASH",
    )
    assert len(request.current_assets) == 1
    assert request.action_type == "ADD_FUNDS"
    assert request.amount == pytest.approx(10000.0)


def test_optimal_portfolio_response():
    record = StrategyActionRecord(
        ticker="INFY",
        transaction_type=TransactionType.BUY,
        quantity=50,
        price=decimal(150.0),
    )
    response = PortfolioActionsResponse(
        records=[record],
        cash_balance=decimal(1000.0),
    )
    assert len(response.records) == 1
