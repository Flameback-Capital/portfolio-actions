"""Tests for ``portfolio_actions.types``.

Source module: ``src/portfolio_actions/types.py``.
"""

from __future__ import annotations

import datetime
from dataclasses import FrozenInstanceError
from decimal import Decimal
from itertools import pairwise

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from portfolio_actions import (
    Gain,
    NetAssetValue,
    NetAssetValueRow,
    NetInvestment,
    ReconciliationRecord,
    StrategyActionResult,
    StrategyActionResultRecord,
    StrategyAsset,
    StrategyReconciliation,
    StrategyWeight,
    StrategyWeights,
    TradeBalance,
    TradeRecord,
    TransactionType,
    to_decimal,
)

ONE_DAY = datetime.timedelta(days=1)


class TestToDecimal:
    def test_decimal_is_returned_unchanged(self):
        value = Decimal("1.50")
        assert to_decimal(value) is value

    def test_int_becomes_decimal(self):
        result = to_decimal(5)
        assert isinstance(result, Decimal)
        assert result == Decimal(5)

    def test_float_goes_through_str_not_binary_expansion(self):
        # Decimal(0.1) would carry the binary float error; Decimal("0.1") must not.
        assert to_decimal(0.1) == Decimal("0.1")
        # Deliberate binary expansion: demonstrates the float path is avoided.
        assert to_decimal(0.1) != Decimal(0.1)  # noqa: RUF032

    def test_float_exact_value(self):
        assert to_decimal(2500.0) == Decimal("2500.0")

    @given(st.integers())
    def test_invariant_int_matches_decimal(self, value):
        assert to_decimal(value) == Decimal(value)

    @given(st.floats(allow_nan=False, allow_infinity=False))
    def test_invariant_float_matches_decimal_of_str(self, value):
        assert to_decimal(value) == Decimal(str(value))

    @given(st.decimals(allow_nan=False, allow_infinity=False))
    def test_invariant_decimal_is_identity(self, value):
        assert to_decimal(value) is value


class TestTransactionType:
    def test_values(self):
        assert TransactionType.BUY == "buy"
        assert TransactionType.SELL == "sell"
        assert TransactionType.BUY.value == "buy"


class TestStrategyAsset:
    def test_value(self):
        asset = StrategyAsset(
            ticker="TCS", quantity=2, last_trade_price=Decimal("3500.0")
        )
        assert asset.value == Decimal("7000.0")

    def test_is_frozen(self):
        asset = StrategyAsset(
            ticker="TCS", quantity=1, last_trade_price=Decimal("2500.0")
        )
        with pytest.raises(FrozenInstanceError):
            asset.quantity = 2  # type: ignore[misc]


class TestReconciliationRecord:
    def test_missing_quantity_positive(self):
        record = ReconciliationRecord(
            ticker="RELIANCE", book_quantity=10, broker_quantity=7
        )
        assert record.missing_quantity == 3

    def test_missing_quantity_zero(self):
        record = ReconciliationRecord(
            ticker="RELIANCE", book_quantity=10, broker_quantity=10
        )
        assert record.missing_quantity == 0

    def test_missing_quantity_clamped_at_zero(self):
        record = ReconciliationRecord(
            ticker="RELIANCE", book_quantity=5, broker_quantity=10
        )
        assert record.missing_quantity == 0

    def test_asdict(self):
        record = ReconciliationRecord(
            ticker="RELIANCE", book_quantity=10, broker_quantity=7
        )
        assert record.asdict() == {
            "Ticker": "RELIANCE",
            "BookQuantity": 10,
            "BrokerQuantity": 7,
            "MissingQuantity": 3,
        }


class TestStrategyReconciliation:
    def test_is_reconciled_when_all_match(self):
        reconciliation = StrategyReconciliation(
            records=[
                ReconciliationRecord(ticker="A", book_quantity=10, broker_quantity=10),
                ReconciliationRecord(ticker="B", book_quantity=5, broker_quantity=5),
            ]
        )
        assert reconciliation.is_reconciled is True

    def test_is_not_reconciled_when_any_missing(self):
        reconciliation = StrategyReconciliation(
            records=[
                ReconciliationRecord(ticker="A", book_quantity=10, broker_quantity=8),
            ]
        )
        assert reconciliation.is_reconciled is False

    def test_empty_is_reconciled(self):
        assert StrategyReconciliation(records=[]).is_reconciled is True

    def test_asdict(self):
        reconciliation = StrategyReconciliation(
            records=[
                ReconciliationRecord(ticker="A", book_quantity=10, broker_quantity=9),
            ]
        )
        assert reconciliation.asdict() == [
            {
                "Ticker": "A",
                "BookQuantity": 10,
                "BrokerQuantity": 9,
                "MissingQuantity": 1,
            }
        ]


class TestStrategyWeight:
    def test_asdict(self):
        weight = StrategyWeight(ticker="RELIANCE", weight=Decimal("0.6"))
        assert weight.asdict() == {"Ticker": "RELIANCE", "Weight": Decimal("0.6")}


class TestStrategyWeights:
    def test_asdict(self):
        weights = StrategyWeights(
            weights=[
                StrategyWeight(ticker="RELIANCE", weight=Decimal("0.6")),
                StrategyWeight(ticker="TCS", weight=Decimal("0.4")),
            ],
            minimum_investment=Decimal("10000.0"),
        )
        # asdict intentionally serialises only the weights, not the minimum.
        assert weights.asdict() == {
            "Weights": [
                {"Ticker": "RELIANCE", "Weight": Decimal("0.6")},
                {"Ticker": "TCS", "Weight": Decimal("0.4")},
            ]
        }


class TestStrategyActionResultRecord:
    def test_order_quantity_positive_is_a_buy(self):
        record = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=5,
            post_money_quantity=10,
            last_trade_price=Decimal("2500.0"),
        )
        assert record.order_quantity == 5
        assert record.transaction_type == TransactionType.BUY

    def test_order_quantity_negative_is_a_sell(self):
        record = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=10,
            post_money_quantity=5,
            last_trade_price=Decimal("2500.0"),
        )
        assert record.order_quantity == -5
        assert record.transaction_type == TransactionType.SELL

    def test_order_quantity_zero_is_reported_as_sell(self):
        record = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=10,
            post_money_quantity=10,
            last_trade_price=Decimal("2500.0"),
        )
        assert record.order_quantity == 0
        assert record.transaction_type == TransactionType.SELL

    def test_value(self):
        record = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=5,
            post_money_quantity=10,
            last_trade_price=Decimal("2500.0"),
        )
        assert record.value == Decimal("12500.0")

    def test_asdict(self):
        record = StrategyActionResultRecord(
            ticker="RELIANCE",
            pre_money_quantity=5,
            post_money_quantity=10,
            last_trade_price=Decimal("2500.0"),
        )
        assert record.asdict() == {
            "Ticker": "RELIANCE",
            "PreMoneyQuantity": 5,
            "PostMoneyQuantity": 10,
            "OrderQuantity": 5,
            "LastTradePrice": Decimal("2500.0"),
            "Value": Decimal("12500.0"),
        }


class TestStrategyActionResult:
    def test_needs_execution_when_records_present(self):
        result = StrategyActionResult(
            records=[
                StrategyActionResultRecord(
                    ticker="RELIANCE",
                    pre_money_quantity=0,
                    post_money_quantity=10,
                    last_trade_price=Decimal("2500.0"),
                )
            ]
        )
        assert result.needs_execution is True

    def test_needs_no_execution_when_empty(self):
        assert StrategyActionResult(records=[]).needs_execution is False

    def test_value_nets_buys_against_sells(self):
        result = StrategyActionResult(
            records=[
                StrategyActionResultRecord(
                    ticker="RELIANCE",
                    pre_money_quantity=0,
                    post_money_quantity=10,
                    last_trade_price=Decimal("2500.0"),
                ),
                StrategyActionResultRecord(
                    ticker="TCS",
                    pre_money_quantity=5,
                    post_money_quantity=0,
                    last_trade_price=Decimal("3500.0"),
                ),
            ]
        )
        assert result.value == Decimal("25000.0") - Decimal("17500.0")

    def test_value_empty_is_zero(self):
        assert StrategyActionResult(records=[]).value == Decimal(0)

    def test_asdict(self):
        result = StrategyActionResult(
            records=[
                StrategyActionResultRecord(
                    ticker="RELIANCE",
                    pre_money_quantity=0,
                    post_money_quantity=10,
                    last_trade_price=Decimal("2500.0"),
                )
            ],
            amount_offset=Decimal("500.0"),
        )
        assert result.asdict() == {
            "Records": [
                {
                    "Ticker": "RELIANCE",
                    "PreMoneyQuantity": 0,
                    "PostMoneyQuantity": 10,
                    "OrderQuantity": 10,
                    "LastTradePrice": Decimal("2500.0"),
                    "Value": Decimal("25000.0"),
                }
            ],
            "Value": Decimal("25000.0"),
            "AmountOffset": Decimal("500.0"),
        }


class TestNetInvestment:
    def test_asdict(self):
        timestamp = datetime.datetime(2024, 1, 1)
        record = NetInvestment(
            timestamp=timestamp,
            addition=Decimal("100000.0"),
            withdrawal=Decimal("0.0"),
        )
        assert record.asdict() == {
            "Timestamp": timestamp.timestamp(),
            "Addition": Decimal("100000.0"),
            "Withdrawal": Decimal("0.0"),
        }


class TestGain:
    def test_asdict(self):
        timestamp = datetime.datetime(2024, 1, 1)
        gain = Gain(
            timestamp=timestamp,
            realised=Decimal("2000.0"),
            unrealised=Decimal("5000.0"),
        )
        assert gain.asdict() == {
            "Timestamp": timestamp.timestamp(),
            "Realised": Decimal("2000.0"),
            "Unrealised": Decimal("5000.0"),
        }


def _make_row(**overrides) -> NetAssetValueRow:
    fields = {
        "timestamp": datetime.datetime(2024, 1, 1),
        "addition": Decimal("0.0"),
        "withdrawal": Decimal("0.0"),
        "net_investment_amount": Decimal("100000.0"),
        "units_bought": Decimal("0.0"),
        "units_sold": Decimal("0.0"),
        "balance_units": Decimal("1000.0"),
        "realised": Decimal("0.0"),
        "unrealised": Decimal("0.0"),
    }
    fields.update(overrides)
    return NetAssetValueRow(**fields)


class TestNetAssetValueRow:
    def test_current_value_sums_realised_unrealised_and_net(self):
        row = _make_row(
            net_investment_amount=Decimal("100000.0"),
            realised=Decimal("2000.0"),
            unrealised=Decimal("5000.0"),
        )
        assert row.current_value == Decimal("107000.0")

    def test_nav_is_current_value_per_unit(self):
        row = _make_row(
            net_investment_amount=Decimal("100000.0"),
            balance_units=Decimal("1000.0"),
        )
        assert row.nav == Decimal("100.0")

    def test_nav_zero_when_no_units(self):
        row = _make_row(
            net_investment_amount=Decimal("0.0"),
            balance_units=Decimal("0.0"),
        )
        assert row.nav == Decimal(0)

    def test_asdict(self):
        timestamp = datetime.datetime(2024, 1, 1)
        row = _make_row(
            timestamp=timestamp,
            addition=Decimal("100000.0"),
            units_bought=Decimal("1000.0"),
        )
        assert row.asdict() == {
            "Timestamp": timestamp.timestamp(),
            "Addition": Decimal("100000.0"),
            "Withdrawal": Decimal("0.0"),
            "NetInvestmentAmount": Decimal("100000.0"),
            "UnitsBought": Decimal("1000.0"),
            "UnitsSold": Decimal("0.0"),
            "BalanceUnits": Decimal("1000.0"),
            "Realised": Decimal("0.0"),
            "Unrealised": Decimal("0.0"),
            "CurrentValue": Decimal("100000.0"),
            "NAV": Decimal("100.0"),
        }


class TestNetAssetValueCompute:
    def test_empty_investments_returns_empty(self):
        assert NetAssetValue(net_investment_records=[], gains=[]).compute() == []

    def test_single_investment_without_gains(self):
        nav = NetAssetValue(
            net_investment_records=[
                NetInvestment(
                    timestamp=datetime.datetime(2024, 1, 1),
                    addition=Decimal("100000.0"),
                    withdrawal=Decimal("0.0"),
                )
            ],
            gains=[],
        )
        rows = nav.compute()

        assert len(rows) == 1
        row = rows[0]
        assert row.timestamp == datetime.datetime(2024, 1, 1)
        assert row.net_investment_amount == Decimal("100000.0")
        assert row.units_bought == Decimal(0)
        assert row.units_sold == Decimal(0)
        assert row.balance_units == Decimal("1000.0")
        assert row.current_value == Decimal("100000.0")
        assert row.nav == Decimal("100.0")

    def test_single_investment_with_later_gain(self):
        # 100000 opening at 100/unit; a gain on day 3 moves NAV to
        # (2000 + 3000 + 100000) / 1000 = 105.
        nav = NetAssetValue(
            net_investment_records=[
                NetInvestment(
                    timestamp=datetime.datetime(2024, 1, 1),
                    addition=Decimal("100000.0"),
                    withdrawal=Decimal("0.0"),
                )
            ],
            gains=[
                Gain(
                    timestamp=datetime.datetime(2024, 1, 3),
                    realised=Decimal("2000.0"),
                    unrealised=Decimal("3000.0"),
                )
            ],
        )
        rows = nav.compute()

        assert [row.timestamp for row in rows] == [
            datetime.datetime(2024, 1, 1),
            datetime.datetime(2024, 1, 2),
            datetime.datetime(2024, 1, 3),
        ]
        assert rows[0].nav == Decimal(100)
        assert rows[1].nav == Decimal(100)
        assert rows[2].realised == Decimal("2000.0")
        assert rows[2].unrealised == Decimal("3000.0")
        assert rows[2].current_value == Decimal("105000.0")
        assert rows[2].nav == Decimal(105)

    def test_addition_on_a_zero_nav_day_buys_no_units(self):
        # Opening cash of 0 leaves NAV at 0, so a later addition cannot buy
        # units (division by a zero NAV is skipped).
        records = [
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 15),
                addition=Decimal("0.0"),
                withdrawal=Decimal("0.0"),
            ),
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 10),
                addition=Decimal("50000.0"),
                withdrawal=Decimal("0.0"),
            ),
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 1),
                addition=Decimal("0.0"),
                withdrawal=Decimal("0.0"),
            ),
        ]
        rows = NetAssetValue(net_investment_records=records, gains=[]).compute()

        assert len(rows) == 15  # Jan 1 .. Jan 15
        addition_row = next(
            row for row in rows if row.timestamp == datetime.datetime(2024, 1, 10)
        )
        assert addition_row.addition == Decimal("50000.0")
        assert addition_row.units_bought == Decimal(0)
        assert addition_row.balance_units == Decimal(0)
        assert addition_row.net_investment_amount == Decimal("50000.0")
        assert addition_row.nav == Decimal(0)

    @given(
        opening=st.decimals(
            min_value=Decimal(1),
            max_value=Decimal(1000000),
            places=2,
            allow_nan=False,
            allow_infinity=False,
        ),
        realised=st.decimals(
            min_value=Decimal(-10000),
            max_value=Decimal(10000),
            places=2,
            allow_nan=False,
            allow_infinity=False,
        ),
        unrealised=st.decimals(
            min_value=Decimal(-10000),
            max_value=Decimal(10000),
            places=2,
            allow_nan=False,
            allow_infinity=False,
        ),
    )
    @settings(max_examples=50)
    def test_invariant_rows_are_daily_and_telescope_units(
        self, opening, realised, unrealised
    ):
        start = datetime.datetime(2024, 1, 1)
        rows = NetAssetValue(
            net_investment_records=[
                NetInvestment(
                    timestamp=start, addition=opening, withdrawal=Decimal("0.0")
                )
            ],
            gains=[
                Gain(
                    timestamp=start + 3 * ONE_DAY,
                    realised=realised,
                    unrealised=unrealised,
                )
            ],
        ).compute()

        assert len(rows) == 4  # Jan 1 .. Jan 4
        for previous, current in pairwise(rows):
            assert current.timestamp - previous.timestamp == ONE_DAY
            assert (
                current.balance_units
                == previous.balance_units + current.units_bought - current.units_sold
            )
        for row in rows:
            if row.balance_units == 0:
                assert row.nav == Decimal(0)
            else:
                assert row.nav == row.current_value / row.balance_units

    def test_multi_record_net_investment_is_chronologically_cumulative(
        self, net_investment_records, sample_gains
    ):
        rows = NetAssetValue(
            net_investment_records=net_investment_records,
            gains=sample_gains,
        ).compute()

        for row in rows:
            expected = sum(
                (
                    record.addition - record.withdrawal
                    for record in net_investment_records
                    if record.timestamp <= row.timestamp
                ),
                Decimal(0),
            )
            assert row.net_investment_amount == expected

    def test_multi_record_gains_are_applied_on_their_date(
        self, net_investment_records, sample_gains
    ):
        rows = {
            row.timestamp: row
            for row in NetAssetValue(
                net_investment_records=net_investment_records,
                gains=sample_gains,
            ).compute()
        }

        jan1 = rows[datetime.datetime(2024, 1, 1)]
        assert jan1.realised == Decimal("0.0")
        assert jan1.unrealised == Decimal("5000.0")

        jan15 = rows[datetime.datetime(2024, 1, 15)]
        assert jan15.realised == Decimal("2000.0")
        assert jan15.unrealised == Decimal("7000.0")

        feb1 = rows[datetime.datetime(2024, 2, 1)]
        assert feb1.realised == Decimal("2000.0")
        assert feb1.unrealised == Decimal("3000.0")

    def test_all_descending_records_and_gains_are_applied(self):
        # Regression: compute() used to walk its descending inputs forward,
        # dropping the newest investment and every gain but the newest.
        records = [
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 20),
                addition=Decimal("0.0"),
                withdrawal=Decimal("10000.0"),
            ),
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 15),
                addition=Decimal("0.0"),
                withdrawal=Decimal("30000.0"),
            ),
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 10),
                addition=Decimal("50000.0"),
                withdrawal=Decimal("0.0"),
            ),
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 1),
                addition=Decimal("100000.0"),
                withdrawal=Decimal("0.0"),
            ),
        ]
        gains = [
            Gain(
                timestamp=datetime.datetime(2024, 1, 20),
                realised=Decimal("4000.0"),
                unrealised=Decimal("6000.0"),
            ),
            Gain(
                timestamp=datetime.datetime(2024, 1, 10),
                realised=Decimal("1000.0"),
                unrealised=Decimal("2000.0"),
            ),
        ]
        rows = {
            row.timestamp: row
            for row in NetAssetValue(
                net_investment_records=records, gains=gains
            ).compute()
        }

        assert rows[datetime.datetime(2024, 1, 1)].net_investment_amount == Decimal(
            "100000.0"
        )
        assert rows[datetime.datetime(2024, 1, 10)].net_investment_amount == Decimal(
            "150000.0"
        )
        assert rows[datetime.datetime(2024, 1, 15)].net_investment_amount == Decimal(
            "120000.0"
        )
        # The newest record (a withdrawal) must still be applied.
        assert rows[datetime.datetime(2024, 1, 20)].net_investment_amount == Decimal(
            "110000.0"
        )

        # Each gain lands on its own date and is carried forward.
        assert rows[datetime.datetime(2024, 1, 1)].realised == Decimal(0)
        assert rows[datetime.datetime(2024, 1, 10)].realised == Decimal("1000.0")
        assert rows[datetime.datetime(2024, 1, 15)].realised == Decimal("1000.0")
        assert rows[datetime.datetime(2024, 1, 20)].realised == Decimal("4000.0")
        assert rows[datetime.datetime(2024, 1, 20)].unrealised == Decimal("6000.0")

    def test_gain_on_opening_day_seeds_base_row(self):
        rows = NetAssetValue(
            net_investment_records=[
                NetInvestment(
                    timestamp=datetime.datetime(2024, 1, 1),
                    addition=Decimal("100000.0"),
                    withdrawal=Decimal("0.0"),
                )
            ],
            gains=[
                Gain(
                    timestamp=datetime.datetime(2024, 1, 1),
                    realised=Decimal("500.0"),
                    unrealised=Decimal("1500.0"),
                )
            ],
        ).compute()

        assert rows[0].realised == Decimal("500.0")
        assert rows[0].unrealised == Decimal("1500.0")
        assert rows[0].nav == Decimal(102)  # (500 + 1500 + 100000) / 1000

    def test_input_order_does_not_affect_output(self):
        ascending = [
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 1),
                addition=Decimal("100000.0"),
                withdrawal=Decimal("0.0"),
            ),
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 10),
                addition=Decimal("0.0"),
                withdrawal=Decimal("25000.0"),
            ),
        ]
        gains = [
            Gain(
                timestamp=datetime.datetime(2024, 1, 10),
                realised=Decimal("1000.0"),
                unrealised=Decimal("2000.0"),
            )
        ]

        rows_ascending = NetAssetValue(
            net_investment_records=ascending, gains=gains
        ).compute()
        rows_descending = NetAssetValue(
            net_investment_records=list(reversed(ascending)), gains=gains
        ).compute()

        assert [row.asdict() for row in rows_ascending] == [
            row.asdict() for row in rows_descending
        ]


class TestTradeRecord:
    def test_asdict(self):
        timestamp = datetime.datetime(2024, 1, 1, 10, 0)
        record = TradeRecord(
            transaction_type=TransactionType.BUY,
            timestamp=timestamp,
            ticker="RELIANCE",
            quantity=10,
            price=Decimal("2500.0"),
        )
        assert record.asdict() == {
            "TransactionType": "buy",
            "Date": timestamp.isoformat(),
            "Ticker": "RELIANCE",
            "Quantity": 10,
            "Price": Decimal("2500.0"),
        }


class TestTradeBalance:
    def test_asdict(self):
        trade = TradeRecord(
            transaction_type=TransactionType.BUY,
            timestamp=datetime.datetime(2024, 1, 1, 10, 0),
            ticker="RELIANCE",
            quantity=10,
            price=Decimal("2500.0"),
        )
        balance = TradeBalance(
            ticker="RELIANCE",
            balance_quantity=10,
            average_price=Decimal("2500.0"),
            realised_gains=Decimal("0.0"),
            quantity_sold=0,
            average_sell_price=Decimal("0.0"),
            average_buy_price=Decimal("2500.0"),
            trades=[trade],
        )
        assert balance.asdict() == {
            "Ticker": "RELIANCE",
            "BalanceQuantity": 10,
            "AveragePrice": Decimal("2500.0"),
            "RealisedGains": Decimal("0.0"),
            "QuantitySold": 0,
            "AverageSellPrice": Decimal("0.0"),
            "AverageBuyPrice": Decimal("2500.0"),
            "Trades": [trade.asdict()],
        }


# ---------------------------------------------------------------------------
# Validation: __post_init__ type and range checks
# ---------------------------------------------------------------------------


class TestStrategyAssetValidation:
    def test_rejects_non_str_ticker(self):
        with pytest.raises(TypeError):
            StrategyAsset(ticker=123, quantity=1, last_trade_price=Decimal(1))

    def test_rejects_non_int_quantity(self):
        with pytest.raises(TypeError):
            StrategyAsset(ticker="X", quantity=1.5, last_trade_price=Decimal(1))

    def test_rejects_bool_quantity(self):
        with pytest.raises(TypeError):
            StrategyAsset(ticker="X", quantity=True, last_trade_price=Decimal(1))

    def test_rejects_negative_quantity(self):
        with pytest.raises(ValueError):
            StrategyAsset(ticker="X", quantity=-1, last_trade_price=Decimal(1))

    def test_rejects_non_numeric_price(self):
        with pytest.raises(TypeError):
            StrategyAsset(ticker="X", quantity=1, last_trade_price="2500")

    def test_rejects_negative_price(self):
        with pytest.raises(ValueError):
            StrategyAsset(ticker="X", quantity=1, last_trade_price=Decimal(-1))


class TestReconciliationRecordValidation:
    def test_rejects_non_str_ticker(self):
        with pytest.raises(TypeError):
            ReconciliationRecord(ticker=1, book_quantity=1, broker_quantity=1)

    def test_rejects_non_int_quantities(self):
        with pytest.raises(TypeError):
            ReconciliationRecord(ticker="X", book_quantity=1.0, broker_quantity=1)

    def test_rejects_negative_book_quantity(self):
        with pytest.raises(ValueError):
            ReconciliationRecord(ticker="X", book_quantity=-1, broker_quantity=1)

    def test_rejects_negative_broker_quantity(self):
        with pytest.raises(ValueError):
            ReconciliationRecord(ticker="X", book_quantity=1, broker_quantity=-1)


class TestStrategyReconciliationValidation:
    def test_rejects_non_list_records(self):
        with pytest.raises(TypeError):
            StrategyReconciliation(records=(1, 2))

    def test_rejects_wrong_element_type(self):
        with pytest.raises(TypeError):
            StrategyReconciliation(records=[object()])


class TestStrategyWeightValidation:
    def test_rejects_non_str_ticker(self):
        with pytest.raises(TypeError):
            StrategyWeight(ticker=1, weight=Decimal("0.5"))

    def test_rejects_non_numeric_weight(self):
        with pytest.raises(TypeError):
            StrategyWeight(ticker="X", weight="0.5")

    def test_rejects_zero_weight(self):
        with pytest.raises(ValueError):
            StrategyWeight(ticker="X", weight=Decimal(0))

    def test_rejects_negative_weight(self):
        with pytest.raises(ValueError):
            StrategyWeight(ticker="X", weight=Decimal("-0.1"))

    def test_rejects_weight_above_one(self):
        with pytest.raises(ValueError):
            StrategyWeight(ticker="X", weight=Decimal("1.1"))

    def test_accepts_boundary_weights(self):
        assert StrategyWeight(ticker="X", weight=Decimal(1)).weight == Decimal(1)
        assert StrategyWeight(ticker="X", weight=Decimal("0.0001")).weight > 0


class TestStrategyWeightsValidation:
    def test_rejects_empty_weights(self):
        with pytest.raises(ValueError):
            StrategyWeights(weights=[], minimum_investment=Decimal(0))

    def test_rejects_weights_not_summing_to_one(self):
        with pytest.raises(ValueError):
            StrategyWeights(
                weights=[
                    StrategyWeight(ticker="A", weight=Decimal("0.6")),
                    StrategyWeight(ticker="B", weight=Decimal("0.3")),
                ],
                minimum_investment=Decimal(0),
            )

    def test_accepts_weights_within_tolerance(self):
        # 0.999999 is within the 1e-6 absolute tolerance of 1.
        weights = StrategyWeights(
            weights=[
                StrategyWeight(ticker="A", weight=Decimal("0.111111")),
                StrategyWeight(ticker="B", weight=Decimal("0.333333")),
                StrategyWeight(ticker="C", weight=Decimal("0.555555")),
            ],
            minimum_investment=Decimal(0),
        )
        assert len(weights.weights) == 3

    def test_rejects_wrong_element_type(self):
        with pytest.raises(TypeError):
            StrategyWeights(weights=[object()], minimum_investment=Decimal(0))

    def test_rejects_negative_minimum_investment(self):
        with pytest.raises(ValueError):
            StrategyWeights(
                weights=[StrategyWeight(ticker="A", weight=Decimal(1))],
                minimum_investment=Decimal(-1),
            )

    def test_rejects_non_numeric_minimum_investment(self):
        with pytest.raises(TypeError):
            StrategyWeights(
                weights=[StrategyWeight(ticker="A", weight=Decimal(1))],
                minimum_investment="100",
            )


class TestStrategyActionResultRecordValidation:
    def test_rejects_negative_pre_money_quantity(self):
        with pytest.raises(ValueError):
            StrategyActionResultRecord(ticker="X", pre_money_quantity=-1)

    def test_rejects_negative_post_money_quantity(self):
        with pytest.raises(ValueError):
            StrategyActionResultRecord(ticker="X", post_money_quantity=-1)

    def test_rejects_non_int_quantities(self):
        with pytest.raises(TypeError):
            StrategyActionResultRecord(ticker="X", pre_money_quantity=1.0)

    def test_rejects_negative_last_trade_price(self):
        with pytest.raises(ValueError):
            StrategyActionResultRecord(ticker="X", last_trade_price=Decimal(-1))

    def test_rejects_non_str_ticker(self):
        with pytest.raises(TypeError):
            StrategyActionResultRecord(ticker=1)


class TestStrategyActionResultValidation:
    def test_rejects_non_list_records(self):
        with pytest.raises(TypeError):
            StrategyActionResult(records=(1,))

    def test_rejects_wrong_element_type(self):
        with pytest.raises(TypeError):
            StrategyActionResult(records=[object()])

    def test_rejects_non_numeric_amount_offset(self):
        with pytest.raises(TypeError):
            StrategyActionResult(records=[], amount_offset="5")


class TestNetInvestmentValidation:
    def test_rejects_non_datetime_timestamp(self):
        with pytest.raises(TypeError):
            NetInvestment(
                timestamp="2024-01-01", addition=Decimal(0), withdrawal=Decimal(0)
            )

    def test_rejects_negative_addition(self):
        with pytest.raises(ValueError):
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 1),
                addition=Decimal(-1),
                withdrawal=Decimal(0),
            )

    def test_rejects_negative_withdrawal(self):
        with pytest.raises(ValueError):
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 1),
                addition=Decimal(0),
                withdrawal=Decimal(-1),
            )

    def test_rejects_non_numeric_addition(self):
        with pytest.raises(TypeError):
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 1),
                addition="100",
                withdrawal=Decimal(0),
            )

    def test_rejects_non_finite_amounts(self):
        with pytest.raises(ValueError):
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 1),
                addition=Decimal("NaN"),
                withdrawal=Decimal(0),
            )
        with pytest.raises(TypeError):
            NetInvestment(
                timestamp=datetime.datetime(2024, 1, 1),
                addition=float("inf"),
                withdrawal=Decimal(0),
            )


class TestGainValidation:
    def test_rejects_non_datetime_timestamp(self):
        with pytest.raises(TypeError):
            Gain(timestamp=1, realised=Decimal(0), unrealised=Decimal(0))

    def test_rejects_non_numeric_values(self):
        with pytest.raises(TypeError):
            Gain(
                timestamp=datetime.datetime(2024, 1, 1),
                realised="1",
                unrealised=Decimal(0),
            )

    def test_allows_negative_gains(self):
        gain = Gain(
            timestamp=datetime.datetime(2024, 1, 1),
            realised=Decimal(-5),
            unrealised=Decimal(-10),
        )
        assert gain.realised == Decimal(-5)


class TestNetAssetValueRowValidation:
    def test_rejects_non_datetime_timestamp(self):
        with pytest.raises(TypeError):
            _make_row(timestamp="2024-01-01")

    def test_rejects_negative_addition(self):
        with pytest.raises(ValueError):
            _make_row(addition=Decimal(-1))

    def test_rejects_negative_withdrawal(self):
        with pytest.raises(ValueError):
            _make_row(withdrawal=Decimal(-1))

    def test_rejects_negative_units_bought(self):
        with pytest.raises(ValueError):
            _make_row(units_bought=Decimal(-1))

    def test_rejects_negative_units_sold(self):
        with pytest.raises(ValueError):
            _make_row(units_sold=Decimal(-1))

    def test_rejects_non_numeric_field(self):
        with pytest.raises(TypeError):
            _make_row(balance_units="10")

    def test_allows_signed_derived_fields(self):
        row = _make_row(
            net_investment_amount=Decimal(-100),
            balance_units=Decimal(-1),
            realised=Decimal(-5),
            unrealised=Decimal(-5),
        )
        assert row.balance_units == Decimal(-1)


class TestNetAssetValueValidation:
    def test_rejects_non_list_investments(self):
        with pytest.raises(TypeError):
            NetAssetValue(net_investment_records=(1,), gains=[])

    def test_rejects_wrong_investment_element(self):
        with pytest.raises(TypeError):
            NetAssetValue(net_investment_records=[object()], gains=[])

    def test_rejects_wrong_gain_element(self):
        with pytest.raises(TypeError):
            NetAssetValue(net_investment_records=[], gains=[object()])


class TestTradeRecordValidation:
    def test_rejects_wrong_transaction_type(self):
        with pytest.raises(TypeError):
            TradeRecord(
                transaction_type="buy",
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="X",
                quantity=1,
                price=Decimal(1),
            )

    def test_rejects_non_datetime_timestamp(self):
        with pytest.raises(TypeError):
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=1,
                ticker="X",
                quantity=1,
                price=Decimal(1),
            )

    def test_rejects_non_str_ticker(self):
        with pytest.raises(TypeError):
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker=1,
                quantity=1,
                price=Decimal(1),
            )

    def test_rejects_non_positive_quantity(self):
        with pytest.raises(ValueError):
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="X",
                quantity=0,
                price=Decimal(1),
            )

    def test_rejects_negative_price(self):
        with pytest.raises(ValueError):
            TradeRecord(
                transaction_type=TransactionType.BUY,
                timestamp=datetime.datetime(2024, 1, 1),
                ticker="X",
                quantity=1,
                price=Decimal(-1),
            )


class TestTradeBalanceValidation:
    def _make(self, **overrides) -> TradeBalance:
        fields = {
            "ticker": "X",
            "balance_quantity": 10,
            "average_price": Decimal(100),
            "realised_gains": Decimal(0),
            "quantity_sold": 0,
            "average_sell_price": Decimal(0),
            "average_buy_price": Decimal(100),
            "trades": [],
        }
        fields.update(overrides)
        return TradeBalance(**fields)

    def test_rejects_negative_average_price(self):
        with pytest.raises(ValueError):
            self._make(average_price=Decimal(-1))

    def test_rejects_negative_quantity_sold(self):
        with pytest.raises(ValueError):
            self._make(quantity_sold=-1)

    def test_rejects_wrong_trade_element(self):
        with pytest.raises(TypeError):
            self._make(trades=[object()])

    def test_allows_negative_balance_quantity_and_gains(self):
        balance = self._make(balance_quantity=-5, realised_gains=Decimal(-100))
        assert balance.balance_quantity == -5
        assert balance.realised_gains == Decimal(-100)
