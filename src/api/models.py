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


# Update forward references
ComputeNavRequest.model_rebuild()