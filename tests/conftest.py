import datetime
from decimal import Decimal

import pytest

from portfolio_actions import (
    Gain,
    NetInvestment,
    StrategyAsset,
    StrategyWeight,
    StrategyWeights,
    TradeRecord,
    TransactionType,
)


@pytest.fixture
def sample_trades():
    return [
        TradeRecord(
            transaction_type=TransactionType.BUY,
            timestamp=datetime.datetime(2024, 1, 1, 10, 0),
            ticker="RELIANCE",
            quantity=10,
            price=Decimal("2500.0"),
        ),
        TradeRecord(
            transaction_type=TransactionType.BUY,
            timestamp=datetime.datetime(2024, 1, 2, 10, 0),
            ticker="RELIANCE",
            quantity=5,
            price=Decimal("2600.0"),
        ),
        TradeRecord(
            transaction_type=TransactionType.SELL,
            timestamp=datetime.datetime(2024, 1, 3, 10, 0),
            ticker="RELIANCE",
            quantity=7,
            price=Decimal("2700.0"),
        ),
    ]


@pytest.fixture
def sample_assets():
    return [
        StrategyAsset(
            ticker="RELIANCE", quantity=10, last_trade_price=Decimal("2500.0")
        ),
        StrategyAsset(ticker="TCS", quantity=5, last_trade_price=Decimal("3500.0")),
    ]


@pytest.fixture
def sample_broker_quantities():
    return {"RELIANCE": 10, "TCS": 5, "CASH": 0}


@pytest.fixture
def sample_weights():
    return StrategyWeights(
        weights=[
            StrategyWeight(ticker="RELIANCE", weight=Decimal("0.6")),
            StrategyWeight(ticker="TCS", weight=Decimal("0.4")),
        ],
        minimum_investment=Decimal("10000.0"),
    )


@pytest.fixture
def net_investment_records():
    return [
        NetInvestment(
            timestamp=datetime.datetime(2024, 2, 1),
            addition=Decimal("0.0"),
            withdrawal=Decimal("30000.0"),
        ),
        NetInvestment(
            timestamp=datetime.datetime(2024, 1, 15),
            addition=Decimal("50000.0"),
            withdrawal=Decimal("0.0"),
        ),
        NetInvestment(
            timestamp=datetime.datetime(2024, 1, 1),
            addition=Decimal("100000.0"),
            withdrawal=Decimal("0.0"),
        ),
    ]


@pytest.fixture
def sample_gains():
    return [
        Gain(
            timestamp=datetime.datetime(2024, 2, 1),
            realised=Decimal("2000.0"),
            unrealised=Decimal("3000.0"),
        ),
        Gain(
            timestamp=datetime.datetime(2024, 1, 15),
            realised=Decimal("2000.0"),
            unrealised=Decimal("7000.0"),
        ),
        Gain(
            timestamp=datetime.datetime(2024, 1, 1),
            realised=Decimal("0.0"),
            unrealised=Decimal("5000.0"),
        ),
    ]
