# t42: Mục Cần chú ý và Đang diễn ra trỏ đúng đích

## 1. Goal

Các mục trong ô **Cần chú ý** (`_attention`) và dải **Đang diễn ra** (`_activity`, `_report_activity`) của màn
"Văn phòng AI" (`tradingagents/ui/views.py`, `GET /api/office`) hiện chỉ dẫn về `#/` hoặc `#/control` chung chung.
Đổi để mỗi mục mở đúng chỗ liên quan bằng các liên kết sâu đã có (t39: `?section=`, `?report=`) và bảng chi tiết
phòng (t40: `#/office?room=<id>`), kèm một mô tả đích (`title`) để người dùng biết bấm vào sẽ mở gì.

## 2. Scope

### Có trong phạm vi

- Bảng ánh xạ điều kiện → `href` + `title` (mục 3, bảng A) áp dụng trong `_attention`, `_activity`,
  `_report_activity`.
- Thêm khóa `title` (chuỗi, luôn có) vào mỗi mục `attention` và mỗi mục `activity` của `GET /api/office`.
- Frontend `ui/src/Office.tsx`: hiện `title` làm thuộc tính `title` của liên kết; `ui/src/api.ts`: thêm `title` vào
  kiểu `Attention` và `Activity`.
- Kiểm thử: `tests/test_ui_office.py` (pytest) và `ui/src/Office.test.tsx` (vitest); cập nhật dữ liệu mẫu
  `ui/src/fixtures.ts` nếu cần.
- Cập nhật `HUONG_DAN.md` (đoạn **Cần chú ý** và **Đang diễn ra** trong phần "Văn phòng AI", khoảng dòng 512–514).

### Ngoài phạm vi

- Không đổi chữ (`text`), mức (`level`), thứ tự, điều kiện xuất hiện, giờ (`at`) hay giới hạn 20 mục của các mục.
- Không đổi `href` của thẻ phòng (`rooms[].href`) hay của các dòng `details` trong phòng (`_row`, `_symbol_href`,
  `_market_details`, `_risk_details`, ...). Hàm `_symbol_href` và `_href` hiện dùng cho phòng phải giữ nguyên hành vi
  với các nơi gọi đó.
- Không thêm tham số liên kết sâu mới cho Dashboard, Điều khiển, Chart, Tài khoản; không đổi `RoomPanel`.
- Mục "Không đọc được tài khoản" (`book_error`) không có trong ý tưởng: giữ `href` `#/control`, chỉ thêm `title`
  (bảng A, dòng 5).
- Không thêm endpoint, không đổi khóa nào khác của `GET /api/office`.

## 3. Acceptance criteria

Quy ước: "mã cảnh báo" của một cảnh báo `a` là `str(a.get("symbol") or "")` viết hoa, bỏ phần từ dấu `.` đầu tiên
(`"fpt.vn"` → `"FPT"`). Cảnh báo là **của chỉ số** khi mã cảnh báo rỗng, là `VNINDEX` hoặc `VN30`, nằm trong
`o["indices"]`, hoặc không khớp `^[A-Z0-9]+$`; ngược lại là **của một mã**. `<tên>` là tên file báo cáo (`r["name"]`);
trong `href` nó được mã hóa như `_report_href` hiện có (`quote(name, safe='')`), trong `title` để nguyên.

### Bảng A: điều kiện → đích

| # | Mục | `href` | `title` |
|---|-----|--------|---------|
| 1 | Cần chú ý: TCBS hết hạn | `#/control?section=login` | `Mở Điều khiển: khối đăng nhập TCBS` |
| 2 | Cần chú ý: quét lỗi liên tiếp (`scan.red`) | `#/control?section=run` | `Mở Điều khiển: khối nút lệnh` |
| 3 | Cần chú ý: KILL đang bật | `#/office?room=risk` | `Mở bảng Phòng Rủi ro` |
| 4 | Cần chú ý: lệnh chạy gần nhất lỗi | `#/control?section=run` | `Mở Điều khiển: khối nút lệnh` |
| 5 | Cần chú ý: không đọc được tài khoản | `#/control` (không đổi) | `Mở Điều khiển` |
| 6 | Cần chú ý: số liệu cũ | `#/office?room=market` | `Mở bảng Phòng Thị trường` |
| 7 | Cảnh báo (Cần chú ý và Đang diễn ra) của một mã `<SYM>` | `#/chart/<SYM>` | `Mở biểu đồ <SYM>` |
| 8 | Cảnh báo (Cần chú ý và Đang diễn ra) của chỉ số | `#/office?room=market` | `Mở bảng Phòng Thị trường` |
| 9 | Đang diễn ra: một báo cáo hôm nay | `#/control?report=<tên mã hóa>` | `Mở báo cáo <tên>` |
| 10 | Đang diễn ra: lệnh đã xong / lệnh lỗi | `#/control?section=run` | `Mở Điều khiển: khối nút lệnh` |
| 11 | Đang diễn ra: bắt đầu lệnh | `#/control?section=run` | `Mở Điều khiển: khối nút lệnh` |

Chữ `title` phải đúng từng ký tự như bảng (dấu hai chấm rồi một dấu cách; `<SYM>` là mã cảnh báo đã chuẩn hóa).

### Backend (`views.office`, `GET /api/office`)

- **AC-1** Mỗi mục trong `attention` là một dict có đúng các khóa `level`, `text`, `href`, `title` (theo thứ tự đó);
  mỗi mục trong `activity` có đúng các khóa `at`, `text`, `href`, `title` (theo thứ tự đó). `title` là chuỗi không rỗng.
  Khi không có mục nào thì `attention == []` và `activity == []` như trước.
- **AC-2** Phiên TCBS hết hạn → mục Cần chú ý `bad` có `href == "#/control?section=login"` và
  `title == "Mở Điều khiển: khối đăng nhập TCBS"` (bảng A dòng 1).
- **AC-3** Quét lỗi liên tiếp (`scan.red`) → mục `bad` có `href == "#/control?section=run"`,
  `title == "Mở Điều khiển: khối nút lệnh"` (dòng 2).
- **AC-4** KILL đang bật (`risk_kill_switch` hoặc file KILL) → mục `bad` "KILL đang bật — không mua mới" có
  `href == "#/office?room=risk"`, `title == "Mở bảng Phòng Rủi ro"` (dòng 3).
- **AC-5** Lần chạy gần nhất có `status == "error"` → mục `bad` "Lệnh <command> lỗi: ..." có
  `href == "#/control?section=run"`, `title == "Mở Điều khiển: khối nút lệnh"` (dòng 4).
- **AC-6** `scan.book_error` có giá trị → mục `warn` vẫn có `href == "#/control"`, và `title == "Mở Điều khiển"` (dòng 5).
- **AC-7** `scan.stale` → mục `warn` "Số liệu cũ: ..." có `href == "#/office?room=market"`,
  `title == "Mở bảng Phòng Thị trường"` (dòng 6), dù đã từng quét thành công hay chưa.
- **AC-8** Cảnh báo mức `action` của mã `TCB` → mục Cần chú ý `warn` có `href == "#/chart/TCB"`,
  `title == "Mở biểu đồ TCB"`. Cảnh báo có `symbol == "fpt.vn"` → `href == "#/chart/FPT"`, `title == "Mở biểu đồ FPT"`;
  `text` vẫn giữ symbol gốc như hiện nay.
- **AC-9** Cảnh báo mức `action` có `symbol` là `VNINDEX`, `VN30`, một khóa của `o["indices"]`, `None`/thiếu, chuỗi
  rỗng, hoặc chuỗi không hợp lệ (ví dụ `"A B"`, `"VN-30"`) → mục Cần chú ý có `href == "#/office?room=market"`,
  `title == "Mở bảng Phòng Thị trường"`. Không mục nào còn `href == "#/"`.
- **AC-10** Cảnh báo mức `watch` và `info` vẫn không vào Cần chú ý (không đổi).
- **AC-11** Trong `activity`, mỗi cảnh báo (mọi mức) dùng cùng quy tắc AC-8/AC-9: mã → `#/chart/<SYM>` +
  `Mở biểu đồ <SYM>`; chỉ số/rỗng/không hợp lệ → `#/office?room=market` + `Mở bảng Phòng Thị trường`.
- **AC-12** Trong `activity`, mỗi báo cáo hôm nay (mọi `type`: `research`, `ranking`, `morning`, `evening`, loại khác,
  kể cả báo cáo là thư mục) có `href == _report_href(name)`, tức `"#/control?report=" + quote(name, safe="")`, và
  `title == "Mở báo cáo " + name`. Ví dụ báo cáo `FPT.VN_<ngày>_09-30-00.md` →
  `href == "#/control?report=FPT.VN_<ngày>_09-30-00.md"`; tên có dấu cách hoặc `&` được mã hóa trong `href`
  (`%20`, `%26`) nhưng để nguyên trong `title`.
- **AC-13** Lần chạy đã có `finished_at` (xong hoặc lỗi) → mục "Lệnh <command> đã xong" / "Lệnh <command> lỗi: ..."
  có `href == "#/control?section=run"`, `title == "Mở Điều khiển: khối nút lệnh"`; mục "Bắt đầu lệnh <command>" cũng
  vậy. Lần chạy đang chạy chỉ có mục bắt đầu, với cùng `href`/`title`. Không có runner hoặc run không có `command` thì
  không có mục lệnh nào (như cũ).
- **AC-14** Thứ tự, `text`, `level`, `at`, giới hạn 20 mục mới nhất của `activity`, thứ tự của `attention` và các số
  `tower.attention`, `tower.alerts` không đổi so với trước (các kiểm thử cũ chỉ cần sửa `href` và thêm `title`).
- **AC-15** `rooms` (kể cả `href` của từng phòng và của từng dòng `details`) không đổi: ví dụ dòng `kill` của phòng
  `risk` vẫn có `href == "#/"`, dòng `index` của phòng `market` vẫn `#/`, cảnh báo trong `details` của phòng `risk`
  với symbol không hợp lệ vẫn `#/`.

### Frontend (`ui/src/Office.tsx`, `ui/src/api.ts`)

- **AC-16** `ui/src/api.ts`: kiểu `Attention` có thêm `title: string`; kiểu `Activity` có thêm `title` (chuỗi; cho
  phép thiếu hoặc `null` để dữ liệu cũ không làm vỡ màn). `npm run build`/`tsc` không báo lỗi kiểu.
- **AC-17** Mỗi liên kết trong ô Cần chú ý (`a.att`) có `href` bằng `href` của mục và thuộc tính `title` bằng `title`
  của mục. Ví dụ mục `{level:"bad", text:"KILL đang bật — không mua mới", href:"#/office?room=risk",
  title:"Mở bảng Phòng Rủi ro"}` → liên kết có `href="#/office?room=risk"`, `title="Mở bảng Phòng Rủi ro"`. Mục thiếu
  `title` thì liên kết không có thuộc tính `title` (không ghi `"undefined"`). Nội dung hiển thị và chữ ẩn
  "Nghiêm trọng: "/"Lưu ý: " không đổi.
- **AC-18** Mỗi liên kết trong dải Đang diễn ra có thuộc tính `title` là `"<HH:MM hoặc —> · <text> — <title>"` khi mục
  có `title` (ví dụ `"13:14 · TCB: theo kế hoạch cần bán — Mở biểu đồ TCB"`), và giữ `"<HH:MM> · <text>"` như cũ khi
  mục không có `title`. Nội dung hiển thị của liên kết không đổi. Bản sao ẩn (`li.dup`) mang cùng `title`.
- **AC-19** Mục Đang diễn ra có `href: null` vẫn hiện dạng chữ (`span`), không phải liên kết (không đổi).
- **AC-20** Bấm mục Cần chú ý có `href="#/office?room=risk"` khi đang ở `#/office` làm hash thành
  `#/office?room=risk` và bảng chi tiết Phòng Rủi ro (dialog) hiện ra trên màn Văn phòng AI; tương tự
  `#/office?room=market` mở bảng Phòng Thị trường.

### Tài liệu

- **AC-21** `HUONG_DAN.md`, đoạn **Cần chú ý**: nêu đích của từng loại mục theo bảng A (TCBS hết hạn → khối đăng nhập
  ở Điều khiển; quét lỗi và lệnh lỗi → khối nút lệnh; KILL → bảng Phòng Rủi ro; số liệu cũ → bảng Phòng Thị trường;
  cảnh báo một mã → biểu đồ mã đó; cảnh báo chỉ số → bảng Phòng Thị trường) và rằng rê chuột lên mục hiện mô tả nơi
  sẽ mở. Câu cũ "của chỉ số thì về Dashboard" bị thay. Chuỗi `#/control?section=login`, `#/control?section=run`,
  `#/office?room=risk`, `#/office?room=market` xuất hiện trong phần Văn phòng AI.
- **AC-22** `HUONG_DAN.md`, đoạn **Đang diễn ra**: nêu bấm báo cáo mở đúng báo cáo đó ở Điều khiển
  (`#/control?report=<tên>`), bấm mục lệnh mở khối nút lệnh, bấm cảnh báo theo quy tắc như Cần chú ý. Các kiểm thử tài
  liệu hiện có (`ui/src/officeDocs.test.ts`, `ui/src/deepLinkDocs.test.ts`, các test docs trong `tests/`) vẫn qua.

### Kiểm thử

- **AC-23** `tests/test_ui_office.py` có kiểm thử cho mỗi dòng của bảng A (href và title), cho chuẩn hóa mã
  (`fpt.vn`), cho cảnh báo chỉ số/symbol rỗng/không hợp lệ, cho tên báo cáo cần mã hóa, và cho AC-15. Các kiểm thử
  cũ đang khẳng định `"#/"` hoặc `"#/control"` cho các mục này được sửa theo bảng A.
- **AC-24** `ui/src/Office.test.tsx` có kiểm thử cho AC-17, AC-18 (cả có và không có `title`) và AC-20.
- **AC-25** `pytest` (toàn bộ) và `npm test` trong `ui/` đều qua.

## 4. Notes for the team

- Backend Python, các hàm ở `tradingagents/ui/views.py` khoảng dòng 384–640: `_href`, `_symbol_href`, `_report_href`,
  `_attention` (hàm con `add(level, text, href)`), `_report_activity`, `_activity`. `_href`/`_symbol_href` đang được
  các dòng `details` của phòng dùng và trả `"#/"` cho chỉ số: không đổi chúng; viết hàm mới (ví dụ `_alert_link(a,
  indices) -> (href, title)`) cho cảnh báo của Cần chú ý/Đang diễn ra. `_INDEX_CODES = {"VNINDEX", "VN30"}`.
- `_report_href(name)` đã trả `#/control?report=<quote(name, safe='')>`; dùng lại nó.
- Id phòng hợp lệ (t40): `market`, `strategy`, `analysts`, `trading`, `risk`, `account`, `news`, `debate`. Màn Văn
  phòng AI đọc `room` qua `useHashParams` nên đổi hash sang `#/office?room=<id>` khi đang ở màn này sẽ mở bảng.
- Màn Điều khiển đọc `section` (`CONTROL_SECTIONS` trong `ui/src/hashParams.ts`: `run`, `login`, `reports`) và
  `report`. Khối `login` chỉ hiện khi TCBS cần đăng nhập; khi không hiện, tham số bị bỏ qua (hành vi t39, không đổi).
- Kiểm thử backend: `pytest` với marker `@pytest.mark.unit`; các helper `_scans`, `_loop`, `_runner`, `_report`,
  hằng `DAY`, `AFTER`, `IN_SESSION` đã có trong `tests/test_ui_office.py`. Kiểm thử so sánh dict bằng `==`, nên mọi
  khẳng định nguyên dict cũ phải thêm `title`.
- Frontend: React + TypeScript + Vite; kiểm thử vitest + Testing Library (`cd ui && npm test` = `vitest run`). Dữ liệu
  mẫu `office` ở `ui/src/fixtures.ts`. Component `AttentionBox` và `Entry` (ticker) trong `ui/src/Office.tsx`.
- Văn bản giao diện và tài liệu bằng tiếng Việt; giữ phong cách `HUONG_DAN.md` (đoạn in đậm, câu ngắn, liên kết sâu
  trong backtick).
- `GET /api/office` vẫn chỉ đọc: không ghi file, không gọi mạng.
