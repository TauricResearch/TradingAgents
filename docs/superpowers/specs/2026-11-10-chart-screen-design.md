# Giao diện TradingAgents, dự án B: màn chart đầy đủ cho một mã

Ngày: 2026-11-10 · Trạng thái: chờ duyệt · Nhánh: `vn-market`

## 1. Mục tiêu

Bấm vào chart nhỏ (tile) ở Tổng quan sẽ mở màn chart đầy đủ của mã đó: nến ngày, nến 1 phút, mức kế hoạch, điểm khớp lệnh (thật và ảo tách riêng), cảnh báo. Chart tự cập nhật trong phiên qua SSE.

### Trong phạm vi
- Route `#/chart/:symbol` trên frontend, route `GET /api/chart/{symbol}` trên backend.
- Hai khung thời gian: ngày (gộp từ `bars_1m`) và 1 phút (đọc thẳng `bars_1m`).
- Trong phiên, nến hôm nay hình thành từ `scans.points` và cập nhật qua SSE.
- Các lớp vẽ lên chart: vùng mua, cắt lỗ, chốt lời, điểm khớp lệnh thật, điểm khớp lệnh ảo, cảnh báo.
- Chỉ mã đang giữ và mã trong kế hoạch.
- Không gọi mạng riêng cho dữ liệu giá. Mọi thứ lấy từ `market.db`, nhật ký và `paper`.

### Ngoài phạm vi
- Mã ngoài kế hoạch và danh mục.
- Nến ngày dài hơn phạm vi `market.db` (hiện ~29 phiên). Khi `collect` chạy thêm, chart tự dài ra.
- Vẽ chỉ báo kỹ thuật (MA, RSI...).
- Đặt lệnh từ chart.

## 2. Các quyết định đã chốt khi trao đổi

| # | Câu hỏi | Chốt |
|---|---|---|
| 1 | Nến ngày lấy từ đâu | Gộp từ `bars_1m` (collect) + `scans.points` (hôm nay). Không gọi mạng |
| 2 | Tự cập nhật trong phiên | Có, qua SSE |
| 3 | Mã nào xem được | Mã đang giữ và mã trong kế hoạch |
| 4 | Lệnh thật vs lệnh ảo | Tách 2 phần riêng biệt trên chart |

## 3. Thành phần

### Backend: thay đổi trong `tradingagents/ui/`

| File | Việc |
|---|---|
| `views.py` | Thêm `chart(config, basket, symbol, loop, now)`: trả dữ liệu chart cho một mã |
| `app.py` | Thêm `GET /api/chart/{symbol}`. SSE thêm sự kiện `chart` khi có lần quét mới |

### Thay đổi trong code sẵn có
- **`collect.py`:** thêm hàm `daily_bars(db_path, symbols)` — gộp nến 1 phút thành nến ngày bằng SQL, trả danh sách OHLCV theo ngày.
- **Không đụng:** `scan.py`, `paper.py`, `daily.py`, `scanloop.py`, các vendor. Chỉ đọc dữ liệu đã có.

### Frontend: thay đổi trong `ui/src/`

| File | Việc |
|---|---|
| `Chart.tsx` (mới) | Màn chart đầy đủ dùng `lightweight-charts` `CandlestickSeries` |
| `App.tsx` | Thêm route `#/chart/:symbol`, có nút quay lại Tổng quan |
| `Overview.tsx` | Bấm vào tile mở `#/chart/{symbol}` |
| `api.ts` | Thêm kiểu `ChartData`, `Candle`, `TradeMarker`, `Level`; hàm `getChart(symbol)` |

## 4. Dữ liệu

### 4a. Nến ngày (gộp từ `bars_1m`)

```sql
SELECT day,
       (SELECT open FROM bars_1m b2
        WHERE b2.symbol = b.symbol AND b2.day = b.day
        ORDER BY ts LIMIT 1) AS open,
       MAX(high) AS high,
       MIN(low)  AS low,
       (SELECT close FROM bars_1m b3
        WHERE b3.symbol = b.symbol AND b3.day = b.day
        ORDER BY ts DESC LIMIT 1) AS close,
       SUM(volume) AS volume
FROM bars_1m b
WHERE symbol = ? GROUP BY day ORDER BY day
```

Hàm `collect.daily_bars(db_path, symbols)` chạy truy vấn này một lần. Kết quả được `views.chart` gọi, không lưu thêm bảng. Nếu sau này chậm (hiện 223k dòng, đủ nhanh), thêm bảng phái sinh.

### 4b. Nến hôm nay (trong phiên)

Từ `scans.points`: mỗi điểm có `{"at": "HH:MM", "prices": {"TCB": 21650, ...}}`.

- **Khung 1 phút:** mỗi điểm quét (mỗi 2 phút) là một nến OHLC suy biến (open = high = low = close = giá quét). Đây là giá snapshot, không phải OHLC thật trong 1 phút — nhãn trên chart ghi "giá quét mỗi 2 phút".
- **Khung ngày:** gộp tất cả điểm quét hôm nay thành một nến: open là điểm đầu, close là điểm cuối, high/low là max/min.

Khi `collect` đã chạy cho hôm nay (bars_1m có dữ liệu ngày hôm nay), ưu tiên `bars_1m` thay vì điểm quét.

### 4c. Nến 1 phút (bars_1m)

Đọc thẳng từ `market.db` cho mã và khoảng ngày yêu cầu. Mặc định hiện 5 phiên gần nhất (có dữ liệu). Frontend có thể kéo lùi (lazy load).

### 4d. Mức giá (levels)

| Lớp | Nguồn | Hiển thị |
|---|---|---|
| Vùng mua (entry zone) | `ranking.picks[symbol].entry_zone` → `rank.vnd_levels()` | Dải nền xanh nhạt giữa 2 mức |
| Cắt lỗ (stop) | `scan.latest_levels()` → `positions[symbol].stop` | Đường ngang đỏ đứt nét |
| Chốt lời (take profit) | `scan.latest_levels()` → `positions[symbol].take_profit` | Đường ngang xanh lá đứt nét (nếu có) |
| Giá vốn | Tài khoản TCBS (nếu đang giữ) | Đường ngang vàng chấm |

Mức giá vẽ trên cả khung ngày và khung 1 phút. Chúng là giá trị hiện tại, không thay đổi theo thời gian trên chart.

### 4e. Lệnh khớp

Hai phần tách riêng trên chart (không lẫn):

**Lệnh thật** (từ `executions.trades` trong nhật ký):
- Mua: tam giác xanh hướng lên tại (ngày, giá khớp).
- Bán: tam giác đỏ hướng xuống.
- Trên khung 1 phút: đặt tại phút khớp (`time`). Trên khung ngày: đặt tại ngày.
- `side: "O"` (odd lot) hiển thị như mua, đánh dấu nhỏ hơn, tooltip ghi "lô lẻ".

**Lệnh ảo** (từ `paper/VN30.json` → `trades`):
- Cùng hình dạng nhưng viền chấm và nhãn "GIẢ LẬP" trong tooltip.
- Trên khung 1 phút: đặt tại `time` (phút). Trên khung ngày: đặt tại `day`.

Khi zoom xa (khung ngày), hai loại lệnh xếp cạnh nhau theo trục y nếu cùng ngày.

### 4f. Cảnh báo

Từ `scans.alerts` trong nhật ký hôm nay: mỗi cảnh báo có `{at, level, symbol, kind, message}`.

- Hiện dưới chart (không vẽ lên chart): danh sách theo giờ, lọc theo mã đang xem.
- Nhãn màu theo `level`: `watch` (vàng), `info` (xám), `action` (đỏ).

## 5. API

### `GET /api/chart/{symbol}`

Trả 404 nếu mã không nằm trong danh mục hoặc kế hoạch.

Tham số query:
- `tf`: `day` (mặc định) hoặc `1m`.
- `days`: số phiên lùi, mặc định 29 (tất cả) cho ngày, 5 cho 1 phút.

Trả về:

```json
{
  "symbol": "TCB",
  "tf": "day",
  "candles": [
    {"t": "2026-10-15", "o": 22100, "h": 22300, "l": 21900, "c": 22050, "v": 1234000}
  ],
  "today": {
    "candle": {"t": "2026-11-10", "o": 21700, "h": 21800, "l": 21600, "c": 21650},
    "points": [["09:16", 21700], ["09:18", 21750]],
    "source": "scan"
  },
  "levels": {
    "entry_zone": [21600, 22000],
    "stop": 20700,
    "take_profit": null,
    "cost": 22909
  },
  "real_trades": [
    {"day": "2026-11-04", "time": "09:54", "side": "buy", "price": 21800, "shares": 5, "odd": false}
  ],
  "paper_trades": [
    {"day": "2026-11-03", "time": "09:16", "side": "buy", "price": 21900, "shares": 28, "odd": true}
  ],
  "alerts": [
    {"at": "13:57", "level": "watch", "kind": "near_stop", "message": "giá 73,200 sát mức cắt lỗ 73,000."}
  ],
  "held": true,
  "as_of": "2026-11-10T10:38",
  "kind": "live"
}
```

- `today` có khi đang trong phiên hoặc hôm nay đã quét nhưng `collect` chưa chạy. `source` là `"scan"` (điểm quét) hoặc `"bars"` (collect đã chạy).
- `real_trades` và `paper_trades` chỉ có lệnh của mã đó.
- Giá tính bằng VND (không chia 1000).
- `kind` và `as_of` giống dự án A: `live` (đang khớp), `last` (quét cuối chưa đóng), `close` (đóng cửa).

### SSE: sự kiện `chart`

Sau mỗi lần quét, nếu có client đang mở chart, SSE gửi thêm:
```
event: chart
data: {"symbol": "TCB", "today": {...}, "alerts": [...], "kind": "live", "as_of": "..."}
```

Chỉ gửi `today` và `alerts` mới — nến lịch sử, mức giá và lệnh khớp không đổi giữa các lần quét. Client cập nhật nến hôm nay và danh sách cảnh báo mà không tải lại toàn bộ.

Để biết client đang xem mã nào, frontend gửi tham số `?symbol=TCB` khi kết nối SSE; backend gửi cả `overview` lẫn `chart` của mã đó. Nếu không có tham số, chỉ gửi `overview` (hành vi hiện tại, không đổi).

## 6. Giao diện

### Bố cục

```
┌──────────────────────────────────────────────┐
│  ← Tổng quan    TCB · Ngân hàng TMCP Kỹ...  │
│  [Ngày] [1 phút]                             │
├──────────────────────────────────────────────┤
│                                              │
│           Chart nến (lightweight-charts)      │
│           ─── vùng mua (dải xanh nhạt) ───   │
│           --- cắt lỗ (đỏ đứt) ---            │
│           ··· giá vốn (vàng chấm) ···        │
│           △ mua thật  ▽ bán thật             │
│           △̇ mua ảo    ▽̇ bán ảo (chấm)       │
│                                              │
├──────────────────────────────────────────────┤
│  Cảnh báo hôm nay                            │
│  13:57  ⚠ giá 73,200 sát mức cắt lỗ 73,000  │
│  14:03  ℹ trong vùng mua 21,600–22,000       │
├──────────────────────────────────────────────┤
│  Thông tin                                   │
│  Giá vốn: 22.909  Số lượng: 433  Cắt: 20.700│
│  Vùng mua: 21.600–22.000  Đợt: 0/3          │
└──────────────────────────────────────────────┘
```

### Tương tác
- **Bấm tile ở Tổng quan** → mở `#/chart/{symbol}`.
- **← Tổng quan** hoặc phím Escape → quay lại.
- **Chuyển khung [Ngày] / [1 phút]** → gọi lại `/api/chart/{symbol}?tf=...`.
- **Crosshair + tooltip:** rê chuột lên nến thấy OHLCV, rê lên marker thấy chi tiết lệnh.
- **Kéo/cuộn ngang:** xem nến lùi xa hơn. Khi kéo tới mép, lazy load thêm dữ liệu (chỉ khung 1 phút, gọi lại với `days` lớn hơn).
- **Responsive:** chart co giãn theo chiều rộng; trên mobile một cột dọc.

### Chú thích trên chart
- Khung 1 phút khi dùng dữ liệu quét: nhãn nhỏ "giá quét mỗi 2 phút" cạnh trục thời gian.
- Lệnh ảo luôn có nhãn "GIẢ LẬP" trong tooltip.
- Ngoài phiên: mức giá cuối cùng ghi "(đóng cửa)" kèm ngày.

## 7. Xử lý lỗi

| Tình huống | Cách xử lý |
|---|---|
| Mã không trong danh mục/kế hoạch | 404, frontend chuyển về Tổng quan |
| `market.db` chưa có (chưa chạy `collect`) | Chart trống, hiện "Chưa có dữ liệu nến. Chạy: `tradingagents collect`", vẫn hiện mức giá và cảnh báo |
| Mã chưa có trong `bars_1m` | Chỉ hiện điểm quét hôm nay (nếu có) và mức giá |
| Chưa có kế hoạch | Không vẽ vùng mua và đợt. Ghi "chưa có kế hoạch" |
| Chưa có review (thiếu stop/take_profit) | Không vẽ mức cắt lỗ/chốt lời. Ghi "chưa có mức" |
| SSE đứt | Giống dự án A: tự kết nối lại, gọi `GET /api/chart/{symbol}` một lần |

## 8. Giải quyết mục còn mở của dự án A

Spec dự án A ghi "Sau phiên: ưu tiên nến 1 phút" nhưng code `_tiles` đang ưu tiên điểm quét. Dự án B chốt:

- **Chart nhỏ (tile) ở Tổng quan:** giữ nguyên hành vi hiện tại (điểm quét ưu tiên). Chart nhỏ chỉ cần đường giá gần đúng.
- **Chart đầy đủ (dự án B):** khi `bars_1m` đã có hôm nay (collect đã chạy), dùng `bars_1m`; khi chưa, dùng điểm quét. Trường `today.source` cho frontend biết đang dùng nguồn nào.

## 9. Kiểm thử

### Backend (pytest)

- **`collect.daily_bars`:** tạo `bars_1m` mẫu (3 phiên, 2 mã), kiểm tra open là nến đầu, close là nến cuối, high/low/volume đúng.
- **`views.chart`:**
  - Khung ngày: nến gộp + nến hôm nay từ scan.
  - Khung 1 phút: nến thẳng từ DB + điểm quét hôm nay.
  - Mức giá: vùng mua, cắt lỗ, giá vốn.
  - Lệnh thật: lọc đúng mã, `side "O"` thành mua odd.
  - Lệnh ảo: lọc đúng mã, tách riêng.
  - Cảnh báo: chỉ của mã đang xem.
  - Các trường hợp thiếu: không có DB, không có review, không có kế hoạch.
  - Mã ngoài danh mục/kế hoạch trả `None`.
- **API:**
  - `GET /api/chart/TCB` trả 200 với dữ liệu đúng cấu trúc.
  - `GET /api/chart/XYZ` (mã lạ) trả 404.
  - SSE với `?symbol=TCB` gửi cả `overview` và `chart` sau lần quét.
  - SSE không có `symbol` chỉ gửi `overview`.
  - Vẫn chỉ có `GET`, không có route ghi mới.

### Frontend (Vitest)

- Render chart với dữ liệu mẫu (ngày và 1 phút).
- Hiện đúng mức giá, lệnh thật/ảo tách riêng, cảnh báo.
- Hiện đúng khi thiếu dữ liệu (trống, thiếu mức).
- Bấm tile mở đúng route; bấm quay lại về Tổng quan.
- Chuyển khung ngày/1 phút.

### Chạy thật
1. `tradingagents ui` với `results_dir` tạm chứa bản sao nhật ký và ranking. TCBS thật nhưng chỉ đọc.
2. Bấm tile ở Tổng quan, kiểm tra chart mở đúng.
3. Đối chiếu nến ngày gộp với nến 1 phút bằng mắt.
4. Kiểm tra lệnh khớp thật (04, 05/11) hiện đúng vị trí.
5. Kiểm tra lệnh ảo (paper) hiện tách riêng.
6. Trong phiên: SSE cập nhật nến hôm nay mỗi 2 phút.
7. Ngoài phiên: chart hiện nến đóng cửa, nhãn đúng.

## 10. Còn mở

- **Lazy load khung 1 phút:** kéo lùi quá 5 phiên thì gọi thêm. Nếu phức tạp, bỏ qua ở B, hiện tất cả 29 phiên luôn (223k nến ÷ 30 mã ≈ 7.4k nến/mã, lightweight-charts xử lý được).
- **Chiều dài lịch sử:** phụ thuộc `collect` đã chạy bao nhiêu. Hiện ~29 phiên. Không mở rộng trong B.
- **Chỉ báo kỹ thuật:** không làm ở B. Có thể thêm MA sau.
