import pytest

from portfolio_actions.portfolio.nav import DAY_STEP, NetAssetValue
from portfolio_actions.types import Gain, NetInvestment


class TestNetAssetValue:
    def test_compute_empty_net_investment_records_returns_empty(self):
        nav = NetAssetValue(net_investment_records=[], gains=[])
        result = nav.Compute()
        assert result == [], "Should return empty list when no net investment records"

    def test_compute_single_net_investment_record(self):
        ts = 1000
        addition = 1000.0
        withdrawal = 0.0
        net_investment_records = [
            NetInvestment(timestamp=ts, addition=addition, withdrawal=withdrawal),
        ]
        nav = NetAssetValue(net_investment_records=net_investment_records, gains=[])
        result = nav.Compute()

        assert len(result) == 1, f"Expected 1 result, got {len(result)}"
        row = result[0]
        assert row.timestamp == ts, f"Expected timestamp {ts}, got {row.timestamp}"
        assert row.addition == addition, (
            f"Expected addition {addition}, got {row.addition}"
        )
        assert row.withdrawal == withdrawal, (
            f"Expected withdrawal {withdrawal}, got {row.withdrawal}"
        )

    def test_compute_with_gains(self):
        ts1 = 2000
        ts2 = 1000
        addition1 = 1000.0
        addition2 = 500.0
        net_investment_records = [
            NetInvestment(timestamp=ts1, addition=addition1, withdrawal=0.0),
            NetInvestment(timestamp=ts2, addition=addition2, withdrawal=0.0),
        ]
        gains = [
            Gain(timestamp=ts2, realised=10.0, unrealised=5.0),
        ]
        nav = NetAssetValue(net_investment_records=net_investment_records, gains=gains)
        result = nav.Compute()

        assert len(result) > 0, f"Expected at least 1 result, got {len(result)}"

    def test_compute_multiple_days(self):
        ts_day0 = 0
        # ts_day1 = DAY_STEP
        # ts_day2 = DAY_STEP * 2
        ts_day3 = DAY_STEP * 3
        addition = 10000.0
        net_investment_records = [
            NetInvestment(timestamp=ts_day3, addition=addition, withdrawal=0.0),
            NetInvestment(timestamp=ts_day0, addition=0.0, withdrawal=0.0),
        ]
        nav = NetAssetValue(net_investment_records=net_investment_records, gains=[])
        result = nav.Compute()

        expected_rows = 4
        assert len(result) == expected_rows, (
            f"Expected {expected_rows} rows, got {len(result)}"
        )

    def test_compute_daily_step(self):
        ts_day0 = 0
        ts_day1 = DAY_STEP
        net_investment_records = [
            NetInvestment(timestamp=ts_day1, addition=1000.0, withdrawal=0.0),
            NetInvestment(timestamp=ts_day0, addition=0.0, withdrawal=0.0),
        ]
        nav = NetAssetValue(net_investment_records=net_investment_records, gains=[])
        result = nav.Compute()

        actual_step = result[1].timestamp - result[0].timestamp
        assert actual_step == DAY_STEP, f"Expected step {DAY_STEP}, got {actual_step}"

    def test_compute_balance_units_accumulates(self):
        ts_day0 = 0
        ts_day2 = DAY_STEP * 2
        addition = 10000.0
        net_investment_records = [
            NetInvestment(timestamp=ts_day2, addition=addition, withdrawal=0.0),
            NetInvestment(timestamp=ts_day0, addition=0.0, withdrawal=0.0),
        ]
        nav = NetAssetValue(net_investment_records=net_investment_records, gains=[])
        result = nav.Compute()

        for idx, row in enumerate(result):
            assert row.balance_units >= 0, (
                f"Row {idx} has negative balance_units: {row.balance_units}"
            )

    def test_compute_nav_calculation(self):
        ts_day0 = 0
        ts_day1 = DAY_STEP
        addition = 10000.0
        net_investment_records = [
            NetInvestment(timestamp=ts_day1, addition=addition, withdrawal=0.0),
            NetInvestment(timestamp=ts_day0, addition=0.0, withdrawal=0.0),
        ]
        nav = NetAssetValue(net_investment_records=net_investment_records, gains=[])
        result = nav.Compute()

        for idx, row in enumerate(result):
            if row.balance_units != 0:
                expected_nav = row.current_value / row.balance_units
                assert row.nav == pytest.approx(expected_nav), (
                    f"Row {idx}: nav {row.nav} != expected {expected_nav}"
                )

    def test_compute_withdrawal_reduces_net_investment(self):
        ts_day0 = 0
        ts_day1 = DAY_STEP
        addition = 1000.0
        withdrawal = 200.0
        net_investment_records = [
            NetInvestment(timestamp=ts_day1, addition=addition, withdrawal=withdrawal),
            NetInvestment(timestamp=ts_day0, addition=0.0, withdrawal=0.0),
        ]
        nav = NetAssetValue(net_investment_records=net_investment_records, gains=[])
        result = nav.Compute()

        later_row = result[-1]
        assert later_row.net_investment_amount < addition, (
            f"net_investment_amount {later_row.net_investment_amount} should be less than {addition}"
        )

    def test_compute_gains_applied_on_matching_timestamp(self):
        ts_start = 0
        ts_day1 = DAY_STEP
        ts_day2 = DAY_STEP * 2
        addition1 = 5000.0
        addition2 = 10000.0
        gain_ts = ts_day2
        net_investment_records = [
            NetInvestment(timestamp=ts_day2, addition=addition2, withdrawal=0.0),
            NetInvestment(timestamp=ts_day1, addition=addition1, withdrawal=0.0),
            NetInvestment(timestamp=ts_start, addition=0.0, withdrawal=0.0),
        ]
        gains = [
            Gain(timestamp=gain_ts, realised=50.0, unrealised=30.0),
        ]
        nav = NetAssetValue(net_investment_records=net_investment_records, gains=gains)
        result = nav.Compute()

        assert len(result) > 0, f"Expected at least 1 result, got {len(result)}"
        last_row = result[-1]
        assert last_row.timestamp == ts_day2, (
            f"Expected last row timestamp {ts_day2}, got {last_row.timestamp}"
        )
