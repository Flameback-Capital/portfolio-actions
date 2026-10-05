"""Paper-trading simulator for the portfolio-actions SDK.

Run from the repo root:
    uv run --group ui streamlit run ui/app.py
"""

import base64
import datetime
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import StrategyActionType
from ui.engine import (
    ADD_CASH,
    AMOUNT_ACTIONS,
    LEDGER_TAGS,
    LONG_TRADE,
    REPAIR_WITHDRAW_CASH,
    SHORT_TRADE,
    WITHDRAW_CASH,
    ExecutionError,
    WeightsError,
    execute,
    holdings_table,
    load_state,
    net_invested,
    parse_weights_csv,
    preview_action,
    required_tickers,
)
from ui.prices import PriceError, fetch_ltp
from ui.store import DEFAULT_DB_PATH, Store

ASSETS = Path(__file__).resolve().parent / "assets"
LOGO = str(ASSETS / "flameback-logo.png")
ICON = str(ASSETS / "flameback-icon.png")

st.set_page_config(
    page_title="Flameback Capital · Portfolio Simulator",
    page_icon=ICON,
    layout="wide",
)

DEFAULT_PARKING = "LIQUIDBEES"
DEFAULT_MINIMUM = Decimal(10000)
SAMPLE_CSV = "Ticker,Weight\nRELIANCE,40\nTCS,30\nINFY,30\n"
MONEY = st.column_config.NumberColumn(format="%.2f")


@st.cache_resource
def get_store() -> Store:
    return Store(os.environ.get("SIMULATOR_DB") or DEFAULT_DB_PATH)


store = get_store()


# --- helpers ------------------------------------------------------------------


def money(value: Decimal | None) -> str:
    return "—" if value is None else f"₹{value:,.2f}"


def frame(rows: list[dict]) -> pd.DataFrame:
    """Decimals -> float so tables sort and format as numbers."""
    return pd.DataFrame([
        {k: float(v) if isinstance(v, Decimal) else v for k, v in r.items()}
        for r in rows
    ])


def table(rows: list[dict], money_cols: tuple[str, ...] = ()) -> None:
    if not rows:
        st.info("Nothing here yet.")
        return
    st.dataframe(
        frame(rows),
        width="stretch",
        hide_index=True,
        column_config=dict.fromkeys(money_cols, MONEY),
        # long tables scroll inside a fixed height instead of growing the page
        height=min(35 * (len(rows) + 1) + 3, 400),
    )


def price_cache() -> dict:
    """Per-portfolio prices kept for the session: {pid: {prices, source, at}}."""
    return st.session_state.setdefault("prices", {})


def fetch_live(pid: int, tickers: list[str], exchange: str) -> None:
    try:
        prices = fetch_ltp(tickers, exchange)
    except PriceError as e:
        st.error(str(e))
        return
    price_cache()[pid] = {
        "prices": prices,
        "source": "live",
        "at": datetime.datetime.now().strftime("%H:%M:%S"),
    }
    st.session_state["price_editor_version"] = (
        st.session_state.get("price_editor_version", 0) + 1
    )


def ensure_live_prices(pid: int, tickers: list[str], exchange: str) -> None:
    """Fetch live prices once per ticker set, so nothing starts at zero."""
    cached = price_cache().get(pid)
    if cached and set(tickers) <= cached["prices"].keys():
        return
    tried = st.session_state.setdefault("auto_fetch_tried", set())
    if (pid, tuple(tickers)) in tried:  # don't retry a failing fetch every rerun
        return
    tried.add((pid, tuple(tickers)))
    with st.spinner("Fetching live prices..."):
        fetch_live(pid, tickers, exchange)


def current_prices(pid: int, tickers: list[str], state) -> tuple[dict, str]:
    """Live prices if fetched, else last trade prices. Returns (prices, label)."""
    cached = price_cache().get(pid)
    if cached and set(tickers) <= cached["prices"].keys():
        label = f"{cached['source']} prices fetched at {cached['at']}"
        return cached["prices"], label
    return state.last_trade_prices(), "last trade prices (fetch live prices to update)"


# --- sidebar --------------------------------------------------------------------

portfolios = store.list_portfolios()
st.markdown(
    """<style>
    [data-testid^="stBaseButton-secondary"] {
        border: 1.5px solid currentColor;
        font-weight: 600;
    }
    [data-testid^="stBaseButton"] p { font-weight: 600; }
    </style>""",
    unsafe_allow_html=True,
)
# full logo on a white card, so the black wordmark reads in light and dark mode
st.sidebar.markdown(
    '<div style="background:#fff;border-radius:10px;padding:10px 14px;'
    'margin-bottom:4px"><img alt="Flameback Capital" style="width:100%" '
    f'src="data:image/png;base64,{base64.b64encode(Path(LOGO).read_bytes()).decode()}">'
    "</div>",
    unsafe_allow_html=True,
)
st.sidebar.title("Portfolio Simulator")
st.sidebar.caption("Paper trading on live LTP. No broker, nothing is really traded.")
# a portfolio just created is selected on the next run (a widget's state can
# only be set before the widget is drawn)
if "select_portfolio" in st.session_state:
    st.session_state["portfolio_choice"] = st.session_state.pop("select_portfolio")
    st.session_state["page"] = "Overview"
    st.session_state["creating"] = False
names = [p.name for p in portfolios]
if st.session_state.get("portfolio_choice") not in names:
    st.session_state.pop("portfolio_choice", None)  # e.g. it was just deleted


def start_creating() -> None:
    st.session_state["creating"] = True


def stop_creating() -> None:
    st.session_state["creating"] = False


creating = st.session_state.get("creating", False) or not portfolios
choice = None
if portfolios:
    choice = st.sidebar.selectbox(
        "Portfolio", names, key="portfolio_choice", on_change=stop_creating
    )


def create_portfolio_page() -> None:
    h1, h2 = st.columns([4, 1], vertical_alignment="center")
    h1.header("Create a portfolio")
    if portfolios:
        h2.button(
            "Cancel",
            icon=":material/arrow_back:",
            width="stretch",
            on_click=stop_creating,
        )
    st.caption(
        "Give it a name, upload the target weights and enter the first investment. "
        "The portfolio is created and invested at live prices in one step."
    )
    st.download_button(
        "Download sample weights CSV",
        SAMPLE_CSV,
        file_name="weights_sample.csv",
        mime="text/csv",
    )
    with st.form("create"):
        name = st.text_input("Name", placeholder="e.g. Momentum test")
        upload = st.file_uploader(
            "Weights CSV (Ticker,Weight — fractions like 0.6 or percents like 60)",
            type="csv",
        )
        amount = st.number_input(
            "Initial investment (₹)", min_value=0.0, value=100000.0, step=1000.0
        )
        c1, c2, c3 = st.columns(3)
        parking = c1.text_input("Cash parking ticker", value=DEFAULT_PARKING)
        minimum = c2.number_input(
            "Minimum investment", value=float(DEFAULT_MINIMUM), step=1000.0
        )
        exchange = c3.text_input("Exchange", value="NSE")
        submitted = st.form_submit_button("Create & invest", type="primary")
    if not submitted:
        return
    if not name.strip():
        st.error("Enter a name.")
        return
    if upload is None:
        st.error("Upload a weights CSV.")
        return
    try:
        weights = parse_weights_csv(upload.getvalue().decode("utf-8-sig"))
    except WeightsError as e:
        st.error(f"Weights CSV: {e}")
        return
    parking = parking.strip().upper()
    minimum = Decimal(str(minimum))
    exchange = exchange.strip().upper()
    try:
        new_pid = store.create_portfolio(
            name.strip(), parking, minimum, weights, exchange
        )
    except Exception as e:
        st.error(f"Could not create portfolio: {e}")
        return

    # invest straight away; on any failure remove the portfolio again
    new_portfolio = store.get_portfolio(new_pid)
    new_state = load_state(store, new_pid)
    new_tickers = required_tickers(new_state, weights, parking)
    with st.spinner("Fetching live prices and investing..."):
        try:
            prices = fetch_ltp(new_tickers, exchange)
        except PriceError as e:
            store.delete_portfolio(new_pid)
            st.error(str(e))
            return
        preview = preview_action(
            new_portfolio,
            weights,
            new_state,
            StrategyActionType.INITIAL_INVESTMENT,
            Decimal(str(amount)),
            prices,
        )
        if preview.errors or not preview.can_execute:
            store.delete_portfolio(new_pid)
            for error in preview.errors or ["Nothing to invest."]:
                st.error(error)
            return
        execute(store, preview)
    price_cache()[new_pid] = {
        "prices": prices,
        "source": "live",
        "at": datetime.datetime.now().strftime("%H:%M:%S"),
    }
    st.session_state["select_portfolio"] = name.strip()
    st.toast(
        f"Created {name.strip()} and invested {money(preview.deposit)}. "
        f"Cash left {money(preview.cash_after)}."
    )
    st.rerun()


if creating:
    create_portfolio_page()
    st.stop()

portfolio = next(p for p in portfolios if p.name == choice)
pid = portfolio.id
weights = store.get_weights(pid)
state = load_state(store, pid)
tickers = required_tickers(state, weights, portfolio.parking_ticker)

page = st.sidebar.radio(
    "Page",
    ["Overview", "Run Action", "Cash Ledger", "Trades & History", "Settings"],
    key="page",
)
st.sidebar.divider()
st.sidebar.metric("Cash balance", money(state.cash))
st.sidebar.metric(
    f"Parked ({portfolio.parking_ticker})",
    f"{state.holdings.get(portfolio.parking_ticker, 0)} units",
)
st.sidebar.caption(
    f"Parking: **{portfolio.parking_ticker}** · Min investment: "
    f"**{money(portfolio.minimum_investment)}** · Exchange: **{portfolio.exchange}**"
)
with st.sidebar.popover("How to use", icon=":material/help:", type="tertiary"):
    st.markdown(
        "1. Go to **Run Action**.\n"
        "2. Pick what you want: add money, take money out, rebalance or sell all.\n"
        "3. Click **Preview orders**, check it, then **Execute**.\n\n"
        "To change stock weights, upload a new CSV in **Settings**."
    )


# --- pages ------------------------------------------------------------------------


def overview_page() -> None:
    h1, h2 = st.columns([5, 1], vertical_alignment="center")
    h1.header(f"Overview — {portfolio.name}")
    h2.container(horizontal_alignment="right").button(
        "New portfolio",
        icon=":material/add:",
        type="primary",
        on_click=start_creating,
        help="Upload a weights CSV and make the first investment",
    )
    if not state.ledger_count:
        st.info(
            "**Not invested yet.** Creating a portfolio only saves the target "
            "weights. Go to **Run Action** in the sidebar and run "
            "**INITIAL_INVESTMENT** to place the first trades."
        )
    ensure_live_prices(pid, tickers, portfolio.exchange)
    prices, label = current_prices(pid, tickers, state)
    c1, c2 = st.columns([1, 4])
    if c1.button("Refresh live prices"):
        fetch_live(pid, tickers, portfolio.exchange)
        st.rerun()
    c2.caption(f"Valued at {label}.")

    rows = holdings_table(state, prices, weights, portfolio.parking_ticker)
    stock_value = sum(
        (r["Value"] or Decimal(0) for r in rows if r["Type"] == "Stock"), Decimal(0)
    )
    parked_value = sum(
        (r["Value"] or Decimal(0) for r in rows if r["Type"] == "Parked cash"),
        Decimal(0),
    )
    invested = net_invested(store, pid)
    total = stock_value + parked_value + state.cash
    m = st.columns(6)
    m[0].metric("Cash balance", money(state.cash))
    m[1].metric("Parked cash", money(parked_value))
    m[2].metric("Stocks value", money(stock_value))
    m[3].metric("Total value", money(total))
    m[4].metric("Net invested", money(invested))
    m[5].metric("Total P&L", money(total - invested))

    st.subheader("Holdings vs target")
    table(
        [{k: v for k, v in r.items() if k != "Type"} for r in rows],
        ("AvgPrice", "LTP", "Value", "UnrealisedPnL", "RealisedPnL"),
    )
    if rows:
        chart = frame(rows).set_index("Ticker")[["CurrentWeight%", "TargetWeight%"]]
        st.bar_chart(chart, stack=False)


def run_action_page() -> None:
    st.header("Run an action")

    # --- inputs: one compact row ------------------------------------------------
    c1, c2, c3 = st.columns([3, 3, 2], vertical_alignment="bottom")
    default = (
        StrategyActionType.INITIAL_INVESTMENT
        if not state.holdings
        else StrategyActionType.ADD_FUNDS
    )
    action_type = c1.selectbox(
        "Action",
        list(StrategyActionType),
        index=list(StrategyActionType).index(default),
    )
    amount = Decimal(0)
    if action_type in AMOUNT_ACTIONS:
        amount = Decimal(
            str(
                c2.number_input(
                    "Amount (₹)", min_value=0.0, value=100000.0, step=1000.0
                )
            )
        )
    elif action_type == StrategyActionType.LIQUIDATE:
        c2.caption("Sells everything and pays the cash balance and all sales out.")
    else:
        c2.caption("No amount needed.")
    preview_clicked = c3.button("Preview orders", type="primary", width="stretch")

    # --- rebalance: optionally to new weights from a CSV -------------------------
    action_weights = weights
    new_weights = None
    if action_type == StrategyActionType.REBALANCE:
        csv_version = st.session_state.get("rebalance_csv_version", 0)
        upload = st.file_uploader(
            "New weights CSV (optional). Leave empty to rebalance to the current "
            "weights.",
            type="csv",
            key=f"rebalance-csv-{pid}-{csv_version}",
        )
        if upload is not None:
            try:
                new_weights = parse_weights_csv(upload.getvalue().decode("utf-8-sig"))
            except WeightsError as e:
                st.error(f"Weights CSV: {e}")
                return
            action_weights = new_weights
            old = {w.ticker: w.weight for w in weights}
            new = {w.ticker: w.weight for w in new_weights}
            st.caption("Weights: current → new. They are saved when you execute.")
            table([
                {
                    "Ticker": t,
                    "Current%": old.get(t, Decimal(0)) * 100,
                    "New%": new.get(t, Decimal(0)) * 100,
                    "Change%": (new.get(t, Decimal(0)) - old.get(t, Decimal(0))) * 100,
                }
                for t in sorted(old.keys() | new.keys())
            ])
    page_tickers = sorted(
        set(tickers)
        | set(required_tickers(state, action_weights, portfolio.parking_ticker))
    )

    # --- prices: collapsed unless something is missing -----------------------------
    ensure_live_prices(pid, page_tickers, portfolio.exchange)
    prices, label = current_prices(pid, page_tickers, state)
    missing_before_edit = [t for t in page_tickers if t not in prices]
    with st.expander(
        f"Prices · {len(page_tickers)} tickers · {label}",
        expanded=bool(missing_before_edit),
    ):
        if st.button("Refresh live prices"):
            fetch_live(pid, page_tickers, portfolio.exchange)
            st.rerun()
        st.caption("Edit any price to test a fixed scenario.")
        version = st.session_state.get("price_editor_version", 0)
        edited = st.data_editor(
            pd.DataFrame([
                {"Ticker": t, "Price": float(prices[t]) if t in prices else None}
                for t in page_tickers
            ]),
            key=f"prices-{pid}-{version}-{len(page_tickers)}",
            hide_index=True,
            disabled=["Ticker"],
            width="stretch",
            height=min(35 * (len(page_tickers) + 1) + 3, 320),
        )
    used_prices = {
        r["Ticker"]: Decimal(str(r["Price"]))
        for r in edited.to_dict("records")
        if pd.notna(r["Price"])
    }
    missing = [t for t in page_tickers if t not in used_prices]
    if missing:
        st.warning(
            f"No price yet for: {', '.join(missing)}. Open **Prices** and refresh "
            "or type them in."
        )

    weights_key = tuple((w.ticker, w.weight) for w in action_weights)
    if preview_clicked:
        st.session_state["preview"] = preview_action(
            portfolio, action_weights, state, action_type, amount, used_prices
        )
        st.session_state["preview_weights"] = weights_key
    preview = st.session_state.get("preview")
    if (
        preview is None
        or st.session_state.get("preview_weights") != weights_key
        or preview.portfolio_id != pid
        or preview.action_type != action_type
        or preview.amount != amount
        or preview.prices != used_prices
    ):
        # inputs changed since the last preview: never show a stale one
        st.caption("Click **Preview orders** to see what the SDK would do.")
        return

    # --- result: messages, summary + execute, then details in tabs -------------
    for error in preview.errors:
        st.error(error)
    for warning in preview.warnings:
        st.warning(warning)
    for note in preview.notes:
        st.info(note)

    buys = sum(f.side.value == "buy" for f in preview.fills)
    sells = len(preview.fills) - buys
    with st.container(border=True):
        if preview.result is not None:
            m = st.columns(5)
            m[0].metric("Cash before", money(preview.cash_before))
            m[1].metric("Added", money(preview.deposit))
            m[2].metric("Trades (net)", money(preview.trade_cash))
            m[3].metric("Paid to client", money(preview.withdrawal))
            m[4].metric("Cash after", money(preview.cash_after))
        e1, e2 = st.columns([1, 3], vertical_alignment="center")
        execute_clicked = e1.button(
            "Execute (paper trade)",
            type="primary",
            disabled=not preview.can_execute,
            width="stretch",
        )
        e2.caption(f"{len(preview.fills)} orders · {buys} buy · {sells} sell")
    if execute_clicked:
        try:
            action_id = execute(store, preview)
        except ExecutionError as e:
            st.error(str(e))
            return
        st.session_state.pop("preview", None)
        if new_weights is not None:
            store.replace_weights(pid, new_weights)
            st.session_state["rebalance_csv_version"] = (
                st.session_state.get("rebalance_csv_version", 0) + 1
            )
            st.toast(f"Action #{action_id} booked. New weights saved.")
        else:
            st.toast(f"Action #{action_id} booked.")
        st.rerun()

    tabs = st.tabs([
        f"Orders ({len(preview.fills)})",
        "Holdings before → after",
        "Request sent",
        "SDK result",
    ])
    with tabs[0]:
        table(
            [
                {
                    "Side": f.side.value.upper(),
                    "Ticker": f.ticker,
                    "Quantity": f.quantity,
                    "Price": f.price,
                    "CashEffect": f.cash_effect,
                }
                for f in preview.fills
            ],
            ("Price", "CashEffect"),
        )
    with tabs[1]:
        names = sorted(preview.holdings_before.keys() | preview.holdings_after.keys())
        table([
            {
                "Ticker": t,
                "Before": preview.holdings_before.get(t, 0),
                "After": preview.holdings_after.get(t, 0),
                "Change": preview.holdings_after.get(t, 0)
                - preview.holdings_before.get(t, 0),
            }
            for t in names
        ])
    with tabs[2]:
        req = preview.request
        if req:
            r = st.columns(4)
            r[0].metric("amount", money(req["amount"]))
            r[1].metric("cash_balance", money(req["cash_balance"]))
            r[2].metric(
                f"parked ({req['cash_parking_ticker']})",
                f"{req['broker_quantities'].get(req['cash_parking_ticker'], 0)} units",
            )
            r[3].metric("minimum_investment", money(req["minimum_investment"]))
            with st.expander("Full request payload"):
                st.code(json.dumps(req, default=str, indent=2), language="json")
    with tabs[3]:
        if preview.result is not None:
            st.caption(
                f"SDK AmountOffset: {money(preview.result.amount_offset)}. The cash "
                "balance comes from the ledger, not this value."
            )
            st.code(
                json.dumps(preview.result.asdict(), default=str, indent=2),
                language="json",
            )


def cash_ledger_page() -> None:
    st.header("Cash ledger")
    ledger = store.get_ledger(pid)
    balance = Decimal(0)
    rows = []
    for row in ledger:
        balance += row.amount
        rows.append({
            "Time": row.ts,
            "Action": row.action_id,
            "Kind": row.kind,
            "Amount": row.amount,
            "Balance": balance,
            "Note": row.note,
        })
    totals = {
        kind: sum((r.amount for r in ledger if r.kind == kind), Decimal(0))
        for kind in LEDGER_TAGS
    }
    m = st.columns(5)
    m[0].metric("ADD_CASH", money(totals[ADD_CASH]))
    m[1].metric(
        "WITHDRAW_CASH",
        money(-totals[WITHDRAW_CASH] - totals[REPAIR_WITHDRAW_CASH]),
    )
    m[2].metric("LONG_TRADE (bought)", money(-totals[LONG_TRADE]))
    m[3].metric("SHORT_TRADE (sold)", money(totals[SHORT_TRADE]))
    m[4].metric("Cash balance", money(balance))
    table(rows, ("Amount", "Balance"))
    if rows:
        st.download_button(
            "Download ledger CSV",
            frame(rows).to_csv(index=False),
            file_name=f"{portfolio.name}_ledger.csv",
            mime="text/csv",
        )


def trades_history_page() -> None:
    st.header("Trades & history")
    st.subheader("Trades")
    trades = store.get_trades(pid)
    table(
        [
            {
                "Time": t.ts,
                "Action": t.action_id,
                "Side": t.side.upper(),
                "Ticker": t.ticker,
                "Quantity": t.quantity,
                "Price": t.price,
                "Value": t.quantity * t.price,
            }
            for t in trades
        ],
        ("Price", "Value"),
    )
    st.subheader("Actions")
    actions = store.get_actions(pid)
    if not actions:
        st.info("No actions yet.")
    for a in reversed(actions):
        amount = f" · {money(a.amount)}" if a.amount else ""
        with st.expander(
            f"#{a.id} · {a.ts:%Y-%m-%d %H:%M:%S} · {a.action_type}{amount}"
        ):
            st.markdown("**Prices used**")
            st.json(a.prices)
            st.markdown("**SDK result**")
            st.json(a.result)


def settings_page() -> None:
    st.header("Settings")
    st.subheader("Target weights")
    table([{"Ticker": w.ticker, "Weight%": w.weight * 100} for w in weights])
    upload = st.file_uploader("Replace weights from CSV", type="csv")
    if upload is not None and st.button("Replace weights"):
        try:
            new_weights = parse_weights_csv(upload.getvalue().decode("utf-8-sig"))
        except WeightsError as e:
            st.error(f"Weights CSV: {e}")
        else:
            store.replace_weights(pid, new_weights)
            st.toast("Weights replaced. Run REBALANCE to move holdings to them.")
            st.rerun()

    st.subheader("Portfolio settings")
    with st.form("settings"):
        parking = st.text_input("Cash parking ticker", value=portfolio.parking_ticker)
        minimum = st.number_input(
            "Minimum investment", value=float(portfolio.minimum_investment), step=1000.0
        )
        if st.form_submit_button("Save"):
            store.update_settings(pid, parking.strip().upper(), Decimal(str(minimum)))
            st.rerun()

    st.subheader("Danger zone")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Reset**: delete all trades, ledger rows and actions.")
        if st.button("Reset portfolio"):
            store.reset_portfolio(pid)
            st.session_state.pop("preview", None)
            st.rerun()
    with c2:
        st.markdown("**Delete**: remove the portfolio entirely.")
        if st.button("Delete portfolio"):
            store.delete_portfolio(pid)
            st.session_state.pop("preview", None)
            st.rerun()


{
    "Overview": overview_page,
    "Run Action": run_action_page,
    "Cash Ledger": cash_ledger_page,
    "Trades & History": trades_history_page,
    "Settings": settings_page,
}[page]()
