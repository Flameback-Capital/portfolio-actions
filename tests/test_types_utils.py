import pytest

from portfolio_actions.types.main import TradeBalancePositions
from portfolio_actions.types.utils import (
    asdict_with_properties,
    weighted_average,
)


class TestWeightedAverage:
    def test_both_weights_zero_returns_zero(self):
        result = weighted_average(0, 10.0, 0, 20.0)
        assert result == 0.0

    def test_equal_weights_returns_simple_average(self):
        result = weighted_average(1.0, 10.0, 1.0, 20.0)
        assert result == 15.0

    def test_different_weights_returns_weighted_result(self):
        result = weighted_average(2.0, 10.0, 1.0, 20.0)
        assert result == (20.0 + 20.0) / 3.0

    def test_zero_second_weight_returns_first_value(self):
        result = weighted_average(5.0, 100.0, 0.0, 50.0)
        assert result == 100.0

    def test_zero_first_weight_returns_second_value(self):
        result = weighted_average(0.0, 100.0, 5.0, 50.0)
        assert result == 50.0


class TestAsdictWithProperties:
    def test_raises_error_for_non_dataclass(self):
        with pytest.raises(ValueError, match="Instance is not a dataclass"):
            asdict_with_properties("not a dataclass")

    def test_includes_property_values_in_result(self):

        positions = TradeBalancePositions(
            TickerName="AAPL",
            Ticker="AAPL",
            LastTradedPrice=150.0,
            BalanceQuantity=10.0,
            AveragePrice=100.0,
        )

        result = asdict_with_properties(positions)

        assert "InvestedAmount" in result
        assert "CurrentValue" in result
        assert "UnrealisedGains" in result
        assert "Returns" in result
        assert result["InvestedAmount"] == 1500.0
        assert result["CurrentValue"] == 1500.0
        assert result["UnrealisedGains"] == 500.0
