# Portfolio Actions SDK

## Overview

Python SDK for generating portfolio trade orders and computing net asset value.

All public names are re-exported from the package root:

```python
from portfolio_actions import StrategyAction, StrategyActionType, get_reconciliation
```

The `portfolio_actions.main` and `portfolio_actions.types` submodules remain importable if
you prefer to import from a specific module.

## Numeric Handling

Money, price and weight fields accept `float`, `int` or `Decimal` and are normalized to
`Decimal` on construction via `to_decimal` (`Decimal(str(value))`), so `0.1` behaves as the
decimal `0.1` rather than the closest binary float. Every calculation and every returned
value is a `Decimal`; quantities (share counts) stay plain `int`.

`StrategyAction.slippage_rate` is the one exception — it is _not_ coerced, so it must be
passed as a `Decimal` (`Decimal("0.005")`). A `float` there raises `TypeError` while sizing
orders.

## Core Classes

### StrategyAction (`src/portfolio_actions/main.py`)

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
    cash_parking_ticker: str,               # Ticker for parking residual cash
    slippage_rate: Decimal,                 # Slippage buffer, e.g. Decimal("0.005")
)
```

Construction raises `ValueError` if any ticker in `broker_quantities`, or the
`cash_parking_ticker`, is missing from `prices_dict`. Prices carried by `opening_assets`
override the matching entry in `prices_dict`.

**Slippage-adjusted sizing** — quantities are deliberately rounded so that a filled order
cannot overshoot the intended amount:

| Side | Quantity                                        |
| ---- | ----------------------------------------------- |
| buy  | `floor(amount / (price * (1 + slippage_rate)))` |
| sell | `ceil(amount / (price * (1 - slippage_rate)))`  |

**Action types:**

| Type                 | Behavior                                                                                                                                                                                                                               |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ADD_FUNDS`          | Allocate `amount` across weights by target quantity; residual cash is parked in `cash_parking_ticker`. Raises if `amount <= 0`.                                                                                                        |
| `INITIAL_INVESTMENT` | Same as ADD_FUNDS; rejects if `opening_assets` non-empty                                                                                                                                                                               |
| `WITHDRAW_FUNDS`     | Sell assets to raise `amount` using the waterfall below; raises if `amount <= 0`, and refuses if the portfolio would fall below `weights_data.minimum_investment`.                                                                     |
| `REBALANCE`          | Sell non-target tickers, then buy/sell toward target weights sized on the portfolio value (plus the parked cash value when the cash parking ticker is not part of `opening_assets`); residual cash is parked in `cash_parking_ticker`. |
| `LIQUIDATE`          | Sell all broker quantities, including parked cash units                                                                                                                                                                                |
| `REPAIR`             | Top up underweight positions to minimum quantity; residual cash is parked in `cash_parking_ticker`                                                                                                                                     |

**`WITHDRAW_FUNDS` waterfall** — the amount is raised in this order, and a ticker sold in
more than one step is still reported as a single order:

1. **Cash balance** — use the available `cash_balance` first. If it already covers
   `amount`, no orders are produced and `needs_execution` is `False`.
2. **Parked cash** — sell units of `cash_parking_ticker`, never more than the broker holds.
3. **Overweight / non-target holdings** — sell positions that exceed their target weight
   (and fully liquidate holdings that carry no target weight), largest excess value first.
4. **Remainder** — sell the rest one share at a time, always from the position with the
   lowest `(value already sold + price) / weight`, to minimise drift.

The `minimum_investment` guard is applied both before the sales and again once they are
computed; either breach raises `ValueError`.

**Result:** `StrategyActionResult` with `records`, `amount_offset`, `needs_execution`, and
`value` (the summed value of all records). Each `StrategyActionResultRecord` carries
`ticker`, `pre_money_quantity`, `post_money_quantity` and `last_trade_price`, plus the
derived `order_quantity` (`post_money_quantity - pre_money_quantity`), `transaction_type`
(`BUY` when positive, `SELL` otherwise) and `value`. Both types expose `asdict()` for
serialization.

### NetAssetValue (`src/portfolio_actions/types.py`)

Computes daily NAV from investment records and gains.

```python
nav = NetAssetValue(net_investment_records=[...], gains=[...])
rows = nav.compute()  # list[NetAssetValueRow]
```

Both `net_investment_records` and `gains` are expected **newest first**. The oldest
investment seeds the opening balance and issues units at a 1:100 rate
(`opening_cash / 100`); one row is then emitted per day up to the newest timestamp, with
gains and investments forward-filled on days that carry no new data. `units_bought` and
`units_sold` are the addition / withdrawal divided by the previous day's NAV.

Each `NetAssetValueRow` carries `timestamp`, `addition`, `withdrawal`,
`net_investment_amount`, `units_bought`, `units_sold`, `balance_units`, `realised` and
`unrealised`, plus the derived `current_value` (`realised + unrealised +
net_investment_amount`) and `nav` (`current_value / balance_units`, or `0` when there are no
units).

### generate_trade_balances (`src/portfolio_actions/main.py`)

FIFO-based per-ticker balance computation from trade history.

```python
balances = generate_trade_balances(trades_asc)  # list[TradeBalance]
```

SELLs consume the oldest open BUYs first, and the realised gain is the per-unit price
difference of each match. Tickers are returned in alphabetical order. A SELL that cannot be
covered by an earlier BUY is retained as an open short and surfaces as a negative
`balance_quantity`.

Each `TradeBalance` carries `ticker`, `balance_quantity`, `average_price`, `realised_gains`,
`quantity_sold`, `average_sell_price`, `average_buy_price` and the ticker's `trades`.

### get_reconciliation (`src/portfolio_actions/main.py`)

Compares book holdings against broker quantities.

```python
reconciliation = get_reconciliation(opening_assets, broker_quantities)  # StrategyReconciliation
```

Each `ReconciliationRecord` carries `ticker`, `book_quantity` and `broker_quantity`, plus
the derived `missing_quantity` (`max(0, book_quantity - broker_quantity)`). The
`StrategyReconciliation` exposes `records` and `is_reconciled`, which is `True` only when
every record is fully matched.

### DeltaValue (`src/portfolio_actions/main.py`)

Small helper pairing a quantity with a last trade price, used to rank deltas while
planning a withdrawal. It carries `quantity` and `ltp`, plus the derived `value`.

## Supporting Types

| Type                         | Fields                                                                                                                                                            |
| ---------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `StrategyActionType`         | `INITIAL_INVESTMENT`, `REBALANCE`, `ADD_FUNDS`, `WITHDRAW_FUNDS`, `LIQUIDATE`, `REPAIR` (StrEnum)                                                                 |
| `TransactionType`            | `BUY = "buy"`, `SELL = "sell"` (StrEnum)                                                                                                                          |
| `StrategyAsset`              | `ticker`, `quantity`, `last_trade_price`; `.value`                                                                                                                |
| `StrategyWeight`             | `ticker`, `weight`                                                                                                                                                |
| `StrategyWeights`            | `weights: list[StrategyWeight]`, `minimum_investment`                                                                                                             |
| `StrategyActionResultRecord` | `ticker`, `pre_money_quantity`, `post_money_quantity`, `last_trade_price`; `.order_quantity`, `.transaction_type`, `.value`                                       |
| `StrategyActionResult`       | `records`, `amount_offset`; `.needs_execution`, `.value`                                                                                                          |
| `ReconciliationRecord`       | `ticker`, `book_quantity`, `broker_quantity`; `.missing_quantity`                                                                                                 |
| `StrategyReconciliation`     | `records`; `.is_reconciled`                                                                                                                                       |
| `TradeRecord`                | `transaction_type`, `timestamp`, `ticker`, `quantity`, `price`                                                                                                    |
| `TradeBalance`               | `ticker`, `balance_quantity`, `average_price`, `realised_gains`, `quantity_sold`, `average_sell_price`, `average_buy_price`, `trades`                             |
| `NetInvestment`              | `timestamp`, `addition`, `withdrawal`                                                                                                                             |
| `Gain`                       | `timestamp`, `realised`, `unrealised`                                                                                                                             |
| `NetAssetValueRow`           | `timestamp`, `addition`, `withdrawal`, `net_investment_amount`, `units_bought`, `units_sold`, `balance_units`, `realised`, `unrealised`; `.current_value`, `.nav` |
| `NetAssetValue`              | `net_investment_records`, `gains`; `.compute()`                                                                                                                   |

All of these are frozen dataclasses. Most expose `asdict()` for serialization — the
exceptions are `StrategyAsset`, `NetAssetValue` and `DeltaValue`.
