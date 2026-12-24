"""Pluggable Broker Adapter interface & SQLite-backed PaperTradingBot with Risk Circuit Breakers."""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional

from . import market_data, strategies

_ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = (
    Path("/tmp/paper_bot.db")
    if os.environ.get("VERCEL") or not os.access(_ROOT_DIR, os.W_OK)
    else _ROOT_DIR / "paper_bot.db"
)


class BaseBroker(ABC):
    """Abstract adapter for connecting real VN brokerages (DNSE Entrade X, SSI FastConnect, VPS)."""

    @abstractmethod
    def get_account_state(self) -> Dict[str, object]:
        raise NotImplementedError

    @abstractmethod
    def place_order(self, symbol: str, side: str, shares: int, price: float, reason: str = "") -> Dict[str, object]:
        raise NotImplementedError


class PaperBroker(BaseBroker):
    """Simulated automated trading bot broker persisted in SQLite with T+2 lock & risk circuit breakers."""

    def __init__(
        self,
        db_path: Path = DB_PATH,
        initial_cash: float = 200_000_000.0,
        buy_fee_pct: float = 0.0015,
        sell_fee_pct: float = 0.0015,
        sell_tax_pct: float = 0.001,
    ) -> None:
        self.db_path = db_path
        self.initial_cash = initial_cash
        self.buy_fee_pct = buy_fee_pct
        self.sell_fee_pct = sell_fee_pct
        self.sell_tax_pct = sell_tax_pct
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_account (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    cash REAL NOT NULL,
                    initial_cash REAL NOT NULL,
                    is_running INTEGER NOT NULL DEFAULT 0,
                    symbol TEXT NOT NULL DEFAULT 'FPT',
                    strategy_id TEXT NOT NULL DEFAULT 'ema_cross',
                    params_json TEXT NOT NULL DEFAULT '{"fast_period":12,"slow_period":26}',
                    allocation_pct REAL NOT NULL DEFAULT 0.25,
                    stop_loss_pct REAL NOT NULL DEFAULT 0.07,
                    take_profit_pct REAL NOT NULL DEFAULT 0.15,
                    peak_equity REAL NOT NULL DEFAULT 200000000.0,
                    max_drawdown_limit_pct REAL NOT NULL DEFAULT 0.15,
                    max_single_alloc_pct REAL NOT NULL DEFAULT 0.30,
                    min_cash_reserve_pct REAL NOT NULL DEFAULT 0.20,
                    circuit_breaker_tripped INTEGER NOT NULL DEFAULT 0,
                    circuit_breaker_reason TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            # Migration-safe columns for existing SQLite databases
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(bot_account)").fetchall()
            }
            migrations = [
                ("peak_equity", f"REAL NOT NULL DEFAULT {self.initial_cash}"),
                ("max_drawdown_limit_pct", "REAL NOT NULL DEFAULT 0.15"),
                ("max_single_alloc_pct", "REAL NOT NULL DEFAULT 0.30"),
                ("min_cash_reserve_pct", "REAL NOT NULL DEFAULT 0.20"),
                ("circuit_breaker_tripped", "INTEGER NOT NULL DEFAULT 0"),
                ("circuit_breaker_reason", "TEXT NOT NULL DEFAULT ''"),
            ]
            for col_name, col_def in migrations:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE bot_account ADD COLUMN {col_name} {col_def}")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_positions (
                    symbol TEXT PRIMARY KEY,
                    shares INTEGER NOT NULL,
                    avg_price REAL NOT NULL,
                    buy_date TEXT NOT NULL,
                    t_plus_remaining INTEGER NOT NULL DEFAULT 2
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    shares INTEGER NOT NULL,
                    price REAL NOT NULL,
                    fee_tax REAL NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    level TEXT NOT NULL,
                    message TEXT NOT NULL
                )
                """
            )
            row = conn.execute("SELECT id FROM bot_account WHERE id = 1").fetchone()
            if not row:
                now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                conn.execute(
                    """
                    INSERT INTO bot_account (
                        id, cash, initial_cash, is_running, symbol, strategy_id, params_json,
                        allocation_pct, stop_loss_pct, take_profit_pct, peak_equity, updated_at
                    )
                    VALUES (1, ?, ?, 0, 'FPT', 'ema_cross', ?, 0.25, 0.07, 0.15, ?, ?)
                    """,
                    (
                        self.initial_cash,
                        self.initial_cash,
                        json.dumps({"fast_period": 12, "slow_period": 26}),
                        self.initial_cash,
                        now,
                    ),
                )
                conn.execute(
                    "INSERT INTO bot_logs (created_at, level, message) VALUES (?, 'INFO', ?)",
                    (now, "Khởi tạo tài khoản Paper Trading thành công với vốn 200,000,000 VND (Circuit Breaker bật)."),
                )

    def _log(self, conn: sqlite3.Connection, level: str, message: str) -> None:
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT INTO bot_logs (created_at, level, message) VALUES (?, ?, ?)",
            (now, level, message),
        )

    def _compute_nav(self, conn: sqlite3.Connection, override_symbol: Optional[str] = None, override_price: Optional[float] = None) -> tuple[float, float, Dict[str, float]]:
        acc = conn.execute("SELECT cash FROM bot_account WHERE id = 1").fetchone()
        cash = float(acc["cash"])
        rows = conn.execute("SELECT symbol, shares FROM bot_positions").fetchall()
        mv_map: Dict[str, float] = {}
        total_mv = 0.0
        for r in rows:
            sym = str(r["symbol"])
            qty = int(r["shares"])
            if override_symbol and sym == override_symbol and override_price is not None:
                px = float(override_price)
            else:
                d = market_data.get_ohlcv(sym, source="auto", num_bars=30)
                px = float(d["bars"][-1]["close"])  # type: ignore[index]
            mv = qty * px
            mv_map[sym] = mv
            total_mv += mv
        return cash + total_mv, total_mv, mv_map

    def _check_and_trip_circuit_breaker(self, conn: sqlite3.Connection, total_equity: float) -> tuple[bool, str, float, float]:
        acc = conn.execute("SELECT * FROM bot_account WHERE id = 1").fetchone()
        peak = max(float(acc["peak_equity"] or acc["initial_cash"]), total_equity)
        dd_pct = ((total_equity - peak) / peak * 100.0) if peak > 0 else 0.0
        limit_pct = float(acc["max_drawdown_limit_pct"])
        tripped = bool(acc["circuit_breaker_tripped"])
        reason = str(acc["circuit_breaker_reason"] or "")

        if peak > float(acc["peak_equity"] or 0):
            conn.execute("UPDATE bot_account SET peak_equity = ? WHERE id = 1", (peak,))

        if not tripped and dd_pct <= -limit_pct * 100.0:
            tripped = True
            reason = f"Ngắt mạch Drawdown: sụt giảm {dd_pct:.2f}% vượt ngưỡng -{limit_pct * 100:.1f}%."
            now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """
                UPDATE bot_account
                SET circuit_breaker_tripped = 1, circuit_breaker_reason = ?, is_running = 0, updated_at = ?
                WHERE id = 1
                """,
                (reason, now),
            )
            self._log(conn, "RISK", f"[CIRCUIT BREAKER] {reason} Đã tự động tạm dừng bot & khóa lệnh MUA.")

        return tripped, reason, peak, dd_pct

    def update_config(
        self,
        symbol: str,
        strategy_id: str,
        params: Dict[str, float],
        allocation_pct: float = 0.25,
        stop_loss_pct: float = 0.07,
        take_profit_pct: float = 0.15,
    ) -> Dict[str, object]:
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE bot_account
                SET symbol = ?, strategy_id = ?, params_json = ?, allocation_pct = ?,
                    stop_loss_pct = ?, take_profit_pct = ?, updated_at = ?
                WHERE id = 1
                """,
                (
                    symbol.upper(),
                    strategy_id,
                    json.dumps(params),
                    max(0.05, min(1.0, allocation_pct)),
                    max(0.0, min(0.5, stop_loss_pct)),
                    max(0.0, min(1.0, take_profit_pct)),
                    now,
                ),
            )
            self._log(conn, "INFO", f"Cập nhật cấu hình bot: {symbol.upper()} | Chiến lược: {strategy_id}.")
        return self.get_account_state()

    def update_risk_config(
        self,
        max_drawdown_limit_pct: float = 0.15,
        max_single_alloc_pct: float = 0.30,
        min_cash_reserve_pct: float = 0.20,
    ) -> Dict[str, object]:
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        dd_lim = max(0.03, min(0.50, max_drawdown_limit_pct))
        single_lim = max(0.05, min(1.0, max_single_alloc_pct))
        cash_lim = max(0.0, min(0.80, min_cash_reserve_pct))
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE bot_account
                SET max_drawdown_limit_pct = ?, max_single_alloc_pct = ?, min_cash_reserve_pct = ?, updated_at = ?
                WHERE id = 1
                """,
                (dd_lim, single_lim, cash_lim, now),
            )
            self._log(
                conn,
                "INFO",
                f"Cập nhật quản trị rủi ro: Max DD -{dd_lim*100:.0f}%, Max/mã {single_lim*100:.0f}%, Tiền mặt tối thiểu {cash_lim*100:.0f}%.",
            )
        return self.get_account_state()

    def reset_circuit_breaker(self) -> Dict[str, object]:
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as conn:
            nav, _, _ = self._compute_nav(conn)
            conn.execute(
                """
                UPDATE bot_account
                SET circuit_breaker_tripped = 0, circuit_breaker_reason = '', peak_equity = ?, updated_at = ?
                WHERE id = 1
                """,
                (nav, now),
            )
            self._log(conn, "INFO", f"Đã gỡ ngắt mạch (Circuit Breaker). Đặt lại đỉnh vốn theo NAV hiện tại: {nav:,.0f} VND.")
        return self.get_account_state()

    def set_running(self, running: bool) -> Dict[str, object]:
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as conn:
            acc = conn.execute("SELECT circuit_breaker_tripped FROM bot_account WHERE id = 1").fetchone()
            if running and int(acc["circuit_breaker_tripped"]):
                raise ValueError("Circuit Breaker đang kích hoạt! Vui lòng gỡ ngắt mạch trước khi bật lại bot.")
            conn.execute(
                "UPDATE bot_account SET is_running = ?, updated_at = ? WHERE id = 1",
                (1 if running else 0, now),
            )
            msg = "Bot giao dịch đã BẬT (Paper Trading mode)." if running else "Bot giao dịch đã TẠM DỪNG."
            self._log(conn, "INFO", msg)
        return self.get_account_state()

    def reset_account(self, initial_cash: Optional[float] = None) -> Dict[str, object]:
        cash = float(initial_cash) if initial_cash and initial_cash >= 1_000_000 else self.initial_cash
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as conn:
            conn.execute("DELETE FROM bot_positions")
            conn.execute("DELETE FROM bot_orders")
            conn.execute("DELETE FROM bot_logs")
            conn.execute(
                """
                UPDATE bot_account
                SET cash = ?, initial_cash = ?, peak_equity = ?, is_running = 0,
                    circuit_breaker_tripped = 0, circuit_breaker_reason = '', updated_at = ?
                WHERE id = 1
                """,
                (cash, cash, cash, now),
            )
            self._log(conn, "INFO", f"Đã reset tài khoản Paper Trading về {cash:,.0f} VND.")
        return self.get_account_state()

    def place_order(self, symbol: str, side: str, shares: int, price: float, reason: str = "") -> Dict[str, object]:
        sym = symbol.upper()
        side_u = side.upper()
        qty = (int(shares) // 100) * 100
        if qty < 100:
            raise ValueError("Khối lượng đặt lệnh phải là bội số của 100 cổ phiếu.")

        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        today = dt.date.today().isoformat()

        with self._conn() as conn:
            acc = conn.execute("SELECT * FROM bot_account WHERE id = 1").fetchone()
            cash = float(acc["cash"])

            if side_u == "BUY":
                nav, _, mv_map = self._compute_nav(conn, override_symbol=sym, override_price=price)
                tripped, cb_reason, _, _ = self._check_and_trip_circuit_breaker(conn, nav)
                if tripped:
                    raise ValueError(f"Lệnh MUA bị chặn bởi Circuit Breaker: {cb_reason}")

                fee = qty * price * self.buy_fee_pct
                total_cost = qty * price + fee
                if total_cost > cash:
                    raise ValueError(f"Không đủ tiền mặt. Cần {total_cost:,.0f} VND, hiện có {cash:,.0f} VND.")

                # Enforce single-ticker concentration limit
                max_single = float(acc["max_single_alloc_pct"])
                projected_sym_val = mv_map.get(sym, 0.0) + qty * price
                if nav > 0 and (projected_sym_val / nav) > max_single + 1e-6:
                    raise ValueError(
                        f"Vượt giới hạn tỷ trọng mã {sym}: {(projected_sym_val / nav * 100):.1f}% > {max_single * 100:.0f}% NAV."
                    )

                # Enforce minimum cash reserve
                min_cash = float(acc["min_cash_reserve_pct"])
                projected_cash_ratio = (cash - total_cost) / nav if nav > 0 else 0.0
                if min_cash > 0 and projected_cash_ratio < min_cash - 1e-6:
                    raise ValueError(
                        f"Chạm ngưỡng tiền mặt dự phòng tối thiểu: còn {(projected_cash_ratio * 100):.1f}% < {min_cash * 100:.0f}% NAV."
                    )

                cash -= total_cost
                pos = conn.execute("SELECT * FROM bot_positions WHERE symbol = ?", (sym,)).fetchone()
                if pos:
                    old_qty = int(pos["shares"])
                    old_avg = float(pos["avg_price"])
                    new_qty = old_qty + qty
                    new_avg = (old_qty * old_avg + qty * price) / new_qty
                    conn.execute(
                        "UPDATE bot_positions SET shares = ?, avg_price = ?, buy_date = ?, t_plus_remaining = 2 WHERE symbol = ?",
                        (new_qty, new_avg, today, sym),
                    )
                else:
                    conn.execute(
                        "INSERT INTO bot_positions (symbol, shares, avg_price, buy_date, t_plus_remaining) VALUES (?, ?, ?, ?, 2)",
                        (sym, qty, price, today),
                    )
                conn.execute("UPDATE bot_account SET cash = ?, updated_at = ? WHERE id = 1", (cash, now))
                conn.execute(
                    "INSERT INTO bot_orders (created_at, symbol, side, shares, price, fee_tax, status, reason) VALUES (?, ?, 'BUY', ?, ?, ?, 'FILLED', ?)",
                    (now, sym, qty, price, round(fee, 0), reason or "Lệnh mua thủ công/bot"),
                )
                self._log(conn, "BUY", f"KHỚP MUA {qty:,} {sym} @ {price:,.0f} VND ({reason or 'Manual'}).")
                return {"status": "FILLED", "side": "BUY", "symbol": sym, "shares": qty, "price": price, "fee_tax": round(fee, 0)}

            elif side_u == "SELL":
                pos = conn.execute("SELECT * FROM bot_positions WHERE symbol = ?", (sym,)).fetchone()
                if not pos or int(pos["shares"]) < qty:
                    raise ValueError(f"Không đủ cổ phiếu {sym} để bán.")
                if int(pos["t_plus_remaining"]) > 0:
                    raise ValueError(f"Cổ phiếu {sym} đang chờ về (T+{pos['t_plus_remaining']}), chưa thể bán.")
                gross = qty * price
                fee = gross * self.sell_fee_pct
                tax = gross * self.sell_tax_pct
                net = gross - fee - tax
                cash += net
                rem = int(pos["shares"]) - qty
                if rem == 0:
                    conn.execute("DELETE FROM bot_positions WHERE symbol = ?", (sym,))
                else:
                    conn.execute("UPDATE bot_positions SET shares = ? WHERE symbol = ?", (rem, sym))
                conn.execute("UPDATE bot_account SET cash = ?, updated_at = ? WHERE id = 1", (cash, now))
                conn.execute(
                    "INSERT INTO bot_orders (created_at, symbol, side, shares, price, fee_tax, status, reason) VALUES (?, ?, 'SELL', ?, ?, ?, 'FILLED', ?)",
                    (now, sym, qty, price, round(fee + tax, 0), reason or "Lệnh bán thủ công/bot"),
                )
                self._log(conn, "SELL", f"KHỚP BÁN {qty:,} {sym} @ {price:,.0f} VND ({reason or 'Manual'}).")
                return {"status": "FILLED", "side": "SELL", "symbol": sym, "shares": qty, "price": price, "fee_tax": round(fee + tax, 0)}
            else:
                raise ValueError("side phải là BUY hoặc SELL.")

    def advance_settlement_and_run_signal(self) -> Dict[str, object]:
        """Simulate one T+ day tick and evaluate the latest strategy signal with risk guardrails."""
        with self._conn() as conn:
            acc = conn.execute("SELECT * FROM bot_account WHERE id = 1").fetchone()
            symbol = str(acc["symbol"])
            strategy_id = str(acc["strategy_id"])
            params = json.loads(str(acc["params_json"]))
            alloc_pct = float(acc["allocation_pct"])
            sl_pct = float(acc["stop_loss_pct"])
            tp_pct = float(acc["take_profit_pct"])
            cash = float(acc["cash"])

            conn.execute("UPDATE bot_positions SET t_plus_remaining = MAX(0, t_plus_remaining - 1)")
            pos = conn.execute("SELECT * FROM bot_positions WHERE symbol = ?", (symbol,)).fetchone()
            nav, _, _ = self._compute_nav(conn)
            tripped, cb_reason, _, _ = self._check_and_trip_circuit_breaker(conn, nav)
            conn.commit()

        data = market_data.get_ohlcv(symbol=symbol, source="auto", num_bars=260)
        bars: List[Dict[str, object]] = data["bars"]  # type: ignore[assignment]
        sig_out = strategies.generate_signals(bars, strategy_id, params)
        signals: List[int] = sig_out["signals"]  # type: ignore[assignment]
        reasons: List[str] = sig_out["reasons"]  # type: ignore[assignment]
        latest_sig = signals[-1]
        latest_reason = reasons[-1] or f"Tín hiệu {strategy_id}"
        last_close = float(bars[-1]["close"])

        action_taken = "HOLD"
        detail = f"Giá {symbol}: {last_close:,.0f} VND — Chưa có tín hiệu giao dịch mới."

        if pos:
            shares = int(pos["shares"])
            avg_price = float(pos["avg_price"])
            t_rem = int(pos["t_plus_remaining"])
            pnl_ratio = (last_close - avg_price) / avg_price if avg_price > 0 else 0.0
            if t_rem > 0:
                detail = f"Đang giữ {shares:,} {symbol} (khóa T+{t_rem}). Lãi/lỗ tạm tính: {pnl_ratio * 100:+.2f}%."
            elif sl_pct > 0 and pnl_ratio <= -sl_pct:
                self.place_order(symbol, "SELL", shares, last_close, f"Bot cắt lỗ ({pnl_ratio * 100:.1f}%)")
                action_taken = "SELL"
                detail = f"Đã tự động CẮT LỖ {shares:,} {symbol} @ {last_close:,.0f} VND."
            elif tp_pct > 0 and pnl_ratio >= tp_pct:
                self.place_order(symbol, "SELL", shares, last_close, f"Bot chốt lời (+{pnl_ratio * 100:.1f}%)")
                action_taken = "SELL"
                detail = f"Đã tự động CHỐT LỜI {shares:,} {symbol} @ {last_close:,.0f} VND."
            elif latest_sig == -1:
                self.place_order(symbol, "SELL", shares, last_close, f"Bot bán: {latest_reason}")
                action_taken = "SELL"
                detail = f"Đã bán {shares:,} {symbol} theo tín hiệu {latest_reason}."
            else:
                detail = f"Giữ vị thế {shares:,} {symbol} (T+0 sẵn sàng). Lãi/lỗ: {pnl_ratio * 100:+.2f}%."
        else:
            if tripped:
                action_taken = "BLOCKED"
                detail = f"Circuit Breaker đang bật — bỏ qua tín hiệu MUA. ({cb_reason})"
            elif latest_sig == 1:
                budget = cash * alloc_pct
                qty = (int(budget / (last_close * (1.0 + self.buy_fee_pct))) // 100) * 100
                if qty >= 100:
                    try:
                        self.place_order(symbol, "BUY", qty, last_close, f"Bot mua: {latest_reason}")
                        action_taken = "BUY"
                        detail = f"Đã mua {qty:,} {symbol} @ {last_close:,.0f} VND ({latest_reason})."
                    except ValueError as exc:
                        action_taken = "BLOCKED"
                        detail = f"Bị chặn bởi quản trị rủi ro: {exc}"
                else:
                    detail = f"Có tín hiệu MUA {symbol} nhưng vốn phân bổ chưa đủ 1 lô (100 CP)."

        with self._conn() as conn:
            self._log(conn, "INFO", f"[Quét tín hiệu] {action_taken}: {detail}")

        state = self.get_account_state()
        state["last_scan"] = {"action": action_taken, "detail": detail, "price": last_close, "signal": latest_sig}
        return state

    def get_account_state(self) -> Dict[str, object]:
        with self._conn() as conn:
            acc = conn.execute("SELECT * FROM bot_account WHERE id = 1").fetchone()
            positions_rows = conn.execute("SELECT * FROM bot_positions").fetchall()
            orders_rows = conn.execute("SELECT * FROM bot_orders ORDER BY id DESC LIMIT 30").fetchall()
            logs_rows = conn.execute("SELECT * FROM bot_logs ORDER BY id DESC LIMIT 40").fetchall()

            positions: List[Dict[str, object]] = []
            market_value = 0.0
            for row in positions_rows:
                sym = str(row["symbol"])
                qty = int(row["shares"])
                avg_p = float(row["avg_price"])
                data = market_data.get_ohlcv(sym, source="auto", num_bars=60)
                cur_p = float(data["bars"][-1]["close"])  # type: ignore[index]
                mv = qty * cur_p
                market_value += mv
                pnl = (cur_p - avg_p) * qty
                pnl_pct = ((cur_p - avg_p) / avg_p * 100.0) if avg_p > 0 else 0.0
                positions.append(
                    {
                        "symbol": sym,
                        "shares": qty,
                        "avg_price": round(avg_p, 0),
                        "current_price": round(cur_p, 0),
                        "market_value": round(mv, 0),
                        "unrealized_pnl": round(pnl, 0),
                        "unrealized_pct": round(pnl_pct, 2),
                        "buy_date": str(row["buy_date"]),
                        "t_plus_remaining": int(row["t_plus_remaining"]),
                    }
                )

            cash = float(acc["cash"])
            initial = float(acc["initial_cash"])
            total_equity = cash + market_value
            tripped, cb_reason, peak_equity, dd_pct = self._check_and_trip_circuit_breaker(conn, total_equity)
            total_return_pct = ((total_equity - initial) / initial * 100.0) if initial > 0 else 0.0
            cash_ratio_pct = (cash / total_equity * 100.0) if total_equity > 0 else 100.0

        return {
            "cash": round(cash, 0),
            "initial_cash": round(initial, 0),
            "market_value": round(market_value, 0),
            "total_equity": round(total_equity, 0),
            "total_return_pct": round(total_return_pct, 2),
            "is_running": bool(acc["is_running"]) and not tripped,
            "risk_status": {
                "peak_equity": round(peak_equity, 0),
                "drawdown_pct": round(dd_pct, 2),
                "max_drawdown_limit_pct": float(acc["max_drawdown_limit_pct"]),
                "max_single_alloc_pct": float(acc["max_single_alloc_pct"]),
                "min_cash_reserve_pct": float(acc["min_cash_reserve_pct"]),
                "cash_ratio_pct": round(cash_ratio_pct, 1),
                "circuit_breaker_tripped": tripped,
                "circuit_breaker_reason": cb_reason,
            },
            "config": {
                "symbol": str(acc["symbol"]),
                "strategy_id": str(acc["strategy_id"]),
                "params": json.loads(str(acc["params_json"])),
                "allocation_pct": float(acc["allocation_pct"]),
                "stop_loss_pct": float(acc["stop_loss_pct"]),
                "take_profit_pct": float(acc["take_profit_pct"]),
            },
            "positions": positions,
            "orders": [dict(r) for r in orders_rows],
            "logs": [dict(r) for r in logs_rows],
        }
