"""Vietnam stock market data provider with realistic synthetic fallback and SQLite caching."""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import random
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

_ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = (
    Path("/tmp/trading_data.db")
    if os.environ.get("VERCEL") or not os.access(_ROOT_DIR, os.W_OK)
    else _ROOT_DIR / "trading_data.db"
)

# Exchange rules: price limits (biên độ trần/sàn) and lot size
EXCHANGE_RULES: Dict[str, Dict[str, float]] = {
    "HOSE": {"limit_pct": 0.07, "lot_size": 100, "tick_size": 50},
    "HNX": {"limit_pct": 0.10, "lot_size": 100, "tick_size": 100},
    "UPCOM": {"limit_pct": 0.15, "lot_size": 100, "tick_size": 100},
}

# Curated Vietnam stock universe (prices in VND)
STOCK_UNIVERSE: List[Dict[str, object]] = [
    {"symbol": "VCB", "name": "Vietcombank", "exchange": "HOSE", "sector": "Ngân hàng", "base_price": 88000, "volatility": 0.017, "drift": 0.0005, "avg_vol": 2_400_000},
    {"symbol": "FPT", "name": "FPT Corp", "exchange": "HOSE", "sector": "Công nghệ", "base_price": 128000, "volatility": 0.021, "drift": 0.0009, "avg_vol": 3_800_000},
    {"symbol": "HPG", "name": "Hòa Phát Group", "exchange": "HOSE", "sector": "Thép", "base_price": 26500, "volatility": 0.025, "drift": 0.0004, "avg_vol": 18_500_000},
    {"symbol": "VNM", "name": "Vinamilk", "exchange": "HOSE", "sector": "Tiêu dùng", "base_price": 66000, "volatility": 0.014, "drift": 0.0002, "avg_vol": 3_100_000},
    {"symbol": "MBB", "name": "MB Bank", "exchange": "HOSE", "sector": "Ngân hàng", "base_price": 24000, "volatility": 0.022, "drift": 0.0006, "avg_vol": 14_200_000},
    {"symbol": "TCB", "name": "Techcombank", "exchange": "HOSE", "sector": "Ngân hàng", "base_price": 23500, "volatility": 0.023, "drift": 0.0007, "avg_vol": 12_600_000},
    {"symbol": "SSI", "name": "SSI Securities", "exchange": "HOSE", "sector": "Chứng khoán", "base_price": 32500, "volatility": 0.029, "drift": 0.0005, "avg_vol": 16_000_000},
    {"symbol": "MWG", "name": "Thế Giới Di Động", "exchange": "HOSE", "sector": "Bán lẻ", "base_price": 59000, "volatility": 0.024, "drift": 0.0006, "avg_vol": 7_400_000},
    {"symbol": "PVS", "name": "PTSC", "exchange": "HNX", "sector": "Dầu khí", "base_price": 38500, "volatility": 0.028, "drift": 0.0005, "avg_vol": 4_200_000},
    {"symbol": "SHS", "name": "SHS Securities", "exchange": "HNX", "sector": "Chứng khoán", "base_price": 16200, "volatility": 0.032, "drift": 0.0003, "avg_vol": 11_500_000},
]

STOCK_MAP: Dict[str, Dict[str, object]] = {s["symbol"]: s for s in STOCK_UNIVERSE}


def round_vn_price(price: float, exchange: str = "HOSE") -> float:
    """Round price to approximate Vietnam exchange tick size rules (VND)."""
    if exchange == "HOSE":
        if price < 10_000:
            step = 10
        elif price < 50_000:
            step = 50
        else:
            step = 100
    else:
        step = 100
    return float(max(step, round(price / step) * step))


def _trading_days(num_days: int, end_date: Optional[dt.date] = None) -> List[dt.date]:
    end = end_date or dt.date.today()
    days: List[dt.date] = []
    cur = end
    while len(days) < num_days:
        if cur.weekday() < 5:  # Mon-Fri
            days.append(cur)
        cur -= dt.timedelta(days=1)
    days.reverse()
    return days


def generate_synthetic_ohlcv(symbol: str, num_bars: int = 500) -> List[Dict[str, object]]:
    """Generate deterministic, regime-switching OHLCV data respecting VN price limits."""
    info = STOCK_MAP.get(symbol, STOCK_UNIVERSE[0])
    exchange = str(info["exchange"])
    limit_pct = EXCHANGE_RULES[exchange]["limit_pct"]
    base_price = float(info["base_price"])
    vol = float(info["volatility"])
    drift = float(info["drift"])
    avg_volume = float(info["avg_vol"])

    seed = sum((idx + 1) * ord(ch) for idx, ch in enumerate(symbol)) + 2025
    rng = random.Random(seed)

    dates = _trading_days(num_bars)
    bars: List[Dict[str, object]] = []

    # Start slightly below base price so recent prices land naturally near realistic levels
    prev_close = round_vn_price(base_price * 0.78, exchange)
    regime_drift = drift
    regime_len = 0

    for i, d in enumerate(dates):
        # Switch market regimes (uptrend / sideways / pullback) to make strategies meaningful
        if regime_len <= 0:
            regime = rng.choices(
                ["bull", "sideways", "bear"],
                weights=[0.42, 0.30, 0.28],
                k=1,
            )[0]
            if regime == "bull":
                regime_drift = drift + rng.uniform(0.0012, 0.0032)
            elif regime == "bear":
                regime_drift = drift - rng.uniform(0.0015, 0.0035)
            else:
                regime_drift = rng.uniform(-0.0005, 0.0005)
            regime_len = rng.randint(18, 55)
        regime_len -= 1

        # Cyclical wave overlay for clean swing structure
        wave = 0.0018 * math.sin(i / 14.0 + (seed % 7))
        ret = regime_drift + wave + rng.gauss(0.0, vol)
        # Clamp close-to-close return to exchange daily price limit (trần/sàn)
        ret = max(-limit_pct, min(limit_pct, ret))

        ceiling = round_vn_price(prev_close * (1.0 + limit_pct), exchange)
        floor = round_vn_price(prev_close * (1.0 - limit_pct), exchange)

        close_p = round_vn_price(prev_close * (1.0 + ret), exchange)
        close_p = min(ceiling, max(floor, close_p))

        gap = rng.gauss(0.0, vol * 0.28)
        open_p = round_vn_price(prev_close * (1.0 + gap), exchange)
        open_p = min(ceiling, max(floor, open_p))

        spread_high = abs(rng.gauss(0.0, vol * 0.55))
        spread_low = abs(rng.gauss(0.0, vol * 0.55))
        high_p = round_vn_price(max(open_p, close_p) * (1.0 + spread_high), exchange)
        low_p = round_vn_price(min(open_p, close_p) * (1.0 - spread_low), exchange)
        high_p = min(ceiling, max(high_p, open_p, close_p))
        low_p = max(floor, min(low_p, open_p, close_p))

        vol_mult = 0.65 + abs(ret) / max(vol, 0.01) * 0.75 + rng.uniform(0.0, 0.6)
        volume = int(avg_volume * vol_mult)

        bars.append(
            {
                "date": d.isoformat(),
                "open": open_p,
                "high": high_p,
                "low": low_p,
                "close": close_p,
                "volume": volume,
                "ceiling": ceiling,
                "floor": floor,
                "ref_price": prev_close,
            }
        )
        prev_close = close_p

    return bars


def try_fetch_dnse_ohlcv(symbol: str, num_bars: int = 500, timeout: float = 4.0) -> Optional[List[Dict[str, object]]]:
    """Attempt to fetch live daily OHLCV bars from DNSE Entrade public chart API."""
    info = STOCK_MAP.get(symbol)
    exchange = str(info["exchange"]) if info else "HOSE"
    limit_pct = EXCHANGE_RULES[exchange]["limit_pct"]

    now = int(dt.datetime.now(dt.timezone.utc).timestamp())
    start = now - int(num_bars * 1.55 * 86400)
    url = (
        f"https://services.entrade.com.vn/chart-api/v2/ohlcs/stock"
        f"?from={start}&to={now}&symbol={symbol}&resolution=1D"
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "VNQuantBot/1.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None

    timestamps = payload.get("t") or []
    opens = payload.get("o") or []
    highs = payload.get("h") or []
    lows = payload.get("l") or []
    closes = payload.get("c") or []
    volumes = payload.get("v") or []
    if not timestamps or len(timestamps) < 30:
        return None

    bars: List[Dict[str, object]] = []
    prev_close = float(closes[0]) * 1000.0
    for idx in range(len(timestamps)):
        date_str = dt.datetime.fromtimestamp(timestamps[idx], tz=dt.timezone.utc).date().isoformat()
        # DNSE returns prices in thousands of VND (e.g. 88.5 => 88,500 VND)
        o = float(opens[idx]) * 1000.0
        h = float(highs[idx]) * 1000.0
        l = float(lows[idx]) * 1000.0
        c = float(closes[idx]) * 1000.0
        v = int(volumes[idx])
        ceiling = round_vn_price(prev_close * (1.0 + limit_pct), exchange)
        floor = round_vn_price(prev_close * (1.0 - limit_pct), exchange)
        bars.append(
            {
                "date": date_str,
                "open": round_vn_price(o, exchange),
                "high": round_vn_price(h, exchange),
                "low": round_vn_price(l, exchange),
                "close": round_vn_price(c, exchange),
                "volume": v,
                "ceiling": ceiling,
                "floor": floor,
                "ref_price": round_vn_price(prev_close, exchange),
            }
        )
        prev_close = c
    return bars[-num_bars:]


def get_ohlcv(
    symbol: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    source: str = "auto",
    num_bars: int = 500,
) -> Dict[str, object]:
    """Return OHLCV bars for a VN stock symbol with metadata about data source."""
    sym = symbol.upper().strip()
    if sym not in STOCK_MAP:
        sym = "FPT"
    info = STOCK_MAP[sym]

    actual_source = "synthetic"
    bars: Optional[List[Dict[str, object]]] = None

    if source in ("live", "auto"):
        bars = try_fetch_dnse_ohlcv(sym, num_bars=num_bars)
        if bars:
            actual_source = "live_dnse"

    if not bars:
        bars = generate_synthetic_ohlcv(sym, num_bars=num_bars)
        actual_source = "synthetic"

    if start_date:
        bars = [b for b in bars if str(b["date"]) >= start_date]
    if end_date:
        bars = [b for b in bars if str(b["date"]) <= end_date]

    return {
        "symbol": sym,
        "info": info,
        "source": actual_source,
        "bars": bars,
    }


def list_symbols() -> List[Dict[str, object]]:
    return STOCK_UNIVERSE
