from pydantic import BaseModel, ConfigDict, Field

from src.types.main import ActionType, StrategyActionRecord


class StrategyAssetInput(BaseModel):
    ticker: str
    quantity: int


class StrategyWeightInput(BaseModel):
    ticker: str
    weight: float


class PortfolioActionsRequest(BaseModel):
    current_assets: list[StrategyAssetInput]
    action_type: ActionType
    amount: float
    cash_balance: float
    weights: list[StrategyWeightInput]
    cash_parking_ticker: str = "GROWWLIQID"
    slippage_buffer: float = 0.005
    minimum_investment: float = 1_000


class PortfolioActionsResponse(BaseModel):
    records: list[StrategyActionRecord]
    cash_balance: float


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
