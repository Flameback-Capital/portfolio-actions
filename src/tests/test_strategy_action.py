from decimal import Decimal

from src.portfolio.strategy_action import StrategyAction
from src.types import ActionType, decimal


def _make_action(
    *,
    weights: dict[str, Decimal] | None = None,
    prices: dict[str, Decimal] | None = None,
    cash_parking_ticker: str = "CASH",
    current_assets: dict[str, int] | None = None,
    cash_balance: Decimal = Decimal(0),
    amount: Decimal = Decimal(0),
) -> StrategyAction:
    return StrategyAction(
        current_assets=current_assets or {},
        portfolio_weights=weights or {},
        action_type=ActionType.ADD_FUNDS,
        amount=amount,
        cash_balance=cash_balance,
        prices_dict=prices or {},
        cash_parking_ticker=cash_parking_ticker,
        slippage_buffer=Decimal("0.005"),
        minimum_investment=decimal(1000),
    )


def test_weight_quantized_to_four_decimal_places():
    action = _make_action(weights={"A": Decimal("0.123456789")})
    assert action.portfolio_weights["A"] == Decimal("0.1235")


def test_weight_round_half_up_boundary():
    action = _make_action(
        weights={
            "A": Decimal("0.12345"),
            "B": Decimal("0.12344"),
        }
    )
    assert action.portfolio_weights["A"] == Decimal("0.1235")
    assert action.portfolio_weights["B"] == Decimal("0.1234")


def test_price_quantized_to_two_decimal_places():
    action = _make_action(prices={"A": Decimal("123.456")})
    assert action.prices_dict["A"] == Decimal("123.46")


def test_price_round_half_up_boundary():
    action = _make_action(
        prices={
            "A": Decimal("123.455"),
            "B": Decimal("123.454"),
        }
    )
    assert action.prices_dict["A"] == Decimal("123.46")
    assert action.prices_dict["B"] == Decimal("123.45")


def test_caller_dict_not_mutated():
    weights = {"A": Decimal("0.123456789")}
    prices = {"A": Decimal("123.456")}
    _make_action(weights=weights, prices=prices)
    assert weights["A"] == Decimal("0.123456789")
    assert prices["A"] == Decimal("123.456")


def test_cash_parking_ticker_price_reflects_quantization():
    action = _make_action(
        prices={"CASH": Decimal("99.999")},
        cash_parking_ticker="CASH",
    )
    assert action.cash_parking_ticker_price == Decimal("100.00")


def test_multiple_tickers_all_quantized():
    action = _make_action(
        weights={"A": Decimal("0.11119"), "B": Decimal("0.22225")},
        prices={"A": Decimal("11.119"), "B": Decimal("22.225")},
    )
    assert action.portfolio_weights["A"] == Decimal("0.1112")
    assert action.portfolio_weights["B"] == Decimal("0.2223")
    assert action.prices_dict["A"] == Decimal("11.12")
    assert action.prices_dict["B"] == Decimal("22.23")
