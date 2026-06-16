from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel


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
