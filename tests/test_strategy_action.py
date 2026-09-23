from decimal import Decimal

import pytest

from src import (
    StrategyAction,
    StrategyActionResult,
    StrategyActionType,
    StrategyAsset,
    StrategyWeight,
    StrategyWeights,
)


def make_strategy_action(
    action_type: StrategyActionType = StrategyActionType.ADD_FUNDS,
    amount: float = 100000.0,
    cash_balance: float = 0.0,
    opening_assets: list[StrategyAsset] | None = None,
    broker_quantities: dict[str, int] | None = None,
    weights: StrategyWeights | None = None,
    prices_dict: dict[str, float] | None = None,
):
    if opening_assets is None:
        opening_assets = []
    if broker_quantities is None:
        broker_quantities = {}
    if weights is None:
        weights = StrategyWeights(
            weights=[
                StrategyWeight(ticker="RELIANCE", weight=0.6),
                StrategyWeight(ticker="TCS", weight=0.4),
            ],
            minimum_investment=10000.0,
        )
    if prices_dict is None:
        prices_dict = {"RELIANCE": 2500.0, "TCS": 3500.0, "CASH": 1.0}

    return StrategyAction(
        opening_assets=opening_assets,
        broker_quantities=broker_quantities,
        action_type=action_type,
        amount=amount,
        cash_balance=cash_balance,
        weights_data=weights,
        cash_parking_ticker="CASH",
        prices_dict=prices_dict,
        exchange="NSE",
    )


class TestStrategyActionAcceptsFloatOrDecimal:
    def test_prices_dict_values_coerced_to_decimal(self):
        action = make_strategy_action(
            prices_dict={"RELIANCE": 2500.0, "TCS": 3500.0, "CASH": 1.0}
        )
        assert all(isinstance(p, Decimal) for p in action.prices_dict.values())
        assert action.prices_dict["RELIANCE"] == Decimal("2500.0")

    def test_amount_and_cash_balance_coerced_to_decimal(self):
        action = make_strategy_action(amount=100000.0, cash_balance=5000.0)
        assert isinstance(action.amount, Decimal)
        assert isinstance(action.cash_balance, Decimal)


class TestStrategyActionProperties:
    def test_value(self):
        action = make_strategy_action(
            opening_assets=[
                StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
                StrategyAsset(ticker="TCS", quantity=5, last_trade_price=3500.0),
            ],
        )
        assert action.value == Decimal("25000.0") + Decimal("17500.0")

    def test_portfolio_value(self):
        action = make_strategy_action(
            opening_assets=[
                StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
            ],
            cash_balance=5000.0,
        )
        assert action.portfolio_value == Decimal("25000.0") + Decimal("5000.0")

    def test_cash_parking_ticker_price(self):
        action = make_strategy_action()
        assert action.cash_parking_ticker_price == Decimal("1.0")

    def test_cash_parking_ticker_qty(self):
        action = make_strategy_action(broker_quantities={"RELIANCE": 10, "CASH": 100})
        assert action.cash_parking_ticker_qty == 100

    def test_cash_parking_ticker_value(self):
        action = make_strategy_action(broker_quantities={"CASH": 100})
        assert action.cash_parking_ticker_value == Decimal("100.0")

    def test_tickers_set(self):
        action = make_strategy_action(
            broker_quantities={"RELIANCE": 10, "TCS": 5, "CASH": 0}
        )
        assert action.tickers_set == {"RELIANCE", "TCS", "CASH"}


class TestSafeQuantities:
    def test_safe_buy_qty(self):
        action = make_strategy_action()
        qty = action._safe_buy_qty(100000.0, 2500.0)
        assert qty == 39

    def test_safe_sell_qty(self):
        action = make_strategy_action()
        qty = action._safe_sell_qty(100000.0, 2500.0)
        assert qty == 41

    def test_safe_buy_qty_accepts_decimal_too(self):
        action = make_strategy_action()
        qty = action._safe_buy_qty(Decimal("100000.0"), Decimal("2500.0"))
        assert qty == 39


class TestCreateStrategyActionRecord:
    def test_buy_record(self):
        action = make_strategy_action()
        record = action._create_strategy_action_record("RELIANCE", 10, 5)
        assert record is not None
        assert record.order_quantity == 5

    def test_sell_record(self):
        action = make_strategy_action()
        record = action._create_strategy_action_record("RELIANCE", 5, 10)
        assert record is not None
        assert record.order_quantity == -5

    def test_no_diff_returns_none(self):
        action = make_strategy_action()
        record = action._create_strategy_action_record("RELIANCE", 10, 10)
        assert record is None


class TestAddFunds:
    def test_generates_buy_orders(self):
        action = make_strategy_action(
            action_type=StrategyActionType.ADD_FUNDS,
            amount=100000.0,
        )
        result = action.get_optimal_portfolio()
        assert isinstance(result, StrategyActionResult)
        assert result.needs_execution is True
        assert len(result.records) > 0
        assert all(r.transaction_type.value == "buy" for r in result.records)

    def test_initial_investment_delegates(self):
        action = make_strategy_action(
            action_type=StrategyActionType.INITIAL_INVESTMENT,
            amount=100000.0,
            opening_assets=[],
        )
        result = action.get_optimal_portfolio()
        assert isinstance(result, StrategyActionResult)
        assert result.needs_execution is True

    def test_initial_investment_rejects_nonempty_assets(self):
        action = make_strategy_action(
            action_type=StrategyActionType.INITIAL_INVESTMENT,
            amount=100000.0,
            opening_assets=[
                StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
            ],
        )
        with pytest.raises(ValueError, match="current_assets is not empty"):
            action.get_optimal_portfolio()


class TestWithdrawFunds:
    def test_sufficient_cash_balance(self):
        action = make_strategy_action(
            action_type=StrategyActionType.WITHDRAW_FUNDS,
            amount=5000.0,
            cash_balance=10000.0,
            opening_assets=[
                StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
            ],
        )
        result = action.get_optimal_portfolio()
        assert isinstance(result, StrategyActionResult)
        assert result.needs_execution is False

    def test_below_minimum_investment_raises(self):
        action = make_strategy_action(
            action_type=StrategyActionType.WITHDRAW_FUNDS,
            amount=50000.0,
            cash_balance=0.0,
            opening_assets=[
                StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
            ],
            weights=StrategyWeights(
                weights=[
                    StrategyWeight(ticker="RELIANCE", weight=1.0),
                ],
                minimum_investment=100000.0,
            ),
        )
        with pytest.raises(ValueError, match="minimum"):
            action.get_optimal_portfolio()


class TestRebalance:
    def test_sells_non_target_tickers(self):
        action = make_strategy_action(
            action_type=StrategyActionType.REBALANCE,
            amount=0.0,
            cash_balance=0.0,
            opening_assets=[
                StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
                StrategyAsset(ticker="INFY", quantity=5, last_trade_price=1500.0),
            ],
            broker_quantities={"RELIANCE": 10, "INFY": 5, "CASH": 0},
            weights=StrategyWeights(
                weights=[
                    StrategyWeight(ticker="RELIANCE", weight=1.0),
                ],
                minimum_investment=10000.0,
            ),
            prices_dict={"RELIANCE": 2500.0, "INFY": 1500.0, "CASH": 1.0},
        )
        result = action.get_optimal_portfolio()
        assert isinstance(result, StrategyActionResult)
        sold_tickers = [r.ticker for r in result.records if r.order_quantity < 0]
        assert "INFY" in sold_tickers


class TestLiquidate:
    def test_sells_all_holdings(self):
        action = make_strategy_action(
            action_type=StrategyActionType.LIQUIDATE,
            amount=0.0,
            cash_balance=0.0,
            broker_quantities={"RELIANCE": 10, "TCS": 5, "CASH": 100},
        )
        result = action.get_optimal_portfolio()
        assert isinstance(result, StrategyActionResult)
        assert result.needs_execution is True
        assert len(result.records) == 3

    def test_empty_broker_quantities(self):
        action = make_strategy_action(
            action_type=StrategyActionType.LIQUIDATE,
            amount=0.0,
            cash_balance=0.0,
            broker_quantities={},
        )
        result = action.get_optimal_portfolio()
        assert isinstance(result, StrategyActionResult)
        assert result.needs_execution is False


class TestRepair:
    def test_tops_up_underweight(self):
        action = make_strategy_action(
            action_type=StrategyActionType.REPAIR,
            amount=0.0,
            cash_balance=0.0,
            opening_assets=[
                StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
                StrategyAsset(ticker="TCS", quantity=5, last_trade_price=3500.0),
            ],
            broker_quantities={"RELIANCE": 1, "TCS": 0, "CASH": 0},
            weights=StrategyWeights(
                weights=[
                    StrategyWeight(ticker="RELIANCE", weight=0.6),
                    StrategyWeight(ticker="TCS", weight=0.4),
                ],
                minimum_investment=10000.0,
            ),
        )
        result = action.get_optimal_portfolio()
        assert isinstance(result, StrategyActionResult)
        buy_records = [r for r in result.records if r.order_quantity > 0]
        assert len(buy_records) > 0


class TestGetOptimalPortfolioDispatch:
    def test_unhandled_action_type_raises(self):
        action = make_strategy_action()
        object.__setattr__(action, "action_type", "INVALID")
        with pytest.raises(ValueError, match="Unhandled action type"):
            action.get_optimal_portfolio()
