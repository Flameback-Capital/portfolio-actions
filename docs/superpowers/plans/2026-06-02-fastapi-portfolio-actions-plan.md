# FastAPI Portfolio Actions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add FastAPI endpoints `POST /optimal-portfolio` and `POST /compute-nav` with Pydantic models for request/response validation.

**Architecture:** Convert types from dataclasses to Pydantic BaseModel. Create API models in `src/api/models.py`. Route handlers in `src/api/routes.py` integrate `DataServerClient` for price fetching.

**Tech Stack:** FastAPI, Pydantic, fb-data (DataServerClient)

---

## File Structure

```
src/
├── __init__.py           # sets __name__ = "portfolio_actions"
├── api/
│   ├── __init__.py       # empty
│   ├── models.py          # Pydantic request/response models
│   ├── routes.py          # FastAPI route handlers
│   └── dependencies.py    # DataServerClient factory
├── portfolio/
├── stats/
└── types/
    ├── __init__.py
    ├── main.py            # converted from dataclasses to Pydantic
    └── utils.py
```

---

## Task 1: Create API Directory Structure

**Files:**
- Create: `src/api/__init__.py`
- Create: `src/api/dependencies.py`
- Create: `src/api/models.py`
- Create: `src/api/routes.py`

- [ ] **Step 1: Create api directory and `__init__.py`**

Run: `mkdir -p src/api && touch src/api/__init__.py`

- [ ] **Step 2: Create `src/api/dependencies.py`**

```python
import os
from functools import lru_cache

from fb_data import DataServerClient


@lru_cache
def get_data_client() -> DataServerClient:
    return DataServerClient(
        base_url="https://kite.data.flameback.co.in/",
        token=os.environ["FB_DATA_TOKEN"],
    )
```

---

## Task 2: Create API Request/Response Models

**Files:**
- Modify: `src/api/models.py`

- [ ] **Step 1: Write failing test for OptimalPortfolioRequest model**

```python
# tests/test_api_models.py
import pytest
from src.api.models import (
    OptimalPortfolioRequest,
    StrategyAssetInput,
    StrategyWeightInput,
)


def test_strategy_asset_input_fields():
    asset = StrategyAssetInput(ticker="INFY", quantity=100)
    assert asset.ticker == "INFY"
    assert asset.quantity == 100


def test_strategy_weight_input_fields():
    weight = StrategyWeightInput(ticker="INFY", weight=0.5)
    assert weight.ticker == "INFY"
    assert weight.weight == 0.5


def test_optimal_portfolio_request_fields():
    request = OptimalPortfolioRequest(
        opening_assets=[StrategyAssetInput(ticker="INFY", quantity=100)],
        broker_quantities={"INFY": 100.0},
        action_type="ADD_FUNDS",
        amount=10000.0,
        cash_balance=5000.0,
        weights=[StrategyWeightInput(ticker="INFY", weight=1.0)],
        minimum_investment=1000.0,
        cash_parking_ticker="CASH",
        cash_parking_last_trade_price=100.0,
    )
    assert len(request.opening_assets) == 1
    assert request.action_type == "ADD_FUNDS"
    assert request.amount == 10000.0
```

Run: `pytest tests/test_api_models.py::test_strategy_asset_input_fields -v`
Expected: FAIL — module not found

- [ ] **Step 2: Create `src/api/models.py` with request models**

```python
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from src.types import ActionType


class StrategyAssetInput(BaseModel):
    ticker: str
    quantity: int


class StrategyWeightInput(BaseModel):
    ticker: str
    weight: float


class OptimalPortfolioRequest(BaseModel):
    opening_assets: list[StrategyAssetInput]
    broker_quantities: dict[str, float]
    action_type: ActionType
    amount: float
    cash_balance: float
    weights: list[StrategyWeightInput]
    minimum_investment: float
    cash_parking_ticker: str
    cash_parking_last_trade_price: float
    slippage_buffer: float = 0.001

    model_config = ConfigDict(populate_by_name=True)


class ComputeNavRequest(BaseModel):
    net_investment_records: list["NetInvestmentInput"]
    gains: list["GainInput"]

    model_config = ConfigDict(populate_by_name=True)


class NetInvestmentInput(BaseModel):
    timestamp: int = Field(alias="Timestamp")
    addition: float = Field(alias="Addition")
    withdrawl: float = Field(alias="Withdrawl")


class GainInput(BaseModel):
    timestamp: int = Field(alias="Timestamp")
    realised: float = Field(alias="Realised")
    unrealised: float = Field(alias="Unrealised")


# Update forward references
ComputeNavRequest.model_rebuild()
```

Run: `pytest tests/test_api_models.py::test_strategy_asset_input_fields -v`
Expected: PASS

- [ ] **Step 3: Write failing test for response models**

```python
# tests/test_api_models.py (add)
from src.api.models import (
    OptimalPortfolioResponse,
    StrategyActionResultRecordOutput,
    ComputeNavResponse,
    NetAssetValueRowOutput,
)


def test_strategy_action_result_record_output():
    record = StrategyActionResultRecordOutput(
        ticker="INFY",
        pre_money_quantity=100,
        post_money_quantity=150,
        order_quantity=50,
        last_trade_price=150.0,
        allocated_amount=7500.0,
    )
    assert record.value == 7500.0


def test_optimal_portfolio_response():
    record = StrategyActionResultRecordOutput(
        ticker="INFY",
        pre_money_quantity=100,
        post_money_quantity=150,
        order_quantity=50,
        last_trade_price=150.0,
        allocated_amount=7500.0,
    )
    response = OptimalPortfolioResponse(
        records=[record],
        amount_offset=1000.0,
        b_needs_execution=True,
    )
    assert len(response.records) == 1
    assert response.b_needs_execution is True
```

Run: `pytest tests/test_api_models.py::test_strategy_action_result_record_output -v`
Expected: FAIL — class not defined

- [ ] **Step 4: Add response models to `src/api/models.py`**

```python
# Add to src/api/models.py

class StrategyActionResultRecordOutput(BaseModel):
    ticker: str
    pre_money_quantity: float
    post_money_quantity: float
    order_quantity: float
    last_trade_price: float
    allocated_amount: float

    @property
    def value(self) -> float:
        return self.last_trade_price * self.order_quantity


class OptimalPortfolioResponse(BaseModel):
    records: list[StrategyActionResultRecordOutput]
    amount_offset: float
    b_needs_execution: bool

    model_config = ConfigDict(populate_by_name=True)


class NetAssetValueRowOutput(BaseModel):
    timestamp: int = 0
    addition: float = 0.0
    withdrawal: float = 0.0
    net_investment_amount: float = 0.0
    units_bought: float = 0.0
    units_sold: float = 0.0
    balance_units: float = 0.0
    realised: float = 0.0
    unrealised: float = 0.0
    current_value: float = 0.0
    nav: float = 0.0

    model_config = ConfigDict(populate_by_name=True)


class ComputeNavResponse(BaseModel):
    rows: list[NetAssetValueRowOutput]
```

Run: `pytest tests/test_api_models.py::test_strategy_action_result_record_output -v`
Expected: PASS

- [ ] **Step 5: Write failing test for NetAssetValueRowOutput computed property**

```python
# tests/test_api_models.py (add)
def test_net_asset_value_row_value():
    row = NetAssetValueRowOutput(
        timestamp=1000,
        addition=1000.0,
        withdrawal=0.0,
        net_investment_amount=1000.0,
        units_bought=10.0,
        units_sold=0.0,
        balance_units=10.0,
        realised=0.0,
        unrealised=0.0,
        current_value=1100.0,
        nav=110.0,
    )
    # Check it can be constructed with all fields
    assert row.nav == 110.0
```

Run: `pytest tests/test_api_models.py::test_net_asset_value_row_value -v`
Expected: PASS

---

## Task 3: Create Route Handlers

**Files:**
- Modify: `src/api/routes.py`

- [ ] **Step 1: Write failing test for optimal portfolio route**

```python
# tests/test_api_routes.py
import pytest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from src.api.routes import router
from fastapi import FastAPI


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


@patch("src.api.routes.get_data_client")
def test_optimal_portfolio_success(mock_get_client):
    mock_client = MagicMock()
    mock_client.ltp_exchange.return_value = {"INFY": 150.0, "CASH": 100.0}
    mock_get_client.return_value = mock_client

    response = client.post("/optimal-portfolio", json={
        "opening_assets": [{"ticker": "INFY", "quantity": 100}],
        "broker_quantities": {"INFY": 100.0},
        "action_type": "ADD_FUNDS",
        "amount": 10000.0,
        "cash_balance": 5000.0,
        "weights": [{"ticker": "INFY", "weight": 1.0}],
        "minimum_investment": 1000.0,
        "cash_parking_ticker": "CASH",
        "cash_parking_last_trade_price": 100.0,
    })
    assert response.status_code == 200
    data = response.json()
    assert "records" in data
```

Run: `pytest tests/test_api_routes.py::test_optimal_portfolio_success -v`
Expected: FAIL — router not found

- [ ] **Step 2: Create `src/api/routes.py` with skeleton**

```python
# src/api/routes.py
from fastapi import APIRouter, HTTPException, Depends
from typing import Annotated

from src.api.models import (
    OptimalPortfolioRequest,
    OptimalPortfolioResponse,
    ComputeNavRequest,
    ComputeNavResponse,
    NetAssetValueRowOutput,
)
from src.api.dependencies import get_data_client
from src.types import (
    StrategyAsset,
    StrategyWeight,
    StrategyWeights,
    ActionType as UserStrategyActionType,
    NetInvestment,
    Gain,
)
from src.portfolio import StrategyAction, NetAssetValue
from decimal import Decimal

router = APIRouter()


@router.post("/optimal-portfolio", response_model=OptimalPortfolioResponse)
async def optimal_portfolio(request: OptimalPortfolioRequest):
    pass  # TODO


@router.post("/compute-nav", response_model=ComputeNavResponse)
async def compute_nav(request: ComputeNavRequest):
    pass  # TODO
```

Run: `pytest tests/test_api_routes.py::test_optimal_portfolio_success -v`
Expected: FAIL — route not implemented

- [ ] **Step 3: Implement `/optimal-portfolio` route**

```python
# Replace pass in router with:

@router.post("/optimal-portfolio", response_model=OptimalPortfolioResponse)
async def optimal_portfolio(request: OptimalPortfolioRequest):
    # Collect all tickers
    tickers = set(a.ticker for a in request.opening_assets)
    tickers.update(w.ticker for w in request.weights)
    tickers.add(request.cash_parking_ticker)

    # Fetch prices
    data_client = get_data_client()
    try:
        prices = data_client.ltp_exchange("NSE", list(tickers))
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Price data temporarily unavailable"
        )

    # Hydrate opening assets
    opening_assets = [
        StrategyAsset(
            Ticker=a.ticker,
            Quantity=a.quantity,
            LastTradePrice=float(prices[a.ticker]),
        )
        for a in request.opening_assets
    ]

    # Hydrate weights
    strategy_weights = [
        StrategyWeight(
            Ticker=w.ticker,
            Weight=w.weight,
            LastTradePrice=float(prices[w.ticker]),
        )
        for w in request.weights
    ]
    weights_data = StrategyWeights(
        Weights=strategy_weights,
        MinimumInvestment=request.minimum_investment,
    )

    # Instantiate and call strategy action
    action = StrategyAction(
        OpeningAssets=opening_assets,
        BrokerQuantities=request.broker_quantities,
        Type=UserStrategyActionType(request.action_type.value),
        Amount=request.amount,
        CashBalance=request.cash_balance,
        WeightsData=weights_data,
        CashParkingTicker=request.cash_parking_ticker,
        CashParkingLastTradePrice=request.cash_parking_last_trade_price,
        slippage_buffer=request.slippage_buffer,
    )
    result = action.GetOptimalPortfolio()

    # Convert result to response
    records = [
        {
            "ticker": r.Ticker,
            "pre_money_quantity": r.PreMoneyQuantity,
            "post_money_quantity": r.PostMoneyQuantity,
            "order_quantity": r.OrderQuantity,
            "last_trade_price": r.LastTradePrice,
            "allocated_amount": r.AllocatedAmount,
            "value": r.Value,
        }
        for r in result.Records
    ]

    return OptimalPortfolioResponse(
        records=records,
        amount_offset=result.AmountOffset,
        b_needs_execution=result.bNeedsExecution,
    )
```

Run: `pytest tests/test_api_routes.py::test_optimal_portfolio_success -v`
Expected: PASS

- [ ] **Step 4: Implement `/compute-nav` route**

```python
# Add after /optimal-portfolio:

@router.post("/compute-nav", response_model=ComputeNavResponse)
async def compute_nav(request: ComputeNavRequest):
    # Convert request to internal models
    net_investment_records = [
        NetInvestment(
            Timestamp=r.timestamp,
            Addition=r.addition,
            Withdrawl=r.withdrawl,
        )
        for r in request.net_investment_records
    ]

    gains = [
        Gain(
            Timestamp=g.timestamp,
            Realised=g.realised,
            Unrealised=g.unrealised,
        )
        for g in request.gains
    ]

    # Compute NAV
    nav = NetAssetValue(
        NetInvestmentRecords=net_investment_records,
        Gains=gains,
    )
    rows = nav.Compute()

    # Convert to output models
    output_rows = [
        NetAssetValueRowOutput(
            timestamp=r.Timestamp,
            addition=r.Addition,
            withdrawal=r.Withdrawal,
            net_investment_amount=r.NetInvestmentAmount,
            units_bought=r.UnitsBought,
            units_sold=r.UnitsSold,
            balance_units=r.BalanceUnits,
            realised=r.Realised,
            unrealised=r.Unrealised,
            current_value=r.CurrentValue,
            nav=r.NAV,
        )
        for r in rows
    ]

    return ComputeNavResponse(rows=output_rows)
```

Run: `pytest tests/test_api_routes.py -v`
Expected: PASS

- [ ] **Step 5: Write failing test for price fetch error**

```python
# tests/test_api_routes.py (add)

@patch("src.api.routes.get_data_client")
def test_optimal_portfolio_price_fetch_error(mock_get_client):
    mock_client = MagicMock()
    mock_client.ltp_exchange.side_effect = Exception("Network error")
    mock_get_client.return_value = mock_client

    response = client.post("/optimal-portfolio", json={
        "opening_assets": [{"ticker": "INFY", "quantity": 100}],
        "broker_quantities": {"INFY": 100.0},
        "action_type": "ADD_FUNDS",
        "amount": 10000.0,
        "cash_balance": 5000.0,
        "weights": [{"ticker": "INFY", "weight": 1.0}],
        "minimum_investment": 1000.0,
        "cash_parking_ticker": "CASH",
        "cash_parking_last_trade_price": 100.0,
    })
    assert response.status_code == 503
    assert "Price data temporarily unavailable" in response.json()["detail"]
```

Run: `pytest tests/test_api_routes.py::test_optimal_portfolio_price_fetch_error -v`
Expected: PASS

---

## Task 4: Convert Types to Pydantic

**Files:**
- Modify: `src/types/main.py`

- [ ] **Step 1: Write failing test for NetInvestment as Pydantic model**

```python
# tests/test_types_pydantic.py
import pytest
from src.types.main import NetInvestment


def test_net_investment_from_dict():
    data = {"Timestamp": 1000, "Addition": 5000.0, "Withdrawl": 0.0}
    ni = NetInvestment.model_validate(data)
    assert ni.Timestamp == 1000
    assert ni.Addition == 5000.0
    assert ni.Withdrawl == 0.0


def test_net_investment_from_snakes_case():
    data = {"timestamp": 1000, "addition": 5000.0, "withdrawl": 0.0}
    ni = NetInvestment.model_validate(data)
    assert ni.Timestamp == 1000
```

Run: `pytest tests/test_types_pydantic.py::test_net_investment_from_dict -v`
Expected: FAIL — dataclass, not Pydantic

- [ ] **Step 2: Convert `NetInvestment` and `Gain` to Pydantic**

```python
# src/types/main.py — replace NetInvestment and Gain with:

from pydantic import BaseModel, ConfigDict, Field, computed_field


class NetInvestment(BaseModel):
    timestamp: int = Field(alias="Timestamp")
    addition: float = Field(alias="Addition")
    withdrawl: float = Field(alias="Withdrawl")

    model_config = ConfigDict(populate_by_name=True, frozen=True)


class Gain(BaseModel):
    timestamp: int = Field(alias="Timestamp")
    realised: float = Field(alias="Realised")
    unrealised: float = Field(alias="Unrealised")

    model_config = ConfigDict(populate_by_name=True, frozen=True)
```

Run: `pytest tests/test_types_pydantic.py::test_net_investment_from_dict -v`
Expected: PASS

- [ ] **Step 3: Convert `NetAssetValueRow` to Pydantic**

```python
# src/types/main.py — add after Gain:

class NetAssetValueRow(BaseModel):
    timestamp: int = Field(default=0, alias="Timestamp")
    addition: float = Field(default=0.0, alias="Addition")
    withdrawal: float = Field(default=0.0, alias="Withdrawal")
    net_investment_amount: float = Field(default=0.0, alias="NetInvestmentAmount")
    units_bought: float = Field(default=0.0, alias="UnitsBought")
    units_sold: float = Field(default=0.0, alias="UnitsSold")
    balance_units: float = Field(default=0.0, alias="BalanceUnits")
    realised: float = Field(default=0.0, alias="Realised")
    unrealised: float = Field(default=0.0, alias="Unrealised")
    current_value: float = Field(default=0.0, alias="CurrentValue")
    nav: float = Field(default=0.0, alias="NAV")

    model_config = ConfigDict(populate_by_name=True)
```

Run: `pytest tests/test_types_pydantic.py -v`
Expected: PASS

- [ ] **Step 4: Convert `StrategyAsset`, `StrategyWeight`, `StrategyWeights`**

```python
# src/types/main.py — add after NetAssetValueRow:

class StrategyAsset(BaseModel):
    ticker: str = Field(alias="Ticker")
    quantity: int = Field(alias="Quantity")
    last_trade_price: float = Field(alias="LastTradePrice")

    model_config = ConfigDict(populate_by_name=True, frozen=True)

    @computed_field
    @property
    def Value(self) -> float:
        return float(decimal(self.last_trade_price) * decimal(self.quantity))


class StrategyWeight(BaseModel):
    ticker: str = Field(alias="Ticker")
    weight: float = Field(alias="Weight")
    last_trade_price: float = Field(alias="LastTradePrice")

    model_config = ConfigDict(populate_by_name=True, frozen=True)


class StrategyWeights(BaseModel):
    weights: list[StrategyWeight] = Field(alias="Weights")
    minimum_investment: float = Field(alias="MinimumInvestment")

    model_config = ConfigDict(populate_by_name=True, frozen=True)
```

Run: `pytest tests/test_types_pydantic.py -v`
Expected: PASS

- [ ] **Step 5: Convert `StrategyActionResultRecord` and `StrategyActionResult`**

```python
# src/types/main.py — add after StrategyWeights:

class StrategyActionResultRecord(BaseModel):
    ticker: str = Field(default="", alias="Ticker")
    pre_money_quantity: float = Field(default=0, alias="PreMoneyQuantity")
    post_money_quantity: float = Field(default=0, alias="PostMoneyQuantity")
    order_quantity: float = Field(default=0, alias="OrderQuantity")
    last_trade_price: float = Field(default=0.0, alias="LastTradePrice")
    allocated_amount: float = Field(default=0.0, alias="AllocatedAmount")

    model_config = ConfigDict(populate_by_name=True)

    @computed_field
    @property
    def Value(self) -> float:
        return float(decimal(self.last_trade_price) * decimal(self.order_quantity))


class StrategyActionResult(BaseModel):
    records: list[StrategyActionResultRecord] = Field(
        default_factory=list, alias="Records"
    )
    amount_offset: float = Field(default=0.0, alias="AmountOffset")
    b_needs_execution: bool = Field(default=True, alias="bNeedsExecution")

    model_config = ConfigDict(populate_by_name=True)

    @computed_field
    @property
    def Value(self) -> float:
        return float(sum(decimal(r.Value) for r in self.records))
```

Run: `pytest tests/test_types_pydantic.py -v`
Expected: PASS

- [ ] **Step 6: Convert `ReconciliationRecord` and `StrategyReconciliation`**

```python
# src/types/main.py — add after StrategyActionResult:

class ReconciliationRecord(BaseModel):
    ticker: str = Field(alias="Ticker")
    book_quantity: int = Field(alias="BookQuantity")
    broker_quantity: float = Field(alias="BrokerQuantity")
    missing_quantity: float = Field(alias="MissingQuantity")

    model_config = ConfigDict(populate_by_name=True)


class StrategyReconciliation(BaseModel):
    b_is_reconciled: bool = Field(alias="bIsReconciled")
    records: list[ReconciliationRecord] = Field(
        default_factory=list, alias="Records"
    )

    model_config = ConfigDict(populate_by_name=True)

    @staticmethod
    def GetReconciliation(
        OpeningAssets: list[StrategyAsset],
        BrokerQuantities: dict[str, float],
    ) -> "StrategyReconciliation":
        reconciliation = StrategyReconciliation(b_is_reconciled=True)
        for asset in OpeningAssets:
            broker_qty = BrokerQuantities.get(asset.ticker, 0)
            if broker_qty < asset.quantity:
                reconciliation.b_is_reconciled = False
            missing_qty = max(0, min(asset.quantity - broker_qty, asset.quantity))
            reconciliation.records.append(
                ReconciliationRecord(
                    ticker=asset.ticker,
                    book_quantity=asset.quantity,
                    broker_quantity=broker_qty,
                    missing_quantity=missing_qty,
                )
            )
        return reconciliation
```

Run: `pytest tests/test_types_pydantic.py -v`
Expected: PASS

- [ ] **Step 7: Convert remaining models (`DAMApplication`, `PriceSeries`, `TradeRecord`, `TradeBalance`, `TradeBalancePositions`)**

```python
# src/types/main.py — add after StrategyReconciliation:

class DAMApplication(BaseModel):
    customer_type: "DAMCustomerType" = Field(alias="CustomerType")
    flameback_id: str = Field(alias="FlamebackId")
    first_name: str = Field(alias="FirstName")
    last_name: str = Field(alias="LastName")
    email: str = Field(alias="Email")
    country_of_birth: str = Field(alias="CountryOfBirth")
    residence_state: str = Field(alias="ResidenceState")
    residence_country: str = Field(alias="ResidenceCountry")
    b_multi_currency: bool = Field(alias="bMultiCurrency")
    base_currency: "ISOCurrency" = Field(alias="BaseCurrency")

    model_config = ConfigDict(populate_by_name=True, frozen=True)

    def CustomerTypeString(self) -> str:
        return (
            "INDIVIDUAL" if self.customer_type == DAMCustomerType.INDIVIDUAL else "ORG"
        )

    def BaseCurrencyString(self) -> str:
        return "USD"


class PriceSeries(BaseModel):
    timestamp: int = Field(alias="Timestamp")
    value: float = Field(alias="Value")

    model_config = ConfigDict(populate_by_name=True, frozen=True)


class TradeRecord(BaseModel):
    transaction_type: str = Field(alias="TransactionType")
    date: int = Field(alias="Date")
    ticker: str = Field(alias="Ticker")
    quantity: float = Field(alias="Quantity")
    price: float = Field(alias="Price")

    model_config = ConfigDict(populate_by_name=True)


class TradeBalance(BaseModel):
    ticker: str = Field(default="", alias="Ticker")
    balance_quantity: float = Field(default=0.0, alias="BalanceQuantity")
    average_price: float = Field(default=0.0, alias="AveragePrice")
    realised_gains: float = Field(default=0.0, alias="RealisedGains")
    quantity_sold: float = Field(default=0.0, alias="QuantitySold")
    average_sale_price: float = Field(default=0.0, alias="AverageSalePrice")
    average_buy_price: float = Field(default=0.0, alias="AverageBuyPrice")
    trades: list[TradeRecord] = Field(default_factory=list, alias="Trades")

    model_config = ConfigDict(populate_by_name=True)

    @staticmethod
    def Generate(InTradeAsc: list[TradeRecord]) -> list["TradeBalance"]:
        result = []
        unique_tickers = sorted({t.ticker for t in InTradeAsc})

        for ticker in unique_tickers:
            long_positions: list[TradeRecord] = []
            short_positions: list[TradeRecord] = []
            balance = TradeBalance(ticker=ticker)

            for t in InTradeAsc:
                if t.ticker != ticker:
                    continue
                if t.transaction_type == TransactionType.BUY:
                    long_positions.append(t)
                else:
                    short_positions.append(t)
                balance.trades.append(t)

            for short in short_positions:
                indices_to_remove = []
                for idx, long in enumerate(long_positions):
                    if short.date < long.date:
                        continue

                    unit_profit = decimal(short.price) - decimal(long.price)

                    if short.quantity < long.quantity:
                        qty = short.quantity
                        long.quantity -= qty
                        balance.realised_gains = float(
                            decimal(balance.realised_gains) + unit_profit * decimal(qty)
                        )

                        divisor = qty + balance.quantity_sold
                        if divisor > 0:
                            balance.average_sale_price = float(
                                (
                                    decimal(balance.quantity_sold)
                                    * decimal(balance.average_sale_price)
                                )
                                + (decimal(qty) * decimal(short.price))
                                / decimal(divisor)
                            )
                            balance.average_buy_price = float(
                                (
                                    decimal(balance.quantity_sold)
                                    * decimal(balance.average_buy_price)
                                )
                                + (decimal(qty) * decimal(long.price))
                                / decimal(divisor)
                            )

                        balance.quantity_sold += qty
                        break
                    else:
                        qty = long.quantity
                        indices_to_remove.append(idx)
                        short.quantity -= qty
                        balance.realised_gains = float(
                            decimal(balance.realised_gains) + unit_profit * decimal(qty)
                        )

                        divisor = qty + balance.quantity_sold
                        if divisor > 0:
                            balance.average_sale_price = float(
                                (
                                    decimal(balance.quantity_sold)
                                    * decimal(balance.average_sale_price)
                                )
                                + (decimal(qty) * decimal(short.price))
                                / decimal(divisor)
                            )
                            balance.average_buy_price = float(
                                (
                                    decimal(balance.quantity_sold)
                                    * decimal(balance.average_buy_price)
                                )
                                + (decimal(qty) * decimal(long.price))
                                / decimal(divisor)
                            )

                        balance.quantity_sold += qty

                for i in sorted(indices_to_remove, reverse=True):
                    long_positions.pop(i)

            for t in long_positions:
                balance.average_price = weighted_average(
                    t.quantity,
                    t.price,
                    balance.balance_quantity,
                    balance.average_price,
                )
                balance.balance_quantity += t.quantity

            result.append(balance)

        return result


class TradeBalancePositions(BaseModel):
    ticker_name: str = Field(alias="TickerName")
    last_traded_price: float = Field(alias="LastTradedPrice")
    trades: list[TradeRecord] = Field(default_factory=list, alias="Trades")
    ticker: str = Field(default="", alias="Ticker")
    balance_quantity: float = Field(default=0.0, alias="BalanceQuantity")
    average_price: float = Field(default=0.0, alias="AveragePrice")
    realised_gains: float = Field(default=0.0, alias="RealisedGains")
    quantity_sold: float = Field(default=0.0, alias="QuantitySold")
    average_sale_price: float = Field(default=0.0, alias="AverageSalePrice")
    average_buy_price: float = Field(default=0.0, alias="AverageBuyPrice")

    model_config = ConfigDict(populate_by_name=True)

    @computed_field
    @property
    def InvestedAmount(self) -> float:
        return float(decimal(self.last_traded_price) * decimal(self.balance_quantity))

    @computed_field
    @property
    def CurrentValue(self) -> float:
        return float(decimal(self.last_traded_price) * decimal(self.balance_quantity))

    @computed_field
    @property
    def UnrealisedGains(self) -> float:
        return float(
            (decimal(self.last_traded_price) - decimal(self.average_price))
            * decimal(self.balance_quantity)
        )

    @computed_field
    @property
    def Returns(self) -> float:
        invested = decimal(self.InvestedAmount)
        if invested == 0:
            return 0.0
        return float(decimal(self.UnrealisedGains) / invested)
```

Run: `pytest tests/test_types_pydantic.py -v`
Expected: PASS

---

## Task 5: Update Types `__init__.py`

**Files:**
- Modify: `src/types/__init__.py`

- [ ] **Step 1: Write failing test for updated exports**

```python
# tests/test_types_init.py
import pytest
from src.types import (
    NetInvestment,
    Gain,
    StrategyAsset,
    StrategyActionResult,
)


def test_exports_exist():
    assert NetInvestment is not None
    assert Gain is not None
    assert StrategyAsset is not None
    assert StrategyActionResult is not None
```

Run: `pytest tests/test_types_init.py -v`
Expected: PASS (should already work if __init__.py unchanged)

---

## Task 6: Type Check and Fix

- [ ] **Step 1: Run type check**

Run: `uv run ty check src/`
Expected: Resolve any remaining type errors

- [ ] **Step 2: Fix any issues**

Fix as needed based on type checker output

---

## Task 7: Run Full Test Suite

- [ ] **Step 1: Run all tests**

Run: `pytest tests/ -v`
Expected: All pass

---

## Task 8: Add Tests for `/compute-nav` Route

**Files:**
- Modify: `tests/test_api_routes.py`

- [ ] **Step 1: Write failing test for compute-nav**

```python
# tests/test_api_routes.py (add)

@patch("src.api.routes.get_data_client")
def test_compute_nav(client):
    response = client.post("/compute-nav", json={
        "net_investment_records": [
            {"Timestamp": 1000, "Addition": 5000.0, "Withdrawl": 0.0}
        ],
        "gains": [
            {"Timestamp": 1000, "Realised": 0.0, "Unrealised": 100.0}
        ],
    })
    assert response.status_code == 200
    data = response.json()
    assert "rows" in data
    assert len(data["rows"]) > 0
```

Run: `pytest tests/test_api_routes.py::test_compute_nav -v`
Expected: PASS

---

## Task 9: Update Internal Code to Use Snake_case Field Names

After converting `types/main.py` to Pydantic, internal code that constructs model instances must use snake_case parameter names (the actual field names, not the aliases).

**Files:**
- Modify: `src/portfolio/nav.py`
- Modify: `src/portfolio/strategy_action.py`
- Modify: `src/stats/main.py`

- [ ] **Step 1: Run type check to find failures**

Run: `uv run ty check src/`
Expected: Many errors about unexpected keyword arguments like `Timestamp`, `Addition`, etc.

- [ ] **Step 2: Update `src/portfolio/nav.py` field names**

Replace camelCase constructor args with snake_case:

```python
# Before:
NetAssetValueRow(
    Timestamp=StartTs,
    Addition=self.NetInvestmentRecords[0].Addition,
    Withdrawal=self.NetInvestmentRecords[0].Withdrawl,
    NetInvestmentAmount=float(opening_cash),
    ...
)

# After:
NetAssetValueRow(
    timestamp=StartTs,
    addition=self.NetInvestmentRecords[0].Addition,
    withdrawal=self.NetInvestmentRecords[0].Withdrawl,
    net_investment_amount=float(opening_cash),
    ...
)
```

All field references like `prev_row.Timestamp` become `prev_row.timestamp`, `row.Realised` becomes `row.realised`, etc.

Run: `uv run ty check src/portfolio/nav.py`
Expected: PASS

- [ ] **Step 3: Update `src/portfolio/strategy_action.py` field names**

Replace camelCase constructor args with snake_case for all `StrategyActionResultRecord`, `StrategyActionResult` constructions.

```python
# Before:
StrategyActionResultRecord(
    Ticker=a.Ticker,
    PreMoneyQuantity=a.Quantity,
    PostMoneyQuantity=a.Quantity,
    OrderQuantity=0,
)

# After:
StrategyActionResultRecord(
    ticker=a.Ticker,
    pre_money_quantity=a.Quantity,
    post_money_quantity=a.Quantity,
    order_quantity=0,
)
```

Run: `uv run ty check src/portfolio/strategy_action.py`
Expected: PASS

- [ ] **Step 4: Update `src/stats/main.py` field names**

Replace camelCase for `PriceSeries` constructions:

```python
# Before:
PriceSeries(current.Timestamp, float(value))

# After:
PriceSeries(timestamp=current.timestamp, value=float(value))
```

Run: `uv run ty check src/stats/main.py`
Expected: PASS

- [ ] **Step 5: Run full type check**

Run: `uv run ty check src/`
Expected: All pass

- [ ] **Step 6: Run full test suite**

Run: `pytest tests/ -v`
Expected: All pass

---

## Dependencies Summary

The following are already in `pyproject.toml`:
- `fastapi[standard]>=0.136.3`
- `fb-data`

No new dependencies needed.