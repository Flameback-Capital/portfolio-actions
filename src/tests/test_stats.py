import math

import pytest

from portfolio_actions.stats.main import FinanceStatics
from portfolio_actions.types import PriceSeries


class TestFinanceStaticsPercentChange:
    def test_empty_series_returns_empty(self):
        result = FinanceStatics.PercentChange([])
        assert result == []

    def test_single_item_returns_empty(self):
        series = [PriceSeries(timestamp=1000, value=100.0)]
        result = FinanceStatics.PercentChange(series)
        assert result == []

    def test_two_items_calculates_change(self):
        newer_ts = 2000
        older_ts = 1000
        newer_val = 110.0
        older_val = 100.0
        series = [
            PriceSeries(timestamp=newer_ts, value=newer_val),
            PriceSeries(timestamp=older_ts, value=older_val),
        ]
        result = FinanceStatics.PercentChange(series)
        assert len(result) == 1
        change = result[0]
        assert change.timestamp == newer_ts
        assert change.value == pytest.approx(0.1)

    def test_multiple_items(self):
        ts1 = 4000
        ts2 = 3000
        ts3 = 2000
        ts4 = 1000
        val1 = 120.0
        val2 = 110.0
        val3 = 100.0
        val4 = 80.0
        series = [
            PriceSeries(timestamp=ts1, value=val1),
            PriceSeries(timestamp=ts2, value=val2),
            PriceSeries(timestamp=ts3, value=val3),
            PriceSeries(timestamp=ts4, value=val4),
        ]
        result = FinanceStatics.PercentChange(series)
        assert len(result) == 3
        assert result[0].value == pytest.approx(val1 / val2 - 1)
        assert result[1].value == pytest.approx(val2 / val3 - 1)
        assert result[2].value == pytest.approx(val3 / val4 - 1)

    def test_zero_previous_value(self):
        series = [
            PriceSeries(timestamp=2000, value=100.0),
            PriceSeries(timestamp=1000, value=0.0),
        ]
        result = FinanceStatics.PercentChange(series)
        assert result[0].value == pytest.approx(0.0)


class TestFinanceStaticsAbsoluteReturns:
    def test_empty_series_returns_zero(self):
        result = FinanceStatics.AbsoluteReturns([])
        assert result == pytest.approx(0.0)

    def test_zero_back_value_returns_zero(self):
        series = [
            PriceSeries(timestamp=2000, Value=100.0),
            PriceSeries(timestamp=1000, Value=0.0),
        ]
        result = FinanceStatics.AbsoluteReturns(series)
        assert result == pytest.approx(0.0)

    def test_positive_returns(self):
        series = [
            PriceSeries(timestamp=2000, Value=120.0),
            PriceSeries(timestamp=1000, value=100.0),
        ]
        result = FinanceStatics.AbsoluteReturns(series)
        assert result == pytest.approx(0.2)

    def test_negative_returns(self):
        series = [
            PriceSeries(timestamp=2000, Value=80.0),
            PriceSeries(timestamp=1000, value=100.0),
        ]
        result = FinanceStatics.AbsoluteReturns(series)
        assert result == pytest.approx(-0.2)

    def test_nan_returns_zero(self):
        series = [
            PriceSeries(timestamp=2000, Value=float("nan")),
            PriceSeries(timestamp=1000, value=100.0),
        ]
        result = FinanceStatics.AbsoluteReturns(series)
        assert result == pytest.approx(0.0)

    def test_inf_returns_zero(self):
        series = [
            PriceSeries(timestamp=2000, Value=float("inf")),
            PriceSeries(timestamp=1000, value=100.0),
        ]
        result = FinanceStatics.AbsoluteReturns(series)
        assert result == pytest.approx(0.0)


class TestFinanceStaticsAnnualisedReturns:
    def test_zero_days_returns_zero(self):
        series = [
            PriceSeries(timestamp=2000, Value=120.0),
            PriceSeries(timestamp=1000, value=100.0),
        ]
        result = FinanceStatics.AnnualisedReturns(series, days=0)
        assert result == pytest.approx(0.0)

    def test_empty_series_returns_zero(self):
        result = FinanceStatics.AnnualisedReturns([], days=365)
        assert result == pytest.approx(0.0)

    def test_one_year_returns_same_as_absolute(self):
        seconds_in_day = 24 * 60 * 60
        days = 365
        start_val = 100.0
        end_val = 120.0
        series = [
            PriceSeries(timestamp=days * seconds_in_day, Value=end_val),
            PriceSeries(timestamp=0, Value=start_val),
        ]
        result = FinanceStatics.AnnualisedReturns(series, days=days)
        assert result == pytest.approx(0.2)


class TestFinanceStaticsNDayReturns:
    def test_empty_series_returns_zero(self):
        result = FinanceStatics.N_DayReturns([], days=30)
        assert result == pytest.approx(0.0)

    def test_returns_filtered_series_absolute(self):
        seconds_in_day = 24 * 60 * 60
        series = [
            PriceSeries(timestamp=4 * seconds_in_day, Value=120.0),
            PriceSeries(timestamp=3 * seconds_in_day, Value=110.0),
            PriceSeries(timestamp=2 * seconds_in_day, Value=100.0),
            PriceSeries(timestamp=1 * seconds_in_day, Value=90.0),
            PriceSeries(timestamp=0, Value=80.0),
        ]
        result = FinanceStatics.N_DayReturns(series, days=3)
        newest = series[0].value
        cutoff = series[3].value
        expected = newest / cutoff - 1
        assert result == pytest.approx(expected)


class TestFinanceStaticsMean:
    def test_empty_series_returns_zero(self):
        result = FinanceStatics.Mean([])
        assert result == pytest.approx(0.0)

    def test_single_value(self):
        series = [PriceSeries(timestamp=1000, Value=10.0)]
        result = FinanceStatics.Mean(series)
        assert result == pytest.approx(10.0)

    def test_multiple_values(self):
        series = [
            PriceSeries(timestamp=3000, Value=10.0),
            PriceSeries(timestamp=2000, Value=20.0),
            PriceSeries(timestamp=1000, Value=30.0),
        ]
        result = FinanceStatics.Mean(series)
        assert result == pytest.approx(20.0)


class TestFinanceStaticsVariance:
    def test_empty_series_returns_zero(self):
        result = FinanceStatics.Variance([])
        assert result == pytest.approx(0.0)

    def test_single_element_percent_series_returns_zero(self):
        series = [
            PriceSeries(timestamp=2000, Value=100.0),
            PriceSeries(timestamp=1000, Value=80.0),
        ]
        result = FinanceStatics.Variance(series)
        assert result == pytest.approx(0.0)

    def test_variance_calculation(self):
        series = [
            PriceSeries(timestamp=3000, Value=110.0),
            PriceSeries(timestamp=2000, Value=100.0),
            PriceSeries(timestamp=1000, Value=90.0),
        ]
        result = FinanceStatics.Variance(series)
        assert result >= 0


class TestFinanceStaticsStandardDeviation:
    def test_empty_series_returns_zero(self):
        result = FinanceStatics.StandardDeviation([])
        assert result == pytest.approx(0.0)

    def test_non_empty_series(self):
        series = [
            PriceSeries(timestamp=3000, Value=110.0),
            PriceSeries(timestamp=2000, Value=100.0),
            PriceSeries(timestamp=1000, Value=90.0),
        ]
        result = FinanceStatics.StandardDeviation(series)
        assert result >= 0


class TestFinanceStaticsAnnualisedStandardDeviation:
    def test_empty_series_returns_zero(self):
        result = FinanceStatics.AnnualisedStandardDeviation([])
        assert result == pytest.approx(0.0)

    def test_scaling(self):
        series = [
            PriceSeries(timestamp=3000, Value=110.0),
            PriceSeries(timestamp=2000, Value=100.0),
            PriceSeries(timestamp=1000, Value=90.0),
        ]
        ann_std = FinanceStatics.AnnualisedStandardDeviation(series)
        std = FinanceStatics.StandardDeviation(series)
        assert ann_std == pytest.approx(std * math.sqrt(365))


class TestFinanceStaticsMaxDrawdown:
    def test_empty_series_returns_zero(self):
        result = FinanceStatics.MaxDrawdown([])
        assert result == pytest.approx(0.0)

    def test_no_drawdown(self):
        oldest_val = 100.0
        mid_val = 120.0
        newest_val = 130.0
        series_desc = [
            PriceSeries(timestamp=4000, Value=newest_val),
            PriceSeries(timestamp=3000, Value=mid_val),
            PriceSeries(timestamp=2000, Value=mid_val - 10),
            PriceSeries(timestamp=1000, Value=oldest_val),
        ]
        result = FinanceStatics.MaxDrawdown(series_desc)
        assert result == pytest.approx(0.0)

    def test_drawdown_exists(self):
        series_desc = [
            PriceSeries(timestamp=4000, Value=80.0),
            PriceSeries(timestamp=3000, Value=120.0),
            PriceSeries(timestamp=2000, Value=100.0),
            PriceSeries(timestamp=1000, Value=90.0),
        ]
        peak = 120.0
        trough = 80.0
        expected_drawdown = trough / peak - 1
        result = FinanceStatics.MaxDrawdown(series_desc)
        assert result == pytest.approx(expected_drawdown)

    def test_peak_at_oldest(self):
        series = [
            PriceSeries(timestamp=4000, Value=90.0),
            PriceSeries(timestamp=3000, Value=80.0),
            PriceSeries(timestamp=2000, Value=70.0),
            PriceSeries(timestamp=1000, value=100.0),
        ]
        result = FinanceStatics.MaxDrawdown(series)
        assert result < 0


class TestFinanceStaticsSharpeRatio:
    def test_empty_series_returns_zero(self):
        result = FinanceStatics.SharpeRatio([], days=365)
        assert result == pytest.approx(0.0)

    def test_zero_annual_std_returns_zero(self):
        series = [
            PriceSeries(timestamp=365 * 24 * 60 * 60, Value=100.0),
            PriceSeries(timestamp=0, Value=100.0),
        ]
        result = FinanceStatics.SharpeRatio(series, days=365)
        assert result == pytest.approx(0.0)

    def test_positive_sharpe_ratio(self):
        seconds_in_day = 24 * 60 * 60
        days = 365
        risk_free_rate = 0.07
        series = [
            PriceSeries(timestamp=2 * days * seconds_in_day, Value=120.0),
            PriceSeries(timestamp=1 * days * seconds_in_day, Value=110.0),
            PriceSeries(timestamp=0, Value=100.0),
        ]
        result = FinanceStatics.SharpeRatio(
            series, days=days, risk_free_rate=risk_free_rate
        )
        assert result > 0

    def test_negative_sharpe_ratio(self):
        seconds_in_day = 24 * 60 * 60
        days = 365
        risk_free_rate = 0.07
        series = [
            PriceSeries(timestamp=2 * days * seconds_in_day, Value=100.0),
            PriceSeries(timestamp=1 * days * seconds_in_day, Value=110.0),
            PriceSeries(timestamp=0, Value=120.0),
        ]
        result = FinanceStatics.SharpeRatio(
            series, days=days, risk_free_rate=risk_free_rate
        )
        assert result < 0
