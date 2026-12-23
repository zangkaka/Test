"""Pure-Python technical indicators for Vietnam stock analysis & backtesting."""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple


def sma(values: List[float], period: int) -> List[Optional[float]]:
    if period <= 0:
        raise ValueError("period must be > 0")
    out: List[Optional[float]] = [None] * len(values)
    window_sum = 0.0
    for i, v in enumerate(values):
        window_sum += v
        if i >= period:
            window_sum -= values[i - period]
        if i >= period - 1:
            out[i] = window_sum / period
    return out


def ema(values: List[float], period: int) -> List[Optional[float]]:
    if period <= 0:
        raise ValueError("period must be > 0")
    out: List[Optional[float]] = [None] * len(values)
    if len(values) < period:
        return out
    k = 2.0 / (period + 1.0)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, len(values)):
        cur = (values[i] - prev) * k + prev
        out[i] = cur
        prev = cur
    return out


def rsi(values: List[float], period: int = 14) -> List[Optional[float]]:
    if period <= 0:
        raise ValueError("period must be > 0")
    out: List[Optional[float]] = [None] * len(values)
    if len(values) <= period:
        return out

    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        delta = values[i] - values[i - 1]
        if delta >= 0:
            gains += delta
        else:
            losses -= delta

    avg_gain = gains / period
    avg_loss = losses / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))

    for i in range(period + 1, len(values)):
        delta = values[i] - values[i - 1]
        gain = delta if delta > 0 else 0.0
        loss = -delta if delta < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    return out


def macd(
    values: List[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> Dict[str, List[Optional[float]]]:
    ema_fast = ema(values, fast)
    ema_slow = ema(values, slow)
    macd_line: List[Optional[float]] = [None] * len(values)
    valid_vals: List[float] = []
    valid_indices: List[int] = []

    for i in range(len(values)):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            m = float(ema_fast[i]) - float(ema_slow[i])
            macd_line[i] = m
            valid_vals.append(m)
            valid_indices.append(i)

    signal_line: List[Optional[float]] = [None] * len(values)
    histogram: List[Optional[float]] = [None] * len(values)

    if len(valid_vals) >= signal:
        sig_valid = ema(valid_vals, signal)
        for idx, sv in zip(valid_indices, sig_valid):
            if sv is not None and macd_line[idx] is not None:
                signal_line[idx] = sv
                histogram[idx] = float(macd_line[idx]) - sv

    return {
        "macd": macd_line,
        "signal": signal_line,
        "histogram": histogram,
    }


def bollinger_bands(
    values: List[float],
    period: int = 20,
    std_dev: float = 2.0,
) -> Tuple[List[Optional[float]], List[Optional[float]], List[Optional[float]]]:
    mid = sma(values, period)
    upper: List[Optional[float]] = [None] * len(values)
    lower: List[Optional[float]] = [None] * len(values)

    for i in range(period - 1, len(values)):
        m = mid[i]
        if m is None:
            continue
        window = values[i - period + 1 : i + 1]
        var = sum((x - m) ** 2 for x in window) / period
        sd = math.sqrt(var)
        upper[i] = m + std_dev * sd
        lower[i] = m - std_dev * sd

    return upper, mid, lower


def atr(bars: List[Dict[str, object]], period: int = 14) -> List[Optional[float]]:
    """Average True Range (Wilder smoothing) for volatility-adjusted position sizing."""
    if period <= 0:
        raise ValueError("period must be > 0")
    n = len(bars)
    out: List[Optional[float]] = [None] * n
    if n <= period:
        return out

    trs: List[float] = []
    for i in range(n):
        h = float(bars[i]["high"])
        l = float(bars[i]["low"])
        if i == 0:
            trs.append(h - l)
        else:
            prev_c = float(bars[i - 1]["close"])
            trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))

    first_atr = sum(trs[1 : period + 1]) / period
    out[period] = first_atr
    prev_atr = first_atr
    for i in range(period + 1, n):
        cur = (prev_atr * (period - 1) + trs[i]) / period
        out[i] = cur
        prev_atr = cur
    return out

