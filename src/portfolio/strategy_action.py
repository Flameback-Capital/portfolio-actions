import logging
import math
from collections.abc import Callable

from portfolio_actions.types.main import (
    ActionType as UserStrategyActionType,
)
from portfolio_actions.types.main import (
    StrategyActionResult,
    StrategyActionResultRecord,
    StrategyAsset,
    StrategyReconciliation,
    StrategyWeights,
)
from portfolio_actions.types.utils import decimal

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
        self.WeightsData = WeightsData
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
                decimal(a.LastTradePrice) * decimal(a.Quantity)
                for a in self.OpeningAssets
            )
        )

    def BreachLowerBound(self) -> bool:
        if self.Type != UserStrategyActionType.ADD_FUNDS:
            return self.GetPostMoney() < self.WeightsData.MinimumInvestment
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
                Ticker=a.Ticker,
                PreMoneyQuantity=a.Quantity,
                PostMoneyQuantity=a.Quantity,
                OrderQuantity=0,
            )
            for a in self.OpeningAssets
        ]

    def _broker_qty(self, ticker: str) -> float:
        return self.BrokerQuantities.get(ticker, 0)

    def _book_lookup(self) -> dict[str, tuple[int, float]]:
        return {a.Ticker: (a.Quantity, a.LastTradePrice) for a in self.OpeningAssets}

    def _generate_add_funds_orders(self, result: StrategyActionResult) -> None:
        """
        ADD / INITIAL
        Buy to target weights using the full post-money value.
        Park any leftover cash in the cash-parking instrument.
        """
        weights = self.WeightsData.Weights
        if not weights:
            return

        post_money = self.GetPostMoney()
        book = self._book_lookup()
        balance = post_money

        for w in weights:
            allocated = float(decimal(post_money) * decimal(w.Weight))
            post_qty = self._buy_qty(allocated, w.LastTradePrice)
            pre_qty = book.pop(w.Ticker, (0, 0.0))[0]
            actual = float(decimal(post_qty) * decimal(w.LastTradePrice))
            balance -= actual

            logger.info(
                f"[INVEST] {w.Ticker}: pre={pre_qty} post={post_qty}"
                f" allocated={actual:.2f}"
            )

            if post_qty != 0:
                result.Records.append(
                    StrategyActionResultRecord(
                        Ticker=w.Ticker,
                        PreMoneyQuantity=pre_qty,
                        PostMoneyQuantity=post_qty,
                        OrderQuantity=post_qty,
                        AllocatedAmount=actual,
                        LastTradePrice=w.LastTradePrice,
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
        result.AmountOffset = cash_offset
        logger.info(
            f"[{self.Type}] Offset: {result.AmountOffset:.2f},"
            f" Remaining: {remaining:.2f}"
        )

        if math.floor(self.Amount) == 0:
            logger.info(f"[{self.Type}] Fully offset against cash")
            result.bNeedsExecution = False
            result.Records.extend(self._no_op_records())
            return

        book = self._book_lookup()
        remaining = self._sell_parking_asset(result, book, remaining)

        if self.OpeningAssets and remaining > 0:
            self._sell_pro_rata(result, book, remaining)

    def _generate_rebalance_orders(self, result: StrategyActionResult) -> None:
        weights = self.WeightsData.Weights
        if not weights:
            return

        post_money = self.GetPostMoney()
        book = self._book_lookup()  # consumed as weights are processed
        balance = post_money

        for w in weights:
            pre_qty = book.pop(w.Ticker, (0, 0.0))[0]
            allocated = float(decimal(post_money) * decimal(w.Weight))
            post_qty = self._buy_qty(allocated, w.LastTradePrice)
            delta = post_qty - pre_qty
            sale_value = float(decimal(post_qty) * decimal(w.LastTradePrice))
            balance -= sale_value

            if delta == 0:
                continue

            broker_qty = self._broker_qty(w.Ticker)
            if post_qty == 0:
                order_qty = -pre_qty
            elif delta < 0 and broker_qty > 0:
                order_qty = max(delta, -broker_qty)  # don't over-sell vs broker
            else:
                order_qty = delta

            logger.info(
                f"[{self.Type}] {w.Ticker}: pre={pre_qty} post={post_qty}"
                f" order={order_qty}"
            )
            result.Records.append(
                StrategyActionResultRecord(
                    Ticker=w.Ticker,
                    PreMoneyQuantity=pre_qty,
                    PostMoneyQuantity=max(0, pre_qty + order_qty),
                    OrderQuantity=order_qty,
                    AllocatedAmount=sale_value,
                    LastTradePrice=w.LastTradePrice,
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
            if asset.Quantity == 0:
                continue
            safe_qty = self._safe_sell(
                asset.Quantity, asset.Quantity, self._broker_qty(asset.Ticker)
            )
            if safe_qty == 0:
                continue
            result.Records.append(
                StrategyActionResultRecord(
                    Ticker=asset.Ticker,
                    PreMoneyQuantity=asset.Quantity,
                    PostMoneyQuantity=0,
                    OrderQuantity=-safe_qty,
                    LastTradePrice=asset.LastTradePrice,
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
            if asset.Ticker != self.CashParkingTicker or asset.Quantity == 0:
                continue

            allocated = min(asset.Value, remaining)
            desired = self._sell_qty(allocated, asset.LastTradePrice)
            safe_qty = self._safe_sell(desired, book_qty, broker_qty)
            if safe_qty == 0:
                break

            order_qty = -safe_qty
            sale_value = float(decimal(order_qty) * decimal(asset.LastTradePrice))
            result.Records.append(
                StrategyActionResultRecord(
                    Ticker=asset.Ticker,
                    PreMoneyQuantity=asset.Quantity,
                    PostMoneyQuantity=max(0, asset.Quantity + order_qty),
                    OrderQuantity=order_qty,
                    AllocatedAmount=sale_value,
                    LastTradePrice=asset.LastTradePrice,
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
            if asset.Ticker == self.CashParkingTicker:
                continue
            pre_qty = book.get(asset.Ticker, (0, 0.0))[0]
            if pre_qty == 0:
                continue

            implied_weight = (
                decimal(pre_qty) * decimal(asset.LastTradePrice)
            ) / decimal(remaining)
            allocated = float(decimal(remaining) * implied_weight)
            desired = math.ceil(
                decimal(allocated) / (decimal(asset.LastTradePrice) * decimal(1.002))
            )
            safe_qty = self._safe_sell(desired, pre_qty, self._broker_qty(asset.Ticker))
            if safe_qty == 0:
                continue
            sale_value = float(decimal(safe_qty) * decimal(asset.LastTradePrice))
            order_qty = -safe_qty
            logger.info(
                f"[{self.Type}] {asset.Ticker}: order={order_qty}"
                f" post={pre_qty + order_qty}"
            )
            result.Records.append(
                StrategyActionResultRecord(
                    Ticker=asset.Ticker,
                    PreMoneyQuantity=pre_qty,
                    PostMoneyQuantity=max(0, pre_qty + order_qty),
                    OrderQuantity=order_qty,
                    AllocatedAmount=sale_value,
                    LastTradePrice=asset.LastTradePrice,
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
        for rec in result.Records:
            if rec.Ticker == self.CashParkingTicker:
                rec.PostMoneyQuantity += post_qty
                rec.OrderQuantity += post_qty
                rec.AllocatedAmount += sale_value
                logger.info(
                    f"[PARK] Merged into existing record, qty={rec.PostMoneyQuantity}"
                )
                return

        result.Records.append(
            StrategyActionResultRecord(
                Ticker=self.CashParkingTicker,
                PreMoneyQuantity=0,
                PostMoneyQuantity=post_qty,
                OrderQuantity=post_qty,
                AllocatedAmount=sale_value,
                LastTradePrice=self.CashParkingLastTradePrice,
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
            result.Records.append(
                StrategyActionResultRecord(
                    Ticker=ticker,
                    PreMoneyQuantity=qty,
                    PostMoneyQuantity=0,
                    OrderQuantity=-qty,
                    LastTradePrice=ltp,
                )
            )
