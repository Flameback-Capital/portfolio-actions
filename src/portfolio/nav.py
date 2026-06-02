from portfolio_actions.types import (
    Gain,
    NetAssetValueRow,
    NetInvestment,
    decimal,
)

DAY_STEP = 60 * 60 * 24


class NetAssetValue:
    def __init__(self, net_investment_records: list[NetInvestment], gains: list[Gain]):
        self.net_investment_records = net_investment_records
        self.gains = gains

    def Compute(self) -> list[NetAssetValueRow]:
        result = []
        if not self.net_investment_records:
            return result

        end_ts = self.net_investment_records[0].timestamp
        start_ts = self.net_investment_records[-1].timestamp

        if self.gains:
            end_ts = max(
                self.net_investment_records[-1].timestamp,
                self.gains[-1].timestamp,
            )
            start_ts = min(
                self.net_investment_records[0].timestamp, self.gains[0].timestamp
            )

        opening_cash = decimal(str(self.net_investment_records[0].addition)) - decimal(
            self.net_investment_records[0].withdrawal
        )
        opening_nav = (
            (opening_cash / (opening_cash / decimal(100.0)))
            if opening_cash > 0
            else decimal(0)
        )

        base_record = NetAssetValueRow(
            timestamp=start_ts,
            addition=self.net_investment_records[0].addition,
            withdrawal=self.net_investment_records[0].withdrawal,
            net_investment_amount=float(opening_cash),
            units_bought=float(opening_cash / decimal(100)),
            units_sold=0.0,
            balance_units=float(opening_cash / decimal(100)),
            realised=0.0,
            unrealised=0.0,
            current_value=float(opening_cash),
            nav=float(opening_nav),
        )
        result.append(base_record)

        gains_index = 0
        net_cash_index = 1
        index = 1

        while True:
            next_ts = start_ts + (DAY_STEP * index)
            if next_ts > end_ts:
                break

            prev_row = result[index - 1]
            row = NetAssetValueRow(timestamp=next_ts)

            if (
                gains_index < len(self.gains)
                and self.gains[gains_index].timestamp == next_ts
            ):
                row.realised = self.gains[gains_index].realised
                row.unrealised = self.gains[gains_index].unrealised
                gains_index += 1
            else:
                row.realised = prev_row.realised
                row.unrealised = prev_row.unrealised

            if (
                net_cash_index < len(self.net_investment_records)
                and self.net_investment_records[net_cash_index].timestamp == next_ts
            ):
                ref = self.net_investment_records[net_cash_index]
                row.addition = ref.addition
                row.withdrawal = ref.withdrawal
                row.net_investment_amount = float(
                    decimal(prev_row.net_investment_amount)
                    + decimal(ref.addition)
                    - decimal(ref.withdrawal)
                )
                net_cash_index += 1
            else:
                row.addition = 0.0
                row.withdrawal = 0.0
                row.net_investment_amount = prev_row.net_investment_amount

            prev_nav_decimal = decimal(prev_row.nav)
            if prev_nav_decimal == 0:
                row.units_bought = 0.0
                row.units_sold = 0.0
            else:
                row.units_bought = float(decimal(row.addition) / prev_nav_decimal)
                row.units_sold = float(decimal(row.withdrawal) / prev_nav_decimal)

            row.balance_units = float(
                decimal(prev_row.balance_units)
                + decimal(row.units_bought)
                - decimal(row.units_sold)
            )
            row.current_value = float(
                decimal(row.net_investment_amount)
                + decimal(row.realised)
                + decimal(row.unrealised)
            )
            balance_units_decimal = decimal(row.balance_units)
            row.nav = float(
                decimal(row.current_value) / balance_units_decimal
                if balance_units_decimal != 0
                else 0
            )

            result.append(row)
            index += 1

        return result
