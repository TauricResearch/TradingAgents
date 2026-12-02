# t40 — Thiết kế: Bảng chi tiết phòng trong Văn phòng AI

Nguồn: `docs/office/t40/requirements.md` (AC-1…AC-32). Không có ảnh/Figma đi kèm; thiết kế dựa trên giao diện hiện có
(`ui/src/Office.tsx`, `ui/src/styles.css`, ngăn kéo thanh bên của `App.tsx`). Mọi chữ hiển thị bằng tiếng Việt, như phần
còn lại của màn.

---

## 1. Màn hình và luồng

| # | Trạng thái | Hash | Thấy gì |
|---|---|---|---|
| S0 | Văn phòng AI, không có bảng | `#/office` (hoặc `?room=` rỗng/sai) | Màn như hôm nay; thẻ phòng có chữ "Xem chi tiết" thay `→` |
| S1 | Bảng mở (màn rộng ≥ 900px) | `#/office?room=<id>` | Nền tối phủ toàn khung nhìn; ngăn kéo bám cạnh phải |
| S2 | Bảng mở (màn hẹp < 900px) | `#/office?room=<id>` | Bảng phủ toàn màn hình |
| S3 | Bảng mở, phòng không có mục | như S1/S2 | Số liệu + dòng "Chưa có mục nào" |
| S4 | Bảng mở, dữ liệu cũ (lần tải lại lỗi) | như S1/S2 | Thêm dải "Số liệu có thể đã cũ…" trong bảng |
| S5 | Đang tải lần đầu / lỗi lần đầu với `?room=` | `#/office?room=<id>` | Như hôm nay ("Đang tải…" / dải lỗi); **không** có bảng. Bảng tự mở ngay khi dữ liệu về |

Luồng:

- **S0 → S1/S2**: bấm (hoặc Enter trên) thẻ phòng. Thẻ là liên kết `href="#/office?room=<id>"`, nên trình duyệt tạo một
  mục lịch sử mới; màn vẫn là Văn phòng AI (route bỏ phần `?…`), không tải lại dữ liệu.
- **URL chia sẻ / tải lại**: mở thẳng `#/office?room=<id>` → S5 → (dữ liệu về) S1/S2, không cần bấm.
- **S1/S2 → S0** bằng một trong bốn cách: Escape, nút ✕, bấm nền, nút Back. Hash về `#/office`.
  - Mở bằng bấm thẻ trong phiên này → ✕/Escape/nền gọi `history.back()` (không để lại mục lịch sử thừa).
  - Mở thẳng từ URL → ✕/Escape/nền thay hash bằng `#/office` bằng `location.replace("#/office")` (phát `hashchange`, nên
    `useHashParams` thấy ngay; nếu dùng `history.replaceState` thì phải tự cập nhật trạng thái vì nó không phát
    `hashchange`). Không bao giờ rời trang ứng dụng.
  - Back → `hashchange` → bảng đóng. Forward → mở lại cùng phòng.
- **S1 → S1 (phòng khác)**: đổi hash sang `?room=<id khác>` (dán URL, Back/Forward) → cùng một bảng đổi nội dung; luôn
  chỉ có một bảng.
- **Trong bảng**: bấm một mục → đi tới `href` của mục (Chart / Điều khiển với báo cáo / Dashboard / Tài khoản). Bấm
  "Mở <màn hình>" → đi tới khối của màn liên quan (bảng ở §2.4). Cả hai là liên kết thường; bảng không chặn điều hướng.
  Vì route đổi, `Office` unmount và bảng mất theo; Back từ màn đó quay về `#/office?room=<id>` và bảng mở lại.
- **Làm mới 10 s**: bảng giữ nguyên, nội dung cập nhật tại chỗ (chọn phòng theo `id`), focus không bị đụng tới.
- **Phòng biến mất** khỏi `data.rooms` sau một lần tải: bảng đóng, hash thay bằng `#/office` (`location.replace`), focus
  về tiêu đề màn "Văn phòng AI" (vì thẻ không còn).
- **Đổi 3D/Phẳng**: nút đổi nằm sau bảng (không bấm được khi bảng mở), nhưng nếu chế độ đổi vì bất kỳ lý do nào (ví dụ
  thu hẹp cửa sổ dưới 1200px) bảng vẫn mở, cùng DOM.

---

## 2. Bố cục và thành phần

### 2.1 Thẻ phòng (`RoomCard`, sửa)

- Phần tử: `<a className="room" data-room={id} href={"#/office?room=" + id}>` ở cả 3D và Phẳng.
- `.room-foot`: giữ `.desks` (`aria-hidden`), **bỏ** `<span class="arrow">→</span>`, thêm
  `<span className="room-more">Xem chi tiết</span>` (không `aria-hidden`: nó là một phần tên truy cập, cho người dùng
  trình đọc màn hình biết thẻ mở chi tiết).
- Tên truy cập của thẻ = toàn bộ chữ trong thẻ (tên phòng, số liệu, ghi chú, "Xem chi tiết"); bắt đầu bằng tên phòng
  vì `h3.room-tag` đứng đầu. Không thêm `aria-label` (sẽ giấu số liệu).
- Kiểu:
  - `.room-more`: `flex: none; color: var(--muted); font-size: 12px; font-weight: 600; line-height: 1;`
  - `.room:hover, .room:focus-visible` (đã có): `border-color: var(--accent); background: var(--panel)`. Thêm
    `.room:hover .room-more, .room:focus-visible .room-more { color: var(--accent); text-decoration: underline; }`.
  - Thêm `.room:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }` (cùng vòng focus của
    `.nav-item`, `.icon-btn`). Ở 3D giữ quy tắc `.office-3d .room:hover, .office-3d .room:focus-visible` đã có (đổi màu
    tường), vòng `outline` nằm ngoài tường.
  - Thẻ của phòng đang mở có class `room-open`: `border-color: var(--accent)` (cùng màu hover), để trên màn rộng thấy
    được phòng nào đang mở qua lớp nền mờ.
  - Không thêm `rotate`/`skew`/`perspective`/`translateZ`, `height` cố định hay `overflow: hidden` cho `.room`.

### 2.2 Bảng chi tiết (`RoomPanel`, mới)

Không có thành phần dialog nào sẵn trong repo; ngăn kéo thanh bên (`.sidebar.open` + `.scrim`) là mẫu gần nhất, bảng
mượn màu, nền phủ và cách `inert` của nó. Bảng được vẽ trong `OfficeView` (để test không cần fetch) nhưng gắn vào
`document.body` bằng `createPortal`, để có thể làm `inert` mọi thứ còn lại (thanh bên, thanh trên, nội dung, dải tin).

```
body
├─ #root  ← inert khi bảng mở (mọi con khác của body, trừ lớp bảng)
└─ div.room-panel-layer                     position: fixed; inset: 0; z-index: 40
   ├─ div.room-panel-scrim (data-testid="room-panel-scrim")   nền, bấm = đóng
   └─ div.room-panel  role="dialog" aria-modal="true" aria-labelledby="room-panel-h" data-room=<id>
      ├─ header.room-panel-head
      │   ├─ h2#room-panel-h.room-tag  tabIndex={-1}           "Phòng Rủi ro"
      │   ├─ span.muted                                         "Cập nhật lúc 13:14 ngày 06/11"
      │   └─ button.icon-btn.room-panel-close type="button" aria-label="Đóng"   "✕"
      ├─ div.room-panel-body  (cuộn)
      │   ├─ div.banner role="status"  (chỉ khi dữ liệu cũ, §3)
      │   ├─ dl.metrics                                          như thẻ phòng, dùng figure()
      │   ├─ LeanBar (chỉ phòng debate, như thẻ)
      │   ├─ p.room-note                                         khi note ≠ null
      │   ├─ h3#room-panel-items.label                           "Mục (3)"
      │   └─ ul.room-items aria-labelledby="room-panel-items"   hoặc  p.muted.room-items-empty "Chưa có mục nào"
      │       └─ li > a.room-item href={d.href}
      │             ├─ span.room-item-kind   "Cảnh báo · Hành động"
      │             ├─ span.room-item-main   "TCB · theo kế hoạch cần bán"
      │             ├─ span.room-item-value  "13:14"  (khi có)
      │             └─ span.room-item-go aria-hidden="true"  "›"
      └─ footer.room-panel-foot
          └─ a.room-panel-open href="#/?section=alerts"          "Mở Dashboard"
```

Kiểu (trong `styles.css`, khối mới `/* Room panel (t40) */`; vì bảng nằm ngoài `.office`, các quy tắc chỉ áp trong
`.office` như `.office .room-tag`, `.office .room-note`, `.office a:focus-visible` phải được mở rộng thêm bộ chọn
`.room-panel …` chứ không chép lại màu):

| Phần tử | Kiểu |
|---|---|
| `.room-panel-layer` | `position: fixed; inset: 0; z-index: 40;` (trên thanh trên 10, ngăn kéo 20, skip-link 30) |
| `.room-panel-scrim` | `position: absolute; inset: 0; background: #0008;` (giống `.scrim`) |
| `.room-panel` (≥ 900px) | `position: fixed; top: 0; right: 0; bottom: 0; width: min(440px, 100%); display: flex; flex-direction: column; background: var(--panel); color: var(--text); border-left: 1px solid var(--line); box-shadow: -8px 0 24px #0006;` |
| `.room-panel-head` | `display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; padding: 14px 16px; border-bottom: 1px solid var(--line);` tiêu đề `min-width: 0; margin: 0`; nút ✕ `margin-left: auto` |
| `.room-panel-body` | `flex: 1; min-height: 0; overflow-y: auto; padding: 12px 16px 16px; overflow-wrap: anywhere;` |
| `.room-panel .metrics` | dùng lại `.metrics` (lưới `dt`/`dd`), `font-size` như thẻ |
| `h3.label` mục | `.label` sẵn có, `margin: 16px 0 6px` |
| `.room-items` | `list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px;` |
| `.room-item` | `display: grid; grid-template-columns: minmax(0,1fr) auto 12px; column-gap: 8px; padding: 6px 10px; border: 1px solid var(--line); border-left-width: 3px; border-radius: 6px; background: var(--panel-2); color: var(--text); text-decoration: none; overflow-wrap: anywhere;` |
| `.room-item-kind` | dòng riêng trên cùng, `grid-column: 1 / -1;` cỡ `.label` (11px, chữ hoa, `var(--muted)`) |
| `.room-item-main` | `min-width: 0; font-weight: 600;` |
| `.room-item-value` | `font-variant-numeric: tabular-nums; text-align: right;` màu theo `up/down/flat` khi có |
| `.room-item-go` | `color: var(--muted)` |
| `.room-item:hover` | `border-color: var(--accent); background: var(--panel);` (`border-left-color` giữ màu mức cảnh báo nếu có) |
| `.room-item.lvl-action` / `.lvl-watch` | `border-left-color: var(--down)` / `var(--warn)`; còn lại `border-left-color: var(--line)` |
| `.room-panel-foot` | `padding: 12px 16px; border-top: 1px solid var(--line); display: flex; justify-content: flex-end;` |
| `.room-panel-open` | `display: inline-block; padding: 6px 14px; border: 1px solid var(--accent); border-radius: 6px; background: var(--accent-bg); color: var(--accent); font-size: 13px; font-weight: 600; text-decoration: none;` hover: `background: var(--panel-2)` |
| focus trong bảng | `.room-panel a:focus-visible, .room-panel button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }`; `.room-item:focus-visible { outline-offset: -2px; }` (để vòng không bị cắt bởi vùng cuộn); `#room-panel-h:focus { outline: none; }` (tiêu đề nhận focus bằng script, không phải bằng Tab) |
| hiệu ứng mở | `@keyframes room-panel-in { from { transform: translateX(24px); opacity: 0; } }` `.room-panel { animation: room-panel-in .18s ease-out; }`; nền `opacity` 0→1 cùng thời gian. Không có hiệu ứng đóng (bảng mất ngay) |

Khi bảng mở: `document.documentElement` có `overflow: hidden` (trang phía sau không cuộn theo con lăn); trả lại như cũ
khi đóng.

### 2.3 Chữ của từng mục (`RoomDetail` theo `kind`)

Một hàm `detailText(d)` với `switch (d.kind)` đủ 14 nhánh, trả `{ kind, main, value?, cls? }`. Định dạng bằng hàm sẵn
có của `format.ts`; mọi giá trị `null`/thiếu hiện `—`. Tên truy cập của liên kết = `kind main value` nối nhau.

| `kind` | `.room-item-kind` | `.room-item-main` | `.room-item-value` (màu) | Ví dụ (dữ liệu mẫu) |
|---|---|---|---|---|
| `index` | Chỉ số | `code` | `idx(last)` · `pct(change)` (`pctTone(change)`) | Chỉ số · VNINDEX · 1.725,36 · −0,88% |
| `width` | Độ rộng | Tăng/giảm | `<up ?? —> tăng · <down ?? —> giảm` | Độ rộng · Tăng/giảm · 330 tăng · 630 giảm |
| `breadth` | Sức khỏe rổ | MA50 · MA200 · tăng 20 phiên | `share(above_ma50,0)` · `share(above_ma200,0)` · `share(up_20d,0)` | 33% · 23% · 53% |
| `foreign` | Khối ngoại | Mua/bán ròng | `pct(net,1)` + " khối lượng"; `null` → `—` (`tone(net)`) | −2,6% khối lượng |
| `stance` | Quan điểm | `stance ?? —` | — (không có) | Quan điểm · defensive |
| `pick` | Mã chọn | `symbol` | "Đang giữ" khi `held` | Mã chọn · HDB · Đang giữ |
| `position` | Vị thế | `symbol` | `held` và `shares ≠ null` → `vnd(shares)` + " cp"; `held` → "Đang giữ"; không giữ → "Trong kế hoạch" | Vị thế · TCB · 433 cp |
| `holding` | Đang giữ | `symbol` | `pct(unrealized_pct)` (`pctTone`) | Đang giữ · TCB · −5,50% |
| `rerank` | Xếp lại | `text` | — | Xếp lại · TCB: xếp lại xuống |
| `report` | Báo cáo | `name` | `at` khi ≠ null | Báo cáo · FPT.VN_2026-11-06_09-05-00.md · 09:05 |
| `kill` | Khóa lệnh (KILL) | "Bật" khi `on`, "Tắt" khi không | — ; chữ chính màu `down strong` khi Bật, `flat` khi Tắt (như `figure`) | Khóa lệnh (KILL) · Tắt |
| `alert` | Cảnh báo · Hành động (`level=action`) / Cảnh báo · Theo dõi (`watch`) | `symbol · message` khi có `symbol`, nếu không `message`; `message` thiếu → `—` | `at` khi ≠ null; viền trái `lvl-action`/`lvl-watch` | Cảnh báo · Hành động · TCB · theo kế hoạch cần bán · 13:14 |
| `totals` | Tổng tài sản | Vốn | `vnd(capital)` | Tổng tài sản · Vốn · 11.065.919 |
| `analysis` | Phân tích | `ticker` | `at` khi ≠ null | Phân tích · FPT.VN · 09:05 |

Phần `value` rỗng thì không vẽ `span` (không có dấu `·` thừa). Không bao giờ in chuỗi `null`, `undefined`, `NaN`.

### 2.4 Nút "Mở <màn hình>"

Một liên kết `a.room-panel-open` duy nhất ở chân bảng (luôn thấy được, không cuộn theo danh sách):

| Phòng | `href` | Chữ |
|---|---|---|
| `market` | `#/?section=market` | Mở Dashboard |
| `strategy` | `#/control?filter=ranking` | Mở Điều khiển |
| `analysts` | `#/control?section=reports` | Mở Điều khiển |
| `trading` | `#/?section=holdings` | Mở Dashboard |
| `risk` | `#/?section=alerts` | Mở Dashboard |
| `account` | `#/account` | Mở Tài khoản |
| `news` | `#/control?filter=research` | Mở Điều khiển |
| `debate` | `#/control?filter=research` | Mở Điều khiển |

Tên màn lấy từ nhãn trong `ui/src/nav.ts`. Bảng này là một hằng (`Record<RoomId, { href, screen }>`) trong mã, không lấy
từ `room.href`.

---

## 3. Trạng thái (chữ chính xác)

| Trạng thái | Hiển thị |
|---|---|
| Đang tải lần đầu, hash có `?room=` | "Đang tải…" như hôm nay; không bảng, không lỗi |
| Lỗi lần đầu, hash có `?room=` | Dải "Không tải được văn phòng: <lỗi>. Đang thử lại mỗi 10 giây." như hôm nay; không bảng. Lần tải sau thành công → bảng mở |
| `?room=` rỗng / sai / viết hoa / không có trong `data.rooms` | Như `#/office`; không bảng, không thông báo; hash **để nguyên** (không tự sửa URL) |
| `?room=risk&room=market` | Bảng phòng Rủi ro (giá trị đầu) |
| Bảng mở, có mục | Như §2.2; tiêu đề danh sách "Mục (n)" với n = `details.length` |
| Bảng mở, không có mục | Số liệu, ghi chú (nếu có), tiêu đề "Mục (0)" **không** hiện; thay bằng `p.muted.room-items-empty` "Chưa có mục nào". Không có `ul` |
| Số liệu `null` | `—` màu `flat` (cùng `figure()`) |
| Nhiều mục (40+) | Chỉ `.room-panel-body` cuộn; đầu bảng (tên, ✕) và chân bảng (nút "Mở …") luôn trong khung nhìn |
| Chuỗi dài (tên báo cáo, `message`, tên phòng) | Xuống dòng trong khung (`overflow-wrap: anywhere`); không có thanh cuộn ngang |
| Dữ liệu mới mỗi 10 s | Số/mục đổi tại chỗ; "Cập nhật lúc …" đổi; focus giữ nguyên (khóa React của mục là `index` + `href`, không remount bảng); không đọc gì cho trình đọc màn hình |
| Tải lại lỗi khi bảng mở | Giữ số cũ; đầu `.room-panel-body` có `div.banner role="status"`: "Số liệu có thể đã cũ — lần tải được cuối lúc HH:MM." (cùng chữ với dải của màn) |
| Phòng biến mất sau lần tải | Bảng đóng, hash → `#/office`, focus → `h1.office-title` (`tabIndex={-1}`) |
| Đã đóng | Không còn `.room-panel-layer` trong DOM; `inert` và `overflow` được gỡ; focus về `.room[data-room=<id>]` |
| Nút đang bị tắt | Không có nút nào bị tắt trong bảng |

---

## 4. Màn hẹp

Ngưỡng là `@media (max-width: 899.98px)` (hằng `NARROW` của `App.tsx`).

- `.room-panel { inset: 0; width: 100%; border-left: 0; box-shadow: none; }` — phủ toàn màn hình; nền vẫn có nhưng bị
  che (bấm nền không xảy ra được, đóng bằng ✕/Escape/Back).
- Nút ✕ giữ cỡ chạm tối thiểu 32×32px (`min-width: 32px; min-height: 32px`).
- `.room-panel-open` rộng hết chân bảng (`display: block; text-align: center;`).
- Dưới 600px: `.room-panel-head`, `.room-panel-body`, `.room-panel-foot` padding ngang 12px (như `.content`).
- Thanh bên dạng ngăn kéo: nếu nó đang mở, thẻ phòng bị `inert` nên không thể mở bảng cùng lúc; hai lớp không chồng
  nhau.
- 3D chỉ có từ 1200px; ở 900–1199px là Phẳng + ngăn kéo; dưới 900px là Phẳng + toàn màn hình.

---

## 5. Truy cập

**Vai trò và tên**
- `role="dialog"`, `aria-modal="true"`, `aria-labelledby="room-panel-h"` → tên = `room.name` ("Phòng Rủi ro").
- Nút ✕: `type="button"`, `aria-label="Đóng"`, chữ hiển thị `✕`.
- Danh sách: `ul` có `aria-labelledby` trỏ tới "Mục (n)", nên trình đọc màn hình đọc "Mục (3), danh sách, 3 mục".
- `.room-item-go` (›) `aria-hidden`.
- Nền `.room-panel-scrim`: không có vai trò, không focus được (chỉ chuột); bàn phím dùng Escape.

**Focus**
- Mở (bấm thẻ hoặc URL): focus vào `h2#room-panel-h` (`tabIndex={-1}`) → trình đọc đọc "Phòng Rủi ro, hộp thoại,
  tiêu đề cấp 2". Focus chỉ đặt **một lần** khi bảng mở hoặc khi đổi sang phòng khác (đổi `room` trong hash), không
  đặt lại khi dữ liệu làm mới.
- Thứ tự Tab trong bảng: nút ✕ → từng mục theo thứ tự → "Mở <màn hình>". Phần tử đầu = ✕, cuối = "Mở …".
- Bẫy Tab: Tab trên "Mở …" → ✕; Shift+Tab trên ✕ → "Mở …"; Shift+Tab trên tiêu đề (đang có focus lúc mới mở) → "Mở …";
  Tab trên tiêu đề → ✕. Không có mục vẫn quay giữa ✕ và "Mở …". Danh sách phần tử focus được tính lại ở mỗi lần nhấn
  (số mục đổi khi làm mới).
- Ngoài bảng: mọi con khác của `document.body` có `inert` khi bảng mở (chỉ những phần tử bảng tự đặt; gỡ đúng những
  phần tử đó khi đóng). Chuột bấm vào phần phía sau chỉ trúng nền (= đóng).
- Đóng (Escape, ✕, nền, Back, hash đổi sang không có `room`): focus về `.room[data-room=<id>]` của phòng vừa mở, kể
  cả khi mở thẳng từ URL. Đổi sang phòng khác rồi đóng → focus về thẻ của phòng cuối cùng.
- Bấm một mục / "Mở …": điều hướng sang màn khác; không trả focus (màn mới tự quản focus theo t39).

**Phím**
- Enter / bấm trên thẻ phòng: mở.
- Escape (focus ở bất kỳ đâu trong bảng): đóng. Escape khi không có bảng: không làm gì.
- Ctrl+K / ⌘K khi bảng mở: không có tác dụng (ô tìm nằm trong phần `inert`).

**Thông báo**
- Mở: tên dialog + tiêu đề (qua focus). Đóng: trình đọc đọc thẻ phòng nhận lại focus.
- Làm mới: không thông báo. Dữ liệu cũ: dải `role="status"` đọc một lần khi xuất hiện.

**Tương phản**
- Chỉ dùng biến màu sẵn có (`--text`/`--muted`/`--accent` trên `--panel`/`--panel-2`/`--accent-bg`), cùng cặp đã dùng
  ở thẻ phòng, `.nav-item.on` và `.room-tag` trong cả hai giao diện Tối/Sáng. "Xem chi tiết" dùng `--muted` (cùng mức
  với `.muted` hiện có) và đổi sang `--accent` khi hover/focus. Màu không phải dấu hiệu duy nhất: mức cảnh báo còn có
  chữ "Hành động"/"Theo dõi"; Bật/Tắt có chữ.

**Chuyển động**
- Trượt/hiện dần .18s khi mở; trong `@media (prefers-reduced-motion: reduce)` thì `.room-panel, .room-panel-scrim
  { animation: none; transition: none; }`. Không có chuyển động khi đóng, khi làm mới.

---

## 6. Checkpoints

- **UX-1** Mỗi `.room[data-room=<id>]` (3D và Phẳng) có `href="#/office?room=<id>"`; không thẻ nào còn `href` bằng
  `room.href`.
- **UX-2** `.room-foot` không còn `.arrow`/`→`; có `span.room-more` với chữ "Xem chi tiết", không `aria-hidden`;
  `.desks` (`aria-hidden`) giữ nguyên. Tên truy cập của thẻ bắt đầu bằng tên phòng và không bị thay bằng `aria-label`.
- **UX-3** `styles.css` có `.room:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px }`; hover/focus
  đổi viền sang `--accent` và nền sang `--panel`, và chữ "Xem chi tiết" sang `--accent` có gạch chân. Không có
  `rotate|skew|perspective|translateZ`, `height` cố định hay `overflow: hidden` mới trên `.room`.
- **UX-4** Thẻ của phòng đang mở có class `room-open` (viền `--accent`); các thẻ khác không có.
- **UX-5** Bảng gắn vào `document.body` qua portal, trong `div.room-panel-layer` (`position: fixed; inset: 0;
  z-index: 40`), gồm `div.room-panel-scrim` (`#0008`) và `div.room-panel`.
- **UX-6** `div.room-panel` có `role="dialog"`, `aria-modal="true"`, `aria-labelledby="room-panel-h"`; `h2#room-panel-h`
  có class `room-tag`, `tabIndex={-1}`, chữ là `room.name`.
- **UX-7** Đầu bảng có "Cập nhật lúc <stamp(data.now)>" và nút `button.icon-btn` `type="button"`, `aria-label="Đóng"`,
  chữ `✕`, cỡ tối thiểu 32×32px trên màn hẹp.
- **UX-8** Thân bảng vẽ `dl.metrics` bằng chính `figure()` (cùng chữ và class màu như thẻ), `LeanBar` cho `debate`, và
  `p.room-note` khi `note ≠ null`.
- **UX-9** Có mục: `h3.label` "Mục (n)" và một `ul.room-items` có `aria-labelledby` trỏ tới nó; mỗi `details[i]` là đúng
  một `li > a.room-item` theo thứ tự, `href` bằng `details[i].href`.
- **UX-10** Mỗi `a.room-item` có `span.room-item-kind`, `span.room-item-main`, `span.room-item-value` (chỉ khi có giá
  trị) và `span.room-item-go` `aria-hidden` "›"; chữ đúng bảng §2.3 cho cả 14 `kind`; không mục nào chứa `null`,
  `undefined`, `NaN`.
- **UX-11** Mục `alert` có class `lvl-action` (viền trái `--down`) hoặc `lvl-watch` (`--warn`) và chữ "Cảnh báo · Hành
  động"/"Cảnh báo · Theo dõi"; mục `kill` Bật màu `down strong`, Tắt màu `flat`.
- **UX-12** `details` rỗng: không có `ul` và không có "Mục (0)"; có `p.room-items-empty` "Chưa có mục nào".
- **UX-13** Chân bảng có đúng một `a.room-panel-open` với `href`/chữ theo bảng §2.4 cho đủ 8 phòng; nằm ngoài vùng cuộn.
- **UX-14** `.room-panel-body` có `flex: 1; min-height: 0; overflow-y: auto`; đầu và chân bảng không cuộn; chữ trong
  bảng có `overflow-wrap: anywhere` (40 mục / tên báo cáo dài không đẩy ✕ khỏi khung nhìn, không cuộn ngang).
- **UX-15** Từ 900px: `.room-panel` bám phải `top: 0; right: 0; bottom: 0; width: min(440px, 100%)`, viền trái
  `--line`, bóng `-8px 0 24px #0006`. Trong `@media (max-width: 899.98px)`: `inset: 0; width: 100%`, nút "Mở …" rộng
  hết chân bảng.
- **UX-16** Mở bằng bấm thẻ: hash `#/office?room=<id>`, vẫn màn Văn phòng AI, dữ liệu không tải lại, `Office` không
  remount.
- **UX-17** Mở thẳng URL hợp lệ: bảng hiện sau khi dữ liệu về; trong lúc "Đang tải…" hoặc lỗi lần đầu không có bảng.
- **UX-18** `?room=` rỗng/sai/viết hoa/không có trong `data.rooms`: không bảng, không thông báo, hash không bị sửa;
  khóa lặp lấy giá trị đầu.
- **UX-19** Đổi `room` trong hash khi bảng mở: cùng một dialog đổi nội dung, focus về tiêu đề mới; luôn ≤ 1 dialog.
- **UX-20** ✕, Escape (trong bảng), bấm `.room-panel-scrim` đều đóng: mở bằng bấm thẻ → `history.back()`; mở từ URL →
  `location.replace("#/office")` (hoặc tương đương có cập nhật trạng thái). Hash cuối là `#/office`, màn vẫn Văn phòng AI.
- **UX-21** Bấm bên trong `.room-panel` (tiêu đề, số, khoảng trống) không đóng; Escape khi không có bảng không đổi hash.
- **UX-22** Back đóng bảng (qua `hashchange`), Forward mở lại cùng phòng.
- **UX-23** Khi mở, focus ở `h2#room-panel-h`; focus không được đặt lại khi dữ liệu làm mới.
- **UX-24** Khi đóng (mọi cách), focus về `.room[data-room=<id>]` của phòng vừa mở, kể cả khi mở từ URL; phòng biến mất
  khỏi dữ liệu → focus về `h1.office-title` (`tabIndex={-1}`) và hash → `#/office`.
- **UX-25** Thứ tự Tab: ✕ → mục 1…n → "Mở …"; Tab ở cuối về ✕, Shift+Tab ở ✕ về "Mở …"; không lần nào ra ngoài bảng;
  không có mục vẫn quay giữa ✕ và "Mở …".
- **UX-26** Khi mở, mọi con khác của `document.body` có `inert` và trang phía sau không cuộn (`overflow: hidden` trên
  `html`); khi đóng, gỡ đúng những gì bảng đã đặt.
- **UX-27** Làm mới 10 s khi bảng mở: cùng phòng, số/mục mới, phần tử đang có focus trong bảng vẫn giữ focus, hash không
  đổi, không có thông báo đọc ra.
- **UX-28** Tải lại lỗi khi bảng mở: bảng giữ số cũ và có `div.banner role="status"` "Số liệu có thể đã cũ — lần tải
  được cuối lúc HH:MM." ở đầu thân bảng.
- **UX-29** Bảng giống hệt ở 3D và Phẳng; đổi chế độ xem khi bảng mở không đóng bảng.
- **UX-30** Hiệu ứng mở (`room-panel-in`, .18s, trượt 24px + hiện dần) bị tắt trong `prefers-reduced-motion: reduce`;
  không có hiệu ứng khi đóng hay khi làm mới.
- **UX-31** Các quy tắc chỉ áp trong `.office` (`.room-tag`, `.room-note`, vòng focus) được mở rộng bộ chọn sang
  `.room-panel`, nên trong bảng tiêu đề có biển cam như thẻ và mọi liên kết/nút có vòng focus `2px var(--accent)`.
- **UX-32** Không có nút nào trong bảng chạy lệnh hay đặt lệnh; chỉ có ✕ và liên kết.
- **UX-33** `HUONG_DAN.md` mục 3m, phần Văn phòng AI: bỏ "Bấm vào một phòng để sang màn liên quan", mô tả bảng chi tiết
  với `#/office?room=<id>` và 8 id, bốn cách đóng (Back, Escape, ✕, bấm nền), mỗi mục là liên kết (chart hoặc báo cáo),
  và bảng nút "Mở <màn hình>" §2.4.
