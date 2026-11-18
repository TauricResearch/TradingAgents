# Dự án G: thiết kế lại UX giao diện web

## Ý đồ

Giao diện hiện tại có 6 tab tách rời (Tổng quan, Tài khoản, Cảnh báo, Báo cáo,
Backtest, Trạng thái), mỗi tab một việc nhỏ. Người dùng phải nhảy tab liên tục
trong workflow hàng ngày: bấm Morning ở Trạng thái → xong chuyển sang Báo cáo →
xem xong quay về Tổng quan. TCBS hết hạn phải quay terminal đăng nhập lại.

Redesign gộp 6 tab thành 3 màn theo workflow, thêm đăng nhập TCBS ngay trên UI,
và status bar cố định.

## Mục tiêu

1. **Dashboard** — màn mặc định, tập trung vào danh mục: mã đang cầm, giá hiện
   tại vs mục tiêu/stop, lãi lỗ, cảnh báo, thị trường. Tài khoản tổng quan
   dồn thành 1 hàng ô nhỏ, không cần tab riêng.
2. **Điều khiển** — chạy lệnh + streaming log + đọc report + research mã, tất
   cả trên 1 màn. Report hiện ngay sau khi chạy, không chuyển tab.
3. **Đăng nhập TCBS bằng OTP** — TCBS hết hạn → banner đỏ với ô OTP ngay trên
   màn Điều khiển, không cần quay terminal.
4. **Status bar** — TCBS expiry, scan loop, DocGraph, collect — cố định cuối mỗi
   màn, thay tab Trạng thái.
5. **Backtest** — giữ nguyên.

## Không mục tiêu

- Thay đổi breaking backend API (xóa/đổi field): `/api/overview`, `/api/account`,
  `/api/status`, `/api/chart/*`, `/api/replay/*` giữ nguyên schema hiện tại.
  Thêm field mới vào response (backward-compatible) thì được. Chỉ thêm route
  mới cho login.
- Redesign Backtest/Replay — giữ nguyên component `Replay.tsx`.
- Redesign Chart — giữ nguyên component `Chart.tsx`, vẫn mở bằng `#/chart/SYM`.
- Responsive/mobile — UI chạy trên desktop (127.0.0.1), viewport tối thiểu 1200px.
- Dark/light mode toggle — giữ dark mặc định.

## Anti-goal

- Login form lưu mật khẩu hay API key trên browser (localStorage, cookie).
  Chỉ gửi 1 lần đến backend, backend gọi TCBS API.

## Thiết kế chi tiết

### Cấu trúc tab mới

```
TradingAgents   [Dashboard]   [Điều khiển]   [Backtest]
```

- `#/` → Dashboard (default)
- `#/control` → Điều khiển
- `#/replay` → Backtest (giữ hash cũ)
- `#/chart/SYM` → Chart (không tab, giữ nguyên)

Các hash cũ (`#/account`, `#/alerts`, `#/reports`, `#/status`) redirect về
`#/` hoặc `#/control` tương ứng.

### Màn Dashboard (`#/`)

Gộp: Overview + Account + Alerts hiện tại.

**Layout từ trên xuống:**

1. **Banner hệ thống** (conditional, giữ logic `Banners` hiện tại):
   - TCBS hết hạn → "⚠ TCBS hết hạn" + link "Đăng nhập →" nhảy sang `#/control`
   - Scan lỗi, dữ liệu cũ, v.v.

2. **Hàng tổng quan** (4 ô card):
   - Tổng tài sản (CP + tiền)
   - Lãi/lỗ chưa chốt (số + %)
   - Hôm nay (so với đóng cửa hôm qua)
   - Kế hoạch (stance, exposure %, triggers)
   
   Dữ liệu: lấy từ `data.account` và `data.plan` của `/api/overview`.

3. **Bảng danh mục** — phần lớn nhất của màn:

   | Mã | Giá | Hôm nay | Lãi/lỗ | % | Tỷ trọng | Mục tiêu hôm nay |
   |---|---|---|---|---|---|---|
   | TCB | 25,350 | -1.2% | +3.8tr | +7.1% | 32% | Giữ · cắt lỗ 23,500 |
   | MBB (kế hoạch) | 18,900 | +1.1% | — | — | — | Mua đợt 1 · 18,500–19,000 |

   Dữ liệu:
   - Từ `data.tiles` (symbol, price, ref, stop, zone, held, cost, weight, kind).
   - Cột "Hôm nay": `price/ref - 1`.
   - Cột "Lãi/lỗ": từ `/api/account` rows (unrealized).
   - Cột "Mục tiêu hôm nay": tổng hợp từ tile fields. **Mở rộng Tile** thêm
     3 field (backward-compatible):
     - `action: str | null` — pick action từ ranking: `"buy"`, `"add"`,
       `"hold"`, `"trim"`, hoặc `null` nếu chưa rank.
     - `buy_on: str | null` — tranche: `"1"`, `"2"`, `null`.
     - `entry_zone: [number, number] | null` — vùng mua từ pick (có thể
       trùng `zone`, nhưng `zone` là từ scan alert, `entry_zone` là từ pick).
     Backend `views.py` đọc thêm pick từ ranking khi build tile. Frontend
     dựng cột: held → "Giữ" / "Trim", !held + action=buy → "Mua đợt {buy_on}",
     kèm stop và entry_zone nếu có.
   - Mã trong kế hoạch (held=false) hiện riêng, chữ mờ hơn.
   - Bấm mã → `#/chart/SYM`.

   Để đơn giản, cột "Lãi/lỗ" và "Tỷ trọng" lấy từ overview tiles (đã có
   `weight`, `cost`, `price`). Lãi/lỗ tính = `(price - cost) × shares` nhưng
   tiles không có `shares`; dùng overview `account.unrealized` chia theo weight
   là ước lượng. Hoặc: fetch `/api/account` một lần khi mount Dashboard để có
   rows detail. **Chọn cách 2**: Dashboard fetch cả `/api/overview` (SSE) lẫn
   `/api/account` (GET một lần + refresh 120s), merge.

4. **2 cột dưới bảng**:
   - Trái: Cảnh báo (từ `data.alerts`). Badge action/watch/info. Bấm alert có
     symbol → `#/chart/SYM`.
   - Phải: Thị trường (từ `data.indices` + `data.world` + `data.breadth`).

5. **"Giả sử giá thay đổi"**: bỏ tab Account riêng. Khi bấm vào một hàng
   trong bảng danh mục, mở modal/drawer với slider giả sử cho mã đó. Hoặc
   đơn giản hơn: bỏ hẳn giả sử khỏi Dashboard, giữ Account component cũ ở
   route ẩn `#/account` cho ai cần. **Chọn: bỏ giả sử khỏi Dashboard, giữ
   `#/account` vẫn hoạt động nhưng không hiện tab.**

### Màn Điều khiển (`#/control`)

Gộp: Status + Reports + phần run từ Status.

**Layout từ trên xuống:**

1. **Banner TCBS login** (conditional):
   - Khi TCBS hết hạn: banner đỏ inline, bên trong có ô Smart OTP (6 số) +
     nút "Đăng nhập".
   - API key: không hiện trên form. Backend đọc từ `TCBS_API_KEY` env var
     hoặc từ auth file. Nếu không có → banner báo "Cần API key: đặt biến
     `TCBS_API_KEY` hoặc chạy `tradingagents login tcbs` lần đầu trên terminal."
   - Đang đăng nhập: nút disable, spinner.
   - Thành công: banner xanh rồi biến mất sau 5s.
   - Lỗi: báo ngay trên banner (sai OTP, v.v.).

2. **Hàng nút lệnh**:
   - Morning, Evening, Collect (giữ confirm dialog).
   - Separator | Research input (mã) + nút Research.
   - Morning/Evening disable khi TCBS hết hạn. Collect và Research vẫn dùng được.
   - Khi đang chạy: tất cả disable + label "⏳ Đang chạy {command}…"

3. **Khu vực chính 2 cột** (giống mockup):
   - **Trái (rộng)**: streaming log khi đang chạy → report content khi xong.
     - Log: `<pre>` auto-scroll, poll `/api/run/log` mỗi 1s.
     - Xong: report render markdown (dùng `marked`). Link "▸ Xem log" thu gọn.
     - Idle: placeholder "Sẵn sàng."
   - **Phải (hẹp ~280px)**: danh sách report.
     - Filter chips: Tất cả / Morning / Evening / Ranking / Research.
     - Mỗi item: type badge + date + ticker/basket.
     - Bấm item → nội dung hiện bên trái.
     - Report mới nhất sau run: tự highlight + auto-select.

4. **Backend route mới cho login**:
   - `POST /api/login/tcbs` body `{"otp": "123456"}`.
   - Backend: đọc API key từ `os.environ.get("TCBS_API_KEY")` hoặc từ
     `tcbs._read_auth().get("api_key")` (nếu đã lưu từ CLI login trước).
     Nếu không có api_key → 400 `{"detail": "Cần API key..."}`.
   - Gọi `tcbs.sign_in(api_key, otp)`.
   - Trả 200 `{"ok": true, "expires_at": "..."}` hoặc 401/500 `{"detail": "..."}`.
   - Lưu ý: `sign_in` đã ghi token vào `AUTH_FILE`, nên scan loop và các
     lệnh sau sẽ dùng token mới tự động.
   - API key: CLI `_login_tcbs` hỏi API key mỗi lần. Nhưng API key là
     long-lived (expire theo quý). Để UI chỉ cần OTP: khi CLI login, lưu
     api_key vào auth file luôn. Khi UI login, đọc api_key từ auth file.
     Nếu chưa có (chưa login CLI lần nào) → 400 yêu cầu login CLI lần đầu.

   **Thay đổi `tcbs.sign_in`**: sau khi login thành công, lưu thêm
   `"api_key": api_key` vào record (auth file). Thêm hàm `stored_api_key()`
   đọc từ auth file.

   **Thay đổi `tcbs._read_auth`**: không đổi, auth file đã là dict tự do.

5. **Frontend route check**: `GET /api/login/tcbs/ready` → trả
   `{"has_api_key": true/false}`. Dashboard và Điều khiển dùng để quyết
   định hiện ô OTP hay báo cần login CLI.

### Status bar

Cố định cuối mỗi màn (Dashboard, Điều khiển, Backtest).

Dữ liệu: fetch `/api/status` mỗi 30s (giống Status component hiện tại).

Hiển thị 1 dòng:
- TCBS: "còn X giờ" (xanh) / "hết hạn" (đỏ, bấm được → `#/control`)
- Quét: "mỗi 2 phút · lần cuối HH:MM" / "tạm dừng" / "lỗi"
- DocGraph: "✓" / "chưa cấu hình"
- Collect: "DD/MM lúc HH:MM" / "chưa chạy"

### Xóa components cũ

- `Alerts.tsx`: xóa component standalone. Inline vào Dashboard.
- `Account.tsx`: giữ route `#/account` ẩn (không hiện tab) cho ai muốn.
- `Status.tsx`: xóa component standalone. Logic run/log/research chuyển vào
  Điều khiển. Logic status bar chuyển vào component StatusBar mới.
- `Reports.tsx`: xóa component standalone. Inline vào Điều khiển.
- `Overview.tsx`: thay bằng Dashboard mới.

### Dữ liệu và API

| Component | API | Cách dùng |
|---|---|---|
| Dashboard: tổng quan + tiles + alerts | SSE `/api/events` → `overview` | Giữ nguyên `useOverview` |
| Dashboard: bảng danh mục (lãi lỗ detail) | GET `/api/account` | Fetch mount + 120s |
| Điều khiển: run | GET/POST `/api/run/*` | Giữ nguyên |
| Điều khiển: log | GET `/api/run/log` | Giữ nguyên |
| Điều khiển: reports | GET `/api/reports/*` | Giữ nguyên |
| Điều khiển: login | POST `/api/login/tcbs` (mới) | Chỉ khi submit OTP |
| Điều khiển: login ready | GET `/api/login/tcbs/ready` (mới) | Fetch mount |
| Status bar | GET `/api/status` | Fetch 30s |
| Backtest | GET/POST `/api/replay/*` | Giữ nguyên |

### Thay đổi backend

1. **`tcbs.py`**: `sign_in` lưu thêm `api_key` vào record. Thêm
   `stored_api_key()` → `str | None`.
2. **`app.py`**: thêm `POST /api/login/tcbs`, `GET /api/login/tcbs/ready`.
3. **`views.py`**: mở rộng tile builder, đọc pick từ ranking, thêm `action`,
   `buy_on`, `entry_zone` vào mỗi tile (backward-compatible, null khi chưa rank).
4. Các route hiện có: schema không đổi (chỉ thêm field mới vào response).

### Thay đổi frontend

1. **`App.tsx`**: 3 tab (Dashboard, Điều khiển, Backtest). Hash cũ redirect.
2. **`Dashboard.tsx`** (mới): gộp overview + account rows + alerts.
3. **`Control.tsx`** (mới): gộp run buttons + log + reports + TCBS login.
4. **`StatusBar.tsx`** (mới): dòng status cuối mỗi màn.
5. **`api.ts`**: thêm `postLogin(otp)`, `getLoginReady()`.
6. **`styles.css`**: CSS mới cho layout 3-tab, bảng danh mục, status bar.
7. Xóa/refactor: `Overview.tsx` → `Dashboard.tsx`, `Status.tsx` → parts of
   `Control.tsx` + `StatusBar.tsx`, `Reports.tsx` → inline in `Control.tsx`.

### Files mới và sửa

| File | Hành động |
|---|---|
| `tradingagents/dataflows/vendors/tcbs.py` | Sửa: `sign_in` lưu api_key, thêm `stored_api_key()` |
| `tradingagents/ui/views.py` | Sửa: tile thêm action/buy_on/entry_zone từ ranking |
| `tradingagents/ui/app.py` | Sửa: thêm 2 route login |
| `ui/src/App.tsx` | Sửa: 3 tab, redirect hash cũ |
| `ui/src/Dashboard.tsx` | Mới |
| `ui/src/Control.tsx` | Mới |
| `ui/src/StatusBar.tsx` | Mới |
| `ui/src/api.ts` | Sửa: thêm login API |
| `ui/src/styles.css` | Sửa: layout mới |
| `ui/src/Overview.tsx` | Xóa (thay bằng Dashboard.tsx) |
| `ui/src/Status.tsx` | Xóa (logic chuyển vào Control + StatusBar) |
| `ui/src/Reports.tsx` | Xóa (inline vào Control) |
| `ui/src/Alerts.tsx` | Xóa (inline vào Dashboard) |
| Tests tương ứng | Sửa/mới |

## Ràng buộc

- UI chỉ chạy trên `127.0.0.1:8700` — không expose ra ngoài.
- Mật khẩu và API key không bao giờ lưu trên browser.
- OTP gửi qua POST body, không qua URL parameter.
- `sign_in` đã có rate limit tự nhiên (TCBS OTP timeout).
- Giữ tương thích ngược: `/api/overview`, `/api/account`, `/api/status`,
  `/api/chart/*`, `/api/replay/*`, `/api/run/*`, `/api/reports/*` không đổi.
- Tests không reach network, dùng fakes.
