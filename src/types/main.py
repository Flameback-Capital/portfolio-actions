from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, computed_field

from .utils import decimal, weighted_average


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


class DAMCustomerType(StrEnum):
    INDIVIDUAL = "INDIVIDUAL"
    ORGANIZATION = "ORGANIZATION"


class ISOCurrency(StrEnum):
    USD = "USD"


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
        reconciliation = StrategyReconciliation(bIsReconciled=True)
        for asset in OpeningAssets:
            broker_qty = BrokerQuantities.get(asset.ticker, 0)
            if broker_qty < asset.quantity:
                reconciliation.b_is_reconciled = False
            missing_qty = max(0, min(asset.quantity - broker_qty, asset.quantity))
            reconciliation.records.append(
                ReconciliationRecord(
                    Ticker=asset.ticker,
                    BookQuantity=asset.quantity,
                    BrokerQuantity=broker_qty,
                    MissingQuantity=missing_qty,
                )
            )
        return reconciliation


class DAMApplication(BaseModel):
    customer_type: DAMCustomerType = Field(alias="CustomerType")
    flameback_id: str = Field(alias="FlamebackId")
    first_name: str = Field(alias="FirstName")
    last_name: str = Field(alias="LastName")
    email: str = Field(alias="Email")
    country_of_birth: str = Field(alias="CountryOfBirth")
    residence_state: str = Field(alias="ResidenceState")
    residence_country: str = Field(alias="ResidenceCountry")
    b_multi_currency: bool = Field(alias="bMultiCurrency")
    base_currency: ISOCurrency = Field(alias="BaseCurrency")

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
            balance = TradeBalance(Ticker=ticker)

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