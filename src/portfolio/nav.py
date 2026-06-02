from portfolio_actions.types.main import (
    Gain,
    NetAssetValueRow,
    NetInvestment,
)
from portfolio_actions.types.utils import decimal

DAY_STEP = 60 * 60 * 24


class NetAssetValue:
    def __init__(self, NetInvestmentRecords: list[NetInvestment], Gains: list[Gain]):
        self.NetInvestmentRecords = NetInvestmentRecords
        self.Gains = Gains

    def Compute(self) -> list[NetAssetValueRow]:
        result = []
        if not self.NetInvestmentRecords:
            return result

        EndTs = self.NetInvestmentRecords[0].Timestamp
        StartTs = self.NetInvestmentRecords[-1].Timestamp

        if self.Gains:
            EndTs = max(
                self.NetInvestmentRecords[-1].Timestamp,
                self.Gains[-1].Timestamp,
            )
            StartTs = min(
                self.NetInvestmentRecords[0].Timestamp, self.Gains[0].Timestamp
            )

        opening_cash = decimal(str(self.NetInvestmentRecords[0].Addition)) - decimal(
            self.NetInvestmentRecords[0].Withdrawl
        )
        opening_nav = (
            (opening_cash / (opening_cash / decimal(100.0)))
            if opening_cash > 0
            else decimal(0)
        )

        base_record = NetAssetValueRow(
            Timestamp=StartTs,
            Addition=self.NetInvestmentRecords[0].Addition,
            Withdrawal=self.NetInvestmentRecords[0].Withdrawl,
            NetInvestmentAmount=float(opening_cash),
            UnitsBought=float(opening_cash / decimal(100)),
            UnitsSold=0.0,
            BalanceUnits=float(opening_cash / decimal(100)),
            Realised=0.0,
            Unrealised=0.0,
            CurrentValue=float(opening_cash),
            NAV=float(opening_nav),
        )
        result.append(base_record)

        gains_index = 0
        net_cash_index = 1
        index = 1

        while True:
            next_ts = StartTs + (DAY_STEP * index)
            if next_ts > EndTs:
                break

            prev_row = result[index - 1]
            row = NetAssetValueRow(Timestamp=next_ts)

            if (
                gains_index < len(self.Gains)
                and self.Gains[gains_index].Timestamp == next_ts
            ):
                row.Realised = self.Gains[gains_index].Realised
                row.Unrealised = self.Gains[gains_index].Unrealised
                gains_index += 1
            else:
                row.Realised = prev_row.Realised
                row.Unrealised = prev_row.Unrealised

            if (
                net_cash_index < len(self.NetInvestmentRecords)
                and self.NetInvestmentRecords[net_cash_index].Timestamp == next_ts
            ):
                ref = self.NetInvestmentRecords[net_cash_index]
                row.Addition = ref.Addition
                row.Withdrawal = ref.Withdrawl
                row.NetInvestmentAmount = float(
                    decimal(prev_row.NetInvestmentAmount)
                    + decimal(ref.Addition)
                    - decimal(ref.Withdrawl)
                )
                net_cash_index += 1
            else:
                row.Addition = 0.0
                row.Withdrawal = 0.0
                row.NetInvestmentAmount = prev_row.NetInvestmentAmount

            prev_nav_decimal = decimal(prev_row.NAV)
            if prev_nav_decimal == 0:
                row.UnitsBought = 0.0
                row.UnitsSold = 0.0
            else:
                row.UnitsBought = float(decimal(row.Addition) / prev_nav_decimal)
                row.UnitsSold = float(decimal(row.Withdrawal) / prev_nav_decimal)

            row.BalanceUnits = float(
                decimal(prev_row.BalanceUnits)
                + decimal(row.UnitsBought)
                - decimal(row.UnitsSold)
            )
            row.CurrentValue = float(
                decimal(row.NetInvestmentAmount)
                + decimal(row.Realised)
                + decimal(row.Unrealised)
            )
            balance_units_decimal = decimal(row.BalanceUnits)
            row.NAV = float(
                decimal(row.CurrentValue) / balance_units_decimal
                if balance_units_decimal != 0
                else 0
            )

            result.append(row)
            index += 1

        return result
