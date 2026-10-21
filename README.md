# Portfolio Actions

Python SDK for portfolio trade generation and NAV computation.

## Installation

### Boring Method (pip)

```bash
pip install portfolio-actions
```

### Cool Method (uv)

```bash
uv add portfolio-actions
```

## Usage

All monetary/price/weight fields accept `float`, `int`, or `Decimal` on input and are normalized to `Decimal` on construction (via `Decimal(str(value))`, so `0.1` behaves as the decimal `0.1`, not the closest binary float) — every calculation and every returned value is `Decimal`. Quantities (share counts) stay plain `int`.

The one exception is `StrategyAction.slippage_rate`, which is _not_ coerced: pass it as a `Decimal` (e.g. `Decimal("0.005")`), otherwise arithmetic on it raises `TypeError`.

Everything public is re-exported from the package root, so `from portfolio_actions import ...`
is the recommended import style.

### StrategyAction

Generate optimal trade orders (buy/sell quantities) for a portfolio based on action type, target weights, and live prices.

```python
from decimal import Decimal

from portfolio_actions import (
    StrategyAction,
    StrategyActionType,
    StrategyAsset,
    StrategyWeight,
    StrategyWeights,
)

action = StrategyAction(
    opening_assets=[StrategyAsset(ticker="INFY", quantity=100, last_trade_price=150.0)],
    broker_quantities={"INFY": 100, "CASH": 0},
    prices_dict={"INFY": 150.0, "CASH": 1.0},
    action_type=StrategyActionType.ADD_FUNDS,
    amount=10000.0,
    cash_balance=5000.0,
    weights_data=StrategyWeights(
        weights=[StrategyWeight(ticker="INFY", weight=1.0)],
        minimum_investment=1000.0,
    ),
    cash_parking_ticker="CASH",
    slippage_rate=Decimal("0.005"),
)

result = action.get_optimal_portfolio()
# result.records: list[StrategyActionResultRecord] with ticker, pre/post money qty, order qty
# result.amount_offset: residual cash
# result.needs_execution: bool
```

Action types: `ADD_FUNDS`, `INITIAL_INVESTMENT`, `WITHDRAW_FUNDS`, `REBALANCE`, `LIQUIDATE`, `REPAIR`.

Every ticker in `broker_quantities`, plus the `cash_parking_ticker`, must have an entry in `prices_dict` — otherwise construction raises `ValueError`.

Order quantities are sized conservatively against `slippage_rate` so a filled order cannot overshoot the intended amount:

- buys: `floor(amount / (price * (1 + slippage_rate)))`
- sells: `ceil(amount / (price * (1 - slippage_rate)))`

Residual cash is parked in the `cash_parking_ticker` and reported back as `result.amount_offset`. See [DOCS.md](DOCS.md) for the full per-action-type behaviour.

### NetAssetValue

Compute NAV over time from net investment records and periodic gains.

```python
import datetime

from portfolio_actions import Gain, NetAssetValue, NetInvestment

nav = NetAssetValue(
    net_investment_records=[
        NetInvestment(timestamp=datetime.datetime(2024, 1, 1), addition=100000.0, withdrawal=0.0),
    ],
    gains=[
        Gain(timestamp=datetime.datetime(2024, 1, 1), realised=0.0, unrealised=5000.0),
    ],
)
rows = nav.compute()
# rows: list[NetAssetValueRow] with nav, balance_units, current_value, etc.
```

Both `net_investment_records` and `gains` are expected **newest first**. The oldest investment seeds the opening balance (units are issued at a 1:100 rate, i.e. `opening_cash / 100`), and rows are then emitted day by day, forward-filling gains and investments on days with no new data.

### Trade Balances

Compute per-ticker balance quantity, average price, and realized gains from trade history.

```python
import datetime

from portfolio_actions import TradeRecord, TransactionType, generate_trade_balances

trades = [
    TradeRecord(TransactionType.BUY, datetime.datetime(2024, 1, 1), "INFY", 100, 150.0),
    TradeRecord(TransactionType.SELL, datetime.datetime(2024, 1, 2), "INFY", 50, 160.0),
]
balances = generate_trade_balances(trades)
# balances: list[TradeBalance] with balance_quantity, average_price, realised_gains
# also: quantity_sold, average_sell_price, average_buy_price, trades
```

Matching is FIFO: SELLs consume the oldest open BUYs first, and the realised gain is the price difference per matched unit. A SELL that cannot be covered by an earlier BUY is kept as an open short and surfaces as a negative `balance_quantity`.

### Reconciliation

Compare book holdings against broker quantities.

```python
from portfolio_actions import StrategyAsset, get_reconciliation

reconciliation = get_reconciliation(
    opening_assets=[StrategyAsset(ticker="INFY", quantity=100, last_trade_price=150.0)],
    broker_quantities={"INFY": 98},
)
# reconciliation.records: list[ReconciliationRecord] with ticker, book_quantity, broker_quantity
# reconciliation.records[0].missing_quantity: int
# reconciliation.is_reconciled: bool
```

## Development

```bash
uv sync
pytest tests/ -v
```

Lint and type-check (also wired into pre-commit):

```bash
uv run ruff check
uv run ty check
```

## Project Structure

```
src/
└── portfolio_actions/
    ├── __init__.py   # Re-exports the full public API
    ├── types.py      # Dataclasses: StrategyAsset, TradeRecord, NetAssetValue, etc.
    └── main.py       # StrategyAction, generate_trade_balances, get_reconciliation
```
