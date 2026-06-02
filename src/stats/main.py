import math

from portfolio_actions.types.main import PriceSeries
from portfolio_actions.types.utils import decimal


class FinanceStatics:
    @staticmethod
    def PercentChange(series: list[PriceSeries]) -> list[PriceSeries]:
        result = []
        size = len(series)
        if size == 0:
            return result
        for i in range(size - 1):
            current = series[i]
            previous = series[i + 1]
            value = decimal(0)
            if previous.Value != 0:
                value = decimal(current.Value) / decimal(previous.Value) - decimal(1)
            result.append(PriceSeries(current.Timestamp, float(value)))
        return result

    @staticmethod
    def AbsoluteReturns(series: list[PriceSeries]) -> float:
        if not series:
            return 0.0
        back = series[-1].Value
        if back == 0:
            return 0.0
        result = decimal(series[0].Value) / decimal(back) - decimal(1)
        result_float = float(result)
        return (
            0.0
            if math.isnan(result_float) or math.isinf(result_float)
            else result_float
        )

    @staticmethod
    def AnnualisedReturns(
        series: list[PriceSeries], days: int, debug_tag: str = ""
    ) -> float:
        if days == 0 or not series:
            return 0.0
        ratio = decimal(365.0) / decimal(days)
        abs_returns = decimal(1) + decimal(FinanceStatics.AbsoluteReturns(series))
        result = float(pow(abs_returns, ratio) - decimal(1))
        return result

    @staticmethod
    def N_DayReturns(
        series: list[PriceSeries], days: int, debug_tag: str = ""
    ) -> float:
        if not series:
            return 0.0
        seconds_in_day = 60 * 60 * 24
        cutoff = series[0].Timestamp - days * seconds_in_day
        filtered: list[PriceSeries] = list(
            filter(lambda s: s.Timestamp >= cutoff, series)
        )
        return FinanceStatics.AbsoluteReturns(filtered)

    @staticmethod
    def Mean(series: list[PriceSeries]) -> float:
        if not series:
            return 0.0
        total = sum(decimal(s.Value) for s in series)
        return float(total / decimal(len(series)))

    @staticmethod
    def Variance(series: list[PriceSeries]) -> float:
        if not series:
            return 0.0
        percent_series = FinanceStatics.PercentChange(series)
        if not percent_series:
            return 0.0
        mean = decimal(FinanceStatics.Mean(percent_series))
        total = sum((decimal(s.Value) - mean) ** decimal(2) for s in percent_series)
        return float(total / decimal(len(percent_series)))

    @staticmethod
    def StandardDeviation(series: list[PriceSeries]) -> float:
        return math.sqrt(FinanceStatics.Variance(series))

    @staticmethod
    def AnnualisedStandardDeviation(series: list[PriceSeries]) -> float:
        return FinanceStatics.StandardDeviation(series) * math.sqrt(365)

    @staticmethod
    def MaxDrawdown(series: list[PriceSeries]) -> float:
        if not series:
            return 0.0
        drawdown = decimal(0)
        peak = decimal(series[-1].Value)
        for s in reversed(series[:-1]):
            if s.Value > float(peak):
                peak = decimal(s.Value)
            elif peak != 0:
                drawdown = min(drawdown, decimal(s.Value) / peak - decimal(1))
        return float(drawdown)

    @staticmethod
    def SharpeRatio(
        series: list[PriceSeries], days: int, risk_free_rate: float = 0.07
    ) -> float:
        if not series:
            return 0.0
        annual_returns = decimal(FinanceStatics.AnnualisedReturns(series, days))
        annual_std = decimal(FinanceStatics.AnnualisedStandardDeviation(series))
        if annual_std <= 0:
            return 0.0
        return float((annual_returns - decimal(risk_free_rate)) / annual_std)
