from decimal import Decimal

from fastapi import APIRouter, HTTPException

from src.api.dependencies import get_data_client
from src.api.models import (
    PortfolioActionsRequest,
    PortfolioActionsResponse,
)
from src.portfolio.strategy_action import StrategyAction
from src.types import decimal

router = APIRouter()


@router.post("/portfolio-actions")
def generate_portfolio_actions(
    request: PortfolioActionsRequest,
) -> PortfolioActionsResponse:
    current_assets_dict = {
        asset.ticker: asset.quantity for asset in request.current_assets
    }
    weights_dict = {weight.ticker: decimal(weight.weight) for weight in request.weights}
    tickers = (
        set(current_assets_dict.keys())
        | set(weights_dict.keys())
        | {request.cash_parking_ticker}
    )
    data_client = get_data_client()
    try:
        prices_ltp = data_client.ltp_exchange("NSE", list(tickers))
        prices: dict[str, Decimal] = {
            str(ticker)[4:]: decimal(info["last_price"])
            for ticker, info in prices_ltp.items()
        }
    except Exception as e:
        raise HTTPException(
            status_code=400, detail="Price data temporarily unavailable"
        ) from e

    missing_tickers = tickers - prices.keys()
    if missing_tickers:
        missing_list = ", ".join(missing_tickers)
        raise HTTPException(
            status_code=400,
            detail=f"Price data temporarily unavailable for: {missing_list}",
        )
    return StrategyAction(
        current_assets=current_assets_dict,
        portfolio_weights=weights_dict,
        action_type=request.action_type,
        amount=request.amount or Decimal(0),
        cash_balance=request.cash_balance,
        prices_dict=prices,
        cash_parking_ticker=request.cash_parking_ticker,
        slippage_buffer=request.slippage_buffer,
        minimum_investment=request.minimum_investment,
    ).getPortfolioActions()
