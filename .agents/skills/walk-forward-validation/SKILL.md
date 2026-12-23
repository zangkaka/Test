---
name: walk-forward-validation
description: "Walk-forward validation framework for Vietnam stock trading strategies with rolling/expanding windows, purging/embargo, and overfitting detection. Adapted from agiprolabs/claude-trading-skills."
---

# Walk-Forward Validation

Source: https://github.com/agiprolabs/claude-trading-skills/tree/main/skills/walk-forward-validation

Standard random k-fold cross-validation fails on financial time series due to lookahead bias, autocorrelation, and regime shifts. Always validate VNQuantBot strategies sequentially across time.

## Window Designs

### 1. Rolling Window (Fixed Train Size)
Preferred for active swing strategies where recent market regimes matter most.
```
Fold 1: [===TRAIN 180d===][=TEST 60d=]
Fold 2:       [===TRAIN 180d===][=TEST 60d=]
Fold 3:             [===TRAIN 180d===][=TEST 60d=]
```

### 2. Expanding Window (Growing Train)
Preferred when total history is short (e.g., < 2 years / 500 bars).
```
Fold 1: [==TRAIN 120d==][=TEST 60d=]
Fold 2: [====TRAIN 180d====][=TEST 60d=]
Fold 3: [======TRAIN 240d======][=TEST 60d=]
```

## Purging & Embargo for VN Stocks

- **Purge** at least `max(settlement_days, indicator_warmup)` bars between train end and test start (minimum `2–5` sessions for `T+2` settlement so open positions do not leak across boundaries).
- **Embargo** an additional `2–5` trading sessions after each test window before training the next fold.

## Overfitting Checks

Evaluate every optimized parameter set (e.g. `EMA fast/slow`, `RSI period/thresholds`) against these criteria:

1. **Out-of-Sample Degradation Ratio**:
   - `OOS Sharpe / IS Sharpe >= 0.50` is healthy.
   - `< 0.25` indicates severe curve-fitting.
2. **Walk-Forward Efficiency (WFE)**:
   - `OOS Annualized Return / IS Annualized Return >= 0.40`.
3. **Parameter Stability**:
   - Nearby parameters (e.g. `EMA 10/25`, `12/26`, `14/28`) should produce similar positive expectancy rather than a single isolated spike.
4. **Minimum Trade Count**:
   - Require enough closed trades across combined OOS folds (avoid drawing conclusions from `< 10` trades).
5. **Buy & Hold Comparison**:
   - Always report Alpha vs Buy & Hold **after** fees (`0.15%` each way) and sell tax (`0.1%`).
