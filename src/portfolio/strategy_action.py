import math
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal

from src.api.models import DeltaValue, PortfolioActionsResponse
from src.types import (
    ActionType,
    TransactionType,
    decimal,
)
from src.types.main import StrategyActionRecord

WEIGHT_QUANTUM = Decimal("0.0001")
PRICE_QUANTUM = Decimal("0.01")


class StrategyAction:
    def __init__(
        self,
        current_assets: dict[str, int],  # ticker: quantity
        portfolio_weights: dict[str, Decimal],  # ticker: weight
        action_type: ActionType,
        amount: Decimal,
        cash_balance: Decimal,
        prices_dict: dict[str, Decimal],
        cash_parking_ticker: str,
        slippage_buffer: Decimal,
        minimum_investment: Decimal,
    ):
        self.current_assets = current_assets
        self.portfolio_weights = {
            ticker: weight.quantize(WEIGHT_QUANTUM, rounding=ROUND_HALF_UP)
            for ticker, weight in portfolio_weights.items()
        }
        self.action_type = action_type
        self.amount = amount
        self.cash_balance = cash_balance
        self.prices_dict = {
            ticker: price.quantize(PRICE_QUANTUM, rounding=ROUND_HALF_UP)
            for ticker, price in prices_dict.items()
        }
        self.cash_parking_ticker = cash_parking_ticker
        self.buy_slippage_ratio = 1 + slippage_buffer
        self.sell_slippage_ratio = 1 - slippage_buffer
        self.minimum_investment = minimum_investment

    def getPortfolioActions(self) -> PortfolioActionsResponse:
        HANDLERS: dict[ActionType, Callable[[], PortfolioActionsResponse]] = {
            ActionType.ADD_FUNDS: self._generate_add_funds_orders,
            ActionType.INITIAL_INVESTMENT: self._generate_initial_investment_orders,
            ActionType.WITHDRAW_FUNDS: self._generate_withdraw_funds_orders,
            ActionType.REBALANCE: self._generate_rebalance_orders,
            ActionType.LIQUIDATE: self._generate_liquidate_orders,
            ActionType.REPAIR: self._generate_repair_orders,
        }
        handler = HANDLERS.get(self.action_type)
        if handler is None:
            raise ValueError(f"Unhandled action type: {self.action_type}")
        return handler()

    @property
    def portfolio_value(self) -> Decimal:
        total = self.cash_balance
        for ticker, quantity in self.current_assets.items():
            total += quantity * self.prices_dict[ticker]
        return total

    @property
    def post_portfolio_value(self) -> Decimal:
        total = self.portfolio_value
        if self.action_type in {ActionType.ADD_FUNDS, ActionType.INITIAL_INVESTMENT}:
            total += self.amount
        elif self.action_type == ActionType.WITHDRAW_FUNDS:
            total -= self.amount
        else:
            raise ValueError(
                f"post_portfolio_value not supported for {self.action_type}"
            )
        return total

    @property
    def cash_parking_ticker_price(self) -> Decimal:
        return self.prices_dict[self.cash_parking_ticker]

    @property
    def cash_parking_ticker_qty(self) -> int:
        return self.current_assets.get(self.cash_parking_ticker, 0)

    @property
    def cash_parking_ticker_value(self) -> Decimal:
        return self.cash_parking_ticker_price * self.cash_parking_ticker_qty

    def _safe_buy_qty(self, amount: Decimal, ltp: Decimal) -> int:
        return math.floor(amount / (ltp * self.buy_slippage_ratio))

    def _safe_sell_qty(self, amount: Decimal, ltp: Decimal) -> int:
        return math.ceil(amount / (ltp * self.sell_slippage_ratio))

    def _create_strategy_action_record(
        self, ticker: str, target_qty: int, present_qty: int
    ) -> StrategyActionRecord | None:
        diff = target_qty - present_qty
        if diff > 0:
            return StrategyActionRecord(
                transaction_type=TransactionType.BUY,
                ticker=ticker,
                quantity=diff,
                price=self.prices_dict[ticker],
            )
        if diff < 0:
            return StrategyActionRecord(
                transaction_type=TransactionType.SELL,
                ticker=ticker,
                quantity=abs(diff),
                price=self.prices_dict[ticker],
            )
        return None

    def _get_parking_order(self, amount: Decimal) -> StrategyActionRecord | None:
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

    def _generate_add_funds_orders(self) -> PortfolioActionsResponse:
        records: list[StrategyActionRecord] = []
        cash_balance = self.cash_balance + self.amount
        for ticker, weight in self.portfolio_weights.items():
            ticker_price = self.prices_dict[ticker]
            alloted_amount = self.amount * weight
            target_qty = self._safe_buy_qty(alloted_amount, ticker_price)
            record = self._create_strategy_action_record(ticker, target_qty, 0)
            if record is not None:
                records.append(record)
                cash_balance -= record.value
        record = self._get_parking_order(cash_balance)
        if record is not None:
            records.append(record)
            cash_balance -= record.value
        return PortfolioActionsResponse(records=records, cash_balance=cash_balance)

    def _generate_initial_investment_orders(self) -> PortfolioActionsResponse:
        if len(self.current_assets) != 0:
            raise ValueError("current_assets is not empty. Try ADD_FUNDS instead")
        return self._generate_add_funds_orders()

    def _generate_withdraw_funds_orders(self) -> PortfolioActionsResponse:
        if self.post_portfolio_value < self.minimum_investment:
            raise ValueError(
                f"Need to maintain minimum amount of {self.minimum_investment:,}"
            )
        amount = self.amount
        cash_balance = self.cash_balance
        # use cash balance to offset amount
        if amount <= self.cash_balance:
            return PortfolioActionsResponse(records=[], cash_balance=cash_balance)
        amount -= self.cash_balance
        self.cash_balance = decimal(0)

        # use parked cash to offset amount
        records: list[StrategyActionRecord] = []
        if amount <= self.cash_parking_ticker_value:
            qty = self._safe_sell_qty(amount, self.cash_parking_ticker_price)
            record = self._create_strategy_action_record(
                self.cash_parking_ticker, 0, qty
            )
            if record is not None:
                records.append(record)
                cash_balance -= record.value
            return PortfolioActionsResponse(records=records, cash_balance=cash_balance)
        record = self._create_strategy_action_record(
            self.cash_parking_ticker, 0, self.cash_parking_ticker_qty
        )
        if record is not None:
            records.append(record)
            cash_balance -= record.value
            amount += record.value

        # Sell overweight
        delta: dict[str, DeltaValue] = {}
        # -> not a part of weights
        for ticker, quantity in self.current_assets.items():
            if ticker in self.portfolio_weights:
                continue
            delta[ticker] = DeltaValue(quantity=-quantity, ltp=self.prices_dict[ticker])

        # -> part of weights but overweight
        for ticker, weight in self.portfolio_weights.items():
            alloted_amount = self.portfolio_value * weight
            ticker_price = self.prices_dict[ticker]
            target_qty = self._safe_buy_qty(alloted_amount, ticker_price)
            current_qty = self.current_assets.get(ticker, 0)
            if ticker in delta:
                delta[ticker].quantity += target_qty - current_qty
            else:
                delta[ticker] = DeltaValue(
                    quantity=target_qty - current_qty,
                    ltp=ticker_price,
                )

        delta_list = sorted(delta.items(), key=lambda x: x[1].value)
        for ticker, del_val in delta_list:
            record = self._create_strategy_action_record(
                ticker, 0, min(0, -del_val.quantity)
            )
            if record is not None:
                records.append(record)
                cash_balance -= record.value
                amount += record.value

        if amount <= 0:
            return PortfolioActionsResponse(records=records, cash_balance=cash_balance)

        # pro rata
        for ticker, weight in self.portfolio_weights.items():
            ticker_price = self.prices_dict[ticker]
            alloted_amount = amount * decimal(weight)
            sell_qty = min(
                self._safe_sell_qty(alloted_amount, ticker_price),
                self.current_assets.get(ticker, 0),
            )
            record = self._create_strategy_action_record(ticker, 0, sell_qty)
            if record is not None:
                records.append(record)
                cash_balance -= record.value
                amount += record.value
        return PortfolioActionsResponse(records=records, cash_balance=cash_balance)

    def _generate_rebalance_orders(self) -> PortfolioActionsResponse:
        records: list[StrategyActionRecord] = []
        amount = self.portfolio_value
        cash_balance = amount
        for ticker in set(self.portfolio_weights.keys()) | set(
            self.current_assets.keys()
        ):
            if ticker == self.cash_parking_ticker:
                cash_balance -= self.cash_parking_ticker_value
                continue
            weight = self.portfolio_weights.get(ticker)
            present_qty = self.current_assets.get(ticker, 0)
            if weight is None:
                # ticker not present in weights can be sold off completely
                record = self._create_strategy_action_record(ticker, 0, present_qty)
                if record is not None:
                    # The cash balance is not affected because the portfolio value
                    # and the cash balance already count this. So, selling is enough
                    records.append(record)
            else:
                alloted_amount = amount * decimal(weight)
                ticker_price = self.prices_dict[ticker]
                target_qty = self._safe_buy_qty(alloted_amount, ticker_price)
                record = self._create_strategy_action_record(
                    ticker, target_qty, present_qty
                )
                if record is not None:
                    records.append(record)
                    cash_balance -= record.price * target_qty
                else:
                    cash_balance -= ticker_price * target_qty
        record = self._get_parking_order(cash_balance)
        if record is not None:
            records.append(record)
            cash_balance -= record.value
        return PortfolioActionsResponse(records=records, cash_balance=cash_balance)

    def _generate_liquidate_orders(self) -> PortfolioActionsResponse:
        records: list[StrategyActionRecord] = []
        cash_balance = self.cash_balance
        for ticker, qty in self.current_assets.items():
            record = self._create_strategy_action_record(ticker, 0, qty)
            if record is not None:
                records.append(record)
                cash_balance -= record.value
        return PortfolioActionsResponse(records=records, cash_balance=cash_balance)

    def _generate_repair_orders(self) -> PortfolioActionsResponse:
        records: list[StrategyActionRecord] = []
        amount = self.portfolio_value
        cash_balance = amount
        for ticker, weight in self.portfolio_weights.items():
            allocated_amount = amount * weight
            price = self.prices_dict[ticker]
            min_qty = self._safe_buy_qty(allocated_amount, price)
            present_qty = self.current_assets.get(ticker, 0)
            if present_qty >= min_qty:
                cash_balance -= price * min_qty
                continue
            record = self._create_strategy_action_record(ticker, min_qty, present_qty)
            if record is not None:
                records.append(record)
                cash_balance -= record.value
        record = self._get_parking_order(cash_balance)
        if record is not None:
            records.append(record)
            cash_balance -= record.value
        return PortfolioActionsResponse(records=records, cash_balance=cash_balance)
