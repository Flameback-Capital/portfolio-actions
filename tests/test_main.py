import datetime
from decimal import Decimal

import pytest

from portfolio_actions import (
    StrategyAction,
    StrategyActionType,
    StrategyAsset,
    StrategyReconciliation,
    StrategyWeight,
    StrategyWeights,
    TradeRecord,
    TransactionType,
    generate_trade_balances,
    get_reconciliation,
)


class TestGenerateTradeBalances:
    def test_empty_trades(self):
        assert generate_trade_balances([]) == []

    def test_single_buy(self):
        trades = [
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="RELIANCE",
                quantity=10,
                price=Decimal("2500.0"),
            ),
        ]
        result = generate_trade_balances(trades)
        assert len(result) == 1
        assert result[0].ticker == "RELIANCE"
        assert result[0].balance_quantity == 10
        assert result[0].average_price == Decimal("2500.0")
        assert result[0].realised_gains == Decimal("0.0")
        assert result[0].quantity_sold == 0

    def test_buy_and_sell(self):
        trades = [
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="RELIANCE",
                quantity=10,
                price=Decimal("2500.0"),
            ),
            TradeRecord(
                transaction_type=TransactionType.SELL,
                timestamp=datetime.datetime(2024, 1, 2),
                ticker="RELIANCE",
                quantity=5,
                price=Decimal("2700.0"),
            ),
        ]
        result = generate_trade_balances(trades)
        assert len(result) == 1
        assert result[0].balance_quantity == 5
        assert result[0].realised_gains == Decimal("1000.0")
        assert result[0].quantity_sold == 5
        assert result[0].average_sell_price == Decimal("2700.0")

    def test_multiple_buys_one_sell(self):
        trades = [
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="RELIANCE",
                quantity=10,
                price=Decimal("2500.0"),
            ),
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 2),
                ticker="RELIANCE",
                quantity=5,
                price=Decimal("2600.0"),
            ),
            TradeRecord(
                transaction_type=TransactionType.SELL,
                timestamp=datetime.datetime(2024, 1, 3),
                ticker="RELIANCE",
                quantity=7,
                price=Decimal("2700.0"),
            ),
        ]
        result = generate_trade_balances(trades)
        assert len(result) == 1
        assert result[0].balance_quantity == 8
        assert result[0].quantity_sold == 7
        assert result[0].realised_gains == Decimal("1400.0")

    def test_multiple_tickers(self):
        trades = [
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="RELIANCE",
                quantity=10,
                price=Decimal("2500.0"),
            ),
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="TCS",
                quantity=5,
                price=Decimal("3500.0"),
            ),
        ]
        result = generate_trade_balances(trades)
        assert len(result) == 2
        tickers = [r.ticker for r in result]
        assert "RELIANCE" in tickers
        assert "TCS" in tickers

    def test_sell_only_creates_short(self):
        trades = [
            TradeRecord(
                transaction_type=TransactionType.SELL,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="RELIANCE",
                quantity=5,
                price=Decimal("2500.0"),
            ),
        ]
        result = generate_trade_balances(trades)
        assert len(result) == 1
        assert result[0].balance_quantity == -5
        assert result[0].realised_gains == Decimal("0.0")

    def test_fifo_matching(self):
        trades = [
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="RELIANCE",
                quantity=5,
                price=Decimal("2000.0"),
            ),
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 2),
                ticker="RELIANCE",
                quantity=5,
                price=Decimal("3000.0"),
            ),
            TradeRecord(
                transaction_type=TransactionType.SELL,
                timestamp=datetime.datetime(2024, 1, 3),
                ticker="RELIANCE",
                quantity=6,
                price=Decimal("3500.0"),
            ),
        ]
        result = generate_trade_balances(trades)
        assert len(result) == 1
        assert result[0].balance_quantity == 4
        assert result[0].quantity_sold == 6
        assert result[0].realised_gains == Decimal(5) * Decimal("1500.0") + Decimal(
            1
        ) * Decimal("500.0")
        assert result[0].average_buy_price == pytest.approx(
            (Decimal("10000.0") + Decimal("3000.0")) / Decimal(6),
            rel=Decimal("1e-3"),
        )

    def test_tickers_sorted_alphabetically(self):
        trades = [
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="TCS",
                quantity=5,
                price=Decimal("3500.0"),
            ),
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="RELIANCE",
                quantity=10,
                price=Decimal("2500.0"),
            ),
        ]
        result = generate_trade_balances(trades)
        assert result[0].ticker == "RELIANCE"
        assert result[1].ticker == "TCS"


class TestGetReconciliation:
    def test_all_match(self):
        assets = [
            StrategyAsset(
                ticker="RELIANCE", quantity=10, last_trade_price=Decimal("2500.0")
            ),
            StrategyAsset(ticker="TCS", quantity=5, last_trade_price=Decimal("3500.0")),
        ]
        broker_qty = {"RELIANCE": 10, "TCS": 5}
        result = get_reconciliation(assets, broker_qty)
        assert isinstance(result, StrategyReconciliation)
        assert result.is_reconciled is True

    def test_missing_at_broker(self):
        assets = [
            StrategyAsset(
                ticker="RELIANCE", quantity=10, last_trade_price=Decimal("2500.0")
            ),
        ]
        broker_qty = {"RELIANCE": 7}
        result = get_reconciliation(assets, broker_qty)
        assert result.is_reconciled is False
        assert result.records[0].missing_quantity == 3

    def test_ticker_not_in_broker(self):
        assets = [
            StrategyAsset(
                ticker="RELIANCE", quantity=10, last_trade_price=Decimal("2500.0")
            ),
        ]
        broker_qty = {}
        result = get_reconciliation(assets, broker_qty)
        assert result.is_reconciled is False
        assert result.records[0].missing_quantity == 10

    def test_empty_assets(self):
        result = get_reconciliation([], {})
        assert isinstance(result, StrategyReconciliation)
        assert result.is_reconciled is True
        assert len(result.records) == 0


class TestStrategyAction:
    portfolio_weights_1 = StrategyWeights(
        weights=[
            StrategyWeight(ticker="RELIANCE", weight=Decimal("0.3")),
            StrategyWeight(ticker="TCS", weight=Decimal("0.7")),
        ],
        minimum_investment=Decimal(0),
    )
    portfolio_weights_2 = StrategyWeights(
        weights=[
            StrategyWeight(ticker="ITC", weight=Decimal("0.6")),
            StrategyWeight(ticker="TCS", weight=Decimal("0.4")),
        ],
        minimum_investment=Decimal(0),
    )

    def test_initial_investment_1(self):
        strategy_action = StrategyAction(
            opening_assets=[],
            broker_quantities={},
            prices_dict={
                "RELIANCE": Decimal(1250),
                "TCS": Decimal(2000),
                "SIDCOIN": Decimal(100),
            },
            action_type=StrategyActionType.INITIAL_INVESTMENT,
            amount=Decimal(10000),
            cash_balance=Decimal(0),
            weights_data=self.portfolio_weights_1,
            cash_parking_ticker="SIDCOIN",
            slippage_rate=Decimal("0.005"),
        )
        res = strategy_action.get_optimal_portfolio()
        expected_qty = {
            "RELIANCE": 2,
            "TCS": 3,
            "SIDCOIN": 14,
        }
        assert len(res.records) == 3
        for record in res.records:
            assert record.ticker in expected_qty
            assert record.order_quantity == expected_qty[record.ticker]

    def test_rebalance_1(self):
        pass

    def test_add_funds_1(self):
        strategy_action = StrategyAction(
            opening_assets=[
                StrategyAsset(
                    ticker="IRCTC", quantity=10, last_trade_price=Decimal("450.00")
                ),
            ],
            broker_quantities={},
            prices_dict={
                "RELIANCE": Decimal(1250),
                "TCS": Decimal(2000),
                "SIDCOIN": Decimal(100),
            },
            action_type=StrategyActionType.ADD_FUNDS,
            amount=Decimal(10000),
            cash_balance=Decimal(0),
            weights_data=self.portfolio_weights_1,
            cash_parking_ticker="SIDCOIN",
            slippage_rate=Decimal("0.005"),
        )
        res = strategy_action.get_optimal_portfolio()
        expected_qty = {
            "RELIANCE": 2,
            "TCS": 3,
            "SIDCOIN": 14,
        }
        assert len(res.records) == 3
        for record in res.records:
            assert record.ticker in expected_qty
            assert record.order_quantity == expected_qty[record.ticker]
