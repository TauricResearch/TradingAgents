# t17: thiết kế "Văn phòng AI"

Nguồn: `docs/office/t17/requirements.md` (AC-1…AC-36), ảnh `design/input/01.jpg`, UI hiện có trong `ui/src/`
(`styles.css`, `App.tsx`, `StatusBar.tsx`, `Dashboard.tsx`, `format.ts`).

Từ ảnh, tôi chỉ lấy bố cục và tông màu: sidebar có nhóm, thanh trên cùng, một "tháp điều hành" ở giữa, các phòng có
nhãn cam-vàng xếp quanh nó, ô "Cần chú ý" và dải tin chạy ở cuối. Tôi không lấy ảnh render, nhân vật, đồ nội thất,
tên thương hiệu, mục sidebar không có trong hệ thống hay nút "Duyệt" (đúng Scope). Các phòng là thẻ HTML/CSS.

Theo góp ý "kiểu 3D hơn" của người phụ trách, màn có hai chế độ xem (AC-32…AC-35). Chế độ **3D** là mặc định: Trung
tâm điều hành và 8 phòng (thêm Phòng Tin tức, Phòng Bull & Bear) nằm trên một "mặt sàn" nghiêng bằng CSS, Trung tâm
ở ô giữa như "tháp" trong ảnh. Chế độ **Phẳng** là lưới thẻ. Hai chế độ dùng cùng một DOM; chỉ class trên phần tử gốc
và CSS khác nhau.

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
- Nút chế độ xem trên S2 (chỉ khi màn ≥ 1200px): 3D ⇄ Phẳng. Đổi tại chỗ, không đổi hash, không tải lại dữ liệu.
  Có hai trạng thái con: **S2-3D** (mặc định) và **S2-Phẳng**.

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
| `--room-side` (mới, mặt bên/độ dày của thẻ và mặt sàn ở chế độ 3D) | `#0b0a09` | `#d6d1c4` |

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

Tiêu đề màn: hàng `.office-head` (`display:flex; align-items:baseline; gap:12px; flex-wrap:wrap`) gồm
`<h1 class="office-title">Văn phòng AI</h1>` (18px, 600), `.muted` `"Cập nhật lúc HH:MM ngày DD/MM"` lấy từ `now`
(dùng `stamp(now)` của `format.ts`, ra "13:44 ngày 09/11", ghi `"Cập nhật lúc 13:44 ngày 09/11"`), và ở cuối hàng
(`margin-left:auto`) nút chế độ xem (2.5.1).

#### 2.5.1 Nút chế độ xem (3D / Phẳng)

- `<button type="button" class="icon-btn view-toggle">`, cùng kiểu `.icon-btn` của thanh trên cùng.
- Chữ là chế độ **sẽ chuyển sang**: đang 3D → `"Phẳng"`; đang phẳng → `"3D"`. Trước chữ có ký hiệu `aria-hidden`:
  `"▦ "` khi chữ là "Phẳng", `"◇ "` khi chữ là "3D" (để chữ của nút, tính cả `textContent` không ẩn, vẫn đúng "3D" /
  "Phẳng", ký hiệu nằm trong `<span aria-hidden="true">`).
- `aria-pressed="true"` khi đang 3D, `"false"` khi phẳng. `aria-label`: `"Chế độ xem: 3D. Bấm để chuyển sang Phẳng"` /
  `"Chế độ xem: Phẳng. Bấm để chuyển sang 3D"`.
- Lưu `localStorage["office-view"]` = `"3d"` / `"flat"` mỗi lần bấm. Khi mở màn: đọc giá trị; thiếu, giá trị lạ, hoặc
  `localStorage` ném lỗi → `"3d"`.
- Chỉ hiện khi đã có dữ liệu (lưới đã vẽ) và màn ≥ 1200px: `@media (max-width: 1199px) { .view-toggle { display:none } }`.
  Ẩn không đổi giá trị đã lưu.

#### 2.5.2 Cấu trúc DOM (giống nhau ở cả hai chế độ)

```html
<div class="office office-3d">            <!-- hoặc office-flat -->
  <section class="attention panel" …>     <!-- Cần chú ý -->
  <section class="agents panel" …>        <!-- Agent -->
  <div class="office-floor">
    <section class="tower" …>              <!-- Trung tâm điều hành AI -->
    <section class="rooms" aria-label="Các phòng">
      <a class="room" data-room="market" href="#/">…</a>   <!-- 8 thẻ, đúng thứ tự `rooms` -->
      …
    </section>
  </div>
  <section class="ticker" …>              <!-- Đang diễn ra -->
</div>
```

- Class trên `.office` là `office-3d` khi lựa chọn là 3D và `office-flat` khi phẳng, **bất kể độ rộng màn** (class
  theo lựa chọn; bố cục theo media query, xem 2.5.4).
- Không có phần tử nào đặt đè lên mặt sàn (không lớp phủ, không `::before`/`::after` có `pointer-events` trên vùng
  thẻ). Mọi pseudo-element trang trí của mặt sàn có `pointer-events:none`.

#### 2.5.3 Chế độ phẳng (`.office-flat`, và mọi chế độ khi < 1200px)

`.office-floor` và `.rooms` là `display: contents`, nên tower và 8 thẻ phòng là con trực tiếp của lưới `.office`.
Bố cục ≥ 1200px (grid 3 cột `repeat(3, minmax(0,1fr))`, `column-gap: 12px`, `row-gap: 22px`):

```
┌──────────────────┬────────────────────────┬──────────────────┐
│  Cần chú ý (2)   │ TRUNG TÂM ĐIỀU HÀNH AI │  Agent  1/7 chạy │   hàng 1
├──────────────────┼────────────────────────┼──────────────────┤
│ Phòng Thị trường │ Phòng Chiến lược       │ Phòng Phân tích  │   hàng 2
├──────────────────┼────────────────────────┼──────────────────┤
│ Phòng Giao dịch  │ Phòng Rủi ro           │ Phòng Tài khoản  │   hàng 3
├──────────────────┼────────────────────────┼──────────────────┤
│ Phòng Tin tức    │ Phòng Bull & Bear      │   (trống)        │   hàng 4
├──────────────────┴────────────────────────┴──────────────────┤
│ ĐANG DIỄN RA  09:15 · … │ 09:02 · … │ …            [⏸]       │   hàng 5, kéo hết 3 cột
└───────────────────────────────────────────────────────────────┘
```

`grid-template-areas: "att tower agents" "r1 r2 r3" "r4 r5 r6" "r7 r8 ." "tick tick tick"`; thẻ phòng đặt bằng
`.rooms .room:nth-child(n) { grid-area: rN }`, tức là theo thứ tự `rooms` (AC-25). Ô cuối hàng 4 để trống, không vẽ
gì vào đó.

#### 2.5.4 Chế độ 3D (`.office-3d`, chỉ trong `@media (min-width: 1200px)`)

```
┌───────────────────────────────┬───────────────────────────────┐
│ Cần chú ý (2)                 │ Agent             1/7 đang chạy│  hàng 1, phẳng (không nghiêng)
└───────────────────────────────┴───────────────────────────────┘
        ╱‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾╲          mặt sàn .office-floor, nghiêng 32°
       ╱ [Thị trường]     [Tin tức]       [Phân tích]  ╲
      ╱ [Chiến lược]  [TRUNG TÂM ĐIỀU HÀNH] [Bull & Bear]╲
     ╱ [Giao dịch]       [Rủi ro]          [Tài khoản]    ╲
    ‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾  (mép trước dày 12px)
┌───────────────────────────────────────────────────────────────┐
│ ĐANG DIỄN RA  …                                         [⏸]   │  dưới mặt sàn, phẳng
└───────────────────────────────────────────────────────────────┘
```

- `.office-3d`: `grid-template-columns: repeat(2, minmax(0,1fr))`;
  `grid-template-areas: "att agents" "floor floor" "tick tick"`; `row-gap: 22px`. Cần chú ý và Agent đứng cạnh nhau
  ở trên, không nghiêng (AC-33). Agent ngang hàng Cần chú ý (thay vì cạnh tower) vì tower đã vào giữa mặt sàn.
- `.office-3d .office-floor` (một khối mới, vì không có gì trong repo giống mặt sàn):
  - `grid-area: floor; display: grid; grid-template-columns: repeat(3, minmax(0,1fr));`
    `grid-template-areas: "market news analysts" "strategy tower debate" "trading risk account";`
    `gap: 30px 22px; padding: 34px 26px 30px;`
  - Mặt sàn: nền `--panel`, lưới gạch `background-image: linear-gradient(var(--line) 1px, transparent 1px),
    linear-gradient(90deg, var(--line) 1px, transparent 1px); background-size: 48px 48px;`, viền 1px `--line`,
    `border-radius: 16px`, độ dày mép trước `box-shadow: 0 12px 0 var(--room-side), 0 30px 40px #0008`.
  - Nghiêng: `transform: perspective(1600px) rotateX(32deg); transform-origin: 50% 100%;
    transform-style: preserve-3d;`. Mép dưới giữ nguyên chỗ và độ rộng (không tràn ngang); hàng trên lùi ra xa và nhỏ
    lại khoảng 15%. Không dùng `rotateZ`: chữ luôn nằm ngang, nghiêng 32° so với mặt màn hình (< 60°, AC-33).
  - `margin-top: -80px` để bù khoảng trống mà phần lùi ra xa để lại (khung layout của phần tử không co theo
    transform); mép trên nhìn thấy của mặt sàn vẫn cách hàng 1 ≥ 16px.
- `.office-3d .rooms { display: contents }`; mỗi thẻ đặt bằng `[data-room="<id>"] { grid-area: <id> }`, tower bằng
  `grid-area: tower`. Vị trí chỉ do CSS; DOM vẫn theo thứ tự `rooms` (AC-34).
- Ý của mặt bằng: hàng trước (gần người xem) là ba phòng "làm" (Giao dịch, Rủi ro, Tài khoản); hàng sau là thông tin
  vào (Thị trường, Tin tức, Phân tích); hai bên tower là Chiến lược (kế hoạch) và Bull & Bear (tranh luận) — đúng bố cục
  của AC-33.
- **Độ dày thẻ phòng**: `box-shadow: 0 1px 0 var(--room-side), 0 2px 0 var(--room-side), 0 3px 0 var(--room-side),
  0 4px 0 var(--room-side), 0 5px 0 var(--room-side), 0 6px 0 var(--room-side), 0 14px 18px #0007` (mặt trước
  thấy được dày 6px, và bóng đổ xuống sàn). `transform-style: preserve-3d` trên thẻ.
- **Tower**: đứng cao hơn: `transform: translateZ(18px)` cố định, độ dày 10px (`box-shadow` như thẻ phòng nhưng tới
  `0 10px 0`), cộng viền sáng tĩnh `0 0 0 4px var(--accent-bg)` như chế độ phẳng. Bên trong giữ lưới 2×2.
- **Rê chuột / focus thẻ**: `transform: translateZ(12px)`, độ dày tăng lên 10px, viền `--accent`, nền `--panel`;
  `transition: transform .15s ease, box-shadow .15s ease`. Vì thẻ là `<a>` thật và trình duyệt tính vùng bấm theo hình
  đã biến đổi, bấm vào bất kỳ đâu trên hình thẻ nhìn thấy đều mở đúng `href` của thẻ đó.
- Nhãn phòng `.room-tag` giữ như chế độ phẳng (đè lên mép trên, `top:-11px`, nằm trong khe 30px giữa hai hàng, không
  chạm thẻ phía sau).
- `@media (prefers-reduced-motion: reduce)`: `.office-floor, .office-floor * { transition: none; animation: none }`
  và thẻ không nâng lên khi rê chuột/focus (chỉ đổi viền và nền). Mặt sàn vẫn nghiêng (nghiêng tĩnh không phải chuyển
  động).
- Đổi chế độ không có hiệu ứng chuyển: bố cục đổi ngay.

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

**Thẻ phòng** `<a class="room" data-room="<id>" href="<href>">` (một thẻ `<a>` thật, nên Enter và bấm chuột đều mở
`href`, không cần JS). Cùng một thành phần cho cả 8 phòng, kể cả `news` và `debate`; không có kiểu riêng theo phòng
ngoài thanh tỷ lệ của Bull & Bear bên dưới:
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
| news · Mã có tin hôm nay, Mã có tâm lý hôm nay | số nguyên |
| news · Mã phân tích gần nhất | chuỗi như backend gửi (ví dụ `"FPT"`) |
| debate · Phiên tranh luận, Trung lập, Chưa rõ | số nguyên |
| debate · Nghiêng Bull | số nguyên; > 0 có class `up` (màu `--up`) |
| debate · Nghiêng Bear | số nguyên; > 0 có class `down` (màu `--down`) |
| mọi `null` | `"—"` (`--muted`) |

Thứ tự dòng số liệu là thứ tự `metrics` backend gửi (AC-29): Tin tức 3 dòng, Bull & Bear 5 dòng.

**Thanh tỷ lệ Bull & Bear** (chỉ phòng `debate`, thành phần nhỏ mới vì không có gì tương tự): dưới `<dl>`, một
`<div class="lean-bar" aria-hidden="true">` cao 6px, `border-radius: 3px`, `overflow: hidden`, `display:flex`, nền
`--line`, gồm 4 đoạn có `flex-grow` bằng `Nghiêng Bull`, `Trung lập`, `Nghiêng Bear`, `Chưa rõ`, màu lần lượt `--up`,
`--muted`, `--down`, `--line`. Chỉ vẽ khi tổng > 0. Nó chỉ để nhìn nhanh; các số đã có trong `<dl>`, nên ẩn với trình
đọc màn hình.

`note` của hai phòng mới là `"Chưa có phân tích hôm nay"` khi chưa có báo cáo phân tích (AC-30), hiện như mọi note
(`--warn`).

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
| **Thành công** | Như mục 2.5, ở chế độ đang chọn (mặc định 3D). Nút chế độ xem chỉ hiện từ trạng thái này (và Lỗi lần sau). |
| **Thiếu record** (hệ thống mới, chưa có gì) | Các phòng vẫn đủ 8 thẻ; số liệu `null` là "—", bộ đếm là "0"; Phòng Chiến lược có note "Chưa có kế hoạch"; Phòng Tin tức và Phòng Bull & Bear có note "Chưa có phân tích hôm nay", "Mã phân tích gần nhất" là "—", không có thanh tỷ lệ. Agent: phần lớn "Tắt"/"Sẵn sàng". Cần chú ý: "✓ Không có gì cần chú ý". Đang diễn ra: "Chưa có hoạt động hôm nay". |
| **Có báo cáo khác nhưng chưa có phân tích mã** | Phòng Phân tích đếm báo cáo (ví dụ "Báo cáo hôm nay" 2); Tin tức và Bull & Bear vẫn như dòng trên (0, "—", note "Chưa có phân tích hôm nay"). |
| **Chế độ 3D / Phẳng** | Cùng nội dung, cùng thứ tự Tab; chỉ vị trí và độ nghiêng khác. Lựa chọn giữ qua tải lại. |
| **Đang chạy lệnh** | Agent tương ứng `state-running` "Đang chạy"; tower có dòng "Đang chạy: <command> từ …". |
| **Lệnh lỗi** | Agent "Bị chặn" + dòng lỗi mờ dưới tên; Cần chú ý có mục bad. |
| **KILL bật** | Phòng Rủi ro: "Khóa lệnh (KILL)" = "Bật" đỏ; Cần chú ý có mục bad. Agent không đổi trạng thái. |
| **Không bấm được** | Màn này không có nút nào bị vô hiệu hóa. Gợi ý "Không tìm thấy" có `aria-disabled="true"`, không chọn được. |
| **Chữ rất dài** | Tên agent: ellipsis một dòng, `title` là cả chữ. Dòng lỗi agent: một dòng ellipsis. `note` phòng và mục Cần chú ý: xuống dòng (`overflow-wrap: anywhere`). Giá trị số liệu dài (chuỗi stance): `dd` được xuống dòng, `max-width: 60%`. Mục dải tin: tối đa 48ch, ellipsis. |
| **Rất nhiều mục** | Cần chú ý (ví dụ 30 alert "action"): cuộn trong ô sau 260px, số `(30)` ở đầu ô và ở tower (ở 3D ô này ở hàng trên, không nghiêng, nên vẫn cuộn bình thường). Đang diễn ra: backend giới hạn 20. Agent cố định 7, phòng cố định 8; Phòng Chiến lược (5 dòng) và Bull & Bear (5 dòng + thanh) cao hơn các thẻ khác, các thẻ cùng hàng kéo cao bằng nhau (`align-items: stretch` mặc định của grid). Gợi ý tìm: tối đa 6 mục sidebar + 1 chart, không cần cuộn. |
| **LLM** | Tải được: "LLM: anthropic". Lỗi/null: "LLM: —". |

## 4. Màn hẹp

Breakpoint có sẵn: 900px và 600px. Thêm 1200px cho màn Văn phòng.

- **≥ 1200px**: chế độ đang chọn — 3D (2.5.4) hoặc lưới phẳng 3 cột (2.5.3). Nút chế độ xem hiện.
- **< 1200px**: luôn là bố cục phẳng, dù `.office` đang có class `office-3d` (mọi quy tắc 3D nằm trong
  `@media (min-width: 1200px)`); nút chế độ xem ẩn; `localStorage["office-view"]` không bị đổi. Kéo cửa sổ từ hẹp
  ra rộng thì 3D quay lại ngay.
- **900–1199px**: lưới 2 cột. Hàng 1: Cần chú ý kéo 2 cột. Hàng 2: Trung tâm điều hành | Agent. Rồi 8 phòng 2×4 theo
  thứ tự `rooms`, rồi Đang diễn ra kéo 2 cột.
- **< 900px**:
  - `.shell` còn một cột. Sidebar thành ngăn kéo `position: fixed; inset: 0 auto 0 0; width: 260px;
    transform: translateX(-100%)`, có lớp phủ `.scrim` (`#0008`) phía sau khi mở. Mở: `translateX(0)`, chuyển động
    `transform .2s ease`, bỏ khi `prefers-reduced-motion`.
  - Nút `"☰"` ở đầu thanh trên cùng: `aria-label="Mở menu"`, `aria-expanded`, `aria-controls="sidebar"`. Trong ngăn kéo
    có nút `"✕"` `aria-label="Đóng menu"` cạnh tiêu đề.
  - Đóng khi: bấm một mục (chuyển màn rồi đóng), bấm lớp phủ, Escape, bấm "✕". Mở thì focus vào mục đang `on` (hoặc mục
    đầu); đóng thì focus về nút "☰". Khi mở, phần còn lại có `inert`.
  - Lưới Văn phòng một cột theo thứ tự: Cần chú ý, Trung tâm điều hành, Agent, 8 phòng, Đang diễn ra (dùng
    `grid-template-areas`). Thứ tự nhìn thấy khác DOM ở chỗ Agent đứng sau tower, nhưng cả hai không có gì để focus nên
    thứ tự Tab không đổi.
- **< 600px**: thanh trên cùng ẩn nhãn máy chủ; nút giao diện chỉ còn "◐" (vẫn có `aria-label` đầy đủ); ô tìm
  `flex: 1 1 auto`; nhãn LLM giữ. Tower `.tower-stats` vẫn 2×2.
- **360px**: không có thanh cuộn ngang của trang: mọi con của grid dùng `minmax(0,1fr)` / `min-width: 0`, dải tin
  `overflow: hidden`, danh sách gợi ý `max-width: calc(100vw - 24px)`.

## 5. Trợ năng

- **Thứ tự tab**: liên kết "Bỏ qua tới nội dung" (`.sr-only`, hiện khi focus, tới `<main id="main">`) → (hẹp) "☰" →
  mục sidebar (rộng) → ô tìm → nút giao diện → nội dung màn. Trong Văn phòng: nút chế độ xem (≥ 1200px) → mục Cần chú
  ý → 8 thẻ phòng theo thứ tự `rooms` → link dải tin → nút dừng dải tin → StatusBar. Tower và Agent không có gì để
  focus. Thứ tự này giống hệt ở 3D và phẳng (ở 3D, focus nhảy theo thứ tự `rooms`, không theo vị trí trên mặt sàn; đó
  là cái giá để giữ AC-34, và vẫn dễ đoán vì cùng thứ tự với chế độ phẳng và trình đọc màn hình).
  Ở ≥ 1200px, sidebar đứng trước thanh trên cùng trong DOM.
- **Phím tắt**: Ctrl+K / ⌘K focus ô tìm (trong ô tìm, ↓ ↑ Enter Escape như 2.3); Escape đóng ngăn kéo menu.
- **Tên truy cập**: ô tìm "Tìm trang"; nút menu "Mở menu" / "Đóng menu"; nút giao diện
  `"Giao diện: Tối. Bấm để chuyển sang Sáng"` (và tương tự cho Sáng → Theo hệ thống, Theo hệ thống → Tối); nhãn LLM
  `"Mô hình LLM — sâu: …, nhanh: …"`; nút chế độ xem `"Chế độ xem: 3D. Bấm để chuyển sang Phẳng"` /
  `"Chế độ xem: Phẳng. Bấm để chuyển sang 3D"` kèm `aria-pressed`; nút dải tin "Tạm dừng dải tin" / "Chạy dải tin"; mỗi thẻ phòng có tên là nội dung
  của nó (tên phòng + các dòng số liệu), và `aria-label` không được đặt đè, để trình đọc đọc cả số liệu.
  Vùng: `<aside>` + `<nav aria-label="Điều hướng chính">`, `<header>`, `<main id="main">`; mỗi ô của Văn phòng là một
  `<section>` có tên lấy từ `<h2>` của nó.
- **Thứ tự tiêu đề** (theo DOM 2.5.2): `h1` "Văn phòng AI" → `h2` Cần chú ý → `h2` Agent → `h2` Trung tâm điều hành AI
  → `h3` tên 8 phòng (trong `<section aria-label="Các phòng">` không có tiêu đề hiện) → `h2` Đang diễn ra.
- **Trình đọc nghe khi có thay đổi**: tải định kỳ 10s **không** đọc lại số liệu (không có `aria-live` trên lưới). Chỉ đọc
  khi trạng thái tải đổi: "Đang tải…" (`role=status`), lỗi lần đầu (`role=alert`), "Số liệu có thể đã cũ…"
  (`role=status`). Ô tìm có vùng `aria-live="polite"` `.sr-only` đọc `"3 gợi ý"` / `"Không tìm thấy"` sau khi gõ.
  Nút giao diện và nút chế độ xem đổi `aria-label` (trình đọc đọc tên mới khi focus vẫn ở nút); đổi chế độ xem không
  đọc gì thêm, vì nội dung không đổi. Thanh tỷ lệ Bull & Bear `aria-hidden` (số đã có trong `<dl>`).
- **Đọc được ở 3D**: chữ trên mặt sàn nghiêng 32° và hàng xa nhỏ đi khoảng 15% (dt 13px còn khoảng 11px). Ai thấy khó
  đọc thì chuyển "Phẳng"; lựa chọn được nhớ. Màu không đổi theo độ nghiêng nên tương phản giữ như dưới. Phóng to trình
  duyệt dưới 1200px CSS tự về phẳng.
- **Tương phản** (đã kiểm theo WCAG AA, chữ thường ≥ 4.5:1): tối `--text` trên `--panel` ≈ 14:1; `--muted` trên
  `--panel` ≈ 6:1; `--accent` `#f0a640` trên `--accent-bg` `#3a2a12` ≈ 7:1; `--info` trên `--panel` ≈ 8:1; `--down`
  trên `--bad-bg` ≈ 4.6:1. Sáng: `--accent` `#9a5a00` trên `#fdf3e1` ≈ 5:1; `--info` `#1f63b0` trên trắng ≈ 6:1. Trạng
  thái agent và mức Cần chú ý không chỉ dựa vào màu (luôn có chữ / chữ ẩn).
- **Chuyển động**: chỉ có dải tin, ngăn kéo menu, và thẻ nâng lên khi rê chuột/focus ở 3D. Cả ba tắt khi
  `prefers-reduced-motion: reduce`. Dải tin dừng khi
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
27. **UX-27** Chế độ phẳng ≥ 1200px (`.office-flat`): lưới 3 cột, hàng 1 là Cần chú ý | Trung tâm điều hành (giữa) | Agent, rồi 8 phòng theo hàng 3 + 3 + 2 theo thứ tự `rooms` (ô cuối hàng 4 trống), rồi Đang diễn ra kéo hết chiều ngang; `row-gap` ≥ 20px để nhãn phòng không đè lên nhau; `.office-floor` và `.rooms` là `display: contents`.
28. **UX-28** 900–1199px: 2 cột, Cần chú ý kéo 2 cột, rồi Trung tâm điều hành | Agent, rồi 8 phòng 2×4, rồi Đang diễn ra; < 900px: một cột theo thứ tự Cần chú ý, Trung tâm điều hành, Agent, 8 phòng, Đang diễn ra. Cả hai khoảng này giống nhau dù class là `office-3d` hay `office-flat`.
29. **UX-29** Ở 360px trang không có thanh cuộn ngang; dưới 600px nhãn máy chủ bị ẩn và nút giao diện chỉ còn "◐" (vẫn giữ `aria-label` đầy đủ).
30. **UX-30** Có liên kết "Bỏ qua tới nội dung" (ẩn tới khi focus) dẫn tới `<main id="main">`; mọi control mới có `:focus-visible` outline 2px `--accent`; thứ tự tab đúng như mục 5.
31. **UX-31** Màn Văn phòng không có nút nào chạy lệnh, đặt lệnh hay ghi dữ liệu; mọi thứ bấm được đều là link hash.
32. **UX-32** Ngăn kéo menu, dải tin và việc nâng thẻ ở 3D là các chuyển động duy nhất, và cả ba tắt khi `prefers-reduced-motion: reduce`; tower không có hiệu ứng động; đổi 3D ⇄ Phẳng không có hiệu ứng chuyển.
33. **UX-33** Màn Văn phòng có đúng 8 thẻ `<a class="room" data-room="<id>">`, trong DOM theo thứ tự `market`, `strategy`, `analysts`, `trading`, `risk`, `account`, `news`, `debate`; nhãn là "Phòng Tin tức" và "Phòng Bull & Bear"; cả hai link tới `#/control`.
34. **UX-34** Phòng Tin tức hiện ba dòng "Mã có tin hôm nay", "Mã có tâm lý hôm nay" (số nguyên) và "Mã phân tích gần nhất" (chuỗi, `null` → "—"); Phòng Bull & Bear hiện năm dòng "Phiên tranh luận", "Nghiêng Bull", "Trung lập", "Nghiêng Bear", "Chưa rõ" là số nguyên, với "Nghiêng Bull" > 0 có class `up` (màu `--up`) và "Nghiêng Bear" > 0 có class `down` (màu `--down`); bằng 0 thì không có màu.
35. **UX-35** Bull & Bear có thanh `.lean-bar` `aria-hidden="true"` gồm 4 đoạn Bull/Trung lập/Bear/Chưa rõ tỷ lệ theo số đếm (màu `--up`/`--muted`/`--down`/`--line`), chỉ vẽ khi tổng > 0.
36. **UX-36** Khi chưa có phân tích hôm nay, cả hai phòng mới hiện note "Chưa có phân tích hôm nay" màu `--warn`, các bộ đếm "0", "Mã phân tích gần nhất" là "—", không có thanh tỷ lệ.
37. **UX-37** `.office-head` có nút `.view-toggle` ở cuối hàng: chữ "Phẳng" khi đang 3D và "3D" khi đang phẳng (ký hiệu đi kèm nằm trong `aria-hidden`), `aria-pressed="true"` khi 3D, `aria-label` "Chế độ xem: 3D. Bấm để chuyển sang Phẳng" / "Chế độ xem: Phẳng. Bấm để chuyển sang 3D"; nút chỉ có khi lưới đã vẽ (không có khi "Đang tải…" hay lỗi lần đầu).
38. **UX-38** `.office` có class `office-3d` khi lựa chọn là 3D và `office-flat` khi phẳng; bấm nút đổi class ngay, ghi `localStorage["office-view"]` = `"3d"` / `"flat"`; tải lại giữ lựa chọn; thiếu, giá trị lạ hoặc `localStorage` lỗi thì là 3D; đổi chế độ không đổi hash và không tải lại `/api/office`.
39. **UX-39** DOM trong `.office` theo thứ tự: Cần chú ý, Agent, `.office-floor` (chứa tower rồi `<section class="rooms" aria-label="Các phòng">`), Đang diễn ra; DOM này giống hệt ở hai chế độ, và thứ tự Tab (nút chế độ xem → Cần chú ý → 8 phòng theo `rooms` → dải tin) cũng vậy.
40. **UX-40** Ở 3D và ≥ 1200px: Cần chú ý | Agent đứng cạnh nhau ở trên, không nghiêng; `.office-floor` là lưới 3×3 `"market news analysts" "strategy tower debate" "trading risk account"`, thẻ đặt bằng `grid-area` theo `data-room`; Đang diễn ra nằm dưới mặt sàn, không nghiêng.
41. **UX-41** `styles.css` có quy tắc `.office-3d .office-floor` trong `@media (min-width: 1200px)` với `transform: perspective(1600px) rotateX(32deg)`, `transform-origin: 50% 100%`, không có `rotateZ`; mặt sàn có nền lưới gạch theo `--line`, viền `--line`, bo 16px và mép trước dày bằng `box-shadow` màu `--room-side`.
42. **UX-42** Ở 3D, mỗi thẻ phòng có mặt trước thấy được dày 6px (`box-shadow` nhiều lớp `--room-side`) và tower đứng cao hơn (`translateZ(18px)`, dày 10px); biến `--room-side` có giá trị `#0b0a09` (tối) và `#d6d1c4` (sáng).
43. **UX-43** Ở 3D, rê chuột hoặc focus một thẻ thì thẻ nâng lên `translateZ(12px)` với `transition` .15s, viền `--accent`; bấm vào bất kỳ điểm nào trên hình thẻ thấy được mở `href` của đúng thẻ đó (không có phần tử hay pseudo-element nào bắt click đè lên mặt sàn); với `prefers-reduced-motion: reduce` thì `.office-floor` và mọi con của nó không có `transition`/`animation`, và thẻ không nâng lên.
44. **UX-44** Dưới 1200px bố cục luôn phẳng dù class là `office-3d` (mọi quy tắc 3D nằm trong `@media (min-width: 1200px)`), nút chế độ xem bị ẩn, và `localStorage["office-view"]` không bị ghi; ở 360px không có thanh cuộn ngang.
45. **UX-45** Ở 3D không có thanh cuộn ngang của trang ở 1200px (mép dưới mặt sàn giữ nguyên độ rộng vì `transform-origin` ở mép dưới), và mép trên nhìn thấy của mặt sàn không đè lên hàng Cần chú ý / Agent.

---

### Ghi chú gửi đội (chỗ lệch giữa ảnh và yêu cầu)

- Ảnh có nút "Duyệt", tên thương hiệu, ảnh văn phòng 3D và mục sidebar CRM/Marketing/Video. Thiết kế này theo
  requirements và bỏ hết những thứ đó.
- AC-21 nói "số phần trăm hiện theo `pct`". `pct` nhân 100, nên dùng đúng với `VNINDEX`/`VN30` (tỷ lệ). Nhưng
  `plan.exposure_pct`/`target_pct` đã là phần trăm (Dashboard đang hiện `` `${exposure_pct}%` ``). Thiết kế hiện hai giá
  trị này giống Dashboard (UX-21), để cùng một con số không ra hai cách hiện khác nhau.
- Ảnh đặt "Cần chú ý" ở góc trên phải. Ở chế độ phẳng nó nằm ở cột trái hàng 1, vì AC-25 đặt danh sách agent cạnh
  Trung tâm điều hành. Ở 3D nó ở trên bên trái, Agent trên bên phải, vì AC-33 để cả hai ngoài mặt sàn.
- Ảnh là một văn phòng isometric dựng sẵn, xoay chéo. Thiết kế 3D chỉ nghiêng theo trục X (không xoay Z) để chữ trên
  thẻ nằm ngang và đọc được, vẫn ra cảm giác "nhìn xuống mặt sàn". Không có đồ nội thất hay nhân vật (Scope).
- Ở 3D, thứ tự Tab theo `rooms` (AC-34) nên không đi theo vị trí trên mặt sàn (ví dụ Chiến lược, ở hàng giữa, được
  focus trước Tin tức, ở hàng trên). Đây là điều AC-34 yêu cầu, không phải lỗi.
- `margin-top: -80px` của mặt sàn và độ nghiêng 32° đã chỉnh trong mockup cho độ cao mặt sàn với 8 phòng như mẫu;
  nếu nội dung thẻ cao hơn nhiều, người làm có thể chỉnh số này miễn là giữ UX-45.
