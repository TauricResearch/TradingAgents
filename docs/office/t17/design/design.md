# t17: thiết kế "Văn phòng AI"

Nguồn: `docs/office/t17/requirements.md` (AC-1…AC-28), ảnh `design/input/01.jpg`, UI hiện có trong `ui/src/`
(`styles.css`, `App.tsx`, `StatusBar.tsx`, `Dashboard.tsx`, `format.ts`).

Từ ảnh, tôi chỉ lấy bố cục và tông màu: sidebar có nhóm, thanh trên cùng, một "tháp điều hành" ở giữa, các phòng có
nhãn cam-vàng xếp quanh nó, ô "Cần chú ý" và dải tin chạy ở cuối. Tôi không lấy ảnh 3D, nhân vật, tên thương hiệu,
mục sidebar không có trong hệ thống hay nút "Duyệt" (đúng Scope). Các phòng là thẻ HTML/CSS.

Nhãn hiển thị bằng tiếng Việt, viết đúng như trong tài liệu này. Mọi chuỗi trong `"…"` là chữ chính xác.

---

## 1. Màn hình và luồng

| # | Màn / trạng thái | Cách tới |
|---|---|---|
| S1 | **Khung ứng dụng** (sidebar + thanh trên cùng + nội dung + StatusBar) | Luôn có, bao mọi màn |
| S2 | **Văn phòng AI** `#/office` | Hash rỗng, `#/office`, hash không nhận ra, mục sidebar "Văn phòng AI" |
| S3 | Dashboard `#/`, Điều khiển `#/control`, Backtest `#/replay`, Tài khoản `#/account`, Chart `#/chart/<SYM>` | Mục sidebar, ô tìm trang, bấm thẻ phòng / mục Cần chú ý / mục Đang diễn ra |
| S4 | **Gợi ý tìm trang** (danh sách xổ xuống dưới ô tìm) | Gõ vào ô tìm, hoặc Ctrl+K / ⌘K rồi gõ |
| S5 | **Menu ngăn kéo** (màn < 900px) | Nút "☰" ở thanh trên cùng |

Luồng:

- Mở `http://127.0.0.1:…/` không có hash → S2. `#/` → Dashboard (giữ nguyên). Chuyển hướng cũ giữ nguyên
  (`#/status`→`#/control`, `#/alerts`→`#/`, `#/reports`→`#/control`).
- Trên S2, mọi thứ bấm được đều là đường dẫn hash: thẻ phòng → `room.href`; mục Cần chú ý → `item.href`; mục
  Đang diễn ra → `item.href`. Không có nút nào chạy lệnh hay đặt lệnh: muốn chạy thì sang Điều khiển.
- Ô tìm trang: gõ → S4 → Enter/bấm → đổi hash, xóa ô, đóng S4.
- Nút giao diện: Tối → Sáng → Theo hệ thống → Tối (ở lại màn hiện tại).

## 2. Bố cục và thành phần

### 2.1 Khung ứng dụng (`App.tsx`)

```
┌────────────┬──────────────────────────────────────────────────────────────┐
│ TradingAg… │ [🔍 Tìm trang… (Ctrl+K)        ]   LLM: anthropic  ◐ Tối  127.0.0.1 · trên máy này │  ← .topbar 48px
│            ├──────────────────────────────────────────────────────────────┤
│ TỔNG QUAN  │                                                              │
│ ▌Văn phòng │   <màn hiện tại>                                             │
│  Dashboard │                                                              │
│ GIAO DỊCH  │                                                              │
│  Điều khiển│                                                              │
│  Backtest  │                                                              │
│  Tài khoản │   ─ StatusBar ─                                              │
└────────────┴──────────────────────────────────────────────────────────────┘
```

- `.shell`: CSS grid `grid-template-columns: 220px minmax(0,1fr)`, `min-height: 100vh`. Bỏ `.nav` cũ;
  `.app` không còn `max-width` ở khung, mà `max-width: 1400px` chuyển sang `.content`
  (`padding: 16px 16px 32px`), để các màn cũ giữ độ rộng như trước.
- **Sidebar** `<aside class="sidebar">` chứa `<nav aria-label="Điều hướng chính">`:
  - Tiêu đề `<div class="brand">TradingAgents</div>` (16px, đậm 700, `padding: 14px 16px`). Không có logo.
  - Nhãn nhóm `<div class="nav-group">` dùng kiểu `.label` hiện có (11px, in hoa, `--muted`, `letter-spacing:.04em`):
    "TỔNG QUAN", "GIAO DỊCH".
  - Mục `<a class="nav-item">`: cao 36px, `padding: 0 16px`, `border-radius: 6px`, `margin: 0 8px`, chữ `--text` 14px.
    Rê chuột: nền `--panel-2`. Mục hiện tại: class `on`, `aria-current="page"`, nền `--accent-bg`, chữ `--accent`,
    đậm 600, vạch trái 3px `--accent`. Thứ tự: "Văn phòng AI" `#/office`, "Dashboard" `#/`, "Điều khiển" `#/control`,
    "Backtest" `#/replay`, "Tài khoản" `#/account`. Ở `#/chart/<SYM>` không mục nào `on`.
  - Nền sidebar `--panel`, viền phải 1px `--line`. Sidebar `position: sticky; top: 0; height: 100vh; overflow-y: auto`.
- **Thanh trên cùng** `<header class="topbar">`: cao 48px, `display:flex; align-items:center; gap:12px;
  padding: 0 16px`, nền `--panel`, viền dưới `--line`, `position: sticky; top: 0; z-index: 10`.
  Từ trái sang phải:
  1. (chỉ < 900px) nút menu `.icon-btn` "☰".
  2. Ô tìm trang `.search` (`flex: 0 1 360px`, `min-width: 0`), xem 2.3.
  3. Khoảng giãn (`margin-left: auto` cho cụm phải).
  4. Nhãn LLM `.pill`: `LLM: <provider>`, xem 2.4.
  5. Nút giao diện `.icon-btn`: chữ "◐ Tối" / "◐ Sáng" / "◐ Theo hệ thống".
  6. Nhãn máy chủ `.muted`: `host` từ `/api/office` ("127.0.0.1 · trên máy này"). Chưa tải được thì không hiện gì.
- `.pill`: `border: 1px solid var(--accent); color: var(--accent); border-radius: 12px; padding: 2px 10px;
  font-size: 12px; font-weight: 600`. `.icon-btn`: giống nút `.replay-controls button` hiện có (viền `--line`,
  `border-radius: 6px`, `padding: 4px 10px`, 13px).
- `StatusBar` hiện có đặt ở cuối `.content`, không đổi gì bên trong.

### 2.2 Biến màu và giao diện

Đổi khối biến ở đầu `styles.css` thành ba khối, giữ nguyên tên biến cũ và thêm biến mới:

| Biến | Tối (`[data-theme="dark"]`, mặc định) | Sáng (`[data-theme="light"]`) |
|---|---|---|
| `--bg` | `#121110` | `#f7f7f5` (như cũ) |
| `--panel` | `#1c1a17` | `#ffffff` |
| `--panel-2` (mới, nền thẻ phòng / hover) | `#24211c` | `#f1efe9` |
| `--text` | `#efe9df` | `#1d1d1b` |
| `--muted` | `#a39a8c` | `#6b6b66` |
| `--line` | `#3a342b` | `#e2e1dc` |
| `--accent` (mới, cam-vàng) | `#f0a640` | `#9a5a00` |
| `--accent-bg` (mới) | `#3a2a12` | `#fdf3e1` |
| `--info` (mới, "Đang chạy") | `#6cb4ff` | `#1f63b0` |
| `--up` / `--down` / `--warn` | `#4cc27f` / `#ef6b6b` / `#e2a64a` | như cũ |
| `--bad-bg` / `--warn-bg` | `#3a1f1f` / `#3a2f1c` | như cũ |

- `:root:not([data-theme])` dùng bộ Sáng, và trong `@media (prefers-color-scheme: dark)` dùng bộ Tối. Đây là
  chế độ "Theo hệ thống".
- `[data-theme="dark"] { color-scheme: dark }`, `[data-theme="light"] { color-scheme: light }`.
- Để không chớp màu sai khi tải trang: `index.html` có một script nhỏ trong `<head>` đọc `localStorage["theme"]` và đặt
  `data-theme` trước khi React chạy (giá trị lạ hoặc thiếu → `dark`; `system` → bỏ thuộc tính). Nút giao diện dùng cùng
  quy tắc. Giá trị lưu: `"dark"`, `"light"`, `"system"`.

### 2.3 Ô tìm trang (thành phần mới `PageSearch`)

Chưa có gì trong repo làm được việc này, nên đây là thành phần mới.

- `<div class="search" role="combobox">`, theo mẫu combobox ARIA 1.2: `<input type="search">` có
  `aria-label="Tìm trang"`, `aria-autocomplete="list"`, `aria-expanded`, `aria-controls="search-list"`,
  `aria-activedescendant`; placeholder `"Tìm trang… (Ctrl+K)"` (trên macOS vẫn dùng chữ này cho khớp AC-13; phím
  ⌘K vẫn được nhận). Có biểu tượng "🔍" `aria-hidden` ở đầu.
- Kiểu ô: nền `--bg`, viền `--line`, `border-radius: 6px`, cao 32px, chữ 13px. Focus: viền `--accent` +
  `outline: 2px solid var(--accent); outline-offset: 1px`.
- Danh sách `<ul id="search-list" role="listbox" class="search-list">` ngay dưới ô, cùng độ rộng, nền `--panel`,
  viền `--line`, bóng `0 4px 16px #0006`, `max-height: 320px; overflow-y: auto`. Mỗi gợi ý
  `<li role="option" id="search-opt-<i>">`: cao 32px, `padding: 0 10px`; gợi ý đang chọn có `aria-selected="true"`,
  nền `--accent-bg`, chữ `--accent`. Gợi ý trang ghi nhãn mục sidebar kèm nhóm mờ bên phải
  (`"Điều khiển"` + `.muted` `"Giao dịch"`); gợi ý chart ghi `"Chart TCB"` + `.muted` `"Biểu đồ"`.
- Khớp: bỏ dấu (NFD, bỏ ký tự kết hợp, `đ`→`d`) và chữ thường cả hai bên; nhãn chứa chuỗi đó thì khớp. Gợi ý trang
  đứng trước, gợi ý `"Chart <CHUỖI IN HOA>"` đứng cuối, chỉ khi chuỗi đã cắt khoảng trắng khớp `^[A-Za-z0-9]{2,5}$`.
- Phím: Ctrl+K / ⌘K ở bất kỳ đâu → `preventDefault`, focus ô và chọn hết chữ trong ô. ↓/↑ chuyển gợi ý đang chọn
  (vòng lại). Enter → mở gợi ý đang chọn (mặc định là gợi ý đầu). Escape → xóa ô, đóng danh sách, focus vẫn ở ô.
  Bấm chuột vào gợi ý → mở nó. Mất focus (blur ra ngoài) → đóng danh sách, giữ chữ.
- Sau khi mở một gợi ý: đổi `location.hash`, xóa ô, đóng danh sách, bỏ focus khỏi ô.
- Chuỗi rỗng hoặc chỉ khoảng trắng: không hiện danh sách. Không khớp gì: danh sách chỉ có dòng
  `<li class="search-empty" role="option" aria-disabled="true">Không tìm thấy</li>`, Enter không làm gì.

### 2.4 Nhãn LLM và máy chủ (thành phần mới `TopbarInfo`)

- Tự tải `/api/office` một lần khi khung mở, rồi mỗi 60 giây khi tab đang hiển thị (giống `StatusBar`). Lỗi thì
  không có banner, chỉ hiện fallback.
- Chữ: `LLM: <llm.provider>`; lỗi hoặc `provider == null` → `LLM: —`. `title` và `aria-label`:
  `"Mô hình LLM — sâu: <deep>, nhanh: <quick>"` (giá trị thiếu là `—`). Khi không tải được, `title` là
  `"Chưa đọc được cấu hình LLM"`.
- Nhãn này chỉ để xem, không bấm được (`<span>`).

### 2.5 Màn Văn phòng AI (`ui/src/Office.tsx`: `OfficeView` thuần + `Office` tải dữ liệu)

Tiêu đề màn: hàng `.office-head` gồm `<h1 class="office-title">Văn phòng AI</h1>` (18px, 600) và `.muted`
`"Cập nhật lúc HH:MM · ngày DD/MM"` lấy từ `now` (dùng `stamp(now)` của `format.ts`, ra "13:44 ngày 09/11", ghi
`"Cập nhật lúc 13:44 ngày 09/11"`).

Bố cục ≥ 1200px (`.office` là grid 3 cột `repeat(3, minmax(0,1fr))`, `gap: 12px`):

```
┌──────────────────┬────────────────────────┬──────────────────┐
│  Cần chú ý (2)   │ TRUNG TÂM ĐIỀU HÀNH AI │  Agent  1/7 chạy │   hàng 1
│  • TCBS hết hạn  │  Agent đang chạy 1/7   │  ● Quét giá  …   │
│  • VNINDEX …     │  Cần chú ý 2 · Cảnh báo│  ● Báo cáo sáng… │
│                  │  5 · Báo cáo 3         │  …               │
├──────────────────┼────────────────────────┼──────────────────┤
│ Phòng Thị trường │ Phòng Chiến lược       │ Phòng Phân tích  │   hàng 2
├──────────────────┼────────────────────────┼──────────────────┤
│ Phòng Giao dịch  │ Phòng Rủi ro           │ Phòng Tài khoản  │   hàng 3
├──────────────────┴────────────────────────┴──────────────────┤
│ ĐANG DIỄN RA  09:15 · … │ 09:02 · … │ …            [⏸]       │   hàng 4, kéo hết 3 cột
└───────────────────────────────────────────────────────────────┘
```

Đặt chỗ bằng `grid-area`: `attention` | `tower` | `agents` / phòng theo thứ tự `rooms` / `activity` kéo 3 cột. Sáu
phòng xếp như mặt bằng: hàng trên là ba phòng "nghĩ" (Thị trường, Chiến lược, Phân tích), hàng dưới là ba phòng "làm"
(Giao dịch, Rủi ro, Tài khoản), đúng thứ tự AC-2.

**Trung tâm điều hành** `<section class="tower" aria-labelledby="tower-h">`:
- Nền `--panel`, viền 2px `--accent`, `border-radius: 10px`, `padding: 14px 16px`, bóng
  `0 0 0 4px var(--accent-bg)` (một viền sáng tĩnh, không có hiệu ứng chuyển động).
- Nhãn trên `<h2 id="tower-h" class="room-tag">Trung tâm điều hành AI</h2>`, căn giữa.
- Lưới 2×2 `.tower-stats` gồm các ô `.panel` thu nhỏ (nền `--panel-2`), mỗi ô có `.label` + `.big`:
  "Agent đang chạy" → `x/7` (`agents_running/agents_total`); "Cần chú ý" → `attention` (> 0 thì số có màu `--down`);
  "Cảnh báo hôm nay" → `alerts`; "Báo cáo hôm nay" → `reports_today`.
- Dòng chạy lệnh dưới lưới: khi `tower.run?.status === "running"`, hiện chấm `--info` + `"Đang chạy: <command> từ
  <stamp(started_at)>"`, ví dụ `"Đang chạy: morning từ 08:30 ngày 29/11"`. Khi không chạy thì không có dòng này (không có
  chữ thay thế, để màn gọn).

**Danh sách agent** `<section class="agents panel" aria-labelledby="agents-h">`:
- Đầu: `<h2 id="agents-h" class="room-tag">Agent</h2>` + `.muted` `"x/7 đang chạy"`.
- `<ul class="agent-list">`, mỗi agent một `<li class="agent state-<state>" title="<detail>">` (không có `title` khi
  `detail == null`): chấm 8px `.dot` (`aria-hidden`) + `name` (flex 1, cắt bằng ellipsis) + nhãn trạng thái `.state`
  (12px, 600, căn phải).
- Màu theo class: `state-ready` → `--up` "Sẵn sàng"; `state-running` → `--info` "Đang chạy"; `state-blocked` →
  `--down` "Bị chặn"; `state-off` → `--muted` "Tắt" (cả dòng mờ: tên cũng `--muted`). Màu luôn đi kèm chữ.
- `blocked` có `detail` thì hiện thêm một dòng `.muted` dưới tên, một dòng, ellipsis (ví dụ thông báo lỗi), để không
  phải rê chuột mới thấy lý do.
- Tên do backend gửi. Đề xuất (AC-4 chỉ chốt hai tên): `scan` "Quét giá", `morning` "Báo cáo sáng", `evening`
  "Báo cáo chiều", `collect` "Thu thập dữ liệu", `research` "Phân tích mã", `tcbs` "Đăng nhập TCBS",
  `docgraph` "DocGraph".

**Thẻ phòng** `<a class="room" href="<href>">` (một thẻ `<a>` thật, nên Enter và bấm chuột đều mở `href`, không cần JS):
- Nền `--panel-2`, viền 1px `--line`, `border-radius: 10px`, `padding: 28px 14px 12px`, `position: relative`,
  `min-height: 132px`, chữ `--text`, không gạch chân.
- Nhãn phòng `<h3 class="room-tag">` đè lên mép trên (`position:absolute; top:-10px; left:12px`): nền `--accent-bg`,
  viền 1px `--accent`, chữ `--accent` 12px đậm 700, `border-radius: 6px`, `padding: 2px 10px`. Đây là "nhãn cam-vàng"
  của ảnh. (Nên `.office` cần `row-gap` ≥ 20px để nhãn không đè lên thẻ phía trên.)
- Các số liệu: `<dl class="metrics">` grid 2 cột `1fr auto`; `<dt>` `--muted` 13px; `<dd>` 14px 600 `tabular-nums`,
  căn phải.
- `note` (nếu có): `<p class="room-note">` 12px `--warn`, `overflow-wrap: anywhere`.
- Rê chuột / focus: viền `--accent`, nền `--panel`; focus thêm `outline: 2px solid var(--accent); outline-offset: 2px`.
- Mũi tên `"→"` `.muted` `aria-hidden` ở góc dưới phải.

Định dạng giá trị (theo `room.id` + `label`, vì `metrics` không có kiểu):

| Phòng · nhãn | Hiển thị |
|---|---|
| market · VNINDEX, VN30 | `pct(v)` với class `pctTone(v)` |
| market · Tăng/giảm | chuỗi như backend gửi, ví dụ `"212/158"` |
| strategy · Quan điểm | chuỗi |
| strategy · Tỷ trọng CP, Mục tiêu | `` `${v}%` ``, như Dashboard đang hiện `exposure_pct` (giá trị đã là phần trăm: 60 nghĩa là 60%; xem ghi chú ở cuối) |
| strategy · Xếp hạng ngày | `stamp(v)` → `"28/11"` |
| strategy · Tín hiệu xếp lại; analysts, trading, risk (số đếm) | số nguyên; `risk · Cảnh báo hành động` > 0 có màu `--down` |
| risk · Khóa lệnh (KILL) | `true` → `"Bật"` màu `--down` đậm; `false` → `"Tắt"` `--muted` |
| account · Tổng tài sản | `vnd(v)` |
| account · Lãi/lỗ chưa chốt, Hôm nay | `signed(v)` với class `tone(v)` |
| mọi `null` | `"—"` (`--muted`) |

**Cần chú ý** `<section class="attention panel" aria-labelledby="att-h">`:
- Đầu: `<h2 id="att-h" class="room-tag">Cần chú ý</h2>`, kèm số `(n)` khi n > 0.
- `<ul>`, mỗi mục `<li><a class="att att-bad|att-warn" href>`: dải trái 3px (`--down` cho bad, `--warn` cho warn),
  nền `--bad-bg` / `--warn-bg`, chữ `--text`, `padding: 6px 10px`, `border-radius: 6px`, gap 6px, có ký hiệu
  `aria-hidden` "!" (bad) hoặc "•" (warn), và chữ ẩn cho trình đọc màn hình `"Nghiêm trọng: "` / `"Lưu ý: "` đứng trước.
- Danh sách `max-height: 260px; overflow-y: auto`.
- Rỗng: `<p class="muted att-empty">✓ Không có gì cần chú ý</p>` (dấu ✓ màu `--up`, `aria-hidden`).
- Chữ của từng mục do backend gửi. Đề xuất cách viết, cho khớp các banner của Dashboard: `"Phiên TCBS đã hết hạn —
  đăng nhập lại"`, `"Quét lỗi 3 lần liên tiếp: <lỗi>"`, `"KILL đang bật — không mua mới"`, `"Lệnh morning lỗi: <lỗi>"`,
  `"Không đọc được tài khoản (<lỗi>)"`, `"Số liệu cũ: lần quét thành công cuối lúc 10:42"`,
  `"<SYM>: <message của alert>"`.

**Đang diễn ra** `<section class="ticker" aria-labelledby="tick-h">`:
- Dải cao 36px, nền `--panel`, viền trên/dưới `--line`, `border-radius: 8px`, `overflow: hidden`.
- Bên trái là nhãn cố định `<h2 id="tick-h" class="ticker-tag">Đang diễn ra</h2>` (11px, in hoa, `--accent`, 700,
  chấm tròn `--down` nhỏ đứng trước như "live").
- Giữa: `<ul class="ticker-track">` các mục `<li>`; mỗi mục là `<a href>` (hoặc `<span>` khi không có `href`) dạng
  `HH:MM · text`: giờ `--muted` `tabular-nums`, chữ `--text`, các mục cách nhau bằng vạch dọc `--line`. Mỗi mục tối đa
  `48ch`, ellipsis, `title` là cả chữ. `HH:MM` lấy bằng regex `(\d{2}):(\d{2})` đầu tiên trong `at` (chấp nhận cả
  `"09:15"` và ISO).
- Chuyển động: khi có ≥ 4 mục, track được nhân đôi (bản sao `aria-hidden="true"`, link trong bản sao
  `tabIndex={-1}`) và chạy bằng `@keyframes ticker { to { transform: translateX(-50%) } }`, thời lượng
  `max(30s, số mục × 6s)`, `linear infinite`. Dừng (`animation-play-state: paused`) khi `:hover`, khi `:focus-within`,
  hoặc khi bấm nút dừng. Dưới 4 mục: không chạy, xếp tĩnh, cuộn ngang trong dải nếu tràn.
- Bên phải: nút `.icon-btn` `"⏸"` / `"▶"`, `aria-label` `"Tạm dừng dải tin"` / `"Chạy dải tin"`, `aria-pressed`.
  Nút này chỉ có khi dải đang chạy.
- `@media (prefers-reduced-motion: reduce)`: không có animation, không nhân đôi, không có nút dừng; track
  `overflow-x: auto` để cuộn tay.
- Rỗng: dải vẫn hiện, phần giữa là `.muted` `"Chưa có hoạt động hôm nay"`.

## 3. Các trạng thái

| Trạng thái | Hiển thị (chữ chính xác) |
|---|---|
| **Đang tải** (chưa có dữ liệu, chưa lỗi) | Trong `.content`: tiêu đề "Văn phòng AI" + `<p class="muted" role="status">Đang tải…</p>`. Không vẽ khung xương. |
| **Lỗi lần đầu** (chưa từng có dữ liệu) | Tiêu đề + `<div class="banner bad" role="alert">Không tải được văn phòng: <error>. Đang thử lại mỗi 10 giây.</div>`. Vẫn tải lại theo chu kỳ 10s; có dữ liệu thì banner biến mất. |
| **Lỗi lần sau** (đã có dữ liệu) | Giữ dữ liệu cũ, trên lưới hiện `<div class="banner" role="status">Số liệu có thể đã cũ — lần tải được cuối lúc HH:MM.</div>` (HH:MM là `now` của lần thành công cuối). Lần tải sau thành công thì banner mất. |
| **Thành công** | Như mục 2.5. |
| **Thiếu record** (hệ thống mới, chưa có gì) | Các phòng vẫn đủ 6 thẻ; số liệu `null` là "—", bộ đếm là "0"; Phòng Chiến lược có note "Chưa có kế hoạch". Agent: phần lớn "Tắt"/"Sẵn sàng". Cần chú ý: "✓ Không có gì cần chú ý". Đang diễn ra: "Chưa có hoạt động hôm nay". |
| **Đang chạy lệnh** | Agent tương ứng `state-running` "Đang chạy"; tower có dòng "Đang chạy: <command> từ …". |
| **Lệnh lỗi** | Agent "Bị chặn" + dòng lỗi mờ dưới tên; Cần chú ý có mục bad. |
| **KILL bật** | Phòng Rủi ro: "Khóa lệnh (KILL)" = "Bật" đỏ; Cần chú ý có mục bad. Agent không đổi trạng thái. |
| **Không bấm được** | Màn này không có nút nào bị vô hiệu hóa. Gợi ý "Không tìm thấy" có `aria-disabled="true"`, không chọn được. |
| **Chữ rất dài** | Tên agent: ellipsis một dòng, `title` là cả chữ. Dòng lỗi agent: một dòng ellipsis. `note` phòng và mục Cần chú ý: xuống dòng (`overflow-wrap: anywhere`). Giá trị số liệu dài (chuỗi stance): `dd` được xuống dòng, `max-width: 60%`. Mục dải tin: tối đa 48ch, ellipsis. |
| **Rất nhiều mục** | Cần chú ý (ví dụ 30 alert "action"): cuộn trong ô sau 260px, số `(30)` ở đầu ô và ở tower. Đang diễn ra: backend giới hạn 20. Agent cố định 7, phòng cố định 6. Gợi ý tìm: tối đa 6 mục sidebar + 1 chart, không cần cuộn. |
| **LLM** | Tải được: "LLM: anthropic". Lỗi/null: "LLM: —". |

## 4. Màn hẹp

Breakpoint có sẵn: 900px và 600px. Thêm 1200px cho màn Văn phòng.

- **≥ 1200px**: lưới 3 cột như trên.
- **900–1199px**: lưới 2 cột. Hàng 1: Cần chú ý kéo 2 cột. Hàng 2: Trung tâm điều hành | Agent. Rồi 6 phòng 2×3 theo
  thứ tự, rồi Đang diễn ra kéo 2 cột.
- **< 900px**:
  - `.shell` còn một cột. Sidebar thành ngăn kéo `position: fixed; inset: 0 auto 0 0; width: 260px;
    transform: translateX(-100%)`, có lớp phủ `.scrim` (`#0008`) phía sau khi mở. Mở: `translateX(0)`, chuyển động
    `transform .2s ease`, bỏ khi `prefers-reduced-motion`.
  - Nút `"☰"` ở đầu thanh trên cùng: `aria-label="Mở menu"`, `aria-expanded`, `aria-controls="sidebar"`. Trong ngăn kéo
    có nút `"✕"` `aria-label="Đóng menu"` cạnh tiêu đề.
  - Đóng khi: bấm một mục (chuyển màn rồi đóng), bấm lớp phủ, Escape, bấm "✕". Mở thì focus vào mục đang `on` (hoặc mục
    đầu); đóng thì focus về nút "☰". Khi mở, phần còn lại có `inert`.
  - Lưới Văn phòng một cột theo thứ tự: Cần chú ý, Trung tâm điều hành, Agent, 6 phòng, Đang diễn ra (dùng `order`).
- **< 600px**: thanh trên cùng ẩn nhãn máy chủ; nút giao diện chỉ còn "◐" (vẫn có `aria-label` đầy đủ); ô tìm
  `flex: 1 1 auto`; nhãn LLM giữ. Tower `.tower-stats` vẫn 2×2.
- **360px**: không có thanh cuộn ngang của trang: mọi con của grid dùng `minmax(0,1fr)` / `min-width: 0`, dải tin
  `overflow: hidden`, danh sách gợi ý `max-width: calc(100vw - 24px)`.

## 5. Trợ năng

- **Thứ tự tab**: liên kết "Bỏ qua tới nội dung" (`.sr-only`, hiện khi focus, tới `<main id="main">`) → (hẹp) "☰" →
  mục sidebar (rộng) → ô tìm → nút giao diện → nội dung màn. Trong Văn phòng: mục Cần chú ý → thẻ phòng theo thứ tự
  `rooms` → link dải tin → nút dừng dải tin → StatusBar. Tower và Agent không có gì để focus.
  Ở ≥ 1200px, sidebar đứng trước thanh trên cùng trong DOM.
- **Phím tắt**: Ctrl+K / ⌘K focus ô tìm (trong ô tìm, ↓ ↑ Enter Escape như 2.3); Escape đóng ngăn kéo menu.
- **Tên truy cập**: ô tìm "Tìm trang"; nút menu "Mở menu" / "Đóng menu"; nút giao diện
  `"Giao diện: Tối. Bấm để chuyển sang Sáng"` (và tương tự cho Sáng → Theo hệ thống, Theo hệ thống → Tối); nhãn LLM
  `"Mô hình LLM — sâu: …, nhanh: …"`; nút dải tin "Tạm dừng dải tin" / "Chạy dải tin"; mỗi thẻ phòng có tên là nội dung
  của nó (tên phòng + các dòng số liệu), và `aria-label` không được đặt đè, để trình đọc đọc cả số liệu.
  Vùng: `<aside>` + `<nav aria-label="Điều hướng chính">`, `<header>`, `<main id="main">`; mỗi ô của Văn phòng là một
  `<section>` có tên lấy từ `<h2>` của nó.
- **Thứ tự tiêu đề**: `h1` "Văn phòng AI" → `h2` Cần chú ý / Trung tâm điều hành AI / Agent / Đang diễn ra → `h3` tên
  phòng (trong một `<section aria-label="Các phòng">` không có tiêu đề hiện).
- **Trình đọc nghe khi có thay đổi**: tải định kỳ 10s **không** đọc lại số liệu (không có `aria-live` trên lưới). Chỉ đọc
  khi trạng thái tải đổi: "Đang tải…" (`role=status`), lỗi lần đầu (`role=alert`), "Số liệu có thể đã cũ…"
  (`role=status`). Ô tìm có vùng `aria-live="polite"` `.sr-only` đọc `"3 gợi ý"` / `"Không tìm thấy"` sau khi gõ.
  Nút giao diện đổi `aria-label` (trình đọc đọc tên mới khi focus vẫn ở nút).
- **Tương phản** (đã kiểm theo WCAG AA, chữ thường ≥ 4.5:1): tối `--text` trên `--panel` ≈ 14:1; `--muted` trên
  `--panel` ≈ 6:1; `--accent` `#f0a640` trên `--accent-bg` `#3a2a12` ≈ 7:1; `--info` trên `--panel` ≈ 8:1; `--down`
  trên `--bad-bg` ≈ 4.6:1. Sáng: `--accent` `#9a5a00` trên `#fdf3e1` ≈ 5:1; `--info` `#1f63b0` trên trắng ≈ 6:1. Trạng
  thái agent và mức Cần chú ý không chỉ dựa vào màu (luôn có chữ / chữ ẩn).
- **Chuyển động**: chỉ có dải tin và ngăn kéo menu. Cả hai tắt khi `prefers-reduced-motion: reduce`. Dải tin dừng khi
  rê chuột, khi focus vào nó, và có nút dừng (WCAG 2.2.2). Không có nhấp nháy, phát sáng động hay chấm "pulse".
- **Focus luôn thấy được**: mọi `a`, `button`, `input` mới có `:focus-visible { outline: 2px solid var(--accent);
  outline-offset: 2px }`.

## 6. Điểm kiểm tra

1. **UX-1** Khung `App.tsx` không còn `.nav` ngang; có `<aside class="sidebar">` chứa `<nav aria-label="Điều hướng chính">`, tiêu đề "TradingAgents", nhãn nhóm "TỔNG QUAN" rồi "GIAO DỊCH", và các mục theo đúng thứ tự "Văn phòng AI" `#/office`, "Dashboard" `#/`, "Điều khiển" `#/control`, "Backtest" `#/replay`, "Tài khoản" `#/account`.
2. **UX-2** Mục ứng với màn hiện tại có class `on` và `aria-current="page"` (nền `--accent-bg`, chữ `--accent`, vạch trái 3px); các mục khác không có `aria-current`; ở `#/chart/<SYM>` không mục nào `on`.
3. **UX-3** Hash rỗng và hash không nhận ra mở Văn phòng AI; `#/` mở Dashboard; `#/status`, `#/alerts`, `#/reports` chuyển hướng như cũ; `#/chart/TCB` mở Chart TCB.
4. **UX-4** Thanh trên cùng (`<header class="topbar">`, sticky, cao 48px) chứa theo thứ tự: (hẹp) nút "☰", ô tìm, nhãn LLM, nút giao diện, nhãn máy chủ.
5. **UX-5** Ô tìm có `aria-label="Tìm trang"`, placeholder `"Tìm trang… (Ctrl+K)"` và theo mẫu combobox (`role="combobox"`, `aria-expanded`, `aria-controls`, `aria-activedescendant`, danh sách `role="listbox"` với `role="option"`).
6. **UX-6** Ctrl+K và ⌘K ở bất kỳ đâu (kể cả khi focus đang ở ô nhập khác) chặn hành vi mặc định của trình duyệt, focus vào ô tìm và chọn hết chữ trong ô.
7. **UX-7** Việc khớp bỏ dấu và không phân biệt hoa thường ("dieu" khớp "Điều khiển", "TAI" khớp "Tài khoản"); gợi ý trang đứng trước; khi chuỗi đã cắt khoảng trắng là 2–5 ký tự chữ/số thì có thêm gợi ý cuối "Chart <IN HOA>" tới `#/chart/<IN HOA>`.
8. **UX-8** ↓/↑ chuyển gợi ý đang chọn (`aria-selected="true"`, nền `--accent-bg`); Enter mở gợi ý đang chọn (mặc định là gợi ý đầu), rồi xóa ô và đóng danh sách; Escape xóa ô và đóng danh sách; bấm chuột vào gợi ý thì mở nó.
9. **UX-9** Chuỗi rỗng hoặc chỉ khoảng trắng không hiện danh sách; không khớp gì thì danh sách chỉ có dòng "Không tìm thấy" (`aria-disabled="true"`), và Enter không làm gì; vùng `aria-live="polite"` đọc "<n> gợi ý" hoặc "Không tìm thấy".
10. **UX-10** Nhãn LLM ghi `LLM: <provider>` với `title` "Mô hình LLM — sâu: <deep>, nhanh: <quick>" (giá trị thiếu là "—"); provider `null` hoặc tải lỗi thì ghi `LLM: —`. Nhãn máy chủ ghi `host` của `/api/office` và không hiện gì khi chưa tải được.
11. **UX-11** Nút giao diện ghi "◐ Tối" → "◐ Sáng" → "◐ Theo hệ thống" → "◐ Tối"; đặt `data-theme="dark"` / `"light"` / bỏ thuộc tính trên `<html>`; lưu `localStorage["theme"]` là `"dark"`/`"light"`/`"system"`; `aria-label` là "Giao diện: <hiện tại>. Bấm để chuyển sang <tiếp theo>".
12. **UX-12** Lần đầu (chưa lưu) hoặc giá trị lạ trong `localStorage` đều cho `Tối`; `index.html` có script nhỏ trong `<head>` đặt `data-theme` trước khi React chạy, nên tải lại không chớp sang màu sáng.
13. **UX-13** `styles.css` có biến cho `[data-theme="dark"]`, `[data-theme="light"]` và `:root:not([data-theme])` (sáng, chuyển sang tối trong `@media (prefers-color-scheme: dark)`), với các biến mới `--panel-2`, `--accent`, `--accent-bg`, `--info` theo giá trị trong bảng ở mục 2.2; các biến cũ giữ tên.
14. **UX-14** `StatusBar` hiện ở cuối nội dung trên mọi màn, không đổi gì bên trong; các màn cũ nằm trong `.content` với `max-width: 1400px`.
15. **UX-15** Dưới 900px sidebar ẩn ngoài màn; nút "☰" có `aria-label="Mở menu"`, `aria-expanded`, `aria-controls="sidebar"`; mở thì có lớp phủ, focus vào mục `on`; bấm một mục, bấm lớp phủ, Escape hoặc nút "✕" ("Đóng menu") thì đóng và focus quay về "☰".
16. **UX-16** Màn Văn phòng có `<h1>` "Văn phòng AI" và dòng "Cập nhật lúc <stamp(now)>".
17. **UX-17** Chưa có dữ liệu thì hiện "Đang tải…" (`role="status"`); lỗi lần đầu thì có banner `.banner.bad` `role="alert"` "Không tải được văn phòng: <error>. Đang thử lại mỗi 10 giây."; lỗi khi đã có dữ liệu thì giữ dữ liệu và có banner `.banner` `role="status"` "Số liệu có thể đã cũ — lần tải được cuối lúc HH:MM."; lần tải thành công sau đó xóa banner.
18. **UX-18** Màn tải `/api/office` khi mở, rồi mỗi 10 giây chỉ khi `document.visibilityState === "visible"`, và xóa interval khi unmount; lưới không có `aria-live` (cập nhật định kỳ không bị đọc lại).
19. **UX-19** Trung tâm điều hành có tiêu đề "Trung tâm điều hành AI" với viền 2px `--accent`, và bốn ô "Agent đang chạy" `x/7`, "Cần chú ý", "Cảnh báo hôm nay", "Báo cáo hôm nay"; khi `tower.run.status === "running"` thì có dòng "Đang chạy: <command> từ <stamp(started_at)>", còn không thì không có dòng đó.
20. **UX-20** Mỗi phòng là một `<a class="room" href={href}>` với nhãn `<h3 class="room-tag">` cam-vàng đè lên mép trên, các số liệu trong `<dl>` (nhãn `--muted` bên trái, giá trị đậm căn phải), và `note` nếu có; Enter khi focus và bấm chuột đều tới `href`; không có `aria-label` đè lên nội dung.
21. **UX-21** Giá trị phòng: `null` → "—"; VNINDEX/VN30 dùng `pct` với `pctTone`; "Tỷ trọng CP"/"Mục tiêu" hiện `<v>%` như Dashboard; "Xếp hạng ngày" dùng `stamp`; "Tổng tài sản" dùng `vnd`; "Lãi/lỗ chưa chốt"/"Hôm nay" dùng `signed` với `tone`; KILL `true` → "Bật" màu `--down`, `false` → "Tắt" `--muted`.
22. **UX-22** Phòng Chiến lược khi không có ranking hiện note "Chưa có kế hoạch" màu `--warn`.
23. **UX-23** Mỗi agent là một `<li class="agent state-<state>">` gồm chấm màu (`aria-hidden`), `name` và nhãn "Sẵn sàng" / "Đang chạy" / "Bị chặn" / "Tắt" với màu `--up` / `--info` / `--down` / `--muted`; `detail` nằm trong `title` của dòng; agent `blocked` có `detail` thì hiện thêm một dòng mờ ellipsis dưới tên.
24. **UX-24** Ô "Cần chú ý" liệt kê mỗi mục là `<a>` tới `href`, với class `att-bad` (dải trái `--down`, nền `--bad-bg`, chữ ẩn "Nghiêm trọng: ") hoặc `att-warn` (dải `--warn`, nền `--warn-bg`, chữ ẩn "Lưu ý: "); tiêu đề có `(n)` khi n > 0; danh sách cuộn bên trong sau 260px; rỗng thì hiện "✓ Không có gì cần chú ý".
25. **UX-25** Dải "Đang diễn ra" có nhãn cố định "Đang diễn ra" bên trái; mỗi mục là `HH:MM · text` (link khi có `href`), tối đa 48ch với ellipsis và `title`; rỗng thì hiện "Chưa có hoạt động hôm nay".
26. **UX-26** Từ 4 mục trở lên dải tự cuộn ngang (bản sao có `aria-hidden="true"` và link `tabIndex=-1`), dừng khi `:hover`/`:focus-within`, và có nút "Tạm dừng dải tin"/"Chạy dải tin" (`aria-pressed`); với `prefers-reduced-motion: reduce` thì không có animation, không có bản sao, không có nút dừng, và dải cuộn tay được.
27. **UX-27** ≥ 1200px: lưới 3 cột, hàng 1 là Cần chú ý | Trung tâm điều hành (giữa) | Agent, rồi phòng theo hàng 3 + 3 theo thứ tự `rooms`, rồi Đang diễn ra kéo hết chiều ngang; `row-gap` ≥ 20px để nhãn phòng không đè lên nhau.
28. **UX-28** 900–1199px: 2 cột, Cần chú ý kéo 2 cột, rồi Trung tâm điều hành | Agent, rồi phòng 2×3, rồi Đang diễn ra; < 900px: một cột theo thứ tự Cần chú ý, Trung tâm điều hành, Agent, phòng, Đang diễn ra.
29. **UX-29** Ở 360px trang không có thanh cuộn ngang; dưới 600px nhãn máy chủ bị ẩn và nút giao diện chỉ còn "◐" (vẫn giữ `aria-label` đầy đủ).
30. **UX-30** Có liên kết "Bỏ qua tới nội dung" (ẩn tới khi focus) dẫn tới `<main id="main">`; mọi control mới có `:focus-visible` outline 2px `--accent`; thứ tự tab đúng như mục 5.
31. **UX-31** Màn Văn phòng không có nút nào chạy lệnh, đặt lệnh hay ghi dữ liệu; mọi thứ bấm được đều là link hash.
32. **UX-32** Ngăn kéo menu và dải tin là hai chuyển động duy nhất, và cả hai tắt khi `prefers-reduced-motion: reduce`; tower không có hiệu ứng động.

---

### Ghi chú gửi đội (chỗ lệch giữa ảnh và yêu cầu)

- Ảnh có nút "Duyệt", tên thương hiệu, ảnh văn phòng 3D và mục sidebar CRM/Marketing/Video. Thiết kế này theo
  requirements và bỏ hết những thứ đó.
- AC-21 nói "số phần trăm hiện theo `pct`". `pct` nhân 100, nên dùng đúng với `VNINDEX`/`VN30` (tỷ lệ). Nhưng
  `plan.exposure_pct`/`target_pct` đã là phần trăm (Dashboard đang hiện `` `${exposure_pct}%` ``). Thiết kế hiện hai giá
  trị này giống Dashboard (UX-21), để cùng một con số không ra hai cách hiện khác nhau.
- Ảnh đặt "Cần chú ý" ở góc trên phải. Ở đây nó nằm ở cột trái hàng 1, vì AC-25 đặt danh sách agent cạnh Trung tâm
  điều hành.
