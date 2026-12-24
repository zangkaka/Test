"""FastAPI server for VNQuantBot — Vietnam Stock Backtesting & Auto-Trading Platform."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import backtest, broker, game, market_data, scoring, strategies

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="VNQuantBot API", version="1.0.0")
paper_broker = broker.PaperBroker()


class BacktestRequest(BaseModel):
    symbol: str = "FPT"
    strategy_id: str = "ema_cross"
    params: Dict[str, float] = Field(default_factory=dict)
    num_bars: int = Field(default=360, ge=60, le=1000)
    data_source: str = "auto"
    initial_capital: float = Field(default=100_000_000.0, ge=1_000_000.0)
    buy_fee_pct: float = Field(default=0.0015, ge=0.0, le=0.02)
    sell_fee_pct: float = Field(default=0.0015, ge=0.0, le=0.02)
    sell_tax_pct: float = Field(default=0.001, ge=0.0, le=0.02)
    settlement_days: int = Field(default=2, ge=0, le=3)
    stop_loss_pct: float = Field(default=0.07, ge=0.0, le=0.5)
    take_profit_pct: float = Field(default=0.18, ge=0.0, le=2.0)
    position_size_pct: float = Field(default=0.95, ge=0.1, le=1.0)
    enforce_price_limits: bool = True
    execution_mode: str = "next_open"
    sizing_mode: str = "fixed_pct"
    risk_per_trade_pct: float = Field(default=0.02, ge=0.002, le=0.10)


class AuditRequest(BaseModel):
    symbol: str = "FPT"
    strategy_id: str = "ema_cross"
    params: Dict[str, float] = Field(default_factory=dict)
    num_bars: int = Field(default=360, ge=120, le=1000)
    data_source: str = "auto"
    initial_capital: float = Field(default=100_000_000.0, ge=1_000_000.0)
    settlement_days: int = Field(default=2, ge=0, le=3)
    stop_loss_pct: float = Field(default=0.07, ge=0.0, le=0.5)
    take_profit_pct: float = Field(default=0.18, ge=0.0, le=2.0)


class WalkForwardRequest(BaseModel):
    symbol: str = "FPT"
    strategy_id: str = "ema_cross"
    num_bars: int = Field(default=500, ge=240, le=1000)
    data_source: str = "auto"
    train_bars: int = Field(default=160, ge=80, le=400)
    test_bars: int = Field(default=60, ge=30, le=150)
    purge_days: int = Field(default=2, ge=0, le=10)
    initial_capital: float = Field(default=100_000_000.0, ge=1_000_000.0)
    settlement_days: int = Field(default=2, ge=0, le=3)
    stop_loss_pct: float = Field(default=0.07, ge=0.0, le=0.5)
    take_profit_pct: float = Field(default=0.18, ge=0.0, le=2.0)


class CompareRequest(BaseModel):
    symbol: str = "FPT"
    num_bars: int = Field(default=360, ge=60, le=1000)
    data_source: str = "auto"
    initial_capital: float = Field(default=100_000_000.0, ge=1_000_000.0)
    settlement_days: int = Field(default=2, ge=0, le=3)
    stop_loss_pct: float = Field(default=0.07, ge=0.0, le=0.5)
    take_profit_pct: float = Field(default=0.18, ge=0.0, le=2.0)


class BotConfigRequest(BaseModel):
    symbol: str = "FPT"
    strategy_id: str = "ema_cross"
    params: Dict[str, float] = Field(default_factory=dict)
    allocation_pct: float = Field(default=0.25, ge=0.05, le=1.0)
    stop_loss_pct: float = Field(default=0.07, ge=0.0, le=0.5)
    take_profit_pct: float = Field(default=0.15, ge=0.0, le=1.0)


class BotRiskRequest(BaseModel):
    max_drawdown_limit_pct: float = Field(default=0.15, ge=0.03, le=0.50)
    max_single_alloc_pct: float = Field(default=0.30, ge=0.05, le=1.0)
    min_cash_reserve_pct: float = Field(default=0.20, ge=0.0, le=0.80)


class ManualOrderRequest(BaseModel):
    symbol: str
    side: str
    shares: int = Field(ge=100)
    reason: Optional[str] = "Đặt lệnh thủ công"


class ResetRequest(BaseModel):
    initial_cash: float = Field(default=200_000_000.0, ge=1_000_000.0)


class GameStartRequest(BaseModel):
    symbol: str = "RANDOM"
    initial_cash: float = Field(default=100_000_000.0, ge=5_000_000.0)
    play_bars: int = Field(default=80, ge=30, le=180)
    source: str = "auto"


class GameStepRequest(BaseModel):
    game_id: str
    days: int = Field(default=1, ge=1, le=30)
    game_token: Optional[str] = None


class GameTradeRequest(BaseModel):
    game_id: str
    side: str
    alloc_pct: float = Field(default=0.5, ge=0.05, le=1.0)
    game_token: Optional[str] = None


class GameFinishRequest(BaseModel):
    game_id: str
    game_token: Optional[str] = None


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "service": "VNQuantBot"}


@app.get("/api/symbols")
def api_symbols() -> Dict[str, object]:
    return {"symbols": market_data.list_symbols()}


@app.get("/api/strategies")
def api_strategies() -> Dict[str, object]:
    return {"strategies": strategies.STRATEGY_CATALOG}


@app.get("/api/ohlcv/{symbol}")
def api_ohlcv(
    symbol: str,
    num_bars: int = Query(default=360, ge=30, le=1000),
    source: str = Query(default="auto"),
) -> Dict[str, object]:
    return market_data.get_ohlcv(symbol=symbol, num_bars=num_bars, source=source)


@app.post("/api/backtest")
def api_backtest(req: BacktestRequest) -> Dict[str, object]:
    data = market_data.get_ohlcv(symbol=req.symbol, num_bars=req.num_bars, source=req.data_source)
    try:
        result = backtest.run_backtest(
            bars=data["bars"],  # type: ignore[arg-type]
            strategy_id=req.strategy_id,
            params=req.params,
            initial_capital=req.initial_capital,
            buy_fee_pct=req.buy_fee_pct,
            sell_fee_pct=req.sell_fee_pct,
            sell_tax_pct=req.sell_tax_pct,
            settlement_days=req.settlement_days,
            stop_loss_pct=req.stop_loss_pct,
            take_profit_pct=req.take_profit_pct,
            position_size_pct=req.position_size_pct,
            enforce_price_limits=req.enforce_price_limits,
            execution_mode=req.execution_mode,
            sizing_mode=req.sizing_mode,
            risk_per_trade_pct=req.risk_per_trade_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "symbol": data["symbol"],
        "info": data["info"],
        "data_source": data["source"],
        "bars": data["bars"],
        **result,
    }


@app.post("/api/audit")
def api_audit(req: AuditRequest) -> Dict[str, object]:
    data = market_data.get_ohlcv(symbol=req.symbol, num_bars=req.num_bars, source=req.data_source)
    try:
        audit = backtest.audit_lookahead(
            bars=data["bars"],  # type: ignore[arg-type]
            strategy_id=req.strategy_id,
            params=req.params,
            initial_capital=req.initial_capital,
            settlement_days=req.settlement_days,
            stop_loss_pct=req.stop_loss_pct,
            take_profit_pct=req.take_profit_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "symbol": data["symbol"],
        "info": data["info"],
        "data_source": data["source"],
        **audit,
    }


@app.post("/api/walk-forward")
def api_walk_forward(req: WalkForwardRequest) -> Dict[str, object]:
    data = market_data.get_ohlcv(symbol=req.symbol, num_bars=req.num_bars, source=req.data_source)
    try:
        wf = backtest.run_walk_forward(
            bars=data["bars"],  # type: ignore[arg-type]
            strategy_id=req.strategy_id,
            train_bars=req.train_bars,
            test_bars=req.test_bars,
            purge_days=req.purge_days,
            initial_capital=req.initial_capital,
            settlement_days=req.settlement_days,
            stop_loss_pct=req.stop_loss_pct,
            take_profit_pct=req.take_profit_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "symbol": data["symbol"],
        "info": data["info"],
        "data_source": data["source"],
        **wf,
    }


@app.post("/api/compare")
def api_compare(req: CompareRequest) -> Dict[str, object]:
    data = market_data.get_ohlcv(symbol=req.symbol, num_bars=req.num_bars, source=req.data_source)
    ranking = backtest.compare_strategies(
        bars=data["bars"],  # type: ignore[arg-type]
        initial_capital=req.initial_capital,
        settlement_days=req.settlement_days,
        stop_loss_pct=req.stop_loss_pct,
        take_profit_pct=req.take_profit_pct,
    )
    return {
        "symbol": data["symbol"],
        "info": data["info"],
        "data_source": data["source"],
        "ranking": ranking,
    }


@app.get("/api/scores")
def api_scores(
    num_bars: int = Query(default=180, ge=60, le=500),
    source: str = Query(default="auto"),
) -> Dict[str, object]:
    scores = scoring.scan_all_symbols(num_bars=num_bars, source=source)
    return {"scores": scores}


@app.get("/api/score/{symbol}")
def api_score_symbol(
    symbol: str,
    num_bars: int = Query(default=180, ge=60, le=500),
    source: str = Query(default="auto"),
) -> Dict[str, object]:
    return scoring.compute_trade_score(symbol=symbol, num_bars=num_bars, source=source)


@app.get("/api/bot/state")
def api_bot_state() -> Dict[str, object]:
    return paper_broker.get_account_state()


@app.post("/api/bot/config")
def api_bot_config(req: BotConfigRequest) -> Dict[str, object]:
    return paper_broker.update_config(
        symbol=req.symbol,
        strategy_id=req.strategy_id,
        params=req.params,
        allocation_pct=req.allocation_pct,
        stop_loss_pct=req.stop_loss_pct,
        take_profit_pct=req.take_profit_pct,
    )


@app.post("/api/bot/risk")
def api_bot_risk(req: BotRiskRequest) -> Dict[str, object]:
    return paper_broker.update_risk_config(
        max_drawdown_limit_pct=req.max_drawdown_limit_pct,
        max_single_alloc_pct=req.max_single_alloc_pct,
        min_cash_reserve_pct=req.min_cash_reserve_pct,
    )


@app.post("/api/bot/reset-breaker")
def api_bot_reset_breaker() -> Dict[str, object]:
    return paper_broker.reset_circuit_breaker()


@app.post("/api/bot/toggle")
def api_bot_toggle(running: bool = Query(...)) -> Dict[str, object]:
    try:
        return paper_broker.set_running(running)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/bot/step")
def api_bot_step() -> Dict[str, object]:
    try:
        return paper_broker.advance_settlement_and_run_signal()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/bot/order")
def api_bot_order(req: ManualOrderRequest) -> Dict[str, object]:
    data = market_data.get_ohlcv(symbol=req.symbol, num_bars=30, source="auto")
    last_close = float(data["bars"][-1]["close"])  # type: ignore[index]
    try:
        order = paper_broker.place_order(req.symbol, req.side, req.shares, last_close, req.reason or "Manual")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"order": order, "state": paper_broker.get_account_state()}


@app.post("/api/bot/reset")
def api_bot_reset(req: ResetRequest) -> Dict[str, object]:
    return paper_broker.reset_account(req.initial_cash)


@app.post("/api/game/start")
def api_game_start(req: GameStartRequest) -> Dict[str, object]:
    try:
        return game.create_game(
            symbol=req.symbol,
            initial_cash=req.initial_cash,
            play_bars=req.play_bars,
            source=req.source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/game/step")
def api_game_step(req: GameStepRequest) -> Dict[str, object]:
    try:
        return game.step_game(game_id=req.game_id, days=req.days, game_token=req.game_token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/game/trade")
def api_game_trade(req: GameTradeRequest) -> Dict[str, object]:
    try:
        return game.trade_game(
            game_id=req.game_id,
            side=req.side,
            alloc_pct=req.alloc_pct,
            game_token=req.game_token,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/game/finish")
def api_game_finish(req: GameFinishRequest) -> Dict[str, object]:
    try:
        return game.finish_game(game_id=req.game_id, game_token=req.game_token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR), check_dir=False), name="static")
