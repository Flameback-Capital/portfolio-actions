"""Paper-trading engine: runs the real SDK and books fills into the cash ledger.

No broker is involved. The book is the broker, every order fills at the given
LTP, and the cash balance is always the sum of the ledger.
"""

import csv
import io
import math
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from src import (
    StrategyAction,
    StrategyActionResult,
    StrategyActionResultRecord,
    StrategyActionType,
    StrategyAsset,
    StrategyWeight,
    StrategyWeights,
    TradeBalance,
    TradeRecord,
    TransactionType,
    generate_trade_balances,
)

from .store import Portfolio, Store

AMOUNT_ACTIONS = {
    StrategyActionType.INITIAL_INVESTMENT,
    StrategyActionType.ADD_FUNDS,
    StrategyActionType.WITHDRAW_FUNDS,
}
DEPOSIT_ACTIONS = {StrategyActionType.INITIAL_INVESTMENT, StrategyActionType.ADD_FUNDS}
# every sell in these actions is paid out to the client, as in production
PAYOUT_ACTIONS = {StrategyActionType.WITHDRAW_FUNDS, StrategyActionType.LIQUIDATE}

# ledger tags and signs, as in production (UserStrategyFunding)
ADD_CASH = "ADD_CASH"  # + deposit
SHORT_TRADE = "SHORT_TRADE"  # + sell fill
WITHDRAW_CASH = "WITHDRAW_CASH"  # - paid to the client
LONG_TRADE = "LONG_TRADE"  # - buy fill
REPAIR_WITHDRAW_CASH = "REPAIR_WITHDRAW_CASH"  # - repair payout
LEDGER_TAGS = (ADD_CASH, SHORT_TRADE, WITHDRAW_CASH, LONG_TRADE, REPAIR_WITHDRAW_CASH)

PERCENT_TOLERANCE = Decimal("0.5")
FRACTION_TOLERANCE = Decimal("0.005")


class WeightsError(ValueError):
    pass


class ExecutionError(Exception):
    pass


# --- weights CSV ------------------------------------------------------------


def parse_weights_csv(text: str) -> list[StrategyWeight]:
    """Parse `Ticker,Weight` rows. Weights may be fractions (0.6) or percents (60)."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    columns = {(name or "").strip().lower(): name for name in reader.fieldnames or []}
    if "ticker" not in columns or "weight" not in columns:
        raise WeightsError("CSV needs 'Ticker' and 'Weight' columns")

    parsed: dict[str, Decimal] = {}
    for line, row in enumerate(reader, start=2):
        ticker = (row[columns["ticker"]] or "").strip().upper()
        raw = (row[columns["weight"]] or "").strip().rstrip("%").strip()
        if not ticker and not raw:
            continue
        if not ticker:
            raise WeightsError(f"Line {line}: missing ticker")
        try:
            weight = Decimal(raw)
        except InvalidOperation:
            raise WeightsError(f"Line {line}: invalid weight {raw!r}") from None
        if weight <= 0:
            raise WeightsError(f"Line {line}: weight must be positive, got {weight}")
        if ticker in parsed:
            raise WeightsError(f"Line {line}: duplicate ticker {ticker}")
        parsed[ticker] = weight

    if not parsed:
        raise WeightsError("CSV has no weights")

    total = sum(parsed.values(), Decimal(0))
    if abs(total - 100) <= PERCENT_TOLERANCE:
        parsed = {t: w / 100 for t, w in parsed.items()}
    elif abs(total - 1) > FRACTION_TOLERANCE:
        raise WeightsError(f"Weights sum to {total}; expected 1 (fractions) or 100 (%)")
    return [StrategyWeight(t, w) for t, w in parsed.items()]


# --- state --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PortfolioState:
    cash: Decimal
    balances: dict[str, TradeBalance]
    ledger_count: int  # used to detect a stale preview

    @property
    def holdings(self) -> dict[str, int]:
        return {
            t: b.balance_quantity
            for t, b in self.balances.items()
            if b.balance_quantity != 0
        }

    def last_trade_prices(self) -> dict[str, Decimal]:
        return {t: b.trades[-1].price for t, b in self.balances.items() if b.trades}


def load_state(store: Store, portfolio_id: int) -> PortfolioState:
    ledger = store.get_ledger(portfolio_id)
    trades = [
        TradeRecord(TransactionType(t.side), t.ts, t.ticker, t.quantity, t.price)
        for t in store.get_trades(portfolio_id)
    ]
    return PortfolioState(
        cash=sum((row.amount for row in ledger), Decimal(0)),
        balances={b.ticker: b for b in generate_trade_balances(trades)},
        ledger_count=len(ledger),
    )


def net_invested(store: Store, portfolio_id: int) -> Decimal:
    """Deposits minus withdrawals."""
    return sum(
        (
            row.amount
            for row in store.get_ledger(portfolio_id)
            if row.kind in (ADD_CASH, WITHDRAW_CASH, REPAIR_WITHDRAW_CASH)
        ),
        Decimal(0),
    )


def required_tickers(
    state: PortfolioState, weights: list[StrategyWeight], parking_ticker: str
) -> list[str]:
    return sorted(
        state.holdings.keys() | {w.ticker for w in weights} | {parking_ticker}
    )


# --- preview & execute --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Fill:
    ticker: str
    side: TransactionType
    quantity: int
    price: Decimal

    @property
    def cash_effect(self) -> Decimal:
        value = self.quantity * self.price
        return -value if self.side == TransactionType.BUY else value


@dataclass(slots=True)
class Preview:
    portfolio_id: int
    action_type: StrategyActionType
    amount: Decimal
    prices: dict[str, Decimal]
    cash_before: Decimal
    ledger_count: int
    deposit: Decimal = Decimal(0)  # ADD_CASH
    cash_withdrawn: Decimal = Decimal(0)  # WITHDRAW_CASH from the cash balance
    pay_out_sales: bool = False  # each sell also writes an equal WITHDRAW_CASH
    request: dict = field(default_factory=dict)  # exactly what was sent to the SDK
    fills: list[Fill] = field(default_factory=list)
    result: StrategyActionResult | None = None
    holdings_before: dict[str, int] = field(default_factory=dict)
    holdings_after: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def trade_cash(self) -> Decimal:
        return sum((f.cash_effect for f in self.fills), Decimal(0))

    @property
    def sale_proceeds(self) -> Decimal:
        return sum(
            (f.cash_effect for f in self.fills if f.side == TransactionType.SELL),
            Decimal(0),
        )

    @property
    def withdrawal(self) -> Decimal:
        """Total paid to the client: cash part plus paid-out sale proceeds."""
        paid_from_sales = self.sale_proceeds if self.pay_out_sales else Decimal(0)
        return self.cash_withdrawn + paid_from_sales

    @property
    def cash_after(self) -> Decimal:
        return self.cash_before + self.deposit + self.trade_cash - self.withdrawal

    @property
    def can_execute(self) -> bool:
        has_effect = bool(self.fills) or self.deposit > 0 or self.withdrawal > 0
        return not self.errors and has_effect


def preview_action(
    portfolio: Portfolio,
    weights: list[StrategyWeight],
    state: PortfolioState,
    action_type: StrategyActionType,
    amount: Decimal,
    prices: dict[str, Decimal],
) -> Preview:
    """Run the SDK and work out the fills and cash movements, without booking.

    Every request sends the ledger's cash balance as `cash_balance`; `amount`
    is only the user's amount. Cash moves as in production:

    - INITIAL_INVESTMENT / ADD_FUNDS: ADD_CASH for the amount; buys are
      LONG_TRADE; whatever is not spent stays in the cash balance.
    - WITHDRAW_FUNDS: WITHDRAW_CASH for min(amount, cash balance); each sell is
      SHORT_TRADE plus an equal WITHDRAW_CASH, so the whole sale is paid to the
      client and the sale does not change the cash balance.
    - LIQUIDATE: WITHDRAW_CASH for the whole cash balance, every sell paid out.
    - REBALANCE: only SHORT_TRADE and LONG_TRADE.
    """
    amount = amount if action_type in AMOUNT_ACTIONS else Decimal(0)
    preview = Preview(
        portfolio_id=portfolio.id,
        action_type=action_type,
        amount=amount,
        prices=dict(prices),
        cash_before=state.cash,
        ledger_count=state.ledger_count,
        holdings_before=state.holdings,
    )

    missing = [
        t
        for t in required_tickers(state, weights, portfolio.parking_ticker)
        if t not in prices
    ]
    if missing:
        preview.errors.append(f"Missing price for: {', '.join(missing)}")
        return preview
    bad = [t for t, p in prices.items() if p <= 0]
    if bad:
        preview.errors.append(f"Price must be positive for: {', '.join(bad)}")
        return preview

    holdings = state.holdings
    opening_assets = [
        StrategyAsset(t, q, prices[t]) for t, q in holdings.items() if q > 0
    ]
    broker_quantities = {
        **holdings,
        portfolio.parking_ticker: holdings.get(portfolio.parking_ticker, 0),
    }
    preview.request = {
        "action_type": action_type.value,
        "amount": amount,
        "cash_balance": state.cash,
        "cash_parking_ticker": portfolio.parking_ticker,
        "minimum_investment": portfolio.minimum_investment,
        "opening_assets": [
            {
                "Ticker": a.ticker,
                "Quantity": a.quantity,
                "LastTradePrice": a.last_trade_price,
            }
            for a in opening_assets
        ],
        "broker_quantities": broker_quantities,
        "weights": [w.asdict() for w in weights],
        "prices_dict": dict(prices),
    }
    try:
        action = StrategyAction(
            opening_assets=opening_assets,
            broker_quantities=broker_quantities,
            prices_dict=prices,
            action_type=action_type,
            amount=amount,
            cash_balance=state.cash,
            weights_data=StrategyWeights(weights, portfolio.minimum_investment),
            cash_parking_ticker=portfolio.parking_ticker,
        )
        result = action.get_optimal_portfolio()
    except (ValueError, KeyError) as e:
        preview.errors.append(f"SDK rejected the action ({type(e).__name__}): {e}")
        return preview
    if action_type == StrategyActionType.WITHDRAW_FUNDS:
        # the SDK call above validated the withdrawal; the orders follow the
        # cash balance -> parked fund -> stocks priority below
        try:
            result = _withdrawal_by_priority(
                preview, portfolio, weights, holdings, prices, amount, state.cash
            )
        except (ValueError, KeyError) as e:
            preview.errors.append(
                f"SDK rejected the stock sale ({type(e).__name__}): {e}"
            )
            return preview
    preview.result = result

    # fill every order at exact LTP; sells first so their cash funds the buys
    fills = [
        Fill(
            r.ticker,
            r.transaction_type,
            abs(r.order_quantity),
            prices[r.ticker],
        )
        for r in result.records
    ]
    preview.fills = sorted(fills, key=lambda f: f.side != TransactionType.SELL)

    if action_type in DEPOSIT_ACTIONS:
        preview.deposit = amount
    elif action_type == StrategyActionType.WITHDRAW_FUNDS:
        preview.cash_withdrawn = min(max(state.cash, Decimal(0)), amount)
    elif action_type == StrategyActionType.LIQUIDATE:
        preview.cash_withdrawn = max(state.cash, Decimal(0))
    preview.pay_out_sales = action_type in PAYOUT_ACTIONS
    if action_type == StrategyActionType.WITHDRAW_FUNDS:
        extra = preview.withdrawal - amount
        preview.notes.append(
            f"Client receives {preview.withdrawal:,.2f}: {preview.cash_withdrawn:,.2f}"
            f" from cash balance + {preview.sale_proceeds:,.2f} from sales"
            + (
                f" ({extra:,.2f} more than asked, from selling whole units)."
                if extra > 0
                else "."
            )
        )
        if extra < 0:
            preview.errors.append(
                f"Sales raise only {preview.withdrawal:,.2f} of the {amount:,.2f} "
                f"asked ({-extra:,.2f} short)."
            )

    after = dict(holdings)
    for f in preview.fills:
        signed = f.quantity if f.side == TransactionType.BUY else -f.quantity
        after[f.ticker] = after.get(f.ticker, 0) + signed
    preview.holdings_after = {t: q for t, q in after.items() if q != 0}

    oversold = sorted(t for t, q in after.items() if q < 0)
    if oversold:
        preview.errors.append(f"SDK sells more than is held for: {', '.join(oversold)}")
    if preview.cash_after < 0:
        preview.errors.append(
            f"Cash would go negative ({preview.cash_after:,.2f}). "
            "The SDK ordered more than the available cash."
        )
    if action_type == StrategyActionType.REPAIR:
        preview.warnings.append(
            "REPAIR has a known SDK bug: it never buys stocks and sizes the "
            "parking order from the whole portfolio value."
        )
    if not preview.errors and not preview.can_execute:
        preview.warnings.append("Nothing to execute: the SDK returned no orders.")
    return preview


@dataclass(frozen=True, slots=True)
class WithdrawalPlan:
    cash_used: Decimal
    parked_units: int
    parked_value: Decimal
    from_stocks: Decimal  # still needed after cash balance and parked fund


def plan_withdrawal(
    amount: Decimal, cash: Decimal, parked_qty: int, parked_price: Decimal
) -> WithdrawalPlan:
    """Cash balance first, then just enough parked units, then stocks."""
    cash_used = min(max(cash, Decimal(0)), amount)
    remaining = amount - cash_used
    units = 0
    if remaining > 0 and parked_qty > 0:
        units = min(math.ceil(remaining / parked_price), parked_qty)
    parked_value = units * parked_price
    return WithdrawalPlan(
        cash_used=cash_used,
        parked_units=units,
        parked_value=parked_value,
        from_stocks=max(Decimal(0), remaining - parked_value),
    )


def _withdrawal_by_priority(
    preview: Preview,
    portfolio: Portfolio,
    weights: list[StrategyWeight],
    holdings: dict[str, int],
    prices: dict[str, Decimal],
    amount: Decimal,
    cash: Decimal,
) -> StrategyActionResult:
    """Orders for a withdrawal: cash balance, then parked fund, then stocks.

    Only the stock part is sized by the SDK (with the cash balance and parked
    fund already used up). Returns the parking sale plus any stock sales.
    """
    parking = portfolio.parking_ticker
    parked_qty = holdings.get(parking, 0)
    plan = plan_withdrawal(amount, cash, parked_qty, prices[parking])
    records = []
    if plan.parked_units:
        records.append(
            StrategyActionResultRecord(
                ticker=parking,
                pre_money_quantity=parked_qty,
                post_money_quantity=parked_qty - plan.parked_units,
                last_trade_price=prices[parking],
            )
        )
    preview.notes.append(
        f"Withdrawal flow: {plan.cash_used:,.2f} from cash balance → "
        f"{plan.parked_units} {parking} unit(s) ({plan.parked_value:,.2f}) → "
        f"{plan.from_stocks:,.2f} from stocks."
    )
    if plan.from_stocks > 0:
        stocks = {t: q for t, q in holdings.items() if t != parking}
        stock_result = StrategyAction(
            opening_assets=[
                StrategyAsset(t, q, prices[t]) for t, q in stocks.items() if q > 0
            ],
            broker_quantities={**stocks, parking: 0},
            prices_dict=prices,
            action_type=StrategyActionType.WITHDRAW_FUNDS,
            amount=plan.from_stocks,
            cash_balance=Decimal(0),
            weights_data=StrategyWeights(weights, portfolio.minimum_investment),
            cash_parking_ticker=parking,
        ).get_optimal_portfolio()
        # The SDK can sell the same stock twice (once as "overweight", again
        # pro rata) without reducing the holding in between, so merge its sells
        # per stock and never sell more than is held.
        wanted: dict[str, int] = {}
        for r in stock_result.records:
            if r.ticker != parking and r.order_quantity < 0:
                wanted[r.ticker] = wanted.get(r.ticker, 0) - r.order_quantity
        for ticker, qty in wanted.items():
            held = stocks.get(ticker, 0)
            if qty > held:
                preview.notes.append(
                    f"SDK asked to sell {qty} {ticker} but only {held} is held; "
                    f"selling {held}."
                )
            sell = min(qty, held)
            if sell:
                records.append(
                    StrategyActionResultRecord(
                        ticker=ticker,
                        pre_money_quantity=held,
                        post_money_quantity=held - sell,
                        last_trade_price=prices[ticker],
                    )
                )
    return StrategyActionResult(records=records)


def execute(store: Store, preview: Preview) -> int:
    """Book a preview's fills and cash movements. Returns the action id."""
    if not preview.can_execute:
        raise ExecutionError("This preview cannot be executed")
    current = load_state(store, preview.portfolio_id)
    if current.ledger_count != preview.ledger_count:
        raise ExecutionError("Portfolio changed since this preview. Preview again.")

    action = preview.action_type.value
    # committed first: the deposit, or the part paid from the cash balance
    ledger: list[tuple[str, Decimal, str]] = []
    if preview.deposit > 0:
        ledger.append((ADD_CASH, preview.deposit, action))
    if preview.cash_withdrawn > 0:
        ledger.append((WITHDRAW_CASH, -preview.cash_withdrawn, f"{action}: from cash"))
    # then each fill; in payout actions a sell is paid straight to the client
    for f in preview.fills:
        note = f"{f.side.value.upper()} {f.quantity} {f.ticker} @ {f.price}"
        if f.side == TransactionType.BUY:
            ledger.append((LONG_TRADE, f.cash_effect, note))
            continue
        ledger.append((SHORT_TRADE, f.cash_effect, note))
        if preview.pay_out_sales:
            ledger.append((WITHDRAW_CASH, -f.cash_effect, f"{action}: paid out {note}"))

    return store.record_action(
        portfolio_id=preview.portfolio_id,
        action_type=preview.action_type.value,
        amount=preview.amount,
        prices=preview.prices,
        result={
            "Request": preview.request,
            **(preview.result.asdict() if preview.result else {}),
        },
        trades=[(f.side.value, f.ticker, f.quantity, f.price) for f in preview.fills],
        ledger=ledger,
    )


# --- valuation ----------------------------------------------------------------


def holdings_table(
    state: PortfolioState,
    prices: dict[str, Decimal],
    weights: list[StrategyWeight],
    parking_ticker: str,
) -> list[dict]:
    """One row per held or targeted ticker, valued at `prices`.

    The parking ticker is always listed last, marked as parked cash.
    """
    targets = {w.ticker: w.weight for w in weights}
    stocks = sorted((state.balances.keys() | targets.keys()) - {parking_ticker})
    tickers = [*stocks, parking_ticker]
    market_value = sum(
        (q * prices.get(t, Decimal(0)) for t, q in state.holdings.items()),
        Decimal(0),
    )
    total = market_value + state.cash
    rows = []
    for t in tickers:
        b = state.balances.get(t)
        qty = b.balance_quantity if b else 0
        avg = b.average_price if b else Decimal(0)
        ltp = prices.get(t)
        value = qty * ltp if ltp is not None else None
        is_parked = t == parking_ticker
        if (
            not is_parked
            and qty == 0
            and t not in targets
            and (b is None or b.realised_gains == 0)
        ):
            continue
        rows.append({
            "Type": "Parked cash" if is_parked else "Stock",
            "Ticker": t,
            "Quantity": qty,
            "AvgPrice": avg,
            "LTP": ltp,
            "Value": value,
            "CurrentWeight%": (value / total * 100) if value and total else Decimal(0),
            "TargetWeight%": targets.get(t, Decimal(0)) * 100,
            "UnrealisedPnL": (ltp - avg) * qty if ltp is not None else None,
            "RealisedPnL": b.realised_gains if b else Decimal(0),
        })
    return rows
