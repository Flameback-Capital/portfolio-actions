# Portfolio Actions API

FastAPI service for portfolio management operations.

## Base URL

```
https://kite.data.flameback.co.in/
```

## Authentication

Requires `FB_DATA_TOKEN` environment variable for DataServerClient price fetching.

---

## Endpoints

### POST /optimal-portfolio

Compute optimal trade orders based on portfolio state and action type.

**Request Body:**

```json
{
  "opening_assets": [{ "ticker": "INFY", "quantity": 100 }],
  "broker_quantities": {
    "INFY": 100.0
  },
  "action_type": "ADD_FUNDS",
  "amount": 10000.0,
  "cash_balance": 5000.0,
  "weights": [{ "ticker": "INFY", "weight": 1.0 }],
  "minimum_investment": 1000.0,
  "cash_parking_ticker": "CASH",
  "cash_parking_last_trade_price": 100.0,
  "slippage_buffer": 0.001
}
```

**Fields:**

| Field                           | Type                        | Required | Description                                                                                             |
| ------------------------------- | --------------------------- | -------- | ------------------------------------------------------------------------------------------------------- |
| `opening_assets`                | `list[StrategyAssetInput]`  | Yes      | Current holdings                                                                                        |
| `broker_quantities`             | `dict[str, float]`          | Yes      | Broker-reported quantities                                                                              |
| `action_type`                   | `ActionType`                | Yes      | Type of action: `ADD_FUNDS`, `WITHDRAW_FUNDS`, `REBALANCE`, `INITIAL_INVESTMENT`, `LIQUIDATE`, `REPAIR` |
| `amount`                        | `float`                     | Yes      | Action amount                                                                                           |
| `cash_balance`                  | `float`                     | Yes      | Available cash                                                                                          |
| `weights`                       | `list[StrategyWeightInput]` | Yes      | Target portfolio weights                                                                                |
| `minimum_investment`            | `float`                     | Yes      | Minimum investment threshold                                                                            |
| `cash_parking_ticker`           | `str`                       | Yes      | Ticker for cash parking instrument                                                                      |
| `cash_parking_last_trade_price` | `float`                     | Yes      | Last trade price of parking instrument                                                                  |
| `slippage_buffer`               | `float`                     | No       | Default: `0.001` (0.1%)                                                                                 |

**StrategyAssetInput:**

```json
{ "ticker": "string", "quantity": "integer" }
```

**StrategyWeightInput:**

```json
{ "ticker": "string", "weight": "float" }
```

**Response:**

```json
{
  "records": [
    {
      "ticker": "INFY",
      "pre_money_quantity": 100,
      "post_money_quantity": 150,
      "order_quantity": 50,
      "last_trade_price": 150.0,
      "allocated_amount": 7500.0,
      "value": 7500.0
    }
  ],
  "amount_offset": 1000.0,
  "b_needs_execution": true
}
```

**Error Responses:**

- `503 Service Unavailable` - Price data temporarily unavailable
- `422 Unprocessable Entity` - Validation error

---

### POST /compute-nav

Compute net asset value over time.

**Request Body:**

```json
{
  "net_investment_records": [
    {
      "Timestamp": 1000,
      "Addition": 5000.0,
      "Withdrawl": 0.0
    }
  ],
  "gains": [
    {
      "Timestamp": 1000,
      "Realised": 0.0,
      "Unrealised": 100.0
    }
  ]
}
```

**Fields:**

| Field                    | Type                       | Required | Description                   |
| ------------------------ | -------------------------- | -------- | ----------------------------- |
| `net_investment_records` | `list[NetInvestmentInput]` | Yes      | Net investment transactions   |
| `gains`                  | `list[GainInput]`          | Yes      | Realized and unrealized gains |

**NetInvestmentInput:**

```json
{
  "Timestamp": "integer (Unix timestamp)",
  "Addition": "float",
  "Withdrawl": "float"
}
```

**GainInput:**

```json
{
  "Timestamp": "integer (Unix timestamp)",
  "Realised": "float",
  "Unrealised": "float"
}
```

**Response:**

```json
{
  "rows": [
    {
      "timestamp": 86400,
      "addition": 5000.0,
      "withdrawal": 0.0,
      "net_investment_amount": 5000.0,
      "units_bought": 50.0,
      "units_sold": 0.0,
      "balance_units": 50.0,
      "realised": 0.0,
      "unrealised": 100.0,
      "current_value": 5100.0,
      "nav": 102.0
    }
  ]
}
```

**Error Responses:**

- `500 Internal Server Error` - Internal computation error

---

## Action Types

| Value                | Description                                 |
| -------------------- | ------------------------------------------- |
| `ADD_FUNDS`          | Add funds to portfolio                      |
| `WITHDRAW_FUNDS`     | Withdraw funds from portfolio               |
| `REBALANCE`          | Rebalance portfolio to target weights       |
| `INITIAL_INVESTMENT` | Initial investment at start                 |
| `LIQUIDATE`          | Liquidate entire portfolio                  |
| `REPAIR`             | Repair portfolio to match broker quantities |

---

## Running Locally

```bash
# Install dependencies
uv sync

# Run server
FB_DATA_TOKEN=your_token fastapi dev src/api/
```

**Environment Variables:**

| Variable           | Required | Default                              | Description                    |
| ------------------ | -------- | ------------------------------------ | ------------------------------ |
| `FB_DATA_TOKEN`    | Yes      | -                                    | API token for DataServerClient |
| `FB_DATA_BASE_URL` | No       | `https://kite.data.flameback.co.in/` | Data server base URL           |

---

## Example Usage

### Python

```python
import httpx

async def get_optimal_portfolio():
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "http://localhost:8000/optimal-portfolio",
            json={
                "opening_assets": [{"ticker": "INFY", "quantity": 100}],
                "broker_quantities": {"INFY": 100.0},
                "action_type": "ADD_FUNDS",
                "amount": 10000.0,
                "cash_balance": 5000.0,
                "weights": [{"ticker": "INFY", "weight": 1.0}],
                "minimum_investment": 1000.0,
                "cash_parking_ticker": "CASH",
                "cash_parking_last_trade_price": 100.0,
            },
        )
        return response.json()
```

### cURL

```bash
curl -X POST http://localhost:8000/optimal-portfolio \
  -H "Content-Type: application/json" \
  -d '{
    "opening_assets": [{"ticker": "INFY", "quantity": 100}],
    "broker_quantities": {"INFY": 100.0},
    "action_type": "ADD_FUNDS",
    "amount": 10000.0,
    "cash_balance": 5000.0,
    "weights": [{"ticker": "INFY", "weight": 1.0}],
    "minimum_investment": 1000.0,
    "cash_parking_ticker": "CASH",
    "cash_parking_last_trade_price": 100.0
  }'
```
