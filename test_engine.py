"""Unit tests for VNQuantBot indicators, VN-market backtester, and PaperBroker."""

from pathlib import Path
import tempfile
import unittest

from backend import backtest, broker, game, indicators, market_data, scoring, strategies


class TestVNQuantBot(unittest.TestCase):
    def setUp(self) -> None:
        self.data = market_data.get_ohlcv("FPT", num_bars=320, source="synthetic")
        self.bars = self.data["bars"]

    def test_synthetic_data_respects_price_limits(self) -> None:
        self.assertEqual(len(self.bars), 320)
        for b in self.bars:
            self.assertLessEqual(b["high"], b["ceiling"] + 1e-6)
            self.assertGreaterEqual(b["low"], b["floor"] - 1e-6)
            self.assertGreaterEqual(b["high"], max(b["open"], b["close"]))
            self.assertLessEqual(b["low"], min(b["open"], b["close"]))

    def test_indicators(self) -> None:
        closes = [float(b["close"]) for b in self.bars]
        sma20 = indicators.sma(closes, 20)
        ema12 = indicators.ema(closes, 12)
        rsi14 = indicators.rsi(closes, 14)
        macd_res = indicators.macd(closes)
        upper, mid, lower = indicators.bollinger_bands(closes, 20, 2.0)

        self.assertIsNone(sma20[0])
        self.assertIsNotNone(sma20[19])
        self.assertIsNotNone(ema12[-1])
        self.assertTrue(0.0 <= rsi14[-1] <= 100.0)
        self.assertIsNotNone(macd_res["macd"][-1])
        self.assertGreater(upper[-1], mid[-1])
        self.assertLess(lower[-1], mid[-1])

    def test_backtest_vn_rules(self) -> None:
        res = backtest.run_backtest(
            bars=self.bars,
            strategy_id="ema_cross",
            params={"fast_period": 10, "slow_period": 25},
            initial_capital=100_000_000.0,
            settlement_days=2,
            lot_size=100,
        )
        m = res["metrics"]
        self.assertEqual(len(res["equity_curve"]), len(self.bars))
        self.assertIn("sharpe_ratio", m)
        self.assertIn("max_drawdown_pct", m)
        for t in res["trades"]:
            # Every trade must respect lot size 100 and T+2 settlement
            self.assertEqual(t["shares"] % 100, 0)
            self.assertGreaterEqual(t["holding_days"], 2)
            self.assertGreater(t["fees_taxes"], 0)

    def test_compare_strategies(self) -> None:
        ranking = backtest.compare_strategies(self.bars, initial_capital=100_000_000.0)
        self.assertEqual(len(ranking), len(strategies.STRATEGY_CATALOG))
        returns = [r["metrics"]["total_return_pct"] for r in ranking]
        self.assertEqual(returns, sorted(returns, reverse=True))

    def test_paper_broker_t_plus_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pb = broker.PaperBroker(db_path=Path(tmpdir) / "test_bot.db", initial_cash=100_000_000.0)
            # 200 shares * 100,000 = 20M (20% of NAV, within 30% single-ticker cap)
            order = pb.place_order("FPT", "BUY", 200, 100_000.0, "test buy")
            self.assertEqual(order["status"], "FILLED")
            # Cannot sell immediately due to T+2 lock
            with self.assertRaises(ValueError):
                pb.place_order("FPT", "SELL", 200, 105_000.0, "early sell")
            # Advance 2 ticks to unlock T+2
            pb.advance_settlement_and_run_signal()
            pb.advance_settlement_and_run_signal()
            state = pb.get_account_state()
            self.assertEqual(state["total_equity"] > 0, True)

    def test_paper_broker_circuit_breaker_and_limits(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pb = broker.PaperBroker(db_path=Path(tmpdir) / "cb_bot.db", initial_cash=100_000_000.0)
            # Concentration cap (default 30%): buying 40M of 100M NAV must be rejected
            with self.assertRaises(ValueError):
                pb.place_order("FPT", "BUY", 400, 100_000.0, "too big")

            # Lower max drawdown limit to 5% and simulate peak equity drop
            pb.update_risk_config(max_drawdown_limit_pct=0.05, max_single_alloc_pct=0.50, min_cash_reserve_pct=0.10)
            with pb._conn() as conn:
                conn.execute("UPDATE bot_account SET peak_equity = 120000000.0 WHERE id = 1")
            st = pb.get_account_state()
            self.assertTrue(st["risk_status"]["circuit_breaker_tripped"])
            # New BUY orders must be blocked while circuit breaker is tripped
            with self.assertRaises(ValueError):
                pb.place_order("FPT", "BUY", 100, 50_000.0, "blocked buy")
            # Clearing breaker allows trading again
            st_reset = pb.reset_circuit_breaker()
            self.assertFalse(st_reset["risk_status"]["circuit_breaker_tripped"])

    def test_trade_score_and_scanner(self) -> None:
        res = scoring.compute_trade_score("FPT", num_bars=180, source="synthetic")
        self.assertTrue(0.0 <= res["total_score"] <= 100.0)
        self.assertIn(res["rating"], {"Mua mạnh", "Mua", "Nắm giữ", "Thận trọng", "Tránh"})
        self.assertEqual(res["breakdown"]["technical"]["max"], 35)
        self.assertEqual(res["breakdown"]["fundamental"]["max"], 35)
        self.assertEqual(res["breakdown"]["market"]["max"], 20)
        self.assertEqual(res["breakdown"]["risk"]["max"], 10)

        board = scoring.scan_all_symbols(num_bars=120, source="synthetic")
        self.assertEqual(len(board), len(market_data.list_symbols()))
        scores = [x["total_score"] for x in board]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_replay_game_flow(self) -> None:
        g = game.create_game(symbol="FPT", initial_cash=100_000_000.0, play_bars=40, warmup_bars=40, source="synthetic")
        gid = g["game_id"]
        self.assertFalse(g["finished"])
        self.assertEqual(g["step"], 0)
        self.assertEqual(len(g["visible_bars"]), 41)

        # Buy 50%
        g = game.trade_game(gid, "BUY", alloc_pct=0.5)
        self.assertIsNotNone(g["position"])
        self.assertEqual(g["position"]["shares"] % 100, 0)
        self.assertEqual(g["position"]["t_plus_remaining"], 2)

        # Cannot sell immediately due to T+2 lock
        with self.assertRaises(ValueError):
            game.trade_game(gid, "SELL", alloc_pct=1.0)

        # Step forward 2 sessions to unlock T+2
        g = game.step_game(gid, days=2)
        self.assertEqual(g["position"]["t_plus_remaining"], 0)
        g = game.trade_game(gid, "SELL", alloc_pct=1.0)
        self.assertIsNone(g["position"])
        self.assertEqual(len(g["trades"]), 1)

        # Finish game and verify scorecard vs Buy & Hold and EMA Bot
        g = game.finish_game(gid)
        self.assertTrue(g["finished"])
        self.assertIn("summary", g)
        self.assertIn("buy_hold_return_pct", g["summary"])
        self.assertIn("bot_return_pct", g["summary"])

    def test_atr_and_position_sizing(self) -> None:
        atr_vals = indicators.atr(self.bars, period=14)
        self.assertIsNone(atr_vals[0])
        self.assertIsNotNone(atr_vals[-1])
        self.assertGreater(atr_vals[-1], 0)

        qty_ff = backtest.calc_vn_position_qty(
            cash=100_000_000.0,
            equity=100_000_000.0,
            fill_price=50_000.0,
            sizing_mode="fixed_fractional",
            position_size_pct=0.95,
            risk_per_trade_pct=0.02,
            stop_loss_pct=0.07,
            atr_value=atr_vals[-1],
            buy_fee_pct=0.0015,
            lot_size=100,
        )
        self.assertEqual(qty_ff % 100, 0)
        self.assertGreater(qty_ff, 0)

        qty_atr = backtest.calc_vn_position_qty(
            cash=100_000_000.0,
            equity=100_000_000.0,
            fill_price=50_000.0,
            sizing_mode="atr",
            position_size_pct=0.95,
            risk_per_trade_pct=0.02,
            stop_loss_pct=0.07,
            atr_value=2000.0,
            buy_fee_pct=0.0015,
            lot_size=100,
        )
        self.assertEqual(qty_atr % 100, 0)
        self.assertGreater(qty_atr, 0)

    def test_lookahead_audit_truncation_passes(self) -> None:
        audit = backtest.audit_lookahead(self.bars, strategy_id="ema_cross")
        self.assertTrue(audit["truncation_test"]["passed"])
        self.assertEqual(len(audit["shift_test"]["rows"]), 3)

    def test_walk_forward_validation(self) -> None:
        wf = backtest.run_walk_forward(
            bars=self.bars,
            strategy_id="ema_cross",
            train_bars=160,
            test_bars=60,
            purge_days=2,
        )
        self.assertGreaterEqual(len(wf["folds"]), 2)
        self.assertIn("wfe_ratio", wf["summary"])
        self.assertIn("verdict", wf["summary"])

    def test_vercel_serverless_compatibility(self) -> None:
        import main as vercel_entry

        self.assertIsNotNone(vercel_entry.app)

        # Simulate serverless cold start / multi-instance switch during Replay Game
        g = game.create_game(symbol="FPT", initial_cash=100_000_000.0, play_bars=35, warmup_bars=40, source="synthetic")
        gid = str(g["game_id"])
        token = str(g["game_token"])
        self.assertTrue(len(token) > 40)

        # Wipe in-memory session store to simulate hitting a fresh Vercel Lambda instance
        game._GAMES.clear()
        g2 = game.trade_game(gid, "BUY", alloc_pct=0.5, game_token=token)
        self.assertIsNotNone(g2["position"])

        game._GAMES.clear()
        g3 = game.step_game(gid, days=2, game_token=str(g2["game_token"]))
        self.assertEqual(g3["position"]["t_plus_remaining"], 0)


if __name__ == "__main__":
    unittest.main()
