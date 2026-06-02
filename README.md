# Portfolio Actions

A Python SDK for Portfolio Actions @ Flameback Capital.

## Installation

```bash
pip install portfolio-actions
```

## Core Concepts

### Types (`src.types`)

Pydantic models for portfolio data structures:

- `NetInvestment` - Net investment transaction record (timestamp, addition, withdrawal)
- `Gain` - Realized and unrealized gains (timestamp, realised, unrealised)
- `NetAssetValueRow` - NAV computation row with all NAV fields
- `StrategyAsset` - Portfolio asset with ticker, quantity, and last_trade_price
- `StrategyWeight` - Target weight for a ticker with last_trade_price
- `StrategyWeights` - Collection of weights with minimum_investment
- `StrategyActionResult` - Result of a strategy action with records, amount_offset, b_needs_execution
- `ActionType` - Enum: `ADD_FUNDS`, `WITHDRAW_FUNDS`, `REBALANCE`, `INITIAL_INVESTMENT`, `LIQUIDATE`, `REPAIR`

### Portfolio (`src.portfolio`)

- `NetAssetValue` - Compute NAV over time from investment records and gains
- `StrategyAction` - Compute optimal trade orders for various action types

### Stats (`src.stats`)

- `FinanceStatics` - Financial statistics utilities (returns, volatility, Sharpe ratio, etc.)

## Usage

### Compute Optimal Portfolio

```python
from src.portfolio import StrategyAction
from src.types import StrategyAsset, StrategyWeight, StrategyWeights, ActionType

action = StrategyAction(
    opening_assets=[StrategyAsset(ticker="INFY", quantity=100, last_trade_price=150.0)],
    broker_quantities={"INFY": 100.0},
    type=ActionType.ADD_FUNDS,
    amount=10000.0,
    cash_balance=5000.0,
    weights_data=StrategyWeights(
        weights=[StrategyWeight(ticker="INFY", weight=1.0, last_trade_price=150.0)],
        minimum_investment=1000.0,
    ),
    cash_parking_ticker="CASH",
    cash_parking_last_trade_price=100.0,
    slippage_buffer=0.001,
)

result = action.get_optimal_portfolio()
print(result.records)
print(result.amount_offset)
print(result.b_needs_execution)
```

### Compute NAV

```python
from src.portfolio import NetAssetValue
from src.types import NetInvestment, Gain

nav = NetAssetValue(
    net_investment_records=[
        NetInvestment(timestamp=1000, addition=5000.0, withdrawal=0.0),
    ],
    gains=[
        Gain(timestamp=1000, realised=0.0, unrealised=100.0),
    ],
)

rows = nav.compute()
for row in rows:
    print(row.timestamp, row.nav)
```

### Run API Server

```bash
FB_DATA_TOKEN=your_token fastapi dev main.py
```

See [DOCS.md](DOCS.md) for complete API documentation.

### Endpoints

- `POST /optimal-portfolio` - Compute optimal trade orders
- `POST /compute-nav` - Compute net asset value over time

## Development

```bash
# Install dependencies
uv sync

# Run tests
pytest tests/ -v

# Type check
uv run ty check src/

# Run linter
uv run ruff check .
```

## Project Structure

```
portfolio_actions/
├── api/              # FastAPI routes and models
│   ├── models.py     # Request/response Pydantic models
│   ├── routes.py     # Route handlers
│   └── dependencies.py
├── portfolio/        # Portfolio computation
│   ├── nav.py        # NetAssetValue
│   └── strategy_action.py
├── stats/            # Financial statistics
│   └── main.py       # FinanceStatics
└── types/            # Data models
    ├── main.py       # Pydantic models
    └── utils.py      # Utilities (decimal, weighted_average)
```
