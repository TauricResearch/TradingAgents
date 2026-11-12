# Giao diện TradingAgents, dự án A: nền tảng, Tổng quan, Tài khoản, Trạng thái

Ngày: 2026-11-09 · Trạng thái: chờ duyệt · Nhánh: `vn-market`

## 1. Mục tiêu

Một giao diện web chạy trên máy (`tradingagents ui`). Dùng được trong phiên (09:00–15:00) để theo dõi, và trước/sau phiên để xem lại. Có ba màn: Tổng quan, Tài khoản, Trạng thái hệ thống.

Giao diện chỉ đọc. Không có endpoint ghi hay đặt lệnh, giống bot Telegram.

### Trong phạm vi
- Backend FastAPI và frontend React (Vite, TypeScript, Lightweight Charts). Một tiến trình duy nhất phục vụ cả API lẫn bản build React.
- Vòng `scan` tự chạy mỗi 2 phút trong giờ giao dịch, bên trong tiến trình đó, không bật `review`.
- Server đẩy dữ liệu xuống trình duyệt qua SSE sau mỗi lần quét.
- Màn Tổng quan theo bố cục B: nội dung chính, lưới chart nhỏ từng mã, cột cảnh báo cố định bên phải.
- Màn Tài khoản: lãi lỗ tài khoản thật lấy từ API TCBS, kèm phần "giả sử giá thay đổi".
- Màn Trạng thái hệ thống.

### Ngoài phạm vi (các dự án con sau)
- B: màn Chart đầy đủ. Ở A, bấm vào chart nhỏ chưa mở được gì.
- C: các tính năng scan mở rộng.
- D: bot phát lại trên dữ liệu test, có thể cần WebSocket.
- E: nút chạy `morning`, `evening`, `collect`.
- Mở giao diện từ máy khác hoặc điện thoại, đăng nhập vào giao diện.

## 2. Các quyết định đã chốt khi trao đổi

| # | Câu hỏi | Chốt |
|---|---|---|
| 1 | Dùng lúc nào | Cả trong phiên và trước/sau phiên |
| 2–3 | Số liệu trong phiên lấy từ đâu | Giao diện tự chạy `scan` mỗi 2 phút; không thêm đường lấy giá mới |
| 4 | Bố cục Tổng quan | B, thêm lưới chart nhỏ cho mã đang giữ và mã trong kế hoạch |
| 5 | Tài khoản | Tổng quan có 4 ô tóm tắt; màn Tài khoản có bảng chi tiết và phần "giả sử" |
| 6 | Kiến trúc | Hướng 1: vòng quét là luồng nền trong backend |
| 7 | Cập nhật trình duyệt | SSE, gửi kèm dữ liệu. Trình duyệt chỉ gọi `GET` khi mở trang hoặc kết nối lại |

## 3. Thành phần

### Backend: `tradingagents/ui/`
| File | Việc | Phụ thuộc |
|---|---|---|
| `app.py` | `create_app(config, loop=None)`: các route `GET`, kênh SSE, phục vụ `ui/dist` | `views`, `scanloop` |
| `scanloop.py` | `ScanLoop`: luồng nền gọi `scan.run` theo lịch; giữ ảnh chụp tài khoản và kết quả quét gần nhất; báo các bên đang nghe SSE | `scan`, `tcbs`, `rank` |
| `views.py` | Hàm thuần: `overview(...)`, `account(...)`, `status(...)`. Ghép nhật ký, bản xếp hạng mới nhất, `market.db` (chỉ đọc) và ảnh chụp thành dữ liệu từng màn | `daily`, `rank`, `warehouse`, `pnl` |
| `pnl.py` | Hàm thuần tính lãi lỗ (mục 5) | `guard.Limits`, `paper.TAX_PCT` |

### Thay đổi trong code sẵn có
- **`dataflows/vendors/tcbs.py`:** tách `portfolio_from_book(data)` ra khỏi `portfolio()`; hành vi của `portfolio()` không đổi.
- **`scan.py`:**
  - Mỗi lần quét ghi thêm `points` vào `scans` của nhật ký trong ngày: `[{"at": "13:14", "prices": {"TCB": 21650, ...}}]`, chỉ cho mã đang giữ và mã trong kế hoạch. Khoảng 135 điểm mỗi phiên.
  - `Scan` có thêm `quotes` (giá và tham chiếu của các mã đó).
  - `index_levels` trả thêm `date` của nến chỉ số mới nhất, để nhận ra ngày lễ.
- **`cli/main.py`:** lệnh `ui`:
  - luôn nghe trên `127.0.0.1`, `--port` mặc định 8700;
  - `--open` mở trình duyệt;
  - `--portfolio tcbs` là mặc định.
- **`pyproject.toml`:** extra `ui = ["fastapi>=0.115", "uvicorn>=0.32"]`.
- **`.gitignore`:** `ui/node_modules/`, `ui/dist/`.

### Frontend: `ui/`
- Vite, React, TypeScript, `lightweight-charts`.
- Ba route: `/` (Tổng quan), `/account`, `/status`.
- `npm run build` tạo ra `ui/dist`. Thư mục này không commit.

## 4. Luồng dữ liệu

### Trong phiên
Mỗi 2 phút, `ScanLoop` làm lần lượt:
1. Đọc tài khoản một lần bằng `tcbs.book()`.
2. Chuyển dữ liệu đó sang dạng `portfolio` bằng hàm mới `tcbs.portfolio_from_book(data)`, rồi đưa cho `scan.run(config, basket, portfolio, capture=...)`. `scan` ghi cảnh báo, các điểm giá và lệnh khớp trong ngày vào nhật ký như hiện nay.
   - `portfolio_from_book` là phần thân hiện tại của `tcbs.portfolio()`, tách ra. `tcbs.portfolio()` giữ nguyên hành vi bằng cách gọi `portfolio_from_book(book())`.
   - Như vậy mỗi lần quét chỉ đọc tài khoản một lần.
   - Tiểu khoản nào lỗi thì `portfolio_from_book` báo lỗi như hiện nay, vì một tài khoản thiếu sẽ cho số sai. Khi đó lần quét vẫn đọc giá với tài khoản rỗng, còn khối Tài khoản giữ số cũ, hiện tên tiểu khoản lỗi và giờ của số cũ.
3. Giữ trong bộ nhớ ảnh chụp tài khoản (vị thế theo từng tiểu khoản, số lượng bán được, số lượng đang về, giá vốn, tiền) và bảng giá của lần quét. Ảnh chụp này không ghi thành bản ghi.
4. Dựng `views.overview(...)` và đẩy qua SSE.

### Ngoài phiên
Không quét. Các view đọc bản ghi `morning`/`evening` mới nhất. Giá hiện tại lấy giá đóng cửa trong bản ghi `evening`.

### API
Tất cả đều là `GET`.

| Endpoint | Trả về |
|---|---|
| `/api/overview` | Gồm các phần dưới đây |
| `/api/account` | Bảng từng mã và tổng (mục 5) |
| `/api/account/whatif` | Lãi lỗ và tỷ trọng sau thay đổi giá (mục 5) |
| `/api/status` | Trạng thái vòng quét, thời hạn đăng nhập TCBS, DocGraph đã cấu hình hay chưa (không kiểm tra server có chạy), lần `collect` gần nhất |
| `/api/events` | SSE. Sau mỗi lần quét (thành công hay lỗi), sự kiện `overview` mang đúng dữ liệu của `/api/overview`, trong đó có trạng thái quét |

`/api/overview` gồm:
- `indices`, `breadth`, `foreign`, `world`;
- `plan`: mức giải ngân, các đợt, mức cắt;
- `rerank`, `alerts`;
- `account_summary`, `tiles` (chart nhỏ);
- `scan`: `{last_at, next_at, ok, error, stale}`.

Mọi giá đều kèm `as_of` và `kind`: `live` (đang khớp) hoặc `close` (đóng cửa).

### Điểm cho chart nhỏ
- **Trong ngày:** lấy `scans.points`.
- **Sau phiên:** dùng nến 1 phút của ngày trong `market.db` nếu `collect` đã chạy; nếu chưa thì vẫn dùng các điểm quét.
- **Mức kẻ trên chart:** vùng mua lấy từ kế hoạch, mức cắt lỗ lấy từ lần xem xét mã đang giữ gần nhất.

## 5. Lãi lỗ (`pnl.py`)

Vị thế gộp qua các tiểu khoản. Giá vốn gộp là bình quân theo số lượng (giống `tcbs.portfolio()`). Chỉ tính cổ phiếu (`stock = true`); trái phiếu, chứng chỉ quỹ và phái sinh không nằm trong dự án A.

| Chỉ số | Công thức |
|---|---|
| Chưa chốt | (giá − giá vốn) × số lượng; % = chia cho giá vốn × số lượng |
| Hôm nay | (giá − tham chiếu) × (số lượng − mua trong ngày) + Σ (giá − giá khớp mua) × số lượng mua + Σ (giá khớp bán − tham chiếu) × số lượng bán |
| Nếu bán hết bây giờ | Chưa chốt − giá trị thị trường × (phí + thuế 0,1%) |
| Nếu chạm cắt lỗ | (mức cắt lỗ − giá vốn) × số lượng. Bỏ trống khi chưa có mức |
| Tỷ trọng | Giá trị mã ÷ (tổng giá trị cổ phiếu + tiền) |

- **Giá tham chiếu:** lấy `ref` từ lần quét. Ngoài phiên lấy giá đóng cửa trong bản ghi `evening` liền trước.
- **Lệnh mua/bán trong ngày:** lấy từ lệnh khớp đã lưu trong nhật ký.
- **Phí:** lấy `guard.Limits.from_config(config).fee_pct`, mặc định 0,15% mỗi chiều. Thuế lấy `paper.TAX_PCT`.

### `/api/account/whatif`
Tham số:
- `pct.<MÃ>=<số>`: đổi giá theo %, ví dụ `pct.TCB=-3`.
- `price.<MÃ>=<số>`: đặt giá cụ thể, ví dụ `price.TCB=21000`.
- `all=<số>`: đổi % cho mọi mã.

Mỗi mã chỉ chịu một thay đổi, tính từ giá hiện tại: `price.<MÃ>` nếu có; nếu không thì `pct.<MÃ>`; nếu không nữa thì `all`. Giá sau khi đổi không làm tròn theo bước giá. Tham số lạ hoặc không phải số trả lỗi 400.

Trả về theo từng mã và tổng: giá mới, lãi lỗ chưa chốt, chênh lệch so với hiện tại, tỷ trọng mới.

### Ghi chú hiển thị trên màn
- Lãi lỗ chưa trừ lãi vay margin, vì API chỉ trả `cashBalance`, không có dư nợ.
- Giá vốn là số TCBS báo.
- Lãi đã chốt chỉ có cho các lệnh hệ thống ghi lại từ 04/11/2026.

## 6. Xử lý lỗi

Lỗi thì giao diện vẫn chạy, giữ số liệu cũ kèm giờ, và ghi rõ đang thiếu gì.

| Tình huống | Cách xử lý |
|---|---|
| TCBS chưa đăng nhập hoặc hết hạn | Vẫn quét giá thị trường, bỏ phần tài khoản. Khối Tài khoản giữ số cũ kèm giờ, hiện dải "Đăng nhập lại: `tradingagents login tcbs`". Lần quét kế tiếp tự đọc lại tài khoản |
| Còn dưới 1 giờ đăng nhập | Nhắc trên Tổng quan; màn Trạng thái hiện thời gian còn lại |
| Lần quét lỗi | Ghi lỗi và giờ, thử lại đúng nhịp 2 phút. Lỗi 3 lần liên tiếp thì dải thông báo đỏ |
| Một mã không có giá | Mã đó hiện là "chưa đọc được" (như `scan` hiện nay) |
| Số liệu cũ | Trong phiên, lần quét thành công cuối cách quá 5 phút thì `stale = true`, mọi số hiện nhãn "cũ" kèm giờ |
| Thứ Bảy, Chủ nhật | Không quét |
| Ngày lễ | Sau 09:20, nếu lần quét cho thấy nến chỉ số mới nhất trước hôm nay, coi là không có phiên và dừng quét đến hôm sau |
| Máy ngủ rồi thức dậy | So với giờ thật; quá hạn thì quét ngay một lần, không quét bù |
| `scan` chạy song song trong terminal | Việc ghi nhật ký đã có khóa; giao diện đọc cả cảnh báo do lần quét kia ghi |
| Thiếu kế hoạch, thiếu `evening`, nhật ký trống | Từng khối hiện "chưa có dữ liệu" kèm lệnh cần chạy |
| SSE đứt | Trình duyệt tự kết nối lại, rồi gọi `GET /api/overview` một lần |
| Thiếu `ui/dist`, cổng đang bận, thiếu extra `ui` | `tradingagents ui` dừng với một dòng hướng dẫn |

## 7. Kiểm thử

### Backend (pytest)
Không gọi mạng, dữ liệu giả truyền qua tham số. Test UI dùng `pytest.importorskip("fastapi")`.

- **`pnl.py`:** dùng số thật ngày 06/11/2026 (TCB 433 cổ, giá vốn 22.909, giá 21.650):
  - lãi lỗ chưa chốt −545.147;
  - tổng danh mục −532.809;
  - nếu bán hết −559.464;
  - TCB chạm cắt lỗ 20.350 thì −1.108.047;
  - `price.TCB=21000` thì TCB −826.597 (thêm −281.450), danh mục −814.259, tỷ trọng TCB 84,3%.

  Thêm các trường hợp: mua và bán trong ngày, phần đang về, thiếu giá, thiếu mức cắt lỗ, nhiều tiểu khoản.
- **`views.py`:** dựng nhật ký, bản xếp hạng và `market.db` mẫu trong thư mục tạm, kiểm tra cả các trường hợp thiếu dữ liệu.
- **`scanloop.py`:** đồng hồ giả, hàm quét giả và tài khoản giả. Kiểm tra:
  - lịch quét đúng nhịp 2 phút;
  - không quét cuối tuần;
  - dừng khi nhận ra ngày lễ;
  - thử lại sau lỗi, chuyển đỏ sau 3 lỗi;
  - quét ngay khi máy thức dậy;
  - không bao giờ gọi với `review=True`.
- **`scan.py`:** ghi điểm giá; các test hiện có vẫn qua.
- **API:** dùng `TestClient`. Kiểm tra:
  - mọi route chỉ nhận `GET`;
  - không có route ghi;
  - SSE đẩy dữ liệu sau một lần quét giả;
  - lệnh `ui` không cho đổi host.

### Frontend (Vitest)
- Định dạng số kiểu Việt Nam, màu lãi lỗ, nhãn `live`/`close`, nhãn "cũ".
- Mỗi màn hiển thị đúng với dữ liệu mẫu, kể cả khi thiếu dữ liệu.

### Chạy thật
1. `tradingagents ui` với `results_dir` tạm. TCBS thật nhưng chỉ đọc.
2. Chụp màn hình bằng Chrome, đối chiếu số với `tradingagents portfolio`.
3. Chạy một lần trong phiên và một lần ngoài phiên.

### Khi nào coi là xong
- Toàn bộ test qua; ruff không có lỗi mới.
- Đã chạy thật cả hai lần (trong và ngoài phiên).
- Đã cập nhật `HUONG_DAN.md`, `CLAUDE.md` và code graph.

## 8. Còn mở
- Biểu phí TCBS thật của bạn. Hiện mặc định 0,15%; nếu khác thì đổi trong cấu hình `guard`.
- Dư nợ margin không có trong API: chỉ ghi chú trên màn, không tính vào lãi lỗ.
- Mã đã bán hết trong ngày không còn trong bảng, nên lãi lỗ hôm nay của lệnh bán đó chưa được tính. Mã bán một phần vẫn được tính đúng.
