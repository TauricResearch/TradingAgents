# t40: Bảng chi tiết phòng trong Văn phòng AI

## 1. Goal

Hiện bấm một thẻ phòng trên màn "Văn phòng AI" (`ui/src/Office.tsx`) sẽ rời trang, sang `room.href`. Đổi lại: bấm thẻ
phòng (ở cả chế độ 3D và Phẳng) mở một **bảng chi tiết** (dialog) ngay trên màn. Bảng hiện tên phòng, các con số
(`metrics`), danh sách mục `details` mà t38 đã thêm vào `GET /api/office` (mỗi mục là một liên kết), và một nút
"Mở <màn hình>" tới đúng khối của màn liên quan qua các liên kết sâu của t39. Trạng thái mở nằm trong URL
(`#/office?room=<id>`) để chia sẻ được, và nút Back của trình duyệt đóng bảng.

## 2. Scope

### Có trong phạm vi

- Thành phần mới `RoomPanel` (trong `ui/src/Office.tsx` hoặc file riêng `ui/src/RoomPanel.tsx`, tùy người lập kế
  hoạch), vẽ từ `Room` đã có trong dữ liệu `/api/office` (`id`, `name`, `metrics`, `note`, `details`).
- Bố cục theo độ rộng: ngăn kéo bên phải khi khung nhìn từ 900px, toàn màn hình khi dưới 900px (CSS trong
  `ui/src/styles.css`).
- Đồng bộ trạng thái mở với hash `#/office?room=<id>` (đọc bằng `useHashParams` / `hashParams` trong
  `ui/src/hashParams.ts`).
- Danh sách mục theo từng `kind` của `RoomDetail` (`ui/src/api.ts`) và nút "Mở <màn hình>" cho từng phòng (bảng ở
  AC-14).
- Truy cập: `role="dialog"`, `aria-modal`, tên dialog, quản lý focus, Escape / nút ✕ / bấm nền để đóng, giữ Tab trong
  dialog.
- Thẻ phòng: thay mũi tên `→` bằng chữ "Xem chi tiết", trạng thái hover/focus rõ ràng.
- Kiểm thử vitest; cập nhật `HUONG_DAN.md` mục 3m (phần "Văn phòng AI").

### Ngoài phạm vi

- Không đổi backend, không đổi `GET /api/office`, không thêm endpoint (không có `GET /api/office/rooms/{id}`): bảng
  dùng `details` đã có trong mỗi lần tải `/api/office`. Không tải thêm gì khi mở bảng.
- Không đổi kiểu trong `ui/src/api.ts` (trừ khi cần export thêm một kiểu đã có).
- Không đổi màn Dashboard, Điều khiển, Tài khoản, Chart; không thêm tham số liên kết sâu mới cho các màn đó (màn Tài
  khoản vẫn chưa đọc tham số).
- Không đổi các phần khác của Văn phòng AI (Cần chú ý, Trung tâm điều hành, Agent, Bảng giá, Đang diễn ra, nút 3D/Phẳng).
- Không đổi `App.tsx` ngoài mức tối thiểu nếu thật sự cần (hiện `App.tsx` đã bỏ phần `?…` khi chọn route, nên
  `#/office?room=…` đã hiện màn Văn phòng AI và đánh dấu mục "Văn phòng AI" ở thanh bên).
- Không có nút nào trong bảng chạy lệnh hay đặt lệnh.

## 3. Acceptance criteria

Quy ước: "`<id>`" là một trong 8 id phòng `market`, `strategy`, `analysts`, `trading`, `risk`, `account`, `news`,
`debate`. "Thẻ phòng" là phần tử `.room[data-room="<id>"]`. "Bảng" là phần tử `role="dialog"` của bảng chi tiết.
"Dữ liệu mẫu" là `office` trong `ui/src/fixtures.ts`.

### Thẻ phòng và mở bảng

- **AC-1** Mỗi thẻ phòng là một liên kết có `href="#/office?room=<id>"` (không còn là `room.href`), ở cả chế độ 3D và
  Phẳng. Bấm thẻ phòng `risk` khi hash là `#/office` làm hash thành `#/office?room=risk` và màn vẫn là Văn phòng AI
  (không sang Dashboard hay Điều khiển); bảng của phòng Rủi ro hiện ra.
- **AC-2** Trong `.room-foot` của mỗi thẻ, phần tử `.arrow` với chữ `→` không còn; thay vào đó là chữ hiển thị
  "Xem chi tiết". Tên truy cập (accessible name) của thẻ chứa tên phòng (ví dụ "Phòng Rủi ro"). Các bàn làm việc
  (`.room-foot > .desks`, `aria-hidden`) giữ nguyên.
- **AC-3** `ui/src/styles.css` có quy tắc cho `.room:hover` và `.room:focus-visible` làm thẻ khác rõ với trạng thái
  thường: `.room:focus-visible` có `outline` (không phải `none`/`0`) và `.room:hover` đổi ít nhất màu viền hoặc nền.
  Không thêm `rotate`/`skew`/`perspective`/`translateZ` và không thêm `height` cố định hay `overflow: hidden` cho
  `.room` (các test hiện có trong `ui/src/officeStyles.test.ts` vẫn qua).
- **AC-4** Mở trực tiếp `#/office?room=<id>` (ví dụ dán URL chia sẻ, tải lại trang) với `<id>` hợp lệ: khi dữ liệu
  đã tải xong, bảng của phòng đó hiện ra mà không cần bấm gì. Trước khi dữ liệu tải xong (đang "Đang tải…" hoặc lỗi
  lần đầu) thì không có bảng và không lỗi.
- **AC-5** `#/office?room=` với giá trị rỗng, sai (`foo`, `RISK` viết hoa), hoặc id không có trong `data.rooms`:
  không có bảng, màn hiện như `#/office`, không lỗi, không có thông báo lỗi. Tham số khác trong hash bị bỏ qua.
  Lặp khóa (`?room=risk&room=market`) thì lấy giá trị đầu tiên (như `hashParams`).
- **AC-6** Đổi hash từ `#/office?room=risk` sang `#/office?room=market` (sự kiện `hashchange`) thì bảng chuyển sang
  nội dung phòng Thị trường; chỉ có đúng một bảng trên trang tại mọi lúc.

### Nội dung bảng

- **AC-7** Bảng có `role="dialog"`, `aria-modal="true"` và tên truy cập là tên phòng (qua `aria-labelledby` trỏ tới
  tiêu đề trong bảng có chữ `room.name`, ví dụ "Phòng Rủi ro"). `getByRole("dialog", { name: "Phòng Rủi ro" })` tìm
  thấy bảng.
- **AC-8** Bảng hiện mọi `metrics` của phòng theo đúng thứ tự, mỗi số có nhãn, cùng định dạng và màu như trên thẻ
  phòng (cùng hàm định dạng `figure`: giá trị `null` hiện `—`, `true`/`false` hiện "Bật"/"Tắt", v.v.). `note` của
  phòng (nếu khác `null`) hiện trong bảng.
- **AC-9** Mỗi dòng `details` của phòng là đúng một mục trong một danh sách (`ul`/`ol`), theo đúng thứ tự của
  `details`; mỗi mục chứa một liên kết `<a>` có `href` bằng `href` của dòng đó (ví dụ `#/chart/FPT`,
  `#/control?report=FPT.VN_2026-11-06_10-00-00.md`, `#/`). Số mục bằng `details.length`.
- **AC-10** Chữ của mỗi liên kết cho biết mục là gì, theo `kind`:
  - `index`: `code` (`VNINDEX`/`VN30`) và `last`/`change` (thiếu thì `—`);
  - `width`: số mã tăng/giảm (`up`/`down`; thiếu thì `—`);
  - `breadth`: các tỷ lệ `above_ma50`, `above_ma200`, `up_20d` (thiếu thì `—`);
  - `foreign`: `net` (thiếu thì `—`);
  - `stance`: `stance` (thiếu thì `—`);
  - `pick`, `position`, `holding`: `symbol`;
  - `rerank`: `text`;
  - `report`: `name` (hoặc `ticker` kèm `at` khi có);
  - `kill`: "Bật" khi `on == true`, "Tắt" khi `false`;
  - `alert`: `symbol` (nếu có) và `message` (thiếu thì `—`);
  - `totals`: `capital` (thiếu thì `—`);
  - `analysis`: `ticker`.

  Không mục nào hiện chuỗi `null`, `undefined` hay `NaN`. Hai mục khác mã/khác báo cáo có chữ khác nhau.
- **AC-11** Phòng có `details` rỗng (ví dụ `analysts`, `news`, `debate` khi không có báo cáo hôm nay): bảng vẫn mở,
  hiện các con số và một dòng chữ "Chưa có mục nào"; không có danh sách rỗng hiện trên màn, không lỗi.
- **AC-12** Một phòng có nhiều `details` (ví dụ 40 dòng) không đẩy tiêu đề và nút ✕ ra khỏi khung nhìn: phần danh
  sách cuộn được bên trong bảng (`styles.css` cho phần thân bảng `overflow-y: auto` hoặc tương đương). Chuỗi dài
  (tên báo cáo, `message`) xuống dòng (`overflow-wrap`/`word-break`), không tràn ngang.
- **AC-13** Bấm một liên kết mục trong bảng đi tới `href` của mục đó (ví dụ `#/chart/FPT` mở màn Chart); bảng không
  chặn điều hướng này.

### Nút "Mở <màn hình>"

- **AC-14** Bảng có đúng một liên kết "Mở <màn hình>" với `href` và chữ theo phòng như sau:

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

  Mọi `section`/`filter` dùng ở đây thuộc tập t39 đã hỗ trợ (`DASHBOARD_SECTIONS`, `CONTROL_SECTIONS`, bộ lọc của
  Điều khiển). Bấm nút đi tới màn đó (ví dụ phòng Rủi ro → Dashboard, khối Cảnh báo được làm nổi theo t39).

### Đồng bộ URL và đóng bảng

- **AC-15** Khi bảng đóng bằng Escape, nút ✕ hoặc bấm nền, hash trở thành `#/office` (không còn `room`), bảng biến
  mất, và màn vẫn là Văn phòng AI. Nếu bảng được mở bằng cách bấm thẻ trong phiên này (đã có một mục lịch sử
  `#/office` ngay trước), việc đóng dùng `history.back()` để không để lại mục lịch sử thừa; nếu bảng được mở thẳng từ
  URL (không có mục lịch sử đó), việc đóng thay hash bằng `#/office` (`history.replaceState` hoặc
  `location.replace`) — trong cả hai trường hợp không rời khỏi trang ứng dụng.
- **AC-16** Nút Back của trình duyệt khi đang ở `#/office?room=<id>` (mở bằng bấm thẻ từ `#/office`) quay về
  `#/office` và bảng đóng (do `hashchange`). Forward mở lại bảng của cùng phòng.
- **AC-17** Bảng có nút đóng với chữ hiển thị `✕` và tên truy cập "Đóng" (`aria-label`), kiểu `type="button"`.
- **AC-18** Bấm vào nền (lớp phủ phía sau bảng, ngoài khung bảng) đóng bảng như AC-15. Bấm vào bên trong khung bảng
  (tiêu đề, số, khoảng trống) không đóng bảng.
- **AC-19** Nhấn Escape khi focus ở bất kỳ đâu trong bảng đóng bảng như AC-15. Escape khi không có bảng thì không làm
  gì (không đổi hash).

### Focus và bàn phím

- **AC-20** Khi bảng mở (bằng bấm thẻ hoặc bằng URL), `document.activeElement` là bảng hoặc một phần tử bên trong bảng
  (ví dụ tiêu đề có `tabIndex={-1}` hoặc nút ✕).
- **AC-21** Khi bảng đóng (Escape, ✕, nền, hoặc Back), focus trở về thẻ phòng của chính phòng vừa mở
  (`.room[data-room="<id>"]`), kể cả khi bảng được mở thẳng từ URL.
- **AC-22** Tab từ phần tử focus được cuối cùng trong bảng chuyển focus về phần tử focus được đầu tiên trong bảng;
  Shift+Tab từ phần tử đầu tiên chuyển về phần tử cuối cùng. Không lần nhấn Tab/Shift+Tab nào đưa focus ra ngoài
  bảng (ra thẻ phòng, thanh bên, dải tin…). Bảng không có mục nào (AC-11) vẫn giữ Tab giữa nút ✕ và nút "Mở <màn
  hình>".
- **AC-23** Khi bảng mở, phần còn lại của màn (nội dung phía sau) không nhận focus bằng chuột/bàn phím và không được
  đọc như một phần của dialog (ví dụ dùng `inert` hoặc `aria-hidden` cho phần nền, hoặc lớp phủ che toàn màn); khi
  bảng đóng thì mọi thứ trở lại như trước.

### Làm mới dữ liệu

- **AC-24** Khi bảng đang mở và lần tải `/api/office` 10 giây sau trả dữ liệu mới: bảng vẫn mở, vẫn là cùng phòng,
  nội dung (số, mục) cập nhật theo dữ liệu mới, và focus không bị chuyển (phần tử đang có focus trong bảng vẫn giữ
  focus nếu nó còn tồn tại; không bị đưa về đầu bảng). Hash không đổi.
- **AC-25** Lần tải lại bị lỗi khi bảng đang mở: bảng vẫn mở với dữ liệu cũ (như phần còn lại của màn giữ số cũ).
- **AC-26** Lần tải mới không còn phòng đang mở trong `data.rooms`: bảng đóng, hash về `#/office`, không lỗi.

### Bố cục

- **AC-27** `ui/src/styles.css` đặt bảng thành ngăn kéo bám cạnh phải khung nhìn, cao hết khung nhìn, rộng có giới
  hạn (ví dụ `width: min(<n>px, 100%)`) khi khung nhìn từ 900px; và trong `@media (max-width: 899.98px)` (cùng ngưỡng
  `NARROW` của `App.tsx`) bảng phủ toàn màn hình (`inset: 0` hoặc rộng/cao 100%). Lớp nền phủ toàn khung nhìn phía
  sau bảng. Có test đọc `styles.css` (theo kiểu `ui/src/officeStyles.test.ts`) kiểm tra hai quy tắc này.
- **AC-28** Bảng và hành vi của nó giống nhau ở chế độ 3D và Phẳng (cùng DOM của bảng; chỉ thẻ phòng nằm ở chỗ khác).
  Đổi chế độ xem khi bảng đang mở không đóng bảng.
- **AC-29** Hiệu ứng mở/đóng bảng (nếu có) tắt khi `prefers-reduced-motion: reduce`.

### Kiểm thử và tài liệu

- **AC-30** Có test vitest (dùng `@testing-library/react` / `user-event` và dữ liệu mẫu) cho: AC-1, AC-2, AC-4, AC-5,
  AC-7, AC-9, AC-11, AC-14 (đủ 8 phòng), AC-15 (✕, Escape, nền), AC-16 (Back qua `hashchange`), AC-20, AC-21, AC-22,
  AC-24 (dùng fake timers hoặc gọi lại `OfficeView` với dữ liệu mới), AC-26, AC-27. `cd ui && npm run typecheck &&
  npx vitest run` qua toàn bộ.
- **AC-31** Test cũ `Office.tsx does not read room.details (UX-1)` trong `ui/src/officeDetails.test.ts` (chặn từ
  `details` trong `Office.tsx`) được bỏ hoặc đổi thành test khẳng định ngược lại, vì t40 chính là việc hiển thị
  `details`. Test cũ trong `ui/src/Office.test.tsx` kiểm `href` thẻ bằng `room.href` và `.arrow` có chữ `→` được sửa
  theo AC-1/AC-2; các test khác của Office, Shell, App, PriceBoard, Dashboard, Control không đổi kết quả.
- **AC-32** `HUONG_DAN.md` mục "3m. Giao diện web", phần "Văn phòng AI (`#/office`)": câu "Bấm vào một phòng để sang
  màn liên quan" được thay bằng mô tả bảng chi tiết, và tài liệu chứa: chuỗi `#/office?room=<id>` cùng 8 id phòng;
  rằng Back, Escape, nút ✕ hoặc bấm nền đóng bảng; rằng mỗi mục là liên kết (chart của mã hoặc báo cáo); và bảng nút
  "Mở <màn hình>" của AC-14 (đủ 8 phòng với `href`). Có test vitest đọc `../HUONG_DAN.md` (theo kiểu
  `ui/src/deepLinkDocs.test.ts`) kiểm tra chuỗi `#/office?room=` và 8 id có mặt trong mục 3m.

## 4. Notes for the team

- Frontend: React 19 + TypeScript + Vite trong `ui/`. Kiểm: `cd ui && npm run typecheck && npx vitest run`
  (vitest chạy từ `ui/`; file đọc bằng `readFileSync("src/…")`, `readFileSync("../HUONG_DAN.md")`). Không có thư viện
  dialog/focus-trap nào trong `package.json`: tự làm, không thêm phụ thuộc.
- Route: `App.tsx` chọn màn theo `raw.split("?")[0]`, nên `#/office?room=…` vẫn là `<Office />`; `ErrorBoundary` có
  `key` là route đã bỏ `?…`, nên đổi `room` không remount `Office` (không tải lại dữ liệu). Giữ được điều này.
- Đọc tham số bằng `useHashParams()` / `hashParams()` của `ui/src/hashParams.ts` (t39); đừng tự parse hash. Danh sách
  `section` hợp lệ: `DASHBOARD_SECTIONS` (`holdings`, `alerts`, `market`), `CONTROL_SECTIONS` (`run`, `login`,
  `reports`); bộ lọc Điều khiển `all|morning|evening|ranking|research`.
- `OfficeView` (export, dùng trong test với `data` truyền vào) và `Office` (tải mỗi `REFRESH_MS = 10_000`) đều ở
  `ui/src/Office.tsx`. Bảng phải vẽ được trong `OfficeView` để test không cần fetch. Mỗi lần tải mới tạo object `data`
  mới: chọn phòng theo `id`, không theo tham chiếu object, để AC-24 giữ được bảng và focus.
- Định dạng số: tái dùng `figure()` trong `Office.tsx` và các hàm `pct`, `signed`, `vnd`, `stamp`, `tone` trong
  `ui/src/format.ts`. Kiểu dòng chi tiết là union `RoomDetail` (phân biệt theo `kind`) trong `ui/src/api.ts`; dùng
  `switch (d.kind)` để TypeScript kiểm đủ 14 kind.
- `fixtures.ts` đã có `details` cho cả 8 phòng (t38 AC-21) — dùng làm dữ liệu test, thêm biến thể (rỗng, dài) bằng
  `structuredClone(office)` như các test Office hiện có.
- CSS: `ui/src/styles.css`; ngưỡng màn hẹp là `max-width: 899.98px` (hằng `NARROW` trong `App.tsx`). Quy tắc
  `.room:hover, .room:focus-visible` đã có (đổi viền/nền) — bổ sung `outline` cho focus. `officeStyles.test.ts` cấm
  xoay/nghiêng và chiều cao cố định cho `.room`.
- Chữ hiển thị tiếng Việt, như phần còn lại của màn (ví dụ "Xem chi tiết", "Đóng", "Chưa có mục nào",
  "Mở Dashboard"). Tên màn trong nút lấy theo nhãn thanh bên trong `ui/src/nav.ts` ("Dashboard", "Điều khiển",
  "Tài khoản").
- `CLAUDE.md` yêu cầu cập nhật `HUONG_DAN.md` khi đổi hành vi người dùng thấy; `deepLinkDocs.test.ts` đã đọc mục 3m —
  đừng làm vỡ các chuỗi nó tìm.
