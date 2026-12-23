"""Vietnam stock Trade Score (0-100) engine following vn-stock-analysis skill.

Weights:
  - Technical (Kỹ thuật): 35 points
  - Fundamental (Cơ bản): 35 points
  - Market Context (Bối cảnh VN-Index / Basket): 20 points
  - Risk (Rủi ro biến động & thanh khoản): 10 points
"""

from __future__ import annotations

from typing import Dict, List

from . import indicators, market_data

# Baseline reference fundamental metrics for VN stocks (updated periodically as static snapshot).
FUNDAMENTAL_SNAPSHOT: Dict[str, Dict[str, float | str]] = {
    "VCB": {"pe": 14.8, "pb": 2.9, "roe": 21.5, "eps_growth": 14.2, "de": 0.4, "tier": "blue_chip"},
    "FPT": {"pe": 22.5, "pb": 5.8, "roe": 27.8, "eps_growth": 21.0, "de": 0.5, "tier": "blue_chip"},
    "HPG": {"pe": 13.5, "pb": 1.6, "roe": 11.8, "eps_growth": 24.5, "de": 0.7, "tier": "blue_chip"},
    "VNM": {"pe": 15.2, "pb": 4.2, "roe": 26.5, "eps_growth": 8.4, "de": 0.2, "tier": "blue_chip"},
    "MBB": {"pe": 6.4, "pb": 1.2, "roe": 22.1, "eps_growth": 16.8, "de": 0.5, "tier": "blue_chip"},
    "TCB": {"pe": 7.1, "pb": 1.1, "roe": 17.6, "eps_growth": 18.2, "de": 0.4, "tier": "blue_chip"},
    "SSI": {"pe": 18.4, "pb": 2.1, "roe": 12.4, "eps_growth": 19.5, "de": 1.1, "tier": "blue_chip"},
    "MWG": {"pe": 19.2, "pb": 3.1, "roe": 15.0, "eps_growth": 32.0, "de": 0.8, "tier": "blue_chip"},
    "PVS": {"pe": 15.6, "pb": 1.4, "roe": 9.5, "eps_growth": 15.2, "de": 0.3, "tier": "mid_cap"},
    "SHS": {"pe": 14.9, "pb": 1.3, "roe": 10.2, "eps_growth": 12.0, "de": 0.7, "tier": "mid_cap"},
}


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _score_technical(bars: List[Dict[str, object]]) -> Dict[str, object]:
    closes = [float(b["close"]) for b in bars]
    volumes = [float(b["volume"]) for b in bars]
    last_close = closes[-1]

    ema12 = indicators.ema(closes, 12)[-1] or last_close
    ema26 = indicators.ema(closes, 26)[-1] or last_close
    ema50 = indicators.ema(closes, 50)[-1] or last_close
    rsi14 = indicators.rsi(closes, 14)[-1] or 50.0
    macd_data = indicators.macd(closes, 12, 26, 9)
    hist_now = macd_data["histogram"][-1] or 0.0
    hist_prev = macd_data["histogram"][-2] or 0.0

    # Trend (0-14 pts)
    trend_pts = 0.0
    if last_close > ema12:
        trend_pts += 4.0
    if ema12 > ema26:
        trend_pts += 5.0
    if ema26 > ema50:
        trend_pts += 5.0

    if last_close > ema26 > ema50:
        trend_label = "Tăng"
    elif last_close < ema26 < ema50:
        trend_label = "Giảm"
    else:
        trend_label = "Đi ngang"

    # Momentum RSI (0-9 pts): sweet spot 45-68
    if 50 <= rsi14 <= 66:
        rsi_pts = 9.0
    elif 42 <= rsi14 < 50 or 66 < rsi14 <= 72:
        rsi_pts = 6.5
    elif rsi14 < 32:
        rsi_pts = 7.0  # Oversold rebound opportunity
    elif rsi14 > 78:
        rsi_pts = 2.0
    else:
        rsi_pts = 4.0

    # MACD Momentum (0-7 pts)
    if hist_now > 0 and hist_now >= hist_prev:
        macd_pts = 7.0
    elif hist_now > 0:
        macd_pts = 5.0
    elif hist_now > hist_prev:
        macd_pts = 4.0
    else:
        macd_pts = 1.0

    # Volume confirmation (0-5 pts)
    vol_avg20 = sum(volumes[-21:-1]) / max(1, len(volumes[-21:-1]))
    vol_ratio = volumes[-1] / vol_avg20 if vol_avg20 > 0 else 1.0
    prev_close = closes[-2] if len(closes) >= 2 else last_close
    if last_close >= prev_close and vol_ratio >= 1.15:
        vol_pts = 5.0
    elif vol_ratio >= 0.85:
        vol_pts = 3.0
    else:
        vol_pts = 1.5

    score = _clamp(trend_pts + rsi_pts + macd_pts + vol_pts, 0.0, 35.0)
    window60 = bars[-60:] if len(bars) >= 60 else bars
    window20 = bars[-20:] if len(bars) >= 20 else bars
    support = min(float(b["low"]) for b in window20)
    resistance = max(float(b["high"]) for b in window20)
    support_strong = min(float(b["low"]) for b in window60)
    resistance_strong = max(float(b["high"]) for b in window60)

    return {
        "score": round(score, 1),
        "max": 35,
        "trend": trend_label,
        "rsi14": round(rsi14, 1),
        "ema12": round(ema12, 0),
        "ema26": round(ema26, 0),
        "ema50": round(ema50, 0),
        "macd_hist": round(hist_now, 1),
        "vol_ratio": round(vol_ratio, 2),
        "support": round(support, 0),
        "resistance": round(resistance, 0),
        "support_strong": round(support_strong, 0),
        "resistance_strong": round(resistance_strong, 0),
    }


def _score_fundamental(symbol: str) -> Dict[str, object]:
    f = FUNDAMENTAL_SNAPSHOT.get(symbol, {"pe": 15.0, "pb": 2.0, "roe": 12.0, "eps_growth": 10.0, "de": 0.6, "tier": "mid_cap"})
    pe = float(f["pe"])
    pb = float(f["pb"])
    roe = float(f["roe"])
    eps_g = float(f["eps_growth"])
    de = float(f["de"])

    # P/E (0-9 pts)
    if 0 < pe <= 10:
        pe_pts = 9.0
    elif pe <= 15:
        pe_pts = 7.5
    elif pe <= 20:
        pe_pts = 5.5
    else:
        pe_pts = 3.5

    # ROE (0-10 pts)
    if roe >= 22:
        roe_pts = 10.0
    elif roe >= 16:
        roe_pts = 8.0
    elif roe >= 12:
        roe_pts = 6.0
    else:
        roe_pts = 3.5

    # EPS growth (0-10 pts)
    if eps_g >= 20:
        g_pts = 10.0
    elif eps_g >= 14:
        g_pts = 8.0
    elif eps_g >= 8:
        g_pts = 5.5
    else:
        g_pts = 3.0

    # Balance sheet D/E (0-6 pts)
    if de <= 0.5:
        de_pts = 6.0
    elif de <= 0.8:
        de_pts = 4.5
    else:
        de_pts = 2.5

    score = _clamp(pe_pts + roe_pts + g_pts + de_pts, 0.0, 35.0)
    return {
        "score": round(score, 1),
        "max": 35,
        "pe": pe,
        "pb": pb,
        "roe": roe,
        "eps_growth": eps_g,
        "debt_equity": de,
        "tier": str(f["tier"]),
    }


def _score_market_context(bars: List[Dict[str, object]], basket_above_ema20_ratio: float) -> Dict[str, object]:
    closes = [float(b["close"]) for b in bars]
    ema20 = indicators.ema(closes, 20)[-1] or closes[-1]
    ret_20d = ((closes[-1] - closes[-21]) / closes[-21] * 100.0) if len(closes) >= 21 else 0.0

    breadth_pts = basket_above_ema20_ratio * 12.0  # 0-12 pts
    rs_pts = _clamp(4.0 + ret_20d * 0.4, 0.0, 8.0)  # 0-8 pts
    if closes[-1] >= ema20 and basket_above_ema20_ratio >= 0.55:
        regime = "Tích cực"
    elif basket_above_ema20_ratio <= 0.35:
        regime = "Rủi ro cao"
    else:
        regime = "Trung tính"

    score = _clamp(breadth_pts + rs_pts, 0.0, 20.0)
    return {
        "score": round(score, 1),
        "max": 20,
        "regime": regime,
        "breadth_pct": round(basket_above_ema20_ratio * 100.0, 1),
        "ret_20d_pct": round(ret_20d, 2),
    }


def _score_risk(bars: List[Dict[str, object]], exchange: str) -> Dict[str, object]:
    closes = [float(b["close"]) for b in bars]
    atr14 = indicators.atr(bars, 14)[-1] or (closes[-1] * 0.025)
    atr_pct = (atr14 / closes[-1]) * 100.0 if closes[-1] > 0 else 2.5

    # Volatility score (0-6 pts): calmer stocks score higher on safety
    if atr_pct <= 2.0:
        vol_pts = 6.0
    elif atr_pct <= 3.0:
        vol_pts = 4.5
    elif atr_pct <= 4.2:
        vol_pts = 3.0
    else:
        vol_pts = 1.5

    # Average daily traded value (VND) (0-4 pts)
    recent = bars[-20:] if len(bars) >= 20 else bars
    avg_val_bn = sum(float(b["close"]) * float(b["volume"]) for b in recent) / len(recent) / 1e9
    if avg_val_bn >= 150:
        liq_pts = 4.0
    elif avg_val_bn >= 50:
        liq_pts = 3.0
    else:
        liq_pts = 1.8

    # Count ceiling/floor hits in last 20 sessions
    floor_hits = sum(
        1 for b in recent if float(b["close"]) <= float(b.get("floor", 0.0)) + 1e-6
    )

    score = _clamp(vol_pts + liq_pts - floor_hits * 0.8, 0.0, 10.0)
    return {
        "score": round(score, 1),
        "max": 10,
        "atr14": round(atr14, 0),
        "atr_pct": round(atr_pct, 2),
        "avg_value_bn": round(avg_val_bn, 1),
        "floor_hits_20d": floor_hits,
        "exchange": exchange,
    }


def _rating_from_score(total: float) -> tuple[str, str]:
    if total >= 80:
        return "Mua mạnh", "buy"
    if total >= 65:
        return "Mua", "buy"
    if total >= 50:
        return "Nắm giữ", "hold"
    if total >= 35:
        return "Thận trọng", "sell"
    return "Tránh", "sell"


def _compute_for_bars(
    symbol: str,
    info: Dict[str, object],
    data_source: str,
    bars: List[Dict[str, object]],
    breadth_ratio: float,
) -> Dict[str, object]:
    last_close = float(bars[-1]["close"])
    tech = _score_technical(bars)
    fund = _score_fundamental(symbol)
    mkt = _score_market_context(bars, breadth_ratio)
    risk = _score_risk(bars, str(info["exchange"]))

    total = round(float(tech["score"]) + float(fund["score"]) + float(mkt["score"]) + float(risk["score"]), 1)
    rating, rating_level = _rating_from_score(total)

    atr14 = float(risk["atr14"])
    stop_loss = market_data.round_vn_price(max(last_close * 0.90, last_close - 2.0 * atr14), str(info["exchange"]))
    take_profit = market_data.round_vn_price(last_close + 3.0 * atr14, str(info["exchange"]))

    return {
        "symbol": symbol,
        "name": info["name"],
        "exchange": info["exchange"],
        "sector": info["sector"],
        "data_source": data_source,
        "price": round(last_close, 0),
        "date": str(bars[-1]["date"]),
        "total_score": total,
        "rating": rating,
        "rating_level": rating_level,
        "entry_zone": f"{int(last_close * 0.985):,} – {int(last_close * 1.005):,}",
        "stop_loss": round(stop_loss, 0),
        "take_profit": round(take_profit, 0),
        "breakdown": {
            "technical": tech,
            "fundamental": fund,
            "market": mkt,
            "risk": risk,
        },
    }


def compute_trade_score(symbol: str, num_bars: int = 180, source: str = "auto") -> Dict[str, object]:
    """Compute Trade Score (0-100) for a single VN stock symbol."""
    # Quick breadth proxy from a small sample of blue-chip symbols
    sample_syms = ["VCB", "FPT", "HPG", "MBB", "TCB"]
    above_count = 0
    for s in sample_syms:
        d = market_data.get_ohlcv(s, num_bars=60, source=source)
        cs = [float(b["close"]) for b in d["bars"]]  # type: ignore[index]
        e20 = indicators.ema(cs, 20)[-1] or cs[-1]
        if cs[-1] >= e20:
            above_count += 1
    breadth = above_count / len(sample_syms)

    data = market_data.get_ohlcv(symbol=symbol, num_bars=num_bars, source=source)
    return _compute_for_bars(
        symbol=str(data["symbol"]),
        info=data["info"],  # type: ignore[arg-type]
        data_source=str(data["source"]),
        bars=data["bars"],  # type: ignore[arg-type]
        breadth_ratio=breadth,
    )


def scan_all_symbols(num_bars: int = 180, source: str = "auto") -> List[Dict[str, object]]:
    """Compute and rank Trade Score (0-100) across the full VN stock universe."""
    loaded: List[Dict[str, object]] = []
    above_count = 0
    for item in market_data.list_symbols():
        sym = str(item["symbol"])
        d = market_data.get_ohlcv(sym, num_bars=num_bars, source=source)
        bars: List[Dict[str, object]] = d["bars"]  # type: ignore[assignment]
        closes = [float(b["close"]) for b in bars]
        e20 = indicators.ema(closes, 20)[-1] or closes[-1]
        if closes[-1] >= e20:
            above_count += 1
        loaded.append(d)

    breadth = above_count / max(1, len(loaded))
    scores = [
        _compute_for_bars(
            symbol=str(d["symbol"]),
            info=d["info"],  # type: ignore[arg-type]
            data_source=str(d["source"]),
            bars=d["bars"],  # type: ignore[arg-type]
            breadth_ratio=breadth,
        )
        for d in loaded
    ]
    scores.sort(key=lambda r: float(r["total_score"]), reverse=True)
    return scores
