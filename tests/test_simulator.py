from decimal import Decimal

import pytest

from src import StrategyActionType, StrategyWeight
from ui.engine import (
    ADD_CASH,
    LONG_TRADE,
    SHORT_TRADE,
    WITHDRAW_CASH,
    ExecutionError,
    WeightsError,
    execute,
    holdings_table,
    load_state,
    net_invested,
    parse_weights_csv,
    preview_action,
)
from ui.store import Store

PRICES = {
    "RELIANCE": Decimal(2500),
    "TCS": Decimal(3500),
    "INFY": Decimal(1500),
    "CASH": Decimal(100),
}


@pytest.fixture
def store():
    return Store(":memory:")


@pytest.fixture
def pid(store):
    return store.create_portfolio(
        "test",
        "CASH",
        Decimal(10000),
        [StrategyWeight("RELIANCE", 0.6), StrategyWeight("TCS", 0.4)],
    )


def run(store, pid, action_type, amount=0, prices=PRICES, **kwargs):
    preview = preview_action(
        store.get_portfolio(pid),
        store.get_weights(pid),
        load_state(store, pid),
        action_type,
        Decimal(amount),
        prices,
        **kwargs,
    )
    return preview


def run_and_execute(store, pid, action_type, amount=0, **kwargs):
    preview = run(store, pid, action_type, amount, **kwargs)
    assert preview.errors == []
    execute(store, preview)
    return preview


def assert_ledger_matches(store, pid):
    """Cash balance must equal deposits - withdrawals - buys + sells."""
    state = load_state(store, pid)
    trades = store.get_trades(pid)
    trade_cash = sum(
        (t.quantity * t.price * (-1 if t.side == "buy" else 1) for t in trades),
        Decimal(0),
    )
    assert state.cash == net_invested(store, pid) + trade_cash
    assert state.cash >= 0


class TestParseWeightsCsv:
    def test_fractions(self):
        weights = parse_weights_csv("Ticker,Weight\nINFY,0.6\ntcs,0.4\n")
        assert [(w.ticker, w.weight) for w in weights] == [
            ("INFY", Decimal("0.6")),
            ("TCS", Decimal("0.4")),
        ]

    def test_percent_detected(self):
        weights = parse_weights_csv("ticker,weight\nINFY,60\nTCS,40%\n")
        assert [w.weight for w in weights] == [Decimal("0.6"), Decimal("0.4")]

    def test_bom_and_blank_lines(self):
        weights = parse_weights_csv("﻿ Ticker , Weight \nINFY,1\n,\n")
        assert len(weights) == 1

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("Symbol,Weight\nINFY,1\n", "columns"),
            ("Ticker,Weight\nINFY,0.5\nTCS,0.3\n", "sum to"),
            ("Ticker,Weight\nINFY,0.5\nINFY,0.5\n", "duplicate"),
            ("Ticker,Weight\nINFY,-1\nTCS,2\n", "positive"),
            ("Ticker,Weight\nINFY,abc\n", "invalid"),
            ("Ticker,Weight\n", "no weights"),
        ],
    )
    def test_invalid(self, text, message):
        with pytest.raises(WeightsError, match=message):
            parse_weights_csv(text)


def tags(store, pid, action_index=-1):
    """(tag, amount) ledger rows of one action, in booking order."""
    action_id = store.get_actions(pid)[action_index].id
    return [
        (r.kind, r.amount) for r in store.get_ledger(pid) if r.action_id == action_id
    ]


class TestFlow:
    def test_initial_investment(self, store, pid):
        preview = run_and_execute(
            store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000
        )
        # 39 units parked by the SDK; the 100 left over stays in the cash balance
        assert preview.cash_after == Decimal(100)
        state = load_state(store, pid)
        assert state.holdings == {"RELIANCE": 23, "TCS": 11, "CASH": 39}
        assert state.cash == Decimal(100)
        assert_ledger_matches(store, pid)

    def test_add_funds_keeps_spare_cash(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        run_and_execute(store, pid, StrategyActionType.ADD_FUNDS, 50000)
        state = load_state(store, pid)
        assert state.holdings == {"RELIANCE": 34, "TCS": 16, "CASH": 88}
        assert state.cash == Decimal(200)  # 100 + 100 left over, not invested
        assert net_invested(store, pid) == Decimal(150000)
        assert_ledger_matches(store, pid)

    def test_withdraw_funds(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        before = load_state(store, pid)
        preview = run_and_execute(store, pid, StrategyActionType.WITHDRAW_FUNDS, 10000)
        after = load_state(store, pid)
        # cash balance (100) is paid first; every sale is paid out in full
        assert preview.cash_withdrawn == Decimal(100)
        assert preview.withdrawal == Decimal(100) + preview.sale_proceeds
        assert preview.withdrawal >= 10000
        assert after.cash == before.cash - Decimal(100) == 0
        assert after.holdings.get("CASH", 0) < before.holdings["CASH"]
        assert_ledger_matches(store, pid)

    def test_withdraw_below_minimum_rejected(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 20000)
        preview = run(store, pid, StrategyActionType.WITHDRAW_FUNDS, 15000)
        assert any("minimum" in e for e in preview.errors)
        assert not preview.can_execute

    def test_rebalance_to_new_weights(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        store.replace_weights(
            pid, [StrategyWeight("RELIANCE", 0.5), StrategyWeight("INFY", 0.5)]
        )
        run_and_execute(store, pid, StrategyActionType.REBALANCE)
        state = load_state(store, pid)
        assert "TCS" not in state.holdings
        assert state.holdings["INFY"] > 0
        assert_ledger_matches(store, pid)

    def test_liquidate_pays_everything_out(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        preview = run_and_execute(store, pid, StrategyActionType.LIQUIDATE)
        state = load_state(store, pid)
        assert state.holdings == {}
        assert state.cash == 0
        assert preview.withdrawal == Decimal(100) + preview.sale_proceeds
        assert_ledger_matches(store, pid)

    def test_liquidate_then_initial_investment_again(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        run_and_execute(store, pid, StrategyActionType.LIQUIDATE)
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 50000)
        assert_ledger_matches(store, pid)

    def test_initial_investment_rejected_when_holding(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        preview = run(store, pid, StrategyActionType.INITIAL_INVESTMENT, 1000)
        assert any("ADD_FUNDS" in e for e in preview.errors)

    def test_repair_blocked_by_cash_guard(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        preview = run(store, pid, StrategyActionType.REPAIR)
        assert any("negative" in e for e in preview.errors)
        assert not preview.can_execute
        with pytest.raises(ExecutionError):
            execute(store, preview)


class TestLedgerTags:
    """Ledger rows use production's UserStrategyFunding tags and signs."""

    def test_deposit_is_add_cash_and_buys_are_long_trade(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        rows = tags(store, pid)
        assert rows[0] == (ADD_CASH, Decimal(100000))
        assert {t for t, _ in rows[1:]} == {LONG_TRADE}
        assert all(a < 0 for _, a in rows[1:])

    def test_withdraw_from_cash_only(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        run_and_execute(store, pid, StrategyActionType.WITHDRAW_FUNDS, 60)
        assert tags(store, pid) == [(WITHDRAW_CASH, Decimal(-60))]
        assert load_state(store, pid).cash == Decimal(40)

    def test_each_sale_is_paid_out(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        run_and_execute(store, pid, StrategyActionType.WITHDRAW_FUNDS, 10000)
        rows = tags(store, pid)
        assert rows[0] == (WITHDRAW_CASH, Decimal(-100))  # cash part, at commit
        pairs = list(zip(rows[1::2], rows[2::2], strict=True))
        assert pairs
        for (sell_tag, sold), (pay_tag, paid) in pairs:
            assert (sell_tag, pay_tag) == (SHORT_TRADE, WITHDRAW_CASH)
            assert paid == -sold  # the sale does not change the cash balance

    def test_rebalance_only_trades(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        store.replace_weights(
            pid, [StrategyWeight("RELIANCE", 0.5), StrategyWeight("INFY", 0.5)]
        )
        run_and_execute(store, pid, StrategyActionType.REBALANCE)
        assert {t for t, _ in tags(store, pid)} <= {SHORT_TRADE, LONG_TRADE}

    def test_old_ledger_kinds_are_renamed(self, tmp_path):
        db = tmp_path / "old.db"
        old = Store(db)
        old_pid = old.create_portfolio(
            "old", "CASH", Decimal(0), [StrategyWeight("TCS", 1)]
        )
        old.record_action(
            old_pid,
            "ADD_FUNDS",
            Decimal(0),
            {},
            {},
            [],
            [
                ("DEPOSIT", Decimal(10), ""),
                ("WITHDRAWAL", Decimal(-1), ""),
                ("BUY", Decimal(-2), ""),
                ("SELL", Decimal(3), ""),
            ],
        )
        reopened = Store(db)
        assert [r.kind for r in reopened.get_ledger(old_pid)] == [
            ADD_CASH,
            WITHDRAW_CASH,
            LONG_TRADE,
            SHORT_TRADE,
        ]


class TestGuards:
    def test_missing_price(self, store, pid):
        prices = {k: v for k, v in PRICES.items() if k != "TCS"}
        preview = run(
            store, pid, StrategyActionType.INITIAL_INVESTMENT, 1000, prices=prices
        )
        assert preview.errors == ["Missing price for: TCS"]

    def test_stale_preview_rejected(self, store, pid):
        preview = run(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        execute(store, preview)
        with pytest.raises(ExecutionError, match="changed"):
            execute(store, preview)

    def test_reset_clears_history(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        store.reset_portfolio(pid)
        state = load_state(store, pid)
        assert state.cash == 0 and state.holdings == {}
        assert store.get_weights(pid)  # weights kept


class TestRequest:
    def test_cash_balance_sent_with_request(self, store, pid):
        store.record_action(
            pid, "ADD_FUNDS", Decimal(0), {}, {}, [], [(ADD_CASH, Decimal(250), "")]
        )
        preview = run(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        assert preview.request["cash_balance"] == Decimal(250)
        assert preview.request["amount"] == Decimal(100000)
        assert preview.request["broker_quantities"]["CASH"] == 0

    def test_request_saved_with_action(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        saved = store.get_actions(pid)[0].result
        assert saved["Request"]["cash_balance"] == "0"
        assert saved["Request"]["amount"] == "100000"


class TestHoldingsTable:
    def rows(self, store, pid):
        return {
            r["Ticker"]: r
            for r in holdings_table(
                load_state(store, pid), PRICES, store.get_weights(pid), "CASH"
            )
        }

    def test_weights(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        rows = self.rows(store, pid)
        assert rows["RELIANCE"]["Type"] == "Stock"
        assert rows["RELIANCE"]["Value"] == Decimal(57500)
        assert rows["RELIANCE"]["TargetWeight%"] == Decimal(60)
        assert rows["RELIANCE"]["CurrentWeight%"] == Decimal("57.5")

    def test_parked_cash_row(self, store, pid):
        run_and_execute(store, pid, StrategyActionType.INITIAL_INVESTMENT, 100000)
        parked = self.rows(store, pid)["CASH"]
        assert parked["Type"] == "Parked cash"
        assert parked["Quantity"] == 39
        assert parked["Value"] == Decimal(3900)

    def test_parked_cash_row_shown_when_empty(self, store, pid):
        parked = self.rows(store, pid)["CASH"]
        assert parked["Quantity"] == 0
        assert list(self.rows(store, pid))[-1] == "CASH"


class TestWithdrawalPriority:
    """Withdrawals take cash balance first, then parked units, then stocks."""

    @pytest.fixture
    def lb_pid(self, store):
        # LIQUIDBEES-like parking at 1,000/unit
        return store.create_portfolio(
            "priority",
            "LIQUIDBEES",
            Decimal(10000),
            [StrategyWeight("RELIANCE", 0.6), StrategyWeight("TCS", 0.4)],
        )

    LB_PRICES = {**PRICES, "LIQUIDBEES": Decimal(1000)}

    def invest(self, store, pid):
        run_and_execute(
            store,
            pid,
            StrategyActionType.INITIAL_INVESTMENT,
            100000,
            prices=self.LB_PRICES,
        )
        state = load_state(store, pid)
        assert state.cash == Decimal(1000) and state.holdings["LIQUIDBEES"] == 3
        return state

    def withdraw(self, store, pid, amount):
        return run(
            store, pid, StrategyActionType.WITHDRAW_FUNDS, amount, prices=self.LB_PRICES
        )

    def test_cash_balance_covers_it(self, store, lb_pid):
        self.invest(store, lb_pid)
        preview = self.withdraw(store, lb_pid, 300)
        assert preview.fills == []  # nothing sold: cash balance pays it
        assert preview.withdrawal == Decimal(300)
        assert preview.cash_after == Decimal(700)

    def test_then_just_enough_parked_units(self, store, lb_pid):
        self.invest(store, lb_pid)
        # 1,000 from cash, 1,500 still needed -> 2 units; client gets 3,000
        preview = self.withdraw(store, lb_pid, 2500)
        assert [(f.side.value, f.ticker, f.quantity) for f in preview.fills] == [
            ("sell", "LIQUIDBEES", 2)
        ]
        assert preview.withdrawal == Decimal(3000)
        execute(store, preview)
        after = load_state(store, lb_pid)
        assert after.cash == 0
        assert after.holdings["LIQUIDBEES"] == 1
        assert_ledger_matches(store, lb_pid)

    def test_stocks_sold_only_after_cash_and_parked_used_up(self, store, lb_pid):
        before = self.invest(store, lb_pid)
        preview = self.withdraw(store, lb_pid, 20000)
        assert preview.errors == []
        sold = {f.ticker: f.quantity for f in preview.fills}
        assert sold["LIQUIDBEES"] == 3  # all parked units
        assert {"RELIANCE", "TCS"} <= sold.keys()
        assert preview.withdrawal >= 20000
        execute(store, preview)
        after = load_state(store, lb_pid)
        assert after.cash == 0
        assert "LIQUIDBEES" not in after.holdings
        assert before.holdings["RELIANCE"] > after.holdings["RELIANCE"]
        assert_ledger_matches(store, lb_pid)

    def test_plan_withdrawal(self):
        from ui.engine import plan_withdrawal

        plan = plan_withdrawal(Decimal(10000), Decimal("34.50"), 37, Decimal(1000))
        assert plan.cash_used == Decimal("34.50")
        assert plan.parked_units == 10
        assert plan.from_stocks == 0
        plan = plan_withdrawal(Decimal(10000), Decimal(500), 3, Decimal(1000))
        assert (plan.parked_units, plan.from_stocks) == (3, Decimal(6500))
