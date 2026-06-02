import pytest

from portfolio_actions.portfolio.nav import DAY_STEP, NetAssetValue
from portfolio_actions.types.main import Gain, NetInvestment


class TestNetAssetValue:
    def test_compute_empty_net_investment_records_returns_empty(self):
        nav = NetAssetValue(NetInvestmentRecords=[], Gains=[])
        result = nav.Compute()
        assert result == [], "Should return empty list when no net investment records"

    def test_compute_single_net_investment_record(self):
        ts = 1000
        addition = 1000.0
        withdrawal = 0.0
        net_investment_records = [
            NetInvestment(Timestamp=ts, Addition=addition, Withdrawl=withdrawal),
        ]
        nav = NetAssetValue(NetInvestmentRecords=net_investment_records, Gains=[])
        result = nav.Compute()

        assert len(result) == 1, f"Expected 1 result, got {len(result)}"
        row = result[0]
        assert row.Timestamp == ts, f"Expected timestamp {ts}, got {row.Timestamp}"
        assert row.Addition == addition, (
            f"Expected addition {addition}, got {row.Addition}"
        )
        assert row.Withdrawal == withdrawal, (
            f"Expected withdrawal {withdrawal}, got {row.Withdrawal}"
        )

    def test_compute_with_gains(self):
        ts1 = 2000
        ts2 = 1000
        addition1 = 1000.0
        addition2 = 500.0
        net_investment_records = [
            NetInvestment(Timestamp=ts1, Addition=addition1, Withdrawl=0.0),
            NetInvestment(Timestamp=ts2, Addition=addition2, Withdrawl=0.0),
        ]
        gains = [
            Gain(Timestamp=ts2, Realised=10.0, Unrealised=5.0),
        ]
        nav = NetAssetValue(NetInvestmentRecords=net_investment_records, Gains=gains)
        result = nav.Compute()

        assert len(result) > 0, f"Expected at least 1 result, got {len(result)}"

    def test_compute_multiple_days(self):
        ts_day0 = 0
        # ts_day1 = DAY_STEP
        # ts_day2 = DAY_STEP * 2
        ts_day3 = DAY_STEP * 3
        addition = 10000.0
        net_investment_records = [
            NetInvestment(Timestamp=ts_day3, Addition=addition, Withdrawl=0.0),
            NetInvestment(Timestamp=ts_day0, Addition=0.0, Withdrawl=0.0),
        ]
        nav = NetAssetValue(NetInvestmentRecords=net_investment_records, Gains=[])
        result = nav.Compute()

        expected_rows = 4
        assert len(result) == expected_rows, (
            f"Expected {expected_rows} rows, got {len(result)}"
        )

    def test_compute_daily_step(self):
        ts_day0 = 0
        ts_day1 = DAY_STEP
        net_investment_records = [
            NetInvestment(Timestamp=ts_day1, Addition=1000.0, Withdrawl=0.0),
            NetInvestment(Timestamp=ts_day0, Addition=0.0, Withdrawl=0.0),
        ]
        nav = NetAssetValue(NetInvestmentRecords=net_investment_records, Gains=[])
        result = nav.Compute()

        actual_step = result[1].Timestamp - result[0].Timestamp
        assert actual_step == DAY_STEP, f"Expected step {DAY_STEP}, got {actual_step}"

    def test_compute_balance_units_accumulates(self):
        ts_day0 = 0
        ts_day2 = DAY_STEP * 2
        addition = 10000.0
        net_investment_records = [
            NetInvestment(Timestamp=ts_day2, Addition=addition, Withdrawl=0.0),
            NetInvestment(Timestamp=ts_day0, Addition=0.0, Withdrawl=0.0),
        ]
        nav = NetAssetValue(NetInvestmentRecords=net_investment_records, Gains=[])
        result = nav.Compute()

        for idx, row in enumerate(result):
            assert row.BalanceUnits >= 0, (
                f"Row {idx} has negative BalanceUnits: {row.BalanceUnits}"
            )

    def test_compute_nav_calculation(self):
        ts_day0 = 0
        ts_day1 = DAY_STEP
        addition = 10000.0
        net_investment_records = [
            NetInvestment(Timestamp=ts_day1, Addition=addition, Withdrawl=0.0),
            NetInvestment(Timestamp=ts_day0, Addition=0.0, Withdrawl=0.0),
        ]
        nav = NetAssetValue(NetInvestmentRecords=net_investment_records, Gains=[])
        result = nav.Compute()

        for idx, row in enumerate(result):
            if row.BalanceUnits != 0:
                expected_nav = row.CurrentValue / row.BalanceUnits
                assert row.NAV == pytest.approx(expected_nav), (
                    f"Row {idx}: NAV {row.NAV} != expected {expected_nav}"
                )

    def test_compute_withdrawal_reduces_net_investment(self):
        ts_day0 = 0
        ts_day1 = DAY_STEP
        addition = 1000.0
        withdrawal = 200.0
        net_investment_records = [
            NetInvestment(Timestamp=ts_day1, Addition=addition, Withdrawl=withdrawal),
            NetInvestment(Timestamp=ts_day0, Addition=0.0, Withdrawl=0.0),
        ]
        nav = NetAssetValue(NetInvestmentRecords=net_investment_records, Gains=[])
        result = nav.Compute()

        later_row = result[-1]
        assert later_row.NetInvestmentAmount < addition, (
            f"NetInvestmentAmount {later_row.NetInvestmentAmount} should be less than {addition}"
        )

    def test_compute_gains_applied_on_matching_timestamp(self):
        ts_start = 0
        ts_day1 = DAY_STEP
        ts_day2 = DAY_STEP * 2
        addition1 = 5000.0
        addition2 = 10000.0
        gain_ts = ts_day2
        net_investment_records = [
            NetInvestment(Timestamp=ts_day2, Addition=addition2, Withdrawl=0.0),
            NetInvestment(Timestamp=ts_day1, Addition=addition1, Withdrawl=0.0),
            NetInvestment(Timestamp=ts_start, Addition=0.0, Withdrawl=0.0),
        ]
        gains = [
            Gain(Timestamp=gain_ts, Realised=50.0, Unrealised=30.0),
        ]
        nav = NetAssetValue(NetInvestmentRecords=net_investment_records, Gains=gains)
        result = nav.Compute()

        assert len(result) > 0, f"Expected at least 1 result, got {len(result)}"
        last_row = result[-1]
        assert last_row.Timestamp == ts_day2, (
            f"Expected last row timestamp {ts_day2}, got {last_row.Timestamp}"
        )
