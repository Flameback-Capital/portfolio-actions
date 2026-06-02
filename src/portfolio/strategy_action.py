import logging
import math
from collections.abc import Callable

from portfolio_actions.types import (
    ActionType as UserStrategyActionType,
)
from portfolio_actions.types import (
    StrategyActionResult,
    StrategyActionResultRecord,
    StrategyAsset,
    StrategyReconciliation,
    StrategyWeights,
    decimal,
)

logger = logging.getLogger(__name__)


class StrategyAction:
    def __init__(
        self,
        OpeningAssets: list[StrategyAsset],
        BrokerQuantities: dict[str, float],
        Type: UserStrategyActionType,
        Amount: float,
        CashBalance: float,
        WeightsData: StrategyWeights,
        CashParkingTicker: str,
        CashParkingLastTradePrice: float,
        slippage_buffer: float,
    ):
        self.OpeningAssets = OpeningAssets
        self.BrokerQuantities = BrokerQuantities
        self.Type = Type
        self.Amount = float(Amount)
        self.CashBalance = float(CashBalance)
        self.weightsData = WeightsData
        self.CashParkingTicker = CashParkingTicker
        self.CashParkingLastTradePrice = CashParkingLastTradePrice
        self.buy_slippage_ratio = decimal(1 + slippage_buffer)
        self.sell_slippage_ratio = decimal(1 - slippage_buffer)

    def _buy_qty(self, allocated: float, ltp: float) -> int:
        return math.floor(decimal(allocated) / (decimal(ltp) * self.buy_slippage_ratio))

    def _sell_qty(self, allocated: float, ltp: float) -> int:
        """More aggressive: used when the asset must fully cover the withdrawal."""
        return math.ceil(decimal(allocated) / (decimal(ltp) * self.sell_slippage_ratio))

    def _safe_sell(self, desired: int, book_qty: int, broker_qty: float) -> float:
        """
        Cap a desired sell quantity against both book and broker holdings.
        Returns 0 when the broker reports nothing to sell.
        """
        return min(max(desired, 0), book_qty, max(broker_qty, 0))

    def GetAssetValue(self) -> float:
        return float(
            sum(
                decimal(a.last_trade_price) * decimal(a.quantity)
                for a in self.OpeningAssets
            )
        )

    def BreachLowerBound(self) -> bool:
        if self.Type != UserStrategyActionType.ADD_FUNDS:
            return self.GetPostMoney() < self.weightsData.MinimumInvestment
        return False

    def GetReconciliation(self) -> StrategyReconciliation:
        return StrategyReconciliation.GetReconciliation(
            self.OpeningAssets, self.BrokerQuantities
        )

    def GetSignedAmount(self) -> float:
        if self.Type in [
            UserStrategyActionType.ADD_FUNDS,
            UserStrategyActionType.INITIAL_INVESTMENT,
        ]:
            return abs(self.Amount)
        elif self.Type == UserStrategyActionType.WITHDRAW_FUNDS:
            asset_value = self.GetAssetValue()
            if decimal(self.Amount) >= decimal(asset_value):
                return -1.0 * asset_value
            else:
                buffer_amount = min(500.0, asset_value - self.Amount)
                if self.Amount < 0:
                    return float(decimal(-buffer_amount) + decimal(self.Amount))
                return float(
                    decimal(-1.0) * (decimal(self.Amount) + decimal(buffer_amount))
                )
        return self.Amount

    def GetPostMoney(self) -> float:
        if self.Type in [
            UserStrategyActionType.ADD_FUNDS,
            UserStrategyActionType.INITIAL_INVESTMENT,
        ]:
            return self.GetSignedAmount()
        asset_value = self.GetAssetValue()
        signed_amount = self.GetSignedAmount()
        logger.warning(
            f"AV: {asset_value}, CB: {self.CashBalance}, SA: {signed_amount}"
        )
        return float(
            max(
                decimal(0),
                decimal(asset_value)
                + decimal(self.CashBalance)
                + decimal(signed_amount),
            )
        )

    def GetOptimalPortfolio(self) -> StrategyActionResult:
        HANDLERS: dict[
            UserStrategyActionType, Callable[[StrategyActionResult], None]
        ] = {
            UserStrategyActionType.ADD_FUNDS: self._generate_add_funds_orders,
            UserStrategyActionType.INITIAL_INVESTMENT: self._generate_add_funds_orders,
            UserStrategyActionType.WITHDRAW_FUNDS: self._generate_withdraw_funds_orders,
            UserStrategyActionType.REBALANCE: self._generate_rebalance_orders,
            UserStrategyActionType.LIQUIDATE: self._generate_liquidate_orders,
            UserStrategyActionType.REPAIR: self._generate_repair_orders,
        }
        handler = HANDLERS.get(self.Type)
        if handler is None:
            raise ValueError(f"Unhandled action type: {self.Type!r}")
        result = StrategyActionResult()
        handler(result)
        return result

    # ------------------------------------------------------------------ private

    def _no_op_records(self) -> list[StrategyActionResultRecord]:
        """Return zero-order records for all current holdings (no-trade snapshot)."""
        return [
            StrategyActionResultRecord(
                ticker=a.ticker,
                pre_money_quantity=a.quantity,
                post_money_quantity=a.quantity,
                order_quantity=0,
            )
            for a in self.OpeningAssets
        ]

    def _broker_qty(self, ticker: str) -> float:
        return self.BrokerQuantities.get(ticker, 0)

    def _book_lookup(self) -> dict[str, tuple[int, float]]:
        return {a.ticker: (a.quantity, a.last_trade_price) for a in self.OpeningAssets}

    def _generate_add_funds_orders(self, result: StrategyActionResult) -> None:
        """
        ADD / INITIAL
        Buy to target weights using the full post-money value.
        Park any leftover cash in the cash-parking instrument.
        """
        weights = self.weightsData.weights
        if not weights:
            return

        post_money = self.GetPostMoney()
        book = self._book_lookup()
        balance = post_money

        for w in weights:
            allocated = float(decimal(post_money) * decimal(w.weight))
            post_qty = self._buy_qty(allocated, w.last_trade_price)
            pre_qty = book.pop(w.ticker, (0, 0.0))[0]
            actual = float(decimal(post_qty) * decimal(w.last_trade_price))
            balance -= actual

            logger.info(
                f"[INVEST] {w.ticker}: pre={pre_qty} post={post_qty}"
                f" allocated={actual:.2f}"
            )

            if post_qty != 0:
                result.records.append(
                    StrategyActionResultRecord(
                        ticker=w.ticker,
                        pre_money_quantity=pre_qty,
                        post_money_quantity=post_qty,
                        order_quantity=post_qty,
                        allocated_amount=actual,
                        last_trade_price=w.last_trade_price,
                    )
                )

        self._park_balance(result, balance)

    def _generate_repair_orders(self, result: StrategyActionResult) -> None:
        """
        REPAIR
        The portfolio is out of sync with broker reality (e.g. external sells,
        missed orders). Re-run a full rebalance against current broker quantities
        so the result always converges to target weights regardless of how the
        drift occurred.
        """
        self.BrokerQuantities = {
            ticker: qty for ticker, qty in self.BrokerQuantities.items() if qty > 0
        }
        self._generate_rebalance_orders(result)

    def _generate_withdraw_funds_orders(self, result: StrategyActionResult) -> None:
        logger.info(
            f"[{self.Type}] Pre-Amount: {self.Amount:.2f},"
            f" Pre-CashBalance: {self.CashBalance:.2f}"
        )
        cash_offset = min(self.CashBalance, self.Amount)
        remaining = self.Amount - cash_offset
        result.amount_offset = cash_offset
        logger.info(
            f"[{self.Type}] Offset: {result.amount_offset:.2f},"
            f" Remaining: {remaining:.2f}"
        )

        if math.floor(self.Amount) == 0:
            logger.info(f"[{self.Type}] Fully offset against cash")
            result.b_needs_execution = False
            result.records.extend(self._no_op_records())
            return

        book = self._book_lookup()
        remaining = self._sell_parking_asset(result, book, remaining)

        if self.OpeningAssets and remaining > 0:
            self._sell_pro_rata(result, book, remaining)

    def _generate_rebalance_orders(self, result: StrategyActionResult) -> None:
        weights = self.weightsData.weights
        if not weights:
            return

        post_money = self.GetPostMoney()
        book = self._book_lookup()  # consumed as weights are processed
        balance = post_money

        for w in weights:
            pre_qty = book.pop(w.ticker, (0, 0.0))[0]
            allocated = float(decimal(post_money) * decimal(w.weight))
            post_qty = self._buy_qty(allocated, w.last_trade_price)
            delta = post_qty - pre_qty
            sale_value = float(decimal(post_qty) * decimal(w.last_trade_price))
            balance -= sale_value

            if delta == 0:
                continue

            broker_qty = self._broker_qty(w.ticker)
            if post_qty == 0:
                order_qty = -pre_qty
            elif delta < 0 and broker_qty > 0:
                order_qty = max(delta, -broker_qty)  # don't over-sell vs broker
            else:
                order_qty = delta

            logger.info(
                f"[{self.Type}] {w.ticker}: pre={pre_qty} post={post_qty}"
                f" order={order_qty}"
            )
            result.records.append(
                StrategyActionResultRecord(
                    ticker=w.ticker,
                    pre_money_quantity=pre_qty,
                    post_money_quantity=max(0, pre_qty + order_qty),
                    order_quantity=order_qty,
                    allocated_amount=sale_value,
                    last_trade_price=w.last_trade_price,
                )
            )

        # anything left in `book` is no longer in the target weights
        self._exit_stale_positions(result, book)
        self._park_balance(result, balance)

    def _generate_liquidate_orders(self, result: StrategyActionResult) -> None:
        """
        LIQUIDATE
        Sell every open position in full, capped to broker-confirmed quantities.
        """
        for asset in self.OpeningAssets:
            if asset.quantity == 0:
                continue
            safe_qty = self._safe_sell(
                asset.quantity, asset.quantity, self._broker_qty(asset.ticker)
            )
            if safe_qty == 0:
                continue
            result.records.append(
                StrategyActionResultRecord(
                    ticker=asset.ticker,
                    pre_money_quantity=asset.quantity,
                    post_money_quantity=0,
                    order_quantity=-safe_qty,
                    last_trade_price=asset.last_trade_price,
                )
            )

    # Process sub routines
    def _sell_parking_asset(
        self,
        result: StrategyActionResult,
        book: dict[str, tuple[int, float]],
        remaining: float,
    ) -> float:
        """
        Sell the cash-parking ticker first to partially or fully cover `remaining`.
        Returns the updated remaining amount (reduced by proceeds from the sale).
        Uses tight slippage so the parking asset fully absorbs what it can.
        """
        book_qty = book.get(self.CashParkingTicker, (0, 0.0))[0]
        if book_qty == 0:
            return remaining

        broker_qty = self._broker_qty(self.CashParkingTicker)
        for asset in self.OpeningAssets:
            if asset.ticker != self.CashParkingTicker or asset.quantity == 0:
                continue

            allocated = min(asset.Value, remaining)
            desired = self._sell_qty(allocated, asset.last_trade_price)
            safe_qty = self._safe_sell(desired, book_qty, broker_qty)
            if safe_qty == 0:
                break

            order_qty = -safe_qty
            sale_value = float(decimal(order_qty) * decimal(asset.last_trade_price))
            result.records.append(
                StrategyActionResultRecord(
                    ticker=asset.ticker,
                    pre_money_quantity=asset.quantity,
                    post_money_quantity=max(0, asset.quantity + order_qty),
                    order_quantity=order_qty,
                    allocated_amount=sale_value,
                    last_trade_price=asset.last_trade_price,
                )
            )
            remaining += sale_value  # sale_value is -ve → reduces remaining target
            logger.info(
                f"[PARK] Parking sold: {sale_value:.2f}, Remaining={remaining:.2f}"
            )
            break  # only one parking-ticker record ever exists

        return remaining

    def _sell_pro_rata(
        self,
        result: StrategyActionResult,
        book: dict[str, tuple[int, float]],
        remaining: float,
    ) -> None:
        """
        Sell non-parking assets proportional to their current portfolio weight.
        Uses wide slippage for a conservative share-count estimate.
        """
        for asset in self.OpeningAssets:
            if asset.ticker == self.CashParkingTicker:
                continue
            pre_qty = book.get(asset.ticker, (0, 0.0))[0]
            if pre_qty == 0:
                continue

            implied_weight = (
                decimal(pre_qty) * decimal(asset.last_trade_price)
            ) / decimal(remaining)
            allocated = float(decimal(remaining) * implied_weight)
            desired = math.ceil(
                decimal(allocated) / (decimal(asset.last_trade_price) * decimal(1.002))
            )
            safe_qty = self._safe_sell(desired, pre_qty, self._broker_qty(asset.ticker))
            if safe_qty == 0:
                continue
            sale_value = float(decimal(safe_qty) * decimal(asset.last_trade_price))
            order_qty = -safe_qty
            logger.info(
                f"[{self.Type}] {asset.ticker}: order={order_qty}"
                f" post={pre_qty + order_qty}"
            )
            result.records.append(
                StrategyActionResultRecord(
                    ticker=asset.ticker,
                    pre_money_quantity=pre_qty,
                    post_money_quantity=max(0, pre_qty + order_qty),
                    order_quantity=order_qty,
                    allocated_amount=sale_value,
                    last_trade_price=asset.last_trade_price,
                )
            )

    def _park_balance(self, result: StrategyActionResult, balance: float) -> None:
        """
        Buy the cash-parking instrument with any funds remaining after weight
        allocation.  If the ticker already has a record (e.g. from REBALANCE),
        the quantities are merged into that existing record.
        """
        logger.info(
            f"[PARK] balance={balance:.2f}, ltp={self.CashParkingLastTradePrice}"
        )
        if decimal(balance) <= decimal(self.CashParkingLastTradePrice):
            return

        post_qty = self._buy_qty(balance, self.CashParkingLastTradePrice)
        if post_qty == 0:
            return

        logger.info(f"[PARK] Ticker={self.CashParkingTicker}, qty={post_qty}")

        sale_value = float(decimal(post_qty) * decimal(self.CashParkingLastTradePrice))
        for rec in result.records:
            if rec.ticker == self.CashParkingTicker:
                rec.PostMoneyQuantity += post_qty
                rec.OrderQuantity += post_qty
                rec.allocated_amount += sale_value
                logger.info(
                    f"[PARK] Merged into existing record, qty={rec.post_money_quantity}"
                )
                return

        result.records.append(
            StrategyActionResultRecord(
                ticker=self.CashParkingTicker,
                pre_money_quantity=0,
                post_money_quantity=post_qty,
                order_quantity=post_qty,
                allocated_amount=sale_value,
                last_trade_price=self.CashParkingLastTradePrice,
            )
        )

    def _exit_stale_positions(
        self,
        result: StrategyActionResult,
        book: dict[str, tuple[int, float]],
    ) -> None:
        """
        Emit full-sell records for any tickers remaining in `book` after the
        weight loop has consumed every ticker present in the target weights.
        """
        for ticker, (qty, ltp) in book.items():
            if qty == 0:
                continue
            result.records.append(
                StrategyActionResultRecord(
                    ticker=ticker,
                    pre_money_quantity=qty,
                    post_money_quantity=0,
                    order_quantity=-qty,
                    last_trade_price=ltp,
                )
            )
