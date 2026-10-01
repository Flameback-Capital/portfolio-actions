"""Live LTP from the Flameback Kite Data Service.

Reads FBC_KITE_DATA_SERVICE_URL and FBC_KITE_DATA_SERVICE_TOKEN from the
environment or the repo's .env file.
"""

import os
from decimal import Decimal
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

TIMEOUT_SECONDS = 15


class PriceError(Exception):
    pass


def fetch_ltp(tickers: list[str], exchange: str = "NSE") -> dict[str, Decimal]:
    """Return {ticker: last_price} for every ticker, or raise PriceError."""
    if not tickers:
        return {}
    base_url = os.environ.get("FBC_KITE_DATA_SERVICE_URL", "").strip()
    token = os.environ.get("FBC_KITE_DATA_SERVICE_TOKEN", "").strip()
    if not base_url or not token:
        raise PriceError(
            "Set FBC_KITE_DATA_SERVICE_URL and FBC_KITE_DATA_SERVICE_TOKEN in .env"
        )

    try:
        response = requests.get(
            f"{base_url.rstrip('/')}/ltp/{exchange}",
            params={"symbols": sorted(set(tickers))},
            headers={"X-FB-TOKEN": token},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException as e:
        raise PriceError(f"Price service unreachable: {e}") from e
    if not response.ok:
        raise PriceError(
            f"Price service error [{response.status_code}]: {response.text}"
        )

    # response keys look like "NSE:INFY"
    prices = {
        key.split(":", 1)[-1]: Decimal(str(info["last_price"]))
        for key, info in response.json().items()
    }
    missing = sorted(set(tickers) - prices.keys())
    if missing:
        raise PriceError(f"No price returned for: {', '.join(missing)}")
    return {t: prices[t] for t in tickers}
