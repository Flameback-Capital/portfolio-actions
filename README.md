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
    type=ActionType.ADD_FUNDS,
    amount=10000.0,
    cash_balance=5000.0,
    weights_data=StrategyWeights(
        weights=[StrategyWeight(ticker="INFY", weight=1.0, last_trade_price=150.0)],
        minimum_investment=1000.0,
    ),
    cash_parking_ticker="CASH",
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

## StrategyAction Flow Diagrams

`StrategyAction.getPortfolioActions()` dispatches to a handler based on the `ActionType` enum. Each handler produces a `PortfolioActionsResponse` containing a list of `StrategyActionRecord` orders and a residual `cash_balance`.

The dispatch map (from `src/portfolio/strategy_action.py:43-50`):

| `ActionType` | Handler |
| --- | --- |
| `ADD_FUNDS` | `_generate_add_funds_orders` |
| `INITIAL_INVESTMENT` | `_generate_initial_investment_orders` |
| `WITHDRAW_FUNDS` | `_generate_withdraw_funds_orders` |
| `REBALANCE` | `_generate_rebalance_orders` |
| `LIQUIDATE` | `_generate_liquidate_orders` |
| `REPAIR` | `_generate_repair_orders` |

Diagrams:

- [ADD_FUNDS](#add_funds)
- [INITIAL_INVESTMENT](#initial_investment)
- [WITHDRAW_FUNDS](#withdraw_funds)
- [REBALANCE](#rebalance)
- [LIQUIDATE](#liquidate)
- [REPAIR](#repair)

### ADD_FUNDS

Combine the new `amount` with the existing `cash_balance` into a single residual pool, then allocate the new `amount` across the portfolio weights (buying each ticker at its weight share) and park the entire residual (new + existing cash) into the cash-parking asset.

```mermaid
flowchart TD
    A([Start: ADD_FUNDS]) --> B["Init: actions=[];<br/>remaining_amount = cash_balance + self.amount"]
    B --> C{"Next ticker in<br/>portfolio_weights?"}
    C -->|No| I[Compute parking order from remaining_amount]
    C -->|Yes| D["price = prices_dict[ticker]<br/>alloted = self.amount * weight<br/>target_qty = safe_buy_qty(alloted, price)<br/>remaining -= price * target_qty<br/>record = create_record(ticker, target_qty, 0)"]
    D --> E{"record<br/>not None?"} 
    E -->|Yes| F[actions.append record]
    E -->|No| C
    F --> C
    I --> J{"parking record<br/>not None?"}
    J -->|Yes| K["actions.append record;<br/>remaining -= qty * parking_price"]
    J -->|No| M
    K --> M["Return PortfolioActionsResponse<br/>(records=actions,<br/>cash_balance=remaining_amount)"]
    M --> ENDNODE([End])
    classDef decision fill:#fff3e0,stroke:#e65100,stroke-width:1px
    classDef process fill:#e3f2fd,stroke:#0d47a1,stroke-width:1px
    classDef terminal fill:#e8f5e9,stroke:#1b5e20,stroke-width:1px
    class C,E,J decision
    class B,D,F,I,K,M process
    class A,ENDNODE terminal
```

### INITIAL_INVESTMENT

Delegates to `ADD_FUNDS`, so the residual pool starts at `cash_balance + amount` exactly as above. Rejects non-empty existing holdings so the first deposit is treated as a fresh portfolio.

```mermaid
flowchart TD
    A([Start: INITIAL_INVESTMENT]) --> B{"current_assets<br/>is empty?"}
    B -->|No| C["raise ValueError:<br/>'current_assets is not empty.<br/>Try ADD_FUNDS instead'"]
    B -->|Yes| D[Delegate to _generate_add_funds_orders]
    D --> E["Return PortfolioActionsResponse<br/>(records=actions,<br/>cash_balance=remaining_amount)"]
    C --> F([End with error])
    E --> ENDNODE([End])
    classDef decision fill:#fff3e0,stroke:#e65100,stroke-width:1px
    classDef process fill:#e3f2fd,stroke:#0d47a1,stroke-width:1px
    classDef terminal fill:#e8f5e9,stroke:#1b5e20,stroke-width:1px
    classDef error fill:#ffebee,stroke:#b71c1c,stroke-width:1px
    class B decision
    class D,E process
    class A,ENDNODE,F terminal
    class C error
```

### WITHDRAW_FUNDS

Pull `amount` out of the portfolio in this priority: free cash → cash-parking asset → proportional sells of held tickers. Refuses if the resulting portfolio would fall below `minimum_investment`.

```mermaid
flowchart TD
    A([Start: WITHDRAW_FUNDS]) --> B{"post_portfolio_value<br/>>= minimum_investment?"}
    B -->|No| C["raise ValueError:<br/>'Need to maintain minimum<br/>amount of minimum_investment'"]
    B -->|Yes| D["Init: amount = self.amount;<br/>remaining_amount = cash_balance"]
    D --> E{"amount<br/><= cash_balance?"}
    E -->|Yes| F["Return PortfolioActionsResponse<br/>(records=[],<br/>cash_balance=remaining_amount)"]
    E -->|No| G["amount -= cash_balance;<br/>actions = [];<br/>parking_qty = current_assets.get(parking, 0);<br/>parking_amount = parking_price * parking_qty"]
    G --> H{"amount<br/><= parking_amount?"}
    H -->|Yes| I["qty = safe_sell_qty(amount, parking_price);<br/>record = create_record(parking, 0, qty)"]
    I --> J{"record<br/>not None?"}
    J -->|Yes| K["actions.append record;<br/>remaining += qty * parking_price"]
    J -->|No| M
    K --> M["Return PortfolioActionsResponse<br/>(records=actions,<br/>cash_balance=remaining_amount)"]
    H -->|No| N["record = create_record(parking, 0, parking_qty);<br/>actions.append record;<br/>remaining += qty * parking_price;<br/>amount -= qty * parking_price"]
    N --> P{"Next ticker in<br/>portfolio_weights?"}
    P -->|No| M
    P -->|Yes| Q["alloted = amount * weight;<br/>sell_qty = min(safe_sell_qty(alloted, price),<br/>&nbsp;&nbsp;current_assets.get(ticker, 0));<br/>remaining += price * sell_qty;<br/>record = create_record(ticker, 0, sell_qty)"]
    Q --> R{"record<br/>not None?"}
    R -->|Yes| S[actions.append record]
    R -->|No| P
    S --> P
    F --> ENDNODE1([End])
    M --> ENDNODE2([End])
    C --> ENDNODE3([End with error])
    classDef decision fill:#fff3e0,stroke:#e65100,stroke-width:1px
    classDef process fill:#e3f2fd,stroke:#0d47a1,stroke-width:1px
    classDef terminal fill:#e8f5e9,stroke:#1b5e20,stroke-width:1px
    classDef error fill:#ffebee,stroke:#b71c1c,stroke-width:1px
    class B,E,H,J,P,R decision
    class D,G,I,K,N,Q,S,F,M process
    class A,ENDNODE1,ENDNODE2 terminal
    class C,ENDNODE3 error
```

### REBALANCE

Bring the portfolio back to target weights. For each ticker in `weights ∪ holdings`: if it has no weight, liquidate; otherwise, buy/sell toward the target. Park the residual.

```mermaid
flowchart TD
    A([Start: REBALANCE]) --> B["Init: actions=[];<br/>amount = pre_portfolio_value;<br/>remaining_amount = amount"]
    B --> C{"Next ticker in<br/>weights ∪ current_assets?"}
    C -->|No| I[Compute parking order from remaining_amount]
    C -->|Yes| D["weight = weights.get(ticker);<br/>present_qty = current_assets.get(ticker, 0)"]
    D --> E{"weight is None?<br/>(orphan ticker)"}
    E -->|Yes| F["record = create_record(ticker, 0, present_qty)<br/>(full SELL)"]
    F --> G["if record:<br/>remaining += qty * price"]
    E -->|No| H["alloted = amount * weight;<br/>target_qty = safe_buy_qty(alloted, price);<br/>remaining -= price * target_qty;<br/>record = create_record(ticker, target_qty, present_qty)"]
    G --> J{"record<br/>not None?"}
    H --> J
    J -->|Yes| K[actions.append record]
    J -->|No| C
    K --> C
    I --> L{"parking record<br/>not None?"}
    L -->|Yes| O["actions.append record;<br/>remaining -= qty * parking_price"]
    L -->|No| M
    O --> M["Return PortfolioActionsResponse<br/>(records=actions,<br/>cash_balance=remaining_amount)"]
    M --> ENDNODE([End])
    classDef decision fill:#fff3e0,stroke:#e65100,stroke-width:1px
    classDef process fill:#e3f2fd,stroke:#0d47a1,stroke-width:1px
    classDef terminal fill:#e8f5e9,stroke:#1b5e20,stroke-width:1px
    class C,E,J,L decision
    class B,D,F,G,H,I,K,M,O process
    class A,ENDNODE terminal
```

### LIQUIDATE

Sell every held asset at market and aggregate proceeds into the cash balance.

```mermaid
flowchart TD
    A([Start: LIQUIDATE]) --> B["Init: actions=[];<br/>remaining_amount = cash_balance"]
    B --> C{"Next (ticker, qty)<br/>in current_assets?"}
    C -->|No| E["Return PortfolioActionsResponse<br/>(records=actions,<br/>cash_balance=remaining_amount)"]
    C -->|Yes| D["price = prices_dict[ticker];<br/>remaining += price * qty;<br/>record = create_record(ticker, 0, qty)<br/>(SELL all)"]
    D --> F{"record<br/>not None?"}
    F -->|Yes| G[actions.append record]
    F -->|No| C
    G --> C
    E --> ENDNODE([End])
    classDef decision fill:#fff3e0,stroke:#e65100,stroke-width:1px
    classDef process fill:#e3f2fd,stroke:#0d47a1,stroke-width:1px
    classDef terminal fill:#e8f5e9,stroke:#1b5e20,stroke-width:1px
    class C,F decision
    class B,D,G,E process
    class A,ENDNODE terminal
```

### REPAIR

For each weighted ticker, compute a `min_qty` derived from the weight; if the position is already at or above `min_qty`, skip it. Otherwise, issue a top-up BUY to bring it to `min_qty` and debit the top-up cost from the residual. After the loop, park whatever remains.

```mermaid
flowchart TD
    A([Start: REPAIR]) --> B["Init: actions=[];<br/>amount = pre_portfolio_value;<br/>remaining_amount = amount"]
    B --> C{"Next ticker in<br/>portfolio_weights?"}
    C -->|No| H[Compute parking order from remaining_amount]
    C -->|Yes| D["allocated = amount * weight;<br/>min_qty = safe_buy_qty(allocated, price);<br/>remaining -= price * min_qty;<br/>present_qty = current_assets[ticker]"]
    D --> E{"present_qty<br/>>= min_qty?"}
    E -->|Yes| C
    E -->|No| F["record = create_record(ticker, min_qty, present_qty)<br/>(top-up BUY)"]
    F --> G{"record<br/>not None?"}
    G -->|Yes| I["actions.append record;<br/>remaining -= record.quantity * record.price"]
    G -->|No| C
    I --> C
    H --> J{"parking record<br/>not None?"}
    J -->|Yes| K["actions.append record;<br/>remaining -= qty * parking_price"]
    J -->|No| M
    K --> M["Return PortfolioActionsResponse<br/>(records=actions,<br/>cash_balance=remaining_amount)"]
    M --> ENDNODE([End])
    classDef decision fill:#fff3e0,stroke:#e65100,stroke-width:1px
    classDef process fill:#e3f2fd,stroke:#0d47a1,stroke-width:1px
    classDef terminal fill:#e8f5e9,stroke:#1b5e20,stroke-width:1px
    class C,E,G,J decision
    class B,D,F,H,I,K,M process
    class A,ENDNODE terminal
```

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
