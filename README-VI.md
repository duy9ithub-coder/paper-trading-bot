# Flink Topic 4 — BẢN GỘP (Merged): lõi chiến lược của B × metrics/hàng rào/giao diện của A

Project này gộp **điểm tốt nhất của hai bản làm về cùng một đề Topic 4**
(bài Medium của Anil Gaddam — Alpaca paper trading bot):

- **Bản B** — `flink-topic4` (bản của nhóm mình): lõi chiến lược đã hiệu
  chỉnh và đã kiểm chứng bằng backtest mẫu lớn.
- **Bản A** — `AlgoTrading-ref` (repo GitHub `KhanhAnnnn/AlgoTrading`):
  bộ metrics định lượng, hàng rào rủi ro ở lớp bot V2 (`libs/bot/`), và
  dashboard "quant terminal" (`trading-dashboard/`).

Phạm vi bản gộp: **backtest + dashboard tĩnh trên kết quả thật**. Không có
Kafka/Flink cluster live, không có tầng đặt lệnh Alpaca (xem mục "Đã rút
gọn so với bản A" ở cuối).

> **★ Chiến lược chính của project là DON-REENTRY-NOWIN** (`don_reentry.py`)
> — chiến lược thắng vòng lặp nghiên cứu tự động 11 lượt (26/11/2026), đạt
> **5/5 điều kiện "vừa ý"**: danh mục cổ phiếu **+46,81%** (MA plain
> +17,36%), Sharpe **0,98** (Supertrend solo 0,88), thắng MA ở **5/5 mã**
> và **cả hai nửa cửa sổ**. Xem mục "★ Chiến lược chính —
> DON-REENTRY-NOWIN" ở dưới (đặt trước mọi mục chiến lược khác). Các
> chiến lược còn lại trong tài liệu này (3 chiến lược gốc, ensemble v1/v2,
> solo lab, CEH) là các mốc đối chiếu và quá trình dẫn tới nó.

## Thành phần lấy từ bên nào

| Thành phần | Nguồn | Cách dùng |
|---|---|---|
| 3 chiến lược: SMA Crossover 20/50 (sự kiện cắt), RSI(14) **Wilder** cắt ngược qua ngưỡng (lên qua 30 = BUY, xuống qua 70 = SELL), Bollinger Bands(20, 2σ) đầy đủ | **B** | Giữ nguyên thuật toán đã kiểm chứng; job Flink (`java/src/StrategyJob.java` + `flink_job.py`) và dữ liệu sao chép từ B, ghi nguồn trong từng file |
| Dữ liệu: BTCUSDT 1m (67.680 nến, 08/10–23/11/2026) + 5 blue-chip nến ngày (AAPL/MSFT/NVDA/AMZN/GOOGL, 1.255 nến/mã, 24/11/2021–24/11/2026, yfinance đã điều chỉnh) | **B** | Sao chép nguyên vẹn vào `data/` |
| Broker giấy + `simulate` (sizing rủi ro 2% theo stop cứng 5%, khớp open nến sau, phí 0,1%/chiều, long-only) | **B** | Dùng nguyên văn cho biến thể `plain`; có kiểm chứng tự động `simulate2(không hàng rào) == simulate(B)` mỗi lần chạy |
| Chế độ **article-faithful** (`backtest_article.py`: cửa sổ DataManager 100 ngày lịch, RSI Cutler theo trạng thái, sizing gốc trần 1.000 USD, không stop) | **B** (v3) | Giữ nguyên, chạy như một biến thể so sánh `article` ở mode stocks |
| Bộ metrics: Sharpe, Sortino, profit factor, exposure %, turnover %, alpha vs mua & giữ, CAGR, tổng phí | **A** (`backtest/metrics.py`) | **Viết lại** (`metrics.py`, thuần thư viện chuẩn) theo cùng định nghĩa, và sửa annualization theo khung (xem dưới) |
| Hàng rào rủi ro: daily loss limit **5%**/ngày + khóa giao dịch khi drawdown chạm **10%** (lockout) | **A** V2 (`libs/bot/risk/config.py`: `daily_loss_limit_pct=0.05`, `max_drawdown_pct=0.10`) | Cài mới trong `simulate2` của `backtest_merged.py` (biến thể `guarded`), đánh giá tại close mỗi nến, fail-closed như A |
| Dashboard: TopBar, TradingChart, StrategyAnalyticsPanel, BacktestPanel, SignalHistoryPanel, PortfolioPanel; layout panel-grid, dark theme `#070a10`/`#0b0e14`, emerald/rose | **A** (`trading-dashboard/frontend`) | **Viết lại từ đầu** theo cùng cấu trúc panel và ngôn ngữ thiết kế — không sao chép mã nguồn của A (xem ghi công cuối file) |

### Điểm sửa so với metrics gốc của A

`backtest/metrics.py` của A ghim `annualization_factor = 252 * 390` (số
nến 1m trong năm giao dịch Mỹ) cho **mọi** khung. Bản gộp truyền
`bars_per_year` theo dữ liệu: nến ngày = **252**, BTC 1m 24/7 =
**365×1440 = 525.600**. Hệ quả cần biết khi đọc số: Sharpe/Sortino của
BTC 1m có độ lớn rất cao (−14…−70) vì annualization trên nến phút khuếch
đại — đó là tính chất của công thức, chỉ nên so tương đối giữa các chế độ
trong cùng một khung. CAGR của cửa sổ BTC 47 ngày cũng không có ý nghĩa
kinh tế (vẫn tính theo đúng ngưỡng ≥ ~1 tháng của A) — dashboard hiển thị
nhưng đừng đọc như lãi năm.

## Ba biến thể chạy đối chiếu (mỗi chế độ MA/RSI/BB/COMBINED)

- **`plain`** — lõi B nguyên bản: sizing rủi ro 2%/stop 5%, không giới
  hạn ngày, không khóa drawdown. Kết quả trùng khớp tuyệt đối với số đã
  công bố của B (kiểm chứng tự động trong code).
- **`guarded`** — `plain` + hàng rào của A: lỗ trong ngày (theo UTC) chạm
  −5% so với equity đầu ngày → đóng vị thế tại close, chặn mở lệnh mới
  đến hết ngày; drawdown từ đỉnh chạm −10% → đóng vị thế tại close và
  **khóa mở lệnh mới đến hết cửa sổ backtest**.
- **`article`** — logic gốc của bài Gaddam (chỉ mode stocks, chỉ
  MA/RSI/COMBINED vì bài không có Bollinger hoàn chỉnh).

## Kết quả backtest thật (chạy trên máy này, vốn 100.000 USD)

### BTC 1m — cửa sổ giảm sâu 47 ngày (mua & giữ −26,43%)

| Chế độ | Biến thể | Lãi/lỗ | Max DD | Sharpe | Sortino | PF | Lệnh | Win | Exposure |
|---|---|---|---|---|---|---|---|---|---|
| MA | plain | −54,15% | −54,15% | −48,14 | −44,94 | 0,15 | 827 | 10,6% | 47,9% |
| MA | guarded | **−10,05%** | −10,05% | −22,48 | −6,85 | 0,11 | 119 | 6,7% | 7,2% |
| RSI | plain | −23,55% | −25,13% | −14,32 | −13,38 | 0,28 | 289 | 33,9% | 53,4% |
| RSI | guarded | **−10,02%** | −10,06% | −11,77 | −7,25 | 0,17 | 137 | 27,7% | 23,0% |
| BB | plain | −46,91% | −47,61% | −34,64 | −31,67 | 0,14 | 752 | 19,0% | 50,6% |
| BB | guarded | **−10,01%** | −10,04% | −17,98 | −6,69 | 0,10 | 130 | 9,2% | 8,9% |
| Kết hợp | plain | −74,36% | −74,60% | −70,22 | −65,44 | 0,07 | 1.591 | 12,0% | 51,1% |
| Kết hợp | guarded | **−10,05%** | −10,05% | −27,45 | −6,03 | 0,01 | 126 | 2,4% | 3,6% |

Đọc kết quả: trên BTC 1m, lockout 10% hoạt động đúng vai trò "cầu dao" —
mọi chế độ đều dừng lỗ quanh −10% thay vì trôi tới −54…−75% (lockout kích
hoạt ở cả 4 chế độ; daily loss limit 5% **không chạm lần nào** vì lỗ equity
trong một ngày UTC không tới 5% với cỡ vị thế ~40%).

### Danh mục cổ phiếu chia đều 5 mã — 5 năm nến ngày (mua & giữ +137,67%)

| Chế độ | Biến thể | Lãi/lỗ | Max DD | Sharpe | Sortino | PF | Lệnh | Win | Exposure |
|---|---|---|---|---|---|---|---|---|---|
| MA | plain | **+17,36%** | −8,55% | 0,59 | 0,70 | 1,87 | 70 | 30,0% | 40,4% |
| MA | guarded | +2,27% | −7,57% | 0,14 | 0,14 | 1,20 | 33 | 15,2% | 13,4% |
| MA | article | +0,98% | −0,61% | 0,59 | 0,75 | 1,94 | 70 | 41,4% | 56,9% |
| RSI | plain | −4,14% | −10,89% | −0,23 | −0,20 | 0,77 | 51 | 19,6% | 15,8% |
| RSI | guarded | −6,72% | −9,66% | −0,60 | −0,36 | 0,23 | 22 | 9,1% | 7,5% |
| RSI | article | +0,65% | −0,52% | 0,43 | 0,46 | 2,13 | 73 | 69,9% | 40,1% |
| BB | plain | +2,56% | −10,22% | 0,13 | 0,14 | 1,07 | 136 | 36,8% | 28,8% |
| BB | guarded | −8,29% | −9,12% | −0,69 | −0,31 | 0,26 | 31 | 12,9% | 4,7% |
| Kết hợp | plain | −2,83% | −18,25% | −0,08 | −0,09 | 0,94 | 212 | 38,2% | 32,1% |
| Kết hợp | guarded | −7,66% | −10,02% | −0,61 | −0,25 | 0,28 | 30 | 16,7% | 4,1% |
| Kết hợp | article | +0,48% | −0,49% | 0,33 | 0,36 | 1,48 | 163 | 62,0% | 44,4% |

(BB không có biến thể article — bài gốc chỉ cho khung rỗng.)

Đọc kết quả: trên nến ngày 5 năm, lockout **vĩnh viễn** lại là con dao
hai lưỡi — drawdown của plain ở từng mã đều vượt 10% vào vùng đáy 2022
nên guarded khóa giao dịch ở hầu hết các mã (lockout kích hoạt 20/20 lần
chạy từng mã × chế độ), đóng băng lỗ ~−10% rồi **bỏ lỡ toàn bộ nhịp hồi
2023–2026**. Đây là khác biệt ngữ cảnh chứ không phải lỗi cài đặt: ở bản
live của A, lockout có **operator reset** (`libs/bot/risk/drawdown.py`
có hàm reset do người vận hành gọi), còn backtest tĩnh không có người
reset. Kết luận thực dụng: hàng rào của A phát huy tác dụng ở khung 1m
biến động mạnh; đem sang backtest dài hạn phải kèm cơ chế reset (theo
thời gian hoặc thủ công) mới công bằng.

### Từng mã (lãi/lỗ % — plain / guarded / article)

| Mã | Mua & giữ | MA | RSI | BB | Kết hợp |
|---|---|---|---|---|---|
| AAPL | +124,01 | +6,16 / −7,42 / +0,28 | −2,36 / −6,55 / +0,44 | +6,55 / −8,51 / — | +0,32 / −7,63 / +0,39 |
| MSFT | +53,00 | −7,46 / −11,38 / +0,03 | +1,57 / −8,99 / +0,30 | −5,14 / −9,10 / — | −2,15 / −9,78 / +0,24 |
| NVDA | +377,64 | +54,54 / +34,32 / +1,66 | −17,10 / −5,59 / +0,79 | +0,25 / −10,11 / — | −2,27 / −7,77 / +0,19 |
| AMZN | +40,93 | +5,14 / +5,14 / −0,04 | +0,21 / −6,73 / +0,17 | +8,37 / −7,47 / — | −10,80 / −7,51 / +0,21 |
| GOOGL | +92,79 | +28,40 / −9,32 / +0,73 | −2,99 / −5,72 / +0,37 | +2,75 / −6,27 / — | +0,75 / −5,63 / +0,43 |

AMZN MA guarded bằng hệt plain (+5,14%) vì lockout chỉ kích hoạt sau khi
lệnh cuối đã đóng. Chi tiết đầy đủ (CAGR, turnover, phí, alpha từng ô) ở
`output/merged/results.json` và trong dashboard.

## Dashboard

React 19 + TypeScript + Vite + Tailwind CSS v4, tổ chức panel theo bản A:

- **TopBar** — brand + badge `STATIC BACKTEST DATA` / `PAPER ONLY`, chọn
  tài sản (BTC, 5 mã, PORTFOLIO) và chế độ (MA/RSI/BB/COMBINED/**DON**),
  thông tin số nến + mua & giữ tham chiếu.
- **TradingChart** — nến + SMA20 (cyan) / SMA50 (orange) + marker BUY/SELL
  đúng nến tín hiệu + volume, vẽ bằng **lightweight-charts của
  TradingView (open-source)** — chính thư viện bản A dùng: có crosshair,
  kéo/zoom/pan, trục giá/thời gian đầy đủ (xem mục nâng cấp bên dưới).
  BTC có bộ chọn khung hiển thị **1h/4h/1d gộp từ 1m** (tín hiệu vẫn là
  tín hiệu gốc, marker đặt vào nến của khung đang chọn chứa nó); cổ
  phiếu vẽ nến ngày gốc.
- **SignalHistoryPanel** — bảng tín hiệu Flink mới nhất trước, có **lý do**
  sinh từ chi tiết chỉ báo (vd "SMA20 61.396,19 cat xuong SMA50
  61.396,74", "RSI Wilder 70,7 → 66,6: cat xuong qua 70"), lọc theo
  chiến lược.
- **PortfolioPanel** — thẻ equity cuối/lãi-lỗ/max DD/Sharpe + equity
  curve và drawdown curve (SVG tự vẽ), chuyển biến thể plain/guarded/
  article.
- **BacktestPanel** — đối chiếu 3 biến thể của chế độ đang chọn, trạng
  thái kích hoạt của hàng rào (thời điểm lockout, số lần chạm DLL) và
  chênh lệch guarded − plain kèm diễn giải theo khung dữ liệu.
- **StrategyAnalyticsPanel** — bảng metrics đầy đủ: lãi/lỗ, alpha, CAGR,
  Sharpe, Sortino, profit factor, max DD, số lệnh, win rate, exposure,
  turnover, tổng phí — cho mọi chế độ × biến thể của tài sản đang chọn.
- **LiveBacktestPanel** — backtest ngay trên web bằng giá thật kéo từ
  Alpaca qua backend local (xem mục "Backend Alpaca" bên dưới).

Dữ liệu dashboard là file JSON tĩnh trong `dashboard/public/data/` do
`backtest_merged.py` xuất ra từ kết quả backtest thật, cộng chế độ DON
do `export_don_dashboard.py` bổ sung (không có số nào gõ tay).

Ảnh chụp bản build đã kiểm chứng (headless Chrome):

- `docs-screenshots/01-btc-ma.png` — BTC, chế độ MA (bản chart cũ).
- `docs-screenshots/02-aapl-combined.png` — AAPL, chế độ kết hợp + article.
- `docs-screenshots/03-portfolio-article.png` — PORTFOLIO, biến thể article.
- `docs-screenshots/04-chart-btc-ma-lightweight.png` — chart tương tác
  lightweight-charts: BTC/MA khung 4h + hàng DON trong bảng phân tích.
- `docs-screenshots/05-portfolio-don.png` — PORTFOLIO: DON-REENTRY-NOWIN
  **+46,81%** / Sharpe 0,98 trong bảng phân tích.
- `docs-screenshots/06-aapl-don-chart.png` — AAPL chế độ DON: marker +
  lịch sử tín hiệu DON + equity/drawdown.
- `docs-screenshots/07-live-backtest-guidance.png` — panel Live Backtest
  khi backend chưa chạy (hiện hướng dẫn).
- `docs-screenshots/08-live-backtest-nokey.png` — backend đang chạy
  nhưng chưa có key: badge cảnh báo + thông báo lỗi hướng dẫn set env.

## Nâng cấp dashboard (27/11/2026): chart tương tác, DON lên web, backend Alpaca

Ba nâng cấp theo yêu cầu của Xierry, đưa dashboard tiệm cận bản A hơn:

### 1. Chart tương tác (lightweight-charts)

`TradingChart` không còn tự vẽ Canvas 2D tĩnh: component dùng chung
mới `InteractiveChart` dùng **lightweight-charts v5** (TradingView,
open-source — đúng thư viện `trading-dashboard` của A dùng): nến +
SMA20/50 + volume ở ô dưới + marker BUY/SELL có nhãn chiến lược, có
**crosshair, kéo/zoom/pan**, trục giá và thời gian đầy đủ. BTC có bộ
chọn khung hiển thị **1h / 4h / 1d** (gộp từ dữ liệu 1m, theo tinh
thần timeframe aggregator của A; dữ liệu ở `candles_BTC_1h.json`,
`candles_BTC_4h.json`, `candles_BTC_1d.json`); cổ phiếu giữ nến ngày.
Marker được gắn vào nến của khung đang chọn chứa thời điểm tín hiệu.
*Bản sửa 27/11/2026 (theo ảnh chụp thật của Xierry trên Windows): (a) marker được gộp theo (nến × hướng × chiến lược), giữ tín hiệu đầu tiên mỗi nến, và khi tổng marker sau gộp vẫn > 120 thì bỏ nhãn chữ chỉ để mũi tên — hết cảnh hàng nghìn nhãn "MA BUY/SELL" chồng kín chart BTC; (b) chart tự fit lại khi container đổi kích thước nếu đang ở chế độ fit toàn bộ (trước đó `fitContent()` chỉ chạy lúc nạp dữ liệu, nên phóng to cửa sổ sau khi tải sẽ thấy dữ liệu bị neo phải, nửa trái trống — dữ liệu nến tự nó không thiếu: `candles_BTC_4h.json` đủ 282 nến, 08/10–23/11/2026).*
*Bản v9 (27/11/2026, theo quyết định của Xierry): gỡ Supertrend khỏi dashboard — phía nến ngày từ nay web chỉ trình bày DON-REENTRY-NOWIN đấu với các chiến lược của bài gốc (MA, RSI, BB, COMBINED); dữ liệu nghiên cứu solo lab/research vẫn giữ nguyên trong repo làm hồ sơ, chỉ không còn xuất hiện ở tầng web.*

### 2. Chiến lược chính DON-REENTRY-NOWIN lên web

DON nay là **chế độ thứ 5 ngang hàng** MA/RSI/BB/COMBINED ở mọi panel:
số liệu trong StrategyAnalyticsPanel (PORTFOLIO **+46,81%**, DD
−7,87%, Sharpe 0,98, PF 2,18, 105 lệnh — khớp tuyệt đối
`don_reentry.py`), marker trên chart, equity/drawdown trong
PortfolioPanel, tín hiệu (điểm vào phá đỉnh/vào lại + điểm thoát
trailing) kèm lý do trong SignalHistoryPanel. DON chỉ có biến thể
`plain` vì nó dùng luật thoát trailing ATR riêng, không áp hàng rào
guarded/article. Bước xuất dữ liệu là script riêng
**`export_don_dashboard.py`** (chạy sau `backtest_merged.py`, đã nối
vào `run_all.sh`): nó chạy lại `don_reentry.don_reentry_entries` +
`simulate_trailing`, tính metrics đầy đủ bằng `metrics.py` rồi gộp
vào `metrics.json` / `equity_<mã>.json` / `signals_<mã>.json`, đồng
thời xuất 3 file nến BTC đa khung; trong script có assert kiểm chứng
PORTFOLIO == +46,81% / 105 lệnh.

### 3. Backend Alpaca — test backtest ngay trên web

Thư mục `server/` chứa backend **FastAPI** (cùng kiểu backend :8005
của bản A):

- `GET /api/health` → trạng thái + `alpaca_keys_configured`.
- `POST /api/backtest` — body `{symbol, timeframe (1Min/5Min/15Min/
  1Hour/1Day), start, end, strategies[]}`: kéo bars từ **Alpaca
  Market Data API** (cổ phiếu feed IEX đã điều chỉnh `adjustment=all`;
  crypto `BTC/USD` qua API v1beta3; có phân trang), tính tín hiệu
  bằng **chính code của project**: `strategy_signals.py` (module dùng
  chung trích xuất nguyên văn thuật toán từ `flink_job.py` — đã kiểm
  chứng khớp 100% với 7.448 tín hiệu crypto + 719 tín hiệu cổ phiếu
  do job Flink thật phát ra) cho MA/RSI/BB/COMBINED và
  `don_reentry.py` cho DON; chạy broker giấy của project (phí
  0,1%/chiều, sizing 2%/stop 5%, khớp open nến sau; DON theo luật
  trailing riêng) và trả JSON gồm bars, tín hiệu, equity curve,
  metrics (`metrics.py`) và danh sách lệnh. Giới hạn an toàn: tối
  thiểu 60 nến, tối đa 30.000 nến/yêu cầu.
- Frontend có panel **"Live Backtest — Alpaca"**: nhập mã (mặc định
  `BTC/USD`), khung, khoảng ngày, chọn chiến lược (có DON) → chart
  tương tác với marker của chiến lược đang chọn + bảng metrics mọi
  chiến lược + bảng lệnh. Backend chưa chạy/chưa có key thì panel
  hiện hướng dẫn ngắn gọn, không lỗi trắng trang.

**Cách chạy (2 terminal):**

```bash
# Terminal 1 — backend (cổng 8005 như bản A)
cd flink-topic4-merged/server
pip install -r requirements.txt
export ALPACA_API_KEY='...' ALPACA_SECRET_KEY='...'   # key PAPER
uvicorn app:app --port 8005

# Terminal 2 — dashboard tĩnh như cũ, tự gọi http://localhost:8005
python3 -m http.server 8080 --directory dashboard/dist
# -> http://localhost:8080
```

> ⚠️ **Key Alpaca chỉ để ở máy của bạn**: đặt trong biến môi trường
> `ALPACA_API_KEY` / `ALPACA_SECRET_KEY` hoặc file `server/.env`
> (copy từ `server/.env.example`, chỉ chứa tên biến). **Không** ghi
> key vào code, không commit `.env`, không dán key vào chat. Backend
> thiếu key sẽ trả HTTP 400 kèm hướng dẫn set env (không crash); key
> sai thì Alpaca trả 401 và backend chuyển thành thông báo lỗi đọc
> được. Chỉ dùng key **paper** — backend này chỉ đọc dữ liệu giá,
> không đặt lệnh.

Trạng thái kiểm chứng backend trên máy này: `/api/health` OK; thiếu
key → lỗi đúng thiết kế; pipeline backtest (không qua mạng) chạy
trên dữ liệu local cho số **khớp tuyệt đối** bản gộp (AAPL: MA
+6,16%, DON +17,15%/22 lệnh); gọi Alpaca bằng key giả nhận 401 và
backend xử lý gọn. **Chưa test được đường kéo giá thật** vì môi
trường này không có key Alpaca thật — cần key paper của người dùng
mới kiểm chứng được đầu-cuối.

## Cấu trúc thư mục

```
flink-topic4-merged/
├── README-VI.md
├── run_all.sh               ← 1 lệnh: job Flink (nếu có JDK) → article →
│                              merged backtest + metrics → build dashboard
├── backtest.py              ← (B) broker giấy + simulate gốc
├── backtest_stocks.py       ← (B) tiện ích mode stocks/danh mục
├── backtest_article.py      ← (B) backtest article-faithful
├── flink_job.py             ← (B) bản PyFlink (cùng thuật toán)
├── java/src/StrategyJob.java← (B) job Flink DataStream đã chạy thật
├── fetch_stocks.py          ← (B) tải dữ liệu cổ phiếu khi cần
├── metrics.py               ← MỚI: bộ metrics học từ A, viết lại,
│                              annualization theo khung (252 / 365×1440)
├── new_strategy.py          ← MỚI: Trend-Pullback Ensemble (mục riêng
│                              ở dưới) → output/new_strategy/
├── new_strategy2.py         ← MỚI: SMA-Core Ensemble (mục riêng ở
│                              dưới) → output/new_strategy2/
├── backtest_merged.py       ← MỚI: simulate2 (+ hàng rào rủi ro của A),
│                              ma trận plain/guarded/article + metrics,
│                              xuất JSON cho dashboard
├── don_reentry.py           ← ★ CHIẾN LƯỢC CHÍNH: DON-REENTRY-NOWIN
│                              (winner vòng lặp nghiên cứu 11 lượt,
│                              đạt 5/5) → output/don_reentry/
├── strategy_signals.py      ← MỚI: module tín hiệu MA/RSI/BB dùng
│                              chung (trích từ flink_job.py, kiểm
│                              chứng khớp 100% output job Flink)
├── export_don_dashboard.py  ← MỚI: xuất chế độ DON + nến BTC
│                              1h/4h/1d vào dashboard/public/data/
├── server/                  ← MỚI: backend FastAPI :8005 cho panel
│   │                          Live Backtest — Alpaca
│   ├── app.py               ← GET /api/health, POST /api/backtest
│   ├── alpaca_client.py     ← kéo bars Alpaca (stdlib, có phân trang)
│   ├── requirements.txt     ← fastapi, uvicorn, pydantic
│   └── .env.example         ← mẫu tên biến key (KHÔNG chứa key)
├── data/                    ← (B) btc_1m.csv + stocks/*.csv
├── output/
│   ├── signals.jsonl        ← tín hiệu Flink crypto (7.448)
│   ├── stocks/signals.jsonl ← tín hiệu Flink cổ phiếu (719)
│   ├── article/             ← kết quả backtest_article.py
│   ├── merged/results.json  ← ma trận kết quả + metrics đầy đủ
│   ├── new_strategy/        ← Trend-Pullback Ensemble: results.json,
│   │                          summary.csv, signals_*.jsonl, trades_*.csv
│   ├── new_strategy2/       ← SMA-Core Ensemble: results.json,
│   │                          summary.csv, signals_*.jsonl, trades_*.csv
│   └── don_reentry/         ← ★ DON-REENTRY-NOWIN: results.json,
│                              summary.csv, signals_*.jsonl, trades_*.csv
├── docs-screenshots/        ← ảnh kiểm chứng bản build dashboard
└── dashboard/
    ├── public/data/         ← JSON tĩnh: metrics, candles_*, signals_*,
    │                          equity_* (backtest_merged.py +
    │                          export_don_dashboard.py)
    └── src/                 ← App + components (TopBar, TradingChart
                               + InteractiveChart [lightweight-charts],
                               StrategyAnalyticsPanel, BacktestPanel,
                               SignalHistoryPanel, PortfolioPanel,
                               LiveBacktestPanel)
```

## Cách chạy

```bash
bash run_all.sh
# Mo dashboard:
python3 -m http.server 8080 --directory dashboard/dist
# -> http://localhost:8080
```

`run_all.sh` gồm 5 bước: (1) biên dịch + chạy lại job Flink của B để phát
lại `signals.jsonl` — chỉ khi máy có JDK 17 + Flink 1.19.1 tại
`~/workspace/tools/` (như máy này; đã kiểm chứng chạy lại cho đúng 7.448
tín hiệu crypto và 719 tín hiệu cổ phiếu), nếu không có thì dùng sẵn
`signals.jsonl` đã sao chép từ B; (2) `backtest_article.py`; (3)
`backtest_merged.py` (kèm kiểm chứng tự động biến thể plain trùng khớp
`simulate` gốc của B); (4) `don_reentry.py` + `export_don_dashboard.py`
(chế độ DON + nến BTC đa khung cho dashboard, kèm assert +46,81%/105
lệnh); (5) `npm install` (lần đầu) + `npm run build` cho dashboard.

Chiến lược chính cũng chạy độc lập được: `python3 don_reentry.py` →
`output/don_reentry/` (kèm 3 kiểm chứng nền tự động, xem mục
"★ Chiến lược chính — DON-REENTRY-NOWIN").

Backend Alpaca (tùy chọn, cho panel Live Backtest) chạy riêng ngoài
`run_all.sh` — xem mục "3. Backend Alpaca" ở trên.

Yêu cầu: Python 3 (chỉ thư viện chuẩn), Node.js + npm cho dashboard,
JDK 17 + Flink 1.19.1 nếu muốn phát lại tín hiệu.

## Đã rút gọn so với bản A gốc (nói rõ)

Bản A là một **hệ thống live hoàn chỉnh**; bản gộp chỉ lấy lớp phân
tích/quan trị rủi ro + giao diện để phục vụ backtest tĩnh, nên các phần
sau của A **không** có ở đây:

1. **Không có WebSocket live** (`/ws/live`) và không có Kafka/Redpanda
   consumer — phần tĩnh của dashboard đọc JSON thay vì stream thời
   gian thực; badge "LIVE STREAMING" của A được thay bằng "STATIC
   BACKTEST DATA" để không gây hiểu nhầm. (Từ 27/11/2026 bản gộp ĐÃ
   có backend FastAPI ở `server/`, nhưng chỉ phục vụ backtest theo
   yêu cầu qua REST — xem mục "Backend Alpaca" — không stream live
   như A.)
2. **Không có NewsSentimentPanel** (bản gộp không có luồng tin/VADER —
   Topic 4 thuần chiến lược giá như bản B).
3. **Không có PaperTradingPanel live** (không đặt lệnh, không tài
   khoản/orders thật kể cả paper; backend Alpaca chỉ ĐỌC dữ liệu giá
   để backtest) — "Portfolio" ở đây là equity curve của backtest.
4. **Không có PipelineMonitorPanel / ReliabilityLogsPanel /
   StreamingObservabilityPanel** (không có pipeline live để giám sát).
5. **Không có HistoricalReplayBar** (phát lại theo thời gian thực) và
   **không có SignalModal** (chi tiết lệnh nằm ngay trong cột Lý do của
   SignalHistoryPanel).
6. ~~**Chart không dùng TradingView lightweight-charts**~~ — điểm này
   đã được gỡ ở nâng cấp 27/11/2026: chart nay dùng chính
   lightweight-charts như A (crosshair, kéo/zoom/pan, chọn khung
   1h/4h/1d cho BTC). Phần còn khác A: không có tooltip OHLCV khi
   hover và không có timeframe 5m/15m cho dữ liệu tĩnh (panel Live
   Backtest qua Alpaca thì có đủ 1Min–1Day).
7. **Hàng rào rủi ro rút gọn**: A V2 còn có position sizing theo
   khoảng stop ở tầng decision engine, giới hạn số vị thế đồng thời,
   notional cap và operator reset cho lockout. Bản gộp chỉ cài 2 lớp
   guard được yêu cầu (daily loss limit + drawdown lockout) lên trên
   sizing sẵn có của B, và lockout là vĩnh viễn trong cửa sổ backtest
   (không có operator reset) — hệ quả đã phân tích ở bảng kết quả.
8. **Metrics rút gọn**: bỏ qua slippage (backtest của B không mô phỏng
   trượt giá) và avg holding period chỉ là phụ trợ; CAGR giữ ngưỡng
   ≥ ~1 tháng như A.

## ★ Chiến lược chính — DON-REENTRY-NOWIN

**Xuất xứ.** Đây là chiến lược thắng của **vòng lặp nghiên cứu chiến lược
tự động** mà Xierry cho phép chạy treo máy đêm 25–26/11/2026: mỗi lượt
vòng lặp thử một hướng mới trên cùng dữ liệu của bản gộp, chấm theo 5
điều kiện "vừa ý" chốt trước — (1) lãi danh mục > MA plain **và** Sharpe
> Supertrend solo (0,88); (2) max DD danh mục không tệ hơn −10%; (3)
thắng MA ở **cả hai nửa cửa sổ** (cắt 2024-05-01); (4) thắng MA ở ít
nhất 3/5 mã; (5) hợp lệ theo ràng buộc của Xierry (chỉ dùng SMA 20/50
của bài báo; không RSI/Bollinger/MACD). Sau 10 lượt không ứng viên nào
đạt quá 4/5, **lượt 11 (26/11/2026) tìm ra DON-REENTRY-NOWIN — đạt 5/5**
và vòng lặp tự dừng. Nhật ký đầy đủ 11 lượt nằm ở goal
`topic-4-flink-strategies-backtest` (`hidden_files/strategy-research/
JOURNAL.md`); bản nghiên cứu gốc là `research/iter11_donchian_reentry.py`
(giữ nguyên làm bằng chứng), module này (`don_reentry.py`) là bản chính
thức đã dọn dẹp và **tái lập khớp tuyệt đối** mọi số của lượt 11.

**Ý tưởng.** Mọi họ breakout/trend đã thử (Donchian, Keltner,
Supertrend, TSMOM, ensemble) đều gãy ở nửa 2 vì chỉ vào lệnh tại điểm
phá đỉnh đầu tiên: sau nhịp chỉnh giữa sóng tăng 2024–2026 của
NVDA/GOOGL/AAPL, chúng vào lại quá muộn hoặc không vào lại.
DON-REENTRY-NOWIN sửa đúng điểm đó: giữ cửa vào phá đỉnh của Donchian
và cơ chế thoát tốt nhất đã kiểm chứng (trailing 3×ATR), rồi **thêm cửa
vào lại mỗi khi giá hồi về SMA20 rồi bật lên** trong lúc xu hướng dài
vẫn lên.

**Luật đầy đủ** (long-only, tham số mặc định kinh điển, không tinh
chỉnh):

- **Vào (phá đỉnh):** close phá lên trên đỉnh cao nhất của 20 nến
  trước (Donchian high 20) → mua ở open nến kế tiếp.
- **Vào lại:** bất cứ khi nào giá đã chạm SMA20 (low ≤ SMA20) rồi bật
  lên — close > SMA20, close > close nến trước, close > SMA50 (xác
  nhận xu hướng dài vẫn lên) → vào ở open nến kế. Mỗi lần vào lại cần
  một lần chạm SMA20 **mới** (reset sau mỗi điểm vào). **Không giới
  hạn cửa sổ** — bản có cửa sổ "chỉ vào lại trong 60 nến sau phá đỉnh"
  (DON-REENTRY) đã chạy ablation cùng lượt và thua trên mọi chỉ số
  (+40,79% · DD −8,69% · Sharpe 0,90 · PF 2,09 · 102 lệnh · thắng MA
  3/5 mã): ràng buộc cửa sổ là thừa, hậu tố NOWIN = no window.
- **Thoát:** trailing ATR — close < đỉnh close kể từ khi vào −
  3,0×ATR(14) hiện tại → bán ở open nến kế. Không stop cứng (khoảng
  stop 5% chỉ dùng để tính sizing); vị thế cuối dữ liệu thanh lý ở
  close nến cuối. Trên danh mục, 103/105 lệnh thoát theo trailing,
  2 lệnh cuối dữ liệu.
- **Sizing:** cố định rủi ro 2% / khoảng stop 5% như broker giấy của
  bản gộp: qty = min((equity×2%)/(giá×5%), cash/(giá×(1+phí))). Phí
  0,1%/chiều, quyết định ở close nến i → khớp open nến i+1.
- **Thành phần:** chỉ SMA20/SMA50 của bài báo + Donchian + ATR(14)
  Wilder. Không RSI, không Bollinger, không MACD. (Tên gọi "Donchian
  20/10" là từ phòng thí nghiệm solo; cửa ra phá đáy 10 đã được thay
  bằng trailing ATR từ lượt 9 của vòng nghiên cứu — bản chính thức chỉ
  còn dùng đỉnh 20 ở cửa vào.)

**Kết quả** (vốn 100.000 USD; cổ phiếu nến ngày 24/11/2021–24/11/2026,
danh mục chia đều 20k/mã; BTC nến 1h gộp từ 1m, cửa sổ 08/10–23/11/2026):

| Tài sản | Lãi/lỗ | Max DD | Sharpe | Sortino | PF | Lệnh | Win | Exposure | MA plain | Mua & giữ |
|---|---|---|---|---|---|---|---|---|---|---|
| **Danh mục** | **+46,81%** | **−7,87%** | **0,98** | 1,44 | **2,18** | 105 | 47,6% | 61,2% | +17,36% | +137,67% |
| AAPL | +17,15% | −13,30% | 0,44 | 0,50 | 1,51 | 22 | 40,9% | 60,1% | +6,16% | +124,01% |
| MSFT | +46,24% | −7,16% | 0,90 | 1,09 | 4,06 | 17 | 58,8% | 57,9% | −7,46% | +53,00% |
| NVDA | +127,47% | −20,34% | 1,03 | 1,44 | 2,58 | 22 | 50,0% | 65,9% | +54,54% | +377,64% |
| AMZN | +13,72% | −18,26% | 0,30 | 0,38 | 1,36 | 23 | 43,5% | 61,0% | +5,14% | +40,93% |
| GOOGL | +29,47% | −17,45% | 0,56 | 0,66 | 1,95 | 21 | 47,6% | 61,0% | +28,40% | +92,79% |
| BTC (1h) | −8,26% | −10,08% | −5,90 | −5,64 | 0,12 | 18 | 16,7% | 49,7% | −54,15% (khung 1m) | −26,43% |

Thống kê cửa vào trên danh mục: 541 pha phá đỉnh Donchian, 360 điểm
vào lại tính được, **87/105 lệnh khớp thật là lệnh vào lại** — cửa vào
lại chiếm đa số lệnh, đúng vai trò "mảnh ghép còn thiếu" mà vòng
nghiên cứu nhắm tới.

**Chia đôi cửa sổ** (cắt 2024-05-01, vốn khởi điểm lại 100k mỗi nửa,
MA chấm bằng engine lab trên cùng cửa sổ):

| Nửa | DON-REENTRY-NOWIN | MA (lab) | Thắng MA ở số mã |
|---|---|---|---|
| H1 (24/11/2021–30/04/2024) | **+26,72%** · DD −7,87% · Sharpe 1,11 · PF 2,78 · 50 lệnh | +5,49% | 4/5 |
| H2 (01/05/2024–24/11/2026) | **+15,61%** · DD −5,47% · Sharpe 0,93 · PF 1,92 · 58 lệnh | +11,25% | 3/5 |

**So sánh với các mốc chính:**

| Chiến lược | Lãi danh mục | Max DD | Sharpe | PF | Lệnh | Ghi chú |
|---|---|---|---|---|---|---|
| **DON-REENTRY-NOWIN** | **+46,81%** | −7,87% | **0,98** | **2,18** | 105 | Chiến lược chính — đạt 5/5 |
| Supertrend solo (10,3) | +36,20% | −8,75% | 0,88 | 2,05 | 94 | Solo tốt nhất trước vòng lặp |
| MA plain (SMA 20/50 của bài) | +17,36% | −8,55% | 0,59 | 1,87 | 70 | Mốc của bài báo |
| Mua & giữ | +137,67% | — | — | — | — | Vẫn cao hơn mọi chiến lược |

Đây là ứng viên đầu tiên trong toàn bộ quá trình (bản gộp + solo lab +
11 lượt nghiên cứu) vượt Supertrend solo **cả về lãi lẫn Sharpe**, đồng
thời thắng MA ở 5/5 mã toàn cửa sổ và ở cả hai nửa.

**Caveat trung thực (đọc trước khi tin):**

- **BTC vẫn âm:** trên BTC nến 1h, chiến lược lỗ −8,26% (DD −10,08%,
  18 lệnh, win 16,7%) — tệ hơn cả bản có cửa sổ 60 nến (−4,01%). Chiến
  thắng này là chuyện của **danh mục cổ phiếu**; ở cửa sổ giảm của BTC,
  các ensemble biết đứng ngoài (~−0,5%) vẫn xử lý tốt hơn.
- **NVDA gánh phần lớn edge:** NVDA +127,47% là đóng góp lớn nhất;
  dù vậy cả 5/5 mã đều thắng MA riêng lẻ nên kết quả không phải chỉ
  một mã kéo — trừ GOOGL chỉ hơn MA sít sao (+29,47% vs +28,40%).
- **DD từng mã sâu:** NVDA −20,34%, AMZN −18,26%, GOOGL −17,45%,
  AAPL −13,30% — DD danh mục chỉ −7,87% là nhờ các mã không sập cùng
  lúc (đa dạng hoá), không phải từng vị thế được bảo vệ tốt. Trailing
  3×ATR giữ lệnh thắng lâu nhưng cũng giữ lệnh lỗ lâu trong nhịp chỉnh.
- **Rủi ro chọn lọc (data-snooping):** chiến lược là *kết quả thắng*
  của một quá trình tìm kiếm 11 lượt trên **chính cửa sổ dữ liệu này**.
  Năm điều kiện + kiểm chứng chia đôi cửa sổ giảm rủi ro ăn may nhưng
  không xoá được nó; chưa có kiểm chứng ngoài mẫu (out-of-sample) hay
  dữ liệu live.
- **Phạm vi bằng chứng:** backtest 5 mã × 5 năm nến ngày + 47 ngày
  BTC — không phải bằng chứng live, không tính trượt giá/thanh khoản
  ngoài phí 0,1%/chiều.

Chạy: `python3 don_reentry.py` → `output/don_reentry/` (results.json,
summary.csv, signals_<ASSET>.jsonl, trades_<ASSET>.csv). Module tự
kiểm chứng nền mỗi lần chạy: Donchian 20/10 trần khớp solo lab
(+18,80%/105 lệnh), trailing 3× trên tập vào Donchian trần khớp lượt 9
(+29,63%/85 lệnh), và danh sách lệnh của engine trailing trùng khớp
tuyệt đối với replay độc lập ở cả 5 mã.

## Chiến lược mới — Trend-Pullback Ensemble

Một bộ chiến lược **mới hoàn toàn** (`new_strategy.py`), thay cả 3 chiến
lược gốc của Topic 4 bằng **một ensemble bỏ phiếu** — giữ ý tưởng "trộn
nhiều strategy" của bài Gaddam nhưng sửa hai chỗ: *confidence* không
còn là số gắn cứng mà là **strength đo thật tại điểm cắt** (ghi trong
`output/new_strategy/signals_*.jsonl`), và thêm **MACD** — chỉ báo bài
gốc nhắc tới ở mục mở rộng mà chưa từng dùng.

**Thiết kế** (long-only; EMA20, EMA50, SMA200, MACD(12,26,9), RSI(14)
Wilder, ATR(14) Wilder):

- **Regime:** chỉ xét mua khi `close > SMA200`.
- **3 phiếu sự kiện** (đều là điểm cắt, không phải trạng thái):
  *Trend* — EMA20 cắt lên EMA50 (strength = khoảng cách % giữa hai
  đường); *Momentum* — MACD cắt lên signal (strength = độ dốc
  histogram, % theo giá); *Pullback* — RSI cắt lên qua 50 trong khi giá
  vẫn trên SMA200 (strength = số điểm RSI vượt 50).
- **Vào lệnh:** trong cửa sổ 3 nến liên tiếp có **≥ 2 phiếu khác nhau**
  và regime đang up → mua ở open nến kế tiếp.
- **Thoát lệnh** (sự kiện đầu tiên): EMA20 cắt xuống EMA50, MACD cắt
  xuống signal, close cắt xuống SMA200, hoặc **trailing stop 3×ATR(14)**
  từ đỉnh kể từ khi vào lệnh — cộng stop cứng 5% (vừa là lớp bảo vệ vừa
  là khoảng stop để tính sizing, như các bản trước).
- Quy ước backtest giữ nguyên: phí 0,1%/chiều, sizing rủi ro 2%/stop
  5%, khớp open nến sau. **BTC chạy ở khung 1 GIỜ** (gộp từ 1m, SMA200
  giờ; 1.128 nến) — khác khung 1m của mọi số BTC cũ, đọc đối chiếu
  phải nhớ điểm này. Cổ phiếu giữ nến ngày như cũ.

### Kết quả cấu hình chính (MAIN: 2/3 phiếu + regime + trailing)

BTC 1h — cửa sổ giảm sâu 47 ngày (mua & giữ −26,43%; các số plain dưới
đây là khung **1m**, chỉ để tham chiếu độ lớn):

| Chế độ | Lãi/lỗ | Max DD | Sharpe | PF | Lệnh | Win | Exposure |
|---|---|---|---|---|---|---|---|
| **Ensemble MAIN (1h)** | **−0,52%** | **−0,52%** | −2,45 | 0,00 | 2 | 0,0% | 1,5% |
| MA plain (1m) | −54,15% | −54,15% | −48,14 | 0,15 | 827 | 10,6% | 47,9% |
| RSI plain (1m) | −23,55% | −25,13% | −14,32 | 0,28 | 289 | 33,9% | 53,4% |
| BB plain (1m) | −46,91% | −47,61% | −34,64 | 0,14 | 752 | 19,0% | 50,6% |
| Kết hợp plain (1m) | −74,36% | −74,60% | −70,22 | 0,07 | 1.591 | 12,0% | 51,1% |

Đọc đúng: ensemble chỉ vào **2 lệnh** trong 47 ngày (thoát 1 lần do
MACD cắt xuống, 1 lần do gãy regime) — bộ lọc SMA200 giờ từ chối chơi
gần như toàn bộ cửa sổ giảm. Đây là bằng chứng về *kỷ luật đứng ngoài*,
không phải bằng chứng hiệu quả giao dịch: mẫu 2 lệnh không có ý nghĩa
thống kê. Sharpe BTC tính với annualization 8.760 nến/giờ-năm nên độ
lớn không so được với cổ phiếu.

Danh mục cổ phiếu chia đều — 5 năm nến ngày (mua & giữ +137,67%):

| Chế độ | Lãi/lỗ | Max DD | Sharpe | Sortino | PF | Lệnh | Win | Exposure |
|---|---|---|---|---|---|---|---|---|
| **Ensemble MAIN** | **+6,82%** | **−4,99%** | 0,50 | 0,43 | 1,48 | 76 | 31,6% | 14,8% |
| MA plain | +17,36% | −8,55% | 0,59 | 0,70 | 1,87 | 70 | 30,0% | 40,4% |
| RSI plain | −4,14% | −10,89% | −0,23 | −0,20 | 0,77 | 51 | 19,6% | 15,8% |
| BB plain | +2,56% | −10,22% | 0,13 | 0,14 | 1,07 | 136 | 36,8% | 28,8% |
| Kết hợp plain | −2,83% | −18,25% | −0,08 | −0,09 | 0,94 | 212 | 38,2% | 32,1% |

Từng mã (ensemble MAIN so với plain tốt nhất của mã đó): **AAPL
+9,80%** (DD −4,68%, PF 1,99 — lãi cao nhất trong mọi chế độ của AAPL
và DD thấp nhất), **MSFT +6,40%** (PF 2,00 — cũng là chế độ tốt nhất
của MSFT, mọi chế độ plain đều ≤ +1,57%), **NVDA +20,65%** (nhì, sau
MA plain +54,54%), **GOOGL +4,73%** (thắng RSI/BB/Kết hợp, thua MA
+28,40%), **AMZN −7,47%** (điểm hỏng rõ nhất: thua MA +5,14%, RSI
+0,21% và BB +8,37%, chỉ hơn Kết hợp −10,80% — AMZN đi ngang dai dẳng
2022–2023 nên các điểm vào pullback trong uptrend yếu liên tục bị quét
stop). Phân rã thoát lệnh của MAIN trên cổ phiếu: MACD cắt xuống 37/76,
trailing ATR 25/76, stop cứng 11/76, gãy regime 3/76 — thoát chủ yếu
theo tín hiệu, stop chỉ là thiểu số.

### Kiểm tra độ bền — cả 4 cấu hình (danh mục cổ phiếu / BTC 1h)

| Cấu hình | Danh mục: lãi/lỗ · DD · lệnh | BTC 1h: lãi/lỗ · DD · lệnh |
|---|---|---|
| MAIN (2/3 + regime + trailing) | +6,82% · −4,99% · 76 | −0,52% · −0,52% · 2 |
| A — 3/3 phiếu | −1,77% · −2,07% · 7 | −0,27% · −0,27% · 1 |
| B — tắt regime | **+12,18%** · −5,62% · 118 | −4,85% · −5,11% · 24 |
| C — tắt trailing ATR | +5,30% · −5,99% · 76 | −0,52% · −0,52% · 2 |

- **A (3/3 phiếu) chết vì đói tín hiệu:** đòi 3 sự kiện cắt khác nhau
  trong đúng 3 nến là quá khắt (AAPL 0 lệnh, cả danh mục 7 lệnh) —
  khẳng định ngược lại rằng ngưỡng 2/3 là điểm làm việc hợp lý.
- **B (tắt regime) là cấu hình lãi nhất trên cổ phiếu** (+12,18%,
  Sharpe 0,60) nhưng là cấu hình duy nhất "dám chơi" cửa sổ giảm của
  BTC (−4,85%, 24 lệnh — vẫn ít tệ hơn hẳn các chế độ 1m cũ, nhưng
  khác khung nên chỉ tham chiếu). Bộ lọc SMA200 trên nến ngày 5 năm
  chủ yếu là *chi phí cơ hội* (vào lại chậm sau đáy 2022, ~5,4 điểm %
  ở cấp danh mục); trên cửa sổ giảm nó lại là thứ giữ MAIN ở −0,52%.
  Regime là bảo hiểm: mất phí khi thị trường lành, cứu vốn khi thị
  trường xấu.
- **C (tắt trailing) hơi tệ hơn MAIN ở mọi mặt** ở cấp danh mục và rõ
  nhất ở NVDA (+14,33% so với +20,65%, DD −17,73% so với −15,16%) —
  trailing ATR kiếm được phần của nó ở mã biến động mạnh nhất, gần như
  trung tính ở các mã còn lại.

### Kết luận trung thực

Ensemble **hơn 3 chiến lược gốc ở kỷ luật và độ ổn định, chưa hơn ở
lãi tuyệt đối**. Ở cấp danh mục nó thắng RSI/BB/Kết hợp plain về lãi
và thắng **mọi** chế độ plain về drawdown (−4,99% so với −8,55…
−18,25%), PF dương ở 4/5 mã và không có mã nào "thảm họa"; nhưng nó
**thua MA plain về lãi** (+6,82% so với +17,36%) và Sharpe (0,50 so
với 0,59), và thua xa mua & giữ (+137,67%) vì chỉ ở trong thị trường
14,8% thời gian. Cái giá nằm ở hai chỗ: xác nhận 2 phiếu + regime
khiến điểm vào luôn muộn và MACD cắt xuống khiến điểm thoát luôn sớm
— đúng các mã trend mạnh nhất (NVDA, GOOGL) là nơi MA đơn giản ăn
trọn sóng còn ensemble chỉ ăn đoạn giữa; và AMZN cho thấy pullback
trong uptrend yếu là bẫy whipsaw mà bộ phiếu hiện tại chưa lọc được.
Muốn ensemble thắng MA cả về lãi, hướng có cơ sở nhất từ chính số
liệu này là nới điều kiện thoát cho lệnh đang lãi (ví dụ chỉ thoát
theo EMA/regime khi đã qua một ngưỡng lãi, để MACD lo các lệnh hòa
vốn) — đó là việc của vòng nghiên cứu sau, chưa làm ở đây.

## Chiến lược mới v2 — SMA-Core Ensemble (chỉ dùng SMA của bài)

Bản làm lại của ensemble theo **ràng buộc mới của Xierry (26/11/2026)**:
từ bài báo Topic 4 **chỉ được dùng SMA 20/50** — RSI, Bollinger và cả
MACD (bài chỉ nhắc một dòng ở mục mở rộng) đều loại. Hệ quả nói thẳng:
ensemble v1 ở mục trên dùng EMA + MACD + RSI nên **không còn hợp lệ**
theo ràng buộc này; bản v2 (`new_strategy2.py`) xây lại từ đầu trên lõi
SMA được phép, mọi thành phần còn lại đều **ngoài bài báo**:

| Thành phần | Nguồn gốc |
|---|---|
| SMA20/SMA50 crossover — sự kiện lõi + bối cảnh xu hướng (chỉ mua khi SMA20 > SMA50) | **Của bài** (thành phần duy nhất được dùng) |
| Kênh Donchian: breakout đỉnh 20 nến (xác nhận vào) + phá đáy 10 nến (thoát, kiểu Turtle) | Ngoài bài |
| ADX(14) Wilder cắt lên qua 20 và đang tăng (xác nhận vào) | Ngoài bài |
| Trailing stop 3×ATR(14) Wilder + quy tắc nới thoát (lãi > 2×ATR thì tắt trailing) | Ngoài bài |
| SMA20 của khối lượng (chỉ ở biến thể D) | Ngoài bài |

**Thiết kế** (long-only): SMA20 cắt lên SMA50 mở **cửa sổ vào lệnh 3
nến**; cần **≥ 1 xác nhận** xuất hiện trong cửa sổ (Donchian breakout
hoặc ADX cắt lên qua 20) → mua ở open nến kế tiếp, strength của xác
nhận đo thật và ghi trong `output/new_strategy2/signals_*.jsonl`.
**Thoát** theo sự kiện đầu tiên: close phá đáy Donchian 10 nến, SMA20
cắt xuống SMA50, trailing 3×ATR từ đỉnh, stop cứng 5%. Quy ước
backtest, khung BTC 1 giờ và cách chia danh mục giữ nguyên như
ensemble v1 để đối chiếu trực tiếp được.

### Kiểm chứng nền: biến thể chỉ-lõi = MA gốc, khớp tuyệt đối

Biến thể A (chỉ lõi SMA, không xác nhận, không channel exit, không
trailing) chính là MA gốc — và số của nó **khớp tuyệt đối** với MA
plain của bản gộp ở mọi tài sản: BTC khung 1m −54,15% / 827 lệnh,
AAPL +6,16% / 16, MSFT −7,46% / 13, NVDA +54,54% / 14, AMZN +5,14% /
13, GOOGL +28,40% / 14 (kiểm chứng tự động mỗi lần chạy, lưu trong
`results.json` → `meta.verification_core_only_vs_ma_plain`). Mọi khác
biệt của các cấu hình còn lại so với MA gốc vì thế quy được đúng về
lớp xác nhận/thoát đã thêm, không lẫn nhiễu cài đặt.

### Kết quả cấu hình chính (MAIN) — đối chiếu v1 và MA gốc

Danh mục cổ phiếu chia đều — 5 năm nến ngày (mua & giữ +137,67%):

| Chế độ | Lãi/lỗ | Max DD | Sharpe | PF | Lệnh | Win | Exposure |
|---|---|---|---|---|---|---|---|
| **SMA-Core MAIN (v2)** | **+0,87%** | **−3,86%** | 0,09 | 1,13 | 30 | 30,0% | 11,1% |
| Ensemble v1 MAIN | +6,82% | −4,99% | 0,50 | 1,48 | 76 | 31,6% | 14,8% |
| MA plain (gốc) | +17,36% | −8,55% | 0,59 | 1,87 | 70 | 30,0% | 40,4% |

BTC 1 giờ — cửa sổ giảm 47 ngày (mua & giữ −26,43%): SMA-Core MAIN
**−0,24%** (DD −0,51%, 2 lệnh) — cùng tính chất "đứng ngoài" như v1
MAIN (−0,52%, 2 lệnh): cửa sổ giảm gần như không có sự kiện lõi nào
kèm xác nhận. Mẫu 2 lệnh vẫn không có ý nghĩa thống kê.

Từng mã (MAIN v2 / v1 / MA gốc): **AAPL +4,68%** (PF 2,09 — cao nhất
trong ba bản; DD −5,53% nông hơn hẳn MA −12,41%, nhưng lãi dưới MA
+6,16% và v1 +9,80%), **MSFT +5,41%** (thắng MA −7,46% rõ rệt, suýt
soát v1 +6,40%), **NVDA +3,21%** (thua xa MA +54,54% và v1 +20,65%),
**AMZN −5,74%** (giữa hai bản còn lại: hơn v1 −7,47%, thua MA
+5,14%), **GOOGL −3,23%** (điểm hỏng nhất: chỉ 2 lệnh — lớp xác nhận
bỏ gần hết các điểm cắt SMA mà MA gốc ăn được +28,40% và v1 ăn
+4,73%). Phân rã thoát lệnh MAIN (32 lệnh cổ phiếu + BTC): phá đáy
Donchian 17, stop cứng 10, trailing ATR 5, **SMA cắt xuống 0** — kênh
Donchian 10 nến luôn kích hoạt trước điểm cắt xuống của SMA, nên
trong thực tế channel exit là cơ chế thoát tín hiệu duy nhất của bản
này, điểm cắt SMA chỉ còn vai trò mở cửa sổ vào.

### Kiểm tra độ bền — cả 5 cấu hình (danh mục cổ phiếu / BTC 1h)

| Cấu hình | Danh mục: lãi/lỗ · DD · lệnh | BTC 1h: lãi/lỗ · DD · lệnh |
|---|---|---|
| MAIN (≥1 xác nhận + nới thoát) | +0,87% · −3,86% · 30 | −0,24% · −0,51% · 2 |
| A — chỉ lõi SMA (= MA gốc) | +17,36% · −8,55% · 70 | −5,48% · −7,00% · 13 |
| B — bắt buộc cả 2 xác nhận | +1,58% · −1,53% · 7 | 0,00% · 0,00% · 0 |
| C — tắt quy tắc nới thoát | +1,56% · −2,99% · 30 | −0,24% · −0,51% · 2 |
| D — thêm lọc khối lượng | +1,11% · −3,74% · 21 | −0,24% · −0,51% · 2 |

- **B (cả hai xác nhận) lại chết đói** như biến thể 3/3 phiếu của v1:
  7 lệnh cả danh mục, BTC 0 lệnh. DD nông nhất (−1,53%) và PF 2,14
  nhưng trên mẫu quá nhỏ để kết luận — đòi Donchian breakout *và*
  ADX cắt lên trong đúng 3 nến sau điểm cắt SMA là quá khắt.
- **C (tắt nới thoát) tốt hơn MAIN ở cấp danh mục** (+1,56% so với
  +0,87%, DD −2,99% so với −3,86%) và ở 3/5 mã (AAPL +8,56% so với
  +4,68% là chênh lớn nhất) — tức **quy tắc nới thoát rút từ bài học
  v1 không phát huy ở bản này, còn hơi phản tác dụng**: khi trailing
  bị tắt ở lệnh đang lãi, channel exit/SMA cross trả lại một phần
  lãi trước khi đóng. Chỉ MSFT là MAIN thắng rõ nhờ nới thoát
  (+5,41% so với +0,94%). Bài học v1 vì thế không chuyển giao được
  nguyên vẹn sang cơ chế thoát bằng kênh Donchian.
- **D (lọc khối lượng) gần như trung tính ở cấp danh mục** (+1,11%,
  ít hơn 9 lệnh): giúp NVDA (+7,85% so với +3,21%) và AMZN (bớt lỗ),
  nhưng làm AAPL âm (−2,01% so với +4,68%) vì loại đúng các điểm vào
  tốt đầu sóng. Không đủ cơ sở để đưa vào cấu hình chính.

### Kết luận trung thực

Theo ràng buộc chỉ-dùng-SMA, bản v2 **kém ensemble v1 ở lãi và
Sharpe** (+0,87% / 0,09 so với +6,82% / 0,50 ở cấp danh mục) và vẫn
**thua MA gốc về lãi** (+17,36%), dù drawdown nông hơn cả hai
(−3,86% so với −4,99% và −8,55%) và PF dương. Cái giá của ràng buộc
thấy rõ nhất ở GOOGL và NVDA: bộ ba phiếu của v1 (EMA/MACD/RSI) bắt
được các nhịp mà điểm cắt SMA 20/50 — vốn chậm — cộng cửa sổ xác
nhận 3 nến lại bỏ lỡ hoặc vào quá muộn. Đổi lại, v2 là bản **trung
thực nhất với bài báo**: phần của bài chỉ còn đúng một ý tưởng (cắt
SMA 20/50), còn lại là các lớp ngoài bài có đo lường riêng — và phép
kiểm chứng chỉ-lõi khớp tuyệt đối MA gốc cho thấy mọi chênh lệch đều
quy được về từng lớp đã thêm. Nếu phải chọn một bản để trình bày
"chiến lược của mình phát triển từ bài", v2 là bản đúng ràng buộc;
nếu chọn theo hiệu quả thuần, v1 vẫn hơn — nhưng v1 dùng RSI/MACD
nên không còn hợp lệ theo ràng buộc hiện tại.

## Phòng thí nghiệm solo: có chiến lược đơn lẻ nào thắng SMA không?

File: `solo_lab.py` → `output/solo_lab/` (results.json + summary.csv). Năm
chiến lược ĐƠN LẺ (không ensemble, không phải của bài Topic 4, không dùng
RSI/Bollinger/MACD), mỗi cái chạy một mình với tham số mặc định kinh điển —
không tinh chỉnh theo dữ liệu: **Donchian Breakout 20/10 (Turtle)**,
**Supertrend ATR(10)×3**, **Time-Series Momentum ROC(60)**,
**Keltner Breakout (EMA20 ± 2×ATR10)**, **Ichimoku** (chọn Ichimoku thay
phương án Stochastic dự phòng). Hạ tầng giữ nguyên của bản gộp: phí
0,1%/chiều, sizing rủi ro 2%/khoảng stop 5%, khớp open nến sau. Riêng
Donchian và Supertrend có cơ chế thoát riêng nên tắt stop cứng 5% (tín
hiệu ra của chính chúng thay stop; sizing/phí giữ nguyên), ba ứng viên còn
lại giữ stop cứng như MA plain. Kiểm chứng nền: engine của lab cho kết quả
khớp tuyệt đối MA plain của bản gộp ở cả 5 mã.

Mốc phải thắng — MA plain danh mục: **+17,36%**, DD −8,55%, Sharpe 0,59,
PF 1,87, 70 lệnh (mua & giữ +137,67%):

| Ứng viên | Lãi/lỗ | Max DD | Sharpe | PF | Lệnh | Số mã thắng MA |
|---|---|---|---|---|---|---|
| **Supertrend** | **+36,20%** | −8,75% | **0,88** | **2,05** | 94 | 3/5 |
| TSMOM ROC(60) | +22,56% | −10,47% | 0,63 | 1,73 | 161 | 4/5 |
| Donchian 20/10 | +18,80% | −7,55% | 0,60 | 1,51 | 105 | 3/5 |
| Keltner | +18,00% | **−4,31%** | 0,78 | 1,88 | 93 | 3/5 |
| Ichimoku | +3,31% | −6,70% | 0,22 | 1,20 | 68 | 2/5 |
| MA plain (mốc) | +17,36% | −8,55% | 0,59 | 1,87 | 70 | — |

Kiểm chứng chia đôi cửa sổ (cắt tại 2024-05-01, chỉ báo tính trên toàn bộ
lịch sử, vốn khởi điểm lại mỗi nửa; mốc MA trong lab: nửa 1 +5,49%, nửa 2
+11,25%):

- **Supertrend thắng CẢ HAI nửa**: nửa 1 +16,73% vs MA +5,49% (thắng 3/5
  mã), nửa 2 +15,23% vs MA +11,25% (thắng 3/5 mã), Sharpe 0,79/1,05. Đây
  là ứng viên duy nhất đạt chuẩn "có cơ sở". Lưu ý thành thật: phần thắng
  toàn cửa sổ dựa nhiều vào NVDA (+117,30% vs MA +54,54%); Supertrend vẫn
  thua MA ở AMZN và GOOGL toàn cửa sổ, và DD danh mục −8,75% không tốt
  hơn MA (−8,55%).
- TSMOM (+9,60% / +8,00%), Donchian (+13,74% / +4,71%) và Keltner
  (+10,46% / +6,00%) đều chỉ thắng nửa 1 và thua MA ở nửa 2 → ăn theo
  giai đoạn, không gọi là thắng bền. Keltner bù lại có DD nông nhất mọi
  ứng viên (−4,31% toàn cửa sổ, −4,29%/−3,97% hai nửa) và Sharpe nửa 1
  cao (0,82) — thắng về rủi ro chứ không thắng về lãi ở nửa 2.
- BTC khung 1h (cùng khung ensemble v1/v2; MA plain 1m −54,15% là khung
  khác, không so trực tiếp): cả 5 ứng viên đều ÂM (−2,80% đến −7,23%),
  MA trong lab trên nến 1h cũng âm (−5,48%, 13 lệnh). Ichimoku đỡ tệ
  nhất (−2,80%), Donchian −3,72%; ensemble v1/v2 (~−0,5%, 2 lệnh, đứng
  ngoài gần như toàn bộ) vẫn là cách xử lý BTC tốt nhất trong project
  này. Không solo nào "ăn" được gì trên BTC ở cửa sổ giảm này.

**Kết luận:** Có — **Supertrend (ATR(10)×3) solo ăn được SMA 20/50** ở
cấp danh mục trên cả lãi (+36,20% vs +17,36%), Sharpe (0,88 vs 0,59) và
PF (2,05 vs 1,87), và là ứng viên duy nhất thắng ở cả hai nửa cửa sổ với
3/5 mã mỗi nửa. Mức tin cậy: vừa phải — mẫu vẫn chỉ là 5 mã × 5 năm, một
phần đáng kể của cách biệt đến từ NVDA, và không ứng viên nào tiệm cận
mua & giữ (+137,67%). Ba ứng viên còn lại thắng toàn cửa sổ nhưng gãy ở
nửa 2, đúng kiểu "ăn may theo giai đoạn" mà kiểm chứng chia đôi sinh ra
để bắt.

## Chiến lược tự thiết kế — Nén–Bùng–Giữ (CEH)

Đây là chiến lược do Minewa **tự thiết kế** cho project này (file
`my_strategy.py`, kết quả `output/my_strategy/`), không phải bản triển
khai lại của bài báo hay của repo nào.

**Luận điểm:** thị trường luân phiên giữa pha **nén** (biến động thấp,
không hướng — nơi các chỉ báo xu hướng chết vì whipsaw và phí) và pha
**bùng** (biến động vọt lên mang theo hướng). CEH chỉ giao dịch tại
điểm bùng phát *mới*, cỡ vị thế theo ngân sách biến động, và cấm đuổi
theo giữa sóng. CEH dựa trên ý tưởng chung về cụm biến động
(volatility clustering), nhưng toàn bộ luật cụ thể dưới đây là thiết
kế riêng, không sao chép chiến lược có tên nào. Không dùng
RSI/Bollinger/MACD/SMA-crossover làm tín hiệu — chỉ cần ATR và phân vị.

**Luật (long-only):**

- Đo biến động: ATR%(t) = ATR(14)/close. Ngưỡng nén động: phân vị 25
  của ATR% trong 100 nến gần nhất của chính tài sản đó.
- *Pha nén:* ATR% < ngưỡng nén trong ít nhất 5 nến liên tiếp → trạng
  thái "đã nén" (khóa chờ).
- *Kích hoạt bùng:* nến đầu tiên sau khi đã nén thỏa cả ba — (1) biên
  độ high−low > 1,8 × ATR(14); (2) close nằm trong 25% trên cùng của
  biên độ nến; (3) close > open → BUY tại open nến kế tiếp.
- *Sizing theo ngân sách biến động:* rủi ro cố định **1% vốn/lệnh**,
  khoảng stop = 2×ATR tại điểm vào → khối lượng = (1% × equity)/(2×ATR).
  Đây là khác biệt có chủ đích so với sizing 2%/stop 5% cố định của
  mọi bản trước — một phần bản sắc của CEH, và ablation C bên dưới đo
  riêng tác dụng của nó.
- *Thoát (sự kiện đầu tiên):* (a) trailing stop: close < đỉnh close kể
  từ khi vào − 2,5×ATR(14) hiện tại; (b) cạn bùng: ATR% rơi lại dưới
  ngưỡng nén 5 nến liên tiếp; (c) stop cứng ban đầu 2×ATR dưới giá vào
  (trong nến, lớp bảo vệ trước khi trailing vượt lên).
- *Khóa vào lại:* sau khi thoát, bắt buộc phải qua một pha nén **mới**
  (đủ 5 nến, đếm lại từ nến sau nến khớp thoát) mới được vào lại —
  không có ngoại lệ.

Quy ước khớp lệnh/phí như các bản trước (quyết định ở close → khớp
open nến kế; phí 0,1%/chiều; trailing và cạn bùng quyết ở close →
thoát open nến kế; stop cứng chạm trong nến). BTC nến 1h gộp từ 1m;
cổ phiếu nến ngày; danh mục chia đều 20k/mã.

### Kết quả cấu hình chính (MAIN) — đặt cạnh MA plain và Supertrend solo

| Tài sản | CEH lãi/lỗ | CEH DD | CEH Sharpe | CEH PF | CEH lệnh | CEH expo | MA plain lãi/lỗ | Supertrend lãi/lỗ |
|---|---|---|---|---|---|---|---|---|
| BTC (1h) | −2,45% | −4,07% | −2,11 | 0,29 | 7 | 12,7% | −54,15% (khung 1m — khác khung) | −5,13% |
| AAPL | +0,06% | −2,47% | 0,02 | 1,02 | 7 | 8,1% | +6,16% | +18,91% |
| MSFT | +4,42% | −2,77% | 0,56 | 2,48 | 8 | 7,6% | −7,46% | +17,90% |
| NVDA | +2,96% | −4,82% | 0,31 | 2,00 | 8 | 11,0% | +54,54% | +117,30% |
| AMZN | −2,44% | −3,03% | −0,48 | 0,00 | 3 | 2,9% | +5,14% | +3,59% |
| GOOGL | −3,17% | −3,17% | −0,65 | 0,18 | 5 | 3,4% | +28,40% | +23,32% |
| **Danh mục** | **+0,37%** | **−1,62%** | **0,10** | **1,12** | **31** | **6,6%** | **+17,36%** (DD −8,55%, Sharpe 0,59) | **+36,20%** (DD −8,75%, Sharpe 0,88) |

Đọc thẳng: CEH **không thắng** MA hay Supertrend về lãi và Sharpe ở
cấp danh mục. Nó chỉ thắng ở hai mặt: drawdown nông nhất trong toàn bộ
project (−1,62%) và mức dùng vốn thấp nhất (exposure 6,6% so với
54,5% của Supertrend). Nguyên nhân nằm ở cổng vào quá chặt: mỗi mã
chỉ có ~13–15 pha nén đủ chuẩn trong 5 năm, cộng thêm khóa vào lại,
nên toàn danh mục chỉ có 31 lệnh/5 năm — mẫu quá mỏng (AMZN 3 lệnh,
thua cả 3; GOOGL 5 lệnh) để kết luận gì theo từng mã. Điểm sáng lẻ:
MSFT +4,42% với PF 2,48 (thắng MA −7,46% trên chính mã này, vẫn thua
Supertrend), NVDA PF 2,00. Trên BTC 1h, −2,45% là đỡ tệ nhất trong các
chiến lược *có giao dịch thật* ở cửa sổ giảm đó (5 solo −2,80% đến
−7,23%, MA lab cùng khung −5,48%) — nhưng chỉ 7 lệnh và sizing khác
hẳn, còn ensemble v1/v2 đứng ngoài (~−0,5%) vẫn xử lý BTC tốt hơn.

### Kiểm chứng chia đôi cửa sổ (cắt 2024-05-01, phương pháp như solo lab)

| Nửa | CEH MAIN danh mục | DD | Sharpe | Lệnh | MA lab (solo lab) | Supertrend (solo lab) | Mua & giữ |
|---|---|---|---|---|---|---|---|
| H1 (2021-11 → 2024-05) | +0,78% | −0,59% | 0,47 | 11 | +5,49% | +16,73% | +39,61% |
| H2 (2024-05 → 2026-11) | −0,42% | −1,63% | −0,19 | 20 | +11,25% | +15,23% | +68,08% |

Không nửa nào cứu được CEH: nửa 1 hòa vốn nhẹ, nửa 2 âm nhẹ, cả hai
đều thua xa MA và Supertrend trên cùng nửa. Tính chất "đứng ngoài là
chính" nhất quán ở cả hai giai đoạn — đây là đặc tính thiết kế, không
phải ăn may hay xui theo giai đoạn.

### Ablation — luật nào kiếm tiền, luật nào thừa (danh mục, toàn cửa sổ)

| Cấu hình | Lãi/lỗ | DD | Sharpe | PF | Lệnh | Expo |
|---|---|---|---|---|---|---|
| MAIN (đầy đủ) | +0,37% | −1,62% | 0,10 | 1,12 | 31 | 6,6% |
| A — bỏ khóa vào lại | +0,74% | −1,94% | 0,17 | 1,21 | 39 | 9,4% |
| B — bỏ yêu cầu pha nén | −0,12% | −2,03% | −0,02 | 0,97 | 45 | 10,6% |
| C — sizing cố định 2%/stop 5% | −1,44% | −4,79% | −0,14 | 0,80 | 31 | 5,5% |

- **Sizing theo ngân sách biến động là luật có tác dụng rõ nhất.**
  Cấu hình C dùng *y hệt* tín hiệu vào/thoát của MAIN (cùng 31 lệnh),
  chỉ đổi sizing → từ +0,37%/DD −1,62% thành −1,44%/DD −4,79%. Cùng
  một bộ tín hiệu, sizing theo ATR vừa cho kết quả dương vừa cắt
  drawdown còn một phần ba.
- **Yêu cầu pha nén có tác dụng thật nhưng nhỏ.** Bỏ nó (B) sinh thêm
  14 lệnh nhưng kết quả kém hơn MAIN ở mọi mặt (lãi, DD, PF) — bộ lọc
  nén loại được một phần các điểm bùng giả. Tuy vậy mức cải thiện
  (+0,49 điểm % lãi) là nhỏ so với chi phí cơ hội của toàn bộ cổng vào.
- **Khóa vào lại là luật thừa, hơi phản tác dụng.** Bỏ khóa (A) cho
  kết quả danh mục *tốt hơn* MAIN (+0,74% vs +0,37%, PF 1,21 vs 1,12)
  và trên BTC tốt hơn hẳn (−0,24% vs −2,45%, 12 lệnh vs 7). Trên dữ
  liệu này, việc cấm đuổi theo giữa sóng không kiếm được tiền — nó chỉ
  làm chiến lược giao dịch ít đi. Ghi nhận thẳng: đây là phần thiết kế
  không qua được kiểm chứng.
- Riêng NVDA: MAIN, A và B cho kết quả *trùng khớp tuyệt đối* (+2,96%,
  8 lệnh) — trên mã này cả khóa lẫn cổng nén đều không từng ràng buộc
  khác đi, chỉ sizing (C: +3,76% nhưng DD −11,00%) là tạo khác biệt.

### Kết luận trung thực

**CEH không ăn được SMA, càng không ăn được Supertrend.** Ở cấp danh
mục nó thua rõ về lãi (+0,37% vs +17,36% / +36,20%) và Sharpe (0,10 vs
0,59 / 0,88), và chia đôi cửa sổ không nửa nào thắng. Như đã thiết kế,
CEH là một cỗ máy *bảo toàn vốn*: drawdown −1,62% và 93% thời gian
đứng ngoài tiền mặt — đổi lại nó bỏ lỡ gần như toàn bộ sóng tăng 5 năm
(mua & giữ +137,67%). Phần đáng giữ lại cho các thiết kế sau là
**sizing theo ngân sách biến động** (ablation C chứng minh nó tự thân
tạo ra chênh lệch, độc lập với tín hiệu) và ở mức yếu hơn là **bộ lọc
pha nén** như một lớp giảm nhiễu cho chiến lược breakout. Phần nên bỏ:
**khóa vào lại** — trực giác "cấm đuổi theo" nghe hợp lý nhưng số liệu
cả ở cổ phiếu lẫn BTC đều cho thấy nó chỉ tốn cơ hội. Muốn CEH thành
chiến lược lãi thật thì phải nới cổng vào (ví dụ hạ yêu cầu nén xuống
3 nến hoặc ngưỡng phân vị 40) — nhưng đó là tinh chỉnh theo đúng dữ
liệu đã kiểm chứng này, nên project ghi nhận hướng đó là gợi ý chưa
kiểm chứng, không chạy tiếp để tránh tự lừa bằng overfitting.

## Ghi công

- Lõi chiến lược, job Flink, dữ liệu và các backtest gốc: project
  **flink-topic4** (bản Topic 4 của nhóm mình) — sao chép có ghi nguồn.
- Ngôn ngữ thiết kế dashboard (quant terminal, panel grid, dark theme),
  cấu trúc panel, định nghĩa bộ metrics và thông số hàng rào rủi ro:
  học từ repo **AlgoTrading** của **KhanhAnnnn**
  (https://github.com/KhanhAnnnn/AlgoTrading) và tài liệu
  `docs/DASHBOARD_ARCHITECTURE.md` của repo đó. Toàn bộ code dashboard,
  `metrics.py` và `simulate2` trong project này được **viết lại mới**
  theo các ý tưởng đó, không sao chép mã nguồn của A.
- Cả hai bản đều triển khai lại bài **Topic 4** của Anil Gaddam
  (paper trading bot với Alpaca API) — các hiệu chỉnh so với bài gốc
  (RSI Wilder theo sự kiện, sizing có stop-loss, bỏ nhãn "Day Gain"…)
  giữ nguyên như bản B đã chốt.

*Mọi con số trong README này là kết quả chạy thật của `backtest_merged.py`
trên dữ liệu trong `data/` — không phải số của bản A (bản A tự báo cáo
riêng trong tài liệu của họ) và không phải lời khuyên đầu tư.*
