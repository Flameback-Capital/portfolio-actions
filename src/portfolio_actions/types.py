import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any


def to_decimal(value: Decimal | float | int) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _require_str(name: str, value: Any) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str, got {type(value).__name__}")


def _require_int(name: str, value: Any) -> None:
    # bool is a subclass of int; reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite int")


def _require_instance(name: str, value: Any, expected: type) -> None:
    if not isinstance(value, expected):
        raise TypeError(
            f"{name} must be a {expected.__name__}, got {type(value).__name__}"
        )


def _require_decimal(name: str, value: Any) -> None:
    if not isinstance(value, Decimal):
        raise TypeError(
            f"{name} must be a Decimal, float or int, got {type(value).__name__}"
        )
    if not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal")


def _require_list_of(name: str, values: Any, expected: type) -> None:
    if not isinstance(values, list):
        raise TypeError(f"{name} must be a list, got {type(values).__name__}")
    for item in values:
        if not isinstance(item, expected):
            raise TypeError(
                f"{name} elements must be {expected.__name__}, "
                f"got {type(item).__name__}"
            )


def _require_non_negative(name: str, value: Decimal | int) -> None:
    if value < 0:
        raise ValueError(f"{name} must be non-negative, got {value!r}")


def _require_positive(name: str, value: Decimal | int) -> None:
    if value <= 0:
        raise ValueError(f"{name} must be positive, got {value!r}")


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
        _require_str("ticker", self.ticker)
        _require_int("quantity", self.quantity)
        _require_non_negative("quantity", self.quantity)
        _require_decimal("last_trade_price", self.last_trade_price)
        _require_non_negative("last_trade_price", self.last_trade_price)

    @property
    def value(self) -> Decimal:
        return self.quantity * self.last_trade_price


@dataclass(slots=True, frozen=True)
class ReconciliationRecord:
    ticker: str
    book_quantity: int
    broker_quantity: int

    def __post_init__(self) -> None:
        _require_str("ticker", self.ticker)
        _require_int("book_quantity", self.book_quantity)
        _require_non_negative("book_quantity", self.book_quantity)
        _require_int("broker_quantity", self.broker_quantity)
        _require_non_negative("broker_quantity", self.broker_quantity)

    @property
    def missing_quantity(self) -> int:
        return max(0, self.book_quantity - self.broker_quantity)

    def asdict(self) -> dict[str, Any]:
        return {
            "Ticker": self.ticker,
            "BookQuantity": self.book_quantity,
            "BrokerQuantity": self.broker_quantity,
            "MissingQuantity": self.missing_quantity,
        }


@dataclass(slots=True, frozen=True)
class StrategyReconciliation:
    records: list[ReconciliationRecord]

    def __post_init__(self) -> None:
        _require_list_of("records", self.records, ReconciliationRecord)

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
        _require_str("ticker", self.ticker)
        _require_decimal("weight", self.weight)
        _require_positive("weight", self.weight)
        if self.weight > 1:
            raise ValueError(f"weight must be <= 1, got {self.weight!r}")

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
        _require_list_of("weights", self.weights, StrategyWeight)
        if not self.weights:
            raise ValueError("weights must not be empty")
        _require_decimal("minimum_investment", self.minimum_investment)
        _require_non_negative("minimum_investment", self.minimum_investment)
        total = sum((weight.weight for weight in self.weights), Decimal(0))
        if abs(total - 1) > Decimal("0.000001"):
            raise ValueError(f"weights must sum to 1, got {total!r}")

    def asdict(self) -> dict[str, Any]:
        return {"Weights": [weight.asdict() for weight in self.weights]}


@dataclass(slots=True, frozen=True)
class StrategyActionResultRecord:
    ticker: str
    pre_money_quantity: int = 0
    post_money_quantity: int = 0
    last_trade_price: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        _require_str("ticker", self.ticker)
        _require_int("pre_money_quantity", self.pre_money_quantity)
        _require_non_negative("pre_money_quantity", self.pre_money_quantity)
        _require_int("post_money_quantity", self.post_money_quantity)
        _require_non_negative("post_money_quantity", self.post_money_quantity)
        _require_decimal("last_trade_price", self.last_trade_price)
        _require_non_negative("last_trade_price", self.last_trade_price)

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

    def asdict(self) -> dict[str, Any]:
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
        _require_list_of("records", self.records, StrategyActionResultRecord)
        _require_decimal("amount_offset", self.amount_offset)

    @property
    def needs_execution(self) -> bool:
        return len(self.records) > 0

    @property
    def value(self) -> Decimal:
        return sum((record.value for record in self.records), Decimal(0))

    def asdict(self) -> dict[str, Any]:
        return {
            "Records": [record.asdict() for record in self.records],
            "Value": self.value,
            "AmountOffset": self.amount_offset,
        }


@dataclass(slots=True, frozen=True)
class NetInvestment:
    timestamp: datetime
    addition: Decimal
    withdrawal: Decimal

    def __post_init__(self) -> None:
        _require_instance("timestamp", self.timestamp, datetime)
        _require_decimal("addition", self.addition)
        _require_non_negative("addition", self.addition)
        _require_decimal("withdrawal", self.withdrawal)
        _require_non_negative("withdrawal", self.withdrawal)

    def asdict(self) -> dict[str, float | Decimal]:
        return {
            "Timestamp": self.timestamp.timestamp(),
            "Addition": self.addition,
            "Withdrawal": self.withdrawal,
        }


@dataclass(slots=True, frozen=True)
class Gain:
    timestamp: datetime
    realised: Decimal
    unrealised: Decimal

    def __post_init__(self) -> None:
        _require_instance("timestamp", self.timestamp, datetime)
        _require_decimal("realised", self.realised)
        _require_decimal("unrealised", self.unrealised)

    def asdict(self) -> dict[str, float | Decimal]:
        return {
            "Timestamp": self.timestamp.timestamp(),
            "Realised": self.realised,
            "Unrealised": self.unrealised,
        }


@dataclass(slots=True, frozen=True)
class NetAssetValueRow:
    timestamp: datetime
    addition: Decimal
    withdrawal: Decimal
    net_investment_amount: Decimal
    units_bought: Decimal
    units_sold: Decimal
    balance_units: Decimal
    realised: Decimal
    unrealised: Decimal

    def __post_init__(self) -> None:
        _require_instance("timestamp", self.timestamp, datetime)
        # Cash flows and traded units are direction-free magnitudes.
        for name in ("addition", "withdrawal", "units_bought", "units_sold"):
            _require_decimal(name, getattr(self, name))
            _require_non_negative(name, getattr(self, name))
        for name in (
            "net_investment_amount",
            "balance_units",
            "realised",
            "unrealised",
        ):
            _require_decimal(name, getattr(self, name))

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

    def __post_init__(self) -> None:
        _require_list_of(
            "net_investment_records", self.net_investment_records, NetInvestment
        )
        _require_list_of("gains", self.gains, Gain)

    def compute(self) -> list[NetAssetValueRow]:
        result: list[NetAssetValueRow] = []
        if not self.net_investment_records:
            return result

        # The public contract is descending (newest first); sort defensively so
        # the walk below is chronological regardless of the caller's ordering.
        investments = sorted(
            self.net_investment_records, key=lambda record: record.timestamp
        )
        gains = sorted(self.gains, key=lambda gain: gain.timestamp)

        oldest_investment = investments[0]
        start_ts = oldest_investment.timestamp
        end_ts = investments[-1].timestamp
        if gains:
            end_ts = max(end_ts, gains[-1].timestamp)

        opening_cash = oldest_investment.addition - oldest_investment.withdrawal

        # Index the events by date so the walk applies every one exactly once,
        # on its own date, in chronological order. The oldest investment is
        # already represented by the base row, so it is excluded here.
        gains_by_date = {gain.timestamp: gain for gain in gains}
        investments_by_date = {record.timestamp: record for record in investments[1:]}

        # Any gain on or before the opening day seeds the base row; later gains
        # are applied as the walk reaches their date and carried forward.
        opening_gain: Gain | None = None
        for gain in gains:
            if gain.timestamp <= start_ts:
                opening_gain = gain
            else:
                break

        base_record = NetAssetValueRow(
            timestamp=start_ts,
            addition=oldest_investment.addition,
            withdrawal=oldest_investment.withdrawal,
            net_investment_amount=opening_cash,
            units_bought=Decimal(0),
            balance_units=opening_cash / Decimal(100),
            units_sold=Decimal(0),
            realised=opening_gain.realised if opening_gain else Decimal(0),
            unrealised=opening_gain.unrealised if opening_gain else Decimal(0),
        )
        result.append(base_record)

        index = 1
        while True:
            next_ts = start_ts + timedelta(days=index)
            if next_ts > end_ts:
                break

            prev_row = result[-1]

            gain_ref = gains_by_date.get(next_ts)
            if gain_ref is not None:
                realised = gain_ref.realised
                unrealised = gain_ref.unrealised
            else:
                realised = prev_row.realised
                unrealised = prev_row.unrealised

            investment_ref = investments_by_date.get(next_ts)
            if investment_ref is not None:
                addition = investment_ref.addition
                withdrawal = investment_ref.withdrawal
                net_investment_amount = (
                    prev_row.net_investment_amount + addition - withdrawal
                )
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
    timestamp: datetime
    ticker: str
    quantity: int
    price: Decimal

    def __post_init__(self) -> None:
        _require_instance("transaction_type", self.transaction_type, TransactionType)
        _require_instance("timestamp", self.timestamp, datetime)
        _require_str("ticker", self.ticker)
        _require_int("quantity", self.quantity)
        _require_positive("quantity", self.quantity)
        _require_decimal("price", self.price)
        _require_non_negative("price", self.price)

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
        _require_str("ticker", self.ticker)
        _require_int("balance_quantity", self.balance_quantity)
        _require_int("quantity_sold", self.quantity_sold)
        _require_non_negative("quantity_sold", self.quantity_sold)
        # ``balance_quantity`` is signed: a net short position is negative.
        for name in ("average_price", "average_sell_price", "average_buy_price"):
            value = getattr(self, name)
            _require_decimal(name, value)
            _require_non_negative(name, value)
        _require_decimal("realised_gains", self.realised_gains)
        _require_list_of("trades", self.trades, TradeRecord)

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


@dataclass(frozen=True, slots=True)
class DeltaValue:
    quantity: int
    ltp: Decimal

    def __post_init__(self) -> None:
        _require_int("quantity", self.quantity)
        _require_decimal("ltp", self.ltp)

    @property
    def value(self) -> Decimal:
        return self.quantity * self.ltp
