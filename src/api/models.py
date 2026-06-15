from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.types import decimal
from src.types.main import ActionType, StrategyActionRecord


class StrategyAssetInput(BaseModel):
    ticker: str
    quantity: int


class StrategyWeightInput(BaseModel):
    ticker: str
    weight: Decimal


class PortfolioActionsRequest(BaseModel):
    current_assets: list[StrategyAssetInput]
    action_type: ActionType
    amount: Decimal | None
    cash_balance: Decimal
    weights: list[StrategyWeightInput]
    cash_parking_ticker: str = "GROWWLIQID"
    slippage_buffer: Decimal = Decimal("0.005")
    minimum_investment: Decimal = Decimal("1000")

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
        if abs(total - Decimal(1)) > Decimal("1e-6"):
            raise ValueError(f"sum of weights must equal 1.0, got {total}")
        return self


class PortfolioActionsResponse(BaseModel):
    records: list[StrategyActionRecord]
    cash_balance: Decimal


class NetInvestmentInput(BaseModel):
    timestamp: int = Field(alias="Timestamp")
    addition: float = Field(alias="Addition")
    withdrawal: float = Field(alias="Withdrawl")


class GainInput(BaseModel):
    timestamp: int = Field(alias="Timestamp")
    realised: float = Field(alias="Realised")
    unrealised: float = Field(alias="Unrealised")


class StrategyActionResultRecordOutput(BaseModel):
    ticker: str
    pre_money_quantity: int
    post_money_quantity: int
    order_quantity: int
    last_trade_price: float
    allocated_amount: float

    @property
    def value(self) -> float:
        return self.last_trade_price * self.order_quantity


class NetAssetValueRowOutput(BaseModel):
    timestamp: int
    addition: float
    withdrawal: float
    net_investment_amount: float
    units_bought: float
    units_sold: float
    balance_units: float
    realised: float
    unrealised: float
    current_value: float
    nav: float

    model_config = ConfigDict(populate_by_name=True)


class ComputeNavResponse(BaseModel):
    rows: list[NetAssetValueRowOutput]


class ComputeNavRequest(BaseModel):
    net_investment_records: list[NetInvestmentInput]
    gains: list[GainInput]

    model_config = ConfigDict(populate_by_name=True)
