# t39: thiết kế liên kết sâu vào Dashboard và Điều khiển

Nguồn: `docs/office/t39/requirements.md` (AC-1…AC-37). Không có ảnh thiết kế đầu vào. Thiết kế này không thêm màn hay
thành phần nhìn thấy mới: nó chỉ quy định **chỗ** màn mở ra, **cách** một khối hay một dòng được làm nổi, và những gì
người dùng bàn phím / trình đọc màn hình nhận được. Mọi màu, khoảng cách, chữ dùng lại từ `ui/src/styles.css`.

Thuật ngữ (theo requirements §3): *phần tử đích* là phần tử được cuộn tới; *làm nổi* = `tabindex="-1"` + là
`document.activeElement` + có class `deep-target` + đã gọi `scrollIntoView`.

---

## 1. Màn hình và luồng

Không có màn mới. Có hai màn đích, mỗi màn có một trạng thái "mở thường" (như hiện nay) và các trạng thái "mở sâu":

| Liên kết | Màn | Kết quả nhìn thấy |
|---|---|---|
| `#/control?report=<name>` | Điều khiển | Báo cáo `<name>` hiện ở cột nội dung giữa, như khi bấm mục đó. Không cuộn, không làm nổi. |
| `#/control?filter=<loại>` | Điều khiển | Nút lọc `<loại>` có `chip-active`; danh sách chỉ còn loại đó. Không cuộn, không làm nổi. |
| `#/control?section=run` | Điều khiển | Khối nút lệnh `.control-buttons` được làm nổi. |
| `#/control?section=login` | Điều khiển | Banner đăng nhập `.control-login` được làm nổi (chỉ khi banner đang hiện). |
| `#/control?section=reports` | Điều khiển | Khối danh sách báo cáo `.control-reports` được làm nổi. |
| `#/?section=holdings` | Dashboard | Bảng danh mục `.dashboard-table` được làm nổi. |
| `#/?section=alerts` | Dashboard | Khối `.dashboard-alerts` được làm nổi. |
| `#/?section=market` | Dashboard | Khối `.dashboard-market` được làm nổi. |
| `#/?symbol=<SYM>` | Dashboard | Dòng `<tr>` của mã trong bảng danh mục được làm nổi. |

Luồng khi mở một liên kết sâu:

1. `App.tsx` chọn màn theo phần trước `?` (không đổi) và đánh dấu mục thanh bên (không đổi).
2. Màn hiện "Đang tải…" như hiện nay. **Không có gì được làm nổi lúc này** và không có chữ mới nào.
3. Khi dữ liệu chính đã có (Điều khiển: `status`; Dashboard: `overview`), màn render đầy đủ, rồi trong cùng lượt
   (sau khi DOM đã gắn, tức trong `useEffect`) áp dụng tham số:
   - `filter` → đặt bộ lọc ngay ở lần render đầu có dữ liệu (không có khoảnh khắc "Tất cả" rồi nhảy).
   - `report` → chờ thêm danh sách `/api/reports` tải xong lần đầu; nếu khớp `Report.name` thì chọn như bấm.
   - `section` / `symbol` → làm nổi phần tử đích (§2.3).
4. Sau 2000 ms class `deep-target` được gỡ: viền/nhịp sáng biến mất, focus vẫn ở phần tử đích.
5. Người dùng dùng màn như bình thường. Tab tiếp theo đi tới phần tử có thể focus kế tiếp sau phần tử đích trong thứ tự
   DOM (ví dụ từ khối `run` → nút "Morning"; từ dòng `FPT` → dòng tiếp theo không focus được nên tới phần tử focus được kế
   tiếp sau bảng).

Áp dụng **một lần cho mỗi giá trị hash**: màn nhớ chuỗi hash đã áp dụng; làm mới định kỳ (`REFRESH_MS`, poll lệnh, 120 s
tài khoản, `/api/overview`) không áp dụng lại. Khi hash đổi mà vẫn cùng màn (sự kiện `hashchange`, AC-36), tham số
mới được áp dụng theo đúng luồng trên (bước 3, không qua "Đang tải…" vì dữ liệu đã có). Nếu hash mới không còn
`filter`, bộ lọc **giữ nguyên** giá trị hiện tại (không đặt lại về `all`) — chỉ tham số có mặt và hợp lệ mới tác động.

Tham số sai / không tồn tại / phần tử đích không có trong DOM: bỏ qua lặng lẽ. **Không** hiện banner, toast hay chữ
lỗi nào; màn trông y hệt khi không có tham số.

Ưu tiên khi kết hợp:
- Điều khiển: `report`, `filter`, `section` độc lập; cả ba cùng áp dụng. Chỉ `section` gây cuộn/focus.
  `report` mở được kể cả khi loại báo cáo không thuộc bộ lọc đang chọn (chọn báo cáo không phụ thuộc danh sách lọc,
  như hiện nay).
- Dashboard: `symbol` hợp lệ thắng `section` (chỉ dòng được làm nổi). `symbol` sai → dùng `section` nếu hợp lệ.

Thanh bên: không thay đổi gì; `nav-item on` + `aria-current="page"` theo phần trước `?` như hiện nay.

---

## 2. Bố cục và thành phần

### 2.1 Module dùng chung `ui/src/hashParams.ts` (không nhìn thấy)

- `hashParams(hash = window.location.hash): URLSearchParams` — lấy phần sau dấu `?` **đầu tiên**; không có `?` →
  `URLSearchParams` rỗng. Bọc trong `try/catch`, lỗi giải mã → coi như rỗng cho khoá hỏng, không ném.
- `useHashParams()` — hook trả `{ params, hash }`, cập nhật khi `hashchange`. `hash` là chuỗi gốc để làm khoá
  "đã áp dụng".
- `revealTarget(el: HTMLElement)` — cơ chế làm nổi dùng chung (§2.3). Đặt cùng file hoặc `deepTarget.ts`; người lập
  kế hoạch chọn, nhưng Điều khiển và Dashboard gọi **cùng một** hàm.

### 2.2 Đánh dấu phần tử đích

Mỗi khối có thể là đích có `data-section`. Không đổi class, không đổi bố cục hiện có.

**Điều khiển (`ControlView`)**

| Khối | Phần tử | Thêm vào |
|---|---|---|
| run | `<div className="control-buttons">` | `data-section="run"`, `role="group"`, `aria-label="Chạy lệnh"` |
| login | `<div className="control-login banner bad" role="alert">` | `data-section="login"`, `aria-labelledby` trỏ tới `<span id="control-login-msg">` chứa câu cảnh báo hiện có |
| reports | `<div className="control-reports">` → đổi thẻ thành `<section className="control-reports">` | `data-section="reports"`, `aria-label="Danh sách báo cáo"` |

Ghi chú: `aria-label` trên `<div>` không vai trò bị trình đọc màn hình bỏ qua, nên khối `run` cần `role="group"` và khối
`reports` đổi thành `<section>` (CSS chỉ dựa vào class nên không đổi giao diện). Banner đăng nhập dùng
`aria-labelledby` thay vì `aria-label` để tên đọc ra chính là câu đang hiện ("⚠ Chưa đăng nhập TCBS", "⚠ Đăng nhập
TCBS đã hết hạn", "⚠ Phiên TCBS có vấn đề — đăng nhập lại") và không che nội dung `role="alert"`.

**Dashboard (`DashboardView` / `HoldingsTable`)**

| Khối | Phần tử | Thêm vào |
|---|---|---|
| holdings | `<table className="dashboard-table">` | `data-section="holdings"`, `aria-label="Danh mục"` |
| alerts | `<section className="dashboard-alerts" aria-label="Cảnh báo">` | `data-section="alerts"` (giữ nhãn) |
| market | `<section className="dashboard-market" aria-label="Thị trường">` | `data-section="market"` (giữ nhãn) |
| dòng mã | `<tr key={t.symbol}>` | `data-symbol={t.symbol}` (để tìm dòng; so khớp `toUpperCase()` cả hai phía) |

Dòng `<tr>` không cần `aria-label`: khi nhận focus, trình đọc đọc nội dung dòng ("FPT, 95.000, +1,2 %, …") vì `<tr>`
có vai trò `row` lấy tên từ nội dung. `onClick` của dòng (mở `#/chart/<SYM>`) giữ nguyên.

`tabIndex={-1}` **không** render sẵn trên các phần tử trên; `revealTarget` gán `el.tabIndex = -1` chỉ cho phần tử
được chọn làm đích, ngay trước khi focus (AC-33). Thuộc tính ở lại sau đó (giá trị `-1` không đưa phần tử vào thứ tự
Tab).

### 2.3 `revealTarget(el)` — hành vi

Theo đúng thứ tự:

1. Nếu đang có phần tử khác mang `deep-target` (do liên kết trước), gỡ class đó và huỷ hẹn giờ cũ.
2. `el.tabIndex = -1` (nếu chưa có `tabindex`).
3. `el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" })`, với
   `reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches` (dùng lại hằng `REDUCED_MOTION` của
   `Office.tsx`, chuyển sang module dùng chung hoặc import). **Luôn `block: "start"`** cho cả khối lẫn dòng.
4. `el.focus({ preventScroll: true })` — không để focus tự cuộn chồng lên cuộn mượt.
5. `el.classList.add("deep-target")`; nếu muốn chạy lại hiệu ứng cho cùng phần tử, gỡ class, đọc `el.offsetWidth`,
   rồi thêm lại.
6. `setTimeout(() => el.classList.remove("deep-target"), 2000)`; hẹn giờ bị huỷ khi component unmount. Focus không bị
   đụng tới.

Vì thanh trên (`.topbar`) dính ở đầu và cao 48 px, `block: "start"` sẽ che mép trên phần tử; bù bằng CSS
`scroll-margin-top: 64px` (48 px thanh + 16 px khoảng thở = `padding-top` của `.content`).

### 2.4 CSS (thêm vào `ui/src/styles.css`, ngay sau khối `/* Control */` hoặc cuối phần thường, **trước** khối
`@media (prefers-reduced-motion: reduce)` cuối file)

```css
/* Deep link target (t39) */
[data-section], .dashboard-table tr[data-symbol] { scroll-margin-top: 64px; }
.deep-target { outline: 2px solid var(--accent); outline-offset: 2px; animation: deep-pulse 2s ease-out; }
@keyframes deep-pulse { from { box-shadow: 0 0 0 6px var(--accent-bg); } to { box-shadow: 0 0 0 0 transparent; } }
/* a table row cannot hold a box-shadow: tint its cells instead, and keep the outline inside the table */
.dashboard-table tr.deep-target { outline-offset: -2px; animation: none; }
.dashboard-table tr.deep-target > td { animation: deep-row 2s ease-out; }
@keyframes deep-row { from { background: var(--accent-bg); } to { background: transparent; } }
/* focus stays on the target after the highlight; a plain region needs no ring of its own */
[data-section]:focus:not(.deep-target), .dashboard-table tr:focus:not(.deep-target) { outline: none; }
```

Thêm vào khối `@media (prefers-reduced-motion: reduce)` **hiện có** ở cuối file (sau `@keyframes ticker`, theo
`officeStyles.test.ts`):

```css
  .deep-target, .dashboard-table tr.deep-target > td { animation: none; transition: none; }
  .dashboard-table tr.deep-target > td { background: var(--accent-bg); }
```

Tức là khi giảm chuyển động: viền cam tĩnh 2 px vẫn hiện trong 2000 ms (và ô của dòng có nền `--accent-bg` tĩnh),
không có nhịp sáng, không cuộn mượt; sau 2000 ms viền biến mất tức thì (không mờ dần).

Kích thước nhìn thấy: viền `outline 2px var(--accent)` cách 2 px ngoài khung bo 8 px của `.panel`-like (outline theo
bo góc ở trình duyệt hiện đại); nhịp sáng là vòng `--accent-bg` 6 px mờ dần trong 2 s. Không có thay đổi kích thước,
không dịch chuyển bố cục.

---

## 3. Các trạng thái

| Trạng thái | Điều khiển | Dashboard | Chữ hiển thị |
|---|---|---|---|
| Không tham số / tham số lạ (`?foo=bar`) | Như hiện nay | Như hiện nay | Không đổi |
| Đang tải | "Đang tải…" (như hiện nay); không làm nổi, không focus | "Đang tải…"; không làm nổi | `Đang tải…` |
| Lỗi tải lần đầu | "Không đọc được dữ liệu: <lỗi>"; tham số chờ, áp dụng khi lần tải sau thành công (vẫn một lần) | như trên | `Không đọc được dữ liệu: …` (không đổi) |
| `report` hợp lệ | Báo cáo mở ở cột giữa; trong khi tải nội dung cột giữa giữ chữ "Sẵn sàng. Bấm Morning hoặc Evening để bắt đầu." như khi bấm tay hiện nay | — | Nội dung báo cáo |
| `report` không khớp / rỗng / `/api/reports` lỗi | Không chọn gì, không gọi API nội dung | — | `Sẵn sàng. Bấm Morning hoặc Evening để bắt đầu.` |
| `report` khi đang chạy lệnh (log đang hiện) | Báo cáo được chọn; cột giữa vẫn ưu tiên log như logic hiện có | — | Log |
| `filter` hợp lệ | Chip tương ứng `chip-active`, danh sách lọc | — | Nhãn chip: `Tất cả`, `Morning`, `Evening`, `Ranking`, `Research` |
| `filter` hợp lệ nhưng không có báo cáo loại đó | Danh sách rỗng | — | `Không có báo cáo.` (đã có) |
| `filter` sai (`foo`, rỗng, `Morning`) | Bộ lọc `all` | — | — |
| `section` hợp lệ, khối có mặt | Khối được làm nổi 2 s | Khối được làm nổi 2 s | — |
| `section=login`, đã đăng nhập hợp lệ | Bỏ qua: không cuộn, không focus | — | — |
| `section=holdings`, `tiles` rỗng | — | Bảng (chỉ có hàng tiêu đề) vẫn là đích và được làm nổi | — |
| `section=alerts`, chưa có cảnh báo | — | Khối được làm nổi; trong khối vẫn là | `Chưa có cảnh báo hôm nay.` |
| `symbol` hợp lệ (kể cả mã "KH") | — | Dòng được làm nổi: ô tô nền `--accent-bg` mờ dần + viền cam trong bảng | — |
| `symbol` sai / rỗng | — | Như không tham số (hoặc dùng `section` nếu hợp lệ) | — |
| `section`/`symbol` sai hoa thường | `section` phân biệt hoa thường → bỏ qua (`RUN`) | `section` phân biệt (`HOLDINGS` bỏ qua); `symbol` **không** phân biệt (`fpt` khớp `FPT`) | — |
| Hết 2000 ms | Viền/nhịp mất; focus còn ở khối | như trái | — |
| Làm mới định kỳ sau đó | Không cuộn, không lấy focus lại, không đổi bộ lọc người dùng đã chọn, không chọn lại báo cáo | như trái | — |
| Đổi hash cùng màn | Tham số mới áp dụng; khối mới được làm nổi, khối cũ mất `deep-target` ngay | như trái | — |
| Rất nhiều mục (bảng 50+ mã; 200+ báo cáo) | Khối `reports` cuộn tới khung; trong khung danh sách không tự cuộn tới báo cáo được chọn (ngoài phạm vi) | Dòng ở cuối bảng vẫn được cuộn tới đầu cửa sổ (dưới thanh trên 64 px); nếu là dòng cuối trang không cuộn tiếp được thì dừng ở cuối trang | — |
| Nội dung rất dài | Tên báo cáo dài trong URL không hiện ra đâu; khối đích cao hơn cửa sổ: mép trên khối nằm ngay dưới thanh trên | như trái | — |
| Nút bị vô hiệu | Khối `run` được làm nổi kể cả khi Morning/Evening bị disabled (chưa đăng nhập); khối là `group`, không phải nút | — | — |

---

## 4. Màn hẹp

Dùng các điểm ngắt có sẵn (900 px, 600 px); không thêm điểm ngắt.

- **< 900 px** (thanh bên thành ngăn kéo): thanh trên vẫn dính 48 px, `scroll-margin-top: 64px` giữ nguyên. Bấm liên
  kết trong ngăn kéo đóng ngăn kéo như hiện nay; việc làm nổi chạy sau đó (focus vào phần tử đích chứ không quay về
  nút ☰). Nếu ngăn kéo đang mở mà hash đổi từ nơi khác, hành vi đóng ngăn kéo hiện có quyết định; `revealTarget` không
  mở/đóng ngăn kéo.
- **< 600 px**: `.control-main` một cột, khối `reports` nằm dưới nội dung — vẫn cuộn tới đúng mép trên của nó.
  `.dashboard-bottom` một cột: `market` nằm dưới `alerts`. `.content` có padding 10 px: `outline-offset: 2px` + 2 px
  viền nằm gọn trong lề, không bị cắt. Bảng danh mục rộng có thể tràn ngang; `scrollIntoView` của dòng chỉ cuộn dọc
  có ý nghĩa, viền dòng (`outline-offset: -2px`) nằm trong bảng nên không bị cắt ở mép.

---

## 5. Trợ năng

**Bàn phím.** Không thêm phím tắt. Không phần tử nào mới vào thứ tự Tab: `tabindex="-1"` chỉ gán cho phần tử đích,
lúc cần (AC-33). Sau khi làm nổi, `document.activeElement` là phần tử đích; Tab tiếp theo đi tới phần tử focus được
kế tiếp trong DOM, Shift+Tab về phần tử trước đó. Liên kết "Bỏ qua tới nội dung" và thứ tự thanh bên không đổi.

**Tên truy cập và những gì trình đọc màn hình nghe khi focus chuyển tới:**

| Đích | Nghe |
|---|---|
| run | "Chạy lệnh, nhóm" |
| login | "⚠ Chưa đăng nhập TCBS" (hoặc câu hết hạn / phiên lỗi), vai trò cảnh báo |
| reports | "Danh sách báo cáo, vùng" |
| holdings | "Danh mục, bảng, N hàng …" |
| alerts | "Cảnh báo, vùng" |
| market | "Thị trường, vùng" |
| dòng mã | nội dung dòng, ví dụ "FPT, 95.000, +1,20 %, …" |

Không thêm `aria-live`: bản thân việc chuyển focus là thông báo. Hiệu ứng nổi chỉ là trang trí, không mang thông tin
riêng (thông tin "bạn đang ở đâu" đã có qua focus).

**Tương phản.** Viền `--accent` so với nền trang: tối `#f0a640` / `#121110` ≈ 9:1; sáng `#9a5a00` / `#f7f7f5` ≈ 5,6:1
(đều ≥ 3:1 cho thành phần không phải chữ). Nền dòng `--accent-bg` giữ chữ đọc được: sáng `#1d1d1b` trên `#fdf3e1`,
tối `#efe9df` trên `#3a2a12` đều ≥ 4,5:1; màu `--up`/`--down` trong ô vẫn ≥ 4,5:1 trên `--accent-bg` ở cả hai chủ đề.

**Chuyển động.** Khi `prefers-reduced-motion: reduce`: `scrollIntoView` dùng `behavior: "auto"` (nhảy tức thì), CSS
tắt `animation` (và `transition`) của `.deep-target`; chỉ còn viền tĩnh 2 s. Không có hiệu ứng nhấp nháy lặp lại trong
mọi trường hợp (nhịp sáng chạy một lần, 2 s, mờ dần).

---

## 6. Điểm kiểm tra

1. **UX-1** `ui/src/hashParams.ts` (hoặc tên tương đương) là module duy nhất mà cả `Control.tsx` và `Dashboard.tsx`
   import để đọc tham số và để làm nổi; không màn nào tự tách `location.hash` bằng tay.
2. **UX-2** `hashParams()` trả `URLSearchParams` (có `get`) với phần sau `?` đầu tiên; hash không có `?` cho mọi `get`
   là `null`; chuỗi hỏng (`#/?symbol=%E0%A4%A`, `#/??`, `#/?&&=`) không ném lỗi; không đối số thì đọc
   `window.location.hash` (AC-1…AC-6).
3. **UX-3** Hook dùng chung cập nhật khi `hashchange`, kể cả khi chỉ phần `?...` đổi và component không mount lại (AC-7).
4. **UX-4** Khối nút lệnh `.control-buttons` có `data-section="run"`, `role="group"`, `aria-label="Chạy lệnh"`.
5. **UX-5** Banner `.control-login` có `data-section="login"` và `aria-labelledby` trỏ tới span chứa câu cảnh báo đang
   hiện; `role="alert"` giữ nguyên; không có `aria-label` trên banner.
6. **UX-6** Khối `.control-reports` là `<section>` có `data-section="reports"` và `aria-label="Danh sách báo cáo"`;
   giao diện không đổi so với trước (CSS chỉ theo class).
7. **UX-7** Bảng `.dashboard-table` có `data-section="holdings"` và `aria-label="Danh mục"`; `.dashboard-alerts` và
   `.dashboard-market` có `data-section="alerts"`/`"market"` và giữ `aria-label` "Cảnh báo"/"Thị trường".
8. **UX-8** Mỗi `<tr>` dữ liệu của bảng danh mục có `data-symbol`; `?symbol=fpt` làm nổi dòng `FPT` (không phân biệt hoa
   thường); bấm dòng đó vẫn đặt hash `#/chart/FPT` (AC-23, AC-27).
9. **UX-9** Không phần tử nào render sẵn `tabIndex={-1}` / `tabindex`; chỉ phần tử đích nhận `tabindex="-1"` khi được
   làm nổi; số phần tử focus được bằng Tab trên mỗi màn không đổi so với trước (AC-33).
10. **UX-10** Làm nổi gọi theo thứ tự: `scrollIntoView({ behavior, block: "start" })` → `focus({ preventScroll: true })`
    → thêm `deep-target`; `block` luôn là `"start"` ở mọi chỗ gọi (AC-30).
11. **UX-11** `behavior` là `"auto"` khi `matchMedia("(prefers-reduced-motion: reduce)").matches` là `true`, ngược lại
    `"smooth"` (AC-30).
12. **UX-12** `deep-target` bị gỡ sau đúng 2000 ms; `document.activeElement` vẫn là phần tử đích sau khi gỡ; hẹn giờ
    được huỷ khi component unmount (AC-29).
13. **UX-13** `styles.css` có `scroll-margin-top: 64px` cho `[data-section]` và dòng `tr[data-symbol]`, để phần tử đích
    không nằm dưới thanh trên dính 48 px.
14. **UX-14** `.deep-target` có `outline: 2px solid var(--accent)` và `animation` một lần 2 s (`deep-pulse`); dòng bảng
    dùng `outline-offset: -2px` và tô `td` bằng `--accent-bg` mờ dần (`deep-row`). Không dùng màu cứng, chỉ biến có sẵn.
15. **UX-15** Trong khối `@media (prefers-reduced-motion: reduce)` **hiện có** (sau `@keyframes ticker`) có
    `animation: none` và `transition: none` cho `.deep-target` và `tr.deep-target > td`; viền tĩnh vẫn hiện (AC-31).
16. **UX-16** Phần tử có `data-section` hoặc dòng bảng khi đã focus nhưng không còn `deep-target` không có vòng focus
    riêng (`outline: none`), giống `.content:focus`.
17. **UX-17** Không có tham số hoặc tham số lạ/sai: không phần tử nào có `deep-target`, `scrollIntoView` không được gọi,
    focus không đổi, và không xuất hiện chữ, banner hay `role="alert"`/`role="status"` mới nào (AC-17, AC-24, AC-26,
    AC-35).
18. **UX-18** Trong lúc màn hiện "Đang tải…" hoặc "Không đọc được dữ liệu: …" không có lời gọi `scrollIntoView` nào;
    việc làm nổi chạy ngay sau lần render đầu có dữ liệu (AC-19, AC-28).
19. **UX-19** Mỗi giá trị hash chỉ áp dụng một lần: các lần làm mới (`REFRESH_MS`, poll lệnh, `/api/overview`, 120 s
    `/api/account`) không gọi lại `scrollIntoView`, không lấy focus, không đổi bộ lọc, không chọn lại báo cáo (AC-10,
    AC-19, AC-28).
20. **UX-20** `?filter=<loại>` hợp lệ cho chip tương ứng class `chip-active` ngay ở lần render đầu có dữ liệu; sai thì
    `all`; người dùng vẫn bấm đổi được chip (AC-11…AC-13).
21. **UX-21** `?report=<name>` chỉ được chọn sau khi `/api/reports` trả về và khớp `Report.name`; không khớp/rỗng/lỗi
    API thì cột giữa hiện "Sẵn sàng. Bấm Morning hoặc Evening để bắt đầu." và không có lời gọi API nội dung (AC-8, AC-9).
22. **UX-22** `?report=…` và `?filter=…` một mình không cuộn và không đổi focus; chỉ `section`/`symbol` mới làm nổi.
23. **UX-23** `?section=login` khi banner đăng nhập không hiện: không cuộn, không focus, không `deep-target` (AC-16).
24. **UX-24** Dashboard: `symbol` hợp lệ + `section` hợp lệ → chỉ dòng được làm nổi; `symbol` sai + `section` đúng →
    khối được làm nổi (AC-25).
25. **UX-25** Đổi hash cùng màn: tham số mới áp dụng; phần tử đích cũ mất `deep-target` ngay lập tức và hẹn giờ cũ bị huỷ;
    hash mới thiếu `filter` thì bộ lọc giữ giá trị hiện tại (AC-36).
26. **UX-26** Thanh bên: `#/control?…` đánh dấu "Điều khiển", `#/?…` đánh dấu "Dashboard" bằng `nav-item on` và
    `aria-current="page"` (AC-34).
27. **UX-27** Không có `aria-live` mới; thông báo duy nhất cho người dùng trình đọc màn hình là việc focus chuyển tới
    phần tử có tên truy cập ở §5.
28. **UX-28** Dưới 600 px, khối đích một cột (`reports`, `market`) vẫn được cuộn tới mép trên dưới thanh trên và viền
    nổi không bị cắt bởi lề `.content`.
29. **UX-29** `HUONG_DAN.md` liệt kê `#/control?report=…`, `?filter=all|morning|evening|ranking|research`,
    `?section=run|login|reports`, `#/?section=holdings|alerts|market`, `#/?symbol=…`, và câu "Tham số sai hoặc không
    tồn tại sẽ bị bỏ qua, màn mở như bình thường." (AC-37).

### Ghi chú gửi đội

- Requirements cho phép `block: "start"` hoặc `"center"`; thiết kế chọn `"start"` + `scroll-margin-top: 64px` để đầu
  khối (nơi có tiêu đề/nhãn) luôn thấy được kể cả khi khối cao hơn cửa sổ.
- Banner đăng nhập không nằm trong danh sách AC-32; thiết kế vẫn cho nó tên (`aria-labelledby`) để AC-32 "phần tử được
  làm nổi phải có tên" đúng cho cả năm khối.
- Màn Tài khoản không có liên kết sâu lần này (ngoài phạm vi theo requirements).
