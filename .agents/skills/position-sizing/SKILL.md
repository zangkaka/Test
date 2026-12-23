---
name: position-sizing
description: "Position sizing methods (Fixed Fractional, ATR Volatility-Adjusted, Kelly Criterion) adapted for Vietnam stock lot-100 rounding and T+2 gap risk. Adapted from agiprolabs/claude-trading-skills."
---

# Position Sizing (Vietnam Stock Market)

Source: https://github.com/agiprolabs/claude-trading-skills/tree/main/skills/position-sizing

> Entry signals determine direction; position size determines survival.

## 1. Fixed Fractional Sizing (Recommended Default)

Risk a fixed percentage of NAV per trade based on distance to stop-loss, then round **down** to multiples of `100` shares:

```python
def calc_vn_position_size(
    nav: float,
    risk_pct: float,          # e.g. 0.015 (1.5% NAV risk per trade)
    entry_price: float,       # VND
    stop_loss_price: float,   # VND
    max_alloc_pct: float = 0.30,
    lot_size: int = 100,
    buy_fee_pct: float = 0.0015,
) -> int:
    price_risk = entry_price - stop_loss_price
    if price_risk <= 0:
        return 0
    risk_budget = nav * risk_pct
    raw_by_risk = int(risk_budget / price_risk)
    max_by_alloc = int((nav * max_alloc_pct) / (entry_price * (1.0 + buy_fee_pct)))
    qty = min(raw_by_risk, max_by_alloc)
    return (qty // lot_size) * lot_size
```

Risk tiers:
- **Conservative**: `0.5% – 1.0%` NAV per trade
- **Standard**: `1.0% – 2.0%` NAV per trade
- **Aggressive**: `2.5% – 3.0%` NAV per trade (only with verified OOS edge)

## 2. Volatility-Adjusted (ATR) Sizing

Scale position size inversely with volatility (`ATR(14)`):
- Use `stop_distance = 2.0 * ATR(14)` to reduce premature whipsaws.
- High-beta stocks (e.g. `SSI`, `SHS`) automatically get smaller share allocations than low-volatility stocks (e.g. `VNM`, `VCB`).

## 3. Half-Kelly Criterion

Use **Half-Kelly** (`0.5 * f*`) only after at least `30+` closed trades:
```
f* = W - (1 - W) / R
```
where `W` = win rate and `R` = average win / average loss (payoff ratio). Cap at `max_alloc_pct` (`<= 30%` per single VN ticker).
