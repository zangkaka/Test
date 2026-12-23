---
name: vn-stock-analysis
description: "Structured Vietnam stock analysis framework with 0-100 Trade Score combining Technical, Fundamental, Market Context (VN-Index), and Risk dimensions. Inspired by andyluu98/vn-stock-ai-trading."
---

# Vietnam Stock Analysis & Trade Score (0–100)

Source inspiration: https://github.com/andyluu98/vn-stock-ai-trading

Use this framework when evaluating a HOSE/HNX/UPCOM stock or designing multi-factor ranking/filtering rules for VNQuantBot.

## 4-Dimension Scoring Model

| Dimension | Weight | Key Inputs |
|---|---:|---|
| **Kỹ thuật (Technical)** | 35% | Trend (EMA 12/26/50), momentum (RSI/MACD), volume confirmation, support/resistance |
| **Cơ bản (Fundamental)** | 35% | P/E, P/B vs sector median, ROE, EPS growth, debt/equity |
| **Bối cảnh thị trường (Market)** | 20% | VN-Index trend, VN30 breadth, sector money flow |
| **Rủi ro (Risk)** | 10% | Volatility/ATR, liquidity (avg daily value), ceiling/floor frequency |

## Rating Thresholds
- **80–100**: Mua mạnh (Strong Buy)
- **65–79**: Mua (Buy)
- **50–64**: Nắm giữ / Quan sát (Hold / Watch)
- **35–49**: Thận trọng (Caution)
- **0–34**: Tránh (Avoid)

## Recommended Technical Output Structure
When analyzing a ticker (e.g. `FPT`, `VCB`, `HPG`):
1. Current price (VND), exchange (`HOSE` ±7% / `HNX` ±10%), and trend (`Tăng / Giảm / Đi ngang`).
2. Nearest support & resistance zones.
3. Volume confirmation and active indicator signals (`EMA`, `RSI`, `MACD`, `Bollinger`).
4. Entry zone, stop-loss level, take-profit target, and lot-100 position size recommendation.
