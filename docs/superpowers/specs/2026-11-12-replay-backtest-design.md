# Dự án D: Replay / Backtest trên dữ liệu market.db

## Mục đích

Phát lại dữ liệu 1 phút từ `market.db` qua hệ thống paper account hiện có
(`paper.place` → `guard.check` → `paper.fill`), để:

1. Kiểm tra kế hoạch (pick, entry zone, stop, tranche trigger) có hoạt động
   đúng khi gặp giá thật.
2. Xem paper account sẽ lời/lỗ bao nhiêu nếu chạy tự động theo kế hoạch.
3. So sánh với mua-và-giữ VN30 trên cùng khoảng thời gian.

**Không gọi model.** Toàn bộ quyết định mua/bán dựa trên kế hoạch
(ranking) đã có: entry zone, stop, tranche trigger — tất cả là số, code
tính được.

## Dữ liệu hiện có

- `market.db` (`bars_1m`): 32 phiên, 2026-09-29 → 2026-11-11, 30 mã VN30.
  Không có chỉ số (VNINDEX, VN30) trong `bars_1m`.
- Chỉ số VN30 lấy từ vnstock (`rank._index_bars`), dữ liệu lịch sử đầy đủ.
- Kế hoạch (ranking JSON) nằm trong `logs/rankings/`.

## Kiến trúc

### Backend: `tradingagents/ui/replay.py`

Một replay engine chạy trong background thread, điều khiển bằng API.

**Luồng replay cho mỗi phiên `day`:**

1. Đầu phiên: `paper.place(config, basket, w, day, price=...)` — dùng giá
   đóng cửa hôm trước làm `price`, plan triggers được đánh giá bằng
   `rank.watch` (sẵn có, chỉ cần index bars). Guard kiểm tra lệnh.
2. Trong phiên: đi qua từng phút từ `bars_1m`. Mỗi phút:
   - Ghi nhận giá hiện tại (giá đóng cửa của bar 1 phút).
   - So sánh với các mức (stop, zone, trigger) — tạo alerts (dùng logic
     tương tự `scan.run` nhưng rút gọn, chỉ so giá).
3. Cuối phiên: `paper.fill(config, basket, day, ...)` — dùng minute bars từ
   market.db thay vì vnstock. Cập nhật equity.

**Replay state:**

```python
@dataclass
class ReplayState:
    status: str        # "idle" | "running" | "paused" | "done"
    speed: int         # 1 (realtime), 10, 50, 100 (phút/tick)
    day_index: int     # phiên hiện tại (0-based)
    minute_index: int  # phút hiện tại trong phiên
    days: list[str]    # danh sách phiên
    current_day: str
    current_time: str  # HH:MM
    equity_curve: list[dict]  # [{day, equity, cash, vn30}]
    positions: dict    # symbol → shares
    trades: list[dict] # lệnh đã khớp
    alerts: list[dict] # cảnh báo trong phiên hiện tại
    decisions: list[dict]  # quyết định guard hôm nay
    paper_state: dict  # snapshot paper account
```

**Replay không ghi file thật.** Paper account state chỉ tồn tại trong bộ
nhớ (copy), không ghi vào `results_dir`.

**Lấy giá từ market.db:**

- `minute_bars(symbol, day)`: query `bars_1m` thay vì gọi vnstock.
- `day_bar(symbol, day)`: tự tính từ `bars_1m` (open/high/low/close).
- Inject qua tham số `minutes=` và `bar=` của `paper.fill`.

**Index bars cho plan evaluation:** Dùng `rank._index_bars` thật (vnstock)
với `as_of=day` — dữ liệu lịch sử, point-in-time, không leak tương lai.

### API routes

| Route | Method | Mô tả |
|---|---|---|
| `/api/replay/start` | POST | Body: `{ranking?, capital?, speed?}`. Reset paper account, bắt đầu replay từ phiên đầu. Ranking mặc định: mới nhất. Capital mặc định: 10M VND. |
| `/api/replay/pause` | POST | Dừng tạm. |
| `/api/replay/resume` | POST | Tiếp tục. |
| `/api/replay/speed` | POST | Body: `{speed: 1|10|50|100}`. |
| `/api/replay/seek` | POST | Body: `{day_index: int}`. Nhảy đến đầu phiên, chạy lại từ đầu đến đó (fast-forward). |
| `/api/replay/stop` | POST | Dừng hẳn, trả về idle. |
| `/api/replay` | GET | Trạng thái hiện tại (ReplayState). |
| `/api/events` | GET (SSE) | Thêm `event: replay` cạnh `overview`/`chart`. |

**Không dùng WebSocket.** SSE server→client + POST client→server đủ, nhất
quán với pattern hiện có.

### Frontend: `#/replay`

**Layout:**

- **Banner:** "Backtest trên 32 phiên dữ liệu (2026-09-29 → 2026-11-11).
  Kết quả chỉ mang tính tham khảo." — luôn hiện.
- **Controls:** ▶ Play / ⏸ Pause, tốc độ (×1, ×10, ×50, ×100), thanh
  tiến trình phiên (bấm để seek).
- **Equity chart:** Đường equity paper account (VND) vs đường VN30
  buy-and-hold (chuẩn hóa cùng vốn ban đầu). Dùng lightweight-charts
  `LineSeries`, hai line khác màu.
- **Stats row:** Vốn ban đầu, tài sản hiện tại, lãi/lỗ %, VN30 %, alpha,
  max drawdown.
- **Positions table:** Mã, số lượng, giá vốn, giá hiện tại, lãi/lỗ.
- **Trades log:** Bảng lệnh khớp (ngày, giờ, mã, mua/bán, SL, giá, source).
- **Alerts:** Cảnh báo phiên hiện tại.
- **Decisions:** Quyết định guard hôm nay (accepted/rejected kèm lý do).

**SSE:** Khi replay đang chạy, server push `event: replay` mỗi tick
(tick = 1 phút replay). Client cập nhật: equity chart append point, cập nhật
positions, trades, alerts.

## Goals

- Chạy được replay từ đầu đến cuối 32 phiên mà không crash.
- Paper account fill đúng (dùng chính `paper.fill_minutes`).
- Guard reject orders vi phạm limit.
- So sánh equity vs VN30 trực quan.
- Seek tới phiên bất kỳ.

## Non-goals

- Tối ưu chiến lược (không có backtesting framework).
- Dữ liệu ngoài market.db (không bổ sung thêm).
- Thay đổi kế hoạch giữa chừng (replay dùng 1 ranking cố định).
- Nến 1 phút trên chart (chỉ equity line và positions table).

## Anti-goals

- Gọi model.
- Ghi vào paper account thật.
- Ghi vào journal thật.
- Truy cập mạng ngoài index bars (có thể cache).

## Constraints

- `paper.fill` và `guard.check` được dùng nguyên, không fork.
- Paper state chỉ trong bộ nhớ — inject `config` với `results_dir` tạm.
- Mỗi tick server push ≤ 5 KB JSON.
- Index bars fetch một lần cho toàn bộ replay, cache trong bộ nhớ.
- Replay chạy trong một thread riêng, không block event loop.

## Builder's call

- **Tick granularity:** Mỗi tick = 1 phiên (không step từng phút trên UI).
  Place đầu phiên, fill cuối phiên, push equity + trades + alerts. Speed
  control = delay giữa các phiên (×1 = 2 giây, ×100 = 20 ms). Lý do: step
  từng phút 270 × 32 = 8640 ticks quá nhiều cho UI mà không thêm giá trị;
  paper.fill đã xử lý minutes internally.
- **VN30 benchmark:** Lấy VN30 close của mỗi phiên từ vnstock (batch một
  lần). Chuẩn hóa: `capital × (vn30_today / vn30_start)`.
- **Seek:** Fast-forward = chạy lại từ đầu đến phiên đích, bỏ qua delay,
  push kết quả cuối.
