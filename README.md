# VNQuantBot — Backtest & Bot Giao Dịch Chứng Khoán Việt Nam

Nền tảng **backtest chiến lược** và **bot giao dịch tự động (Paper Trading)** thiết kế riêng cho thị trường chứng khoán Việt Nam (HOSE / HNX).

## Tính năng chính

- **Chuẩn luật thị trường Việt Nam**
  - Lô giao dịch: **100 cổ phiếu** (tự động làm tròn lô).
  - Chu kỳ thanh toán: **T+2** (tùy chỉnh T+0 / T+2 / T+3, khóa bán khi hàng chưa về).
  - Biên độ trần/sàn: **±7% (HOSE)**, **±10% (HNX)**, chặn khớp lệnh ảo khi đóng cửa trần/sàn.
  - Chi phí thực tế: Phí môi giới mua/bán (mặc định `0.15%`) và thuế bán `0.1%`.
- **4 chiến lược định lượng tích hợp sẵn**
  1. **EMA Crossover** — Cắt đường trung bình động hàm mũ.
  2. **RSI Mean Reversion** — Quá mua / Quá bán.
  3. **MACD Signal Crossover** — Động lượng xu hướng.
  4. **Bollinger Bands Mean Reversion** — Phục hồi quanh dải biên.
- **Biểu đồ & Phân tích chuyên sâu (Zero-CDN)**
  - Biểu đồ nến Nhật + Volume + Chỉ báo phủ trực tiếp + Đánh dấu điểm MUA/BÁN.
  - Subchart RSI / MACD tự động theo chiến lược.
  - Đường cong vốn (Equity Curve) so sánh với **Buy & Hold** và biểu đồ **Drawdown %**.
  - Chỉ số đầy đủ: Total Return, Alpha, CAGR, Sharpe Ratio, Max Drawdown, Win Rate, Profit Factor, Nhật ký giao dịch.
- **Bot Giao dịch giả lập (Paper Trading Bot)**
  - Lưu trữ trạng thái bền vững bằng **SQLite** (`paper_bot.db`).
  - Hỗ trợ đặt lệnh thủ công, quét tín hiệu tự động, cắt lỗ / chốt lời và theo dõi khóa **T+2**.
  - Kiến trúc Adapter (`BaseBroker` trong `backend/broker.py`) sẵn sàng mở rộng kết nối API công ty chứng khoán thực tế (DNSE Entrade X, SSI FastConnect, VPS...).

## Cấu trúc dự án

```
├── backend/
│   ├── market_data.py    # Dữ liệu VN (DNSE live API + fallback mô phỏng chuẩn VN)
│   ├── indicators.py     # SMA, EMA, RSI, MACD, Bollinger Bands (thuần Python)
│   ├── strategies.py     # Thư viện 4 chiến lược giao dịch
│   ├── backtest.py       # Engine backtest chuẩn luật VN
│   ├── broker.py         # BaseBroker interface & PaperBroker (SQLite)
│   └── main.py           # FastAPI server + REST API + Static UI
├── static/
│   ├── index.html        # Giao diện Dark Trading Terminal (Tiếng Việt)
│   ├── styles.css        # CSS responsive
│   ├── charts.js         # Biểu đồ HTML5 Canvas High-DPI
│   └── app.js            # Logic kết nối API & điều khiển
├── test_engine.py        # Bộ unit test tự động
└── requirements.txt
```

## Cách chạy

```bash
pip install -r requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Sau đó mở trình duyệt tại `http://localhost:8000`.

Chạy kiểm thử:

```bash
python3 -m unittest test_engine.py -v
```

## Deploy lên Vercel

Dự án đã được cấu hình sẵn cho **Vercel Serverless Python (FastAPI)** tại region Singapore (`sin1`):
- `main.py` + `vercel.json` + `.python-version` (`3.12`)
- SQLite tự động chuyển sang `/tmp/paper_bot.db` trên môi trường read-only của Vercel Serverless.
- Chế độ **Chơi thử (Replay)** sử dụng `game_token` nén & ký HMAC-SHA256 nên giữ nguyên trạng thái ngay cả khi Vercel cold-start hoặc chuyển đổi giữa nhiều serverless instance.

### Cách 1: Import trực tiếp từ GitHub (Khuyên dùng)
1. Truy cập: [Import `zangkaka/Test` trên Vercel](https://vercel.com/new/import?s=https%3A%2F%2Fgithub.com%2Fzangkaka%2FTest)
2. Chọn tài khoản GitHub & repository **`zangkaka/Test`** (`Framework Preset: FastAPI` được nhận diện tự động).
3. Nhấn **Deploy** — mỗi lần `git push origin main` sau này Vercel sẽ tự động build & cập nhật bản mới.

### Cách 2: Dùng Vercel CLI
```bash
npx vercel --prod
```

