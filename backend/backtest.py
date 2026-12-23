"""Vietnam-market-aware backtest engine (T+2 settlement, lot 100, fees, sell tax, price limits,
next-open bias-free execution, risk-based position sizing, lookahead audit, and walk-forward validation)."""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from . import indicators, strategies


def calc_vn_position_qty(
    cash: float,
    equity: float,
    fill_price: float,
    sizing_mode: str,
    position_size_pct: float,
    risk_per_trade_pct: float,
    stop_loss_pct: float,
    atr_value: Optional[float],
    buy_fee_pct: float,
    lot_size: int = 100,
) -> int:
    """Compute VN lot-100 rounded share quantity using fixed_pct, fixed_fractional, or ATR sizing."""
    if fill_price <= 0:
        return 0
    max_budget = cash * max(0.05, min(1.0, position_size_pct))
    max_qty_by_cash = int(max_budget / (fill_price * (1.0 + buy_fee_pct)))

    if sizing_mode == "fixed_fractional":
        eff_sl = stop_loss_pct if stop_loss_pct > 0 else 0.07
        price_risk = fill_price * eff_sl
        risk_budget = equity * max(0.002, min(0.10, risk_per_trade_pct))
        raw_qty = int(risk_budget / price_risk) if price_risk > 0 else 0
        qty = min(raw_qty, max_qty_by_cash)
    elif sizing_mode == "atr" and atr_value and atr_value > 0:
        price_risk = 2.0 * atr_value
        risk_budget = equity * max(0.002, min(0.10, risk_per_trade_pct))
        raw_qty = int(risk_budget / price_risk) if price_risk > 0 else 0
        qty = min(raw_qty, max_qty_by_cash)
    else:
        qty = max_qty_by_cash

    return (qty // lot_size) * lot_size


def run_backtest(
    bars: List[Dict[str, object]],
    strategy_id: str,
    params: Optional[Dict[str, float]] = None,
    initial_capital: float = 100_000_000.0,
    buy_fee_pct: float = 0.0015,
    sell_fee_pct: float = 0.0015,
    sell_tax_pct: float = 0.001,
    lot_size: int = 100,
    settlement_days: int = 2,
    stop_loss_pct: float = 0.0,
    take_profit_pct: float = 0.0,
    position_size_pct: float = 0.95,
    enforce_price_limits: bool = True,
    execution_mode: str = "next_open",
    sizing_mode: str = "fixed_pct",
    risk_per_trade_pct: float = 0.02,
) -> Dict[str, object]:
    """Execute a backtest over daily OHLCV bars respecting Vietnam stock market rules.

    execution_mode:
      - "next_open": (Recommended, bias-free) signal from bar i-1 close executes at bar i open.
      - "same_close": signal from bar i close executes at bar i close (ATC close model).
      - "delay_1_close": signal from bar i-1 close executes at bar i close (+1 bar shift test).
    """
    if len(bars) < 25:
        raise ValueError("Cần tối thiểu 25 phiên dữ liệu để chạy backtest.")

    sig_data = strategies.generate_signals(bars, strategy_id, params)
    signals: List[int] = sig_data["signals"]  # type: ignore[assignment]
    reasons: List[str] = sig_data["reasons"]  # type: ignore[assignment]
    atr_series = indicators.atr(bars, period=14) if sizing_mode == "atr" else [None] * len(bars)

    cash = float(initial_capital)
    shares = 0
    entry_price = 0.0
    entry_fee = 0.0
    entry_date = ""
    entry_idx = -1
    entry_reason = ""
    total_fees_taxes = 0.0

    trades: List[Dict[str, object]] = []
    markers: List[Dict[str, object]] = []
    equity_curve: List[Dict[str, object]] = []

    first_close = float(bars[0]["close"])
    bh_shares = int((initial_capital / (first_close * (1.0 + buy_fee_pct))) // lot_size) * lot_size
    bh_cash = initial_capital - bh_shares * first_close * (1.0 + buy_fee_pct)

    peak_equity = initial_capital
    max_drawdown = 0.0
    daily_returns: List[float] = []
    prev_equity = initial_capital

    for i, bar in enumerate(bars):
        date = str(bar["date"])
        open_p = float(bar["open"])
        close_p = float(bar["close"])
        ceiling = float(bar.get("ceiling", close_p * 1.07))
        floor = float(bar.get("floor", close_p * 0.93))

        # Select signal source index and fill price based on execution_mode
        if execution_mode == "same_close":
            sig_idx = i
            fill_price = close_p
            eval_price = close_p
            atr_idx = i
        elif execution_mode == "delay_1_close":
            sig_idx = i - 1
            fill_price = close_p
            eval_price = float(bars[i - 1]["close"]) if i > 0 else close_p
            atr_idx = i - 1
        else:  # "next_open" (default, lookahead-safe)
            sig_idx = i - 1
            fill_price = open_p
            eval_price = float(bars[i - 1]["close"]) if i > 0 else open_p
            atr_idx = i - 1

        sig = signals[sig_idx] if sig_idx >= 0 else 0
        reason = reasons[sig_idx] if sig_idx >= 0 else ""

        is_locked_t_plus = shares > 0 and (i - entry_idx) < settlement_days

        # Check Stop Loss / Take Profit only after T+ settlement unlocks and using known eval_price
        exit_trigger = ""
        if shares > 0 and not is_locked_t_plus:
            pnl_ratio = (eval_price - entry_price) / entry_price if entry_price > 0 else 0.0
            if stop_loss_pct > 0 and pnl_ratio <= -stop_loss_pct:
                exit_trigger = f"Cắt lỗ ({pnl_ratio * 100:.1f}%)"
            elif take_profit_pct > 0 and pnl_ratio >= take_profit_pct:
                exit_trigger = f"Chốt lời (+{pnl_ratio * 100:.1f}%)"
            elif sig == -1:
                exit_trigger = reason or "Tín hiệu bán"

        # Execute SELL
        if exit_trigger and shares > 0:
            at_floor = enforce_price_limits and fill_price <= floor + 1e-6
            if not at_floor:
                gross = shares * fill_price
                fee = gross * sell_fee_pct
                tax = gross * sell_tax_pct
                net = gross - fee - tax
                cost_basis = shares * entry_price + entry_fee
                pnl = net - cost_basis
                pnl_pct = (pnl / cost_basis * 100.0) if cost_basis > 0 else 0.0

                cash += net
                total_fees_taxes += fee + tax
                trades.append(
                    {
                        "entry_date": entry_date,
                        "exit_date": date,
                        "shares": shares,
                        "entry_price": entry_price,
                        "exit_price": fill_price,
                        "gross_value": round(gross, 0),
                        "fees_taxes": round(entry_fee + fee + tax, 0),
                        "pnl": round(pnl, 0),
                        "pnl_pct": round(pnl_pct, 2),
                        "holding_days": i - entry_idx,
                        "entry_reason": entry_reason,
                        "exit_reason": exit_trigger,
                    }
                )
                markers.append(
                    {
                        "date": date,
                        "index": i,
                        "type": "SELL",
                        "price": fill_price,
                        "shares": shares,
                        "reason": exit_trigger,
                        "pnl_pct": round(pnl_pct, 2),
                    }
                )
                shares = 0
                entry_price = 0.0
                entry_fee = 0.0
                entry_date = ""
                entry_idx = -1
                entry_reason = ""

        # Execute BUY
        elif sig == 1 and shares == 0:
            at_ceiling = enforce_price_limits and fill_price >= ceiling - 1e-6
            if not at_ceiling:
                cur_equity = cash + shares * close_p
                atr_val = atr_series[atr_idx] if atr_idx >= 0 else None
                qty = calc_vn_position_qty(
                    cash=cash,
                    equity=cur_equity,
                    fill_price=fill_price,
                    sizing_mode=sizing_mode,
                    position_size_pct=position_size_pct,
                    risk_per_trade_pct=risk_per_trade_pct,
                    stop_loss_pct=stop_loss_pct,
                    atr_value=atr_val,
                    buy_fee_pct=buy_fee_pct,
                    lot_size=lot_size,
                )
                if qty >= lot_size:
                    gross = qty * fill_price
                    fee = gross * buy_fee_pct
                    total_cost = gross + fee
                    if total_cost <= cash:
                        cash -= total_cost
                        shares = qty
                        entry_price = fill_price
                        entry_fee = fee
                        entry_date = date
                        entry_idx = i
                        entry_reason = reason or "Tín hiệu mua"
                        total_fees_taxes += fee
                        markers.append(
                            {
                                "date": date,
                                "index": i,
                                "type": "BUY",
                                "price": fill_price,
                                "shares": qty,
                                "reason": entry_reason,
                            }
                        )

        equity = cash + shares * close_p
        bh_equity = bh_cash + bh_shares * close_p
        if equity > peak_equity:
            peak_equity = equity
        dd = (equity - peak_equity) / peak_equity * 100.0 if peak_equity > 0 else 0.0
        if dd < max_drawdown:
            max_drawdown = dd

        if prev_equity > 0:
            daily_returns.append((equity - prev_equity) / prev_equity)
        prev_equity = equity

        equity_curve.append(
            {
                "date": date,
                "equity": round(equity, 0),
                "buy_hold": round(bh_equity, 0),
                "drawdown": round(dd, 2),
                "in_position": shares > 0,
                "t_plus_locked": shares > 0 and (i - entry_idx) < settlement_days,
            }
        )

    final_equity = cash + shares * float(bars[-1]["close"])
    final_bh = bh_cash + bh_shares * float(bars[-1]["close"])
    total_return_pct = (final_equity - initial_capital) / initial_capital * 100.0
    bh_return_pct = (final_bh - initial_capital) / initial_capital * 100.0
    alpha_pct = total_return_pct - bh_return_pct

    years = max(len(bars) / 252.0, 1.0 / 252.0)
    cagr_pct = ((max(final_equity, 1.0) / initial_capital) ** (1.0 / years) - 1.0) * 100.0

    rf_daily = 0.04 / 252.0
    if len(daily_returns) > 1:
        mean_r = sum(daily_returns) / len(daily_returns)
        var_r = sum((r - mean_r) ** 2 for r in daily_returns) / (len(daily_returns) - 1)
        std_r = math.sqrt(var_r)
        sharpe = ((mean_r - rf_daily) / std_r) * math.sqrt(252.0) if std_r > 1e-12 else 0.0
    else:
        sharpe = 0.0

    winning = [t for t in trades if float(t["pnl"]) > 0]
    losing = [t for t in trades if float(t["pnl"]) <= 0]
    win_rate = (len(winning) / len(trades) * 100.0) if trades else 0.0
    gross_profit = sum(float(t["pnl"]) for t in winning)
    gross_loss = abs(sum(float(t["pnl"]) for t in losing))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)
    avg_hold = (sum(int(t["holding_days"]) for t in trades) / len(trades)) if trades else 0.0

    open_position = None
    if shares > 0:
        last_close = float(bars[-1]["close"])
        unrealized_pnl = shares * (last_close - entry_price) - entry_fee
        unrealized_pct = (unrealized_pnl / (shares * entry_price + entry_fee)) * 100.0
        open_position = {
            "entry_date": entry_date,
            "shares": shares,
            "entry_price": entry_price,
            "current_price": last_close,
            "unrealized_pnl": round(unrealized_pnl, 0),
            "unrealized_pct": round(unrealized_pct, 2),
            "t_plus_locked": (len(bars) - 1 - entry_idx) < settlement_days,
        }

    return {
        "strategy_id": strategy_id,
        "params": params or {},
        "execution_mode": execution_mode,
        "sizing_mode": sizing_mode,
        "metrics": {
            "initial_capital": round(initial_capital, 0),
            "final_equity": round(final_equity, 0),
            "net_profit": round(final_equity - initial_capital, 0),
            "total_return_pct": round(total_return_pct, 2),
            "buy_hold_return_pct": round(bh_return_pct, 2),
            "alpha_pct": round(alpha_pct, 2),
            "cagr_pct": round(cagr_pct, 2),
            "max_drawdown_pct": round(max_drawdown, 2),
            "sharpe_ratio": round(sharpe, 2),
            "win_rate_pct": round(win_rate, 1),
            "profit_factor": round(min(profit_factor, 99.0), 2),
            "total_trades": len(trades),
            "winning_trades": len(winning),
            "losing_trades": len(losing),
            "avg_holding_days": round(avg_hold, 1),
            "total_fees_taxes": round(total_fees_taxes, 0),
        },
        "open_position": open_position,
        "trades": trades,
        "markers": markers,
        "equity_curve": equity_curve,
        "overlays": sig_data["overlays"],
        "subchart": sig_data["subchart"],
    }


def compare_strategies(
    bars: List[Dict[str, object]],
    initial_capital: float = 100_000_000.0,
    settlement_days: int = 2,
    stop_loss_pct: float = 0.0,
    take_profit_pct: float = 0.0,
    execution_mode: str = "next_open",
) -> List[Dict[str, object]]:
    """Run all built-in strategies with default parameters and rank by total return."""
    results: List[Dict[str, object]] = []
    for strat in strategies.STRATEGY_CATALOG:
        sid = str(strat["id"])
        default_params = {str(p["key"]): float(p["default"]) for p in strat["params"]}  # type: ignore[index]
        bt = run_backtest(
            bars=bars,
            strategy_id=sid,
            params=default_params,
            initial_capital=initial_capital,
            settlement_days=settlement_days,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            execution_mode=execution_mode,
        )
        results.append(
            {
                "strategy_id": sid,
                "name": strat["name"],
                "metrics": bt["metrics"],
            }
        )
    results.sort(key=lambda r: float(r["metrics"]["total_return_pct"]), reverse=True)  # type: ignore[index]
    return results


def audit_lookahead(
    bars: List[Dict[str, object]],
    strategy_id: str,
    params: Optional[Dict[str, float]] = None,
    initial_capital: float = 100_000_000.0,
    settlement_days: int = 2,
    stop_loss_pct: float = 0.07,
    take_profit_pct: float = 0.18,
) -> Dict[str, object]:
    """Run lookahead-detector empirical tests: Shift Test & Truncation Test."""
    if len(bars) < 100:
        raise ValueError("Cần tối thiểu 100 phiên để kiểm toán Lookahead Bias.")

    modes = [
        ("same_close", "Đóng cửa cùng phiên (ATC)"),
        ("next_open", "Mở cửa phiên kế tiếp (Chuẩn)"),
        ("delay_1_close", "Trễ +1 phiên đóng cửa (Shift Test)"),
    ]
    shift_rows: List[Dict[str, object]] = []
    for mode_id, label in modes:
        bt = run_backtest(
            bars=bars,
            strategy_id=strategy_id,
            params=params,
            initial_capital=initial_capital,
            settlement_days=settlement_days,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            execution_mode=mode_id,
        )
        m = bt["metrics"]
        shift_rows.append(
            {
                "mode": mode_id,
                "label": label,
                "total_return_pct": m["total_return_pct"],
                "sharpe_ratio": m["sharpe_ratio"],
                "profit_factor": m["profit_factor"],
                "win_rate_pct": m["win_rate_pct"],
                "max_drawdown_pct": m["max_drawdown_pct"],
                "total_trades": m["total_trades"],
            }
        )

    # Truncation Test: past trades on bars[:cut] must be IDENTICAL when appending future bars
    cut = max(80, int(len(bars) * 0.7))
    cut_date = str(bars[cut - 1]["date"])
    short_bt = run_backtest(
        bars=bars[:cut],
        strategy_id=strategy_id,
        params=params,
        initial_capital=initial_capital,
        settlement_days=settlement_days,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        execution_mode="next_open",
    )
    full_bt = run_backtest(
        bars=bars,
        strategy_id=strategy_id,
        params=params,
        initial_capital=initial_capital,
        settlement_days=settlement_days,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        execution_mode="next_open",
    )

    def _sig_tuple(t: Dict[str, object]) -> Tuple[object, ...]:
        return (t["entry_date"], t["exit_date"], t["shares"], t["entry_price"], t["exit_price"])

    short_trades = [_sig_tuple(t) for t in short_bt["trades"]]
    full_trades_before_cut = [_sig_tuple(t) for t in full_bt["trades"] if str(t["exit_date"]) <= cut_date]
    truncation_passed = short_trades == full_trades_before_cut

    same_ret = float(shift_rows[0]["total_return_pct"])
    next_open_ret = float(shift_rows[1]["total_return_pct"])
    delay_gap = round(abs(same_ret - next_open_ret), 2)
    shift_warning = delay_gap > 15.0

    return {
        "strategy_id": strategy_id,
        "truncation_test": {
            "passed": truncation_passed,
            "cut_bars": cut,
            "full_bars": len(bars),
            "cut_date": cut_date,
            "matched_trades": len(short_trades),
            "note": (
                "ĐẠT: Dữ liệu tương lai không làm thay đổi bất kỳ lệnh nào trong quá khứ."
                if truncation_passed
                else "CẢNH BÁO: Phát hiện sai lệch lệnh quá khứ khi thêm dữ liệu tương lai!"
            ),
        },
        "shift_test": {
            "rows": shift_rows,
            "same_vs_next_gap_pct": delay_gap,
            "warning": shift_warning,
            "note": (
                "Chênh lệch giữa Same Close và Next Open lớn (>15%) — nên ưu tiên chế độ Next Open."
                if shift_warning
                else "Độ suy giảm mượt giữa Same Close / Next Open / Delay +1 phiên."
            ),
        },
    }


def _param_grid_for(strategy_id: str) -> List[Dict[str, float]]:
    if strategy_id == "ema_cross":
        return [
            {"fast_period": 8, "slow_period": 21},
            {"fast_period": 10, "slow_period": 26},
            {"fast_period": 12, "slow_period": 26},
            {"fast_period": 15, "slow_period": 35},
            {"fast_period": 20, "slow_period": 50},
        ]
    elif strategy_id == "rsi_reversion":
        return [
            {"period": 10, "oversold": 30, "overbought": 70},
            {"period": 14, "oversold": 30, "overbought": 70},
            {"period": 14, "oversold": 32, "overbought": 68},
            {"period": 14, "oversold": 35, "overbought": 65},
        ]
    elif strategy_id == "macd_signal":
        return [
            {"fast_period": 8, "slow_period": 21, "signal_period": 9},
            {"fast_period": 12, "slow_period": 26, "signal_period": 9},
            {"fast_period": 10, "slow_period": 24, "signal_period": 7},
        ]
    else:  # bollinger_reversion
        return [
            {"period": 15, "std_dev": 1.8},
            {"period": 20, "std_dev": 2.0},
            {"period": 20, "std_dev": 2.2},
            {"period": 25, "std_dev": 2.0},
        ]


def run_walk_forward(
    bars: List[Dict[str, object]],
    strategy_id: str,
    train_bars: int = 160,
    test_bars: int = 60,
    purge_days: int = 2,
    initial_capital: float = 100_000_000.0,
    settlement_days: int = 2,
    stop_loss_pct: float = 0.07,
    take_profit_pct: float = 0.18,
) -> Dict[str, object]:
    """Rolling-window Walk-Forward Validation with T+2 purge gap to detect overfitting."""
    n = len(bars)
    if n < train_bars + test_bars + purge_days:
        raise ValueError(
            f"Cần tối thiểu {train_bars + test_bars + purge_days} phiên cho Walk-Forward (hiện có {n})."
        )

    grid = _param_grid_for(strategy_id)
    folds: List[Dict[str, object]] = []
    start = 0
    fold_num = 1

    while start + train_bars + purge_days + test_bars <= n:
        train_slice = bars[start : start + train_bars]
        test_start = start + train_bars + purge_days
        test_slice = bars[test_start : test_start + test_bars]

        best_params = grid[0]
        best_is_score = -1e9
        best_is_metrics: Dict[str, object] = {}

        for cand in grid:
            bt_is = run_backtest(
                bars=train_slice,
                strategy_id=strategy_id,
                params=cand,
                initial_capital=initial_capital,
                settlement_days=settlement_days,
                stop_loss_pct=stop_loss_pct,
                take_profit_pct=take_profit_pct,
                execution_mode="next_open",
            )
            m_is = bt_is["metrics"]
            score = float(m_is["sharpe_ratio"]) + 0.02 * float(m_is["total_return_pct"])
            if score > best_is_score:
                best_is_score = score
                best_params = cand
                best_is_metrics = m_is  # type: ignore[assignment]

        bt_oos = run_backtest(
            bars=test_slice,
            strategy_id=strategy_id,
            params=best_params,
            initial_capital=initial_capital,
            settlement_days=settlement_days,
            stop_loss_pct=stop_loss_pct,
            take_profit_pct=take_profit_pct,
            execution_mode="next_open",
        )
        m_oos = bt_oos["metrics"]
        folds.append(
            {
                "fold": fold_num,
                "train_range": f"{train_slice[0]['date']} → {train_slice[-1]['date']}",
                "test_range": f"{test_slice[0]['date']} → {test_slice[-1]['date']}",
                "best_params": best_params,
                "is_return_pct": best_is_metrics["total_return_pct"],
                "oos_return_pct": m_oos["total_return_pct"],
                "is_sharpe": best_is_metrics["sharpe_ratio"],
                "oos_sharpe": m_oos["sharpe_ratio"],
                "oos_trades": m_oos["total_trades"],
            }
        )
        fold_num += 1
        start += test_bars

    avg_is_ret = sum(float(f["is_return_pct"]) for f in folds) / len(folds)
    avg_oos_ret = sum(float(f["oos_return_pct"]) for f in folds) / len(folds)
    avg_is_sharpe = sum(float(f["is_sharpe"]) for f in folds) / len(folds)
    avg_oos_sharpe = sum(float(f["oos_sharpe"]) for f in folds) / len(folds)
    total_oos_trades = sum(int(f["oos_trades"]) for f in folds)

    wfe = (avg_oos_ret / avg_is_ret) if abs(avg_is_ret) > 1e-6 else 0.0
    sharpe_ratio_oos_is = (avg_oos_sharpe / avg_is_sharpe) if abs(avg_is_sharpe) > 1e-6 else 0.0

    if wfe >= 0.40 and sharpe_ratio_oos_is >= 0.50 and avg_oos_ret > 0:
        verdict = "KHỎE MẠNH"
        verdict_level = "pass"
        verdict_note = "Hiệu suất Out-of-Sample giữ được độ ổn định tốt so với In-Sample."
    elif avg_oos_ret >= -2.0 or sharpe_ratio_oos_is >= 0.25:
        verdict = "CẢNH BÁO"
        verdict_level = "warn"
        verdict_note = "Chiến lược suy giảm vừa phải ngoài mẫu — cần kiểm tra thêm mã khác hoặc chế độ thị trường."
    else:
        verdict = "NGHI OVERFITTING"
        verdict_level = "fail"
        verdict_note = "Hiệu suất sụt mạnh ở tập Test — tránh triển khai vốn thật với bộ tham số này."

    return {
        "strategy_id": strategy_id,
        "train_bars": train_bars,
        "test_bars": test_bars,
        "purge_days": purge_days,
        "summary": {
            "num_folds": len(folds),
            "avg_is_return_pct": round(avg_is_ret, 2),
            "avg_oos_return_pct": round(avg_oos_ret, 2),
            "avg_is_sharpe": round(avg_is_sharpe, 2),
            "avg_oos_sharpe": round(avg_oos_sharpe, 2),
            "wfe_ratio": round(wfe, 2),
            "oos_is_sharpe_ratio": round(sharpe_ratio_oos_is, 2),
            "total_oos_trades": total_oos_trades,
            "verdict": verdict,
            "verdict_level": verdict_level,
            "verdict_note": verdict_note,
        },
        "folds": folds,
    }
