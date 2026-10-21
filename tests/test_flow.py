from decimal import Decimal

import pytest

from portfolio_actions import (
    StrategyAction,
    StrategyActionType,
    StrategyAsset,
    StrategyWeight,
    StrategyWeights,
)

PRICES = {
    "TCS": Decimal("3500.0"),
    "INFY": Decimal("1800.0"),
    "RELIANCE": Decimal("2500.0"),
    "HDFCBANK": Decimal("1700.0"),
    "ICICIBANK": Decimal("1400.0"),
    "ITC": Decimal("500.0"),
    "CASH": Decimal("1.0"),
    "IBM": Decimal("899.0"),
}


def make_weights() -> StrategyWeights:
    return StrategyWeights(
        weights=[
            StrategyWeight(ticker="TCS", weight=Decimal("0.25")),
            StrategyWeight(ticker="INFY", weight=Decimal("0.20")),
            StrategyWeight(ticker="RELIANCE", weight=Decimal("0.20")),
            StrategyWeight(ticker="HDFCBANK", weight=Decimal("0.15")),
            StrategyWeight(ticker="ICICIBANK", weight=Decimal("0.10")),
            StrategyWeight(ticker="ITC", weight=Decimal("0.10")),
        ],
        minimum_investment=Decimal("25000.00"),
    )


def make_action(
    action_type: StrategyActionType,
    amount: Decimal = Decimal(0),
    cash_balance: Decimal = Decimal(0),
    opening_assets: list[StrategyAsset] | None = None,
    broker_quantities: dict[str, int] | None = None,
    weights_data: StrategyWeights | None = None,
) -> StrategyAction:
    if weights_data is None:
        weights_data = make_weights()
    return StrategyAction(
        opening_assets=opening_assets or [],
        broker_quantities=broker_quantities or {},
        prices_dict=PRICES,
        action_type=action_type,
        amount=amount,
        cash_balance=cash_balance,
        weights_data=weights_data,
        cash_parking_ticker="CASH",
        slippage_rate=Decimal("0.005"),
    )


def print_result(action, result):
    print("\n========== ORDERS ==========")
    for r in result.records:
        print(
            f"{r.transaction_type.upper():<4} {r.ticker:<10} "
            f"order={r.order_quantity:<6} price={r.last_trade_price:<7} value={r.value}"
        )
    print("TOTAL ORDER VALUE :", result.value)
    print("LEFT OVER (offset):", result.amount_offset)

    parked_before = action.cash_parking_ticker_qty
    parked_order = sum(
        r.order_quantity
        for r in result.records
        if r.ticker == action.cash_parking_ticker
    )
    print("\n========== PARKED CASH ==========")
    print("BEFORE :", parked_before, "units")
    print("ORDER  :", parked_order, "units")
    print("AFTER  :", parked_before + parked_order, "units")


def print_withdraw(action, result):
    parked = action.cash_parking_ticker
    sold = {}
    for r in result.records:
        sold[r.ticker] = sold.get(r.ticker, 0) - r.order_quantity

    cash_used = min(action.cash_balance, action.amount)
    parked_had = action.cash_parking_ticker_qty
    parked_sold = sold.pop(parked, 0)
    parked_value = parked_sold * action.cash_parking_ticker_price
    stock_value = sum(qty * action.prices_dict[t] for t, qty in sold.items())
    total = cash_used + parked_value + stock_value

    print(f"\n========== WITHDRAW {action.amount} ==========")
    print(
        f"1. CASH BALANCE : had {action.cash_balance}  used {cash_used}  left {action.cash_balance - cash_used}"
    )
    print(
        f"2. PARKED CASH  : had {parked_had}  sold {parked_sold}  left {parked_had - parked_sold}  (= {parked_value})"
    )
    print("3. STOCKS SOLD  :", "none" if not sold else "")
    for ticker, qty in sold.items():
        print(
            f"     {ticker:<10} {qty} x {action.prices_dict[ticker]} = {qty * action.prices_dict[ticker]}"
        )
    print(f"   stocks total = {stock_value}")
    print(f"TOTAL          : {total}  (extra {total - action.amount})")


# ------test--------
def test_asset_value():
    asset = StrategyAsset(ticker="TCS", quantity=2, last_trade_price=Decimal("3500.0"))
    assert asset.value == Decimal("7000.0")


def test_weight_are_stored():
    weights = make_weights()
    assert len(weights.weights) == 6
    assert weights.weights[0].ticker == "TCS"
    assert weights.weights[2].weight == Decimal("0.20")


# ------ initial investment


def test_initial_invesment():

    action = make_action(
        StrategyActionType.INITIAL_INVESTMENT, amount=Decimal("100000.0")
    )
    assert action.amount == Decimal(100000)
    assert action.prices_dict["TCS"] == Decimal(3500)
    assert action.portfolio_value == Decimal(0)
    result = action.get_optimal_portfolio()
    print_result(action, result)
    orders = {r.ticker: r.order_quantity for r in result.records}
    assert orders == {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }
    assert result.amount_offset == Decimal(27)


def test_initial_invesment_order():

    action = make_action(
        StrategyActionType.INITIAL_INVESTMENT, amount=Decimal("100000.0")
    )
    assert action.amount == Decimal(100000)
    assert action.prices_dict["TCS"] == Decimal(3500)
    assert action.portfolio_value == Decimal(0)
    result = action.get_optimal_portfolio()
    orders = {r.ticker: r.order_quantity for r in result.records}
    assert orders == {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }
    assert result.amount_offset == Decimal(27)


def test_initial_reinvesment_order():
    action = make_action(
        StrategyActionType.INITIAL_INVESTMENT,
        amount=Decimal("100000.0"),
        opening_assets=[
            StrategyAsset(ticker="TCS", quantity=2, last_trade_price=Decimal(3500))
        ],
    )

    with pytest.raises(ValueError):
        action.get_optimal_portfolio()


# ----Add fund----


def test_add_fund():
    owned = {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }

    action = make_action(
        StrategyActionType.ADD_FUNDS,
        amount=Decimal("50000.0"),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
    )

    result = action.get_optimal_portfolio()
    print_result(action, result)
    orders = {r.ticker: r.order_quantity for r in result.records}
    assert orders == {
        "TCS": 3,
        "INFY": 5,
        "RELIANCE": 3,
        "HDFCBANK": 4,
        "ICICIBANK": 3,
        "ITC": 9,
        "CASH": 7462,
    }
    assert result.amount_offset == Decimal(38)


def test_add_fund_small_amount():

    owned = {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }

    action = make_action(
        StrategyActionType.ADD_FUNDS,
        amount=Decimal(5250),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
    )

    result = action.get_optimal_portfolio()
    print_result(action, result)
    orders = {r.ticker: r.order_quantity for r in result.records}
    assert orders == {"ITC": 1, "CASH": 4726}
    assert result.amount_offset == Decimal(24)


def test_add_fund_in_zero():
    owned = {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }

    action = make_action(
        StrategyActionType.ADD_FUNDS,
        amount=Decimal(0),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
    )

    with pytest.raises(ValueError, match="amount must be positive"):
        action.get_optimal_portfolio()


def test_add_fund_in_minus():
    owned = {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }

    action = make_action(
        StrategyActionType.ADD_FUNDS,
        amount=Decimal(-100000),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
    )

    with pytest.raises(ValueError, match="amount must be positive"):
        action.get_optimal_portfolio()


# -----withdraw funds------


def test_withdraw_fund():

    owned = {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }
    action = make_action(
        StrategyActionType.WITHDRAW_FUNDS,
        amount=Decimal(65000),
        cash_balance=Decimal(2000),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
    )

    result = action.get_optimal_portfolio()
    print_withdraw(action, result)
    sold = {r.ticker: -r.order_quantity for r in result.records}
    assert sold["CASH"] <= 5273  # never sell more parked cash than we have


def test_withdraw_fund_minus_or_zero():
    owned = {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }
    action = make_action(
        StrategyActionType.WITHDRAW_FUNDS,
        amount=Decimal(-1),
        cash_balance=Decimal(2000),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
    )

    with pytest.raises(ValueError):
        action.get_optimal_portfolio()


def test_withdraw_fund_low_amount():
    owned = {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }
    action = make_action(
        StrategyActionType.WITHDRAW_FUNDS,
        amount=Decimal(3000),
        cash_balance=Decimal(2000),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
    )

    result = action.get_optimal_portfolio()
    print_withdraw(action, result)


def test_withdraw_fund_over_mininvestmet():
    owned = {
        "TCS": 7,
        "INFY": 11,
        "RELIANCE": 7,
        "HDFCBANK": 8,
        "ICICIBANK": 7,
        "ITC": 19,
        "CASH": 5273,
    }
    action = make_action(
        StrategyActionType.WITHDRAW_FUNDS,
        amount=Decimal(80000),
        cash_balance=Decimal(2000),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
    )
    if ValueError:
        with pytest.raises(ValueError, match="minimum"):
            action.get_optimal_portfolio()


# ----rebalance----
owned = {"TCS": 7, "INFY": 11, "RELIANCE": 7, "HDFCBANK": 8, "ICICIBANK": 7, "ITC": 19}


def new_weights():
    return StrategyWeights(
        weights=[
            StrategyWeight(ticker="TCS", weight=Decimal("0.10")),
            StrategyWeight(ticker="INFY", weight=Decimal("0.10")),
            StrategyWeight(ticker="RELIANCE", weight=Decimal("0.15")),
            StrategyWeight(ticker="HDFCBANK", weight=Decimal("0.20")),
            StrategyWeight(ticker="ICICIBANK", weight=Decimal("0.25")),
            StrategyWeight(ticker="ITC", weight=Decimal("0.20")),
        ],
        minimum_investment=Decimal(25000),
    )


def test_rebalance():

    action = make_action(
        StrategyActionType.REBALANCE,
        cash_balance=Decimal(2000),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
    )

    result = action.get_optimal_portfolio()
    print_result(action, result)

    orders = {r.ticker: r.order_quantity for r in result.records if r.ticker != "CASH"}
    assert orders == {"RELIANCE": 1, "ITC": 1}


def test_rebalance_with_new_weights():
    action = make_action(
        StrategyActionType.REBALANCE,
        cash_balance=Decimal(2000),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
        weights_data=new_weights(),
    )

    result = action.get_optimal_portfolio()
    print_result(action, result)


def test_rebalance_drop_itc_from_plan():

    weights = StrategyWeights(
        weights=[
            StrategyWeight(ticker="TCS", weight=Decimal("0.25")),
            StrategyWeight(ticker="INFY", weight=Decimal("0.20")),
            StrategyWeight(ticker="RELIANCE", weight=Decimal("0.25")),
            StrategyWeight(ticker="HDFCBANK", weight=Decimal("0.15")),
            StrategyWeight(ticker="ICICIBANK", weight=Decimal("0.15")),
        ],
        minimum_investment=Decimal(25000),
    )
    action = make_action(
        StrategyActionType.REBALANCE,
        cash_balance=Decimal(2000),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
        weights_data=weights,
    )

    result = action.get_optimal_portfolio()
    print_result(action, result)

    orders = {r.ticker: r.order_quantity for r in result.records}
    assert orders == {"ITC": -19, "RELIANCE": 3, "ICICIBANK": 3, "CASH": -202}
    assert result.amount_offset == Decimal(2)


def test_rebalance_drop_itc_from_that_bought_ibm():
    weights = StrategyWeights(
        weights=[
            StrategyWeight(ticker="IBM", weight=Decimal("0.15")),
            StrategyWeight(ticker="TCS", weight=Decimal("0.15")),
            StrategyWeight(ticker="INFY", weight=Decimal("0.20")),
            StrategyWeight(ticker="RELIANCE", weight=Decimal("0.20")),
            StrategyWeight(ticker="HDFCBANK", weight=Decimal("0.15")),
            StrategyWeight(ticker="ICICIBANK", weight=Decimal("0.15")),
        ],
        minimum_investment=Decimal(25000),
    )
    action = make_action(
        StrategyActionType.REBALANCE,
        cash_balance=Decimal(2000),
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in owned.items()
        ],
        broker_quantities={**owned, "CASH": 5273},
        weights_data=weights,
    )

    result = action.get_optimal_portfolio()
    print_result(action, result)


# -----liqudate------


def test_liqudate_funds():
    action = make_action(
        StrategyActionType.LIQUIDATE,
        cash_balance=Decimal(2000),
        broker_quantities={**owned, "CASH": 5273},
    )
    result = action.get_optimal_portfolio()
    print_result(action, result)


# ---repair-----


BOOK = {"TCS": 7, "INFY": 11, "RELIANCE": 7, "HDFCBANK": 8, "ICICIBANK": 7, "ITC": 19}


def make_repair(broker, cash_balance: Decimal = Decimal(2000)):
    return make_action(
        StrategyActionType.REPAIR,
        cash_balance=cash_balance,
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICES[t])
            for t, q in BOOK.items()
        ],
        broker_quantities=broker,
    )



  
PRICE = {
    "NIFTYBEES": Decimal("266.78"),
    "MID150BEES": Decimal("236.47"),
    "LIQUIDCASE": Decimal("116.04"),
    "ALPHA": Decimal("53.36"),
    "CASH": Decimal("1.0"),
}

def make_weight() -> StrategyWeights:
    return StrategyWeights(
        weights=[
            StrategyWeight(ticker="NIFTYBEES", weight=Decimal("0.4")),
            StrategyWeight(ticker="MID150BEES", weight=Decimal("0.2")),
            StrategyWeight(ticker="LIQUIDCASE", weight=Decimal("0.2")),
            StrategyWeight(ticker="ALPHA", weight=Decimal("0.2")),
        ],
        minimum_investment=Decimal("25000.00"),
    )

def make_actions(
    action_type: StrategyActionType,
    amount: Decimal = Decimal(0),
    cash_balance: Decimal = Decimal(0),
    opening_assets: list[StrategyAsset] | None = None,
    broker_quantities: dict[str, int] | None = None,
    weights_data: StrategyWeights | None = None,
) -> StrategyAction:
    if weights_data is None:
        weights_data = make_weight()
    return StrategyAction(
        opening_assets=opening_assets or [],
        broker_quantities=broker_quantities or {},
        prices_dict=PRICES,
        action_type=action_type,
        amount=amount,
        cash_balance=cash_balance,
        weights_data=weights_data,
        cash_parking_ticker="CASH",
        slippage_rate=Decimal("0.005"),
    )


def test_repair_funds():
    book = {
        "NIFTYBEES": 149,
        "MID150BEES": 84,
        "LIQUIDCASE": 171,
        "ALPHA": 372,
        "CASH": 690,
    }
    broker = {}
    action = make_actions(
        StrategyActionType.REPAIR,
        opening_assets=[
            StrategyAsset(ticker=t, quantity=q, last_trade_price=PRICE[t])
            for t, q in book.items()
        ],
        broker_quantities=broker,
    )

    result = action.get_optimal_portfolio()
    print_result(action, result)
    


