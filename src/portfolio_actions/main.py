import math
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal

from .types import (
    ReconciliationRecord,
    StrategyActionResult,
    StrategyActionResultRecord,
    StrategyActionType,
    StrategyAsset,
    StrategyReconciliation,
    StrategyWeights,
    TradeBalance,
    TradeRecord,
    TransactionType,
    to_decimal,
)


def _weighted_average(
    quantity: int,
    price: Decimal | float,
    existing_quantity: int,
    existing_average: Decimal | float,
) -> Decimal:
    price = to_decimal(price)
    existing_average = to_decimal(existing_average)
    total_quantity = quantity + existing_quantity
    if total_quantity == 0:
        return Decimal(0)
    return (
        (existing_quantity * existing_average) + (quantity * price)
    ) / total_quantity


def generate_trade_balances(trades_asc: list[TradeRecord]) -> list[TradeBalance]:
    result: list[TradeBalance] = []

    unique_tickers = sorted({t.ticker for t in trades_asc})

    for ticker in unique_tickers:
        ticker_trades = [t for t in trades_asc if t.ticker == ticker]

        long_queue: deque[TradeRecord] = deque()  # open BUYs, FIFO
        short_queue: deque[TradeRecord] = deque()  # unmatched/uncovered SELLs

        realised_gains = Decimal(0)
        quantity_sold = 0
        average_sell_price = Decimal(0)
        average_buy_price = Decimal(0)

        # Processing strictly in chronological (input) order is equivalent
        # to the original's "skip longs dated after the short" rule, since
        # the per-ticker trade list is already ascending by date - it just
        # does it safely, with a single FIFO queue instead of a nested
        # loop that mutates its own iteration source.
        for trade in ticker_trades:
            if trade.transaction_type == TransactionType.BUY:
                long_queue.append(trade)
                continue

            remaining_to_sell = trade.quantity

            while remaining_to_sell > 0 and long_queue:
                long = long_queue[0]
                matched_quantity = min(remaining_to_sell, long.quantity)
                unit_profit = trade.price - long.price

                realised_gains += unit_profit * matched_quantity

                average_sell_price = _weighted_average(
                    matched_quantity, trade.price, quantity_sold, average_sell_price
                )
                average_buy_price = _weighted_average(
                    matched_quantity, long.price, quantity_sold, average_buy_price
                )
                quantity_sold += matched_quantity
                remaining_to_sell -= matched_quantity

                if matched_quantity == long.quantity:
                    long_queue.popleft()
                else:
                    long_queue[0] = replace(
                        long, quantity=long.quantity - matched_quantity
                    )

            if remaining_to_sell > 0:
                # Couldn't be matched against any earlier BUY: an
                # open/uncovered short. The original C++ dropped this; we
                # keep it so it's reflected in the result instead of
                # vanishing.
                short_queue.append(replace(trade, quantity=remaining_to_sell))

        # Aggregate remaining open long positions.
        balance_quantity = 0
        average_price = Decimal(0)
        for long in long_queue:
            average_price = _weighted_average(
                long.quantity, long.price, balance_quantity, average_price
            )
            balance_quantity += long.quantity

        # If there's no open long position, surface any open short
        # position instead (as a negative quantity) rather than silently
        # dropping it.
        if balance_quantity == 0 and short_queue:
            short_balance = 0
            short_average_price = Decimal(0)
            for short in short_queue:
                short_average_price = _weighted_average(
                    short.quantity, short.price, short_balance, short_average_price
                )
                short_balance += short.quantity
            balance_quantity = -short_balance
            average_price = short_average_price

        result.append(
            TradeBalance(
                ticker=ticker,
                balance_quantity=balance_quantity,
                average_price=average_price,
                realised_gains=realised_gains,
                quantity_sold=quantity_sold,
                average_sell_price=average_sell_price,
                average_buy_price=average_buy_price,
                trades=ticker_trades,
            )
        )

    return result


def get_reconciliation(
    opening_assets: list[StrategyAsset],
    broker_quantities: dict[str, int],
) -> StrategyReconciliation:
    records: list[ReconciliationRecord] = []
    for asset in opening_assets:
        broker_qty = broker_quantities.get(asset.ticker, 0)
        records.append(
            ReconciliationRecord(
                ticker=asset.ticker,
                book_quantity=asset.quantity,
                broker_quantity=broker_qty,
            )
        )

    return StrategyReconciliation(records)


@dataclass(frozen=True, slots=True)
class DeltaValue:
    quantity: int
    ltp: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "ltp", to_decimal(self.ltp))

    @property
    def value(self) -> Decimal:
        return self.quantity * self.ltp


@dataclass(frozen=True, slots=True)
class StrategyAction:
    opening_assets: list[StrategyAsset]
    broker_quantities: dict[str, int]
    prices_dict: dict[str, Decimal]
    action_type: StrategyActionType
    amount: Decimal
    cash_balance: Decimal
    weights_data: StrategyWeights
    cash_parking_ticker: str
    slippage_rate: Decimal

    def __post_init__(self) -> None:
        # Ensure all tickers are present in prices_dict
        all_tickers = self.broker_quantities.keys() | {self.cash_parking_ticker}
        for ticker in all_tickers:
            if ticker not in self.prices_dict:
                raise ValueError(f"Missing price for ticker: {ticker}")
        prices_dict = self.prices_dict.copy()
        for asset in self.opening_assets:
            prices_dict[asset.ticker] = to_decimal(asset.last_trade_price)

        # Set attributes
        object.__setattr__(self, "amount", to_decimal(self.amount))
        object.__setattr__(self, "cash_balance", to_decimal(self.cash_balance))
        object.__setattr__(
            self, "prices_dict", {k: to_decimal(v) for k, v in prices_dict.items()}
        )

    @property
    def value(self) -> Decimal:
        return sum((asset.value for asset in self.opening_assets), Decimal(0))

    @property
    def portfolio_value(self) -> Decimal:
        return self.value + self.cash_balance

    @property
    def cash_parking_ticker_price(self) -> Decimal:
        return self.prices_dict[self.cash_parking_ticker]

    @property
    def cash_parking_ticker_qty(self) -> int:
        return self.broker_quantities.get(self.cash_parking_ticker, 0)

    @property
    def cash_parking_ticker_value(self) -> Decimal:
        return self.cash_parking_ticker_price * self.cash_parking_ticker_qty

    @property
    def tickers_set(self) -> set[str]:
        return self.broker_quantities.keys() | {
            w.ticker for w in self.weights_data.weights
        }

    def get_optimal_portfolio(self) -> StrategyActionResult:
        handlers: dict[StrategyActionType, Callable[[], StrategyActionResult]] = {
            StrategyActionType.ADD_FUNDS: self._generate_add_funds_orders,
            StrategyActionType.INITIAL_INVESTMENT: (
                self._generate_initial_investment_orders
            ),
            StrategyActionType.WITHDRAW_FUNDS: self._generate_withdraw_funds_orders,
            StrategyActionType.REBALANCE: self._generate_rebalance_orders,
            StrategyActionType.LIQUIDATE: self._generate_liquidate_orders,
            StrategyActionType.REPAIR: self._generate_repair_orders,
        }
        handler = handlers.get(self.action_type)
        if handler is None:
            raise ValueError(f"Unhandled action type: {self.action_type}")
        return handler()

    def _safe_buy_qty(self, amount: Decimal | float, ltp: Decimal | float) -> int:
        return math.floor(
            to_decimal(amount) / (to_decimal(ltp) * (1 + self.slippage_rate))
        )

    def _safe_sell_qty(self, amount: Decimal | float, ltp: Decimal | float) -> int:
        return math.ceil(
            to_decimal(amount) / (to_decimal(ltp) * (1 - self.slippage_rate))
        )

    def _create_strategy_action_record(
        self, ticker: str, target_qty: int, present_qty: int
    ) -> StrategyActionResultRecord | None:
        diff = target_qty - present_qty
        if diff == 0:
            return None
        return StrategyActionResultRecord(
            ticker=ticker,
            pre_money_quantity=present_qty,
            post_money_quantity=target_qty,
            last_trade_price=self.prices_dict[ticker],
        )

    def _get_parking_order(self, amount: Decimal) -> StrategyActionResultRecord | None:
        if amount > 0:
            target_qty = self._safe_buy_qty(amount, self.cash_parking_ticker_price)
        else:
            target_qty = -self._safe_sell_qty(
                abs(amount), self.cash_parking_ticker_price
            )
        return self._create_strategy_action_record(
            self.cash_parking_ticker,
            target_qty + self.cash_parking_ticker_qty,
            self.cash_parking_ticker_qty,
        )

    def _generate_add_funds_orders(self) -> StrategyActionResult:
        if self.amount <= 0:
            raise ValueError(f"amount must be positive, got {self.amount:,}")
        records: list[StrategyActionResultRecord] = []
        cash_balance = self.amount
        for weight in self.weights_data.weights:
            ticker_price = self.prices_dict[weight.ticker]
            alloted_amount = self.amount * weight.weight
            target_qty = self._safe_buy_qty(alloted_amount, ticker_price)
            record = self._create_strategy_action_record(weight.ticker, target_qty, 0)
            if record is not None:
                records.append(record)
                cash_balance -= record.value
        record = self._get_parking_order(cash_balance)
        if record is not None:
            records.append(record)
            cash_balance -= record.value
        return StrategyActionResult(records=records, amount_offset=cash_balance)

    def _generate_initial_investment_orders(self) -> StrategyActionResult:
        if len(self.opening_assets) != 0:
            raise ValueError("current_assets is not empty. Try ADD_FUNDS instead")
        return self._generate_add_funds_orders()

    def _generate_withdraw_funds_orders(self) -> StrategyActionResult:
        if self.amount <= 0:
            raise ValueError(f"amount must be positive, got {self.amount:,}")
        if self.portfolio_value - self.amount < self.weights_data.minimum_investment:
            raise ValueError(
                f"Need to maintain minimum amount of "
                f"{self.weights_data.minimum_investment:,}"
            )
        amount_remaining = self.amount
        cash_balance = self.cash_balance
        assets = {a.ticker: a.quantity for a in self.opening_assets}

        # A ticker can be sold by more than one step, so accumulate the quantities
        # and build one record (one order) per ticker at the end.
        sold: dict[str, int] = {}

        def record_sale(ticker: str, quantity: int) -> None:
            nonlocal cash_balance, amount_remaining
            if quantity <= 0:
                return
            sold[ticker] = sold.get(ticker, 0) + quantity
            value = self.prices_dict[ticker] * quantity
            cash_balance += value
            amount_remaining -= value

        def result() -> StrategyActionResult:
            records: list[StrategyActionResultRecord] = []
            for ticker, quantity in sold.items():
                record = self._create_strategy_action_record(ticker, 0, quantity)
                if record is not None:
                    records.append(record)
            return StrategyActionResult(records=records, amount_offset=cash_balance)

        # Step 1: offset (unparked) cash margin.
        if cash_balance >= self.amount:
            return StrategyActionResult(records=[], amount_offset=cash_balance)
        amount_remaining -= cash_balance
        cash_balance = Decimal(0)

        # Step 2: offset parked cash.
        qty = min(
            self._safe_sell_qty(amount_remaining, self.cash_parking_ticker_price),
            self.cash_parking_ticker_qty,
        )
        record_sale(self.cash_parking_ticker, qty)
        # Don't let step 3 sell the parked ticker a second time.
        assets[self.cash_parking_ticker] = self.cash_parking_ticker_qty - qty
        if amount_remaining <= 0:
            return result()

        # Step 3: sell overweight stocks.
        portfolio_value = self.portfolio_value
        delta: dict[str, DeltaValue] = {}
        for ticker, quantity in assets.items():
            ticker_price = self.prices_dict[ticker]
            search = [w for w in self.weights_data.weights if w.ticker == ticker]
            if len(search) == 1:
                alloted_amount = portfolio_value * search[0].weight
                target_qty = self._safe_buy_qty(alloted_amount, ticker_price)
                del_qty = target_qty - quantity
            else:
                del_qty = -quantity
            delta[ticker] = DeltaValue(quantity=del_qty, ltp=ticker_price)

        for ticker, del_val in sorted(delta.items(), key=lambda x: x[1].value):
            quantity = max(0, -del_val.quantity)
            record_sale(ticker, quantity)
            assets[ticker] = assets.get(ticker, 0) - quantity
            if amount_remaining <= 0:
                return result()

        # Step 4: sell the remainder one share at a time to minimise drift.
        value_sold: dict[str, Decimal] = {}
        while amount_remaining > 0:
            available = [
                weight
                for weight in self.weights_data.weights
                if assets.get(weight.ticker, 0) > 0
            ]
            if not available:
                break
            chosen = min(
                available,
                key=lambda weight: (
                    (
                        value_sold.get(weight.ticker, Decimal(0))
                        + self.prices_dict[weight.ticker]
                    )
                    / weight.weight
                ),
            )
            chosen_price = self.prices_dict[chosen.ticker]
            record_sale(chosen.ticker, 1)
            assets[chosen.ticker] -= 1
            value_sold[chosen.ticker] = (
                value_sold.get(chosen.ticker, Decimal(0)) + chosen_price
            )

        action_result = result()
        # What is still invested after the sales must not fall below the minimum.
        sold_value = -action_result.value
        if self.value - sold_value < self.weights_data.minimum_investment:
            raise ValueError(
                f"Need to maintain minimum amount of "
                f"{self.weights_data.minimum_investment:,}"
            )
        return action_result

    def _generate_rebalance_orders(self) -> StrategyActionResult:
        records: list[StrategyActionResultRecord] = []
        amount = self.portfolio_value
        if all(a.ticker != self.cash_parking_ticker for a in self.opening_assets):
            amount += self.cash_parking_ticker_value
        cash_balance = self.cash_balance
        target_tickers = {w.ticker for w in self.weights_data.weights}
        current_tickers = {c.ticker for c in self.opening_assets}
        for ticker in current_tickers - target_tickers - {self.cash_parking_ticker}:
            record = self._create_strategy_action_record(
                ticker, 0, self.broker_quantities.get(ticker, 0)
            )
            if record is None:
                continue
            cash_balance -= record.value
            records.append(record)

        for weight in self.weights_data.weights:
            if weight.ticker == self.cash_parking_ticker:
                continue
            present_qty = self.broker_quantities.get(weight.ticker, 0)
            alloted_amount = amount * weight.weight
            ticker_price = self.prices_dict[weight.ticker]
            target_qty = self._safe_buy_qty(alloted_amount, ticker_price)
            record = self._create_strategy_action_record(
                weight.ticker, target_qty, present_qty
            )
            if record is not None:
                records.append(record)
                cash_balance -= record.value
        record = self._get_parking_order(cash_balance)
        if record is not None:
            records.append(record)
            cash_balance -= record.value
        return StrategyActionResult(records=records, amount_offset=cash_balance)

    def _generate_liquidate_orders(self) -> StrategyActionResult:
        records: list[StrategyActionResultRecord] = []
        cash_balance = self.cash_balance
        for ticker, qty in self.broker_quantities.items():
            record = self._create_strategy_action_record(ticker, 0, qty)
            if record is not None:
                records.append(record)
                cash_balance -= record.value
        return StrategyActionResult(records=records, amount_offset=cash_balance)

    def _generate_repair_orders(self) -> StrategyActionResult:
        records: list[StrategyActionResultRecord] = []
        amount = self.portfolio_value
        cash_balance = amount
        for weight in self.weights_data.weights:
            allocated_amount = self.prices_dict[weight.ticker] * weight.weight
            price = self.prices_dict[weight.ticker]
            min_qty = self._safe_buy_qty(allocated_amount, price)
            present_qty = self.broker_quantities.get(weight.ticker, 0)
            if present_qty >= min_qty:
                cash_balance -= price * min_qty
                continue
            record = self._create_strategy_action_record(
                weight.ticker, min_qty, present_qty
            )
            if record is not None:
                records.append(record)
                cash_balance -= record.value
        record = self._get_parking_order(cash_balance)
        if record is not None:
            records.append(record)
            cash_balance -= record.value
        return StrategyActionResult(records=records, amount_offset=cash_balance)
