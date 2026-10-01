"""Full flow on fixed prices: trades, cash balance and parked fund after each step.

Run:  uv run pytest tests/test_cash_flow.py -s -q
"""

from decimal import Decimal

from src import StrategyActionType as Action
from src import StrategyWeight, StrategyWeights
from ui.engine import execute, load_state, preview_action
from ui.store import Store

PARKING = "LIQUIDBEES"

PRICES = {
    "RELIANCE": 1167.2, "TCS": 2075.0, "HDFCBANK": 717.5, "INFY": 1023.15,
    "ICICIBANK": 1313.2, "BHARTIARTL": 1738.8, "ITC": 255.75, "LT": 3677.9,
    "SBIN": 950.8, "AXISBANK": 1221.0, "KOTAKBANK": 417.1, "MARUTI": 11382.0,
    "SUNPHARMA": 1804.0, "HINDUNILVR": 1839.7, "BAJFINANCE": 941.55,
    "TITAN": 4526.3, "M&M": 2840.2, "NTPC": 316.9, "LIQUIDBEES": 1000.0,
}  # fmt: skip


def make_weights():
    return StrategyWeights(
        weights=[
            StrategyWeight(ticker="RELIANCE", weight=0.08),
            StrategyWeight(ticker="TCS", weight=0.07),
            StrategyWeight(ticker="HDFCBANK", weight=0.07),
            StrategyWeight(ticker="INFY", weight=0.06),
            StrategyWeight(ticker="ICICIBANK", weight=0.06),
            StrategyWeight(ticker="BHARTIARTL", weight=0.06),
            StrategyWeight(ticker="ITC", weight=0.06),
            StrategyWeight(ticker="LT", weight=0.06),
            StrategyWeight(ticker="SBIN", weight=0.05),
            StrategyWeight(ticker="AXISBANK", weight=0.05),
            StrategyWeight(ticker="KOTAKBANK", weight=0.05),
            StrategyWeight(ticker="MARUTI", weight=0.05),
            StrategyWeight(ticker="SUNPHARMA", weight=0.05),
            StrategyWeight(ticker="HINDUNILVR", weight=0.05),
            StrategyWeight(ticker="BAJFINANCE", weight=0.05),
            StrategyWeight(ticker="TITAN", weight=0.05),
            StrategyWeight(ticker="M&M", weight=0.05),
            StrategyWeight(ticker="NTPC", weight=0.03),
        ],
        minimum_investment=25000,
    )


def step(store, pid, action, amount=0):
    """Run one action, print what happened, return the new state."""
    before = load_state(store, pid)
    preview = preview_action(
        store.get_portfolio(pid),
        store.get_weights(pid),
        before,
        action,
        Decimal(amount),
        {t: Decimal(str(p)) for t, p in PRICES.items()},
    )
    assert preview.errors == [], preview.errors
    execute(store, preview)
    after = load_state(store, pid)

    title = f"{action.value} {amount:,}" if amount else action.value
    print(f"\n========== {title} ==========")
    for f in preview.fills:
        print(
            f"{f.side.value.upper():<4} {f.ticker:<11} {f.quantity:>4} x"
            f" {f.price:>9,.2f} = {f.quantity * f.price:>11,.2f}"
        )
    if not preview.fills:
        print("no trades")
    parked_before = before.holdings.get(PARKING, 0)
    parked_after = after.holdings.get(PARKING, 0)
    print("-" * 46)
    print(f"CASH BALANCE   {before.cash:>12,.2f}  ->  {after.cash:>12,.2f}")
    print(f"PARKED UNITS   {parked_before:>12}  ->  {parked_after:>12}")
    if preview.deposit:
        print(f"ADDED          {preview.deposit:>12,.2f}")
    if preview.withdrawal:
        print(f"PAID TO CLIENT {preview.withdrawal:>12,.2f}")
    return after


def test_full_flow():
    store = Store(":memory:")
    weights = make_weights()
    pid = store.create_portfolio(
        "flow", PARKING, weights.minimum_investment, weights.weights
    )

    s = step(store, pid, Action.INITIAL_INVESTMENT, 100000)
    assert (s.cash, s.holdings[PARKING]) == (Decimal("729.35"), 18)

    s = step(store, pid, Action.ADD_FUNDS, 50000)
    assert (s.cash, s.holdings[PARKING]) == (Decimal("834.50"), 37)

    s = step(store, pid, Action.WITHDRAW_FUNDS, 800)  # paid from cash only
    assert (s.cash, s.holdings[PARKING]) == (Decimal("34.50"), 37)

    s = step(store, pid, Action.WITHDRAW_FUNDS, 10000)  # cash, then 10 units
    assert (s.cash, s.holdings[PARKING]) == (Decimal(0), 27)

    s = step(store, pid, Action.REBALANCE)
    assert (s.cash, s.holdings[PARKING]) == (Decimal("191.25"), 21)

    s = step(store, pid, Action.LIQUIDATE)  # everything sold and paid out
    assert (s.cash, s.holdings) == (Decimal(0), {})

    # money in = money paid out: 1,50,000 = 800 + 10,034.50 + 1,39,165.50
    paid = -sum(r.amount for r in store.get_ledger(pid) if r.kind == "WITHDRAW_CASH")
    assert paid == Decimal(150000)
