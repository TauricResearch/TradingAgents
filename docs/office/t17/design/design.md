# t17: thiết kế "Văn phòng AI"

Nguồn: `docs/office/t17/requirements.md` (AC-1…AC-50), ảnh `design/input/01.jpg`, UI hiện có trong `ui/src/`
(`styles.css`, `App.tsx`, `StatusBar.tsx`, `Dashboard.tsx`, `format.ts`).

Từ ảnh, tôi chỉ lấy bố cục và tông màu: sidebar có nhóm, thanh trên cùng, một văn phòng nhìn từ trên cao gồm các
phòng có tường, bàn làm việc và nhãn cam-vàng, một khu trung tâm ở giữa, ô "Cần chú ý" và dải tin chạy ở cuối. Tôi
không lấy ảnh render, nhân vật, đồ nội thất chi tiết, tên thương hiệu, mục sidebar không có trong hệ thống hay nút
"Duyệt" (đúng Scope). Mọi thứ vẽ bằng HTML/CSS.

**Sửa lần 2** (người phụ trách: "3D như này không đúng… góc nhìn từ trên xuống, có 1 bảng giá những mã đang cầm như
bảng điện ở giữa văn phòng"). Bản này bỏ mặt sàn nghiêng `rotateX(32deg)` của bản trước. Chế độ **3D** (nút vẫn ghi
"3D" và vẫn là mặc định) giờ là **mặt bằng văn phòng nhìn thẳng từ trên xuống**: sàn lát gạch có tường bao, 8 phòng
có tường dày, cửa quay vào giữa và vài bàn làm việc, xếp quanh **bảng điện "Bảng giá danh mục"** ở ô chính giữa, hiện
các mã đang nắm giữ (AC-37…AC-44). Chiều sâu chỉ đến từ tường (viền dày), bóng đổ và nền sàn. Không có transform phối
cảnh nào, nên chữ luôn nằm ngang và không méo. Trung tâm điều hành chuyển lên hàng phía trên mặt bằng, cùng hàng với
Cần chú ý và Agent. Chế độ **Phẳng** vẫn là lưới thẻ, thêm bảng điện kéo hết chiều ngang. Hai chế độ dùng cùng một DOM;
chỉ class trên phần tử gốc và CSS khác nhau.

**Sửa lần 3** (người phụ trách: "tiếp tục triển khai như này, nhưng các chữ đang bị vượt quá cả border của phòng").
Hướng thiết kế giữ nguyên. Chữ tràn vì ba chỗ: nhãn phòng `position:absolute` không giới hạn chiều rộng, giá trị `dd`
không được xuống dòng (cột `auto` cứ nở ra), và mũi tên `→` đặt tuyệt đối ở góc dưới, đè lên dòng cuối. Bản này đặt
**mọi chữ của thẻ phòng trong luồng bình thường** (mục 2.5.7): nhãn chỉ treo lên mép viền bằng margin âm, cột giá trị
là `fit-content(60%)`, nhãn và giá trị đều `overflow-wrap: anywhere`, còn bàn và mũi tên chuyển xuống một hàng chân
`.room-foot` ở đáy thẻ. Thẻ không có chiều cao cố định và không có `overflow: hidden`, nên dài thì thẻ cao lên chứ
không cắt chữ (AC-46…AC-49). Cách kiểm bằng trình duyệt ở mục 2.5.8.

Nhãn hiển thị bằng tiếng Việt, viết đúng như trong tài liệu này. Mọi chuỗi trong `"…"` là chữ chính xác.

---

## 1. Màn hình và luồng

| # | Màn / trạng thái | Cách tới |
|---|---|---|
| S1 | **Khung ứng dụng** (sidebar + thanh trên cùng + nội dung + StatusBar) | Luôn có, bao mọi màn |
| S2 | **Văn phòng AI** `#/office`: hai trạng thái con **S2-3D** (mặt bằng, mặc định) và **S2-Phẳng** | Hash rỗng, `#/office`, hash không nhận ra, mục sidebar "Văn phòng AI" |
| S3 | Dashboard `#/`, Điều khiển `#/control`, Backtest `#/replay`, Tài khoản `#/account`, Chart `#/chart/<SYM>` | Mục sidebar, ô tìm trang, bấm thẻ phòng / mục Cần chú ý / mục Đang diễn ra / mã trên bảng điện |
| S4 | **Gợi ý tìm trang** (danh sách xổ xuống dưới ô tìm) | Gõ vào ô tìm, hoặc Ctrl+K / ⌘K rồi gõ |
| S5 | **Menu ngăn kéo** (màn < 900px) | Nút "☰" ở thanh trên cùng |

Luồng:

- Mở `http://127.0.0.1:…/` không có hash → S2. `#/` → Dashboard (giữ nguyên). Chuyển hướng cũ giữ nguyên
  (`#/status`→`#/control`, `#/alerts`→`#/`, `#/reports`→`#/control`).
- Trên S2, mọi thứ bấm được đều là đường dẫn hash: thẻ phòng → `room.href`; mục Cần chú ý → `item.href`; mục Đang
  diễn ra → `item.href`; mã trên bảng điện → `#/chart/<symbol>`. Không có nút nào chạy lệnh hay đặt lệnh: muốn chạy
  thì sang Điều khiển.
- Ô tìm trang: gõ → S4 → Enter/bấm → đổi hash, xóa ô, đóng S4.
- Nút giao diện: Tối → Sáng → Theo hệ thống → Tối (ở lại màn hiện tại).
- Nút chế độ xem trên S2 (chỉ khi màn ≥ 1200px): 3D ⇄ Phẳng. Đổi tại chỗ, không đổi hash, không tải lại dữ liệu.
- Mỗi 10 giây S2 tải lại; giá trên bảng điện đổi thì ô giá nháy xanh/đỏ một lần (≤ 2 giây).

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
- **Sidebar** `<aside class="sidebar" id="sidebar">` chứa `<nav aria-label="Điều hướng chính">`:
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
| `--floor` (mới, nền sàn mặt bằng) | `#15130f` | `#e6e1d6` |
| `--floor-line` (mới, vạch gạch lát sàn) | `#221f19` | `#d6cfc0` |
| `--wall` (mới, tường bao và tường phòng) | `#5b5243` | `#857a68` |
| `--room-floor` (mới, sàn trong phòng) | `#1f1b15` | `#faf6ee` |
| `--desk` (mới, mặt bàn) | `#6e5a3c` | `#c4a274` |
| `--screen` (mới, màn hình trên bàn) | `#2c4a68` | `#3d5f84` |
| `--board-bg` (mới, nền bảng điện; tối ở cả hai giao diện) | `#060606` | `#161513` |

Bản trước có biến `--room-side` (độ dày phối cảnh); bản này bỏ nó.

- `:root:not([data-theme])` dùng bộ Sáng, và trong `@media (prefers-color-scheme: dark)` dùng bộ Tối. Đây là
  chế độ "Theo hệ thống".
- `[data-theme="dark"] { color-scheme: dark }`, `[data-theme="light"] { color-scheme: light }`.
- Để không chớp màu sai khi tải trang: `index.html` có một script nhỏ trong `<head>` đọc `localStorage["theme"]` và đặt
  `data-theme` trước khi React chạy (giá trị lạ hoặc thiếu → `dark`; `system` → bỏ thuộc tính). Nút giao diện dùng cùng
  quy tắc. Giá trị lưu: `"dark"`, `"light"`, `"system"`.
- **Bảng điện luôn nền tối**, như bảng điện thật ở sàn. Để các class `px-*` vẫn dùng đúng `--up`/`--down`/`--warn`/
  `--muted` (AC-42) mà vẫn đủ tương phản trên nền tối khi đang ở giao diện sáng, `.board` đặt lại các biến này cho cả
  hai giao diện:
  `.board { --text:#f1efe9; --muted:#9b978f; --up:#3fd17f; --down:#ff6464; --warn:#f2c14e; --accent:#f0a640; --line:#262421; }`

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
`<h1 class="office-title">Văn phòng AI</h1>` (18px, 600), `.muted` `"Cập nhật lúc <stamp(now)>"` (ví dụ
`"Cập nhật lúc 13:44 ngày 09/11"`), và ở cuối hàng (`margin-left:auto`) nút chế độ xem (2.5.1).

#### 2.5.1 Nút chế độ xem (3D / Phẳng)

- `<button type="button" class="icon-btn view-toggle">`, cùng kiểu `.icon-btn` của thanh trên cùng.
- Chữ là chế độ **sẽ chuyển sang**: đang 3D → `"Phẳng"`; đang phẳng → `"3D"`. Trước chữ có ký hiệu trong
  `<span aria-hidden="true">`: `"▦ "` khi chữ là "Phẳng", `"⊞ "` khi chữ là "3D".
- `aria-pressed="true"` khi đang 3D, `"false"` khi phẳng. `aria-label`: `"Chế độ xem: 3D. Bấm để chuyển sang Phẳng"` /
  `"Chế độ xem: Phẳng. Bấm để chuyển sang 3D"`.
- Lưu `localStorage["office-view"]` = `"3d"` / `"flat"` mỗi lần bấm. Khi mở màn: đọc giá trị; thiếu, giá trị lạ, hoặc
  `localStorage` ném lỗi → `"3d"`.
- Chỉ hiện khi đã có dữ liệu (lưới đã vẽ) và màn ≥ 1200px: `@media (max-width: 1199px) { .view-toggle { display:none } }`.
  Ẩn không đổi giá trị đã lưu.

#### 2.5.2 Cấu trúc DOM (giống nhau ở cả hai chế độ)

```html
<div class="office office-3d">              <!-- hoặc office-flat -->
  <section class="attention panel" …>       <!-- Cần chú ý -->
  <section class="tower" …>                 <!-- Trung tâm điều hành AI (ngoài mặt bằng) -->
  <section class="agents panel" …>          <!-- Agent -->
  <div class="office-floor">                <!-- mặt bằng -->
    <section class="board" aria-labelledby="board-h">…</section>   <!-- Bảng giá danh mục -->
    <section class="rooms" aria-label="Các phòng">
      <a class="room" data-room="market" href="#/">            <!-- 8 thẻ, đúng thứ tự `rooms` -->
        <h3 class="room-tag">…</h3> <dl class="metrics">…</dl> [<p class="room-note">] [lean-bar]
        <div class="room-foot">                                   <!-- hàng chân, luôn ở đáy thẻ -->
          <div class="desks" aria-hidden="true">                  <!-- trang trí -->
            <span class="desk"><span class="desk-screen"></span></span>   <!-- đúng 3 bàn -->
          </div>
          <span class="arrow" aria-hidden="true">→</span>
        </div>
      </a>
      …
    </section>
  </div>
  <section class="ticker" …>                <!-- Đang diễn ra -->
</div>
```

- Class trên `.office` là `office-3d` khi lựa chọn là 3D và `office-flat` khi phẳng, **bất kể độ rộng màn** (class
  theo lựa chọn; bố cục theo media query, xem 2.5.4).
- Thứ tự DOM trên cố định ở mọi chế độ và mọi độ rộng; vị trí chỉ đặt bằng `grid-area` (AC-34, AC-39).
- `.desks` luôn có trong DOM (mỗi phòng đúng 3 `.desk`, mỗi `.desk` đúng một `.desk-screen`), có `aria-hidden="true"`,
  không chứa gì focus được, `pointer-events: none`. Chỉ CSS quyết định nó hiện hay ẩn.
- Không có lớp nào đè lên mặt bằng. Mọi pseudo-element trang trí (cửa, lối vào, ghế) có `pointer-events:none` và nằm
  trên tường hoặc dưới số liệu, không phủ lên chữ.

#### 2.5.3 Chế độ phẳng (`.office-flat`, và mọi chế độ khi < 1200px)

`.office-floor` và `.rooms` là `display: contents`, nên bảng điện và 8 thẻ phòng là con trực tiếp của lưới `.office`.
`.desks` là `display: none`; thẻ phòng giữ kiểu thẻ (viền 1px, nhãn đè mép trên), không tường dày, không cửa. Bố cục
≥ 1200px (grid 3 cột `repeat(3, minmax(0,1fr))`, `column-gap: 12px`, `row-gap: 22px`):

```
┌──────────────────┬────────────────────────┬──────────────────┐
│  Cần chú ý (2)   │ TRUNG TÂM ĐIỀU HÀNH AI │  Agent  1/7 chạy │   hàng 1
├──────────────────┴────────────────────────┴──────────────────┤
│ BẢNG GIÁ DANH MỤC  Trực tiếp · 10:46 ngày 29/11        6 mã  │   hàng 2, kéo hết 3 cột (AC-44)
│ Mã    Giá    +/-    %    KL    Giá vốn   Lãi/lỗ              │
├──────────────────┬────────────────────────┬──────────────────┤
│ Phòng Thị trường │ Phòng Chiến lược       │ Phòng Phân tích  │   hàng 3
│ Phòng Giao dịch  │ Phòng Rủi ro           │ Phòng Tài khoản  │   hàng 4
│ Phòng Tin tức    │ Phòng Bull & Bear      │   (trống)        │   hàng 5
├──────────────────┴────────────────────────┴──────────────────┤
│ ĐANG DIỄN RA  09:15 · … │ 09:02 · … │ …            [⏸]       │   hàng 6
└───────────────────────────────────────────────────────────────┘
```

`grid-template-areas: "att tower agents" "board board board" "r1 r2 r3" "r4 r5 r6" "r7 r8 ." "tick tick tick"`;
thẻ phòng đặt bằng `.rooms .room:nth-child(n) { grid-area: rN }`, tức là theo thứ tự `rooms` (AC-25). Ô cuối hàng 5
để trống.

#### 2.5.4 Chế độ 3D = mặt bằng nhìn từ trên xuống (`.office-3d`, chỉ trong `@media (min-width: 1200px)`)

```
┌──────────────────┬────────────────────────┬──────────────────┐
│  Cần chú ý (2)   │ TRUNG TÂM ĐIỀU HÀNH AI │  Agent  1/7 chạy │   hàng 1, ngoài mặt bằng
└──────────────────┴────────────────────────┴──────────────────┘
╔════════════════════════════════════════════════════════════════╗  tường bao 8px --wall
║ ┏━━━━━━━━━━━━━┓   ┏━━━━━━━━━━━━━━━━━━━┓   ┏━━━━━━━━━━━━━┓  ║  sàn gạch --floor (ô 32px)
║ ┃Phòng Thị trg┃   ┃Phòng Tin tức      ┃   ┃Phòng P.tích ┃  ║
║ ┃VNINDEX +0,84┃   ┃Mã có tin       3  ┃   ┃Báo cáo    7 ┃  ║
║ ┃▭ ▭ ▭        ┃   ┃▭ ▭ ▭              ┃   ┃▭ ▭ ▭        ┃  ║  ▭ = bàn + màn hình + ghế
║ ┗━━━━━━━━   ━━┛   ┗━━━━━━━   ━━━━━━━━━┛   ┗━━   ━━━━━━━━┛  ║  khe trên tường = cửa
║ ┏━━━━━━━━━━━━━┓   ╭───────────────────╮   ┏━━━━━━━━━━━━━┓  ║
║ ┃Phòng C.lược ┃   │ BẢNG GIÁ DANH MỤC │   ┃Phòng Bull & ┃  ║
║ ┃Quan điểm …     │ Mã  Giá  +/-  % … │      Bear       ┃  ║  cửa hai phòng giữa quay vào bảng
║ ┃▭ ▭ ▭        ┃   │ TCB 21.650 −300 … │   ┃▭ ▭ ▭        ┃  ║
║ ┗━━━━━━━━━━━━━┛   ╰───────────────────╯   ┗━━━━━━━━━━━━━┛  ║
║ ┏━━━━━━━━   ━━┓   ┏━━━━━━━   ━━━━━━━━━┓   ┏━━   ━━━━━━━━┓  ║
║ ┃Phòng G.dịch ┃   ┃Phòng Rủi ro       ┃   ┃Phòng T.khoản┃  ║
║ ┃▭ ▭ ▭        ┃   ┃▭ ▭ ▭              ┃   ┃▭ ▭ ▭        ┃  ║
║ ┗━━━━━━━━━━━━━┛   ┗━━━━━━━━━━━━━━━━━━━┛   ┗━━━━━━━━━━━━━┛  ║
╚═════════════════════════════    ═════════════════════════════╝  khe giữa tường bao dưới = lối vào
┌───────────────────────────────────────────────────────────────┐
│ ĐANG DIỄN RA  …                                         [⏸]   │  dưới mặt bằng
└───────────────────────────────────────────────────────────────┘
```

- `.office-3d`: vẫn 3 cột `repeat(3, minmax(0,1fr))`, `column-gap: 12px`, `row-gap: 22px`,
  `grid-template-areas: "att tower agents" "floor floor floor" "tick tick tick"`. Hàng 1 giống hệt chế độ phẳng, nên
  đổi chế độ không làm nhảy phần trên.
- **Không có transform phối cảnh.** Trong `styles.css`, không quy tắc nào có selector chứa `.office-floor`, `.room`
  hay `.board` dùng `rotateX`, `rotateY`, `rotateZ`, `skew` hay `perspective` (AC-38). Cũng không dùng `translateZ`
  (không có phối cảnh thì nó vô nghĩa). Đây là thay đổi chính so với bản trước.
- **Mặt bằng** `.office-3d .office-floor` (khối mới; trong repo không có gì giống):
  - `grid-area: floor; display: grid; position: relative;`
    `grid-template-columns: minmax(0,1fr) minmax(0,1.5fr) minmax(0,1fr);` (cột giữa 1,5 lần cột bên; AC-39 cần ≥ 1,3)
    `grid-template-areas: "market news analysts" "strategy board debate" "trading risk account";`
    `gap: 18px; padding: 18px;`
  - Sàn gạch: `background-color: var(--floor); background-image: linear-gradient(var(--floor-line) 1px, transparent
    1px), linear-gradient(90deg, var(--floor-line) 1px, transparent 1px); background-size: 32px 32px;`. Khe 18px giữa
    các phòng để lộ sàn gạch, đọc như hành lang.
  - Tường bao: `border: 8px solid var(--wall); border-radius: 4px;` và `box-shadow: inset 0 0 0 1px #0005,
    inset 0 0 24px #0006, 0 10px 28px #0007` (tường đổ bóng vào sàn; cả mặt bằng nổi khỏi trang).
  - Lối vào: `.office-floor::after` là khe 64px ở giữa tường bao dưới (`position:absolute; bottom:-8px;
    left:calc(50% - 32px); width:64px; height:8px; background:var(--floor); pointer-events:none`), hướng về dải
    "Đang diễn ra".
- Vị trí: `.office-3d .rooms { display: contents }`; mỗi thẻ đặt bằng `[data-room="<id>"] { grid-area: <id> }`, bảng
  điện bằng `.office-3d .board { grid-area: board }`. DOM vẫn theo thứ tự `rooms` (AC-34).
- Ý của mặt bằng: hàng trên là thông tin vào (Thị trường, Tin tức, Phân tích); hai bên bảng điện là Chiến lược (kế
  hoạch) và Bull & Bear (tranh luận); hàng dưới là ba phòng "làm" (Giao dịch, Rủi ro, Tài khoản). Mọi phòng mở cửa về
  phía bảng điện: "bảng điện ở giữa văn phòng".
- **Phòng nhìn từ trên** (`.office-3d .room`, ghi đè kiểu thẻ phẳng):
  - Sàn phòng: `background-color: var(--room-floor); background-image: repeating-linear-gradient(90deg, transparent
    0 23px, #00000014 23px 24px)` (vân ván sàn, khác gạch hành lang).
  - Tường: `border: 6px solid var(--wall); border-radius: 3px;` và `box-shadow: inset 0 3px 6px #0005, 0 4px 10px
    #0006` (tường đổ bóng vào trong phòng và xuống hành lang). `padding: 10px 12px 8px; min-height: 150px` (không
    `height`). Mọi chữ nằm trong hộp padding, tức là phía trong tường 6px; khe cửa chỉ khoét vào tường, không chạm chữ.
  - Nhãn phòng `.room-tag` ở 3D nằm **trong** phòng, ở đầu (`margin: 0 0 8px`, vẫn trong luồng), không đè lên
    tường, để tường liền và cửa đặt được ở mọi cạnh. Kiểu chữ/màu của nhãn giữ nguyên; dài thì xuống dòng như 2.5.7.
  - Cửa: `.office-3d .room::after` là một khe trên tường (`content:""; position:absolute; background:var(--floor);
    pointer-events:none`), dài 40px, dày bằng tường (6px), đặt ở cạnh quay về bảng điện:

    | Phòng | Cạnh có cửa | Vị trí khe |
    |---|---|---|
    | `market` | dưới | `bottom:-6px; right:24px; width:40px; height:6px` |
    | `news` | dưới | `bottom:-6px; left:calc(50% - 20px); width:40px; height:6px` |
    | `analysts` | dưới | `bottom:-6px; left:24px; width:40px; height:6px` |
    | `strategy` | phải | `right:-6px; top:calc(50% - 20px); width:6px; height:40px` |
    | `debate` | trái | `left:-6px; top:calc(50% - 20px); width:6px; height:40px` |
    | `trading` | trên | `top:-6px; right:24px; width:40px; height:6px` |
    | `risk` | trên | `top:-6px; left:calc(50% - 20px); width:40px; height:6px` |
    | `account` | trên | `top:-6px; left:24px; width:40px; height:6px` |

    Phòng góc mở cửa ở mép gần cột giữa, để lối đi tới bảng điện ngắn nhất.
  - Bàn làm việc: nằm trong hàng chân `.room-foot` (2.5.7). Ở 3D: `.office-3d .room-foot { justify-content:
    space-between; padding-top: 12px }`; `.office-3d .desks { display:flex; flex-wrap:wrap; gap:14px 12px; min-width:0;
    flex:0 1 auto; padding-bottom:8px }`. Nó nằm trong luồng, **sau** `<dl>`, `note` và thanh tỷ lệ, nên không bao giờ
    đè lên số liệu; phòng hẹp thì bàn xuống hàng thay vì tràn qua tường. Mỗi `.desk`: `flex:none; position:relative;
    width:32px; height:16px; background:var(--desk); border-radius:2px; box-shadow:0 2px 3px #0006`.
    `.desk-screen`: `position:absolute; left:8px; top:2px; width:16px; height:4px; background:var(--screen);
    border-radius:1px`. Ghế `.desk::after`: `position:absolute; left:11px; bottom:-8px; width:10px; height:7px;
    border-radius:5px 5px 3px 3px; background:var(--wall)`. Tĩnh: không phát sáng, không chuyển động.
  - Mũi tên `"→"` ở cuối hàng chân, bên phải hàng bàn (bàn xếp từ trái, ba bàn rộng 120px; mũi tên `flex:none`,
    nên hai thứ không chồng nhau).
  - Các phòng cùng hàng cao bằng nhau nhờ grid `stretch`; vì thẻ là flex dọc và `.room-foot` có `margin-top:auto`,
    hàng chân của mọi phòng trong một hàng nằm cùng một đường đáy.
  - Rê chuột / focus: tường đổi sang `--accent` (`border-color`), sàn phòng sáng lên (`background-color:
    var(--panel)`), `transition: border-color .15s, background-color .15s`. Không nâng, không dịch chuyển. Focus thêm
    `outline: 2px solid var(--accent); outline-offset: 2px`.
- Bảng điện ở 3D: như 2.5.6, cộng bóng xuống sàn `box-shadow: inset 0 0 0 3px #1d1c1a, 0 8px 20px #0009`.
- Các thẻ cùng hàng cao bằng nhau (`align-items: stretch` mặc định của grid). Hàng giữa cao theo bảng điện (tối đa 8
  dòng, 2.5.6) hoặc theo Chiến lược / Bull & Bear nếu chúng cao hơn.
- `@media (prefers-reduced-motion: reduce)`: `.office-floor, .office-floor * { transition: none; animation: none }`
  (gồm cả nhấp nháy giá của bảng điện).
- Đổi chế độ không có hiệu ứng chuyển: bố cục đổi ngay.
- Ở 1200px: nội dung ≈ 948px, sàn trong ≈ 860px, cột bên ≈ 246px, cột giữa ≈ 369px. Bảng điện 7 cột với chữ 12px rộng
  ≈ 360px nên vừa; nếu số dài hơn thì bảng cuộn ngang **trong** khung bảng, trang không có thanh cuộn ngang.

#### 2.5.5 Hàng trên: Trung tâm điều hành, Agent, Cần chú ý

Cùng kiểu ở cả hai chế độ.

**Trung tâm điều hành** `<section class="tower" aria-labelledby="tower-h">`:
- Nền `--panel`, viền 2px `--accent`, `border-radius: 10px`, `padding: 14px 16px`, bóng
  `0 0 0 4px var(--accent-bg)` (một viền sáng tĩnh, không có hiệu ứng chuyển động).
- Nhãn trên `<h2 id="tower-h" class="room-tag">Trung tâm điều hành AI</h2>`, căn giữa.
- Lưới 2×2 `.tower-stats` gồm các ô `.panel` thu nhỏ (nền `--panel-2`), mỗi ô có `.label` + `.big`:
  "Agent đang chạy" → `x/7` (`agents_running/agents_total`); "Cần chú ý" → `attention` (> 0 thì số có màu `--down`);
  "Cảnh báo hôm nay" → `alerts`; "Báo cáo hôm nay" → `reports_today`.
- Dòng chạy lệnh dưới lưới: khi `tower.run?.status === "running"`, hiện chấm `--info` + `"Đang chạy: <command> từ
  <stamp(started_at)>"`, ví dụ `"Đang chạy: morning từ 08:30 ngày 29/11"`. Khi không chạy thì không có dòng này.

**Danh sách agent** `<section class="agents panel" aria-labelledby="agents-h">`:
- Đầu: `<h2 id="agents-h" class="room-tag">Agent</h2>` + `.muted` `"x/7 đang chạy"`.
- `<ul class="agent-list">`, mỗi agent một `<li class="agent state-<state>" title="<detail>">` (không có `title` khi
  `detail == null`): chấm 8px `.dot` (`aria-hidden`) + `name` (flex 1, cắt bằng ellipsis) + nhãn trạng thái `.state`
  (12px, 600, căn phải).
- Màu theo class: `state-ready` → `--up` "Sẵn sàng"; `state-running` → `--info` "Đang chạy"; `state-blocked` →
  `--down` "Bị chặn"; `state-off` → `--muted` "Tắt" (cả dòng mờ: tên cũng `--muted`). Màu luôn đi kèm chữ.
- `blocked` có `detail` thì hiện thêm một dòng `.muted` dưới tên, một dòng, ellipsis.
- Tên do backend gửi. Đề xuất (AC-4 chỉ chốt hai tên): `scan` "Quét giá", `morning` "Báo cáo sáng", `evening`
  "Báo cáo chiều", `collect` "Thu thập dữ liệu", `research` "Phân tích mã", `tcbs` "Đăng nhập TCBS",
  `docgraph` "DocGraph".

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

#### 2.5.6 Bảng điện "Bảng giá danh mục" (thành phần mới `PriceBoard`)

Dashboard có bảng tile, nhưng không có gì giống bảng điện (nền tối cố định, nháy giá, cuộn trong khung), nên đây là
thành phần mới. Nó chỉ đọc `board` của `/api/office` (AC-37); không tải gì thêm.

```html
<section class="board" aria-labelledby="board-h">
  <div class="board-head">
    <h2 id="board-h" class="board-title">Bảng giá danh mục</h2>
    <span class="board-sub" id="board-sub">Trực tiếp · 10:46 ngày 29/11</span>
    <span class="board-count">6 mã</span>
  </div>
  <div class="board-scroll" tabindex="0" aria-labelledby="board-h">
    <table class="board-table" aria-labelledby="board-h" aria-describedby="board-sub">
      <thead><tr>
        <th scope="col">Mã</th><th scope="col">Giá</th><th scope="col" aria-label="Thay đổi">+/-</th>
        <th scope="col" aria-label="Thay đổi phần trăm">%</th><th scope="col" aria-label="Khối lượng nắm giữ">KL</th>
        <th scope="col">Giá vốn</th><th scope="col">Lãi/lỗ</th>
      </tr></thead>
      <tbody>
        <tr class="board-alert">
          <th scope="row"><a href="#/chart/HPG"><span class="board-flag" aria-hidden="true">!</span><span class="sr-only">Có cảnh báo: </span>HPG</a></th>
          <td class="px-down">26.350</td><td class="px-down">−450</td><td class="px-down">−1,68%</td>
          <td>2.000</td><td>27.100</td><td class="px-down">−2,77%</td>
        </tr>
      </tbody>
    </table>
  </div>
  <!-- rows == [] -->
  <p class="board-empty">Chưa nắm giữ mã nào</p>
</section>
```

- **Khung**: `background: var(--board-bg); border: 1px solid #000; border-radius: 8px; padding: 10px 12px;
  box-shadow: inset 0 0 0 3px #1d1c1a; color: var(--text); min-width: 0` (cùng với các biến đặt lại ở 2.2). Nền này
  tối hơn `--floor` ở cả hai giao diện (AC-42).
- **Đầu bảng** `.board-head` (`display:flex; align-items:baseline; gap:10px; flex-wrap:wrap; margin-bottom:6px`):
  - `<h2 class="board-title">Bảng giá danh mục</h2>`: 13px, 700, in hoa bằng CSS (`text-transform: uppercase;
    letter-spacing: .06em`; chữ trong DOM vẫn là "Bảng giá danh mục"), màu `--accent`.
  - Dòng phụ `.board-sub` (11px, `--muted`): `"<nhãn> · <stamp(as_of)>"`, nhãn theo `board.kind`: `live` →
    "Trực tiếp", `last` → "Phiên gần nhất", `close` → "Giá đóng cửa". `kind` hoặc `as_of` là `null` (hoặc kind lạ) →
    `"—"`. Ví dụ `"Trực tiếp · 10:46 ngày 29/11"`, `"Giá đóng cửa · 28/11"`.
  - Số mã `.board-count` (11px, `--muted`, `margin-left:auto`): `"<n> mã"`; không hiện khi `rows == []`.
- **Bảng** `.board-table`: `width:100%; border-collapse:collapse; font-size:12px; font-variant-numeric:tabular-nums;
  white-space:nowrap`.
  - Cột theo thứ tự (AC-41), chữ tiêu đề đúng: "Mã", "Giá", "+/-", "%", "KL", "Giá vốn", "Lãi/lỗ". Ba tiêu đề viết
    tắt có `aria-label` đầy đủ ("Thay đổi", "Thay đổi phần trăm", "Khối lượng nắm giữ"); chữ nhìn thấy không đổi.
  - `th` tiêu đề: 11px, 600, `--muted`, căn phải (riêng "Mã" căn trái), `padding: 4px 6px`, `border-bottom: 1px solid
    var(--line)`, `position: sticky; top: 0; background: var(--board-bg)` (đứng yên khi cuộn).
  - Mỗi dòng `rows` là đúng một `<tr>` trong `<tbody>`, cao 26px, `border-bottom: 1px solid var(--line)`; rê chuột
    nền `#ffffff0d`. Ô "Mã" là `<th scope="row">` căn trái, 700, chứa `<a href="#/chart/<symbol>">` màu `--text`,
    không gạch chân (gạch chân khi rê chuột, outline khi focus). Các ô số căn phải, `padding: 4px 6px`.
  - Giá trị: "Giá" `vnd(price)`; "+/-" `signed(change)`; "%" `pct(change_pct)`; "KL" `vnd(shares)` (số nguyên có dấu
    chấm nhóm); "Giá vốn" `vnd(cost)`; "Lãi/lỗ" `pct(unrealized_pct)`. `null` → `"—"` (các hàm của `format.ts` đã trả
    "—").
  - Màu (AC-42): ô "Giá", "+/-", "%" có class `px-up` khi `change > 0`, `px-down` khi `change < 0`, `px-ref` khi
    `change == 0`, `px-none` khi `change == null`. Ô "Lãi/lỗ" có class theo dấu `unrealized_pct` cùng quy tắc.
    `.px-up{color:var(--up)} .px-down{color:var(--down)} .px-ref{color:var(--warn)} .px-none{color:var(--muted)}`.
    "KL", "Giá vốn" màu `--text`. Không tô màu trần/sàn (không có dữ liệu).
  - Dòng có `alert == true`: class `board-alert`, nền `#f2c14e14`, trước mã có `"!"` (`.board-flag`, `--warn`, 700,
    `aria-hidden`) và chữ ẩn `"Có cảnh báo: "` (`.sr-only`), nên dấu hiệu không chỉ là màu.
- **Cuộn**: `.board-scroll { max-height: 234px; overflow: auto }` (tiêu đề 26px + 8 dòng × 26px). Hơn 8 dòng thì cuộn
  dọc trong khung, tiêu đề cột đứng yên, mặt bằng không cao thêm. Bảng rộng hơn khung (cột giữa hẹp, hoặc 360px) thì
  cuộn ngang trong khung. `.board-scroll` có `tabindex="0"` (cuộn được bằng phím khi tràn) và outline focus như mọi
  control.
- **Rỗng** (`rows == []`): `<tbody>` không có `<tr>`; ngay dưới bảng là `<p class="board-empty">Chưa nắm giữ mã nào</p>`
  (13px, `--muted`, `padding: 16px 0; text-align:center`). Dòng phụ vẫn hiện theo `kind`/`as_of` (thường là "—").
- **Nháy giá** (AC-43): `Office` giữ `price` theo `symbol` của lần tải thành công trước. Ở mỗi lần tải định kỳ thành
  công, mã có mặt ở cả hai lần, cả hai giá khác `null` và giá khác nhau thì ô "Giá" của dòng đó thêm class `flash-up`
  (giá mới lớn hơn) hoặc `flash-down` (nhỏ hơn); 1500ms sau bỏ class. Lần tải đầu, mã mới xuất hiện, giá không đổi, hoặc
  lần tải lỗi: không có class flash. CSS: `.flash-up { animation: flash-up 1.5s ease-out }`, `@keyframes flash-up { from
  { background: #1f7a45 } to { background: transparent } }`; `flash-down` tương tự với `#8a2a2a`. Chữ giữ màu `px-*`.
  Với `prefers-reduced-motion: reduce`: `.flash-up, .flash-down { animation: none }` (class vẫn được đặt, không có
  chuyển động hay nền nhấp nháy).
- Bảng điện giống nhau ở cả hai chế độ và mọi độ rộng; chỉ vị trí (`grid-area`) và bóng đổ ở 3D khác.

#### 2.5.7 Thẻ phòng

`<a class="room" data-room="<id>" href="<href>">` (một thẻ `<a>` thật, nên Enter và bấm chuột đều mở `href`, không cần
JS). Cùng một thành phần cho cả 8 phòng; kiểu 3D ghi đè ở 2.5.4. Kiểu phẳng:
- `display: flex; flex-direction: column; min-width: 0`. Nền `--panel-2`, viền 1px `--line`, `border-radius: 10px`,
  `padding: 0 14px 10px`, `position: relative` (chỉ để đặt khe cửa ở 3D), `min-height: 132px`, chữ `--text`, không
  gạch chân. **Không** có `height`, **không** có `overflow: hidden` (AC-49): nội dung dài làm thẻ cao lên.
- Nhãn phòng `<h3 class="room-tag">` treo lên mép trên nhưng **vẫn trong luồng**: `align-self: flex-start;
  margin: -11px 0 8px` (không `position: absolute`). Nền `--accent-bg`, viền 1px `--accent`, chữ `--accent` 12px đậm
  700, `line-height: 1.35`, `border-radius: 6px`, `padding: 2px 10px`, `max-width: 100%` (100% của hộp nội dung, tức
  là cách mép trái/phải của thẻ đúng bằng padding 14px), `overflow-wrap: anywhere`. Đây là "nhãn cam-vàng" của ảnh.
  Tên dài hơn chiều rộng thẻ thì **xuống dòng** và đẩy các dòng số liệu xuống, không bao giờ đè lên dòng số liệu đầu,
  không rút gọn (nên không cần `title`). `.office` giữ `row-gap` ≥ 20px để phần treo 11px không chạm thẻ phía trên.
- Các số liệu: `<dl class="metrics">` grid `grid-template-columns: minmax(0,1fr) fit-content(60%); gap: 4px 10px;
  min-width: 0`. `<dt>` `--muted` 13px; `<dd>` 14px 600 `tabular-nums`, căn phải; cả hai `min-width: 0;
  overflow-wrap: anywhere`. Vì thế cột giá trị rộng vừa giá trị dài nhất nhưng không quá 60% thẻ, cột nhãn luôn còn ≥
  40%; nhãn dài xuống dòng trong cột của nó; giá trị dài (chuỗi 40 ký tự không khoảng trắng, số tiền 15 chữ số, mã 10
  ký tự) xuống dòng trong cột giá trị. Hai cột là hai ô lưới riêng, nên giá trị không bao giờ đè lên nhãn. Bỏ
  `max-width: 60%` / `justify-self: end` của bản trước trên `dd`.
- `note` (nếu có): `<p class="room-note">` 12px `--warn`, `min-width: 0`, `overflow-wrap: anywhere`, `margin-top: 8px`.
- Hàng chân `<div class="room-foot">`: `display:flex; align-items:flex-end; justify-content:flex-end; gap:8px;
  margin-top:auto; padding-top:6px; min-width:0`. Chứa `.desks` (ẩn ở phẳng) và mũi tên `"→"` (`.arrow`, `.muted`,
  `aria-hidden`, `flex:none`). Mũi tên luôn ở dưới cùng bên phải, **dưới** dòng cuối / note / thanh tỷ lệ, không
  `position: absolute`, nên không đè lên chữ nào.
- Rê chuột / focus: viền `--accent`, nền `--panel`; focus thêm `outline: 2px solid var(--accent); outline-offset: 2px`.

Các khung khác (AC-46) theo cùng quy tắc: `.room-tag` dùng chung `max-width: 100%; min-width: 0;
overflow-wrap: anywhere`; `.sec-head` (đầu Cần chú ý, Trung tâm điều hành, Agent) là flex có `flex-wrap: wrap;
gap: 4px 8px; min-width: 0`, nên nhãn và chữ phụ ("1/7 đang chạy") xuống hàng thay vì tràn; `.tower-stats` dùng
`repeat(2, minmax(0,1fr))`, ô và dòng "Đang chạy: …" có `min-width: 0; overflow-wrap: anywhere`; `.attention`,
`.tower`, `.agents`, `.board` có `min-width: 0`. Tiêu đề bảng điện đã `flex-wrap: wrap` (2.5.6).

Định dạng giá trị (theo `room.id` + `label`, vì `metrics` không có kiểu):

| Phòng · nhãn | Hiển thị |
|---|---|
| market · VNINDEX, VN30 | `pct(v)` với class `pctTone(v)` |
| market · Tăng/giảm | chuỗi như backend gửi, ví dụ `"212/158"` |
| strategy · Quan điểm | chuỗi |
| strategy · Tỷ trọng CP, Mục tiêu | `` `${v}%` ``, như Dashboard đang hiện `exposure_pct` (xem ghi chú cuối) |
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

**Thanh tỷ lệ Bull & Bear** (chỉ phòng `debate`): dưới `<dl>`, một `<div class="lean-bar" aria-hidden="true">` cao
6px, `border-radius: 3px`, `overflow: hidden`, `display:flex`, nền `--line`, gồm 4 đoạn có `flex-grow` bằng
`Nghiêng Bull`, `Trung lập`, `Nghiêng Bear`, `Chưa rõ`, màu lần lượt `--up`, `--muted`, `--down`, `--line`. Chỉ vẽ khi
tổng > 0. Các số đã có trong `<dl>`, nên thanh ẩn với trình đọc màn hình.

`note` của hai phòng mới là `"Chưa có phân tích hôm nay"` khi chưa có báo cáo phân tích (AC-30), hiện như mọi note.

#### 2.5.8 Kiểm tra chữ nằm trong khung bằng trình duyệt (AC-46…AC-48)

jsdom không tính bố cục, nên phần này kiểm bằng trình duyệt thật, trên `mockup.html` và trên app (`#/office`).

1. Mở trang; trong mockup bấm "Chữ dài" (và lặp lại với "Bình thường", "Chưa có record").
2. Với mỗi độ rộng 360, 900 (mockup: "900–1199"; app: cửa sổ 900px), 1200 và 1440px, mỗi chế độ 3D và Phẳng, mỗi
   giao diện Tối và Sáng, dán vào console:

```js
(() => {
  const bad = [];
  for (const box of document.querySelectorAll(".room, .board, .tower, .attention, .agents")) {
    if (!box.offsetParent) continue;                       // khung đang ẩn
    const b = box.getBoundingClientRect(), s = getComputedStyle(box);
    const L = b.left + parseFloat(s.borderLeftWidth) - 1, R = b.right - parseFloat(s.borderRightWidth) + 1;
    const T = b.top + parseFloat(s.borderTopWidth) - 1, B = b.bottom - parseFloat(s.borderBottomWidth) + 1;
    const hang = box.querySelector(":scope > .room-tag, .sec-head > .room-tag");   // nhãn treo: chỉ kiểm trái/phải
    for (const el of box.querySelectorAll(".room-tag, dt, dd, .room-note, .arrow, .desk, .label, .big, .tower-run, .att, .agent, .board-head > *")) {
      if (!el.offsetParent) continue;
      const r = el.getBoundingClientRect();
      const top = el === hang && !box.matches(".office-3d .room") ? r.bottom > T : r.top >= T;
      if (r.left < L || r.right > R || !top || r.bottom > B) bad.push([box.dataset.room || box.className, el.className || el.tagName, el.textContent.trim().slice(0, 30)]);
      if (el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).textOverflow !== "ellipsis") bad.push(["scroll", el.tagName, el.textContent.trim().slice(0, 30)]);
    }
  }
  console.table(bad); return bad.length;
})();
```

   Kết quả phải là `0`. (`.board-table` không nằm trong danh sách vì nó cố ý cuộn trong `.board-scroll`.)
3. Kiểm thêm bằng mắt: nhãn không đè lên dòng số liệu đầu; giá trị không đè nhãn cùng dòng; `→` nằm dưới dòng cuối
   và dưới `note`; ở 3D không chữ nào nằm trên tường hay khe cửa; các phòng cùng hàng cao bằng nhau; trang không có
   thanh cuộn ngang (`document.documentElement.scrollWidth <= innerWidth`).

#### 2.5.9 Đang diễn ra

`<section class="ticker" aria-labelledby="tick-h">`:
- Dải cao 36px, nền `--panel`, viền `--line`, `border-radius: 8px`, `overflow: hidden`.
- Bên trái là nhãn cố định `<h2 id="tick-h" class="ticker-tag">Đang diễn ra</h2>` (11px, in hoa, `--accent`, 700,
  chấm tròn `--down` nhỏ đứng trước như "live").
- Giữa: `<ul class="ticker-track">` các mục `<li>`; mỗi mục là `<a href>` (hoặc `<span>` khi không có `href`) dạng
  `HH:MM · text`: giờ `--muted` `tabular-nums`, chữ `--text`, các mục cách nhau bằng vạch dọc `--line`. Mỗi mục tối đa
  `48ch`, ellipsis, `title` là cả chữ. `HH:MM` lấy bằng regex `(\d{2}):(\d{2})` đầu tiên trong `at`.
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
| **Đang tải** (chưa có dữ liệu, chưa lỗi) | Trong `.content`: tiêu đề "Văn phòng AI" + `<p class="muted" role="status">Đang tải…</p>`. Không vẽ khung xương, không mặt bằng, không nút chế độ xem. |
| **Lỗi lần đầu** (chưa từng có dữ liệu) | Tiêu đề + `<div class="banner bad" role="alert">Không tải được văn phòng: <error>. Đang thử lại mỗi 10 giây.</div>`. Vẫn tải lại theo chu kỳ 10s; có dữ liệu thì banner biến mất. |
| **Lỗi lần sau** (đã có dữ liệu) | Giữ dữ liệu cũ (kể cả bảng điện), trên lưới hiện `<div class="banner" role="status">Số liệu có thể đã cũ — lần tải được cuối lúc HH:MM.</div>` (HH:MM là `now` của lần thành công cuối). Không nháy giá. Lần tải sau thành công thì banner mất. |
| **Thành công** | Như mục 2.5, ở chế độ đang chọn (mặc định 3D = mặt bằng). |
| **Thiếu record** (hệ thống mới) | Đủ 8 phòng; số liệu `null` là "—", bộ đếm là "0"; Phòng Chiến lược note "Chưa có kế hoạch"; Tin tức và Bull & Bear note "Chưa có phân tích hôm nay", "Mã phân tích gần nhất" "—", không có thanh tỷ lệ. Bảng điện: dòng phụ "—", không có `<tr>` dữ liệu, "Chưa nắm giữ mã nào", không có "<n> mã". Cần chú ý "✓ Không có gì cần chú ý". Đang diễn ra "Chưa có hoạt động hôm nay". |
| **Có tài khoản nhưng không giữ mã nào** | Bảng điện: dòng phụ theo `kind`/`as_of` (ví dụ "Trực tiếp · 10:46 ngày 29/11"), "Chưa nắm giữ mã nào". Mã trong kế hoạch chưa mua không lên bảng. |
| **Bảng điện: giá thiếu** | `price` hoặc `ref` `null` (hoặc `ref == 0`): "Giá" (nếu `price` null), "+/-", "%" là "—" màu `--muted` (`px-none`). |
| **Bảng điện: giá tham chiếu** | `change == 0`: ba ô giá màu `--warn` (`px-ref`), "+/-" là "0", "%" là "0,00%". |
| **Bảng điện: có cảnh báo** | Dòng có nền vàng nhạt và "!" trước mã; trình đọc nghe "Có cảnh báo: HPG". |
| **Bảng điện: giá vừa đổi** | Ô "Giá" nháy nền xanh (tăng) hoặc đỏ (giảm) rồi tắt dần trong 1,5 giây. Không nháy khi bật giảm chuyển động. |
| **Bảng điện: hơn 8 mã** | Khung bảng cuộn dọc bên trong, tiêu đề cột đứng yên, "<n> mã" cho biết tổng. Mặt bằng không cao thêm. |
| **Chế độ 3D / Phẳng** | Cùng nội dung, cùng thứ tự Tab; chỉ vị trí, tường/cửa/bàn và bóng khác. Lựa chọn giữ qua tải lại. |
| **Đang chạy lệnh** | Agent tương ứng `state-running` "Đang chạy"; tower có dòng "Đang chạy: <command> từ …". |
| **Lệnh lỗi** | Agent "Bị chặn" + dòng lỗi mờ dưới tên; Cần chú ý có mục bad. |
| **KILL bật** | Phòng Rủi ro: "Khóa lệnh (KILL)" = "Bật" đỏ; Cần chú ý có mục bad. Agent không đổi trạng thái. |
| **Không bấm được** | Màn này không có nút nào bị vô hiệu hóa. Gợi ý "Không tìm thấy" có `aria-disabled="true"`, không chọn được. |
| **Chữ rất dài** | Thẻ phòng (mockup: "Chữ dài"): tên phòng dài xuống dòng trong nhãn cam-vàng và đẩy số liệu xuống; nhãn `dt` dài xuống dòng trong cột trái; giá trị `dd` dài (ví dụ `GIAMTYTRONGCOPHIEUXUONG40PHANTRAMNGAYMAI`, `812.450.000.000.000`, `VNDIAMOND1`) xuống dòng trong cột phải, rộng tối đa 60% thẻ; `note` dài xuống dòng; thẻ cao lên, cả hàng cao theo; `→` và bàn vẫn ở hàng chân dưới cùng. Không chữ nào của thẻ bị rút gọn hay cắt. Tên agent: ellipsis một dòng, `title` là cả chữ. Dòng lỗi agent: một dòng ellipsis. Mục Cần chú ý: xuống dòng (`overflow-wrap: anywhere`). Mục dải tin: tối đa 48ch, ellipsis. Số lớn trên bảng điện: không xuống dòng, bảng cuộn ngang trong khung. |
| **Rất nhiều mục** | Cần chú ý (ví dụ 30 alert "action"): cuộn trong ô sau 260px, số `(30)` ở đầu ô và ở tower. Bảng điện: cuộn sau 8 dòng. Đang diễn ra: backend giới hạn 20. Agent cố định 7, phòng cố định 8. Gợi ý tìm: tối đa 6 mục sidebar + 1 chart. |
| **LLM** | Tải được: "LLM: anthropic". Lỗi/null: "LLM: —". |

## 4. Màn hẹp

Breakpoint có sẵn: 900px và 600px. Thêm 1200px cho màn Văn phòng.

- **≥ 1200px**: chế độ đang chọn — mặt bằng 3D (2.5.4) hoặc lưới phẳng 3 cột (2.5.3). Nút chế độ xem hiện.
- **< 1200px**: luôn là bố cục phẳng, dù `.office` đang có class `office-3d` (mọi quy tắc mặt bằng, tường, cửa, bàn
  nằm trong `@media (min-width: 1200px)`); `.desks` ẩn; nút chế độ xem ẩn; `localStorage["office-view"]` không bị
  đổi. Kéo cửa sổ từ hẹp ra rộng thì mặt bằng quay lại ngay.
- **900–1199px**: lưới 2 cột: `"att att" "tower agents" "board board" "r1 r2" "r3 r4" "r5 r6" "r7 r8" "tick tick"`.
  Bảng điện ở hàng ngay sau hàng của Trung tâm điều hành (AC-44).
- **< 900px**:
  - `.shell` còn một cột. Sidebar thành ngăn kéo `position: fixed; inset: 0 auto 0 0; width: 260px;
    transform: translateX(-100%)`, có lớp phủ `.scrim` (`#0008`) phía sau khi mở. Mở: `translateX(0)`, chuyển động
    `transform .2s ease`, bỏ khi `prefers-reduced-motion`.
  - Nút `"☰"` ở đầu thanh trên cùng: `aria-label="Mở menu"`, `aria-expanded`, `aria-controls="sidebar"`. Trong ngăn kéo
    có nút `"✕"` `aria-label="Đóng menu"` cạnh tiêu đề.
  - Đóng khi: bấm một mục (chuyển màn rồi đóng), bấm lớp phủ, Escape, bấm "✕". Mở thì focus vào mục đang `on` (hoặc mục
    đầu); đóng thì focus về nút "☰". Khi mở, phần còn lại có `inert`.
  - Lưới Văn phòng một cột: `"att" "tower" "board" "agents" "r1" … "r8" "tick"` — Cần chú ý, Trung tâm điều hành, Bảng
    giá danh mục, Agent, 8 phòng, Đang diễn ra. (Agent đứng sau bảng điện để bảng ngay sau tower như AC-44; Agent không
    có gì focus được nên thứ tự Tab không lệch.)
- **< 600px**: thanh trên cùng ẩn nhãn máy chủ; nút giao diện chỉ còn "◐" (vẫn có `aria-label` đầy đủ); ô tìm
  `flex: 1 1 auto`; nhãn LLM giữ. Tower `.tower-stats` vẫn 2×2.
- **360px**: không có thanh cuộn ngang của trang: mọi con của grid dùng `minmax(0,1fr)` / `min-width: 0`; bảng điện
  cuộn ngang trong `.board-scroll` (bảng ≈ 380px, khung ≈ 316px); dải tin `overflow: hidden`; danh sách gợi ý
  `max-width: calc(100vw - 24px)`.

## 5. Trợ năng

- **Thứ tự tab**: liên kết "Bỏ qua tới nội dung" (`.sr-only`, hiện khi focus, tới `<main id="main">`) → (hẹp) "☰" →
  mục sidebar (rộng) → ô tìm → nút giao diện → nội dung màn. Trong Văn phòng: nút chế độ xem (≥ 1200px) → mục Cần chú
  ý → khung cuộn bảng điện → các mã trên bảng điện (từ trên xuống) → 8 thẻ phòng theo thứ tự `rooms` → link dải tin →
  nút dừng dải tin → StatusBar. Tower và Agent không có gì để focus. Thứ tự này giống hệt ở 3D và phẳng. Ở 3D, focus
  đi theo DOM chứ không theo vị trí trên mặt bằng (bảng điện ở giữa được focus trước các phòng); vẫn dễ đoán vì giống
  chế độ phẳng và trình đọc màn hình.
- **Phím tắt**: Ctrl+K / ⌘K focus ô tìm (trong ô tìm, ↓ ↑ Enter Escape như 2.3); Escape đóng ngăn kéo menu. Khung bảng
  điện khi focus cuộn được bằng phím mũi tên.
- **Tên truy cập**: ô tìm "Tìm trang"; nút menu "Mở menu" / "Đóng menu"; nút giao diện
  `"Giao diện: Tối. Bấm để chuyển sang Sáng"` (và tương tự cho Sáng → Theo hệ thống, Theo hệ thống → Tối); nhãn LLM
  `"Mô hình LLM — sâu: …, nhanh: …"`; nút chế độ xem `"Chế độ xem: 3D. Bấm để chuyển sang Phẳng"` /
  `"Chế độ xem: Phẳng. Bấm để chuyển sang 3D"` kèm `aria-pressed`; nút dải tin "Tạm dừng dải tin" / "Chạy dải tin";
  bảng điện: `<section>` và `<table>` có tên "Bảng giá danh mục" (từ `<h2>`), bảng có mô tả là dòng phụ; tiêu đề cột
  viết tắt có `aria-label` ("Thay đổi", "Thay đổi phần trăm", "Khối lượng nắm giữ"); mỗi dòng có tiêu đề dòng là mã
  (`<th scope="row">`), nên trình đọc nghe "HPG, Giá, 26.350"; link mã có tên là mã (thêm "Có cảnh báo: " khi có
  cảnh báo). Mỗi thẻ phòng có tên là nội dung của nó (tên phòng + các dòng số liệu), không có `aria-label` đè.
  Vùng: `<aside>` + `<nav aria-label="Điều hướng chính">`, `<header>`, `<main id="main">`; mỗi ô của Văn phòng là một
  `<section>` có tên lấy từ `<h2>` của nó.
- **Phần trang trí**: `.desks` (bàn, màn hình, ghế), cửa, lối vào, thanh tỷ lệ Bull & Bear đều `aria-hidden` hoặc là
  pseudo-element; trình đọc không nghe thấy chúng.
- **Thứ tự tiêu đề** (theo DOM 2.5.2): `h1` "Văn phòng AI" → `h2` Cần chú ý → `h2` Trung tâm điều hành AI → `h2` Agent
  → `h2` Bảng giá danh mục → `h3` tên 8 phòng (trong `<section aria-label="Các phòng">`) → `h2` Đang diễn ra.
- **Trình đọc nghe khi có thay đổi**: tải định kỳ 10s **không** đọc lại số liệu hay giá (không có `aria-live` trên lưới
  hay bảng điện; nháy giá chỉ để nhìn). Chỉ đọc khi trạng thái tải đổi: "Đang tải…" (`role=status`), lỗi lần đầu
  (`role=alert`), "Số liệu có thể đã cũ…" (`role=status`). Ô tìm có vùng `aria-live="polite"` `.sr-only` đọc
  `"3 gợi ý"` / `"Không tìm thấy"` sau khi gõ. Nút giao diện và nút chế độ xem đổi `aria-label`; đổi chế độ xem không đọc
  gì thêm, vì nội dung không đổi.
- **Đọc được ở 3D**: mặt bằng nhìn thẳng, chữ cùng cỡ và không méo như chế độ phẳng; không có lý do đọc khó vì hình
  học. Phóng to trình duyệt quá mức 1200px CSS thì tự về phẳng.
- **Tương phản** (WCAG AA, chữ thường ≥ 4.5:1): tối `--text` trên `--panel` ≈ 14:1; `--muted` trên `--panel` ≈ 6:1;
  `--accent` trên `--accent-bg` ≈ 7:1; `--info` trên `--panel` ≈ 8:1; `--down` trên `--bad-bg` ≈ 4.6:1. Sáng:
  `--accent` `#9a5a00` trên `#fdf3e1` ≈ 5:1. Trong phòng 3D: `--text` trên `--room-floor` tối ≈ 13:1, sáng ≈ 15:1;
  `--muted` trên `--room-floor` tối ≈ 6:1, sáng ≈ 4.9:1. Bảng điện (nền `#060606`/`#161513`): `#f1efe9` ≈ 17:1;
  `--up` `#3fd17f` ≈ 10:1; `--down` `#ff6464` ≈ 6.5:1; `--warn` `#f2c14e` ≈ 11:1; `--muted` `#9b978f` ≈ 6.5:1. Màu
  giá luôn đi kèm dấu (+/−) trong số; cảnh báo có "!" và chữ ẩn; trạng thái agent và mức Cần chú ý luôn có chữ.
- **Chuyển động**: chỉ có dải tin, ngăn kéo menu, đổi màu tường khi rê chuột ở 3D (.15s) và nháy giá trên bảng điện
  (1,5s, một lần mỗi lần giá đổi). Tất cả tắt khi `prefers-reduced-motion: reduce`. Dải tin dừng khi rê chuột, khi
  focus vào nó, và có nút dừng (WCAG 2.2.2). Nháy giá không lặp, không quá 3 lần mỗi giây (WCAG 2.3.1). Không có phát
  sáng động hay chấm "pulse".
- **Focus luôn thấy được**: mọi `a`, `button`, `input` mới và `.board-scroll` có `:focus-visible { outline: 2px solid
  var(--accent); outline-offset: 2px }`.

## 6. Điểm kiểm tra

UX-1…UX-31 và UX-33…UX-38 giữ như bản trước (một số có chỉnh nhỏ). UX-32, UX-39…UX-45 viết lại theo mặt bằng mới.
UX-46…UX-60 là mới (bảng điện, phòng nhìn từ trên). UX-61…UX-68 là mới ở sửa lần 3 (chữ không tràn khung).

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
13. **UX-13** `styles.css` có biến cho `[data-theme="dark"]`, `[data-theme="light"]` và `:root:not([data-theme])` (sáng, chuyển sang tối trong `@media (prefers-color-scheme: dark)`), với các biến mới `--panel-2`, `--accent`, `--accent-bg`, `--info`, `--floor`, `--floor-line`, `--wall`, `--room-floor`, `--desk`, `--screen`, `--board-bg` theo giá trị trong bảng ở mục 2.2; các biến cũ giữ tên; không còn `--room-side`.
14. **UX-14** `StatusBar` hiện ở cuối nội dung trên mọi màn, không đổi gì bên trong; các màn cũ nằm trong `.content` với `max-width: 1400px`.
15. **UX-15** Dưới 900px sidebar ẩn ngoài màn; nút "☰" có `aria-label="Mở menu"`, `aria-expanded`, `aria-controls="sidebar"`; mở thì có lớp phủ, focus vào mục `on`; bấm một mục, bấm lớp phủ, Escape hoặc nút "✕" ("Đóng menu") thì đóng và focus quay về "☰".
16. **UX-16** Màn Văn phòng có `<h1>` "Văn phòng AI" và dòng "Cập nhật lúc <stamp(now)>".
17. **UX-17** Chưa có dữ liệu thì hiện "Đang tải…" (`role="status"`); lỗi lần đầu thì có banner `.banner.bad` `role="alert"` "Không tải được văn phòng: <error>. Đang thử lại mỗi 10 giây."; lỗi khi đã có dữ liệu thì giữ dữ liệu (kể cả bảng điện) và có banner `.banner` `role="status"` "Số liệu có thể đã cũ — lần tải được cuối lúc HH:MM."; lần tải thành công sau đó xóa banner.
18. **UX-18** Màn tải `/api/office` khi mở, rồi mỗi 10 giây chỉ khi `document.visibilityState === "visible"`, và xóa interval (và mọi timer bỏ class nháy giá) khi unmount; lưới và bảng điện không có `aria-live`.
19. **UX-19** Trung tâm điều hành có tiêu đề "Trung tâm điều hành AI" với viền 2px `--accent`, và bốn ô "Agent đang chạy" `x/7`, "Cần chú ý", "Cảnh báo hôm nay", "Báo cáo hôm nay"; khi `tower.run.status === "running"` thì có dòng "Đang chạy: <command> từ <stamp(started_at)>", còn không thì không có dòng đó.
20. **UX-20** Mỗi phòng là một `<a class="room" href={href}>` với nhãn `<h3 class="room-tag">` cam-vàng, các số liệu trong `<dl>` (nhãn `--muted` bên trái, giá trị đậm căn phải), và `note` nếu có; Enter khi focus và bấm chuột đều tới `href`; không có `aria-label` đè lên nội dung. Ở chế độ phẳng nhãn đè lên mép trên của thẻ.
21. **UX-21** Giá trị phòng: `null` → "—"; VNINDEX/VN30 dùng `pct` với `pctTone`; "Tỷ trọng CP"/"Mục tiêu" hiện `<v>%` như Dashboard; "Xếp hạng ngày" dùng `stamp`; "Tổng tài sản" dùng `vnd`; "Lãi/lỗ chưa chốt"/"Hôm nay" dùng `signed` với `tone`; KILL `true` → "Bật" màu `--down`, `false` → "Tắt" `--muted`.
22. **UX-22** Phòng Chiến lược khi không có ranking hiện note "Chưa có kế hoạch" màu `--warn`.
23. **UX-23** Mỗi agent là một `<li class="agent state-<state>">` gồm chấm màu (`aria-hidden`), `name` và nhãn "Sẵn sàng" / "Đang chạy" / "Bị chặn" / "Tắt" với màu `--up` / `--info` / `--down` / `--muted`; `detail` nằm trong `title` của dòng; agent `blocked` có `detail` thì hiện thêm một dòng mờ ellipsis dưới tên.
24. **UX-24** Ô "Cần chú ý" liệt kê mỗi mục là `<a>` tới `href`, với class `att-bad` (dải trái `--down`, nền `--bad-bg`, chữ ẩn "Nghiêm trọng: ") hoặc `att-warn` (dải `--warn`, nền `--warn-bg`, chữ ẩn "Lưu ý: "); tiêu đề có `(n)` khi n > 0; danh sách cuộn bên trong sau 260px; rỗng thì hiện "✓ Không có gì cần chú ý".
25. **UX-25** Dải "Đang diễn ra" có nhãn cố định "Đang diễn ra" bên trái; mỗi mục là `HH:MM · text` (link khi có `href`), tối đa 48ch với ellipsis và `title`; rỗng thì hiện "Chưa có hoạt động hôm nay".
26. **UX-26** Từ 4 mục trở lên dải tự cuộn ngang (bản sao có `aria-hidden="true"` và link `tabIndex=-1`), dừng khi `:hover`/`:focus-within`, và có nút "Tạm dừng dải tin"/"Chạy dải tin" (`aria-pressed`); với `prefers-reduced-motion: reduce` thì không có animation, không có bản sao, không có nút dừng, và dải cuộn tay được.
27. **UX-27** Chế độ phẳng ≥ 1200px (`.office-flat`): lưới 3 cột `"att tower agents" "board board board" "r1 r2 r3" "r4 r5 r6" "r7 r8 ." "tick tick tick"` — hàng 1 Cần chú ý | Trung tâm điều hành | Agent, hàng 2 bảng điện kéo hết 3 cột, rồi 8 phòng 3 + 3 + 2 theo thứ tự `rooms`, rồi Đang diễn ra; `row-gap` ≥ 20px; `.office-floor` và `.rooms` là `display: contents`; không có `.desk` nào hiện.
28. **UX-28** 900–1199px: 2 cột `"att att" "tower agents" "board board"` rồi 8 phòng 2×4 rồi Đang diễn ra; < 900px: một cột theo thứ tự Cần chú ý, Trung tâm điều hành, Bảng giá danh mục, Agent, 8 phòng, Đang diễn ra. Cả hai khoảng giống nhau dù class là `office-3d` hay `office-flat`, và không có tường dày, cửa hay bàn.
29. **UX-29** Ở 360px trang không có thanh cuộn ngang (bảng điện cuộn ngang trong khung của nó); dưới 600px nhãn máy chủ bị ẩn và nút giao diện chỉ còn "◐" (vẫn giữ `aria-label` đầy đủ).
30. **UX-30** Có liên kết "Bỏ qua tới nội dung" (ẩn tới khi focus) dẫn tới `<main id="main">`; mọi control mới và `.board-scroll` có `:focus-visible` outline 2px `--accent`; thứ tự tab đúng như mục 5.
31. **UX-31** Màn Văn phòng không có nút nào chạy lệnh, đặt lệnh hay ghi dữ liệu; mọi thứ bấm được đều là link hash (kể cả mã trên bảng điện).
32. **UX-32** Các chuyển động duy nhất là ngăn kéo menu, dải tin, đổi màu tường/sàn phòng khi rê chuột ở 3D (.15s) và nháy giá (1,5s, không lặp); tất cả tắt khi `prefers-reduced-motion: reduce`; tower không có hiệu ứng động; đổi 3D ⇄ Phẳng không có hiệu ứng chuyển; không có thẻ nào nâng lên hay dịch chuyển.
33. **UX-33** Màn Văn phòng có đúng 8 thẻ `<a class="room" data-room="<id>">`, trong DOM theo thứ tự `market`, `strategy`, `analysts`, `trading`, `risk`, `account`, `news`, `debate`; nhãn là "Phòng Tin tức" và "Phòng Bull & Bear"; cả hai link tới `#/control`.
34. **UX-34** Phòng Tin tức hiện ba dòng "Mã có tin hôm nay", "Mã có tâm lý hôm nay" (số nguyên) và "Mã phân tích gần nhất" (chuỗi, `null` → "—"); Phòng Bull & Bear hiện năm dòng "Phiên tranh luận", "Nghiêng Bull", "Trung lập", "Nghiêng Bear", "Chưa rõ" là số nguyên, với "Nghiêng Bull" > 0 có class `up` và "Nghiêng Bear" > 0 có class `down`; bằng 0 thì không có màu.
35. **UX-35** Bull & Bear có thanh `.lean-bar` `aria-hidden="true"` gồm 4 đoạn Bull/Trung lập/Bear/Chưa rõ tỷ lệ theo số đếm (màu `--up`/`--muted`/`--down`/`--line`), chỉ vẽ khi tổng > 0.
36. **UX-36** Khi chưa có phân tích hôm nay, cả hai phòng mới hiện note "Chưa có phân tích hôm nay" màu `--warn`, các bộ đếm "0", "Mã phân tích gần nhất" là "—", không có thanh tỷ lệ.
37. **UX-37** `.office-head` có nút `.view-toggle` ở cuối hàng: chữ "Phẳng" khi đang 3D và "3D" khi đang phẳng (ký hiệu đi kèm nằm trong `aria-hidden`), `aria-pressed="true"` khi 3D, `aria-label` "Chế độ xem: 3D. Bấm để chuyển sang Phẳng" / "Chế độ xem: Phẳng. Bấm để chuyển sang 3D"; nút chỉ có khi lưới đã vẽ (không có khi "Đang tải…" hay lỗi lần đầu).
38. **UX-38** `.office` có class `office-3d` khi lựa chọn là 3D và `office-flat` khi phẳng; bấm nút đổi class ngay, ghi `localStorage["office-view"]` = `"3d"` / `"flat"`; tải lại giữ lựa chọn; thiếu, giá trị lạ hoặc `localStorage` lỗi thì là 3D; đổi chế độ không đổi hash và không tải lại `/api/office`.
39. **UX-39** DOM trong `.office` theo thứ tự: Cần chú ý, Trung tâm điều hành, Agent, `.office-floor` (chứa `<section class="board">` rồi `<section class="rooms" aria-label="Các phòng">`), Đang diễn ra; DOM giống hệt ở hai chế độ, và thứ tự Tab (nút chế độ xem → Cần chú ý → khung bảng điện → mã trên bảng → 8 phòng theo `rooms` → dải tin) cũng vậy.
40. **UX-40** Ở 3D và ≥ 1200px: hàng 1 là Cần chú ý | Trung tâm điều hành | Agent, ngoài `.office-floor`; `.office-floor` là lưới 3×3 `"market news analysts" "strategy board debate" "trading risk account"` với `grid-template-columns: minmax(0,1fr) minmax(0,1.5fr) minmax(0,1fr)` (cột giữa ≥ 1,3 lần cột bên); thẻ đặt bằng `grid-area` theo `data-room`, bảng điện bằng `grid-area: board`; Đang diễn ra nằm dưới mặt bằng.
41. **UX-41** Trong `styles.css`, không quy tắc nào có selector chứa `.office-floor`, `.room` hay `.board` dùng `rotateX`, `rotateY`, `rotateZ`, `skew`, `perspective` hay `translateZ`; chữ ở 3D nằm ngang, cùng cỡ với chế độ phẳng.
42. **UX-42** Ở 3D, `.office-floor` có nền `--floor` với lưới gạch `background-image` hai `linear-gradient` `--floor-line`, ô 32px; tường bao `border: 8px solid var(--wall)`; bóng `inset` và bóng đổ ngoài; một khe lối vào 64px ở giữa tường dưới (`::after`, `pointer-events:none`).
43. **UX-43** Ở 3D, mỗi thẻ phòng có sàn `--room-floor` với vân ván, tường `border: 6px solid var(--wall)`, nhãn `.room-tag` nằm trong phòng (không đè lên tường), và một khe cửa 40px (`::after` màu `--floor`, `pointer-events:none`) ở đúng cạnh trong bảng ở mục 2.5.4 (hàng trên: cạnh dưới; hàng dưới: cạnh trên; `strategy`: cạnh phải; `debate`: cạnh trái).
44. **UX-44** Dưới 1200px bố cục luôn phẳng dù class là `office-3d` (mọi quy tắc mặt bằng nằm trong `@media (min-width: 1200px)`), `.desks` ẩn, nút chế độ xem ẩn, và `localStorage["office-view"]` không bị ghi; ở 360px không có thanh cuộn ngang.
45. **UX-45** Ở 3D và cửa sổ 1200px, trang không có thanh cuộn ngang; bấm vào bất kỳ điểm nào trên một phòng (kể cả chỗ có bàn hay cửa) mở `href` của đúng phòng đó; rê chuột/focus một phòng chỉ đổi màu tường sang `--accent` và sàn sang `--panel`.
46. **UX-46** Mỗi thẻ phòng chứa `<div class="desks" aria-hidden="true">` với đúng 3 `.desk`, mỗi `.desk` có đúng một `.desk-screen`; không phần tử nào trong `.desks` focus được; `.desks` có `pointer-events: none`, nằm sau `<dl>`/note/thanh tỷ lệ trong luồng (không `position:absolute` lên số liệu), chỉ hiện ở 3D ≥ 1200px.
47. **UX-47** Có `<section class="board" aria-labelledby="board-h">` với `<h2 id="board-h">` "Bảng giá danh mục"; ở 3D ≥ 1200px nó nằm trong `.office-floor` ở ô giữa; ở phẳng ≥ 1200px nó kéo hết 3 cột ngay sau hàng Trung tâm điều hành; dưới 1200px nó ngay sau Trung tâm điều hành.
48. **UX-48** Dòng phụ của bảng điện là "Trực tiếp · <stamp(as_of)>", "Phiên gần nhất · <stamp(as_of)>" hoặc "Giá đóng cửa · <stamp(as_of)>" theo `board.kind` = `live` / `last` / `close`; `kind` hoặc `as_of` `null` thì dòng phụ là "—"; có `rows` thì bên phải đầu bảng ghi "<n> mã".
49. **UX-49** Bảng điện là một `<table>` có tiêu đề cột đúng thứ tự "Mã", "Giá", "+/-", "%", "KL", "Giá vốn", "Lãi/lỗ" (`th scope="col"`; ba cột viết tắt có `aria-label` "Thay đổi", "Thay đổi phần trăm", "Khối lượng nắm giữ"); mỗi phần tử `rows` là đúng một `<tr>` trong `<tbody>`, theo thứ tự backend gửi; ô mã là `<th scope="row">` chứa link `#/chart/<symbol>`.
50. **UX-50** Định dạng ô: "Giá", "KL", "Giá vốn" dùng `vnd`; "+/-" dùng `signed`; "%" và "Lãi/lỗ" dùng `pct`; `null` hiện "—".
51. **UX-51** Ô "Giá", "+/-", "%" có class `px-up` khi `change > 0`, `px-down` khi `change < 0`, `px-ref` khi `change == 0`, `px-none` khi `change` là `null`; ô "Lãi/lỗ" có class theo dấu `unrealized_pct` cùng quy tắc; CSS cho bốn class lần lượt là `var(--up)`, `var(--down)`, `var(--warn)`, `var(--muted)`.
52. **UX-52** Nền bảng điện là `var(--board-bg)` (`#060606` tối, `#161513` sáng), tối hơn `--floor` ở cả hai giao diện; `.board` đặt lại `--text`, `--muted`, `--up`, `--down`, `--warn`, `--accent`, `--line` theo mục 2.2; số trong bảng `font-variant-numeric: tabular-nums`, không xuống dòng.
53. **UX-53** Dòng có `alert == true` có class `board-alert`, ký hiệu "!" `aria-hidden` trước mã và chữ ẩn "Có cảnh báo: " trong link mã; dòng không cảnh báo không có cả hai.
54. **UX-54** `rows == []` thì `<tbody>` không có `<tr>`, có đoạn "Chưa nắm giữ mã nào", và không có "<n> mã".
55. **UX-55** Sau lần tải định kỳ thành công, mã có ở cả hai lần, giá khác `null` và khác nhau thì ô "Giá" có class `flash-up` (tăng) hoặc `flash-down` (giảm), bỏ đi sau 1500ms; lần tải đầu, mã mới, giá không đổi hoặc lần tải lỗi thì không có class flash.
56. **UX-56** `flash-up`/`flash-down` là animation nền 1,5s chạy một lần (`#1f7a45` / `#8a2a2a` → trong suốt); với `prefers-reduced-motion: reduce` thì `animation: none` cho cả hai class.
57. **UX-57** `.board-scroll` có `max-height: 234px` và `overflow: auto`, `tabindex="0"`; với hơn 8 dòng bảng cuộn bên trong, tiêu đề cột `position: sticky; top: 0` có nền `--board-bg`; mặt bằng không cao thêm; bảng rộng hơn khung thì cuộn ngang trong khung.
58. **UX-58** Mã trong kế hoạch nhưng chưa nắm giữ không xuất hiện trên bảng điện (bảng chỉ vẽ `board.rows`; frontend không lấy thêm tile nào).
59. **UX-59** Thứ tự tiêu đề đúng như mục 5: `h1` → `h2` Cần chú ý → `h2` Trung tâm điều hành AI → `h2` Agent → `h2` Bảng giá danh mục → `h3` × 8 → `h2` Đang diễn ra.
60. **UX-60** Bảng điện giống hệt (cùng cột, cùng dòng, cùng class) ở 3D, phẳng và mọi độ rộng; chỉ vị trí và bóng đổ khác.
61. **UX-61** Ở 360, 900, 1200 và 1440px, chế độ 3D và Phẳng, giao diện Tối và Sáng, ở các trạng thái "Bình thường", "Chưa có record" và "Chữ dài" của mockup (và trên app thật), đoạn kiểm ở mục 2.5.8 trả `0`: mọi `.room-tag`, `dt`, `dd`, `.room-note`, `.arrow`, `.desk` nằm trong hộp padding của thẻ phòng chứa nó (sai ≤ 1px; nhãn treo ở chế độ phẳng chỉ được vượt mép trên), và không phần tử chữ nào có `scrollWidth > clientWidth` trừ khi nó cố ý dùng ellipsis.
62. **UX-62** Nhãn `.room-tag` của Cần chú ý, Trung tâm điều hành, Agent và tiêu đề bảng điện không dài quá mép trái/phải của khung ở cả bốn độ rộng; `.room-tag` có `max-width: 100%`, `min-width: 0`, `overflow-wrap: anywhere`; `.sec-head` có `flex-wrap: wrap`.
63. **UX-63** Trong thẻ phòng, nhãn phòng nằm trong luồng (không `position: absolute`); ở chế độ phẳng nó treo lên viền bằng `margin-top: -11px`; tên dài hơn thẻ thì xuống dòng (không rút gọn) và dòng số liệu đầu bắt đầu dưới nhãn, không bị đè.
64. **UX-64** `.metrics` là grid `minmax(0,1fr) fit-content(60%)`; `dt` và `dd` có `min-width: 0` và `overflow-wrap: anywhere`; `dd` không còn `max-width: 60%`. Với "Chữ dài": nhãn "Tăng/giảm toàn thị trường hôm nay (HOSE + HNX + UPCoM)" xuống dòng trong cột trái; giá trị 40 ký tự không khoảng trắng, "812.450.000.000.000", "+124.310.000.000.000" và "VNDIAMOND1" xuống dòng trong cột phải; không giá trị nào đè lên nhãn cùng dòng.
65. **UX-65** `note` (`.room-note`) có `overflow-wrap: anywhere` và xuống dòng trong thẻ; mũi tên `→` nằm trong `<div class="room-foot">` ở đáy thẻ (flex, `margin-top: auto`), không `position: absolute`, luôn ở dưới dòng số liệu cuối, `note` và thanh tỷ lệ.
66. **UX-66** `.room` là flex dọc, có `min-width: 0` và `min-height` (phẳng 132px, 3D 150px), không có `height` cố định và không có `overflow: hidden`; mọi cột lưới của `.office` và `.office-floor` dùng `minmax(0, …)`; việc rút gọn chữ (nếu có ở nơi khác) chỉ bằng `text-overflow: ellipsis` trên phần tử chữ kèm `title`.
67. **UX-67** Ở 3D ≥ 1200px: mọi chữ của phòng nằm phía trong tường 6px, không chữ nào nằm trên khe cửa; `.desks` nằm trong `.room-foot` sau số liệu, có `flex-wrap: wrap` và `min-width: 0` (phòng hẹp thì bàn xuống hàng, không tràn qua tường, không chồng lên chữ hay `→`); các phòng cùng một hàng của lưới 3×3 cao bằng nhau và hàng chân của chúng cùng đường đáy.
68. **UX-68** Ở 3D 1200px với "Chữ dài", bảng điện ở ô giữa vẫn cuộn trong `.board-scroll` (không làm cột bên hẹp lại: cột bên vẫn `minmax(0,1fr)` ≈ 246px) và trang không có thanh cuộn ngang; ở 360px cũng vậy.

---

### Ghi chú gửi đội (chỗ lệch giữa ảnh và yêu cầu)

- Ảnh có nút "Duyệt", tên thương hiệu, ảnh văn phòng render và mục sidebar CRM/Marketing/Video. Thiết kế này theo
  requirements và bỏ hết những thứ đó.
- Ảnh là văn phòng isometric chụp góc cao, hơi xoay chéo. Theo góp ý mới nhất và AC-38, thiết kế nhìn **thẳng** từ
  trên xuống (không xoay, không nghiêng). Chiều sâu chỉ đến từ tường, bóng và sàn, nên chữ đọc được như chế độ phẳng.
  Trong ảnh khu giữa là "AI Control Tower"; ở đây ô giữa là bảng điện như người phụ trách yêu cầu, còn Trung tâm điều
  hành lên hàng trên (AC-39).
- AC-21 nói "số phần trăm hiện theo `pct`". `pct` nhân 100, nên dùng đúng với `VNINDEX`/`VN30` (tỷ lệ). Nhưng
  `plan.exposure_pct`/`target_pct` đã là phần trăm (Dashboard đang hiện `` `${exposure_pct}%` ``). Thiết kế hiện hai giá
  trị này giống Dashboard (UX-21).
- `unrealized_pct` (từ `pnl.py`) là tỷ lệ (`gain / basis`), nên "Lãi/lỗ" dùng `pct` đúng như AC-41.
- AC-41 không nói định dạng "KL"; thiết kế dùng `vnd` (số nguyên có dấu chấm nhóm, không có đơn vị).
- Ở 3D, thứ tự Tab theo DOM (bảng điện rồi `rooms`, AC-34), không theo vị trí trên mặt bằng. Đây là điều AC-34 yêu
  cầu, không phải lỗi.
- Dưới 900px, Agent đứng sau bảng điện (thay vì ngay sau tower như AC-25 cũ) vì AC-44 yêu cầu bảng "ngay sau Trung tâm
  điều hành".
- AC-49 lấy ví dụ `max-width: calc(100% - 24px)` cho `.room-tag`. Trong thiết kế này nhãn nằm trong luồng, nên `100%` là
  chiều rộng hộp nội dung của thẻ (đã trừ padding 14px mỗi bên ở phẳng, 12px + tường 6px ở 3D); nhãn vì thế luôn cách
  mép khung ít nhất bằng padding. Thiết kế dùng `max-width: 100%`, đúng ý AC-49 ("không vượt khung").
- AC-47 cho phép xuống dòng hoặc rút gọn. Thiết kế chọn **xuống dòng** cho mọi chữ trong thẻ phòng (nhãn, `dt`, `dd`,
  `note`) để không mất chữ và không cần `title`; chỉ tên agent và mục dải tin dùng ellipsis kèm `title` như trước.
