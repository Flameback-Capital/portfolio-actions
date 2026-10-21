"""Shared fixtures and factories for the portfolio_actions test suite.

Test modules are organised by source module:

* ``test_types.py`` -> ``portfolio_actions.types``
* ``test_main.py``  -> ``portfolio_actions.main``

Only genuinely shared builders live here. Scenario data used by a single
module stays in that module.
"""

import datetime
from decimal import Decimal

import pytest

from portfolio_actions import (
    Gain,
    NetInvestment,
    StrategyAction,
    StrategyActionType,
    StrategyAsset,
    StrategyWeight,
    StrategyWeights,
)

# ---------------------------------------------------------------------------
# Price universes
# ---------------------------------------------------------------------------

# "Stock" universe used by the INITIAL_INVESTMENT / ADD_FUNDS /
# WITHDRAW_FUNDS / REBALANCE / LIQUIDATE scenarios.
STOCK_PRICES: dict[str, Decimal] = {
    "TCS": Decimal("3500.0"),
    "INFY": Decimal("1800.0"),
    "RELIANCE": Decimal("2500.0"),
    "HDFCBANK": Decimal("1700.0"),
    "ICICIBANK": Decimal("1400.0"),
    "ITC": Decimal("500.0"),
    "IBM": Decimal("899.0"),
    "CASH": Decimal("1.0"),
}

# "ETF" universe used by the REPAIR scenarios.
ETF_PRICES: dict[str, Decimal] = {
    "NIFTYBEES": Decimal("266.78"),
    "MID150BEES": Decimal("236.47"),
    "LIQUIDCASE": Decimal("116.04"),
    "ALPHA": Decimal("53.36"),
    "CASH": Decimal("1.0"),
}

# The book held across the shared stock scenarios. CASH_PARKED is the cash
# parked by the canonical 100000 INITIAL_INVESTMENT run.
STOCK_BOOK: dict[str, int] = {
    "TCS": 7,
    "INFY": 11,
    "RELIANCE": 7,
    "HDFCBANK": 8,
    "ICICIBANK": 7,
    "ITC": 19,
}
CASH_PARKED = 5273

# Target weights: 25/20/20/15/10/10 over the six stock tickers.
STOCK_WEIGHTS = [
    ("TCS", "0.25"),
    ("INFY", "0.20"),
    ("RELIANCE", "0.20"),
    ("HDFCBANK", "0.15"),
    ("ICICIBANK", "0.10"),
    ("ITC", "0.10"),
]

# Rebalanced weights: 10/10/15/20/25/20.
REBALANCED_WEIGHTS = [
    ("TCS", "0.10"),
    ("INFY", "0.10"),
    ("RELIANCE", "0.15"),
    ("HDFCBANK", "0.20"),
    ("ICICIBANK", "0.25"),
    ("ITC", "0.20"),
]

ETF_WEIGHTS = [
    ("NIFTYBEES", "0.4"),
    ("MID150BEES", "0.2"),
    ("LIQUIDCASE", "0.2"),
    ("ALPHA", "0.2"),
]


def _weights(pairs: list[tuple[str, str]], minimum_investment: str) -> StrategyWeights:
    return StrategyWeights(
        weights=[
            StrategyWeight(ticker=ticker, weight=Decimal(weight))
            for ticker, weight in pairs
        ],
        minimum_investment=Decimal(minimum_investment),
    )


def _stock_weights() -> StrategyWeights:
    return _weights(STOCK_WEIGHTS, "25000.00")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def stock_prices() -> dict[str, Decimal]:
    return dict(STOCK_PRICES)


@pytest.fixture
def etf_prices() -> dict[str, Decimal]:
    return dict(ETF_PRICES)


@pytest.fixture
def rebalanced_weights() -> StrategyWeights:
    return _weights(REBALANCED_WEIGHTS, "25000")


@pytest.fixture
def etf_weights() -> StrategyWeights:
    return _weights(ETF_WEIGHTS, "25000.00")


@pytest.fixture
def stock_assets(stock_prices: dict[str, Decimal]) -> list[StrategyAsset]:
    """The shared six-ticker book priced at ``stock_prices``."""
    return [
        StrategyAsset(
            ticker=ticker, quantity=qty, last_trade_price=stock_prices[ticker]
        )
        for ticker, qty in STOCK_BOOK.items()
    ]


@pytest.fixture
def stock_broker() -> dict[str, int]:
    """Broker quantities matching ``stock_assets`` plus parked cash."""
    return {**STOCK_BOOK, "CASH": CASH_PARKED}


@pytest.fixture
def make_action():
    """Factory building a ``StrategyAction`` over the stock universe by default.

    Every argument is overridable; ``opening_assets``/``broker_quantities``/
    ``prices_dict`` are copied so a test cannot mutate shared fixtures.
    """

    def _make(
        action_type: StrategyActionType = StrategyActionType.ADD_FUNDS,
        *,
        amount: Decimal = Decimal(0),
        cash_balance: Decimal = Decimal(0),
        opening_assets: list[StrategyAsset] | None = None,
        broker_quantities: dict[str, int] | None = None,
        weights_data: StrategyWeights | None = None,
        prices_dict: dict[str, Decimal] | None = None,
        cash_parking_ticker: str = "CASH",
        slippage_rate: Decimal = Decimal("0.005"),
    ) -> StrategyAction:
        return StrategyAction(
            opening_assets=list(opening_assets or []),
            broker_quantities=dict(broker_quantities or {}),
            prices_dict=dict(prices_dict if prices_dict is not None else STOCK_PRICES),
            action_type=action_type,
            amount=amount,
            cash_balance=cash_balance,
            weights_data=weights_data if weights_data is not None else _stock_weights(),
            cash_parking_ticker=cash_parking_ticker,
            slippage_rate=slippage_rate,
        )

    return _make


# ---------------------------------------------------------------------------
# NetAssetValue scenario data (descending, newest first — see test_types.py)
# ---------------------------------------------------------------------------


@pytest.fixture
def net_investment_records() -> list[NetInvestment]:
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
def sample_gains() -> list[Gain]:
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
