# Giao diện TradingAgents, dự án C: màn cảnh báo

Ngày: 2026-11-12 · Trạng thái: chờ duyệt · Nhánh: `vn-market`

## 1. Mục tiêu

Một màn hình riêng hiện toàn bộ cảnh báo trong ngày, lọc được theo mã và mức độ, bấm vào dòng cảnh báo thì mở chart của mã đó. Cột cảnh báo ở Tổng quan giữ nguyên, thêm link dẫn sang màn mới.

### Trong phạm vi
- Route `#/alerts` trên frontend.
- Hiện toàn bộ cảnh báo từ `scans.alerts` trong journal hôm nay.
- Lọc theo mã (chọn một hoặc nhiều mã) và theo mức độ (`action`, `watch`, `info`).
- Bấm vào dòng cảnh báo mở `#/chart/{symbol}`.
- Cập nhật realtime qua SSE (cùng sự kiện `overview` đang có).
- Link "Xem tất cả" từ cột cảnh báo ở Tổng quan.

### Ngoài phạm vi
- Backend endpoint mới: dữ liệu alerts đã có trong `/api/overview`.
- Thay đổi logic scan hoặc loại cảnh báo.
- Thông báo push hoặc âm thanh.
- Lịch sử cảnh báo nhiều ngày.

## 2. Các quyết định đã chốt khi trao đổi

| # | Câu hỏi | Chốt |
|---|---|---|
| 1 | Màn riêng hay nâng cấp cột | Màn riêng; cột Tổng quan giữ nguyên |
| 2 | Lọc theo gì | Theo mã và theo mức độ |
| 3 | Bấm vào cảnh báo thì sao | Mở chart của mã đó |

## 3. Thành phần

### Frontend: thay đổi trong `ui/src/`

| File | Việc |
|---|---|
| `Alerts.tsx` (mới) | Màn cảnh báo: danh sách, lọc, bấm mở chart |
| `Alerts.test.tsx` (mới) | Test render, lọc, navigation |
| `App.tsx` | Thêm route `#/alerts` |
| `Overview.tsx` | Thêm link "Xem tất cả →" ở cột cảnh báo, dẫn tới `#/alerts` |

### Backend
Không thay đổi. Dữ liệu alerts đã nằm trong response của `/api/overview` và SSE event `overview`:

```json
{
  "alerts": [
    {"at": "13:57", "symbol": "TCB", "level": "watch", "kind": "near_stop", "message": "giá 21,600 sát mức cắt lỗ 20,700."}
  ]
}
```

Mỗi alert có đủ `symbol` để frontend lọc và navigate.

## 4. Giao diện

### Bố cục

```
┌──────────────────────────────────────────────┐
│  ← Tổng quan         Cảnh báo hôm nay       │
├──────────────────────────────────────────────┤
│  Lọc: [action ✓] [watch ✓] [info]           │
│        [TCB] [FPT] [MWG] [Tất cả]           │
├──────────────────────────────────────────────┤
│  14:03  action  TCB  giá 21,600 chạm cắt ↗  │
│  13:57  watch   FPT  biến động +2.1% ...  ↗  │
│  13:57  watch   TCB  giá sát mức cắt ...  ↗  │
│  13:14  info    MWG  trong vùng mua ...   ↗  │
│  ...                                         │
├──────────────────────────────────────────────┤
│  12 cảnh báo · cập nhật lúc 14:03            │
└──────────────────────────────────────────────┘
```

### Bộ lọc

- **Mức độ:** ba nút toggle (`action`, `watch`, `info`). Mặc định `action` và `watch` bật, `info` tắt. Bấm vào toggle bật/tắt. Ít nhất một mức phải bật; bấm tắt mức cuối cùng thì bật lại tất cả.
- **Mã:** danh sách chip của các mã có cảnh báo hôm nay. Mặc định "Tất cả". Bấm vào chip để chọn/bỏ chọn mã. Chọn một hoặc nhiều mã thì chỉ hiện cảnh báo của các mã đó; bỏ hết thì quay về "Tất cả".

### Mỗi dòng cảnh báo

- Giờ (`at`), nhãn mức độ (màu theo level: đỏ action, vàng watch, xám info), mã (`symbol` in đậm), nội dung (`message`).
- Toàn dòng bấm được → mở `#/chart/{symbol}`.
- Cảnh báo của chỉ số (`VNINDEX`, `THỊ TRƯỜNG`) không có chart, nên bấm không navigate — chỉ hiển thị, không có mũi tên.

### Cập nhật realtime

Dùng cùng SSE event `overview` đang có. Khi nhận event mới, cập nhật danh sách alerts (thay toàn bộ, không merge). Bộ lọc giữ nguyên trạng thái.

### Tương tác

- **← Tổng quan** hoặc Escape → quay lại `#/`.
- **Cuộn:** danh sách cuộn dọc nếu nhiều cảnh báo.
- **Responsive:** một cột trên mobile, chip lọc wrap.

## 5. Thay đổi ở Tổng quan

Cột cảnh báo hiện tại (phần `<aside className="panel alerts">` trong `Overview.tsx`) thêm một dòng cuối:

```
Xem tất cả →
```

Link dẫn tới `#/alerts`. Chỉ hiện khi có ít nhất 1 cảnh báo.

## 6. Xử lý lỗi

| Tình huống | Cách xử lý |
|---|---|
| Chưa có cảnh báo hôm nay | Hiện "Chưa có cảnh báo hôm nay." |
| SSE đứt | Giống các màn khác: tự kết nối lại, gọi `GET /api/overview` |
| Mã trong cảnh báo không có chart (chỉ số) | Dòng không bấm được, không có mũi tên |

## 7. Kiểm thử

### Frontend (Vitest)

- Render danh sách cảnh báo với dữ liệu mẫu.
- Lọc theo mức độ: tắt `watch` → chỉ hiện `action` và `info`.
- Lọc theo mã: chọn `TCB` → chỉ hiện cảnh báo TCB.
- Lọc kết hợp: chọn `TCB` + chỉ `action` → chỉ hiện action của TCB.
- Bấm dòng cảnh báo → navigate tới `#/chart/{symbol}`.
- Cảnh báo chỉ số (VNINDEX) → không navigate.
- Không có cảnh báo → hiện thông báo trống.
- Link "Xem tất cả" ở Overview hiện khi có alerts, ẩn khi không.

### Chạy thật
1. `tradingagents ui` với dữ liệu thật trong phiên.
2. Mở `#/alerts`, kiểm tra danh sách đầy đủ.
3. Lọc theo mã và mức độ, kiểm tra đúng.
4. Bấm vào dòng, kiểm tra mở chart đúng mã.
5. Chờ lần quét mới, kiểm tra danh sách cập nhật.

## 8. Còn mở
- Lịch sử cảnh báo nhiều ngày (không làm ở C).
- Sắp xếp: hiện tại theo giờ mới nhất trước. Có thể thêm sắp theo mức độ sau.
