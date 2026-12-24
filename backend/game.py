"""Bar-by-bar blind Replay Trading Game (Chế độ Chơi thử) for Vietnam stocks.

Players trade historical or simulated HOSE/HNX price action one session at a time
without seeing future candles, respecting Vietnam market rules (lot 100, T+2 lock,
±7%/±10% price limits, 0.15% brokerage fee, 0.1% sell tax). At the end, their return
is benchmarked against Buy & Hold and the EMA Crossover Bot on the exact same period.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import random
import uuid
import zlib
from typing import Dict, List, Optional

from . import backtest, indicators, market_data

BUY_FEE_PCT = 0.0015
SELL_FEE_PCT = 0.0015
SELL_TAX_PCT = 0.001
LOT_SIZE = 100

_GAME_SECRET = os.environ.get("VNQUANTBOT_SECRET", "vnquantbot-vercel-replay-key-v1").encode("utf-8")

# In-memory active game sessions (backed up by stateless signed game_token on serverless)
_GAMES: Dict[str, Dict[str, object]] = {}


def _xor_stream(data: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    counter = 0
    pos = 0
    while pos < len(data):
        block = hashlib.sha256(_GAME_SECRET + nonce + counter.to_bytes(4, "big")).digest()
        chunk_len = min(len(block), len(data) - pos)
        for i in range(chunk_len):
            out[pos + i] = data[pos + i] ^ block[i]
        pos += chunk_len
        counter += 1
    return bytes(out)


def _encode_game_token(game: Dict[str, object]) -> str:
    raw = zlib.compress(json.dumps(game, separators=(",", ":")).encode("utf-8"), level=6)
    nonce = str(game["game_id"]).encode("utf-8")[:12].ljust(12, b"0")
    cipher = _xor_stream(raw, nonce)
    payload = nonce + cipher
    sig = hmac.new(_GAME_SECRET, payload, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(sig + payload).decode("ascii")


def _decode_game_token(token: str) -> Optional[Dict[str, object]]:
    try:
        blob = base64.urlsafe_b64decode(token.encode("ascii"))
        if len(blob) < 29:
            return None
        sig, payload = blob[:16], blob[16:]
        expected = hmac.new(_GAME_SECRET, payload, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(sig, expected):
            return None
        nonce, cipher = payload[:12], payload[12:]
        raw = zlib.decompress(_xor_stream(cipher, nonce))
        parsed = json.loads(raw.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _calc_overlays(visible_bars: List[Dict[str, object]]) -> Dict[str, List[Optional[float]]]:
    closes = [float(b["close"]) for b in visible_bars]
    return {
        "EMA 12": indicators.ema(closes, 12),
        "EMA 26": indicators.ema(closes, 26),
    }


def _rank_badge(user_ret: float, bh_ret: float, bot_ret: float) -> tuple[str, str]:
    beats_bh = user_ret > bh_ret
    beats_bot = user_ret > bot_ret
    if beats_bh and beats_bot and user_ret >= 5.0:
        return "Cao thủ VN-Index", "buy"
    if beats_bh or beats_bot:
        return "Trader Kỷ luật", "buy"
    if user_ret >= -3.0:
        return "Học viên Triển vọng", "hold"
    return "Cần luyện thêm", "sell"


def _build_state(game: Dict[str, object]) -> Dict[str, object]:
    bars: List[Dict[str, object]] = game["bars"]  # type: ignore[assignment]
    cursor = int(game["cursor"])
    start_cursor = int(game["start_cursor"])
    end_cursor = len(bars) - 1
    visible_bars = bars[: cursor + 1]
    cur_bar = visible_bars[-1]
    cur_price = float(cur_bar["close"])

    cash = float(game["cash"])
    initial_cash = float(game["initial_cash"])
    shares = int(game["shares"])
    avg_price = float(game["avg_price"])
    t_plus = int(game["t_plus_remaining"])
    mv = shares * cur_price
    nav = cash + mv
    total_return_pct = ((nav - initial_cash) / initial_cash * 100.0) if initial_cash > 0 else 0.0
    unrealized_pnl = (cur_price - avg_price) * shares if shares > 0 else 0.0
    unrealized_pct = ((cur_price - avg_price) / avg_price * 100.0) if shares > 0 and avg_price > 0 else 0.0

    # Track peak & drawdown
    peak = max(float(game["peak_equity"]), nav)
    game["peak_equity"] = peak
    dd = ((nav - peak) / peak * 100.0) if peak > 0 else 0.0
    if dd < float(game["max_drawdown_pct"]):
        game["max_drawdown_pct"] = dd

    step_now = cursor - start_cursor
    total_steps = end_cursor - start_cursor
    finished = cursor >= end_cursor or bool(game["finished"])

    # Current session price status (trần/sàn)
    ceiling = float(cur_bar.get("ceiling", cur_price * 1.07))
    floor = float(cur_bar.get("floor", cur_price * 0.93))
    limit_flag = ""
    if cur_price >= ceiling - 1e-6:
        limit_flag = "CEILING"
    elif cur_price <= floor + 1e-6:
        limit_flag = "FLOOR"

    state: Dict[str, object] = {
        "game_id": str(game["game_id"]),
        "symbol": str(game["symbol"]),
        "info": game["info"],
        "data_source": str(game["data_source"]),
        "finished": finished,
        "step": step_now,
        "total_steps": total_steps,
        "current_date": str(cur_bar["date"]),
        "current_price": round(cur_price, 0),
        "limit_flag": limit_flag,
        "cash": round(cash, 0),
        "initial_cash": round(initial_cash, 0),
        "market_value": round(mv, 0),
        "nav": round(nav, 0),
        "total_return_pct": round(total_return_pct, 2),
        "max_drawdown_pct": round(float(game["max_drawdown_pct"]), 2),
        "total_fees_taxes": round(float(game["total_fees_taxes"]), 0),
        "position": (
            {
                "shares": shares,
                "avg_price": round(avg_price, 0),
                "unrealized_pnl": round(unrealized_pnl, 0),
                "unrealized_pct": round(unrealized_pct, 2),
                "t_plus_remaining": t_plus,
            }
            if shares > 0
            else None
        ),
        "visible_bars": visible_bars,
        "overlays": _calc_overlays(visible_bars),
        "markers": game["markers"],
        "trades": game["trades"],
        "logs": game["logs"][-20:][::-1],
    }

    if finished:
        # Compare player performance against Buy & Hold and EMA Crossover Bot over playable slice
        play_slice = bars[start_cursor : end_cursor + 1]
        start_p = float(play_slice[0]["close"])
        end_p = float(play_slice[-1]["close"])
        bh_ret = ((end_p - start_p) / start_p * 100.0) if start_p > 0 else 0.0

        bot_bt = backtest.run_backtest(
            bars=play_slice,
            strategy_id="ema_cross",
            params={"fast_period": 12, "slow_period": 26},
            initial_capital=initial_cash,
            settlement_days=2,
            stop_loss_pct=0.07,
            take_profit_pct=0.18,
            execution_mode="next_open",
        )
        bot_ret = float(bot_bt["metrics"]["total_return_pct"])  # type: ignore[index]
        badge, badge_level = _rank_badge(total_return_pct, bh_ret, bot_ret)

        trades: List[Dict[str, object]] = game["trades"]  # type: ignore[assignment]
        wins = sum(1 for t in trades if float(t["pnl"]) > 0)
        win_rate = (wins / len(trades) * 100.0) if trades else 0.0

        state["summary"] = {
            "user_return_pct": round(total_return_pct, 2),
            "buy_hold_return_pct": round(bh_ret, 2),
            "bot_return_pct": round(bot_ret, 2),
            "alpha_vs_bh": round(total_return_pct - bh_ret, 2),
            "alpha_vs_bot": round(total_return_pct - bot_ret, 2),
            "total_trades": len(trades),
            "win_rate_pct": round(win_rate, 1),
            "badge": badge,
            "badge_level": badge_level,
        }

    state["game_token"] = _encode_game_token(game)
    return state


def _get_game(game_id: str, game_token: Optional[str] = None) -> Dict[str, object]:
    game = _GAMES.get(game_id)
    if not game and game_token:
        restored = _decode_game_token(game_token)
        if restored and str(restored.get("game_id")) == game_id:
            _GAMES[game_id] = restored
            game = restored
    if not game:
        raise ValueError("Phiên chơi thử không tồn tại hoặc đã hết hạn. Vui lòng bấm Bắt đầu mới.")
    return game


def create_game(
    symbol: str = "FPT",
    initial_cash: float = 100_000_000.0,
    play_bars: int = 80,
    warmup_bars: int = 60,
    source: str = "auto",
) -> Dict[str, object]:
    """Start a new blind bar-by-bar replay trading game."""
    sym = symbol.upper().strip()
    if sym == "RANDOM":
        sym = str(random.choice(market_data.list_symbols())["symbol"])

    total_needed = warmup_bars + play_bars + 1
    data = market_data.get_ohlcv(symbol=sym, num_bars=max(total_needed, 220), source=source)
    all_bars: List[Dict[str, object]] = data["bars"]  # type: ignore[assignment]

    if len(all_bars) < warmup_bars + 25:
        raise ValueError("Không đủ dữ liệu để tạo phiên chơi thử.")

    # Pick a random starting slice when enough history exists so replays stay fresh
    max_offset = max(0, len(all_bars) - total_needed)
    offset = random.randint(0, max_offset) if max_offset > 0 else 0
    game_bars = all_bars[offset : offset + total_needed]
    start_cursor = min(warmup_bars, len(game_bars) - 20)

    game_id = uuid.uuid4().hex[:12]
    game: Dict[str, object] = {
        "game_id": game_id,
        "symbol": str(data["symbol"]),
        "info": data["info"],
        "data_source": str(data["source"]),
        "bars": game_bars,
        "start_cursor": start_cursor,
        "cursor": start_cursor,
        "finished": False,
        "cash": float(initial_cash),
        "initial_cash": float(initial_cash),
        "shares": 0,
        "avg_price": 0.0,
        "entry_fee": 0.0,
        "entry_date": "",
        "t_plus_remaining": 0,
        "peak_equity": float(initial_cash),
        "max_drawdown_pct": 0.0,
        "total_fees_taxes": 0.0,
        "markers": [],
        "trades": [],
        "logs": [
            f"Bắt đầu ván chơi thử {data['symbol']} ({len(game_bars) - 1 - start_cursor} phiên ẩn). Vốn: {initial_cash:,.0f} ₫."
        ],
    }
    _GAMES[game_id] = game
    # Keep memory bounded
    if len(_GAMES) > 50:
        oldest_key = next(iter(_GAMES))
        _GAMES.pop(oldest_key, None)

    return _build_state(game)


def step_game(game_id: str, days: int = 1, game_token: Optional[str] = None) -> Dict[str, object]:
    """Advance the replay by N trading sessions and decrement T+2 lock."""
    game = _get_game(game_id, game_token)
    bars: List[Dict[str, object]] = game["bars"]  # type: ignore[assignment]
    end_cursor = len(bars) - 1
    step_count = max(1, min(30, int(days)))

    for _ in range(step_count):
        if int(game["cursor"]) >= end_cursor:
            game["finished"] = True
            break
        game["cursor"] = int(game["cursor"]) + 1
        if int(game["shares"]) > 0 and int(game["t_plus_remaining"]) > 0:
            game["t_plus_remaining"] = int(game["t_plus_remaining"]) - 1

    if int(game["cursor"]) >= end_cursor:
        game["finished"] = True
        game["logs"].append("Đã đi đến phiên cuối cùng! Xem bảng tổng kết bên dưới.")  # type: ignore[union-attr]

    return _build_state(game)


def finish_game(game_id: str, game_token: Optional[str] = None) -> Dict[str, object]:
    """Jump to the end of the replay session and return final scorecard."""
    game = _get_game(game_id, game_token)
    bars: List[Dict[str, object]] = game["bars"]  # type: ignore[assignment]
    game["cursor"] = len(bars) - 1
    game["t_plus_remaining"] = 0
    game["finished"] = True
    game["logs"].append("Kết thúc ván chơi thử sớm — đã mở khóa bảng so sánh.")  # type: ignore[union-attr]
    return _build_state(game)


def trade_game(game_id: str, side: str, alloc_pct: float = 0.5, game_token: Optional[str] = None) -> Dict[str, object]:
    """Execute a BUY or SELL order in the replay game at the current visible session close."""
    game = _get_game(game_id, game_token)
    if bool(game["finished"]):
        raise ValueError("Ván chơi thử đã kết thúc. Hãy bấm Chơi ván mới.")

    bars: List[Dict[str, object]] = game["bars"]  # type: ignore[assignment]
    cursor = int(game["cursor"])
    cur_bar = bars[cursor]
    price = float(cur_bar["close"])
    date = str(cur_bar["date"])
    ceiling = float(cur_bar.get("ceiling", price * 1.07))
    floor = float(cur_bar.get("floor", price * 0.93))
    side_u = side.upper().strip()

    if side_u == "BUY":
        if price >= ceiling - 1e-6:
            raise ValueError("Cổ phiếu đang kịch TRẦN (mất thanh khoản bên bán) — không thể khớp MUA.")
        cash = float(game["cash"])
        pct = max(0.05, min(1.0, float(alloc_pct)))
        budget = cash * pct
        qty = (int(budget / (price * (1.0 + BUY_FEE_PCT))) // LOT_SIZE) * LOT_SIZE
        if qty < LOT_SIZE:
            raise ValueError("Không đủ tiền mặt cho tối thiểu 1 lô (100 cổ phiếu).")
        gross = qty * price
        fee = gross * BUY_FEE_PCT
        total_cost = gross + fee
        if total_cost > cash:
            qty -= LOT_SIZE
            if qty < LOT_SIZE:
                raise ValueError("Không đủ tiền mặt sau phí để mua 100 cổ phiếu.")
            gross = qty * price
            fee = gross * BUY_FEE_PCT
            total_cost = gross + fee

        old_qty = int(game["shares"])
        old_avg = float(game["avg_price"])
        new_qty = old_qty + qty
        new_avg = ((old_qty * old_avg) + gross) / new_qty if new_qty > 0 else price

        game["cash"] = cash - total_cost
        game["shares"] = new_qty
        game["avg_price"] = new_avg
        game["entry_fee"] = float(game["entry_fee"]) + fee
        if old_qty == 0:
            game["entry_date"] = date
        game["t_plus_remaining"] = 2
        game["total_fees_taxes"] = float(game["total_fees_taxes"]) + fee
        game["markers"].append({"index": cursor, "date": date, "type": "BUY", "price": price, "shares": qty})  # type: ignore[union-attr]
        game["logs"].append(f"[{date}] MUA {qty:,} CP @ {price:,.0f} ₫ (khóa T+2).")  # type: ignore[union-attr]

    elif side_u == "SELL":
        shares = int(game["shares"])
        if shares < LOT_SIZE:
            raise ValueError("Bạn chưa nắm giữ cổ phiếu nào để bán.")
        if int(game["t_plus_remaining"]) > 0:
            raise ValueError(f"Cổ phiếu đang chờ về (T+{game['t_plus_remaining']}), hãy qua phiên để bán.")
        if price <= floor + 1e-6:
            raise ValueError("Cổ phiếu đang kịch SÀN (mất thanh khoản bên mua) — chưa thể khớp BÁN.")

        pct = max(0.05, min(1.0, float(alloc_pct)))
        sell_qty = shares if pct >= 0.99 else (int(shares * pct) // LOT_SIZE) * LOT_SIZE
        if sell_qty < LOT_SIZE:
            sell_qty = LOT_SIZE
        sell_qty = min(sell_qty, shares)

        gross = sell_qty * price
        fee = gross * SELL_FEE_PCT
        tax = gross * SELL_TAX_PCT
        net = gross - fee - tax

        avg_p = float(game["avg_price"])
        prop_entry_fee = float(game["entry_fee"]) * (sell_qty / shares)
        cost_basis = sell_qty * avg_p + prop_entry_fee
        pnl = net - cost_basis
        pnl_pct = (pnl / cost_basis * 100.0) if cost_basis > 0 else 0.0

        game["cash"] = float(game["cash"]) + net
        game["shares"] = shares - sell_qty
        game["entry_fee"] = max(0.0, float(game["entry_fee"]) - prop_entry_fee)
        if int(game["shares"]) == 0:
            game["avg_price"] = 0.0
            game["entry_date"] = ""
        game["total_fees_taxes"] = float(game["total_fees_taxes"]) + fee + tax
        game["markers"].append({"index": cursor, "date": date, "type": "SELL", "price": price, "shares": sell_qty})  # type: ignore[union-attr]
        game["trades"].append(  # type: ignore[union-attr]
            {
                "entry_date": str(game["entry_date"] or date),
                "exit_date": date,
                "shares": sell_qty,
                "entry_price": round(avg_p, 0),
                "exit_price": round(price, 0),
                "pnl": round(pnl, 0),
                "pnl_pct": round(pnl_pct, 2),
            }
        )
        game["logs"].append(f"[{date}] BÁN {sell_qty:,} CP @ {price:,.0f} ₫ ({pnl:+,.0f} ₫ / {pnl_pct:+.2f}%).")  # type: ignore[union-attr]
    else:
        raise ValueError("side phải là BUY hoặc SELL.")

    return _build_state(game)
