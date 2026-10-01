# Portfolio Actions — API Reference

A complete reference for every public class, function and payload in the `portfolio-actions` SDK.

- **Package:** `portfolio-actions` (v0.1.0, Python ≥ 3.11, no runtime dependencies)
- **Source:** [src/main.py](src/main.py) (logic) · [src/types.py](src/types.py) (data types) · [src/\_\_init\_\_.py](src/__init__.py) (public exports)

---

## Contents

1. [Quick Reference](#1-quick-reference)
2. [Conventions](#2-conventions)
3. [Enums](#3-enums)
4. [Constants](#4-constants)
5. [StrategyAction — Trade Order Generation](#5-strategyaction--trade-order-generation)
6. [Action Types in Detail](#6-action-types-in-detail)
7. [generate_trade_balances — FIFO Trade Balances](#7-generate_trade_balances--fifo-trade-balances)
8. [get_reconciliation — Book vs Broker](#8-get_reconciliation--book-vs-broker)
9. [NetAssetValue — Daily NAV](#9-netassetvalue--daily-nav)
10. [Data Types Reference](#10-data-types-reference)
11. [Utilities and Internal Helpers](#11-utilities-and-internal-helpers)
12. [Errors](#12-errors)
13. [Known Behaviours and Caveats](#13-known-behaviours-and-caveats)

---

## 1. Quick Reference

| What you want to do                           | Use                                     | Returns                      |
| --------------------------------------------- | --------------------------------------- | ---------------------------- |
| Generate buy/sell orders for a portfolio      | `StrategyAction(...).get_optimal_portfolio()` | `StrategyActionResult`       |
| Compute holdings, avg price, realised P&L     | `generate_trade_balances(trades)`       | `list[TradeBalance]`         |
| Compare internal book with broker holdings    | `get_reconciliation(assets, broker)`    | `StrategyReconciliation`     |
| Compute a daily NAV series                    | `NetAssetValue(...).compute()`          | `list[NetAssetValueRow]`     |
| Convert a number to `Decimal` safely          | `to_decimal(value)`                     | `Decimal`                    |

Everything is importable from the package root:

```python
from src import (
    StrategyAction, StrategyActionType, StrategyAsset, StrategyWeight, StrategyWeights,
    generate_trade_balances, TradeRecord, TransactionType,
    get_reconciliation,
    NetAssetValue, NetInvestment, Gain,
)
```

---

## 2. Conventions

| Topic              | Rule                                                                                                   |
| ------------------ | ------------------------------------------------------------------------------------------------------ |
| **Money / prices / weights** | Accept `float`, `int` or `Decimal`. Converted to `Decimal` on construction via `Decimal(str(x))`, so `0.1` stays exactly `0.1`. All outputs are `Decimal`. |
| **Quantities**     | Always plain `int` (share counts).                                                                     |
| **Weights**        | Fractions of 1 (e.g. `0.6` = 60%). Weights are not validated to sum to 1.                             |
| **Immutability**   | All data types are `frozen` dataclasses with `slots`. Assigning to a field raises `FrozenInstanceError`. |
| **Serialisation**  | Every data type has `asdict()` returning a **PascalCase**-keyed dict (e.g. `"PreMoneyQuantity"`). Datetimes become a Unix timestamp (`float`) or ISO string, depending on the type. |
| **Order sign**     | Positive `OrderQuantity` = **BUY**, negative = **SELL**. A record's `Value` is negative for sells.     |
| **Slippage**       | Order sizing applies a 0.5% safety margin (see [Constants](#4-constants)).                              |

---

## 3. Enums

### `TransactionType` (`StrEnum`)

| Member | Value    |
| ------ | -------- |
| `BUY`  | `"buy"`  |
| `SELL` | `"sell"` |

### `StrategyActionType` (`StrEnum`)

| Member               | Value                  | Purpose                                         |
| -------------------- | ---------------------- | ----------------------------------------------- |
| `INITIAL_INVESTMENT` | `"INITIAL_INVESTMENT"` | First-time investment into an empty portfolio   |
| `ADD_FUNDS`          | `"ADD_FUNDS"`          | Invest additional money by target weights       |
| `WITHDRAW_FUNDS`     | `"WITHDRAW_FUNDS"`     | Raise cash by selling holdings                  |
| `REBALANCE`          | `"REBALANCE"`          | Move holdings to target weights                 |
| `LIQUIDATE`          | `"LIQUIDATE"`          | Sell everything at the broker                   |
| `REPAIR`             | `"REPAIR"`             | Top up positions below a minimum quantity       |

---

## 4. Constants

Defined in [src/main.py](src/main.py).

| Name                 | Value     | Used for                                               |
| -------------------- | --------- | ------------------------------------------------------ |
| `SLIPPAGE_RATE`      | `0.005`   | 0.5% price buffer                                       |
| `BUY_SLIPPAGE_RATE`  | `1.005`   | Buy qty = `floor(amount / (price × 1.005))` → never overspends |
| `SELL_SLIPPAGE_RATE` | `0.995`   | Sell qty = `ceil(amount / (price × 0.995))` → always raises enough |

---

## 5. StrategyAction — Trade Order Generation

Computes the orders needed to carry out a portfolio action (add funds, withdraw, rebalance, and so on).

### 5.1 Constructor

```python
StrategyAction(
    opening_assets: list[StrategyAsset],
    broker_quantities: dict[str, int],
    prices_dict: dict[str, Decimal | float | int],
    action_type: StrategyActionType,
    amount: Decimal | float | int,
    cash_balance: Decimal | float | int,
    weights_data: StrategyWeights,
    cash_parking_ticker: str,
)
```

| Parameter             | Type                    | Description                                                                                          |
| --------------------- | ----------------------- | ---------------------------------------------------------------------------------------------------- |
| `opening_assets`      | `list[StrategyAsset]`   | Holdings according to **your book** (ticker, quantity, last trade price).                            |
| `broker_quantities`   | `dict[str, int]`        | Holdings according to **the broker**: `ticker → quantity`. Include the cash parking ticker.          |
| `prices_dict`         | `dict[str, number]`     | Latest price per ticker. Must cover every ticker in `broker_quantities` and `cash_parking_ticker`, and should cover every ticker in `weights_data`. |
| `action_type`         | `StrategyActionType`    | Which action to run.                                                                                 |
| `amount`              | `number`                | Money to add or withdraw. Used only by `ADD_FUNDS`, `INITIAL_INVESTMENT` and `WITHDRAW_FUNDS`; pass `0` otherwise. |
| `cash_balance`        | `number`                | Free (uninvested) cash in the account.                                                               |
| `weights_data`        | `StrategyWeights`       | Target weights and the minimum investment amount.                                                    |
| `cash_parking_ticker` | `str`                   | Ticker used to park leftover cash (for example a liquid ETF such as `"LIQUIDBEES"`).                 |

**What happens on construction:**

1. Validates that every ticker in `broker_quantities` and `cash_parking_ticker` has a price in `prices_dict`. Raises `ValueError("Missing price for ticker: X")` if one is missing.
2. **Overrides** `prices_dict[ticker]` with `asset.last_trade_price` for every asset in `opening_assets`.
3. Converts `amount`, `cash_balance` and all prices to `Decimal`.

### 5.2 Properties

| Property                    | Type        | Formula                                                     |
| --------------------------- | ----------- | ----------------------------------------------------------- |
| `value`                     | `Decimal`   | Σ `quantity × last_trade_price` over `opening_assets`       |
| `portfolio_value`           | `Decimal`   | `value + cash_balance`                                      |
| `cash_parking_ticker_price` | `Decimal`   | `prices_dict[cash_parking_ticker]`                          |
| `cash_parking_ticker_qty`   | `int`       | `broker_quantities.get(cash_parking_ticker, 0)`             |
| `cash_parking_ticker_value` | `Decimal`   | `price × qty` of the parking ticker                         |
| `tickers_set`               | `set[str]`  | Broker tickers ∪ weight tickers                             |

### 5.3 Method: `get_optimal_portfolio() -> StrategyActionResult`

Sends the call to the handler for `action_type` (see [Section 6](#6-action-types-in-detail)) and returns a `StrategyActionResult`.

### 5.4 Example Request

```python
from src import StrategyAction, StrategyActionType, StrategyAsset, StrategyWeight, StrategyWeights

action = StrategyAction(
    opening_assets=[],
    broker_quantities={"CASH": 0},
    prices_dict={"RELIANCE": 2500, "TCS": 3500, "CASH": 100},
    action_type=StrategyActionType.INITIAL_INVESTMENT,
    amount=100000,
    cash_balance=0,
    weights_data=StrategyWeights(
        weights=[StrategyWeight("RELIANCE", 0.6), StrategyWeight("TCS", 0.4)],
        minimum_investment=10000,
    ),
    cash_parking_ticker="CASH",
)
result = action.get_optimal_portfolio()
print(result.asdict())
```

### 5.5 Example Response (`result.asdict()`)

```json
{
  "Records": [
    { "Ticker": "RELIANCE", "PreMoneyQuantity": 0, "PostMoneyQuantity": 23, "OrderQuantity": 23, "LastTradePrice": "2500", "Value": "57500" },
    { "Ticker": "TCS",      "PreMoneyQuantity": 0, "PostMoneyQuantity": 11, "OrderQuantity": 11, "LastTradePrice": "3500", "Value": "38500" },
    { "Ticker": "CASH",     "PreMoneyQuantity": 0, "PostMoneyQuantity": 39, "OrderQuantity": 39, "LastTradePrice": "100",  "Value": "3900"  }
  ],
  "Value": "99900",
  "AmountOffset": "100"
}
```

> Decimals are shown as strings here for JSON readability. `asdict()` itself returns `Decimal` objects.

**Response fields**

| Field                          | Meaning                                                                     |
| ------------------------------ | --------------------------------------------------------------------------- |
| `Records[].Ticker`             | Instrument                                                                  |
| `Records[].PreMoneyQuantity`   | Quantity before the order                                                   |
| `Records[].PostMoneyQuantity`  | Quantity after the order                                                    |
| `Records[].OrderQuantity`      | `Post − Pre`. Positive = BUY, negative = SELL                               |
| `Records[].LastTradePrice`     | Price used for the calculation                                              |
| `Records[].Value`              | `OrderQuantity × LastTradePrice` (negative for sells)                        |
| `Value`                        | Net value of all orders (buys − sells)                                      |
| `AmountOffset`                 | Residual cash after the orders. Meaning varies by action (see Section 6)    |

`result.needs_execution` is `True` when there is at least one record.

---

## 6. Action Types in Detail

All examples below use the same starting portfolio unless noted:

```python
prices  = {"RELIANCE": 2500, "TCS": 3500, "CASH": 100}
assets  = [StrategyAsset("RELIANCE", 10, 2500), StrategyAsset("TCS", 5, 3500)]   # value = 42,500
broker  = {"RELIANCE": 10, "TCS": 5, "CASH": 0}
weights = StrategyWeights([StrategyWeight("RELIANCE", 0.6), StrategyWeight("TCS", 0.4)], 10000)
```

### 6.1 `INITIAL_INVESTMENT`

- **Requires:** `opening_assets` empty and `amount ≥ minimum_investment`.
- **Logic:** identical to `ADD_FUNDS`.
- **Errors:** `current_assets is not empty. Try ADD_FUNDS instead`, `amount must be at least the minimum investment of X, got Y`.
- **Example:** see [5.4](#54-example-request) / [5.5](#55-example-response-resultasdict).

### 6.2 `ADD_FUNDS`

- **Requires:** `amount > 0`.
- **Logic:**
  1. For each weight: `buy_qty = floor(amount × weight / (price × 1.005))`.
  2. Leftover cash is parked: `floor(leftover / (parking_price × 1.005))` units of `cash_parking_ticker`.
  3. `AmountOffset` = cash still left after parking.
- **Note:** the calculation is on `amount` only. Existing holdings and `cash_balance` are ignored, and every record has `PreMoneyQuantity = 0`, so `PostMoneyQuantity` is the **quantity to buy**, not the final holding.

**Example (`amount = 50000`):**

| Ticker   | Pre | Post | Order | Value  |
| -------- | --- | ---- | ----- | ------ |
| RELIANCE | 0   | 11   | +11   | 27,500 |
| TCS      | 0   | 5    | +5    | 17,500 |
| CASH     | 0   | 49   | +49   | 4,900  |

`Value = 49,900`, `AmountOffset = 100`

### 6.3 `WITHDRAW_FUNDS`

- **Requires:** `amount > 0` and `portfolio_value − amount ≥ minimum_investment`.
- **Logic (stops as soon as enough cash is raised):**
  1. **Free cash.** If `cash_balance ≥ amount`, no orders are needed. Returns `AmountOffset = cash_balance`.
  2. **Parked cash.** Sells units of `cash_parking_ticker` (capped at the broker quantity).
  3. **Off-target / overweight holdings.** Holdings that are not in the weights are sold first, ordered by value.
  4. **Pro-rata.** Sells the remaining amount across weights: `sell_qty = ceil(remaining × weight / (price × 0.995))`, capped at the quantity held.
  5. **Final check.** If the invested value left after the sales is below `minimum_investment`, it raises an error.
- **`AmountOffset`:** the cash generated from sales (the early-return case returns `cash_balance` instead).
- **Errors:** `amount must be positive`, `Need to maintain minimum amount of X`.

**Example (`amount = 10000`, `cash_balance = 2000`):**

| Ticker   | Pre | Post | Order | Value  |
| -------- | --- | ---- | ----- | ------ |
| RELIANCE | 2   | 0    | −2    | −5,000 |
| TCS      | 1   | 0    | −1    | −3,500 |

`Value = −8,500`, `AmountOffset = 8,500`. With the 2,000 of free cash, the total raised is 10,500, which covers the 10,000 withdrawal.

> Here `Pre` is the **quantity being sold** and `Post` is `0`. Like `ADD_FUNDS`, the records describe the order, not the final holding.

### 6.4 `REBALANCE`

- **Requires:** nothing extra (`amount` is ignored).
- **Logic:**
  1. Total to allocate = `portfolio_value` + parked-cash value (unless the parking ticker is already in `opening_assets`).
  2. Sells every ticker in `opening_assets` that is **not** in the weights, using its broker quantity. The parking ticker is excluded from this step.
  3. For each weight (except the parking ticker): `target = floor(total × weight / (price × 1.005))`, compared with the broker quantity. The difference is the order.
  4. Leftover cash goes to the parking ticker. If the leftover is negative, parking units are sold.
- **Records:** here `Pre`/`Post` **are** the real before and after broker quantities.

**Example: switch to 50% RELIANCE / 50% INFY (INFY @ 1500), `cash_balance = 1000`:**

| Ticker   | Pre | Post | Order | Value   |
| -------- | --- | ---- | ----- | ------- |
| TCS      | 5   | 0    | −5    | −17,500 |
| RELIANCE | 10  | 8    | −2    | −5,000  |
| INFY     | 0   | 14   | +14   | 21,000  |
| CASH     | 0   | 24   | +24   | 2,400   |

`Value = 900`, `AmountOffset = 100`

### 6.5 `LIQUIDATE`

- **Logic:** sells the full quantity of every ticker in `broker_quantities`, including the parking ticker.
- **`AmountOffset`:** `cash_balance` + sale proceeds.

**Example (`cash_balance = 500`):**

| Ticker   | Pre | Post | Order | Value   |
| -------- | --- | ---- | ----- | ------- |
| RELIANCE | 10  | 0    | −10   | −25,000 |
| TCS      | 5   | 0    | −5    | −17,500 |

`Value = −42,500`, `AmountOffset = 43,000`

### 6.6 `REPAIR`

- **Intent:** buy up to a minimum quantity for any weighted position that is underweight, then park the rest.
- **Logic:** for each weight, `min_qty = floor(price × weight / (price × 1.005))`. Positions below `min_qty` are topped up, and the remainder of `portfolio_value` is parked.
- ⚠️ This action currently behaves incorrectly. See [Caveats](#13-known-behaviours-and-caveats).

---

## 7. `generate_trade_balances` — FIFO Trade Balances

```python
generate_trade_balances(trades_asc: list[TradeRecord]) -> list[TradeBalance]
```

Matches sells against earlier buys **first-in, first-out**, for each ticker.

| Parameter    | Description                                           |
| ------------ | ----------------------------------------------------- |
| `trades_asc` | Trades in **ascending chronological order**. Any mix of tickers is allowed. |

**Returns** one `TradeBalance` per ticker, **sorted alphabetically by ticker**.

**Rules**

- Each SELL consumes the oldest open BUY lots first. Partially consumed lots stay in the queue with their reduced quantity.
- `realised_gains` = Σ `(sell_price − buy_price) × matched_qty`.
- `average_buy_price` / `average_sell_price` are averages **over matched quantity only**.
- `balance_quantity` / `average_price` describe the remaining open BUY lots.
- If no BUY lots are open and some SELL quantity was never matched, it is reported as a **short**: negative `balance_quantity`, with `average_price` set to the average short price.

**Request**

```python
trades = [
    TradeRecord(TransactionType.BUY,  datetime(2024, 1, 1), "RELIANCE", 10, 2500),
    TradeRecord(TransactionType.BUY,  datetime(2024, 1, 2), "RELIANCE", 5,  2600),
    TradeRecord(TransactionType.SELL, datetime(2024, 1, 3), "RELIANCE", 7,  2700),
    TradeRecord(TransactionType.SELL, datetime(2024, 1, 3), "TCS",      3,  3500),
]
balances = generate_trade_balances(trades)
```

**Response (`[b.asdict() for b in balances]`, `Trades` omitted)**

```json
[
  { "Ticker": "RELIANCE", "BalanceQuantity": 8, "AveragePrice": "2562.5", "RealisedGains": "1400",
    "QuantitySold": 7, "AverageSellPrice": "2700", "AverageBuyPrice": "2500" },
  { "Ticker": "TCS", "BalanceQuantity": -3, "AveragePrice": "3500", "RealisedGains": "0",
    "QuantitySold": 0, "AverageSellPrice": "0", "AverageBuyPrice": "0" }
]
```

How the RELIANCE figures come out: 7 units are sold from the 10 @ 2500 lot, giving a gain of 7 × 200 = 1400. What remains is 3 @ 2500 and 5 @ 2600, which is 8 units with an average of 2562.5.

---

## 8. `get_reconciliation` — Book vs Broker

```python
get_reconciliation(
    opening_assets: list[StrategyAsset],
    broker_quantities: dict[str, int],
) -> StrategyReconciliation
```

Compares each book holding with the broker. A ticker missing at the broker counts as broker quantity `0`. Tickers that exist only at the broker are **not** reported.

**Request**

```python
r = get_reconciliation(
    [StrategyAsset("RELIANCE", 10, 2500), StrategyAsset("TCS", 5, 3500)],
    {"RELIANCE": 8},
)
```

**Response**

```python
r.is_reconciled   # False
r.asdict()
# [
#   {"Ticker": "RELIANCE", "BookQuantity": 10, "BrokerQuantity": 8, "MissingQuantity": 2},
#   {"Ticker": "TCS",      "BookQuantity": 5,  "BrokerQuantity": 0, "MissingQuantity": 5},
# ]
```

`MissingQuantity = max(0, book − broker)`. Extra quantity at the broker is never reported as missing.

---

## 9. `NetAssetValue` — Daily NAV

```python
NetAssetValue(
    net_investment_records: list[NetInvestment],
    gains: list[Gain],
).compute() -> list[NetAssetValueRow]
```

Builds a **day-by-day** NAV series using a unit-based (mutual-fund style) method.

| Parameter                | Description                                                         |
| ------------------------ | ------------------------------------------------------------------- |
| `net_investment_records` | Cash additions and withdrawals. **Newest first** (index `0` = latest, `-1` = oldest). |
| `gains`                  | Realised and unrealised gain snapshots. **Newest first**.           |

**Method**

1. **Opening row** (oldest date): `net_investment = addition − withdrawal`, `balance_units = net_investment / 100`. This sets the starting NAV to **100**.
2. **Each following day** (start + 1 day, up to the latest date):
   - Gains: if a gain record falls on that exact date, it is used. Otherwise the previous day's gains carry forward.
   - Cash flow: if an investment record falls on that exact date, `units_bought = addition / prev_nav` and `units_sold = withdrawal / prev_nav`.
   - `balance_units = prev_units + units_bought − units_sold`.
3. Derived values for each row:
   - `current_value = realised + unrealised + net_investment_amount`
   - `nav = current_value / balance_units` (0 when there are no units)

Returns `[]` if `net_investment_records` is empty.

**Request**

```python
nav = NetAssetValue(
    net_investment_records=[
        NetInvestment(datetime(2024, 1, 3), addition=50000,  withdrawal=0),
        NetInvestment(datetime(2024, 1, 1), addition=100000, withdrawal=0),
    ],
    gains=[
        Gain(datetime(2024, 1, 3), realised=2000, unrealised=3000),
    ],
)
rows = nav.compute()
```

**Response row (`row.asdict()`)**

```json
{
  "Timestamp": 1704220200.0,
  "Addition": "50000", "Withdrawal": "0",
  "NetInvestmentAmount": "150000",
  "UnitsBought": "500", "UnitsSold": "0", "BalanceUnits": "1500",
  "Realised": "2000", "Unrealised": "3000",
  "CurrentValue": "155000",
  "NAV": "103.33"
}
```

> ⚠️ Matching works only for timestamps that fall exactly on whole-day steps from the start date, and only some records in the lists are picked up. Read [Caveats](#13-known-behaviours-and-caveats) before relying on this for more than two investment records.

---

## 10. Data Types Reference

All types live in [src/types.py](src/types.py). Each one is a frozen dataclass.

### `StrategyAsset` — a holding in your book

| Field              | Type      |
| ------------------ | --------- |
| `ticker`           | `str`     |
| `quantity`         | `int`     |
| `last_trade_price` | `Decimal` |

Properties: `value = quantity × last_trade_price`. No `asdict()`.

### `StrategyWeight` — target weight for one ticker

| Field    | Type      | `asdict()` key |
| -------- | --------- | -------------- |
| `ticker` | `str`     | `Ticker`       |
| `weight` | `Decimal` | `Weight`       |

### `StrategyWeights` — the full target allocation

| Field                | Type                   |
| -------------------- | ---------------------- |
| `weights`            | `list[StrategyWeight]` |
| `minimum_investment` | `Decimal`              |

`asdict()` → `{"Weights": [{"Ticker": ..., "Weight": ...}, ...]}` (`minimum_investment` is not included).

### `StrategyActionResultRecord` — one order

| Field / Property      | Type              | `asdict()` key       | Notes                          |
| --------------------- | ----------------- | -------------------- | ------------------------------ |
| `ticker`              | `str`             | `Ticker`             |                                |
| `pre_money_quantity`  | `int`             | `PreMoneyQuantity`   | default `0`                    |
| `post_money_quantity` | `int`             | `PostMoneyQuantity`  | default `0`                    |
| `last_trade_price`    | `Decimal`         | `LastTradePrice`     | default `0`                    |
| `order_quantity`      | `int` (property)  | `OrderQuantity`      | `post − pre`                   |
| `value`               | `Decimal` (property) | `Value`           | `order_quantity × price`       |
| `transaction_type`    | `TransactionType` (property) | —         | `BUY` if order > 0, else `SELL` |

### `StrategyActionResult` — output of `get_optimal_portfolio()`

| Field / Property  | Type                               | `asdict()` key |
| ----------------- | ---------------------------------- | -------------- |
| `records`         | `list[StrategyActionResultRecord]` | `Records`      |
| `amount_offset`   | `Decimal`                          | `AmountOffset` |
| `value`           | `Decimal` (property)               | `Value`        |
| `needs_execution` | `bool` (property)                  | —              |

### `ReconciliationRecord`

| Field / Property   | Type  | `asdict()` key    |
| ------------------ | ----- | ----------------- |
| `ticker`           | `str` | `Ticker`          |
| `book_quantity`    | `int` | `BookQuantity`    |
| `broker_quantity`  | `int` | `BrokerQuantity`  |
| `missing_quantity` | `int` (property) | `MissingQuantity` |

### `StrategyReconciliation`

| Field / Property | Type                          |
| ---------------- | ----------------------------- |
| `records`        | `list[ReconciliationRecord]`  |
| `is_reconciled`  | `bool`: true when every `missing_quantity` is 0 |

`asdict()` → `list` of record dicts.

### `TradeRecord` — one executed trade

| Field              | Type                | `asdict()` key                   |
| ------------------ | ------------------- | -------------------------------- |
| `transaction_type` | `TransactionType`   | `TransactionType` (`"buy"`/`"sell"`) |
| `timestamp`        | `datetime`          | `Date` (ISO-8601 string)         |
| `ticker`           | `str`               | `Ticker`                         |
| `quantity`         | `int`               | `Quantity`                       |
| `price`            | `Decimal`           | `Price`                          |

### `TradeBalance` — output of `generate_trade_balances`

| Field                | Type                | `asdict()` key      |
| -------------------- | ------------------- | ------------------- |
| `ticker`             | `str`               | `Ticker`            |
| `balance_quantity`   | `int`               | `BalanceQuantity`   |
| `average_price`      | `Decimal`           | `AveragePrice`      |
| `realised_gains`     | `Decimal`           | `RealisedGains`     |
| `quantity_sold`      | `int`               | `QuantitySold`      |
| `average_sell_price` | `Decimal`           | `AverageSellPrice`  |
| `average_buy_price`  | `Decimal`           | `AverageBuyPrice`   |
| `trades`             | `list[TradeRecord]` | `Trades` (list of dicts) |

### `NetInvestment` — a cash flow

| Field        | Type       | `asdict()` key            |
| ------------ | ---------- | ------------------------- |
| `timestamp`  | `datetime` | `Timestamp` (Unix float)  |
| `addition`   | `Decimal`  | `Addition`                |
| `withdrawal` | `Decimal`  | `Withdrawal`              |

### `Gain` — a gains snapshot

| Field        | Type       | `asdict()` key            |
| ------------ | ---------- | ------------------------- |
| `timestamp`  | `datetime` | `Timestamp` (Unix float)  |
| `realised`   | `Decimal`  | `Realised`                |
| `unrealised` | `Decimal`  | `Unrealised`              |

### `NetAssetValueRow` — one day of NAV

| Field / Property        | Type                 | `asdict()` key         |
| ----------------------- | -------------------- | ---------------------- |
| `timestamp`             | `datetime`           | `Timestamp`            |
| `addition`              | `Decimal`            | `Addition`             |
| `withdrawal`            | `Decimal`            | `Withdrawal`           |
| `net_investment_amount` | `Decimal`            | `NetInvestmentAmount`  |
| `units_bought`          | `Decimal`            | `UnitsBought`          |
| `units_sold`            | `Decimal`            | `UnitsSold`            |
| `balance_units`         | `Decimal`            | `BalanceUnits`         |
| `realised`              | `Decimal`            | `Realised`             |
| `unrealised`            | `Decimal`            | `Unrealised`           |
| `current_value`         | `Decimal` (property) | `CurrentValue`         |
| `nav`                   | `Decimal` (property) | `NAV`                  |

### `DeltaValue` (exported, used internally by `WITHDRAW_FUNDS`)

| Field / Property | Type                          |
| ---------------- | ----------------------------- |
| `quantity`       | `int`                         |
| `ltp`            | `Decimal`                     |
| `value`          | `Decimal`: `quantity × ltp`   |

---

## 11. Utilities and Internal Helpers

| Function                                   | Location   | Description                                                                    |
| ------------------------------------------ | ---------- | ------------------------------------------------------------------------------ |
| `to_decimal(value)`                        | `types.py` | Returns a `Decimal` unchanged. Otherwise returns `Decimal(str(value))`. Public. |
| `_weighted_average(qty, price, ex_qty, ex_avg)` | `main.py`  | `(ex_qty × ex_avg + qty × price) / (qty + ex_qty)`. Returns 0 when the total is 0. |
| `StrategyAction._safe_buy_qty(amount, ltp)`  | `main.py`  | `floor(amount / (ltp × 1.005))`                                                 |
| `StrategyAction._safe_sell_qty(amount, ltp)` | `main.py`  | `ceil(amount / (ltp × 0.995))`                                                  |
| `StrategyAction._create_strategy_action_record(ticker, target, present)` | `main.py` | Builds a record with `pre = present` and `post = target`. Returns `None` when they are equal. |
| `StrategyAction._get_parking_order(amount)`  | `main.py`  | Buys parking units for positive `amount`, sells them for negative `amount`.     |
| `StrategyAction._generate_*_orders()`        | `main.py`  | One handler per action type (Section 6).                                       |

---

## 12. Errors

| Raised by                     | Exception      | Message                                                    |
| ----------------------------- | -------------- | ---------------------------------------------------------- |
| `StrategyAction(...)`         | `ValueError`   | `Missing price for ticker: <T>`                            |
| `ADD_FUNDS` / `INITIAL_INVESTMENT` / `WITHDRAW_FUNDS` | `ValueError` | `amount must be positive, got <X>`        |
| `INITIAL_INVESTMENT`          | `ValueError`   | `current_assets is not empty. Try ADD_FUNDS instead`       |
| `INITIAL_INVESTMENT`          | `ValueError`   | `amount must be at least the minimum investment of <X>, got <Y>` |
| `WITHDRAW_FUNDS`              | `ValueError`   | `Need to maintain minimum amount of <X>`                   |
| `get_optimal_portfolio()`     | `ValueError`   | `Unhandled action type: <T>`                               |
| Any handler                   | `KeyError`     | A weight ticker has no entry in `prices_dict` (not checked up front) |
| Any data type                 | `FrozenInstanceError` | Attempt to modify a field                           |

---

## 13. Known Behaviours and Caveats

These were found by running the code (all 99 tests pass), and they matter for anyone integrating the SDK.

| # | Area | Behaviour | Impact |
| - | ---- | --------- | ------ |
| 1 | **`REPAIR`** | `allocated_amount = price × weight`, so `min_qty = floor(weight / 1.005)` is always **0**. No stocks are ever bought. Also, the starting cash is `portfolio_value` rather than `cash_balance`, so the **whole portfolio value is ordered into the parking ticker**. Example: 42,500 of holdings with 0 cash gives a BUY of 422 CASH units (42,200). | **High.** It generates an unfunded buy order. Do not use until fixed. |
| 2 | **`NetAssetValue.compute()`** | Lists are read newest-first, but the indexes walk forward in time from index `1` (investments) and `0` (gains). In practice only **one** investment after the opening one and only the **newest** gain are applied. Other records are skipped without warning, and the oldest gain is ignored in the opening row. With 3 investments (1 Jan +100k, 3 Jan +50k, 5 Jan −30k), the 5 Jan withdrawal never shows up. | **High** for NAV accuracy beyond two cash flows. |
| 3 | `NetAssetValue.compute()` | Dates are matched by exact `start + N days`. Timestamps with a time component that differs from the start (e.g. 10:00 vs 00:00) never match. | Normalise timestamps to midnight. |
| 4 | `ADD_FUNDS` / `WITHDRAW_FUNDS` records | `Pre`/`Post` describe the order (`0 → buy qty` or `sell qty → 0`), not the real holdings. `REBALANCE` and `LIQUIDATE` use real holdings. | Use `OrderQuantity`/`transaction_type` for execution. Don't treat `PostMoneyQuantity` as the final holding. |
| 5 | `AmountOffset` meaning | It differs by action. ADD/REBALANCE/REPAIR: leftover cash. LIQUIDATE: cash + proceeds. WITHDRAW: sale proceeds, or the full `cash_balance` when no sale is needed. | Read it per action type. |
| 6 | `ADD_FUNDS` | Ignores `cash_balance` and current holdings, so it does not rebalance toward targets. | By design. Use `REBALANCE` afterwards if needed. |
| 6a | Small amounts | Each stock's share is rounded down to whole shares and leftovers are parked, never used for more stock. A stock whose share is less than one share's price gets 0 (e.g. 30% of ₹5,000 = ₹1,500 < one TCS share). `ADD_FUNDS` does not check `minimum_investment`. | Invest enough for at least one share of every stock. |
| 7 | Price override | Prices in `opening_assets` overwrite `prices_dict` for the same ticker. | Keep `last_trade_price` fresh, or live prices are ignored. |
| 8 | Price validation | Only broker and parking tickers are checked up front. A weight ticker with no price fails later with a `KeyError`. | Always supply a price for every weight ticker. |
| 9 | `REBALANCE` | Off-target tickers are found from `opening_assets`, so a ticker held only at the broker is not sold. If a ticker is in `opening_assets` but missing from `broker_quantities`, it raises a `KeyError`. | Reconcile first with `get_reconciliation`. |
| 10 | `get_reconciliation` | Reports only book tickers, and only shortfalls (`book > broker`). | Extra holdings at the broker are not reported. |
| 11 | Weights | Not validated to sum to 1, and duplicates are not detected. | Validate before calling. |
