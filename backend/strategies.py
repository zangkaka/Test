"""Trading strategies for Vietnam stock backtesting & automated bot execution."""

from __future__ import annotations

from typing import Dict, List, Optional

from . import indicators

STRATEGY_CATALOG: List[Dict[str, object]] = [
    {
        "id": "ema_cross",
        "name": "EMA Crossover (Cắt đường trung bình động)",
        "description": "Mua khi EMA ngắn cắt lên trên EMA dài; bán khi EMA ngắn cắt xuống dưới EMA dài. Phù hợp xu hướng trung/dài hạn.",
        "params": [
            {"key": "fast_period", "label": "EMA nhanh", "default": 12, "min": 3, "max": 50, "step": 1},
            {"key": "slow_period", "label": "EMA chậm", "default": 26, "min": 10, "max": 200, "step": 1},
        ],
    },
    {
        "id": "rsi_reversion",
        "name": "RSI Mean Reversion (Quá mua / Quá bán)",
        "description": "Mua khi RSI cắt lên khỏi vùng quá bán; bán khi RSI tiến vào vùng quá mua. Phù hợp thị trường đi ngang.",
        "params": [
            {"key": "period", "label": "Chu kỳ RSI", "default": 14, "min": 5, "max": 40, "step": 1},
            {"key": "oversold", "label": "Ngưỡng quá bán", "default": 32, "min": 10, "max": 45, "step": 1},
            {"key": "overbought", "label": "Ngưỡng quá mua", "default": 68, "min": 55, "max": 90, "step": 1},
        ],
    },
    {
        "id": "macd_signal",
        "name": "MACD Signal Crossover",
        "description": "Mua khi đường MACD cắt lên đường Signal (momentum tăng); bán khi MACD cắt xuống Signal.",
        "params": [
            {"key": "fast_period", "label": "MACD Fast", "default": 12, "min": 4, "max": 30, "step": 1},
            {"key": "slow_period", "label": "MACD Slow", "default": 26, "min": 12, "max": 60, "step": 1},
            {"key": "signal_period", "label": "Signal", "default": 9, "min": 3, "max": 25, "step": 1},
        ],
    },
    {
        "id": "bollinger_reversion",
        "name": "Bollinger Bands Mean Reversion",
        "description": "Mua khi giá đóng cửa phục hồi vượt lên từ dải dưới; bán khi giá chạm dải giữa/trên.",
        "params": [
            {"key": "period", "label": "Chu kỳ BB", "default": 20, "min": 8, "max": 60, "step": 1},
            {"key": "std_dev", "label": "Độ lệch chuẩn", "default": 2.0, "min": 1.0, "max": 3.5, "step": 0.1},
        ],
    },
]


def _get_param(params: Dict[str, float], key: str, default: float) -> float:
    val = params.get(key)
    return float(val) if val is not None else default


def generate_signals(
    bars: List[Dict[str, object]],
    strategy_id: str,
    params: Optional[Dict[str, float]] = None,
) -> Dict[str, object]:
    """Return buy/sell signals (+1 buy, -1 sell, 0 hold) and indicator overlays."""
    cfg = params or {}
    closes = [float(b["close"]) for b in bars]
    n = len(closes)
    signals: List[int] = [0] * n
    reasons: List[str] = [""] * n
    overlays: Dict[str, List[Optional[float]]] = {}
    subchart: Dict[str, object] = {}

    if strategy_id == "ema_cross":
        fast_p = int(_get_param(cfg, "fast_period", 12))
        slow_p = int(_get_param(cfg, "slow_period", 26))
        if fast_p >= slow_p:
            slow_p = fast_p + 5
        ef = indicators.ema(closes, fast_p)
        es = indicators.ema(closes, slow_p)
        overlays = {f"EMA {fast_p}": ef, f"EMA {slow_p}": es}
        for i in range(1, n):
            if ef[i] is None or es[i] is None or ef[i - 1] is None or es[i - 1] is None:
                continue
            if ef[i - 1] <= es[i - 1] and ef[i] > es[i]:
                signals[i] = 1
                reasons[i] = f"EMA({fast_p}) cắt lên EMA({slow_p})"
            elif ef[i - 1] >= es[i - 1] and ef[i] < es[i]:
                signals[i] = -1
                reasons[i] = f"EMA({fast_p}) cắt xuống EMA({slow_p})"

    elif strategy_id == "rsi_reversion":
        period = int(_get_param(cfg, "period", 14))
        oversold = _get_param(cfg, "oversold", 32)
        overbought = _get_param(cfg, "overbought", 68)
        r = indicators.rsi(closes, period)
        subchart = {
            "type": "rsi",
            "label": f"RSI ({period})",
            "series": {"RSI": r},
            "levels": [oversold, overbought],
        }
        overlays = {"EMA 20": indicators.ema(closes, 20)}
        for i in range(1, n):
            if r[i] is None or r[i - 1] is None:
                continue
            if r[i - 1] < oversold and r[i] >= oversold:
                signals[i] = 1
                reasons[i] = f"RSI({period}) thoát quá bán ({r[i]:.1f})"
            elif r[i - 1] > overbought and r[i] <= overbought:
                signals[i] = -1
                reasons[i] = f"RSI({period}) đảo chiều quá mua ({r[i]:.1f})"

    elif strategy_id == "macd_signal":
        fast_p = int(_get_param(cfg, "fast_period", 12))
        slow_p = int(_get_param(cfg, "slow_period", 26))
        sig_p = int(_get_param(cfg, "signal_period", 9))
        if fast_p >= slow_p:
            slow_p = fast_p + 5
        m = indicators.macd(closes, fast_p, slow_p, sig_p)
        ml = m["macd"]
        sl = m["signal"]
        subchart = {
            "type": "macd",
            "label": f"MACD ({fast_p},{slow_p},{sig_p})",
            "series": {"MACD": ml, "Signal": sl, "Hist": m["histogram"]},
            "levels": [0],
        }
        overlays = {"EMA 20": indicators.ema(closes, 20)}
        for i in range(1, n):
            if ml[i] is None or sl[i] is None or ml[i - 1] is None or sl[i - 1] is None:
                continue
            if ml[i - 1] <= sl[i - 1] and ml[i] > sl[i]:
                signals[i] = 1
                reasons[i] = "MACD cắt lên Signal"
            elif ml[i - 1] >= sl[i - 1] and ml[i] < sl[i]:
                signals[i] = -1
                reasons[i] = "MACD cắt xuống Signal"

    elif strategy_id == "bollinger_reversion":
        period = int(_get_param(cfg, "period", 20))
        std_dev = _get_param(cfg, "std_dev", 2.0)
        upper, mid, lower = indicators.bollinger_bands(closes, period, std_dev)
        overlays = {
            f"BB Upper ({period})": upper,
            f"BB Mid ({period})": mid,
            f"BB Lower ({period})": lower,
        }
        for i in range(1, n):
            if upper[i] is None or lower[i] is None or lower[i - 1] is None or upper[i - 1] is None:
                continue
            if closes[i - 1] < lower[i - 1] and closes[i] >= lower[i]:
                signals[i] = 1
                reasons[i] = "Giá phục hồi từ BB dưới"
            elif closes[i] >= upper[i] and closes[i - 1] < upper[i - 1]:
                signals[i] = -1
                reasons[i] = "Giá chạm BB trên"
    else:
        raise ValueError(f"Unknown strategy_id: {strategy_id}")

    return {
        "signals": signals,
        "reasons": reasons,
        "overlays": overlays,
        "subchart": subchart,
    }
