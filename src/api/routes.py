from fastapi import APIRouter, HTTPException

from src.api.dependencies import get_data_client
from src.api.models import (
    ComputeNavRequest,
    ComputeNavResponse,
    NetAssetValueRowOutput,
    OptimalPortfolioRequest,
    OptimalPortfolioResponse,
    StrategyActionResultRecordOutput,
)
from src.portfolio.nav import NetAssetValue
from src.portfolio.strategy_action import StrategyAction
from src.types.main import (
    ActionType as UserStrategyActionType,
)
from src.types.main import (
    Gain,
    NetInvestment,
    StrategyAsset,
    StrategyWeight,
    StrategyWeights,
)

router = APIRouter()


@router.post("/optimal-portfolio")
async def optimal_portfolio(
    request: OptimalPortfolioRequest,
) -> OptimalPortfolioResponse:
    tickers = {a.ticker for a in request.opening_assets}
    tickers.update(w.ticker for w in request.weights)
    tickers.add(request.cash_parking_ticker)
    print(tickers)
    data_client = get_data_client()
    try:
        prices_ltp = data_client.ltp_exchange("NSE", list(tickers))
        prices: dict[str, float] = {
            ticker[4:]: info["last_price"] for ticker, info in prices_ltp.items()
        }
        print(prices)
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

    try:
        broker_quantities = {a.ticker: a.quantity for a in request.opening_assets}
        opening_assets = [
            StrategyAsset(
                Ticker=a.ticker,
                Quantity=a.quantity,
                LastTradePrice=float(prices[a.ticker]),
            )
            for a in request.opening_assets
        ]

        strategy_weights = [
            StrategyWeight(
                Ticker=w.ticker,
                Weight=w.weight,
                LastTradePrice=float(prices[w.ticker]),
            )
            for w in request.weights
        ]
        weights_data = StrategyWeights(
            Weights=strategy_weights,
        )
        action = StrategyAction(
            OpeningAssets=opening_assets,
            BrokerQuantities=broker_quantities,
            Type=UserStrategyActionType(request.action_type.value),
            Amount=request.amount,
            CashBalance=request.cash_balance,
            WeightsData=weights_data,
            CashParkingTicker=request.cash_parking_ticker,
            CashParkingLastTradePrice=float(prices[request.cash_parking_ticker]),
            slippage_buffer=request.slippage_buffer,
        )
        result = action.GetOptimalPortfolio()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail="Portfolio computation failed"
        ) from e

    records = [
        StrategyActionResultRecordOutput(
            ticker=r.ticker,
            pre_money_quantity=r.pre_money_quantity,
            post_money_quantity=r.post_money_quantity,
            order_quantity=r.order_quantity,
            last_trade_price=r.last_trade_price,
            allocated_amount=r.allocated_amount,
        )
        for r in result.records
    ]

    return OptimalPortfolioResponse(
        records=records,
        amount_offset=result.amount_offset,
        b_needs_execution=result.b_needs_execution,
    )


@router.post("/compute-nav", response_model=ComputeNavResponse)
async def compute_nav(request: ComputeNavRequest):
    try:
        net_investment_records = [
            NetInvestment(
                Timestamp=r.timestamp,
                Addition=r.addition,
                Withdrawl=r.withdrawal,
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
