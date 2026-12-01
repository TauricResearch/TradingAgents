# t38: Chi tiết từng phòng trong `GET /api/office`

## 1. Goal

Hiện mỗi phòng trong `GET /api/office` (`tradingagents/ui/views.py`: `_rooms`, `_debate_rooms`) chỉ có vài con số
(`metrics`) và một `href` cố định (`#/`, `#/control`, `#/account`). Thêm vào mỗi phòng một danh sách **chi tiết**
(`details`): từng dòng là một mục cụ thể (một chỉ số, một mã, một báo cáo, một cảnh báo…) với `href` riêng trỏ đúng
đích, để màn "Văn phòng AI" có thể cho người dùng đi thẳng từ phòng tới chart của mã hoặc tới báo cáo. Chi tiết chỉ
dựng lại từ dữ liệu `views.office` đã đọc (`views.overview`, `reports.list_reports`, các báo cáo phân tích đã lưu):
không gọi mạng, không ghi file.

## 2. Scope

### Có trong phạm vi

- Khóa mới `details` (danh sách) trong **mỗi** phần tử của `rooms` của `views.office(...)` và `GET /api/office`.
  Không thêm route mới (`GET /api/office/rooms/{id}` **không** làm: một lần gọi `/api/office` đã có đủ).
- Cấu trúc dòng chi tiết cho 8 phòng `market`, `strategy`, `analysts`, `trading`, `risk`, `account`, `news`, `debate`
  (AC-3…AC-12).
- `href` riêng cho mỗi dòng: `#/chart/<SYM>` cho một mã, `#/control?report=<tên>` cho một báo cáo (AC-13…AC-15).
- Màn Điều khiển (`ui/src/Control.tsx`) mở sẵn báo cáo khi hash là `#/control?report=<tên>` (AC-22), để href báo cáo
  không phải là link chết.
- Kiểu TypeScript trong `ui/src/api.ts` và dữ liệu mẫu `office` trong `ui/src/fixtures.ts` (AC-20, AC-21).
- Kiểm thử backend trong `tests/test_ui_office.py`: dữ liệu đầy đủ, dữ liệu thiếu, danh sách rỗng, Host lạ.

### Ngoài phạm vi

- Không đổi, không xóa, không đổi thứ tự khóa hiện có của `/api/office` hay của phòng (`id`, `name`, `href`,
  `metrics`, `note`); `metrics` giữ nguyên nhãn, giá trị và thứ tự.
- Không vẽ `details` trên màn Văn phòng AI (`Office.tsx`) — việc hiển thị là việc sau. Màn hiện tại phải chạy như cũ.
- Không đọc thêm nguồn mới: không gọi TCBS/vnstock/tin tức/DocGraph, không mở `market.db` lần nữa ngoài những gì
  `overview` đã làm, không ghi record, không tạo thư mục.
- Không thêm phòng mới, không đổi `agents`, `attention`, `activity`, `board`, `tower`.

## 3. Acceptance criteria

Quy ước chung: "mã" (symbol) là mã niêm yết không có hậu tố sàn (ví dụ `FPT`, không phải `FPT.VN`). Tên khóa trong
dòng chi tiết là tiếng Anh, `snake_case`. Giá trị không biết là `null`; danh sách không có gì là `[]` (không bao giờ
`null`, không bao giờ thiếu khóa). Các con số giữ đúng đơn vị như trong `overview` (giá VND, tỷ lệ là phân số như
`0.0027`, `exposure_pct`/`target_pct` là phần trăm như `30.0`).

### Khung chung

- **AC-1** Mỗi phần tử của `rooms` có đủ các khóa theo đúng thứ tự `id`, `name`, `href`, `metrics`, `note`, `details`.
  `id`, `name`, `href`, `metrics`, `note` giống hệt như trước t38 với cùng dữ liệu (các test cũ trong
  `tests/test_ui_office.py` vẫn qua không sửa đổi, trừ test so sánh danh sách khóa phòng nếu có).
- **AC-2** `details` luôn là một danh sách; mỗi dòng là một object có ít nhất hai khóa `kind` (chuỗi, xem từng phòng)
  và `href` (chuỗi, không bao giờ `null` hay rỗng). Khóa `href` là khóa cuối cùng của mỗi dòng.

### Phòng Thị trường (`market`)

- **AC-3** `details` của `market` có đúng 5 dòng theo thứ tự, kể cả khi không có dữ liệu nào:
  1. `{"kind": "index", "code": "VNINDEX", "last", "change", "as_of", "href": "#/"}`
  2. `{"kind": "index", "code": "VN30", "last", "change", "as_of", "href": "#/"}` — `last`, `change`, `as_of` lấy từ
     `overview["indices"][code]`; mã không có trong `indices` thì cả ba là `null`.
  3. `{"kind": "width", "up", "down", "listings", "href": "#/"}` — từ `overview["width"]`: `up`/`down` là **số mã**
     (làm tròn `width.up * listings`, `width.down * listings` như metric "Tăng/giảm"), `listings` là số mã của rổ;
     thiếu `width` hoặc thiếu `listings`/`up`/`down` thì giá trị tương ứng là `null`.
  4. `{"kind": "breadth", "above_ma50", "above_ma200", "up_20d", "href": "#/"}` — từ `overview["breadth"]`; không có
     thì cả ba là `null`.
  5. `{"kind": "foreign", "net", "source", "href": "#/"}` — `net` là `width.foreign_net` nếu có (`source` = `"live"`),
     không có thì `breadth.foreign_net` (`source` = `"close"`), không có cả hai thì `net` và `source` là `null`.

### Phòng Chiến lược (`strategy`)

- **AC-4** Dòng đầu tiên luôn là `{"kind": "stance", "stance", "exposure_pct", "target_pct", "ranked_on",
  "href": "#/control"}` với giá trị giống metrics của phòng (từ `overview["plan"]`); không có kế hoạch thì bốn giá trị
  là `null` (dòng vẫn có).
- **AC-5** Sau đó, mỗi mã trong kế hoạch (mỗi `pick` của bảng xếp hạng mới nhất mà overview dùng, theo thứ tự trong
  bảng xếp hạng) là một dòng `{"kind": "pick", "symbol", "held", "action", "buy_on", "entry_zone", "stop", "href"}`:
  `held`, `action`, `buy_on`, `entry_zone` giống tile cùng mã trong `overview["tiles"]` (`entry_zone` là `[thấp, cao]`
  hoặc `null`); `stop` là giá cắt lỗ VND: `stop` của tile nếu khác `null`, nếu không thì mức VND đầu tiên trong chuỗi
  `stop` của pick (`rank.vnd_levels`), không có thì `null`. `href` = `#/chart/<symbol>`. Không có bảng xếp hạng thì
  không có dòng `pick` nào.
- **AC-6** Sau các dòng `pick`, mỗi tín hiệu xếp lại trong `overview["rerank"]` (giữ thứ tự) là một dòng
  `{"kind": "rerank", "text": <chuỗi tín hiệu>, "href": "#/control"}`. Số dòng `rerank` bằng metric "Tín hiệu xếp lại".

### Phòng Phân tích (`analysts`)

- **AC-7** Mỗi báo cáo của hôm nay (`date == day`, mọi loại kể cả thư mục, đúng tập mà metric "Báo cáo hôm nay" đếm)
  là một dòng `{"kind": "report", "name", "type", "ticker", "basket", "at", "href"}`, theo thứ tự `list_reports`
  (mới nhất trước). `ticker`/`basket` như `list_reports` trả (`null` khi không có); `at` là `"HH:MM"` lấy từ giờ trong
  tên (như `_report_activity`), tên không có giờ thì `null`. `href` là href báo cáo (AC-14). Số dòng bằng metric
  "Báo cáo hôm nay"; báo cáo của ngày khác không có mặt. Không có báo cáo hôm nay thì `details` là `[]`.

### Phòng Giao dịch (`trading`)

- **AC-8** Mỗi tile của `overview["tiles"]` (giữ thứ tự tile: mã đang giữ rồi mã kế hoạch) là một dòng
  `{"kind": "position", "symbol", "held", "shares", "price", "action", "buy_on", "entry_zone", "buy_today", "href"}`:
  `shares` là số cổ phiếu đang giữ theo dòng tài khoản cùng mã (`null` khi không giữ hoặc không biết), `price`,
  `action`, `buy_on`, `entry_zone`, `held` lấy từ tile, `buy_today` là `true` khi và chỉ khi `action` là `"buy"` hoặc
  `"add"`. `href` = `#/chart/<symbol>`. Số dòng `held == true` bằng metric "Mã đang giữ", số dòng `held == false` bằng
  "Mã trong kế hoạch", số dòng `buy_today == true` bằng "Lệnh mua hôm nay". Không có tile thì `[]`.

### Phòng Rủi ro (`risk`)

- **AC-9** Dòng đầu tiên luôn là `{"kind": "kill", "on": <bool>, "href": "#/"}`, `on` bằng metric "Khóa lệnh (KILL)"
  (`guard.killed(config)`).
- **AC-10** Sau đó, mỗi cảnh báo của `overview["alerts"]` có `level` là `"action"` hoặc `"watch"` (giữ thứ tự của
  overview: mới nhất trước) là một dòng `{"kind": "alert", "level", "symbol", "alert_kind", "message", "at", "href"}`
  (`alert_kind` là `kind` của cảnh báo; khóa thiếu trong cảnh báo thì `null`). `href` = `_href(symbol, indices)`:
  `#/chart/<symbol>` cho một mã, `#/` cho chỉ số hoặc khi không có mã. Cảnh báo mức khác (`info`…) không có mặt.
  Số dòng `alert` mức `action`/`watch` bằng hai metric cảnh báo tương ứng.

### Phòng Tài khoản (`account`)

- **AC-11** Dòng đầu tiên luôn là `{"kind": "totals", "capital", "cash", "stocks", "unrealized", "day", "source",
  "as_of", "href": "#/account"}` lấy từ `overview["account"]` (không có tài khoản thì các giá trị là `null`). Sau đó
  mỗi dòng nắm giữ của tài khoản (dòng của `pnl.table`, xếp theo mã A→Z) là một dòng `{"kind": "holding", "symbol",
  "shares", "cost", "price", "value", "weight", "unrealized_pct", "href"}` với `href` = `#/chart/<symbol>`. Không nắm
  giữ gì thì chỉ có dòng `totals`.

### Phòng Tin tức (`news`) và Phòng Bull & Bear (`debate`)

- **AC-12** Với mỗi mã có phân tích (`type == "research"`, không phải thư mục) hôm nay, chỉ lấy phân tích **mới nhất**
  của mã đó (cùng tập mà `_debate_rooms` dùng), xếp theo `ticker` A→Z:
  - `news` có dòng `{"kind": "analysis", "ticker", "symbol", "at", "report", "news", "sentiment", "rating", "href"}`;
  - `debate` có dòng `{"kind": "analysis", "ticker", "symbol", "at", "report", "bull", "bear", "rating", "href"}`.

  `ticker` như trong tên (`FPT.VN`), `symbol` là phần trước dấu chấm (`FPT`), `report` là tên file, `at` như AC-7.
  `news`/`sentiment`/`bull`/`bear` là `true` khi báo cáo có một dòng đúng bằng `### News Analyst` /
  `### Sentiment Analyst` / `### Bull Researcher` / `### Bear Researcher` (cùng quy tắc metric hiện có), ngược lại
  `false`. `rating` là Rating trong phần đầu báo cáo, chữ thường (`"buy"`, `"overweight"`…), không có thì `null`.
  Báo cáo không đọc được: bốn cờ là `false`, `rating` là `null`, dòng vẫn có. `href` là href báo cáo (AC-14).
  Không có phân tích hôm nay thì `details` của cả hai phòng là `[]`. Số dòng có `news == true` bằng metric
  "Mã có tin hôm nay", số dòng có `bull` hoặc `bear` bằng "Phiên tranh luận".

### href

- **AC-13** href của một mã là `#/chart/<SYM>` với `<SYM>` là mã viết hoa không hậu tố, khớp `^#/chart/[A-Z0-9]+$`
  (route chart hiện có trong `App.tsx`). Mã là `VNINDEX`, `VN30` hoặc một chỉ số trong `indices` thì href là `#/`.
- **AC-14** href của một báo cáo là `#/control?report=` nối với tên báo cáo đã mã hóa URL
  (`urllib.parse.quote(name, safe="")`), ví dụ `FPT.VN_2026-11-06_10-00-00.md` →
  `#/control?report=FPT.VN_2026-11-06_10-00-00.md`; tên có dấu cách hay `/` thì các ký tự đó bị mã hóa (`%20`, `%2F`).
- **AC-15** Hai dòng khác mã trong cùng một phòng có `href` khác nhau; hai dòng báo cáo khác tên có `href` khác nhau.

### Dữ liệu thiếu, chỉ đọc, Host lạ

- **AC-16** Hệ thống rỗng (không record, không báo cáo, không loop, `AFTER`): `views.office` không lỗi; `details` là
  `market` 5 dòng với mọi giá trị số `null`, `strategy` chỉ dòng `stance` toàn `null`, `analysts` `[]`, `trading`
  `[]`, `risk` chỉ dòng `kill` với `on == false`, `account` chỉ dòng `totals` toàn `null`, `news` `[]`, `debate` `[]`.
- **AC-17** Dữ liệu thiếu một phần không làm lỗi: `width` có nhưng thiếu `listings`; `breadth` thiếu một khóa; cảnh báo
  thiếu `symbol`/`at`/`message`; pick không có `stop`/`entry_zone`; `final_reports_dir` không có trong config hoặc
  không tồn tại — mỗi trường hợp trả 200 với giá trị liên quan là `null` (hoặc dòng không có, theo AC tương ứng).
- **AC-18** `GET /api/office` trả đúng bằng `json.loads(json.dumps(views.office(...)))` với cùng dữ liệu (có
  `details`), không tạo, không sửa file nào dưới thư mục tạm (so mtime/size trước và sau), không tạo `results_dir`
  khi chưa có, và không mở kết nối mạng (socket bị chặn bởi `tests/conftest.py`, test vẫn qua).
- **AC-19** `GET /api/office` với header `Host: evil.example` vẫn trả 400 (TrustedHostMiddleware) và không có
  `details` nào trong thân trả về.

### Frontend

- **AC-20** `ui/src/api.ts` có kiểu cho dòng chi tiết (một union phân biệt theo `kind`: `index`, `width`, `breadth`,
  `foreign`, `stance`, `pick`, `rerank`, `report`, `position`, `kill`, `alert`, `totals`, `holding`, `analysis`) với
  đúng các khóa ở AC-3…AC-12, giá trị không biết khai báo `| null`; `Room` có thêm `details: RoomDetail[]`.
  `npm run typecheck` (trong `ui/`) qua.
- **AC-21** `office` trong `ui/src/fixtures.ts` có `details` cho cả 8 phòng, mỗi phòng có ít nhất một dòng của mỗi
  `kind` mà phòng đó có thể có (ví dụ `risk` có `kill` và `alert`), href theo AC-13/AC-14. `npx vitest run` qua
  (các test hiện có của Office, Shell, App, PriceBoard không đổi kết quả).
- **AC-22** Mở `#/control?report=<tên đã mã hóa>` hiện màn Điều khiển và chọn sẵn báo cáo có `name` bằng tên đã giải
  mã (nội dung báo cáo được tải như khi bấm vào nó trong danh sách). Tên không có trong danh sách báo cáo thì màn
  Điều khiển hiện như bình thường, không lỗi. Có test vitest cho cả hai trường hợp.

## 4. Notes for the team

- Backend: Python, FastAPI; code ở `tradingagents/ui/views.py` (phần "the office screen": `_room`, `_href`,
  `_analysis`, `_debate_rooms`, `_rooms`, `office`). Tái dùng `_href` cho href mã, `_REPORT_TIME` cho giờ báo cáo,
  `_analysis` cho cờ và rating (đừng đọc lại file hai lần cho `news` và `debate`). `_room` cần thêm tham số `details`
  (mặc định `[]`) và đặt khóa `details` sau `note`.
- `overview` không trả `stop` của pick và không trả các dòng tài khoản; `office` đã có `rows` (dòng tài khoản theo mã)
  qua `account_rows=`. Pick `stop` cần bảng xếp hạng mà overview dùng (`_ranking(config, basket)`, đọc file cục bộ,
  được phép) — không gọi `rank.last_price` hay bất kỳ hàm nào chạm mạng. Test hiện có
  `test_the_overview_is_built_once_and_the_account_and_quotes_are_not_asked_for` phải vẫn qua: overview chỉ dựng một
  lần.
- Test: `tests/test_ui_office.py`, đánh dấu `@pytest.mark.unit`, dùng các helper sẵn có (`_records`, `_live` từ
  `tests/test_ui_views.py`, `_report`, `_scans`, `_client`, `AFTER`, `DAY`, `IN_SESSION`). Chạy:
  `.venv/bin/python -m pytest -q tests/test_ui_office.py` và cả bộ `.venv/bin/python -m pytest -q`; lint
  `uvx ruff check tradingagents cli tests`.
- Frontend: React + TypeScript + Vite trong `ui/`; `cd ui && npm run typecheck && npx vitest run`. Route hash xử lý
  trong `ui/src/App.tsx` (đã bỏ phần `?…` khi chọn route, nên `#/control?report=…` đã tới màn Điều khiển); việc chọn
  sẵn báo cáo nằm trong `ui/src/Control.tsx` (state `selected`).
- Nhãn hiển thị tiếng Việt, khóa JSON tiếng Anh `snake_case`, như phần còn lại của `/api/office`.
- Không sửa `HUONG_DAN.md` trừ khi muốn ghi một dòng về `details`; không bắt buộc.
