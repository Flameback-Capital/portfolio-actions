# FastAPI Service for Portfolio Actions

**Date:** 2026-06-02
**Status:** Approved

## Overview

Expose `portfolio_actions` business logic via a FastAPI HTTP service with two endpoints:
- `POST /optimal-portfolio` — compute optimal trade orders
- `POST /compute-nav` — compute net asset value over time

The project involves:
1. Converting existing dataclass models to Pydantic `BaseModel` with backward-compatible aliases
2. Creating API-specific request/response models
3. Building FastAPI route handlers
4. Integrating `DataServerClient` for real-time price fetching

---

## Project Structure

```
portfolio_actions/
├── api/
│   ├── __init__.py
│   ├── models.py        # Pydantic request/response models
│   ├── routes.py        # FastAPI route handlers
│   └── dependencies.py  # DataServerClient initialization
├── types/
│   ├── __init__.py
│   ├── main.py          # Pydantic BaseModel versions of existing models
│   └── utils.py
├── portfolio/
├── stats/
└── __init__.py
```

---

## Type Migration

### Strategy

Convert all dataclass models in `types/main.py` to Pydantic `BaseModel`:

- Use `Field(alias="OriginalName")` for backward compatibility with existing callers
- Set `model_config = ConfigDict(populate_by_name=True)` to allow both aliased and snake_case names
- `frozen=True` dataclasses become `BaseModel` with `frozen=True`
- Properties decorated with `@computed_field` become Pydantic computed fields
- Static methods preserved as-is
- `model_validate` replaces direct constructor calls

### Models to Convert

| Model | Notes |
|-------|-------|
| `TransactionType` | StrEnum — no change needed |
| `ActionType` | StrEnum — no change needed |
| `DAMCustomerType` | StrEnum — no change needed |
| `ISOCurrency` | StrEnum — no change needed |
| `NetInvestment` | Simple frozen model |
| `Gain` | Simple frozen model |
| `NetAssetValueRow` | Has defaults |
| `StrategyAsset` | Remove `LastTradePrice` from API contract — fetched internally |
| `StrategyWeight` | Remove `LastTradePrice` from API contract — fetched internally |
| `StrategyWeights` | Contains list of `StrategyWeight` |
| `StrategyActionResultRecord` | Response includes fetched `LastTradePrice` |
| `StrategyActionResult` | Contains list of records |
| `ReconciliationRecord` | Simple model |
| `StrategyReconciliation` | Static method `GetReconciliation` preserved |
| `DAMApplication` | Frozen, has methods |
| `PriceSeries` | Simple frozen model |
| `TradeRecord` | Simple model |
| `TradeBalance` | Has static method `Generate`, has properties |
| `TradeBalancePositions` | Has properties |

### Backward Compatibility

The `__init__.py` re-exports remain unchanged. Existing internal code (portfolio, stats modules) continue using the same class names — the migration is transparent since Pydantic models are structurally compatible with dataclasses for the consumers that matter.

---

## API Models (`api/models.py`)

### OptimalPortfolioRequest

```python
class OptimalPortfolioRequest(BaseModel):
    opening_assets: list[StrategyAssetInput]  # no LastTradePrice
    broker_quantities: dict[str, float]
    action_type: ActionType
    amount: float
    cash_balance: float
    weights: list[StrategyWeightInput]  # no LastTradePrice
    minimum_investment: float
    cash_parking_ticker: str
    cash_parking_last_trade_price: float
    slippage_buffer: float = 0.001

class StrategyAssetInput(BaseModel):
    ticker: str
    quantity: int

class StrategyWeightInput(BaseModel):
    ticker: str
    weight: float
```

### OptimalPortfolioResponse

```python
class OptimalPortfolioResponse(BaseModel):
    records: list[StrategyActionResultRecordOutput]
    amount_offset: float
    b_needs_execution: bool

class StrategyActionResultRecordOutput(BaseModel):
    ticker: str
    pre_money_quantity: float
    post_money_quantity: float
    order_quantity: float
    last_trade_price: float  # fetched and included in response
    allocated_amount: float
    value: float  # computed
```

### ComputeNavRequest

```python
class ComputeNavRequest(BaseModel):
    net_investment_records: list[NetInvestment]
    gains: list[Gain]
```

### ComputeNavResponse

```python
class ComputeNavResponse(BaseModel):
    rows: list[NetAssetValueRow]
```

---

## Route Handlers (`api/routes.py`)

### POST /optimal-portfolio

**Flow:**
1. Validate `OptimalPortfolioRequest` with Pydantic
2. Collect all unique tickers from `opening_assets` and `weights`
3. Call `DataServerClient.ltp_exchange("NSE", tickers)` to fetch current prices
4. If fetch fails → return HTTP 503 with `{"detail": "Price data temporarily unavailable"}`
5. Hydrate `OpeningAssets` and `WeightsData` with fetched prices:
   - `StrategyAsset(ticker=a.ticker, quantity=a.quantity, last_trade_price=fetched_price[a.ticker])`
   - `StrategyWeight(ticker=w.ticker, weight=w.weight, last_trade_price=fetched_price[w.ticker])`
6. Instantiate `StrategyAction` and call `GetOptimalPortfolio()`
7. Return `OptimalPortfolioResponse`

### POST /compute-nav

**Flow:**
1. Validate `ComputeNavRequest` with Pydantic
2. Instantiate `NetAssetValue` with provided records
3. Call `Compute()`
4. Return `ComputeNavResponse`

---

## Dependencies

Add to `pyproject.toml`:

```toml
dependencies = [
    "fastapi>=0.115.0",
    "uvicorn>=0.34.0",
    "httpx>=0.28.0",
    "pydantic>=2.10.0",
]
```

The `fb_data` package is assumed to already provide `DataServerClient`.

---

## Error Handling

| Scenario | Response |
|----------|----------|
| `DataServerClient.ltp_exchange` fails | HTTP 503 — `"Price data temporarily unavailable"` |
| Request validation fails | HTTP 422 — Pydantic validation details |
| Unexpected error | HTTP 500 — FastAPI default |

---

## Configuration

`DataServerClient` initialized in `api/dependencies.py`:

```python
from fb_data import DataServerClient

def get_data_client() -> DataServerClient:
    return DataServerClient(
        base_url="https://kite.data.flameback.co.in/",
        token=os.environ["FB_DATA_TOKEN"],
    )
```

Token loaded from environment variable `FB_DATA_TOKEN`.

---

## Testing

- **Unit tests:** Pydantic model validation, edge cases
- **Integration tests:** Routes with mocked `DataServerClient`
- **Contract tests:** Ensure API response shape matches spec

---

## Implementation Order

1. Add dependencies to `pyproject.toml`
2. Create `api/` directory structure
3. Create `api/models.py` with request/response models
4. Create `api/dependencies.py` with `DataServerClient` factory
5. Create `api/routes.py` with endpoint handlers
6. Convert `types/main.py` from dataclasses to Pydantic
7. Update `types/__init__.py` if needed
8. Add unit tests
9. Update pyproject.toml with FastAPI dev dependency