from dataclasses import dataclass, field
from enum import StrEnum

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


@dataclass(frozen=True)
class NetInvestment:
    Timestamp: int
    Addition: float
    Withdrawl: float


@dataclass(frozen=True)
class Gain:
    Timestamp: int
    Realised: float
    Unrealised: float


@dataclass
class NetAssetValueRow:
    Timestamp: int = 0
    Addition: float = 0.0
    Withdrawal: float = 0.0
    NetInvestmentAmount: float = 0.0
    UnitsBought: float = 0.0
    UnitsSold: float = 0.0
    BalanceUnits: float = 0.0
    Realised: float = 0.0
    Unrealised: float = 0.0
    CurrentValue: float = 0.0
    NAV: float = 0.0


@dataclass(frozen=True)
class StrategyAsset:
    Ticker: str
    Quantity: int
    LastTradePrice: float

    @property
    def Value(self) -> float:
        return float(decimal(self.LastTradePrice) * decimal(self.Quantity))


@dataclass(frozen=True)
class StrategyWeight:
    Ticker: str
    Weight: float
    LastTradePrice: float


@dataclass(frozen=True)
class StrategyWeights:
    Weights: list[StrategyWeight]
    MinimumInvestment: float


@dataclass
class StrategyActionResultRecord:
    Ticker: str = ""
    PreMoneyQuantity: float = 0
    PostMoneyQuantity: float = 0
    OrderQuantity: float = 0
    LastTradePrice: float = 0.0
    AllocatedAmount: float = 0.0

    @property
    def Value(self) -> float:
        return float(decimal(self.LastTradePrice) * decimal(self.OrderQuantity))


@dataclass
class StrategyActionResult:
    Records: list[StrategyActionResultRecord] = field(default_factory=list)
    AmountOffset: float = 0.0
    bNeedsExecution: bool = True

    @property
    def Value(self) -> float:
        return float(sum(decimal(r.Value) for r in self.Records))


@dataclass
class ReconciliationRecord:
    Ticker: str
    BookQuantity: int
    BrokerQuantity: float
    MissingQuantity: float


@dataclass
class StrategyReconciliation:
    bIsReconciled: bool
    Records: list[ReconciliationRecord] = field(default_factory=list)

    @staticmethod
    def GetReconciliation(
        OpeningAssets: list[StrategyAsset],
        BrokerQuantities: dict[str, float],
    ) -> "StrategyReconciliation":
        reconciliation = StrategyReconciliation(bIsReconciled=True)
        for asset in OpeningAssets:
            broker_qty = BrokerQuantities.get(asset.Ticker, 0)
            if broker_qty < asset.Quantity:
                reconciliation.bIsReconciled = False
            missing_qty = max(0, min(asset.Quantity - broker_qty, asset.Quantity))
            reconciliation.Records.append(
                ReconciliationRecord(
                    Ticker=asset.Ticker,
                    BookQuantity=asset.Quantity,
                    BrokerQuantity=broker_qty,
                    MissingQuantity=missing_qty,
                )
            )
        return reconciliation


@dataclass(frozen=True)
class DAMApplication:
    CustomerType: DAMCustomerType
    FlamebackId: str
    FirstName: str
    LastName: str
    Email: str
    CountryOfBirth: str
    ResidenceState: str
    ResidenceCountry: str
    bMultiCurrency: bool
    BaseCurrency: ISOCurrency

    def CustomerTypeString(self) -> str:
        return (
            "INDIVIDUAL" if self.CustomerType == DAMCustomerType.INDIVIDUAL else "ORG"
        )

    def BaseCurrencyString(self) -> str:
        return "USD"


@dataclass(frozen=True)
class PriceSeries:
    Timestamp: int
    Value: float


@dataclass
class TradeRecord:
    TransactionType: str
    Date: int
    Ticker: str
    Quantity: float
    Price: float


@dataclass
class TradeBalance:
    Ticker: str = ""
    BalanceQuantity: float = 0.0
    AveragePrice: float = 0.0
    RealisedGains: float = 0.0
    QuantitySold: float = 0.0
    AverageSalePrice: float = 0.0
    AverageBuyPrice: float = 0.0
    Trades: list[TradeRecord] = field(default_factory=list)

    @staticmethod
    def Generate(InTradeAsc: list[TradeRecord]) -> list["TradeBalance"]:
        result = []
        unique_tickers = sorted(
            {t.Ticker for t in InTradeAsc}
        )

        for ticker in unique_tickers:
            long_positions: list[TradeRecord] = []
            short_positions: list[TradeRecord] = []
            balance = TradeBalance(Ticker=ticker)

            for t in InTradeAsc:
                if t.Ticker != ticker:
                    continue
                if t.TransactionType == TransactionType.BUY:
                    long_positions.append(t)
                else:
                    short_positions.append(t)
                balance.Trades.append(t)

            # FIFO matching — offset sells against buys
            for short in short_positions:
                indices_to_remove = []
                for idx, long in enumerate(long_positions):
                    if short.Date < long.Date:
                        continue

                    unit_profit = decimal(short.Price) - decimal(long.Price)

                    if short.Quantity < long.Quantity:
                        qty = short.Quantity
                        long.Quantity -= qty
                        balance.RealisedGains = float(
                            decimal(balance.RealisedGains) + unit_profit * decimal(qty)
                        )

                        divisor = qty + balance.QuantitySold
                        if divisor > 0:
                            balance.AverageSalePrice = float(
                                (
                                    decimal(balance.QuantitySold)
                                    * decimal(balance.AverageSalePrice)
                                )
                                + (decimal(qty) * decimal(short.Price))
                                / decimal(divisor)
                            )
                            balance.AverageBuyPrice = float(
                                (
                                    decimal(balance.QuantitySold)
                                    * decimal(balance.AverageBuyPrice)
                                )
                                + (decimal(qty) * decimal(long.Price))
                                / decimal(divisor)
                            )

                        balance.QuantitySold += qty
                        break
                    else:
                        qty = long.Quantity
                        indices_to_remove.append(idx)
                        short.Quantity -= qty
                        balance.RealisedGains = float(
                            decimal(balance.RealisedGains) + unit_profit * decimal(qty)
                        )

                        divisor = qty + balance.QuantitySold
                        if divisor > 0:
                            balance.AverageSalePrice = float(
                                (
                                    decimal(balance.QuantitySold)
                                    * decimal(balance.AverageSalePrice)
                                )
                                + (decimal(qty) * decimal(short.Price))
                                / decimal(divisor)
                            )
                            balance.AverageBuyPrice = float(
                                (
                                    decimal(balance.QuantitySold)
                                    * decimal(balance.AverageBuyPrice)
                                )
                                + (decimal(qty) * decimal(long.Price))
                                / decimal(divisor)
                            )

                        balance.QuantitySold += qty

                for i in sorted(indices_to_remove, reverse=True):
                    long_positions.pop(i)

            # Aggregate remaining open (unsold) long positions
            for t in long_positions:
                balance.AveragePrice = weighted_average(
                    t.Quantity,
                    t.Price,
                    balance.BalanceQuantity,
                    balance.AveragePrice,
                )
                balance.BalanceQuantity += t.Quantity

            result.append(balance)

        return result


@dataclass
class TradeBalancePositions:
    TickerName: str
    LastTradedPrice: float
    Trades: list[TradeRecord] = field(default_factory=list)
    Ticker: str = ""
    BalanceQuantity: float = 0.0
    AveragePrice: float = 0.0
    RealisedGains: float = 0.0
    QuantitySold: float = 0.0
    AverageSalePrice: float = 0.0
    AverageBuyPrice: float = 0.0

    @property
    def InvestedAmount(self) -> float:
        return float(decimal(self.LastTradedPrice) * decimal(self.BalanceQuantity))

    @property
    def CurrentValue(self) -> float:
        return float(decimal(self.LastTradedPrice) * decimal(self.BalanceQuantity))

    @property
    def UnrealisedGains(self) -> float:
        return float(
            (decimal(self.LastTradedPrice) - decimal(self.AveragePrice))
            * decimal(self.BalanceQuantity)
        )

    @property
    def Returns(self) -> float:
        invested = decimal(self.InvestedAmount)
        if invested == 0:
            return 0.0
        return float(decimal(self.UnrealisedGains) / invested)
