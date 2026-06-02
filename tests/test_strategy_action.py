import pytest

from portfolio_actions.portfolio.strategy_action import StrategyAction
from portfolio_actions.types import (
    ActionType as UserStrategyActionType,
)
from portfolio_actions.types import (
    StrategyAsset,
    StrategyWeight,
    StrategyWeights,
)


def _make_action(
    opening_assets=None,
    broker_quantities=None,
    action_type: UserStrategyActionType = UserStrategyActionType.ADD_FUNDS,
    amount: float = 1000.0,
    cash_balance: float = 0.0,
    weights: list[StrategyWeight] = None,
    min_investment: float = 1000.0,
    cash_parking_ticker: str = "GROWWLIQUID",
    cash_parking_price: float = 110.00,
    slippage_buffer: float = 0.002,
) -> StrategyAction:
    return StrategyAction(
        OpeningAssets=opening_assets or [],
        BrokerQuantities=broker_quantities or {},
        Type=action_type,
        Amount=amount,
        CashBalance=cash_balance,
        WeightsData=StrategyWeights(
            Weights=weights or [], MinimumInvestment=min_investment
        ),
        CashParkingTicker=cash_parking_ticker,
        CashParkingLastTradePrice=cash_parking_price,
        slippage_buffer=slippage_buffer,
    )


strat_asset_a = StrategyAsset(ticker="AAPL", quantity=10, last_trade_price=150.0)
strat_asset_b = StrategyAsset(ticker="GOOG", quantity=2, last_trade_price=2800.0)

strat_asset_niftybees = StrategyAsset(
    ticker="NIFTYBEES", quantity=0, last_trade_price=272.36
)
strat_asset_mid150be_es = StrategyAsset(
    ticker="MID150BEES", quantity=0, last_trade_price=234.20
)
strat_asset_liquidcase = StrategyAsset(
    ticker="LIQUIDCASE", quantity=0, last_trade_price=114.22
)


class TestStrategyAction:
    def test_get_asset_value_empty(self):
        action = _make_action()
        expected_value = 0.0
        result = action.GetAssetValue()
        assert result == pytest.approx(expected_value), (
            f"Expected asset value {expected_value}, got {result}"
        )

    def test_get_asset_value_single_asset(self):
        asset = strat_asset_a
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.ticker: asset.quantity},
        )
        expected_value = asset.quantity * asset.last_trade_price
        result = action.GetAssetValue()
        assert result == pytest.approx(expected_value), (
            f"Expected asset value {expected_value}, got {result}"
        )

    def test_get_asset_value_multiple_assets(self):
        assets = [strat_asset_a, strat_asset_b]
        action = _make_action(
            opening_assets=assets,
            broker_quantities={asset.ticker: asset.quantity for asset in assets},
        )
        expected_value = sum(
            asset.last_trade_price * asset.quantity for asset in assets
        )
        result = action.GetAssetValue()
        assert result == pytest.approx(expected_value), (
            f"Expected asset value {expected_value}, got {result}"
        )


class TestStrategyActionGetReconciliation:
    def test_reconciliation_all_matched(self):
        asset = StrategyAsset(ticker="AAPL", quantity=100, last_trade_price=150.0)
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={"AAPL": 100.0},
        )
        result = action.GetReconciliation()
        assert result.b_is_reconciled is True

    def test_reconciliation_missing_quantities(self):
        asset = StrategyAsset(ticker="AAPL", quantity=100, last_trade_price=150.0)
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={"AAPL": 80.0},
        )
        result = action.GetReconciliation()
        assert result.b_is_reconciled is False
        assert len(result.records) == 1
        assert result.records[0].ticker == "AAPL"


class TestStrategyActionGetSignedAmount:
    def test_signed_amount_add_returns_positive(self):
        action = _make_action(
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=1000.0,
        )
        result = action.GetSignedAmount()
        assert result == pytest.approx(1000.0)

    def test_signed_amount_withdraw_below_asset_value(self):
        asset = StrategyAsset(ticker="AAPL", quantity=10, last_trade_price=150.0)
        action = _make_action(
            opening_assets=[asset],
            action_type=UserStrategyActionType.WITHDRAW_FUNDS,
            amount=500.0,
            cash_balance=0.0,
        )
        result = action.GetSignedAmount()
        assert result < 0

    def test_signed_amount_withdraw_exceeds_asset_value(self):
        asset = StrategyAsset(ticker="AAPL", quantity=10, last_trade_price=150.0)
        action = _make_action(
            opening_assets=[asset],
            action_type=UserStrategyActionType.WITHDRAW_FUNDS,
            amount=2000.0,
            cash_balance=0.0,
        )
        result = action.GetSignedAmount()
        assert result == pytest.approx(-1500.0)


class TestStrategyActionGetPostMoney:
    def test_post_money_add(self):
        action = _make_action(
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=1000.0,
        )
        result = action.GetPostMoney()
        assert result == pytest.approx(1000.0)

    def test_post_money_withdraw(self):
        asset = StrategyAsset(ticker="AAPL", quantity=10, last_trade_price=150.0)
        action = _make_action(
            opening_assets=[asset],
            action_type=UserStrategyActionType.WITHDRAW_FUNDS,
            amount=500.0,
            cash_balance=100.0,
        )
        result = action.GetPostMoney()
        assert result >= 0


class TestStrategyActionBreachLowerBound:
    def test_breach_lower_bound_add_returns_false(self):
        action = _make_action(
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=500.0,
        )
        result = action.BreachLowerBound()
        assert result is False


class TestStrategyActionGetOptimalPortfolio:
    def test_get_optimal_portfolio_add_with_single_asset(self):
        asset = StrategyAsset(ticker="AAPL", quantity=10, last_trade_price=150.0)
        weight = StrategyWeight(ticker="AAPL", weight=1.0, last_trade_price=150.0)
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={"AAPL": 10.0},
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=10000.0,
            cash_balance=0.0,
            min_investment=1000.0,
            weights=[weight],
        )
        result = action.GetOptimalPortfolio()
        assert len(result.records) > 0

    def test_get_optimal_portfolio_add_with_30_30_40_weights(self):
        assets = [
            StrategyAsset(ticker="AAPL", quantity=10, last_trade_price=150.0),
            StrategyAsset(ticker="GOOG", quantity=2, last_trade_price=2800.0),
        ]
        weights = [
            StrategyWeight(ticker="AAPL", weight=0.3, last_trade_price=150.0),
            StrategyWeight(ticker="GOOG", weight=0.3, last_trade_price=2800.0),
        ]
        action = _make_action(
            opening_assets=assets,
            broker_quantities={"AAPL": 10.0, "GOOG": 2.0},
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=10000.0,
            cash_balance=0.0,
            min_investment=1000.0,
            weights=weights,
        )
        result = action.GetOptimalPortfolio()
        assert len(result.records) > 0

    def test_get_optimal_portfolio_withdraw_returns_records(self):
        asset = StrategyAsset(ticker="AAPL", quantity=10, last_trade_price=150.0)
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={"AAPL": 10.0},
            action_type=UserStrategyActionType.WITHDRAW_FUNDS,
            amount=500.0,
            cash_balance=100.0,
        )
        result = action.GetOptimalPortfolio()
        assert len(result.records) > 0

    def test_get_optimal_portfolio_rebalance_with_30_30_40_weights(self):
        assets = [
            StrategyAsset(ticker="AAPL", quantity=0, last_trade_price=150.0),
            StrategyAsset(ticker="GOOG", quantity=0, last_trade_price=2800.0),
            StrategyAsset(ticker="MSFT", quantity=0, last_trade_price=300.0),
        ]
        weights = [
            StrategyWeight(ticker="AAPL", weight=0.3, last_trade_price=150.0),
            StrategyWeight(ticker="GOOG", weight=0.3, last_trade_price=2800.0),
            StrategyWeight(ticker="MSFT", weight=0.4, last_trade_price=300.0),
        ]
        action = _make_action(
            opening_assets=assets,
            broker_quantities={"AAPL": 0.0, "GOOG": 0.0, "MSFT": 0.0},
            action_type=UserStrategyActionType.REBALANCE,
            amount=10000.0,
            cash_balance=10000.0,
            min_investment=0.0,
            weights=weights,
        )
        result = action.GetOptimalPortfolio()
        assert len(result.records) == 4
