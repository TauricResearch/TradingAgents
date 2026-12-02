# t39: Liên kết sâu vào Dashboard và Điều khiển

## 1. Goal

Cho phép một liên kết mở đúng chỗ trong màn Điều khiển (`#/control`) và Dashboard (`#/`) thay vì đầu trang: các màn
này đọc tham số sau dấu `?` trong hash (`App.tsx` đã bỏ phần `?...` khi chọn màn và đánh dấu thanh bên) để mở sẵn một
báo cáo, chọn sẵn bộ lọc, hoặc cuộn tới, làm nổi và đặt focus vào một khối hay một dòng. Tham số sai thì bị bỏ qua và
màn mở như hiện nay.

## 2. Scope

### Có trong phạm vi

- Một hàm dùng chung đọc tham số hash, đặt trong file mới `ui/src/hashParams.ts` (tên gợi ý; người lập kế hoạch có
  thể đổi tên nhưng phải là một module dùng chung cho cả hai màn), kèm một hook React nghe sự kiện `hashchange`.
- Điều khiển (`ui/src/Control.tsx`): tham số `report`, `filter`, `section` (`run` | `login` | `reports`).
- Dashboard (`ui/src/Dashboard.tsx`): tham số `section` (`holdings` | `alerts` | `market`) và `symbol`.
- Cơ chế "làm nổi" dùng chung: cuộn tới phần tử, đặt `tabIndex={-1}` và focus, thêm class CSS nổi tạm thời; tôn trọng
  `prefers-reduced-motion: reduce`.
- CSS cho class nổi trong `ui/src/styles.css`.
- Kiểm thử vitest cho tham số hợp lệ, không hợp lệ và biên.
- Cập nhật `HUONG_DAN.md` (mục giao diện web) mô tả các liên kết sâu mới (quy định trong `CLAUDE.md`).

### Ngoài phạm vi

- Màn Tài khoản (`#/account`), Backtest, Chart, Văn phòng AI: không đọc tham số trong lần này.
- Sửa các liên kết hiện có (ví dụ "Cần chú ý" ở Văn phòng AI, banner "Đăng nhập lại" ở Dashboard) để trỏ tới liên kết
  sâu: không bắt buộc, để việc sau.
- Giữ tham số qua các chuyển hướng cũ trong `REDIRECTS` (`#/reports`, `#/alerts`, `#/status`): không thay đổi.
- Ghi ngược tham số vào hash khi người dùng tự đổi bộ lọc / chọn báo cáo: không làm.
- Không thay đổi backend.

## 3. Acceptance criteria

Quy ước: "phần tử đích" là phần tử được cuộn tới. "Được làm nổi" nghĩa là phần tử đích đồng thời: (a) có thuộc tính
`tabindex="-1"`, (b) là `document.activeElement`, (c) có class `deep-target`, (d) đã được gọi `scrollIntoView`. Mỗi
khối có thể là đích mang thuộc tính `data-section="<giá trị>"` để kiểm thử tìm được nó.

### Hàm đọc tham số dùng chung

- **AC-1** `hashParams("#/control?report=abc&filter=morning")` trả về đối tượng mà `get("report") === "abc"` và
  `get("filter") === "morning"` (kiểu `URLSearchParams` hoặc tương đương có `get`).
- **AC-2** Hash không có `?` (`"#/control"`, `"#/"`, `""`) cho kết quả rỗng: `get` của mọi khoá trả `null`.
- **AC-3** Giá trị được giải mã URL: `hashParams("#/control?report=VN30%202026-11-30")` → `get("report") ===
  "VN30 2026-11-30"`; dấu `+` được hiểu là khoảng trắng như `URLSearchParams`.
- **AC-4** Khoá lặp lại (`?filter=morning&filter=evening`): `get("filter")` trả giá trị đầu tiên (`"morning"`).
- **AC-5** Chuỗi hỏng (`"#/?symbol=%E0%A4%A"`, `"#/??"`, `"#/?&&="`) không ném lỗi.
- **AC-6** Khi gọi không có đối số, hàm đọc `window.location.hash` hiện tại.
- **AC-7** Hook dùng chung trả về tham số mới sau khi hash đổi (sự kiện `hashchange`), kể cả khi chỉ phần `?...` đổi
  còn màn giữ nguyên (component không bị mount lại vì `ErrorBoundary` có `key` là hash gốc).

### Điều khiển (`#/control`)

- **AC-8** `#/control?report=<name>` với `<name>` trùng `Report.name` của một báo cáo trong `/api/reports`: sau khi
  danh sách tải xong, báo cáo đó được chọn và nội dung của nó được tải (gọi `getReportContent(name)`, hoặc
  `getReportTree`/`getReportFull` nếu `is_dir`), đúng như khi người dùng bấm vào mục đó.
- **AC-9** `report` không khớp báo cáo nào, hoặc rỗng (`?report=`): không báo cáo nào được chọn, không gọi API nội
  dung, màn hiện "Sẵn sàng. Bấm Morning hoặc Evening để bắt đầu." như khi không có tham số; không có lỗi hiển thị.
- **AC-10** Liên kết `report` chỉ áp dụng một lần cho mỗi giá trị hash: lần làm mới định kỳ của trạng thái hay danh sách
  báo cáo không chọn lại báo cáo đó sau khi người dùng đã chọn báo cáo khác.
- **AC-11** `#/control?filter=<loại>` với `<loại>` thuộc `all`, `morning`, `evening`, `ranking`, `research`: nút lọc
  tương ứng có class `chip-active` và danh sách chỉ hiện báo cáo loại đó (`all` hiện tất cả).
- **AC-12** `filter` không hợp lệ (`?filter=foo`, `?filter=`, `?filter=Morning` — so khớp phân biệt hoa thường):
  bộ lọc là `all` như mặc định.
- **AC-13** Sau khi mở bằng `filter`, người dùng vẫn bấm được nút lọc khác và bộ lọc đổi theo.
- **AC-14** `#/control?section=run`: khối nút chạy lệnh (`.control-buttons`, `data-section="run"`) được làm nổi.
- **AC-15** `#/control?section=reports`: khối danh sách báo cáo (`.control-reports`, `data-section="reports"`) được
  làm nổi.
- **AC-16** `#/control?section=login` khi banner đăng nhập TCBS đang hiện (chưa đăng nhập / hết hạn / phiên lỗi):
  banner `.control-login` (`data-section="login"`) được làm nổi. Khi banner không hiện (đã đăng nhập hợp lệ): tham số bị
  bỏ qua, không phần tử nào có class `deep-target`, không lỗi.
- **AC-17** `section` không hợp lệ (`?section=foo`, `?section=`, `?section=RUN`): không phần tử nào được làm nổi,
  `scrollIntoView` không được gọi, focus không bị đổi.
- **AC-18** Các tham số kết hợp được: `#/control?report=<name>&filter=ranking&section=reports` vừa chọn báo cáo, vừa
  đặt bộ lọc, vừa làm nổi khối báo cáo. Một tham số sai không làm hỏng các tham số đúng khác.
- **AC-19** Việc làm nổi xảy ra sau khi màn có dữ liệu (không phải lúc còn "Đang tải…"), và chỉ một lần cho mỗi giá
  trị hash: lần làm mới định kỳ (`REFRESH_MS`) hay poll lệnh chạy không cuộn hoặc lấy focus lại.

### Dashboard (`#/`)

- **AC-20** `#/?section=holdings`: khối bảng danh mục (bảng `.dashboard-table` hoặc phần tử bọc nó,
  `data-section="holdings"`) được làm nổi.
- **AC-21** `#/?section=alerts`: khối `.dashboard-alerts` (`data-section="alerts"`) được làm nổi.
- **AC-22** `#/?section=market`: khối `.dashboard-market` (`data-section="market"`) được làm nổi.
- **AC-23** `#/?symbol=<SYM>` với `<SYM>` là mã có trong `overview.tiles`: dòng `<tr>` của mã đó trong bảng danh mục
  được làm nổi. So khớp không phân biệt hoa thường (`?symbol=fpt` khớp `FPT`).
- **AC-24** `symbol` không có trong bảng (`?symbol=ZZZ`, `?symbol=`): không dòng nào được làm nổi, không lỗi, màn
  hiển thị như khi không có tham số.
- **AC-25** Có cả `symbol` hợp lệ và `section` hợp lệ: chỉ dòng của mã được làm nổi và nhận focus (symbol được ưu
  tiên). `symbol` sai và `section` đúng: khối của `section` được làm nổi.
- **AC-26** `section` không hợp lệ (`?section=foo`, `?section=HOLDINGS`): không phần tử nào được làm nổi.
- **AC-27** Bấm vào dòng đã được làm nổi vẫn mở `#/chart/<SYM>` như hiện nay.
- **AC-28** Việc làm nổi chỉ chạy sau khi `overview` đã tải, và chỉ một lần cho mỗi giá trị hash: lần làm mới
  `/api/overview` hoặc `/api/account` (120 s) không cuộn hoặc lấy focus lại.

### Focus, làm nổi và reduced motion

- **AC-29** Class `deep-target` được gỡ khỏi phần tử sau 2000 ms (kiểm bằng fake timers); focus vẫn ở phần tử đó.
- **AC-30** Khi `matchMedia("(prefers-reduced-motion: reduce)").matches` là `true`, `scrollIntoView` được gọi với
  `behavior: "auto"`; ngược lại với `behavior: "smooth"`. Trong cả hai trường hợp đều có `block: "start"` hoặc
  `"center"` (chọn một, dùng nhất quán).
- **AC-31** `styles.css` có quy tắc cho `.deep-target` dùng animation (hoặc transition), và trong khối
  `@media (prefers-reduced-motion: reduce)` có quy tắc đặt `animation: none` (và `transition: none` nếu dùng
  transition) cho `.deep-target`. Khi reduced motion, viền/nền tĩnh vẫn được phép để người dùng thấy chỗ đích.
- **AC-32** Phần tử được làm nổi phải có tên truy cập được (ví dụ `aria-label` hoặc tiêu đề bên trong), để trình đọc
  màn hình đọc được khi nhận focus: khối `run`, `reports`, `holdings` có `aria-label` (tiếng Việt) nếu chưa có;
  `alerts` và `market` giữ `aria-label` "Cảnh báo" và "Thị trường" hiện có.
- **AC-33** `tabIndex={-1}` chỉ thêm cho phần tử đích; không phần tử nào khác thay đổi thứ tự Tab so với hiện tại.

### Thanh bên và hành vi không đổi

- **AC-34** Với `#/control?report=x`, `#/control?section=run`, mục "Điều khiển" trên thanh bên có class `nav-item on`
  và `aria-current="page"`; với `#/?section=alerts`, `#/?symbol=FPT`, mục "Dashboard" được đánh dấu như vậy.
- **AC-35** Không có tham số (`#/control`, `#/`) hoặc chỉ có tham số lạ (`#/?foo=bar`): màn hiển thị giống hệt hiện nay,
  không phần tử nào có class `deep-target`, `scrollIntoView` không được gọi; toàn bộ kiểm thử hiện có vẫn qua.
- **AC-36** Đổi hash khi đang ở cùng màn (ví dụ từ `#/control?filter=morning` sang `#/control?filter=evening`, hoặc từ
  `#/?section=alerts` sang `#/?section=market`) áp dụng tham số mới: bộ lọc đổi theo / khối mới được làm nổi.
- **AC-37** `HUONG_DAN.md` liệt kê các liên kết sâu: `#/control?report=…`, `?filter=…`, `?section=run|login|reports`,
  `#/?section=holdings|alerts|market`, `#/?symbol=…`, và nói rằng tham số sai bị bỏ qua.

## 4. Notes for the team

- Giao diện: React 19 + TypeScript, Vite, thư mục `ui/`. Kiểm thử: vitest + Testing Library + jsdom
  (`cd ui && npx vitest run`; kiểm kiểu `npm run typecheck`; build `npm run build`). File kiểm thử đặt cạnh mã:
  `ui/src/<Tên>.test.tsx` (ví dụ `hashParams.test.ts`, bổ sung vào `Control.test.tsx`, `Dashboard.test.tsx`,
  `Shell.test.tsx`/`App.test.tsx` cho thanh bên).
- `App.tsx` dùng `raw.split("?")[0]` để chọn màn và `route` cho thanh bên; `ErrorBoundary key={hash}` dùng hash gốc nên
  đổi riêng phần `?...` không mount lại màn — màn phải tự nghe `hashchange` (AC-7, AC-36). Không cần đổi cách
  `App.tsx` chọn màn.
- `ControlView` và `DashboardView` là component thuần nhận props, có test riêng; nên giữ kiểu đó (ví dụ truyền
  `filter` ban đầu / `target` qua props hoặc đọc hook trong component mặc định). `Filter` và `FILTERS` đã có trong
  `Control.tsx`; dùng lại để kiểm hợp lệ.
- So khớp `report` theo `Report.name` (không phải `filename`) vì danh sách dùng `name` khi chọn
  (`onSelectReport?.(r.name)`).
- jsdom không có `Element.prototype.scrollIntoView`: kiểm thử phải stub nó (`vi.fn()`). `matchMedia` đã được giả lập
  trong `ui/src/test-setup.ts` (luôn `matches: false`); muốn thử reduced motion thì stub như `Office.test.tsx`
  (`vi.stubGlobal("matchMedia", …)`). `Office.tsx` đã có hằng `REDUCED_MOTION = "(prefers-reduced-motion: reduce)"`.
- CSS: `styles.css` đã có khối `@media (prefers-reduced-motion: reduce)` ở khoảng dòng 432 và một kiểm thử
  (`officeStyles.test.ts`) yêu cầu khối đó nằm sau `@keyframes ticker`; thêm quy tắc `.deep-target` vào khối hiện có thay
  vì tạo khối mới trước nó. Có thể kiểm AC-31 bằng cách đọc `styles.css` như `officeStyles.test.ts` / `Shell.test.tsx`.
- Ngôn ngữ (CLAUDE.md): tên định danh, comment bằng tiếng Anh; nhãn, `aria-label` cho người dùng bằng tiếng Việt.
- Sau khi đổi mã, chạy `.venv/bin/python scripts/codegraph.py` để cập nhật code graph nếu nó bao gồm `ui/`
  (`--check` cho biết có cũ hay không). Cập nhật `HUONG_DAN.md` (AC-37).
