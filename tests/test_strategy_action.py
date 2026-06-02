import pytest

from portfolio_actions.portfolio.strategy_action import StrategyAction
from portfolio_actions.types.main import (
    ActionType as UserStrategyActionType,
)
from portfolio_actions.types.main import (
    StrategyActionResult,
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
        WeightsData=StrategyWeights(Weights=[], MinimumInvestment=min_investment),
        CashParkingTicker=cash_parking_ticker,
        CashParkingLastTradePrice=cash_parking_price,
        slippage_buffer=slippage_buffer,
    )


strat_asset_a = StrategyAsset(Ticker="AAPL", Quantity=10, LastTradePrice=150.0)
strat_asset_b = StrategyAsset(Ticker="GOOG", Quantity=2, LastTradePrice=2800.0)

strat_asset_niftybees = StrategyAsset(
    Ticker="NIFTYBEES", Quantity=0, LastTradePrice=272.36
)
strat_asset_mid150be_es = StrategyAsset(
    Ticker="MID150BEES", Quantity=0, LastTradePrice=234.20
)
strat_asset_liquidcase = StrategyAsset(
    Ticker="LIQUIDCASE", Quantity=0, LastTradePrice=114.22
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
            broker_quantities={asset.Ticker: asset.Quantity},
        )
        expected_value = asset.Quantity * asset.LastTradePrice
        result = action.GetAssetValue()
        assert result == pytest.approx(expected_value), (
            f"Expected asset value {expected_value}, got {result}"
        )

    def test_get_asset_value_multiple_assets(self):
        assets = [strat_asset_a, strat_asset_b]
        action = _make_action(
            opening_assets=assets,
            broker_quantities={asset.Ticker: asset.Quantity for asset in assets},
        )
        expected_value = sum(asset.LastTradePrice * asset.Quantity for asset in assets)
        result = action.GetAssetValue()
        assert result == pytest.approx(expected_value), (
            f"Expected asset value {expected_value}, got {result}"
        )


class TestStrategyActionGetReconciliation:
    def test_reconciliation_all_matched(self):
        assets = [strat_asset_a, strat_asset_b]
        broker_quantities = {asset.Ticker: asset.Quantity for asset in assets}
        action = _make_action(
            opening_assets=assets, broker_quantities=broker_quantities
        )

        result = action.GetReconciliation()

        assert result.bIsReconciled is True, (
            "All assets should be reconciled when quantities match"
        )

    def test_reconciliation_missing_quantities(self):
        broker_qty = 7
        asset = strat_asset_a
        broker_quantities = {asset.Ticker: broker_qty}
        action = _make_action(
            opening_assets=[asset], broker_quantities=broker_quantities
        )

        result = action.GetReconciliation()

        assert result.bIsReconciled is False, (
            "Should not be reconciled when broker has fewer shares"
        )
        missing_qty = asset.Quantity - broker_quantities[asset.Ticker]
        assert result.Records[0].MissingQuantity == pytest.approx(missing_qty), (
            f"Missing quantity should be {missing_qty}"
        )


class TestStrategyActionGetSignedAmount:
    def test_signed_amount_add_returns_positive(self):
        amount = 5000.0
        asset = strat_asset_a
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.Ticker: asset.Quantity},
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=amount,
            cash_balance=1000.0,
        )
        result = action.GetSignedAmount()
        assert result == pytest.approx(amount), (
            f"ADD action should return positive amount {amount}, got {result}"
        )

    def test_signed_amount_withdraw_below_asset_value(self):
        amount = 1000.0
        cash_balance = 500.0
        asset = strat_asset_a
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.Ticker: asset.Quantity},
            action_type=UserStrategyActionType.WITHDRAW_FUNDS,
            amount=amount,
            cash_balance=cash_balance,
        )
        asset_value = asset.Quantity * asset.LastTradePrice
        result = action.GetSignedAmount()
        assert result < 0, (
            f"Signed amount should be negative for withdrawal, got {result}"
        )
        assert result >= -1.0 * asset_value, (
            f"Signed amount should not exceed negative asset value {-asset_value}, got {result}"
        )

    def test_signed_amount_withdraw_exceeds_asset_value(self):
        amount = 10000.0
        asset = strat_asset_a
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.Ticker: asset.Quantity},
            action_type=UserStrategyActionType.WITHDRAW_FUNDS,
            amount=amount,
            cash_balance=0.0,
        )
        asset_value = asset.Quantity * asset.LastTradePrice
        result = action.GetSignedAmount()
        assert result == pytest.approx(-asset_value), (
            f"Expected signed amount {-asset_value}, got {result}"
        )


class TestStrategyActionGetPostMoney:
    def test_post_money_add(self):
        amount = 5000.0
        asset = strat_asset_a
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.Ticker: asset.Quantity},
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=amount,
            cash_balance=1000.0,
        )
        result = action.GetPostMoney()
        assert result == pytest.approx(amount), (
            f"Expected post money {amount}, got {result}"
        )

    def test_post_money_withdraw(self):
        amount = 1000.0
        cash_balance = 500.0
        asset = strat_asset_a
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.Ticker: asset.Quantity},
            action_type=UserStrategyActionType.WITHDRAW_FUNDS,
            amount=amount,
            cash_balance=cash_balance,
        )
        asset_value = asset.Quantity * asset.LastTradePrice
        signed_amount = action.GetSignedAmount()
        expected = max(0.0, asset_value + cash_balance + signed_amount)
        result = action.GetPostMoney()
        assert result == pytest.approx(expected), (
            f"Expected post money {expected}, got {result}"
        )


class TestStrategyActionBreachLowerBound:
    def test_breach_lower_bound_add_returns_false(self):
        asset = strat_asset_a
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.Ticker: asset.Quantity},
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=100.0,
            min_investment=1000.0,
        )
        result = action.BreachLowerBound()
        assert result is False, "ADD action should not breach lower bound"

    def test_breach_lower_bound_withdraw_below_minimum(self):
        min_investment = 1000.0
        amount = 400.0
        asset = strat_asset_a
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.Ticker: asset.Quantity},
            action_type=UserStrategyActionType.WITHDRAW_FUNDS,
            amount=amount,
            min_investment=min_investment,
        )
        result = action.BreachLowerBound()
        assert result is True, (
            "Should breach lower bound when withdrawal results in post-money below minimum"
        )


class TestStrategyActionGetOptimalPortfolio:
    def test_get_optimal_portfolio_add_with_single_asset(self):
        weight = 1.0
        amount = 10000.0
        asset = strat_asset_a
        weights = [
            StrategyWeight(
                Ticker=asset.Ticker,
                Weight=weight,
                LastTradePrice=asset.LastTradePrice,
            ),
        ]
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.Ticker: asset.Quantity},
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=amount,
        )
        action.WeightsData = StrategyWeights(Weights=weights, MinimumInvestment=1000.0)
        result = action.GetOptimalPortfolio()
        assert isinstance(result, StrategyActionResult), (
            f"Expected StrategyActionResult, got {type(result)}"
        )

    def test_get_optimal_portfolio_add_with_30_30_40_weights(
        self,
    ):
        assets = [
            strat_asset_niftybees,
            strat_asset_mid150be_es,
            strat_asset_liquidcase,
        ]
        weights = [
            StrategyWeight(Ticker="NIFTYBEES", Weight=0.3, LastTradePrice=272.36),
            StrategyWeight(Ticker="MID150BEES", Weight=0.3, LastTradePrice=234.20),
            StrategyWeight(Ticker="LIQUIDCASE", Weight=0.4, LastTradePrice=114.22),
        ]
        action = _make_action(
            opening_assets=assets,
            broker_quantities={},
            action_type=UserStrategyActionType.ADD_FUNDS,
            amount=10000.0,
        )
        action.WeightsData = StrategyWeights(Weights=weights, MinimumInvestment=0)
        result = action.GetOptimalPortfolio()

        assert isinstance(result, StrategyActionResult), (
            f"Expected StrategyActionResult, got {type(result)}"
        )
        expected_records = [
            {
                "Ticker": "NIFTYBEES",
                "OrderQuantity": 10,
                "AllocatedAmount": 2723.60,
            },
            {
                "Ticker": "MID150BEES",
                "OrderQuantity": 12,
                "AllocatedAmount": 2810.40,
            },
            {
                "Ticker": "LIQUIDCASE",
                "OrderQuantity": 34,
                "AllocatedAmount": 3883.48,
            },
            {
                "Ticker": "GROWWLIQUID",
                "OrderQuantity": 5,
                "AllocatedAmount": 550.00,
            },
        ]
        assert len(result.Records) == len(expected_records)
        for i, expected in enumerate(expected_records):
            assert result.Records[i].Ticker == expected["Ticker"]
            assert result.Records[i].OrderQuantity == expected["OrderQuantity"]
            assert result.Records[i].AllocatedAmount == pytest.approx(
                expected["AllocatedAmount"]
            )

    def test_get_optimal_portfolio_withdraw_returns_records(self):
        amount = 1000.0
        cash_balance = 500.0
        asset = strat_asset_a
        action = _make_action(
            opening_assets=[asset],
            broker_quantities={asset.Ticker: asset.Quantity},
            action_type=UserStrategyActionType.WITHDRAW_FUNDS,
            amount=amount,
            cash_balance=cash_balance,
        )
        result = action.GetOptimalPortfolio()
        assert isinstance(result, StrategyActionResult), (
            f"Expected StrategyActionResult, got {type(result)}"
        )

    def test_get_optimal_portfolio_rebalance_with_30_30_40_weights(self):
        assets = [
            strat_asset_niftybees,
            strat_asset_mid150be_es,
            strat_asset_liquidcase,
        ]
        weights = [
            StrategyWeight(Ticker="NIFTYBEES", Weight=0.3, LastTradePrice=272.36),
            StrategyWeight(Ticker="MID150BEES", Weight=0.3, LastTradePrice=234.20),
            StrategyWeight(Ticker="LIQUIDCASE", Weight=0.4, LastTradePrice=114.22),
        ]
        action = _make_action(
            opening_assets=assets,
            broker_quantities={},
            action_type=UserStrategyActionType.REBALANCE,
            amount=5000.0,
        )
        action.WeightsData = StrategyWeights(Weights=weights, MinimumInvestment=1000.0)
        result = action.GetOptimalPortfolio()

        assert isinstance(result, StrategyActionResult), (
            f"Expected StrategyActionResult, got {type(result)}"
        )
