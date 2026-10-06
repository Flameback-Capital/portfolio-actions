import datetime
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any


def to_decimal(value: Decimal | float | int) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


class TransactionType(StrEnum):
    BUY = "buy"
    SELL = "sell"


class StrategyActionType(StrEnum):
    INITIAL_INVESTMENT = "INITIAL_INVESTMENT"
    REBALANCE = "REBALANCE"
    ADD_FUNDS = "ADD_FUNDS"
    WITHDRAW_FUNDS = "WITHDRAW_FUNDS"
    LIQUIDATE = "LIQUIDATE"
    REPAIR = "REPAIR"


@dataclass(slots=True, frozen=True)
class StrategyAsset:
    ticker: str
    quantity: int
    last_trade_price: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "last_trade_price", to_decimal(self.last_trade_price))

    @property
    def value(self) -> Decimal:
        return self.quantity * self.last_trade_price


@dataclass(slots=True, frozen=True)
class ReconciliationRecord:
    ticker: str
    book_quantity: int
    broker_quantity: int

    @property
    def missing_quantity(self) -> int:
        return max(0, self.book_quantity - self.broker_quantity)

    def asdict(self) -> dict[str, str | float]:
        return {
            "Ticker": self.ticker,
            "BookQuantity": self.book_quantity,
            "BrokerQuantity": self.broker_quantity,
            "MissingQuantity": self.missing_quantity,
        }


@dataclass(slots=True, frozen=True)
class StrategyReconciliation:
    records: list[ReconciliationRecord]

    @property
    def is_reconciled(self) -> bool:
        return all(record.missing_quantity == 0 for record in self.records)

    def asdict(self) -> list[dict[str, str | float]]:
        return [record.asdict() for record in self.records]


@dataclass(slots=True, frozen=True)
class StrategyWeight:
    ticker: str
    weight: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "weight", to_decimal(self.weight))

    def asdict(self) -> dict[str, str | Decimal]:
        return {
            "Ticker": self.ticker,
            "Weight": self.weight,
        }


@dataclass(slots=True, frozen=True)
class StrategyWeights:
    weights: list[StrategyWeight]
    minimum_investment: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "minimum_investment", to_decimal(self.minimum_investment)
        )

    def asdict(self) -> dict[str, list[dict[str, str | Decimal]]]:
        return {"Weights": [weight.asdict() for weight in self.weights]}


@dataclass(slots=True, frozen=True)
class StrategyActionResultRecord:
    ticker: str
    pre_money_quantity: int = 0
    post_money_quantity: int = 0
    last_trade_price: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "last_trade_price", to_decimal(self.last_trade_price))

    @property
    def order_quantity(self) -> int:
        return self.post_money_quantity - self.pre_money_quantity

    @property
    def transaction_type(self) -> TransactionType:
        if self.order_quantity > 0:
            return TransactionType.BUY
        return TransactionType.SELL

    @property
    def value(self) -> Decimal:
        return self.order_quantity * self.last_trade_price

    def asdict(self) -> dict[str, str | int | Decimal]:
        return {
            "Ticker": self.ticker,
            "PreMoneyQuantity": self.pre_money_quantity,
            "PostMoneyQuantity": self.post_money_quantity,
            "OrderQuantity": self.order_quantity,
            "LastTradePrice": self.last_trade_price,
            "Value": self.value,
        }


@dataclass(slots=True, frozen=True)
class StrategyActionResult:
    records: list[StrategyActionResultRecord]
    amount_offset: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "amount_offset", to_decimal(self.amount_offset))

    @property
    def needs_execution(self) -> bool:
        return len(self.records) > 0

    @property
    def value(self) -> Decimal:
        return sum((record.value for record in self.records), Decimal(0))

    def asdict(self) -> dict[str, list[dict[str, str | int | Decimal]] | Decimal]:
        return {
            "Records": [record.asdict() for record in self.records],
            "Value": self.value,
            "AmountOffset": self.amount_offset,
        }


@dataclass(slots=True, frozen=True)
class NetInvestment:
    timestamp: datetime.datetime
    addition: Decimal
    withdrawal: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "addition", to_decimal(self.addition))
        object.__setattr__(self, "withdrawal", to_decimal(self.withdrawal))

    def asdict(self) -> dict[str, float | Decimal]:
        return {
            "Timestamp": self.timestamp.timestamp(),
            "Addition": self.addition,
            "Withdrawal": self.withdrawal,
        }


@dataclass(slots=True, frozen=True)
class Gain:
    timestamp: datetime.datetime
    realised: Decimal
    unrealised: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "realised", to_decimal(self.realised))
        object.__setattr__(self, "unrealised", to_decimal(self.unrealised))

    def asdict(self) -> dict[str, float | Decimal]:
        return {
            "Timestamp": self.timestamp.timestamp(),
            "Realised": self.realised,
            "Unrealised": self.unrealised,
        }


@dataclass(slots=True, frozen=True)
class NetAssetValueRow:
    timestamp: datetime.datetime
    addition: Decimal
    withdrawal: Decimal
    net_investment_amount: Decimal
    units_bought: Decimal
    units_sold: Decimal
    balance_units: Decimal
    realised: Decimal
    unrealised: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "addition", to_decimal(self.addition))
        object.__setattr__(self, "withdrawal", to_decimal(self.withdrawal))
        object.__setattr__(
            self, "net_investment_amount", to_decimal(self.net_investment_amount)
        )
        object.__setattr__(self, "units_bought", to_decimal(self.units_bought))
        object.__setattr__(self, "units_sold", to_decimal(self.units_sold))
        object.__setattr__(self, "balance_units", to_decimal(self.balance_units))
        object.__setattr__(self, "realised", to_decimal(self.realised))
        object.__setattr__(self, "unrealised", to_decimal(self.unrealised))

    @property
    def current_value(self) -> Decimal:
        return self.realised + self.unrealised + self.net_investment_amount

    @property
    def nav(self) -> Decimal:
        if self.balance_units == 0:
            return Decimal(0)
        return self.current_value / self.balance_units

    def asdict(self) -> dict[str, float | Decimal]:
        return {
            "Timestamp": self.timestamp.timestamp(),
            "Addition": self.addition,
            "Withdrawal": self.withdrawal,
            "NetInvestmentAmount": self.net_investment_amount,
            "UnitsBought": self.units_bought,
            "UnitsSold": self.units_sold,
            "BalanceUnits": self.balance_units,
            "Realised": self.realised,
            "Unrealised": self.unrealised,
            "CurrentValue": self.current_value,
            "NAV": self.nav,
        }


@dataclass(slots=True, frozen=True)
class NetAssetValue:
    net_investment_records: list[NetInvestment]
    gains: list[Gain]

    def compute(self) -> list[NetAssetValueRow]:
        result: list[NetAssetValueRow] = []
        if not self.net_investment_records:
            return result

        if self.gains:
            end_ts = max(
                self.net_investment_records[0].timestamp, self.gains[0].timestamp
            )
            start_ts = min(
                self.net_investment_records[-1].timestamp, self.gains[-1].timestamp
            )
        else:
            end_ts = self.net_investment_records[0].timestamp
            start_ts = self.net_investment_records[-1].timestamp

        oldest_investment = self.net_investment_records[-1]
        opening_cash = oldest_investment.addition - oldest_investment.withdrawal

        base_record = NetAssetValueRow(
            timestamp=start_ts,
            addition=oldest_investment.addition,
            withdrawal=oldest_investment.withdrawal,
            net_investment_amount=opening_cash,
            units_bought=Decimal(0),
            balance_units=opening_cash / Decimal(100),
            units_sold=Decimal(0),
            realised=Decimal(0),
            unrealised=Decimal(0),
        )
        result.append(base_record)

        # --- Day-by-day forward fill -------------------------------------
        gains_index = 0
        net_cash_index = 1  # index 0 already consumed as "oldest" above
        n_gains = len(self.gains)
        n_investments = len(self.net_investment_records)

        index = 1
        while True:
            next_ts = start_ts + timedelta(days=index)
            if next_ts > end_ts:
                break

            prev_row = result[-1]

            # Bounds-check before indexing into gains / investments.
            if gains_index < n_gains and self.gains[gains_index].timestamp == next_ts:
                gain_ref = self.gains[gains_index]
                realised = gain_ref.realised
                unrealised = gain_ref.unrealised
                gains_index += 1
            else:
                realised = prev_row.realised
                unrealised = prev_row.unrealised

            if (
                net_cash_index < n_investments
                and self.net_investment_records[net_cash_index].timestamp == next_ts
            ):
                net_investment_ref = self.net_investment_records[net_cash_index]
                addition = net_investment_ref.addition
                withdrawal = net_investment_ref.withdrawal
                net_investment_amount = (
                    prev_row.net_investment_amount
                    + net_investment_ref.addition
                    - net_investment_ref.withdrawal
                )
                net_cash_index += 1
            else:
                addition = Decimal(0)
                withdrawal = Decimal(0)
                net_investment_amount = prev_row.net_investment_amount

            if prev_row.nav == 0:
                units_bought = Decimal(0)
                units_sold = Decimal(0)
            else:
                units_bought = addition / prev_row.nav
                units_sold = withdrawal / prev_row.nav

            balance_units = prev_row.balance_units + units_bought - units_sold

            # Single-shot construction: frozen dataclasses can't be mutated
            # after __init__, so every field is computed above and passed
            # in together. current_value/nav stay derived properties.
            row = NetAssetValueRow(
                timestamp=next_ts,
                addition=addition,
                withdrawal=withdrawal,
                net_investment_amount=net_investment_amount,
                units_bought=units_bought,
                units_sold=units_sold,
                balance_units=balance_units,
                realised=realised,
                unrealised=unrealised,
            )

            result.append(row)
            index += 1

        return result


@dataclass(frozen=True, slots=True)
class TradeRecord:
    transaction_type: TransactionType
    timestamp: datetime.datetime
    ticker: str
    quantity: int
    price: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "price", to_decimal(self.price))

    def asdict(self) -> dict[str, Any]:
        return {
            "TransactionType": self.transaction_type.value,
            "Date": self.timestamp.isoformat(),
            "Ticker": self.ticker,
            "Quantity": self.quantity,
            "Price": self.price,
        }


@dataclass(frozen=True, slots=True)
class TradeBalance:
    ticker: str
    balance_quantity: int
    average_price: Decimal
    realised_gains: Decimal
    quantity_sold: int
    average_sell_price: Decimal
    average_buy_price: Decimal
    trades: list[TradeRecord]

    def __post_init__(self) -> None:
        object.__setattr__(self, "average_price", to_decimal(self.average_price))
        object.__setattr__(self, "realised_gains", to_decimal(self.realised_gains))
        object.__setattr__(
            self, "average_sell_price", to_decimal(self.average_sell_price)
        )
        object.__setattr__(
            self, "average_buy_price", to_decimal(self.average_buy_price)
        )

    def asdict(self) -> dict[str, Any]:
        return {
            "Ticker": self.ticker,
            "BalanceQuantity": self.balance_quantity,
            "AveragePrice": self.average_price,
            "RealisedGains": self.realised_gains,
            "QuantitySold": self.quantity_sold,
            "AverageSellPrice": self.average_sell_price,
            "AverageBuyPrice": self.average_buy_price,
            "Trades": [trade.asdict() for trade in self.trades],
        }
