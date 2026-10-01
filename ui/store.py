"""SQLite persistence for the paper-trading simulator.

Money is stored as TEXT so Decimals round-trip exactly.
"""

import datetime
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from src import StrategyWeight

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "simulator.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolios (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    parking_ticker TEXT NOT NULL,
    minimum_investment TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS weights (
    portfolio_id INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL,
    weight TEXT NOT NULL,
    PRIMARY KEY (portfolio_id, ticker)
);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY,
    portfolio_id INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    ts TEXT NOT NULL,
    action_type TEXT NOT NULL,
    amount TEXT NOT NULL,
    prices_json TEXT NOT NULL,
    result_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY,
    portfolio_id INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    action_id INTEGER NOT NULL REFERENCES actions(id) ON DELETE CASCADE,
    ts TEXT NOT NULL,
    side TEXT NOT NULL,
    ticker TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    price TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY,
    portfolio_id INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    action_id INTEGER NOT NULL REFERENCES actions(id) ON DELETE CASCADE,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    amount TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
"""


@dataclass(frozen=True, slots=True)
class Portfolio:
    id: int
    name: str
    parking_ticker: str
    minimum_investment: Decimal
    exchange: str


@dataclass(frozen=True, slots=True)
class TradeRow:
    id: int
    action_id: int
    ts: datetime.datetime
    side: str
    ticker: str
    quantity: int
    price: Decimal


@dataclass(frozen=True, slots=True)
class LedgerRow:
    id: int
    action_id: int
    ts: datetime.datetime
    kind: str
    amount: Decimal  # signed: + cash in, - cash out
    note: str


@dataclass(frozen=True, slots=True)
class ActionRow:
    id: int
    ts: datetime.datetime
    action_type: str
    amount: Decimal
    prices: dict[str, str]
    result: dict


class Store:
    def __init__(self, path: Path | str = DEFAULT_DB_PATH) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)
        # older databases used different ledger kinds; rename to production tags
        with self._conn:
            self._conn.execute(
                "UPDATE ledger SET kind = CASE kind"
                " WHEN 'DEPOSIT' THEN 'ADD_CASH'"
                " WHEN 'WITHDRAWAL' THEN 'WITHDRAW_CASH'"
                " WHEN 'BUY' THEN 'LONG_TRADE'"
                " WHEN 'SELL' THEN 'SHORT_TRADE'"
                " ELSE kind END"
            )

    @contextmanager
    def transaction(self):
        with self._conn:
            yield self._conn

    # --- portfolios --------------------------------------------------------

    def create_portfolio(
        self,
        name: str,
        parking_ticker: str,
        minimum_investment: Decimal,
        weights: list[StrategyWeight],
        exchange: str = "NSE",
    ) -> int:
        with self.transaction() as c:
            cur = c.execute(
                "INSERT INTO portfolios"
                " (name, parking_ticker, minimum_investment, exchange, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    name,
                    parking_ticker,
                    str(minimum_investment),
                    exchange,
                    _now().isoformat(),
                ),
            )
            portfolio_id = cur.lastrowid
            _write_weights(c, portfolio_id, weights)
        return portfolio_id

    def list_portfolios(self) -> list[Portfolio]:
        rows = self._conn.execute("SELECT * FROM portfolios ORDER BY id").fetchall()
        return [_portfolio(r) for r in rows]

    def get_portfolio(self, portfolio_id: int) -> Portfolio:
        row = self._conn.execute(
            "SELECT * FROM portfolios WHERE id = ?", (portfolio_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"Portfolio {portfolio_id} not found")
        return _portfolio(row)

    def update_settings(
        self, portfolio_id: int, parking_ticker: str, minimum_investment: Decimal
    ) -> None:
        with self.transaction() as c:
            c.execute(
                "UPDATE portfolios SET parking_ticker = ?, minimum_investment = ?"
                " WHERE id = ?",
                (parking_ticker, str(minimum_investment), portfolio_id),
            )

    def reset_portfolio(self, portfolio_id: int) -> None:
        """Delete all actions, trades and ledger rows; keep settings and weights."""
        with self.transaction() as c:
            c.execute("DELETE FROM actions WHERE portfolio_id = ?", (portfolio_id,))

    def delete_portfolio(self, portfolio_id: int) -> None:
        with self.transaction() as c:
            c.execute("DELETE FROM portfolios WHERE id = ?", (portfolio_id,))

    # --- weights -----------------------------------------------------------

    def get_weights(self, portfolio_id: int) -> list[StrategyWeight]:
        rows = self._conn.execute(
            "SELECT ticker, weight FROM weights WHERE portfolio_id = ? ORDER BY ticker",
            (portfolio_id,),
        ).fetchall()
        return [StrategyWeight(r["ticker"], Decimal(r["weight"])) for r in rows]

    def replace_weights(self, portfolio_id: int, weights: list[StrategyWeight]) -> None:
        with self.transaction() as c:
            _write_weights(c, portfolio_id, weights)

    # --- actions, trades, ledger -------------------------------------------

    def record_action(
        self,
        portfolio_id: int,
        action_type: str,
        amount: Decimal,
        prices: dict[str, Decimal],
        result: dict,
        trades: list[tuple[str, str, int, Decimal]],
        ledger: list[tuple[str, Decimal, str]],
    ) -> int:
        """Atomically store one executed action.

        trades: (side, ticker, quantity, price)
        ledger: (kind, signed amount, note)
        """
        ts = _now().isoformat()
        with self.transaction() as c:
            cur = c.execute(
                "INSERT INTO actions"
                " (portfolio_id, ts, action_type, amount, prices_json, result_json)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    portfolio_id,
                    ts,
                    action_type,
                    str(amount),
                    json.dumps({k: str(v) for k, v in prices.items()}),
                    json.dumps(result, default=str),
                ),
            )
            action_id = cur.lastrowid
            c.executemany(
                "INSERT INTO trades"
                " (portfolio_id, action_id, ts, side, ticker, quantity, price)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (portfolio_id, action_id, ts, side, ticker, qty, str(price))
                    for side, ticker, qty, price in trades
                ],
            )
            c.executemany(
                "INSERT INTO ledger (portfolio_id, action_id, ts, kind, amount, note)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (portfolio_id, action_id, ts, kind, str(amount), note)
                    for kind, amount, note in ledger
                ],
            )
        return action_id

    def get_trades(self, portfolio_id: int) -> list[TradeRow]:
        rows = self._conn.execute(
            "SELECT * FROM trades WHERE portfolio_id = ? ORDER BY id", (portfolio_id,)
        ).fetchall()
        return [
            TradeRow(
                id=r["id"],
                action_id=r["action_id"],
                ts=datetime.datetime.fromisoformat(r["ts"]),
                side=r["side"],
                ticker=r["ticker"],
                quantity=r["quantity"],
                price=Decimal(r["price"]),
            )
            for r in rows
        ]

    def get_ledger(self, portfolio_id: int) -> list[LedgerRow]:
        rows = self._conn.execute(
            "SELECT * FROM ledger WHERE portfolio_id = ? ORDER BY id", (portfolio_id,)
        ).fetchall()
        return [
            LedgerRow(
                id=r["id"],
                action_id=r["action_id"],
                ts=datetime.datetime.fromisoformat(r["ts"]),
                kind=r["kind"],
                amount=Decimal(r["amount"]),
                note=r["note"],
            )
            for r in rows
        ]

    def get_actions(self, portfolio_id: int) -> list[ActionRow]:
        rows = self._conn.execute(
            "SELECT * FROM actions WHERE portfolio_id = ? ORDER BY id", (portfolio_id,)
        ).fetchall()
        return [
            ActionRow(
                id=r["id"],
                ts=datetime.datetime.fromisoformat(r["ts"]),
                action_type=r["action_type"],
                amount=Decimal(r["amount"]),
                prices=json.loads(r["prices_json"]),
                result=json.loads(r["result_json"]),
            )
            for r in rows
        ]


def _now() -> datetime.datetime:
    return datetime.datetime.now().replace(microsecond=0)


def _portfolio(row: sqlite3.Row) -> Portfolio:
    return Portfolio(
        id=row["id"],
        name=row["name"],
        parking_ticker=row["parking_ticker"],
        minimum_investment=Decimal(row["minimum_investment"]),
        exchange=row["exchange"],
    )


def _write_weights(
    conn: sqlite3.Connection, portfolio_id: int, weights: list[StrategyWeight]
) -> None:
    conn.execute("DELETE FROM weights WHERE portfolio_id = ?", (portfolio_id,))
    conn.executemany(
        "INSERT INTO weights (portfolio_id, ticker, weight) VALUES (?, ?, ?)",
        [(portfolio_id, w.ticker, str(w.weight)) for w in weights],
    )
