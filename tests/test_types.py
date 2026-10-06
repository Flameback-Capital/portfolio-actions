import datetime
from decimal import Decimal

import pytest

from portfolio_actions import (
    Gain,
    NetAssetValue,
    NetAssetValueRow,
    NetInvestment,
    ReconciliationRecord,
    StrategyActionResult,
    StrategyActionResultRecord,
    StrategyActionType,
    StrategyAsset,
    StrategyReconciliation,
    StrategyWeight,
    StrategyWeights,
    TradeBalance,
    TradeRecord,
    TransactionType,
)


class TestTransactionType:
    def test_buy_value(self):
        assert TransactionType.BUY == "buy"

    def test_sell_value(self):
        assert TransactionType.SELL == "sell"


class TestStrategyActionType:
    def test_values(self):
        assert StrategyActionType.INITIAL_INVESTMENT == "INITIAL_INVESTMENT"
        assert StrategyActionType.REBALANCE == "REBALANCE"
        assert StrategyActionType.ADD_FUNDS == "ADD_FUNDS"
        assert StrategyActionType.WITHDRAW_FUNDS == "WITHDRAW_FUNDS"
        assert StrategyActionType.LIQUIDATE == "LIQUIDATE"
        assert StrategyActionType.REPAIR == "REPAIR"


class TestStrategyAsset:
    def test_value(self):
        asset = StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0)
        assert asset.value == Decimal("25000.0")

    def test_frozen(self):
        asset = StrategyAsset(ticker="RELIANCE", quantity=10, last_trade_price=2500.0)
        import dataclasses

        with pytest.raises(dataclasses.FrozenInstanceError):
            asset.quantity = 5

    def test_accepts_float_or_decimal_identically(self):
        from_float = StrategyAsset(
            ticker="RELIANCE", quantity=10, last_trade_price=2500.0
        )
        from_decimal = StrategyAsset(
            ticker="RELIANCE", quantity=10, last_trade_price=Decimal("2500.0")
        )
        assert isinstance(from_float.last_trade_price, Decimal)
        assert from_float.last_trade_price == from_decimal.last_trade_price


class TestReconciliationRecord:
    def test_missing_quantity_positive(self):
        rec = ReconciliationRecord(
            ticker="RELIANCE", book_quantity=10, broker_quantity=7
        )
        assert rec.missing_quantity == 3

    def test_missing_quantity_zero(self):
        rec = ReconciliationRecord(
            ticker="RELIANCE", book_quantity=10, broker_quantity=10
        )
        assert rec.missing_quantity == 0

    def test_missing_quantity_negative_clamped(self):
        rec = ReconciliationRecord(
            ticker="RELIANCE", book_quantity=5, broker_quantity=10
        )
        assert rec.missing_quantity == 0

    def test_asdict(self):
        rec = ReconciliationRecord(
            ticker="RELIANCE", book_quantity=10, broker_quantity=7
        )
        d = rec.asdict()
        assert d["Ticker"] == "RELIANCE"
        assert d["BookQuantity"] == 10
        assert d["BrokerQuantity"] == 7
        assert d["MissingQuantity"] == 3


class TestStrategyReconciliation:
    def test_is_reconciled_true(self):
        recs = [
            ReconciliationRecord(ticker="A", book_quantity=10, broker_quantity=10),
            ReconciliationRecord(ticker="B", book_quantity=5, broker_quantity=5),
        ]
        recon = StrategyReconciliation(records=recs)
        assert recon.is_reconciled is True

    def test_is_reconciled_false(self):
        recs = [
            ReconciliationRecord(ticker="A", book_quantity=10, broker_quantity=8),
        ]
        recon = StrategyReconciliation(records=recs)
        assert recon.is_reconciled is False

    def test_asdict(self):
        recs = [
            ReconciliationRecord(ticker="A", book_quantity=10, broker_quantity=10),
        ]
        recon = StrategyReconciliation(records=recs)
        result = recon.asdict()
        assert len(result) == 1
        assert result[0]["Ticker"] == "A"


class TestStrategyWeight:
    def test_asdict(self):
        w = StrategyWeight(ticker="RELIANCE", weight=0.6)
        d = w.asdict()
        assert d["Ticker"] == "RELIANCE"
        assert d["Weight"] == Decimal("0.6")


class TestStrategyWeights:
    def test_asdict(self):
        weights = StrategyWeights(
            weights=[
                StrategyWeight(ticker="RELIANCE", weight=0.6),
                StrategyWeight(ticker="TCS", weight=0.4),
            ],
            minimum_investment=10000.0,
        )
        d = weights.asdict()
        assert len(d["Weights"]) == 2
        assert d["Weights"][0]["Ticker"] == "RELIANCE"
        assert d["Weights"][1]["Ticker"] == "TCS"


class TestStrategyActionResultRecord:
    def test_order_quantity_positive(self):
        rec = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=5,
            post_money_quantity=10,
            last_trade_price=2500.0,
        )
        assert rec.order_quantity == 5

    def test_order_quantity_negative(self):
        rec = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=10,
            post_money_quantity=5,
            last_trade_price=2500.0,
        )
        assert rec.order_quantity == -5

    def test_transaction_type_buy(self):
        rec = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=5,
            post_money_quantity=10,
            last_trade_price=2500.0,
        )
        assert rec.transaction_type == TransactionType.BUY

    def test_transaction_type_sell(self):
        rec = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=10,
            post_money_quantity=5,
            last_trade_price=2500.0,
        )
        assert rec.transaction_type == TransactionType.SELL

    def test_value(self):
        rec = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=5,
            post_money_quantity=10,
            last_trade_price=2500.0,
        )
        assert rec.value == Decimal("12500.0")

    def test_asdict(self):
        rec = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=5,
            post_money_quantity=10,
            last_trade_price=2500.0,
        )
        d = rec.asdict()
        assert d["Ticker"] == "RELIANCE"
        assert d["PreMoneyQuantity"] == 5
        assert d["PostMoneyQuantity"] == 10
        assert d["OrderQuantity"] == 5
        assert d["LastTradePrice"] == Decimal("2500.0")
        assert d["Value"] == Decimal("12500.0")


class TestStrategyActionResult:
    def test_needs_execution_true(self):
        recs = [
            StrategyActionResultRecord(
                ticker="RELIANCE",
                pre_money_quantity=0,
                post_money_quantity=10,
                last_trade_price=2500.0,
            ),
        ]
        result = StrategyActionResult(records=recs)
        assert result.needs_execution is True

    def test_needs_execution_false(self):
        result = StrategyActionResult(records=[])
        assert result.needs_execution is False

    def test_value(self):
        recs = [
            StrategyActionResultRecord(
                ticker="RELIANCE",
                pre_money_quantity=0,
                post_money_quantity=10,
                last_trade_price=2500.0,
            ),
            StrategyActionResultRecord(
                ticker="TCS",
                pre_money_quantity=5,
                post_money_quantity=0,
                last_trade_price=3500.0,
            ),
        ]
        result = StrategyActionResult(records=recs)
        assert result.value == Decimal("25000.0") - Decimal("17500.0")

    def test_value_empty(self):
        result = StrategyActionResult(records=[])
        assert result.value == Decimal(0)

    def test_asdict(self):
        recs = [
            StrategyActionResultRecord(
                ticker="RELIANCE",
                pre_money_quantity=0,
                post_money_quantity=10,
                last_trade_price=2500.0,
            ),
        ]
        result = StrategyActionResult(records=recs, amount_offset=500.0)
        d = result.asdict()
        assert len(d["Records"]) == 1
        assert d["Value"] == Decimal("25000.0")
        assert d["AmountOffset"] == Decimal("500.0")


class TestNetInvestment:
    def test_asdict(self):
        ts = datetime.datetime(2024, 1, 1)
        ni = NetInvestment(timestamp=ts, addition=100000.0, withdrawal=0.0)
        d = ni.asdict()
        assert d["Addition"] == Decimal("100000.0")
        assert d["Withdrawal"] == Decimal("0.0")
        assert d["Timestamp"] == ts.timestamp()


class TestGain:
    def test_asdict(self):
        ts = datetime.datetime(2024, 1, 1)
        g = Gain(timestamp=ts, realised=2000.0, unrealised=5000.0)
        d = g.asdict()
        assert d["Realised"] == Decimal("2000.0")
        assert d["Unrealised"] == Decimal("5000.0")
        assert d["Timestamp"] == ts.timestamp()


class TestNetAssetValueRow:
    def test_current_value(self):
        ts = datetime.datetime(2024, 1, 1)
        row = NetAssetValueRow(
            timestamp=ts,
            addition=0.0,
            withdrawal=0.0,
            net_investment_amount=100000.0,
            units_bought=0.0,
            units_sold=0.0,
            balance_units=1000.0,
            realised=2000.0,
            unrealised=5000.0,
        )
        assert row.current_value == Decimal("107000.0")

    def test_nav(self):
        ts = datetime.datetime(2024, 1, 1)
        row = NetAssetValueRow(
            timestamp=ts,
            addition=0.0,
            withdrawal=0.0,
            net_investment_amount=100000.0,
            units_bought=0.0,
            units_sold=0.0,
            balance_units=1000.0,
            realised=0.0,
            unrealised=0.0,
        )
        assert row.nav == Decimal("100.0")

    def test_nav_zero_units(self):
        ts = datetime.datetime(2024, 1, 1)
        row = NetAssetValueRow(
            timestamp=ts,
            addition=0.0,
            withdrawal=0.0,
            net_investment_amount=0.0,
            units_bought=0.0,
            units_sold=0.0,
            balance_units=0.0,
            realised=0.0,
            unrealised=0.0,
        )
        assert row.nav == 0

    def test_asdict(self):
        ts = datetime.datetime(2024, 1, 1)
        row = NetAssetValueRow(
            timestamp=ts,
            addition=100000.0,
            withdrawal=0.0,
            net_investment_amount=100000.0,
            units_bought=1000.0,
            units_sold=0.0,
            balance_units=1000.0,
            realised=0.0,
            unrealised=0.0,
        )
        d = row.asdict()
        assert d["NetInvestmentAmount"] == Decimal("100000.0")
        assert d["BalanceUnits"] == Decimal("1000.0")
        assert d["NAV"] == Decimal("100.0")
        assert d["CurrentValue"] == Decimal("100000.0")


class TestNetAssetValue:
    def test_compute_empty_investments(self):
        nav = NetAssetValue(net_investment_records=[], gains=[])
        assert nav.compute() == []

    def test_compute_single_investment_no_gains(self):
        records = [
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 1),
                addition=100000.0,
                withdrawal=0.0,
            ),
        ]
        nav = NetAssetValue(net_investment_records=records, gains=[])
        rows = nav.compute()
        assert len(rows) == 1
        assert rows[0].net_investment_amount == Decimal("100000.0")
        assert rows[0].balance_units == Decimal("1000.0")
        assert rows[0].nav == Decimal("100.0")

    def test_compute_with_gains_and_investments(
        self, net_investment_records, sample_gains
    ):
        nav = NetAssetValue(
            net_investment_records=net_investment_records,
            gains=sample_gains,
        )
        rows = nav.compute()
        assert len(rows) >= 1
        assert rows[0].net_investment_amount == Decimal("100000.0")

    def test_compute_with_empty_gains(self, net_investment_records):
        nav = NetAssetValue(
            net_investment_records=net_investment_records,
            gains=[],
        )
        rows = nav.compute()
        assert len(rows) >= 1


class TestTradeRecord:
    def test_asdict(self):
        ts = datetime.datetime(2024, 1, 1, 10, 0)
        tr = TradeRecord(
            transaction_type=TransactionType.BUY,
            timestamp=ts,
            ticker="RELIANCE",
            quantity=10,
            price=2500.0,
        )
        d = tr.asdict()
        assert d["TransactionType"] == "buy"
        assert d["Ticker"] == "RELIANCE"
        assert d["Quantity"] == 10
        assert d["Price"] == Decimal("2500.0")
        assert "Date" in d


class TestTradeBalance:
    def test_asdict(self):
        ts = datetime.datetime(2024, 1, 1, 10, 0)
        tr = TradeRecord(
            transaction_type=TransactionType.BUY,
            timestamp=ts,
            ticker="RELIANCE",
            quantity=10,
            price=2500.0,
        )
        tb = TradeBalance(
            ticker="RELIANCE",
            balance_quantity=10,
            average_price=2500.0,
            realised_gains=0.0,
            quantity_sold=0,
            average_sell_price=0.0,
            average_buy_price=2500.0,
            trades=[tr],
        )
        d = tb.asdict()
        assert d["Ticker"] == "RELIANCE"
        assert d["BalanceQuantity"] == 10
        assert d["AveragePrice"] == Decimal("2500.0")
        assert len(d["Trades"]) == 1
