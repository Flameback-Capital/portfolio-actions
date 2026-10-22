"""Tests for ``portfolio_actions.main``.

Source module: ``src/portfolio_actions/main.py``.
"""

from __future__ import annotations

import datetime
from collections import deque
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from portfolio_actions import (
    DeltaValue,
    StrategyActionResult,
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
from portfolio_actions.main import _weighted_average

# ---------------------------------------------------------------------------
# Independent FIFO reference used for differential testing of
# generate_trade_balances. Deliberately written with different data
# structures from the production implementation.
# ---------------------------------------------------------------------------


def reference_trade_balances(
    trades: list[TradeRecord],
) -> dict[str, tuple[Decimal, int]]:
    """Return ``{ticker: (realised_gains, quantity_sold)}``.

    Matches sells against the earliest open buys (FIFO). Only the matched
    sell quantities and their realised gain are modelled here, because the
    production balance has a separate quirk (see
    ``test_short_then_later_buy_should_net_flat``).
    """
    result: dict[str, tuple[Decimal, int]] = {}
    for ticker in sorted({trade.ticker for trade in trades}):
        open_lots: deque[list] = deque()  # [remaining_qty, price]
        realised = Decimal(0)
        sold = 0
        for trade in [t for t in trades if t.ticker == ticker]:
            if trade.transaction_type == TransactionType.BUY:
                open_lots.append([trade.quantity, trade.price])
                continue
            remaining = trade.quantity
            while remaining > 0 and open_lots:
                matched = min(remaining, open_lots[0][0])
                realised += (trade.price - open_lots[0][1]) * matched
                sold += matched
                remaining -= matched
                if matched == open_lots[0][0]:
                    open_lots.popleft()
                else:
                    open_lots[0][0] -= matched
        result[ticker] = (realised, sold)
    return result


def _trade(
    transaction_type: TransactionType,
    ticker: str,
    quantity: int,
    price: str,
    day: int = 1,
) -> TradeRecord:
    return TradeRecord(
        transaction_type=transaction_type,
        timestamp=datetime.datetime(2024, 1, day),
        ticker=ticker,
        quantity=quantity,
        price=Decimal(price),
    )


class TestGenerateTradeBalances:
    def test_empty_trades(self):
        assert generate_trade_balances([]) == []

    def test_single_buy(self):
        result = generate_trade_balances([
            _trade(TransactionType.BUY, "RELIANCE", 10, "2500.0")
        ])

        assert len(result) == 1
        balance = result[0]
        assert balance.ticker == "RELIANCE"
        assert balance.balance_quantity == 10
        assert balance.average_price == Decimal("2500.0")
        assert balance.realised_gains == Decimal("0.0")
        assert balance.quantity_sold == 0
        assert balance.average_sell_price == Decimal("0.0")
        assert balance.average_buy_price == Decimal("0.0")

    def test_buy_then_sell_realises_gain(self):
        result = generate_trade_balances([
            _trade(TransactionType.BUY, "RELIANCE", 10, "2500.0", day=1),
            _trade(TransactionType.SELL, "RELIANCE", 5, "2700.0", day=2),
        ])

        balance = result[0]
        assert balance.balance_quantity == 5
        assert balance.realised_gains == Decimal("1000.0")  # 5 * (2700 - 2500)
        assert balance.quantity_sold == 5
        assert balance.average_sell_price == Decimal("2700.0")
        assert balance.average_buy_price == Decimal("2500.0")
        assert balance.average_price == Decimal("2500.0")

    def test_multiple_buys_one_sell_uses_fifo_cost(self):
        result = generate_trade_balances([
            _trade(TransactionType.BUY, "RELIANCE", 10, "2500.0", day=1),
            _trade(TransactionType.BUY, "RELIANCE", 5, "2600.0", day=2),
            _trade(TransactionType.SELL, "RELIANCE", 7, "2700.0", day=3),
        ])

        balance = result[0]
        assert balance.balance_quantity == 8
        assert balance.quantity_sold == 7
        # 7 shares come off the first lot: 7 * (2700 - 2500).
        assert balance.realised_gains == Decimal("1400.0")
        # Remaining lot: 3 @ 2500 + 5 @ 2600 -> 8 @ 2562.5.
        assert balance.average_price == Decimal("20500.0") / Decimal(8)

    def test_fifo_matching_spans_lots(self):
        result = generate_trade_balances([
            _trade(TransactionType.BUY, "RELIANCE", 5, "2000.0", day=1),
            _trade(TransactionType.BUY, "RELIANCE", 5, "3000.0", day=2),
            _trade(TransactionType.SELL, "RELIANCE", 6, "3500.0", day=3),
        ])

        balance = result[0]
        assert balance.balance_quantity == 4
        assert balance.quantity_sold == 6
        assert balance.realised_gains == Decimal(5) * Decimal("1500.0") + Decimal(
            1
        ) * Decimal("500.0")
        assert balance.average_buy_price == Decimal("13000.0") / Decimal(6)
        assert balance.average_price == Decimal("3000.0")

    def test_multiple_tickers_are_separated(self):
        result = generate_trade_balances([
            _trade(TransactionType.BUY, "RELIANCE", 10, "2500.0"),
            _trade(TransactionType.BUY, "TCS", 5, "3500.0"),
        ])

        assert [balance.ticker for balance in result] == ["RELIANCE", "TCS"]
        assert result[0].balance_quantity == 10
        assert result[1].balance_quantity == 5

    def test_sell_without_holdings_opens_a_short(self):
        result = generate_trade_balances([
            _trade(TransactionType.SELL, "RELIANCE", 5, "2500.0")
        ])

        balance = result[0]
        assert balance.balance_quantity == -5
        assert balance.average_price == Decimal("2500.0")
        assert balance.realised_gains == Decimal("0.0")
        assert balance.quantity_sold == 0

    def test_tickers_sorted_alphabetically(self):
        result = generate_trade_balances([
            _trade(TransactionType.BUY, "TCS", 5, "3500.0"),
            _trade(TransactionType.BUY, "RELIANCE", 10, "2500.0"),
        ])

        assert [balance.ticker for balance in result] == ["RELIANCE", "TCS"]

    def test_trades_preserved_per_ticker(self):
        trades = [
            _trade(TransactionType.BUY, "RELIANCE", 10, "2500.0", day=1),
            _trade(TransactionType.SELL, "RELIANCE", 5, "2700.0", day=2),
        ]
        result = generate_trade_balances(trades)

        assert result[0].trades == trades

    @given(
        buy_quantities=st.lists(
            st.integers(min_value=1, max_value=100), min_size=1, max_size=5
        ),
        sell_ratio=st.integers(min_value=0, max_value=100),
    )
    def test_invariant_balance_is_buys_minus_sells_for_long_only(
        self, buy_quantities, sell_ratio
    ):
        bought = sum(buy_quantities)
        sold = bought * sell_ratio // 100  # 0 <= sold <= bought

        trades = [
            _trade(TransactionType.BUY, "X", qty, "100.0") for qty in buy_quantities
        ]
        if sold:
            trades.append(_trade(TransactionType.SELL, "X", sold, "120.0"))

        balance = generate_trade_balances(trades)[0]
        assert balance.balance_quantity == bought - sold
        assert balance.quantity_sold == sold

    @settings(max_examples=75)
    @given(
        st.lists(
            st.tuples(
                st.sampled_from([TransactionType.BUY, TransactionType.SELL]),
                st.sampled_from(["AAA", "BBB", "CCC"]),
                st.integers(min_value=1, max_value=50),
                st.decimals(
                    min_value=Decimal(1),
                    max_value=Decimal(5000),
                    places=2,
                    allow_nan=False,
                    allow_infinity=False,
                ),
                st.integers(min_value=1, max_value=10),
            ),
            max_size=20,
        )
    )
    def test_invariant_fifo_matching_matches_reference(self, raw_trades):
        trades = [
            _trade(ttype, ticker, qty, str(price), day=day)
            for ttype, ticker, qty, price, day in raw_trades
        ]
        trades.sort(key=lambda trade: trade.timestamp)
        expected = reference_trade_balances(trades)

        for balance in generate_trade_balances(trades):
            want_gains, want_sold = expected[balance.ticker]
            assert balance.realised_gains == want_gains
            assert balance.quantity_sold == want_sold


class TestGetReconciliation:
    def test_all_match(self):
        assets = [
            StrategyAsset(
                ticker="RELIANCE", quantity=10, last_trade_price=Decimal("2500.0")
            ),
            StrategyAsset(ticker="TCS", quantity=5, last_trade_price=Decimal("3500.0")),
        ]
        result = get_reconciliation(assets, {"RELIANCE": 10, "TCS": 5})

        assert isinstance(result, StrategyReconciliation)
        assert result.is_reconciled is True
        assert result.asdict() == [
            {
                "Ticker": "RELIANCE",
                "BookQuantity": 10,
                "BrokerQuantity": 10,
                "MissingQuantity": 0,
            },
            {
                "Ticker": "TCS",
                "BookQuantity": 5,
                "BrokerQuantity": 5,
                "MissingQuantity": 0,
            },
        ]

    def test_missing_at_broker(self):
        assets = [
            StrategyAsset(
                ticker="RELIANCE", quantity=10, last_trade_price=Decimal("2500.0")
            )
        ]
        result = get_reconciliation(assets, {"RELIANCE": 7})

        assert result.is_reconciled is False
        assert result.records[0].missing_quantity == 3

    def test_ticker_absent_from_broker_is_fully_missing(self):
        assets = [
            StrategyAsset(
                ticker="RELIANCE", quantity=10, last_trade_price=Decimal("2500.0")
            )
        ]
        result = get_reconciliation(assets, {})

        assert result.is_reconciled is False
        assert result.records[0].missing_quantity == 10

    def test_empty_assets(self):
        result = get_reconciliation([], {})

        assert isinstance(result, StrategyReconciliation)
        assert result.is_reconciled is True
        assert result.records == []

    def test_extra_broker_tickers_are_ignored(self):
        assets = [
            StrategyAsset(
                ticker="RELIANCE", quantity=10, last_trade_price=Decimal("2500.0")
            )
        ]
        result = get_reconciliation(assets, {"RELIANCE": 10, "GHOST": 99})

        assert [record.ticker for record in result.records] == ["RELIANCE"]
        assert result.is_reconciled is True

    @given(
        book=st.integers(min_value=0, max_value=1000),
        broker=st.integers(min_value=0, max_value=1000),
    )
    def test_invariant_reconciled_iff_no_book_shortfall(self, book, broker):
        assets = [StrategyAsset(ticker="X", quantity=book, last_trade_price=Decimal(1))]
        result = get_reconciliation(assets, {"X": broker})

        # Reconciliation flags *missing* shares only; a broker surplus is fine.
        assert result.is_reconciled is (book <= broker)
        assert result.records[0].missing_quantity == max(0, book - broker)


class TestWeightedAverage:
    def test_averages_across_quantities(self):
        # (5 * 100 + 5 * 200) / 10 = 150
        assert _weighted_average(5, Decimal("200.0"), 5, Decimal("100.0")) == Decimal(
            "150.0"
        )

    def test_zero_total_quantity_returns_zero(self):
        assert _weighted_average(0, Decimal("100.0"), 0, Decimal("0.0")) == Decimal(0)

    def test_accepts_float_arguments(self):
        assert _weighted_average(1, 100.0, 1, 200.0) == Decimal("150.0")


class TestDeltaValue:
    def test_value(self):
        delta = DeltaValue(quantity=3, ltp=Decimal("2500.0"))
        assert delta.value == Decimal("7500.0")

    def test_negative_quantity(self):
        delta = DeltaValue(quantity=-3, ltp=Decimal("2500.0"))
        assert delta.value == Decimal("-7500.0")


class TestStrategyActionConstruction:
    def test_prices_dict_values_coerced_to_decimal(self, make_action):
        action = make_action(
            prices_dict={"RELIANCE": 2500, "CASH": 1},
            weights_data=StrategyWeights(
                weights=[StrategyWeight("RELIANCE", Decimal(1))],
                minimum_investment=Decimal(0),
            ),
        )
        assert action.prices_dict["RELIANCE"] == Decimal(2500)
        assert all(isinstance(price, Decimal) for price in action.prices_dict.values())

    def test_amount_and_cash_balance_coerced_to_decimal(self, make_action):
        action = make_action(amount=100000.0, cash_balance=5000)
        assert action.amount == Decimal("100000.0")
        assert action.cash_balance == Decimal(5000)
        assert isinstance(action.amount, Decimal)
        assert isinstance(action.cash_balance, Decimal)

    def test_missing_price_for_broker_ticker_raises(self, make_action):
        with pytest.raises(ValueError, match="Missing price for ticker: INFY"):
            make_action(
                broker_quantities={"INFY": 5},
                prices_dict={"RELIANCE": Decimal(2500), "CASH": Decimal(1)},
            )

    def test_missing_price_for_parking_ticker_raises(self, make_action):
        with pytest.raises(ValueError, match="Missing price for ticker: CASH"):
            make_action(prices_dict={"RELIANCE": Decimal(2500)})

    def test_opening_asset_price_is_injected(self, make_action):
        action = make_action(
            opening_assets=[StrategyAsset("IRCTC", 10, Decimal("450.00"))]
        )
        assert action.prices_dict["IRCTC"] == Decimal("450.00")

    def test_opening_asset_price_overrides_prices_dict(self, make_action):
        action = make_action(
            opening_assets=[StrategyAsset("RELIANCE", 1, Decimal("999.0"))]
        )
        assert action.prices_dict["RELIANCE"] == Decimal("999.0")


class TestStrategyActionProperties:
    def test_value_sums_asset_values(self, make_action):
        action = make_action(
            opening_assets=[
                StrategyAsset("RELIANCE", 10, Decimal("2500.0")),
                StrategyAsset("TCS", 5, Decimal("3500.0")),
            ]
        )
        assert action.value == Decimal("42500.0")

    def test_value_empty_is_zero(self, make_action):
        assert make_action().value == Decimal(0)

    def test_portfolio_value_adds_cash_balance(self, make_action):
        action = make_action(
            opening_assets=[StrategyAsset("RELIANCE", 10, Decimal("2500.0"))],
            cash_balance=Decimal("5000.0"),
        )
        assert action.portfolio_value == Decimal("30000.0")

    def test_cash_parking_ticker_price(self, make_action):
        assert make_action().cash_parking_ticker_price == Decimal("1.0")

    def test_cash_parking_ticker_qty_defaults_to_zero(self, make_action):
        assert make_action().cash_parking_ticker_qty == 0

    def test_cash_parking_ticker_qty_from_broker(self, make_action):
        action = make_action(broker_quantities={"CASH": 100})
        assert action.cash_parking_ticker_qty == 100

    def test_cash_parking_ticker_value(self, make_action):
        action = make_action(broker_quantities={"CASH": 100})
        assert action.cash_parking_ticker_value == Decimal("100.0")

    def test_tickers_set_unions_broker_and_weights(self, make_action):
        action = make_action(
            broker_quantities={"RELIANCE": 10, "CASH": 0},
            weights_data=StrategyWeights(
                weights=[StrategyWeight("TCS", Decimal(1))],
                minimum_investment=Decimal(0),
            ),
        )
        assert action.tickers_set == {"RELIANCE", "CASH", "TCS"}


class TestSafeQuantities:
    def test_safe_buy_qty_floors_after_slippage(self, make_action):
        # floor(100000 / (2500 * 1.005)) = floor(39.80) = 39
        action = make_action()
        assert action._safe_buy_qty(Decimal("100000.0"), Decimal("2500.0")) == 39

    def test_safe_sell_qty_ceils_after_slippage(self, make_action):
        # ceil(100000 / (2500 * 0.995)) = ceil(40.20) = 41
        action = make_action()
        assert action._safe_sell_qty(Decimal("100000.0"), Decimal("2500.0")) == 41

    def test_accepts_float_arguments(self, make_action):
        action = make_action()
        assert action._safe_buy_qty(100000.0, 2500.0) == 39
        assert action._safe_sell_qty(100000.0, 2500.0) == 41


class TestCreateStrategyActionRecord:
    def test_buy_record_uses_price_from_prices_dict(self, make_action):
        record = make_action()._create_strategy_action_record("RELIANCE", 10, 5)

        assert record is not None
        assert record.pre_money_quantity == 5
        assert record.post_money_quantity == 10
        assert record.order_quantity == 5
        assert record.last_trade_price == Decimal("2500.0")

    def test_sell_record(self, make_action):
        record = make_action()._create_strategy_action_record("RELIANCE", 5, 10)
        assert record is not None
        assert record.order_quantity == -5

    def test_equal_quantities_returns_none(self, make_action):
        assert make_action()._create_strategy_action_record("RELIANCE", 10, 10) is None


class TestGetOptimalPortfolioDispatch:
    def test_unhandled_action_type_raises(self, make_action):
        action = make_action()
        object.__setattr__(action, "action_type", "INVALID")
        with pytest.raises(ValueError, match="Unhandled action type"):
            action.get_optimal_portfolio()


def _orders(result: StrategyActionResult) -> dict[str, int]:
    return {record.ticker: record.order_quantity for record in result.records}


def _two_asset_weights() -> StrategyWeights:
    return StrategyWeights(
        weights=[
            StrategyWeight("RELIANCE", Decimal("0.3")),
            StrategyWeight("TCS", Decimal("0.7")),
        ],
        minimum_investment=Decimal(0),
    )


SIDCOIN_PRICES = {
    "RELIANCE": Decimal(1250),
    "TCS": Decimal(2000),
    "SIDCOIN": Decimal(100),
}


class TestInitialInvestment:
    def test_buys_each_ticker_to_its_weight(self, make_action):
        result = make_action(
            StrategyActionType.INITIAL_INVESTMENT, amount=Decimal("100000.0")
        ).get_optimal_portfolio()

        assert isinstance(result, StrategyActionResult)
        assert _orders(result) == {
            "TCS": 7,
            "INFY": 11,
            "RELIANCE": 7,
            "HDFCBANK": 8,
            "ICICIBANK": 7,
            "ITC": 19,
            "CASH": 5273,
        }
        assert result.value == Decimal("99973.0")
        assert result.amount_offset == Decimal("27.0")

    def test_rejects_nonempty_opening_assets(self, make_action):
        with pytest.raises(ValueError, match="current_assets is not empty"):
            make_action(
                StrategyActionType.INITIAL_INVESTMENT,
                amount=Decimal("100000.0"),
                opening_assets=[StrategyAsset("TCS", 2, Decimal("3500.0"))],
            ).get_optimal_portfolio()

    def test_uses_configured_parking_ticker(self, make_action):
        result = make_action(
            StrategyActionType.INITIAL_INVESTMENT,
            amount=Decimal("10000.0"),
            prices_dict=SIDCOIN_PRICES,
            weights_data=_two_asset_weights(),
            cash_parking_ticker="SIDCOIN",
        ).get_optimal_portfolio()

        assert _orders(result) == {"RELIANCE": 2, "TCS": 3, "SIDCOIN": 14}

    def test_non_positive_amount_raises(self, make_action):
        with pytest.raises(ValueError, match="amount must be positive"):
            make_action(
                StrategyActionType.INITIAL_INVESTMENT, amount=Decimal(0)
            ).get_optimal_portfolio()

    def test_invariant_spends_no_more_than_the_amount(self, make_action):
        action = make_action(
            StrategyActionType.INITIAL_INVESTMENT, amount=Decimal("100000.0")
        )
        result = action.get_optimal_portfolio()

        assert all(record.order_quantity >= 0 for record in result.records)
        spent = sum(record.value for record in result.records)
        assert spent + result.amount_offset == action.amount


class TestAddFunds:
    def test_buys_to_weights_and_parks_the_remainder(self, make_action, stock_assets):
        result = make_action(
            StrategyActionType.ADD_FUNDS,
            amount=Decimal("50000.0"),
            opening_assets=stock_assets,
        ).get_optimal_portfolio()

        assert _orders(result) == {
            "TCS": 3,
            "INFY": 5,
            "RELIANCE": 3,
            "HDFCBANK": 4,
            "ICICIBANK": 3,
            "ITC": 9,
            "CASH": 7462,
        }
        assert result.value == Decimal("49962.0")
        assert result.amount_offset == Decimal("38.0")

    def test_small_amount_buys_only_the_affordable_ticker(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.ADD_FUNDS,
            amount=Decimal(5250),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
        ).get_optimal_portfolio()

        assert _orders(result) == {"ITC": 1, "CASH": 4726}
        assert result.amount_offset == Decimal("24.0")

    def test_add_funds_with_unrelated_holding(self, make_action):
        result = make_action(
            StrategyActionType.ADD_FUNDS,
            amount=Decimal("10000.0"),
            opening_assets=[StrategyAsset("IRCTC", 10, Decimal("450.00"))],
            prices_dict=SIDCOIN_PRICES,
            weights_data=_two_asset_weights(),
            cash_parking_ticker="SIDCOIN",
        ).get_optimal_portfolio()

        assert _orders(result) == {"RELIANCE": 2, "TCS": 3, "SIDCOIN": 14}

    @pytest.mark.parametrize("amount", [Decimal(0), Decimal(-1000)])
    def test_non_positive_amount_raises(self, make_action, amount):
        with pytest.raises(ValueError, match="amount must be positive"):
            make_action(
                StrategyActionType.ADD_FUNDS, amount=amount
            ).get_optimal_portfolio()

    def test_invariant_spends_no_more_than_the_amount(self, make_action, stock_assets):
        action = make_action(
            StrategyActionType.ADD_FUNDS,
            amount=Decimal("50000.0"),
            opening_assets=stock_assets,
        )
        result = action.get_optimal_portfolio()

        assert all(record.order_quantity >= 0 for record in result.records)
        spent = sum(record.value for record in result.records)
        assert spent + result.amount_offset == action.amount


class TestWithdrawFunds:
    def test_cash_balance_alone_covers_the_withdrawal(self, make_action):
        result = make_action(
            StrategyActionType.WITHDRAW_FUNDS,
            amount=Decimal("5000.0"),
            cash_balance=Decimal("10000.0"),
            opening_assets=[StrategyAsset("RELIANCE", 10, Decimal("2500.0"))],
            broker_quantities={"RELIANCE": 10, "CASH": 0},
            weights_data=StrategyWeights(
                weights=[StrategyWeight("RELIANCE", Decimal("1.0"))],
                minimum_investment=Decimal("10000.0"),
            ),
        ).get_optimal_portfolio()

        assert result.records == []
        assert result.needs_execution is False
        assert result.amount_offset == Decimal("10000.0")

    def test_sells_parked_cash_then_overweight_stocks(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.WITHDRAW_FUNDS,
            amount=Decimal(65000),
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
        ).get_optimal_portfolio()

        assert _orders(result) == {
            "CASH": -5273,
            "TCS": -5,
            "INFY": -7,
            "ICICIBANK": -4,
            "ITC": -11,
            "HDFCBANK": -4,
            "RELIANCE": -4,
        }
        assert result.value == Decimal("-63273.0")
        assert result.amount_offset == Decimal("63273.0")

    def test_low_amount_sells_only_parked_cash(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.WITHDRAW_FUNDS,
            amount=Decimal(3000),
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
        ).get_optimal_portfolio()

        assert _orders(result) == {"CASH": -1006}
        assert result.amount_offset == Decimal("1006.0")

    @pytest.mark.parametrize("amount", [Decimal(0), Decimal(-1)])
    def test_non_positive_amount_raises(self, make_action, amount):
        with pytest.raises(ValueError, match="amount must be positive"):
            make_action(
                StrategyActionType.WITHDRAW_FUNDS,
                amount=amount,
                cash_balance=Decimal(2000),
            ).get_optimal_portfolio()

    def test_amount_that_breaks_the_minimum_raises(
        self, make_action, stock_assets, stock_broker
    ):
        with pytest.raises(ValueError, match="minimum"):
            make_action(
                StrategyActionType.WITHDRAW_FUNDS,
                amount=Decimal(80000),
                cash_balance=Decimal(2000),
                opening_assets=stock_assets,
                broker_quantities=stock_broker,
            ).get_optimal_portfolio()

    def test_amount_above_portfolio_less_minimum_raises(self, make_action):
        with pytest.raises(ValueError, match="minimum"):
            make_action(
                StrategyActionType.WITHDRAW_FUNDS,
                amount=Decimal("50000.0"),
                cash_balance=Decimal(0),
                opening_assets=[StrategyAsset("RELIANCE", 10, Decimal("2500.0"))],
                broker_quantities={"RELIANCE": 10, "CASH": 0},
                weights_data=StrategyWeights(
                    weights=[StrategyWeight("RELIANCE", Decimal("1.0"))],
                    minimum_investment=Decimal("100000.0"),
                ),
            ).get_optimal_portfolio()

    def test_invariant_never_sells_more_than_held(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.WITHDRAW_FUNDS,
            amount=Decimal(65000),
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
        ).get_optimal_portfolio()

        for record in result.records:
            assert -record.order_quantity <= stock_broker.get(record.ticker, 0)

    def test_invariant_raises_at_least_the_amount_and_keeps_the_minimum(
        self, make_action, stock_assets, stock_broker
    ):
        amount = Decimal(65000)
        action = make_action(
            StrategyActionType.WITHDRAW_FUNDS,
            amount=amount,
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
        )
        result = action.get_optimal_portfolio()

        raised = action.cash_balance + sum(
            -record.value for record in result.records if record.order_quantity < 0
        )
        assert raised >= amount
        assert action.portfolio_value - amount >= action.weights_data.minimum_investment

    def test_sells_a_whole_non_target_holding(self, make_action):
        result = make_action(
            StrategyActionType.WITHDRAW_FUNDS,
            amount=Decimal(5000),
            cash_balance=Decimal(0),
            opening_assets=[StrategyAsset("RELIANCE", 10, Decimal("2500.0"))],
            broker_quantities={"RELIANCE": 10, "CASH": 0},
            weights_data=StrategyWeights(
                weights=[StrategyWeight("TCS", Decimal("1.0"))],
                minimum_investment=Decimal(0),
            ),
            prices_dict={
                "RELIANCE": Decimal("2500.0"),
                "TCS": Decimal("3500.0"),
                "CASH": Decimal("1.0"),
            },
        ).get_optimal_portfolio()

        # RELIANCE is not in the target plan, so its whole lot is sold in one
        # order even though that overshoots the requested amount.
        assert _orders(result) == {"RELIANCE": -10}
        assert result.amount_offset == Decimal("25000.0")

    def test_overshoot_that_breaks_the_minimum_raises(self, make_action):
        with pytest.raises(ValueError, match="minimum"):
            make_action(
                StrategyActionType.WITHDRAW_FUNDS,
                amount=Decimal(11000),
                cash_balance=Decimal(0),
                opening_assets=[
                    StrategyAsset("TCS", 10, Decimal("1200.0")),
                    StrategyAsset("RELIANCE", 10, Decimal("1000.0")),
                ],
                broker_quantities={"TCS": 10, "RELIANCE": 10, "CASH": 0},
                weights_data=StrategyWeights(
                    weights=[StrategyWeight("TCS", Decimal("1.0"))],
                    minimum_investment=Decimal(11000),
                ),
                prices_dict={
                    "TCS": Decimal("1200.0"),
                    "RELIANCE": Decimal("1000.0"),
                    "CASH": Decimal("1.0"),
                },
            ).get_optimal_portfolio()


def _weights_without_itc() -> StrategyWeights:
    return StrategyWeights(
        weights=[
            StrategyWeight("TCS", Decimal("0.25")),
            StrategyWeight("INFY", Decimal("0.20")),
            StrategyWeight("RELIANCE", Decimal("0.25")),
            StrategyWeight("HDFCBANK", Decimal("0.15")),
            StrategyWeight("ICICIBANK", Decimal("0.15")),
        ],
        minimum_investment=Decimal(25000),
    )


def _weights_with_ibm() -> StrategyWeights:
    return StrategyWeights(
        weights=[
            StrategyWeight("IBM", Decimal("0.15")),
            StrategyWeight("TCS", Decimal("0.15")),
            StrategyWeight("INFY", Decimal("0.20")),
            StrategyWeight("RELIANCE", Decimal("0.20")),
            StrategyWeight("HDFCBANK", Decimal("0.15")),
            StrategyWeight("ICICIBANK", Decimal("0.15")),
        ],
        minimum_investment=Decimal(25000),
    )


class TestRebalance:
    def test_rebalances_to_target_weights(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.REBALANCE,
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
        ).get_optimal_portfolio()

        assert _orders(result) == {"RELIANCE": 1, "ITC": 1, "CASH": -1006}
        assert result.value == Decimal("1994.0")
        assert result.amount_offset == Decimal("6.0")

    def test_rebalances_to_new_weights(
        self, make_action, stock_assets, stock_broker, rebalanced_weights
    ):
        result = make_action(
            StrategyActionType.REBALANCE,
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
            weights_data=rebalanced_weights,
        ).get_optimal_portfolio()

        assert _orders(result) == {
            "TCS": -5,
            "INFY": -6,
            "RELIANCE": -1,
            "HDFCBANK": 3,
            "ICICIBANK": 11,
            "ITC": 21,
            "CASH": 1791,
        }
        assert result.amount_offset == Decimal("9.0")

    def test_drops_a_ticker_that_leaves_the_plan(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.REBALANCE,
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
            weights_data=_weights_without_itc(),
        ).get_optimal_portfolio()

        assert _orders(result) == {
            "ITC": -19,
            "RELIANCE": 3,
            "ICICIBANK": 3,
            "CASH": -202,
        }
        assert result.amount_offset == Decimal("2.0")

    def test_drops_a_ticker_and_buys_a_new_one(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.REBALANCE,
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
            weights_data=_weights_with_ibm(),
        ).get_optimal_portfolio()

        assert _orders(result) == {
            "ITC": -19,
            "IBM": 16,
            "TCS": -3,
            "RELIANCE": 1,
            "ICICIBANK": 3,
            "CASH": 911,
        }

    def test_sells_a_ticker_not_in_the_target_plan(self, make_action):
        result = make_action(
            StrategyActionType.REBALANCE,
            cash_balance=Decimal(0),
            opening_assets=[
                StrategyAsset("RELIANCE", 10, Decimal("2500.0")),
                StrategyAsset("INFY", 5, Decimal("1500.0")),
            ],
            broker_quantities={"RELIANCE": 10, "INFY": 5, "CASH": 0},
            weights_data=StrategyWeights(
                weights=[StrategyWeight("RELIANCE", Decimal("1.0"))],
                minimum_investment=Decimal("10000.0"),
            ),
            prices_dict={
                "RELIANCE": Decimal("2500.0"),
                "INFY": Decimal("1500.0"),
                "CASH": Decimal("1.0"),
            },
        ).get_optimal_portfolio()

        assert _orders(result) == {"INFY": -5, "RELIANCE": 2, "CASH": 2487}

    def test_ignores_parking_ticker_listed_in_weights(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.REBALANCE,
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
            weights_data=StrategyWeights(
                weights=[
                    StrategyWeight("RELIANCE", Decimal("0.5")),
                    StrategyWeight("TCS", Decimal("0.3")),
                    StrategyWeight("CASH", Decimal("0.2")),
                ],
                minimum_investment=Decimal(25000),
            ),
        ).get_optimal_portfolio()

        assert _orders(result) == {
            "HDFCBANK": -8,
            "ICICIBANK": -7,
            "ITC": -19,
            "INFY": -11,
            "RELIANCE": 13,
            "TCS": 1,
            "CASH": 18606,
        }

    def test_skips_non_target_ticker_with_no_broker_holding(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.REBALANCE,
            cash_balance=Decimal(2000),
            opening_assets=[*stock_assets, StrategyAsset("IBM", 5, Decimal("899.0"))],
            broker_quantities=stock_broker,
            weights_data=StrategyWeights(
                weights=[
                    StrategyWeight("RELIANCE", Decimal("0.5")),
                    StrategyWeight("TCS", Decimal("0.3")),
                    StrategyWeight("ITC", Decimal("0.2")),
                ],
                minimum_investment=Decimal(25000),
            ),
        ).get_optimal_portfolio()

        assert "IBM" not in _orders(result)  # on the book, not at the broker
        assert _orders(result) == {
            "HDFCBANK": -8,
            "ICICIBANK": -7,
            "INFY": -11,
            "RELIANCE": 14,
            "TCS": 2,
            "ITC": 23,
            # The unsellable IBM inflates the target plan, so parking is sold
            # down to (but never past) what is held at the broker.
            "CASH": -5273,
        }
        parking = next(record for record in result.records if record.ticker == "CASH")
        assert parking.post_money_quantity == 0
        assert parking.post_money_quantity >= 0

    def test_invariant_fully_sells_dropped_tickers(
        self, make_action, stock_assets, stock_broker
    ):
        result = make_action(
            StrategyActionType.REBALANCE,
            cash_balance=Decimal(2000),
            opening_assets=stock_assets,
            broker_quantities=stock_broker,
            weights_data=_weights_without_itc(),
        ).get_optimal_portfolio()

        itc = next(record for record in result.records if record.ticker == "ITC")
        assert itc.order_quantity == -stock_broker["ITC"]


class TestLiquidate:
    def test_sells_every_holding(self, make_action, stock_broker):
        result = make_action(
            StrategyActionType.LIQUIDATE,
            cash_balance=Decimal(2000),
            broker_quantities=stock_broker,
        ).get_optimal_portfolio()

        assert _orders(result) == {
            "TCS": -7,
            "INFY": -11,
            "RELIANCE": -7,
            "HDFCBANK": -8,
            "ICICIBANK": -7,
            "ITC": -19,
            "CASH": -5273,
        }
        assert result.value == Decimal("-99973.0")
        assert result.amount_offset == Decimal("101973.0")

    def test_empty_broker_quantities_produce_no_orders(self, make_action):
        result = make_action(
            StrategyActionType.LIQUIDATE,
            cash_balance=Decimal(0),
            broker_quantities={},
        ).get_optimal_portfolio()

        assert result.records == []
        assert result.needs_execution is False

    def test_invariant_one_sell_per_holding_at_full_quantity(
        self, make_action, stock_broker
    ):
        result = make_action(
            StrategyActionType.LIQUIDATE, broker_quantities=stock_broker
        ).get_optimal_portfolio()

        assert all(record.order_quantity < 0 for record in result.records)
        assert _orders(result) == {
            ticker: -quantity
            for ticker, quantity in stock_broker.items()
            if quantity != 0
        }


ETF_BOOK = {
    "NIFTYBEES": 149,
    "MID150BEES": 84,
    "LIQUIDCASE": 171,
    "ALPHA": 372,
    "CASH": 690,
}


class TestRepair:
    def test_tops_up_every_holding_to_its_minimum(
        self, make_action, etf_prices, etf_weights
    ):
        action = make_action(
            StrategyActionType.REPAIR,
            opening_assets=[
                StrategyAsset(
                    ticker=ticker,
                    quantity=qty,
                    last_trade_price=etf_prices[ticker],
                )
                for ticker, qty in ETF_BOOK.items()
            ],
            broker_quantities={},
            prices_dict=etf_prices,
            weights_data=etf_weights,
        )
        result = action.get_optimal_portfolio()

        assert _orders(result) == {
            "NIFTYBEES": 149,
            "MID150BEES": 84,
            "LIQUIDCASE": 171,
            "ALPHA": 372,
            "CASH": 686,
        }
        assert result.value == Decimal("99992.46")
        assert result.amount_offset == Decimal("4.00")
        spent = sum(record.value for record in result.records)
        assert spent + result.amount_offset == action.portfolio_value

    def test_only_parks_cash_when_all_holdings_are_sufficient(
        self, make_action, etf_prices, etf_weights
    ):
        result = make_action(
            StrategyActionType.REPAIR,
            opening_assets=[
                StrategyAsset(
                    ticker=ticker,
                    quantity=qty,
                    last_trade_price=etf_prices[ticker],
                )
                for ticker, qty in ETF_BOOK.items()
            ],
            broker_quantities=dict.fromkeys(ETF_BOOK, 1000),
            prices_dict=etf_prices,
            weights_data=etf_weights,
        ).get_optimal_portfolio()

        assert _orders(result) == {"CASH": 686}

    def test_mixes_sufficient_and_underweight_holdings(
        self, make_action, etf_prices, etf_weights
    ):
        result = make_action(
            StrategyActionType.REPAIR,
            opening_assets=[
                StrategyAsset(
                    ticker=ticker,
                    quantity=qty,
                    last_trade_price=etf_prices[ticker],
                )
                for ticker, qty in ETF_BOOK.items()
            ],
            broker_quantities={
                "NIFTYBEES": 1000,  # already sufficient -> skipped
                "MID150BEES": 10,  # underweight -> topped up
                "LIQUIDCASE": 1000,  # already sufficient -> skipped
                "ALPHA": 0,  # underweight -> topped up
                "CASH": 0,
            },
            prices_dict=etf_prices,
            weights_data=etf_weights,
        ).get_optimal_portfolio()

        # Skipped tickers still consume budget, so the parked amount reflects it.
        assert _orders(result) == {"MID150BEES": 74, "ALPHA": 372, "CASH": 3039}
        assert result.value == Decimal("40387.70")
        assert result.amount_offset == Decimal("15.70")

    def test_invariant_never_sells(self, make_action, etf_prices, etf_weights):
        result = make_action(
            StrategyActionType.REPAIR,
            opening_assets=[
                StrategyAsset(
                    ticker=ticker,
                    quantity=qty,
                    last_trade_price=etf_prices[ticker],
                )
                for ticker, qty in ETF_BOOK.items()
            ],
            broker_quantities={},
            prices_dict=etf_prices,
            weights_data=etf_weights,
        ).get_optimal_portfolio()

        assert all(record.order_quantity >= 0 for record in result.records)
