import pytest

from src.api.models import (
    ComputeNavResponse,
    NetAssetValueRowOutput,
    OptimalPortfolioRequest,
    OptimalPortfolioResponse,
    StrategyActionResultRecordOutput,
    StrategyAssetInput,
    StrategyWeightInput,
)


def test_strategy_asset_input_fields():
    asset = StrategyAssetInput(ticker="INFY", quantity=100)
    assert asset.ticker == "INFY"
    assert asset.quantity == 100


def test_strategy_weight_input_fields():
    weight = StrategyWeightInput(ticker="INFY", weight=0.5)
    assert weight.ticker == "INFY"
    assert weight.weight == pytest.approx(0.5)


def test_optimal_portfolio_request_fields():
    request = OptimalPortfolioRequest(
        opening_assets=[StrategyAssetInput(ticker="INFY", quantity=100)],
        broker_quantities={"INFY": 100.0},
        action_type="ADD_FUNDS",
        amount=10000.0,
        cash_balance=5000.0,
        weights=[StrategyWeightInput(ticker="INFY", weight=1.0)],
        minimum_investment=1000.0,
        cash_parking_ticker="CASH",
        cash_parking_last_trade_price=100.0,
    )
    assert len(request.opening_assets) == 1
    assert request.action_type == "ADD_FUNDS"
    assert request.amount == pytest.approx(10000.0)


def test_strategy_action_result_record_output():
    record = StrategyActionResultRecordOutput(
        ticker="INFY",
        pre_money_quantity=100,
        post_money_quantity=150,
        order_quantity=50,
        last_trade_price=150.0,
        allocated_amount=7500.0,
    )
    assert record.value == pytest.approx(7500.0)


def test_optimal_portfolio_response():
    record = StrategyActionResultRecordOutput(
        ticker="INFY",
        pre_money_quantity=100,
        post_money_quantity=150,
        order_quantity=50,
        last_trade_price=150.0,
        allocated_amount=7500.0,
    )
    response = OptimalPortfolioResponse(
        records=[record],
        amount_offset=1000.0,
        b_needs_execution=True,
    )
    assert len(response.records) == 1
    assert response.b_needs_execution is True


def test_net_asset_value_row_output():
    row = NetAssetValueRowOutput(
        timestamp=1000,
        addition=1000.0,
        withdrawal=0.0,
        net_investment_amount=1000.0,
        units_bought=10.0,
        units_sold=0.0,
        balance_units=10.0,
        realised=0.0,
        unrealised=0.0,
        current_value=1100.0,
        nav=110.0,
    )
    assert row.nav == pytest.approx(110.0)
