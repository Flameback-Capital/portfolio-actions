import pytest

from portfolio_actions.types import (
    DAMApplication,
    DAMCustomerType,
    ISOCurrency,
    StrategyActionResult,
    StrategyActionResultRecord,
    StrategyAsset,
    StrategyReconciliation,
    TradeBalance,
    TradeBalancePositions,
    TradeRecord,
    TransactionType,
)


@pytest.fixture
def base_dam_app():
    return DAMApplication(
        CustomerType=DAMCustomerType.INDIVIDUAL,
        FlamebackId="FB001",
        FirstName="John",
        LastName="Doe",
        Email="john@example.com",
        CountryOfBirth="US",
        ResidenceState="CA",
        ResidenceCountry="US",
        bMultiCurrency=True,
        BaseCurrency=ISOCurrency.USD,
    )


class TestDAMCustomerType:
    def test_customer_types_exist(self):
        assert DAMCustomerType.INDIVIDUAL == "INDIVIDUAL", (
            "INDIVIDUAL customer type should exist"
        )
        assert DAMCustomerType.ORGANIZATION == "ORGANIZATION", (
            "ORGANIZATION customer type should exist"
        )


class TestISOCurrency:
    def test_currencies_exist(self):
        assert ISOCurrency.USD == "USD", "USD currency should exist"


class TestTransactionTypes:
    def test_transaction_types_exist(self):
        assert TransactionType.BUY == "BUY", "BUY transaction type should exist"
        assert TransactionType.SELL == "SELL", "SELL transaction type should exist"


class TestStrategyAsset:
    def test_value_calculation(self):
        ticker = "AAPL"
        quantity = 10
        last_trade_price = 150.0
        asset = StrategyAsset(
            Ticker=ticker, Quantity=quantity, LastTradePrice=last_trade_price
        )
        expected_value = quantity * last_trade_price
        assert asset.Value == expected_value, f"Asset value should be {expected_value}"

    def test_value_with_zero_price(self):
        quantity = 10
        last_trade_price = 0.0
        asset = StrategyAsset(
            Ticker="AAPL", Quantity=quantity, LastTradePrice=last_trade_price
        )
        assert asset.Value == 0.0, "Asset value should be zero when price is zero"


class TestStrategyReconciliation:
    def test_reconciliation_all_matched(self):
        ticker_a = "AAPL"
        ticker_b = "GOOG"
        qty_a = 10
        qty_b = 5
        assets = [
            StrategyAsset(Ticker=ticker_a, Quantity=qty_a, LastTradePrice=150.0),
            StrategyAsset(Ticker=ticker_b, Quantity=qty_b, LastTradePrice=2800.0),
        ]
        broker_quantities = {ticker_a: qty_a, ticker_b: qty_b}

        result = StrategyReconciliation.GetReconciliation(assets, broker_quantities)

        assert result.b_is_reconciled is True, (
            "All assets should be reconciled when broker quantities match"
        )
        assert len(result.records) == 2, (
            f"Expected 2 records, got {len(result.records)}"
        )
        assert result.records[0].missing_quantity == 0, (
            "First asset should have no missing quantity"
        )
        assert result.records[1].missing_quantity == 0, (
            "Second asset should have no missing quantity"
        )

    def test_reconciliation_missing_quantities(self):
        ticker = "AAPL"
        book_qty = 10
        broker_qty = 7
        assets = [
            StrategyAsset(Ticker=ticker, Quantity=book_qty, LastTradePrice=150.0),
        ]
        broker_quantities = {ticker: broker_qty}

        result = StrategyReconciliation.GetReconciliation(assets, broker_quantities)

        assert result.b_is_reconciled is False, (
            "Should not be reconciled when broker has fewer shares"
        )
        assert len(result.records) == 1, f"Expected 1 record, got {len(result.records)}"
        missing_qty = book_qty - broker_qty
        assert result.records[0].missing_quantity == missing_qty, (
            f"Missing quantity should be {missing_qty}"
        )
        assert result.records[0].book_quantity == book_qty, (
            f"Book quantity should be {book_qty}"
        )
        assert result.records[0].broker_quantity == broker_qty, (
            f"Broker quantity should be {broker_qty}"
        )

    def test_reconciliation_missing_ticker(self):
        ticker = "AAPL"
        book_qty = 10
        assets = [
            StrategyAsset(Ticker=ticker, Quantity=book_qty, LastTradePrice=150.0),
        ]
        broker_quantities = {}

        result = StrategyReconciliation.GetReconciliation(assets, broker_quantities)

        assert result.b_is_reconciled is False, (
            "Should not be reconciled when ticker is missing from broker"
        )
        assert result.records[0].missing_quantity == book_qty, (
            f"Missing quantity should be full book quantity {book_qty}"
        )
        assert result.records[0].broker_quantity == 0, (
            "Broker quantity should be zero for missing ticker"
        )


class TestDAMApplication:
    def test_customer_type_string_individual(self, base_dam_app):
        expected = "INDIVIDUAL"
        assert base_dam_app.CustomerTypeString() == expected, (
            f"Customer type string should be '{expected}'"
        )

    def test_customer_type_string_organization(self):
        app = DAMApplication(
            CustomerType=DAMCustomerType.ORGANIZATION,
            FlamebackId="FB001",
            FirstName="John",
            LastName="Doe",
            Email="john@example.com",
            CountryOfBirth="US",
            ResidenceState="CA",
            ResidenceCountry="US",
            bMultiCurrency=True,
            BaseCurrency=ISOCurrency.USD,
        )
        expected = "ORG"
        assert app.CustomerTypeString() == expected, (
            f"Customer type string should be '{expected}' for organization"
        )

    def test_base_currency_string(self, base_dam_app):
        expected = "USD"
        assert base_dam_app.BaseCurrencyString() == expected, (
            f"Base currency string should be '{expected}'"
        )


class TestTradeBalanceGenerate:
    def test_generate_single_buy(self):
        ticker = "AAPL"
        quantity = 10.0
        price = 100.0
        trades = [
            TradeRecord(
                TransactionType=TransactionType.BUY,
                Date=1000,
                Ticker=ticker,
                Quantity=quantity,
                Price=price,
            ),
        ]
        result = TradeBalance.Generate(trades)

        assert len(result) == 1, f"Expected 1 result, got {len(result)}"
        assert result[0].ticker == ticker, f"Ticker should be '{ticker}'"
        assert result[0].balance_quantity == quantity, (
            f"Balance quantity should be {quantity}"
        )
        assert result[0].average_price == price, f"Average price should be {price}"
        assert result[0].realised_gains == 0.0, (
            "Realised gains should be zero for single buy"
        )

    def test_generate_fifo_profit(self):
        ticker = "AAPL"
        buy_qty = 10.0
        buy_price = 100.0
        sell_qty = 5.0
        sell_price = 120.0
        expected_profit = (sell_price - buy_price) * sell_qty
        trades = [
            TradeRecord(
                TransactionType=TransactionType.BUY,
                Date=1000,
                Ticker=ticker,
                Quantity=buy_qty,
                Price=buy_price,
            ),
            TradeRecord(
                TransactionType=TransactionType.SELL,
                Date=2000,
                Ticker=ticker,
                Quantity=sell_qty,
                Price=sell_price,
            ),
        ]
        result = TradeBalance.Generate(trades)

        assert len(result) == 1, f"Expected 1 result, got {len(result)}"
        assert result[0].realised_gains == expected_profit, (
            f"Realised gains should be {expected_profit}"
        )
        remaining_qty = buy_qty - sell_qty
        assert result[0].balance_quantity == remaining_qty, (
            f"Balance quantity should be {remaining_qty}"
        )
        assert result[0].average_price == buy_price, (
            f"Average price should remain {buy_price}"
        )

    def test_generate_fifo_loss(self):
        ticker = "AAPL"
        buy_qty = 10.0
        buy_price = 100.0
        sell_qty = 5.0
        sell_price = 80.0
        expected_loss = (sell_price - buy_price) * sell_qty
        trades = [
            TradeRecord(
                TransactionType=TransactionType.BUY,
                Date=1000,
                Ticker=ticker,
                Quantity=buy_qty,
                Price=buy_price,
            ),
            TradeRecord(
                TransactionType=TransactionType.SELL,
                Date=2000,
                Ticker=ticker,
                Quantity=sell_qty,
                Price=sell_price,
            ),
        ]
        result = TradeBalance.Generate(trades)

        assert len(result) == 1, f"Expected 1 result, got {len(result)}"
        assert result[0].realised_gains == expected_loss, (
            f"Realised gains should be {expected_loss}"
        )

    def test_generate_multiple_tickers(self):
        ticker_a = "AAPL"
        ticker_b = "GOOG"
        trades = [
            TradeRecord(
                TransactionType=TransactionType.BUY,
                Date=1000,
                Ticker=ticker_a,
                Quantity=10,
                Price=100.0,
            ),
            TradeRecord(
                TransactionType=TransactionType.BUY,
                Date=1000,
                Ticker=ticker_b,
                Quantity=5,
                Price=2800.0,
            ),
        ]
        result = TradeBalance.Generate(trades)

        assert len(result) == 2, f"Expected 2 results, got {len(result)}"
        tickers = {r.ticker for r in result}
        expected_tickers = {ticker_a, ticker_b}
        assert tickers == expected_tickers, (
            f"Expected tickers {expected_tickers}, got {tickers}"
        )

    def test_generate_multiple_buys_same_ticker(self):
        ticker = "AAPL"
        qty1 = 10.0
        price1 = 100.0
        qty2 = 10.0
        price2 = 110.0
        total_qty = qty1 + qty2
        expected_avg = (qty1 * price1 + qty2 * price2) / total_qty
        trades = [
            TradeRecord(
                TransactionType=TransactionType.BUY,
                Date=1000,
                Ticker=ticker,
                Quantity=qty1,
                Price=price1,
            ),
            TradeRecord(
                TransactionType=TransactionType.BUY,
                Date=1500,
                Ticker=ticker,
                Quantity=qty2,
                Price=price2,
            ),
        ]
        result = TradeBalance.Generate(trades)

        assert len(result) == 1, f"Expected 1 result, got {len(result)}"
        assert result[0].balance_quantity == total_qty, (
            f"Balance quantity should be {total_qty}"
        )
        assert result[0].average_price == pytest.approx(expected_avg), (
            f"Average price should be {expected_avg}"
        )


class TestTradeBalancePositions:
    def test_invested_amount_property(self):
        last_traded_price = 150.0
        balance_quantity = 10.0
        positions = TradeBalancePositions(
            TickerName="AAPL",
            Ticker="AAPL",
            LastTradedPrice=last_traded_price,
            BalanceQuantity=balance_quantity,
            AveragePrice=100.0,
        )
        expected = last_traded_price * balance_quantity
        assert positions.InvestedAmount == pytest.approx(expected), (
            f"Invested amount should be {expected}"
        )

    def test_current_value_property(self):
        last_traded_price = 150.0
        balance_quantity = 10.0
        positions = TradeBalancePositions(
            TickerName="AAPL",
            Ticker="AAPL",
            LastTradedPrice=last_traded_price,
            BalanceQuantity=balance_quantity,
            AveragePrice=100.0,
        )
        expected = last_traded_price * balance_quantity
        assert positions.CurrentValue == pytest.approx(expected), (
            f"Current value should be {expected}"
        )

    def test_unrealised_gains_property(self):
        last_traded_price = 150.0
        balance_quantity = 10.0
        avg_price = 100.0
        positions = TradeBalancePositions(
            TickerName="AAPL",
            Ticker="AAPL",
            LastTradedPrice=last_traded_price,
            BalanceQuantity=balance_quantity,
            AveragePrice=avg_price,
        )
        expected = (last_traded_price - avg_price) * balance_quantity
        assert positions.UnrealisedGains == expected, (
            f"Unrealised gains should be {expected}"
        )

    def test_returns_zero_invested_amount(self):
        last_traded_price = 150.0
        balance_quantity = 0.0
        positions = TradeBalancePositions(
            TickerName="AAPL",
            Ticker="AAPL",
            LastTradedPrice=last_traded_price,
            BalanceQuantity=balance_quantity,
            AveragePrice=100.0,
        )
        assert positions.Returns == 0, (
            "Returns should be zero when invested amount is zero"
        )

    def test_returns_positive(self):
        last_traded_price = 150.0
        balance_quantity = 10.0
        avg_price = 100.0
        positions = TradeBalancePositions(
            TickerName="AAPL",
            Ticker="AAPL",
            LastTradedPrice=last_traded_price,
            BalanceQuantity=balance_quantity,
            AveragePrice=avg_price,
        )
        unrealised = (last_traded_price - avg_price) * balance_quantity
        invested = last_traded_price * balance_quantity
        expected = unrealised / invested
        assert positions.Returns == expected, f"Returns should be {expected}"


class TestStrategyActionResultRecord:
    def test_value_property(self):
        ticker = "AAPL"
        order_quantity = 5
        last_trade_price = 150.0
        record = StrategyActionResultRecord(
            Ticker=ticker,
            PreMoneyQuantity=10,
            PostMoneyQuantity=15,
            OrderQuantity=order_quantity,
            LastTradePrice=last_trade_price,
            AllocatedAmount=750.0,
        )
        expected_value = order_quantity * last_trade_price
        assert record.Value == expected_value, (
            f"Record value should be {expected_value}"
        )


class TestStrategyActionResult:
    def test_value_property_empty(self):
        result = StrategyActionResult()
        assert result.Value == 0.0, "Value should be zero for empty result"

    def test_value_property_with_records(self):
        order_qty1 = 5
        price1 = 150.0
        order_qty2 = 2
        price2 = 2800.0
        record1 = StrategyActionResultRecord(
            Ticker="AAPL",
            OrderQuantity=order_qty1,
            LastTradePrice=price1,
        )
        record2 = StrategyActionResultRecord(
            Ticker="GOOG",
            OrderQuantity=order_qty2,
            LastTradePrice=price2,
        )
        result = StrategyActionResult(Records=[record1, record2])
        expected_value = (order_qty1 * price1) + (order_qty2 * price2)
        assert result.Value == expected_value, (
            f"Result value should be {expected_value}"
        )
