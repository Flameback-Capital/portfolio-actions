import datetime
from decimal import Decimal

import pytest

from src import (
    DeltaValue,
    StrategyAsset,
    StrategyReconciliation,
    TradeRecord,
    TransactionType,
    generate_trade_balances,
    get_reconciliation,
)
from src.main import _weighted_average


class TestWeightedAverage:
    def test_basic(self):
        assert _weighted_average(10, 2500.0, 0, 0.0) == Decimal("2500.0")

    def test_mixed(self):
        assert _weighted_average(5, 2600.0, 10, 2500.0) == pytest.approx(
            Decimal("2533.333"), rel=Decimal("1e-3")
        )

    def test_zero_total(self):
        assert _weighted_average(0, 0.0, 0, 0.0) == Decimal(0)

    def test_replaces_existing(self):
        assert _weighted_average(10, 3000.0, 0, 2500.0) == Decimal("3000.0")

    def test_accepts_decimal_too(self):
        assert _weighted_average(10, Decimal("2500.0"), 0, Decimal("0.0")) == Decimal(
            "2500.0"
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
                price=2500.0,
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
                price=2500.0,
            ),
            TradeRecord(
                transaction_type=TransactionType.SELL,
                timestamp=datetime.datetime(2024, 1, 2),
                ticker="RELIANCE",
                quantity=5,
                price=2700.0,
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
                price=2500.0,
            ),
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 2),
                ticker="RELIANCE",
                quantity=5,
                price=2600.0,
            ),
            TradeRecord(
                transaction_type=TransactionType.SELL,
                timestamp=datetime.datetime(2024, 1, 3),
                ticker="RELIANCE",
                quantity=7,
                price=2700.0,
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
                price=2500.0,
            ),
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="TCS",
                quantity=5,
                price=3500.0,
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
                price=2500.0,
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
                price=2000.0,
            ),
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 2),
                ticker="RELIANCE",
                quantity=5,
                price=3000.0,
            ),
            TradeRecord(
                transaction_type=TransactionType.SELL,
                timestamp=datetime.datetime(2024, 1, 3),
                ticker="RELIANCE",
                quantity=6,
                price=3500.0,
            ),
        ]
        result = generate_trade_balances(trades)
        assert len(result) == 1
        assert result[0].balance_quantity == 4
        assert result[0].quantity_sold == 6
        assert result[0].realised_gains == Decimal("5") * Decimal("1500.0") + Decimal(
            "1"
        ) * Decimal("500.0")
        assert result[0].average_buy_price == pytest.approx(
            (Decimal("10000.0") + Decimal("3000.0")) / Decimal("6"),
            rel=Decimal("1e-3"),
        )

    def test_tickers_sorted_alphabetically(self):
        trades = [
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="TCS",
                quantity=5,
                price=3500.0,
            ),
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="RELIANCE",
                quantity=10,
                price=2500.0,
            ),
        ]
        result = generate_trade_balances(trades)
        assert result[0].ticker == "RELIANCE"
        assert result[1].ticker == "TCS"


class TestGetReconciliation:
    def test_all_match(self):
        assets = [
            StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
            StrategyAsset(ticker="TCS", quantity=5, last_trade_price=3500.0),
        ]
        broker_qty = {"RELIANCE": 10, "TCS": 5}
        result = get_reconciliation(assets, broker_qty)
        assert isinstance(result, StrategyReconciliation)
        assert result.is_reconciled is True

    def test_missing_at_broker(self):
        assets = [
            StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
        ]
        broker_qty = {"RELIANCE": 7}
        result = get_reconciliation(assets, broker_qty)
        assert result.is_reconciled is False
        assert result.records[0].missing_quantity == 3

    def test_ticker_not_in_broker(self):
        assets = [
            StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0),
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


class TestDeltaValue:
    def test_value(self):
        dv = DeltaValue(quantity=10, ltp=2500.0)
        assert dv.value == Decimal("25000.0")

    def test_negative_quantity(self):
        dv = DeltaValue(quantity=-5, ltp=3500.0)
        assert dv.value == Decimal("-17500.0")
