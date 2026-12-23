---
name: risk-management
description: "Portfolio-level risk controls, drawdown management, concentration limits, and circuit breakers adapted for Vietnam stock trading (HOSE/HNX, T+2 settlement, lot 100). Adapted from agiprolabs/claude-trading-skills."
---

# Risk Management (Vietnam Stock Market)

Source: https://github.com/agiprolabs/claude-trading-skills/tree/main/skills/risk-management

## Priority Hierarchy

1. **Survival** — Prevent account ruin; no single trade or week should threaten continuity.
2. **Capital Preservation** — Losses compound geometrically: `-20%` needs `+25%` to recover; `-50%` needs `+100%`.
3. **Growth** — Pursue returns only after risk caps are enforced.

## Portfolio Controls

### 1. Maximum Drawdown Circuit Breakers
| Account Profile | Max Drawdown | Action |
|---|---|---|
| Conservative | `-10%` | Pause bot, review strategy & regime |
| Moderate | `-15%` | Halt new buys, halve position sizes on restart |
| Aggressive | `-20%` | Mandatory full halt & cooling-off period |

### 2. Daily & Weekly Loss Limits
- Stop opening new positions if daily realized + unrealized P&L drops below `-3%` (moderate) to `-4%` (aggressive).
- Reduce new position size by `50%` if weekly loss exceeds `-5%`.
- Full halt for the week if weekly loss exceeds `-8%`.

### 3. VN Market Concentration Limits
- **Single VN30 / Blue-chip ticker** (e.g. `VCB`, `FPT`, `HPG`, `VNM`): max `25–30%` of NAV.
- **Single mid-cap ticker** (e.g. `PVS`, `SHS`): max `15%` of NAV.
- **Single sector** (e.g. Ngân hàng, Chứng khoán, Thép): max `40%` of NAV.
- **Cash reserve**: keep at least `20%` cash in normal regimes; `50%+` when VN-Index is in downtrend.

### 4. T+2 Liquidity & Floor-Lock Risk
Because HOSE (`±7%`) and HNX (`±10%`) enforce daily price limits and `T+2` settlement:
- A stock hitting consecutive floor sessions (`giảm sàn mất thanh khoản`) cannot be exited via stop-loss until buyers return **and** shares settle.
- Factor potential gap risk of `2 × limit_pct` (`14%` on HOSE, `20%` on HNX) into worst-case position sizing.
