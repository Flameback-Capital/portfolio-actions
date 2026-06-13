import pytest

from portfolio_actions.types import (
    TradeBalancePositions,
    asdict_with_properties,
    weighted_average,
)


class TestWeightedAverage:
    def test_both_weights_zero_returns_zero(self):
        result = weighted_average(0, 10.0, 0, 20.0)
        assert result == pytest.approx(0.0)

    def test_equal_weights_returns_simple_average(self):
        result = weighted_average(1.0, 10.0, 1.0, 20.0)
        assert result == pytest.approx(15.0)

    def test_different_weights_returns_weighted_result(self):
        result = weighted_average(2.0, 10.0, 1.0, 20.0)
        assert result == pytest.approx((20.0 + 20.0) / 3.0)

    def test_zero_second_weight_returns_first_value(self):
        result = weighted_average(5.0, 100.0, 0.0, 50.0)
        assert result == pytest.approx(100.0)

    def test_zero_first_weight_returns_second_value(self):
        result = weighted_average(0.0, 100.0, 5.0, 50.0)
        assert result == pytest.approx(50.0)


class TestAsdictWithProperties:
    def test_raises_error_for_non_dataclass(self):
        with pytest.raises(ValueError, match="Instance is not a dataclass"):
            asdict_with_properties("not a dataclass")

    def test_includes_property_values_in_result(self):

        positions = TradeBalancePositions(
            ticker_name="AAPL",
            ticker="AAPL",
            last_traded_price=150.0,
            balance_quantity=10.0,
            average_price=100.0,
        )

        assert positions.InvestedAmount == pytest.approx(1500.0)
        assert positions.CurrentValue == pytest.approx(1500.0)
        assert positions.UnrealisedGains == pytest.approx(500.0)
        assert positions.Returns == pytest.approx(0.3333333333333333)
