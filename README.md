# Portfolio Actions

A Python SDK for Portfolio Actions @ Flameback Capital.

## Installation

```bash
pip install portfolio-actions
```

## Core Concepts

### Types (`portfolio_actions.types`)

Pydantic models for portfolio data structures:

- `NetInvestment` - Net investment transaction record
- `Gain` - Realized and unrealized gains
- `NetAssetValueRow` - NAV computation row
- `StrategyAsset` - Portfolio asset with ticker, quantity, and price
- `StrategyWeight` - Target weight for a ticker
- `StrategyWeights` - Collection of weights with minimum investment
- `StrategyActionResult` - Result of a strategy action computation
- `ActionType` - Enum: `ADD_FUNDS`, `WITHDRAW_FUNDS`, `REBALANCE`, `INITIAL_INVESTMENT`, `LIQUIDATE`, `REPAIR`

### Portfolio (`portfolio_actions.portfolio`)

- `NetAssetValue` - Compute NAV over time from investment records and gains
- `StrategyAction` - Compute optimal trade orders for various action types

### Stats (`portfolio_actions.stats`)

- `FinanceStatics` - Financial statistics utilities (returns, volatility, Sharpe ratio, etc.)

## Usage

### Compute Optimal Portfolio

```python
from portfolio_actions.portfolio import StrategyAction
from portfolio_actions.types import StrategyAsset, StrategyWeight, StrategyWeights, ActionType

action = StrategyAction(
    OpeningAssets=[StrategyAsset(Ticker="INFY", Quantity=100, LastTradePrice=150.0)],
    BrokerQuantities={"INFY": 100.0},
    Type=ActionType.ADD_FUNDS,
    Amount=10000.0,
    CashBalance=5000.0,
    WeightsData=StrategyWeights(
        Weights=[StrategyWeight(Ticker="INFY", Weight=1.0, LastTradePrice=150.0)],
        MinimumInvestment=1000.0,
    ),
    CashParkingTicker="CASH",
    CashParkingLastTradePrice=100.0,
    slippage_buffer=0.001,
)

result = action.GetOptimalPortfolio()
print(result.Records)
print(result.AmountOffset)
print(result.bNeedsExecution)
```

### Compute NAV

```python
from portfolio_actions.portfolio import NetAssetValue
from portfolio_actions.types import NetInvestment, Gain

nav = NetAssetValue(
    NetInvestmentRecords=[
        NetInvestment(Timestamp=1000, Addition=5000.0, Withdrawl=0.0),
    ],
    Gains=[
        Gain(Timestamp=1000, Realised=0.0, Unrealised=100.0),
    ],
)

rows = nav.Compute()
for row in rows:
    print(row.timestamp, row.nav)
```

### Run API Server

```bash
FB_DATA_TOKEN=your_token fastapi dev src/api/
```

Or using uv:

```bash
FB_DATA_TOKEN=your_token uv run fastapi dev src/api/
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
