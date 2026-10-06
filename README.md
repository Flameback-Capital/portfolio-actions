# Portfolio Actions

Python SDK for portfolio trade generation and NAV computation.

## Installation

### Boring Method (pip)

```bash
pip install portfolio-actions
```

### Cool Method (uuv)

```bash
uv add portfolio-actions
```

## Usage

All monetary/price/weight fields accept `float`, `int`, or `Decimal` on input and are
normalized to `Decimal` on construction (via `Decimal(str(value))`, so `0.1` behaves as
the decimal `0.1`, not the closest binary float) — every calculation and every returned
value is `Decimal`. Quantities (share counts) stay plain `int`.

### StrategyAction

Generate optimal trade orders (buy/sell quantities) for a portfolio based on action type, target weights, and live prices.

```python
from portfolio_actions.main import StrategyAction
from portfolio_actions.types import StrategyAsset, StrategyWeight, StrategyWeights, StrategyActionType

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
)

result = action.get_optimal_portfolio()
# result.records: list[StrategyActionResultRecord] with ticker, pre/post money qty, order qty
# result.amount_offset: residual cash
# result.needs_execution: bool
```

Action types: `ADD_FUNDS`, `INITIAL_INVESTMENT`, `WITHDRAW_FUNDS`, `REBALANCE`, `LIQUIDATE`, `REPAIR`.

### NetAssetValue

Compute NAV over time from net investment records and periodic gains.

```python
from portfolio_actions.types import NetInvestment, Gain, NetAssetValue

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

### Trade Balances

Compute per-ticker balance quantity, average price, and realized gains from trade history.

```python
from portfolio_actions.main import generate_trade_balances
from portfolio_actions.types import TradeRecord, TransactionType

trades = [
    TradeRecord(TransactionType.BUY, datetime.datetime(2024, 1, 1), "INFY", 100, 150.0),
    TradeRecord(TransactionType.SELL, datetime.datetime(2024, 1, 2), "INFY", 50, 160.0),
]
balances = generate_trade_balances(trades)
# balances: list[TradeBalance] with balance_quantity, average_price, realised_gains
```

## Development

```bash
uv sync
pytest tests/ -v
```

## Project Structure

```
src/
├── types.py   # Dataclasses: StrategyAsset, TradeRecord, NetAssetValue, etc.
└── main.py    # StrategyAction, generate_trade_balances, get_reconciliation
```
