# t42 — Thiết kế: mục Cần chú ý và Đang diễn ra trỏ đúng đích

Phạm vi giao diện của thay đổi này rất hẹp: **không có màn mới, không đổi chữ hiển thị, không đổi CSS**. Cái người dùng
thấy khác là (1) bấm một mục thì đến đúng chỗ, (2) rê chuột hoặc focus vào mục thì hiện mô tả nơi sẽ mở (thuộc tính
`title`, đồng thời là mô tả truy cập của liên kết). Mọi thứ dưới đây dùng lại `AttentionBox`, `Entry`, `Ticker` trong
`ui/src/Office.tsx` và các lớp `.att`, `.att-bad`, `.att-warn`, `.ticker-track` đã có trong `ui/src/styles.css`.

Ghi chú: ý tưởng (Task) và `requirements.md` khớp nhau; requirements chi tiết hơn ở hai điểm, thiết kế theo
requirements: mục "Không đọc được tài khoản" giữ `#/control` và có `title` "Mở Điều khiển"; `title` của dải Đang diễn ra
là chuỗi ghép `"<giờ> · <text> — <title>"`.

## 1. Màn hình và luồng

Điểm xuất phát duy nhất: màn **Văn phòng AI** (`#/office`). Mỗi mục là một liên kết `<a href>` bình thường (không có
`onClick` riêng), nên bấm thường đổi hash trong cùng tab, Ctrl/⌘-bấm mở tab mới, chuột giữa cũng vậy.

| Bấm mục | Hash mới | Người dùng thấy |
|---|---|---|
| TCBS hết hạn | `#/control?section=login` | Màn Điều khiển, cuộn tới khối đăng nhập TCBS (hành vi t39). Nếu khối không hiện (đã đăng nhập lại ở tab khác) thì tham số bị bỏ qua, màn Điều khiển mở ở đầu trang. |
| Quét lỗi liên tiếp / Lệnh lỗi (Cần chú ý); Lệnh xong / lỗi / bắt đầu (Đang diễn ra) | `#/control?section=run` | Màn Điều khiển, cuộn tới khối nút lệnh. |
| KILL đang bật | `#/office?room=risk` | Vẫn ở Văn phòng AI; bảng chi tiết **Phòng Rủi ro** (dialog `RoomPanel`, t40) mở, focus vào tiêu đề bảng. |
| Số liệu cũ; cảnh báo chỉ số / symbol rỗng / không hợp lệ | `#/office?room=market` | Văn phòng AI; bảng **Phòng Thị trường** mở. |
| Cảnh báo của một mã `<SYM>` | `#/chart/<SYM>` | Màn Chart của mã đó (mã đã chuẩn hóa: `fpt.vn` → `FPT`). |
| Báo cáo hôm nay | `#/control?report=<tên mã hóa>` | Màn Điều khiển, báo cáo đó được chọn và mở (hành vi t39). |
| Không đọc được tài khoản | `#/control` | Màn Điều khiển ở đầu trang (không đổi). |

Từ bảng phòng, đóng bằng ✕ / Esc / bấm nền thì hash về `#/office` (hành vi t40, không đổi). Nút Back của trình duyệt
đưa về `#/office` trước đó vì mỗi lần bấm là một mục lịch sử mới.

## 2. Bố cục và thành phần

Không đổi bố cục. Từng thành phần:

- **Ô Cần chú ý** (`AttentionBox`, `section.attention.panel`): mỗi mục vẫn là
  `<a class="att att-{level}" href={href} title={title}>` gồm `span.sym` ("!" hoặc "•", `aria-hidden`), chữ ẩn
  `span.sr-only` "Nghiêm trọng: " / "Lưu ý: ", rồi `text`. Chỉ thêm thuộc tính `title`. Khi `title` thiếu/rỗng thì
  **không** render thuộc tính (`title={a.title || undefined}`), không bao giờ ghi `"undefined"`/`"null"`.
- **Dải Đang diễn ra** (`Ticker` → `Entry`): nội dung liên kết giữ `<span class="t">HH:MM</span> · text`. Thuộc tính
  `title` của `<a>` (và của `<span>` khi `href` null) đổi thành:
  - có `title`: `` `${giờ ?? "—"} · ${text} — ${title}` `` (dấu gạch dài U+2014, mỗi bên một dấu cách);
  - không có `title` (thiếu, `null`, rỗng): `` `${giờ ?? "—"} · ${text}` `` như cũ.
  Bản sao `li.dup` dùng cùng `Entry` nên mang cùng `title`.
  Mục có `href: null` vẫn là `<span>`; nó có thể dùng cùng quy tắc ghép `title` (không có `title` thì như cũ).
- **Kiểu dữ liệu** (`ui/src/api.ts`): `Attention.title: string`; `Activity.title?: string | null`.
- **Không có component mới, không có biến CSS mới.** Tooltip là tooltip gốc của trình duyệt (thuộc tính `title`), giống
  cách dải tin và thẻ agent đang làm; không thêm tooltip tự vẽ.

## 3. Trạng thái

Chữ `title` đúng từng ký tự (bảng A của requirements):

| Trạng thái / mục | `href` | `title` |
|---|---|---|
| TCBS hết hạn | `#/control?section=login` | `Mở Điều khiển: khối đăng nhập TCBS` |
| Quét lỗi liên tiếp | `#/control?section=run` | `Mở Điều khiển: khối nút lệnh` |
| KILL đang bật | `#/office?room=risk` | `Mở bảng Phòng Rủi ro` |
| Lệnh gần nhất lỗi | `#/control?section=run` | `Mở Điều khiển: khối nút lệnh` |
| Không đọc được tài khoản | `#/control` | `Mở Điều khiển` |
| Số liệu cũ | `#/office?room=market` | `Mở bảng Phòng Thị trường` |
| Cảnh báo một mã `<SYM>` | `#/chart/<SYM>` | `Mở biểu đồ <SYM>` |
| Cảnh báo chỉ số / rỗng / không hợp lệ | `#/office?room=market` | `Mở bảng Phòng Thị trường` |
| Báo cáo hôm nay `<tên>` | `#/control?report=<quote(tên)>` | `Mở báo cáo <tên>` (tên nguyên văn) |
| Lệnh xong / lỗi / bắt đầu | `#/control?section=run` | `Mở Điều khiển: khối nút lệnh` |

- **Rỗng**: không đổi — "✓ Không có gì cần chú ý"; "Chưa có hoạt động hôm nay". Không có liên kết nên không có `title`.
- **Đang tải / lỗi tải `/api/office`**: không đổi (màn Văn phòng AI giữ hành vi hiện có).
- **Dữ liệu cũ thiếu `title`** (API phiên bản trước): liên kết vẫn chạy, không có tooltip ở Cần chú ý, tooltip dải tin
  như cũ. Màn không vỡ.
- **Nội dung rất dài** (lỗi dài, tên báo cáo dài): ô Cần chú ý vẫn xuống dòng (`overflow-wrap: anywhere`); dải tin vẫn
  cắt `…` ở 48ch — `title` mang đủ chữ nên rê chuột đọc được toàn bộ. Tooltip gốc tự xuống dòng; không giới hạn độ dài.
- **Tên báo cáo có ký tự đặc biệt** (dấu cách, `&`, `#`, `?`, chữ có dấu): trong `href` được mã hóa
  (`%20`, `%26`, ...), trong `title` để nguyên: `Mở báo cáo Bao cao & ghi chu.md`.
- **Rất nhiều mục**: không đổi — Cần chú ý cuộn trong `max-height: 260px`; dải tin tối đa 20 mục.
- **Bấm phòng khi bảng phòng khác đang mở**: không xảy ra từ ô Cần chú ý (dialog che màn và bẫy focus); nếu hash đổi từ
  nơi khác thì `RoomPanel` chuyển phòng như t40.
- **Không có trạng thái disabled**: mục nào cũng bấm được (trừ mục dải tin `href: null`, là chữ thường).

## 4. Cửa sổ hẹp

Không thay đổi gì dưới các breakpoint hiện có (`1199.98px`, `899.98px`, `599.98px`). Trên màn cảm ứng không có hover
nên tooltip `title` không hiện; đó là chấp nhận được vì `title` chỉ là thông tin bổ sung — chữ của mục đã nói mục là gì,
và đích được đọc cho trình đọc màn hình qua mô tả truy cập. Bảng phòng mở dạng toàn màn ở cửa sổ hẹp như t40.

## 5. Trợ năng

- **Thứ tự bàn phím**: không đổi. Tab đi qua các mục Cần chú ý theo thứ tự hiển thị, rồi các phần khác của màn, rồi các
  mục dải tin (bản sao `li.dup` có `tabIndex=-1` và `aria-hidden`), rồi nút tạm dừng dải tin. Enter mở đích. Không thêm
  phím tắt.
- **Tên truy cập**: mỗi liên kết Cần chú ý có tên = "Nghiêm trọng: "/"Lưu ý: " + `text` (không đổi); `title` trở thành
  **mô tả truy cập** (vì tên đã có từ nội dung). Ví dụ trình đọc màn hình đọc: "Nghiêm trọng: KILL đang bật — không mua
  mới, liên kết, Mở bảng Phòng Rủi ro". Liên kết dải tin: tên "13:14 · TCB: theo kế hoạch cần bán", mô tả
  "13:14 · TCB: theo kế hoạch cần bán — Mở biểu đồ TCB".
- **Khi đích là bảng phòng**: dialog mở và focus nhảy vào tiêu đề bảng (t40), nên trình đọc màn hình đọc tên phòng.
  Đóng bảng thì focus về thẻ phòng tương ứng (hành vi t40: thẻ của phòng vừa mở), không về mục Cần chú ý — chấp nhận,
  không đổi `RoomPanel` (ngoài phạm vi).
- **Khi đích là màn khác**: điều hướng hash như mọi liên kết trong ứng dụng; không thêm thông báo `aria-live`.
- **Tương phản, chuyển động**: không đổi màu, không thêm chuyển động. Dải tin vẫn tôn trọng `prefers-reduced-motion`.

## 6. Checkpoints

1. **UX-1** Trong `/api/office`, mỗi mục `attention` có đúng các khóa `level, text, href, title` theo thứ tự đó; mỗi mục
   `activity` có đúng `at, text, href, title`; `title` là chuỗi không rỗng.
2. **UX-2** TCBS hết hạn → mục Cần chú ý có `href="#/control?section=login"`, `title="Mở Điều khiển: khối đăng nhập TCBS"`.
3. **UX-3** Quét lỗi liên tiếp và lệnh gần nhất lỗi → mỗi mục có `href="#/control?section=run"`,
   `title="Mở Điều khiển: khối nút lệnh"`.
4. **UX-4** KILL đang bật → `href="#/office?room=risk"`, `title="Mở bảng Phòng Rủi ro"`.
5. **UX-5** Không đọc được tài khoản → `href="#/control"`, `title="Mở Điều khiển"`.
6. **UX-6** Số liệu cũ (đã từng quét thành công hay chưa) → `href="#/office?room=market"`, `title="Mở bảng Phòng Thị trường"`.
7. **UX-7** Cảnh báo của một mã (ở cả Cần chú ý và Đang diễn ra) → `href="#/chart/<SYM>"`, `title="Mở biểu đồ <SYM>"`
   với `<SYM>` đã viết hoa và bỏ phần từ dấu `.` (`fpt.vn` → `FPT`); `text` giữ symbol gốc.
8. **UX-8** Cảnh báo có symbol `VNINDEX`, `VN30`, khóa của `indices`, rỗng/thiếu, hoặc không khớp `^[A-Z0-9]+$` (vd
   `"A B"`, `"VN-30"`) → `href="#/office?room=market"`, `title="Mở bảng Phòng Thị trường"`; không mục Cần chú ý hay Đang
   diễn ra nào còn `href="#/"`.
9. **UX-9** Báo cáo hôm nay (mọi loại, kể cả thư mục) → `href="#/control?report="+quote(tên, safe="")`,
   `title="Mở báo cáo "+tên` với tên nguyên văn (dấu cách, `&` không bị mã hóa trong `title`).
10. **UX-10** Các mục lệnh trong Đang diễn ra (bắt đầu, đã xong, lỗi) → `href="#/control?section=run"`,
    `title="Mở Điều khiển: khối nút lệnh"`.
11. **UX-11** `text`, `level`, `at`, thứ tự, giới hạn 20 mục, điều kiện xuất hiện, và toàn bộ `rooms` (gồm `href` của
    phòng và của dòng `details`, vd dòng `kill` của `risk` vẫn `#/`) không đổi.
12. **UX-12** Liên kết `a.att` render `title` bằng `title` của mục; mục không có `title` thì liên kết không có thuộc
    tính `title` (không phải chuỗi `"undefined"`/`"null"`/rỗng).
13. **UX-13** Nội dung nhìn thấy và chữ ẩn "Nghiêm trọng: "/"Lưu ý: " của mục Cần chú ý không đổi; không có lớp CSS
    hay biến CSS mới trong `styles.css` cho thay đổi này.
14. **UX-14** Liên kết dải tin có `title="<HH:MM hoặc —> · <text> — <title>"` (gạch dài U+2014, có dấu cách hai bên)
    khi mục có `title`, và `"<HH:MM hoặc —> · <text>"` khi không có; nội dung nhìn thấy không đổi.
15. **UX-15** Bản sao `li.dup` của dải tin mang cùng `title` với bản gốc, vẫn `aria-hidden` và `tabIndex=-1`.
16. **UX-16** Mục dải tin `href: null` vẫn là `<span>`, không phải liên kết.
17. **UX-17** Đang ở `#/office`, bấm mục Cần chú ý `#/office?room=risk` thì hash thành `#/office?room=risk` và dialog
    Phòng Rủi ro hiện trên màn Văn phòng AI; tương tự `#/office?room=market` mở Phòng Thị trường.
18. **UX-18** Liên kết là `<a href>` thường, không chặn Ctrl/⌘-bấm; thứ tự Tab của các mục không đổi.
19. **UX-19** `ui/src/api.ts`: `Attention.title: string`, `Activity.title?: string | null`; `tsc`/`npm run build` không lỗi.
20. **UX-20** `HUONG_DAN.md` phần Văn phòng AI: đoạn **Cần chú ý** nêu đích từng loại mục, chứa
    `#/control?section=login`, `#/control?section=run`, `#/office?room=risk`, `#/office?room=market`, nói rê chuột hiện
    nơi sẽ mở, và không còn câu "của chỉ số thì về Dashboard"; đoạn **Đang diễn ra** nêu báo cáo mở
    `#/control?report=<tên>`, mục lệnh mở khối nút lệnh, cảnh báo theo quy tắc như Cần chú ý.
