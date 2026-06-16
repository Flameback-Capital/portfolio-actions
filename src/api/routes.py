from decimal import Decimal

from fastapi import APIRouter, HTTPException

from src.api.dependencies import get_data_client
from src.api.models import (
    ComputeNavRequest,
    ComputeNavResponse,
    NetAssetValueRowOutput,
    PortfolioActionsRequest,
    PortfolioActionsResponse,
)
from src.portfolio.nav import NetAssetValue
from src.portfolio.strategy_action import StrategyAction
from src.types import (
    Gain,
    NetInvestment,
    decimal,
)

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


@router.post("/compute-nav", response_model=ComputeNavResponse)
async def compute_nav(request: ComputeNavRequest):
    try:
        net_investment_records = [
            NetInvestment(
                Timestamp=r.timestamp,
                Addition=r.addition,
                Withdrawal=r.withdrawal,
            )
            for r in request.net_investment_records
        ]

        gains = [
            Gain(
                Timestamp=g.timestamp,
                Realised=g.realised,
                Unrealised=g.unrealised,
            )
            for g in request.gains
        ]

        nav = NetAssetValue(
            net_investment_records=net_investment_records,
            gains=gains,
        )
        rows = nav.Compute()

        output_rows = [
            NetAssetValueRowOutput(
                timestamp=r.timestamp,
                addition=r.addition,
                withdrawal=r.withdrawal,
                net_investment_amount=r.net_investment_amount,
                units_bought=r.units_bought,
                units_sold=r.units_sold,
                balance_units=r.balance_units,
                realised=r.realised,
                unrealised=r.unrealised,
                current_value=r.current_value,
                nav=r.nav,
            )
            for r in rows
        ]

        return ComputeNavResponse(rows=output_rows)
    except Exception as e:
        raise HTTPException(status_code=500, detail="Internal server error") from e
