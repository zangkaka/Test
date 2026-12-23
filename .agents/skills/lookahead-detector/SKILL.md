---
name: lookahead-detector
description: "Audit a trading backtest or strategy for lookahead bias (using information that was not yet known when a simulated decision was made). Adapted from botjockie-lab/lookahead-detector for VNQuantBot (VN stocks, EOD/intraday bars, T+2 settlement)."
---

# Lookahead Bias Detector

Source: https://github.com/botjockie-lab/lookahead-detector

Audit a trading backtest before trusting any metric, after modifying the backtest loop, when results look too good, or when paper/live fills disagree with backtest trades.

**Lookahead bias** = a simulated decision uses information that would only exist *later* than the timestamp when the simulation executes the order.

## Step 0 — Gather Timing Conventions

Read the backtest loop (`backend/backtest.py`), signal generator (`backend/strategies.py`), indicators (`backend/indicators.py`), data loader (`backend/market_data.py`), and paper broker (`backend/broker.py`). Note:

- Bar resolution (e.g. daily `1D` EOD bars from DNSE or synthetic generator).
- What each timestamp represents (open vs close of the trading day).
- When each decision is made and at what price the fill occurs.

## Step 1 — Static Timing Audit Checklist

Check every item and mark `KNOWN` or `FUTURE`:

1. **Open vs Close Stamps**: Daily `close`, `high`, `low`, `volume`, and indicators computed from them are only final at bar close (15:00 ICT on HOSE/HNX).
2. **Signal-Then-Execute Timing**: A signal computed from bar `i`'s `close` should fill at bar `i+1`'s `open` (or explicitly documented ATC close execution). Never fill at bar `i`'s `open` using bar `i`'s `close`.
3. **Intrabar Ordering**: If both stop-loss and take-profit touch inside a single bar (`low <= SL` and `high >= TP`), assume worst case (stop hit first) or use finer intraday bars.
4. **Higher-Timeframe Joins**: Weekly/monthly indicators joined onto daily bars must come from the previous completed period (`shift(1)`).
5. **Rolling / Normalization Windows**: Z-scores, percentiles, min/max, scalers, and parameter fits must only use past rows (`<= i`).
6. **Negative Shifts / Future Indexing**: Search for `shift(-`, `[i+1]`, `[::-1]`, `bfill`, or precomputed full-series statistics.
7. **Same-Bar Entry & Exit**: Never evaluate stop-loss/take-profit on the entry bar using prices before entry.
8. **VN Market Realism**:
   - Lot size rounded to multiples of `100` shares.
   - `T+2` settlement lock enforced before allowing sell/SL/TP.
   - Price limits respected (no buys at ceiling / no sells at floor).
   - Brokerage fees (`0.15%`) and sell tax (`0.1%`) deducted.
9. **Incomplete / Live-Bar Caches**: Never cache an unfinished intraday bar as a closed daily bar.

## Step 2 — Empirical Tests

1. **Shift Test**: Delay entry execution by +1 bar and re-run.
   - Small, smooth degradation → clean on this axis.
   - Large collapse (e.g. Profit Factor `1.6 -> 0.9`) → suspected lookahead bug.
2. **Truncation Test**: Run backtest on first `N` bars, then on first `N+k` bars. All trades inside the first `N` bars must be **identical** (same dates, prices, quantities).
3. **Replay Test**: Pick one trade, slice bars up to decision index `<= i`, recompute signal, verify exact match.

## Step 3 — Live/Paper vs Backtest Reconciliation

Align `PaperBroker` fills (`paper_bot.db`) against backtest trades over the same date window. Compare entry date, price, quantity, and exit reason. A constant 1-bar offset is the signature of a timestamp convention bug.
