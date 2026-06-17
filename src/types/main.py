import math
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, field_validator, model_validator


def decimal(value: Any) -> Decimal:
    return Decimal(str(value))


class TransactionType(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class ActionType(StrEnum):
    ADD_FUNDS = "ADD_FUNDS"
    WITHDRAW_FUNDS = "WITHDRAW_FUNDS"
    REBALANCE = "REBALANCE"
    INITIAL_INVESTMENT = "INITIAL_INVESTMENT"
    LIQUIDATE = "LIQUIDATE"
    REPAIR = "REPAIR"


class StrategyActionRecord(BaseModel):
    transaction_type: TransactionType
    ticker: str
    quantity: int
    price: Decimal

    @property
    def value(self) -> Decimal:
        match self.transaction_type:
            case TransactionType.BUY:
                return self.price * self.quantity
            case TransactionType.SELL:
                return -1 * self.price * self.quantity


class StrategyAssetInput(BaseModel):
    ticker: str
    quantity: int


class StrategyWeightInput(BaseModel):
    ticker: str
    weight: Decimal


class DeltaValue(BaseModel):
    quantity: int
    ltp: Decimal

    @property
    def value(self) -> Decimal:
        return self.quantity * self.ltp


class PortfolioActionsRequest(BaseModel):
    current_assets: list[StrategyAssetInput]
    action_type: ActionType
    amount: Decimal | None
    cash_balance: Decimal
    weights: list[StrategyWeightInput]
    cash_parking_ticker: str = "GROWWLIQID"
    slippage_buffer: Decimal = Decimal("0.005")
    minimum_investment: Decimal = Decimal("1000.00")

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v < 0:
            raise ValueError("amount must be >= 0")
        return v

    @field_validator("slippage_buffer")
    @classmethod
    def validate_slippage_buffer(cls, v: Decimal) -> Decimal:
        if not (0 <= v <= 1):
            raise ValueError("slippage_buffer must be between 0 and 1")
        return v

    @field_validator("minimum_investment")
    @classmethod
    def validate_minimum_investment(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("minimum_investment must be >= 0")
        return v

    @model_validator(mode="after")
    def validate_weights_sum(self) -> "PortfolioActionsRequest":
        total = sum((w.weight for w in self.weights), Decimal(0))
        if not math.isclose(total, Decimal(1), abs_tol=0.001):
            raise ValueError(f"sum of weights must equal 1.0, got {total}")
        return self


class PortfolioActionsResponse(BaseModel):
    records: list[StrategyActionRecord]
    cash_balance: Decimal
