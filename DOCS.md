# Portfolio Actions SDK

## Overview

Python SDK for generating portfolio trade orders and computing net asset value.

## Core Classes

### StrategyAction (`src/main.py`)

Computes optimal buy/sell orders for a portfolio. Prices are supplied via `prices_dict`.

**Constructor:**

```python
StrategyAction(
    opening_assets: list[StrategyAsset],    # Current holdings
    broker_quantities: dict[str, int],      # Ticker -> quantity at broker
    prices_dict: dict[str, float],          # Ticker -> last trade price
    action_type: StrategyActionType,        # See below
    amount: float,                          # Action amount
    cash_balance: float,                    # Available cash
    weights_data: StrategyWeights,          # Target weights
    exchange: str,                          # Exchange code (e.g. "NSE")
    cash_parking_ticker: str,               # Ticker for parking residual cash
)
```

**Action types:**

| Type                 | Behavior                                                     |
| -------------------- | ------------------------------------------------------------ |
| `ADD_FUNDS`          | Allocate `amount` across weights by target quantity          |
| `INITIAL_INVESTMENT` | Same as ADD_FUNDS; rejects if `opening_assets` non-empty     |
| `WITHDRAW_FUNDS`     | Sell assets to raise `amount`; refuses if below minimum      |
| `REBALANCE`          | Sell non-target tickers, then buy/sell toward target weights |
| `LIQUIDATE`          | Sell all broker quantities                                   |
| `REPAIR`             | Top up underweight positions to minimum quantity             |

**Result:** `StrategyActionResult` with `records`, `amount_offset`, `needs_execution`.

### NetAssetValue (`src/types.py`)

Computes daily NAV from investment records and gains.

```python
nav = NetAssetValue(net_investment_records=[...], gains=[...])
rows = nav.compute()  # list[NetAssetValueRow]
```

### generate_trade_balances (`src/main.py`)

FIFO-based per-ticker balance computation from trade history.

```python
balances = generate_trade_balances(trades_asc)  # list[TradeBalance]
```
