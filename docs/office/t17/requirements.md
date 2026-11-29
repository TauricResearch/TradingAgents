# t17: "Văn phòng AI" — giao diện mới theo ảnh tham khảo

## 1. Goal

Đổi giao diện web (`ui/` + `tradingagents/ui/`) sang kiểu "văn phòng AI" như ảnh `docs/office/t17/design/input/01.jpg`:
một sidebar điều hướng theo nhóm, một thanh trên cùng (tìm trang, trạng thái LLM, đổi giao diện sáng/tối), và một màn
chính hiển thị hệ thống TradingAgents như một văn phòng gồm các "phòng" (đội agent), một "Trung tâm điều hành" ở giữa,
danh sách agent kèm trạng thái, ô "Cần chú ý" và dải tin "Đang diễn ra" ở cuối. Backend phải cung cấp đủ số liệu thật
cho màn này từ các record và trạng thái đã có, để người dùng nhìn một màn là biết hệ thống đang làm gì và có gì cần xử lý.

## 2. Scope

### Có trong phạm vi

- Endpoint mới `GET /api/office` (FastAPI, `tradingagents/ui/app.py`) và hàm dựng dữ liệu `views.office(...)` trong
  `tradingagents/ui/views.py`.
- Màn mới "Văn phòng AI" tại `#/office` (component mới, ví dụ `ui/src/Office.tsx`) gồm: Trung tâm điều hành, 6 phòng,
  danh sách agent, ô "Cần chú ý", dải "Đang diễn ra".
- Khung ứng dụng mới trong `App.tsx`: sidebar có nhóm, thanh trên cùng (ô tìm trang Ctrl+K / ⌘K, nhãn LLM, nút đổi
  giao diện, nhãn máy chủ), thay cho thanh `nav` ngang hiện tại. Các màn có sẵn (Dashboard, Điều khiển, Backtest,
  Tài khoản, Chart) vẫn hoạt động bên trong khung mới.
- Giao diện tối mặc định theo tông ảnh (nền tối, thẻ phòng có viền/nhãn màu cam-vàng, nhãn trạng thái màu), vẫn hỗ trợ
  giao diện sáng.
- Cập nhật mục 3m của `HUONG_DAN.md` và code graph.
- (Bổ sung theo góp ý người phụ trách) Hai phòng mới trong `rooms`: **Phòng Tin tức** (`news`) và **Phòng Bull & Bear**
  (`debate`), lấy số liệu từ các báo cáo phân tích mã (loại `research`) đã lưu trong `final_reports_dir`
  (AC-29…AC-31).
- (Bổ sung) Chế độ xem **3D** cho màn Văn phòng AI: một "mặt sàn" phối cảnh/isometric vẽ bằng CSS 3D transform
  (`perspective`, `rotateX`/`rotateZ`), Trung tâm điều hành ở ô giữa và 8 phòng xếp quanh, kèm nút chuyển "3D" / "Phẳng"
  (AC-32…AC-35). Chế độ phẳng là lưới thẻ như AC-25.
- (Sửa theo góp ý lần 2 của người phụ trách: "3D như này không đúng… góc nhìn từ trên xuống, có một bảng giá những mã
  đang cầm như bảng điện ở giữa văn phòng") Chế độ "3D" đổi thành **mặt bằng văn phòng nhìn từ trên xuống** (không
  nghiêng phối cảnh): các phòng là phòng có tường, cửa, bàn làm việc vẽ bằng CSS, xếp quanh một **bảng điện** ở chính
  giữa hiện các mã đang nắm giữ (AC-37…AC-44). AC-33 (mặt sàn nghiêng `rotateX`) không còn áp dụng; AC-32, AC-34,
  AC-35 vẫn áp dụng cho chế độ mới. Backend thêm khóa `board` vào `/api/office`.

### Ngoài phạm vi

- Ảnh văn phòng 3D/isometric dựng sẵn, nhân vật, logo, tên thương hiệu trong ảnh ("LN Marketing OS", "Luân Nguyễn
  Mobile"…): không sao chép. Phòng được vẽ bằng HTML/CSS (lưới thẻ có bố cục như mặt bằng), không cần tài nguyên ảnh.
  Chế độ 3D (AC-32) cũng chỉ dùng CSS: không thêm thư viện 3D/WebGL (three.js, canvas…), không ảnh render, không nhân
  vật, không đồ nội thất vẽ chi tiết.
- Các phòng khác ngoài 8 phòng ở AC-2/AC-29 (ví dụ "phòng Quản trị danh mục", phòng tranh luận rủi ro
  aggressive/conservative/neutral): chưa làm trong t17.
- Phòng Tin tức không tải tin mới (không gọi `vnnews`, CafeF, RSS…); nó chỉ đếm từ báo cáo đã lưu.
- Các mục trong sidebar của ảnh không có trong hệ thống (CRM, Marketing, Kịch bản, Video, Fanpage, Leads…): không làm.
- Nút "Duyệt" (hàng đợi phê duyệt) của ảnh: không làm — hệ thống không có hàng đợi duyệt (LLM không đặt lệnh).
- Không thêm lệnh chạy mới, không đổi `CommandRunner`, `scanloop`, `replay` ngoài việc đọc trạng thái của chúng.
- Không đặt lệnh, không ghi record nào; `/api/office` chỉ đọc.
- Không đổi nội dung các màn Dashboard/Điều khiển/Backtest/Tài khoản/Chart (chỉ đổi khung bao quanh và CSS chung).

## 3. Acceptance criteria

### Backend: `GET /api/office`

- **AC-1** `GET /api/office` trả 200 và JSON có đủ các khóa cấp cao nhất: `now`, `day`, `tower`, `rooms`, `agents`,
  `attention`, `activity`, `llm`, `host`.
- **AC-2** `rooms` là danh sách bắt đầu bằng đúng 6 phòng sau theo thứ tự cố định (theo sau là các phòng của AC-29),
  mỗi phòng có `id`, `name` (tiếng Việt), `href`,
  `metrics` (danh sách `{label, value}`) và `note` (chuỗi hoặc `null`):

  | id | name | href | metrics (label → value) |
  |---|---|---|---|
  | `market` | Phòng Thị trường | `#/` | `VNINDEX` → % thay đổi chỉ số (số, `null` nếu không có); `VN30` → như trên; `Tăng/giảm` → `"up/down"` từ `width` của overview (`null` nếu không có) |
  | `strategy` | Phòng Chiến lược | `#/control` | `Quan điểm` → `plan.stance`; `Tỷ trọng CP` → `plan.exposure_pct`; `Mục tiêu` → `plan.target_pct`; `Xếp hạng ngày` → `plan.ranked_on`; `Tín hiệu xếp lại` → số phần tử `rerank` |
  | `analysts` | Phòng Phân tích | `#/control` | `Báo cáo hôm nay` → số báo cáo của `reports.list_reports` có `date == day`; `Phân tích mã hôm nay` → số báo cáo loại `research` có `date == day` |
  | `trading` | Phòng Giao dịch | `#/` | `Mã trong kế hoạch` → số tile có `held == false`; `Mã đang giữ` → số tile có `held == true`; `Lệnh mua hôm nay` → số tile có `action` là `buy` hoặc `add` |
  | `risk` | Phòng Rủi ro | `#/` | `Cảnh báo hành động` → số alert `level == "action"`; `Cảnh báo theo dõi` → số alert `level == "watch"`; `Khóa lệnh (KILL)` → `true/false` theo `guard.killed(config)` |
  | `account` | Phòng Tài khoản | `#/account` | `Tổng tài sản` → `account.capital`; `Lãi/lỗ chưa chốt` → `account.unrealized`; `Hôm nay` → `account.day` |

  Các số liệu lấy từ đúng nguồn mà `views.overview` và `reports.list_reports` dùng, nên với cùng record và cùng `now`
  thì trùng với `/api/overview`.
- **AC-3** Khi thiếu record (không có ranking, journal, market.db, báo cáo, tài khoản TCBS), `/api/office` vẫn trả 200;
  số liệu không biết được trả `null` (không phải `0`), và các bộ đếm có nguồn rỗng trả `0`. Phòng `strategy` khi không
  có ranking có `note == "Chưa có kế hoạch"`.
- **AC-4** `agents` là danh sách đúng 7 agent theo thứ tự cố định, mỗi agent có `id`, `name`, `state` thuộc
  `{"ready","running","blocked","off"}` và `detail` (chuỗi hoặc `null`). Quy tắc `state`:
  - `scan` (Quét giá): `running` nếu loop đang chạy và trong phiên; `blocked` nếu `scan.red`; `off` nếu không có loop
    hoặc loop không chạy; còn lại `ready`.
  - `morning`, `evening`, `collect`, `research`: `off` nếu không có runner; `running` nếu `runner.status()` có
    `status == "running"` và `command` trùng id; `blocked` nếu `status == "error"` và `command` trùng id (`detail` là
    thông báo lỗi); còn lại `ready`.
  - `tcbs` (Đăng nhập TCBS): `ready` nếu đã đăng nhập và chưa hết hạn; `blocked` nếu đã hết hạn; `off` nếu chưa đăng
    nhập.
  - `docgraph`: `ready` nếu `docgraph_url` được cấu hình, ngược lại `off`.
  - Riêng khi `guard.killed(config)` đúng, không agent nào đổi trạng thái vì KILL (KILL hiện trong `risk` và `attention`).
- **AC-5** `tower` có `agents_running` (số agent `state == "running"`), `agents_total` (7), `attention` (số phần tử
  `attention`), `alerts` (tổng số alert hôm nay), `reports_today` (bằng `Báo cáo hôm nay` của phòng `analysts`),
  `run` (bản sao `runner.status()` hoặc `null` khi không có runner).
- **AC-6** `attention` là danh sách `{level, text, href}` với `level` thuộc `{"bad","warn"}`, gồm một mục cho mỗi điều
  kiện đúng, theo thứ tự sau: TCBS hết hạn (`bad`, `#/control`); quét lỗi `scan.red` (`bad`, `#/control`);
  KILL đang bật (`bad`, `#/`); lệnh chạy gần nhất lỗi (`bad`, `#/control`); không đọc được tài khoản `scan.book_error`
  (`warn`, `#/control`); số liệu cũ `scan.stale` (`warn`, `#/`); mỗi alert `level == "action"` (`warn`,
  `#/chart/<symbol>` nếu symbol là mã cổ phiếu, `#/` nếu là chỉ số như VNINDEX/VN30). Khi không có điều kiện nào,
  `attention == []`.
- **AC-7** `activity` là danh sách tối đa 20 mục `{at, text, href}`, mới nhất trước, gộp từ: alert hôm nay (`at` là
  giờ alert), lần chạy lệnh của runner (bắt đầu/xong/lỗi, `at` là `started_at`/`finished_at`), báo cáo có
  `date == day` (`href` là `#/control`). Có hơn 20 nguồn thì chỉ giữ 20 mục mới nhất; không có gì thì `[]`.
- **AC-8** `llm` có `provider`, `deep`, `quick` lấy từ `config["llm_provider"]`, `config["deep_think_llm"]`,
  `config["quick_think_llm"]` (giá trị thiếu là `null`). `host` là chuỗi cố định `"127.0.0.1 · trên máy này"`.
- **AC-9** `/api/office` không gọi mạng (test chạy với `tests/conftest.py` chặn socket vẫn qua), không ghi file nào
  dưới `results_dir`, và không làm hỏng các route cũ (toàn bộ `test_ui_app.py`, `test_ui_views.py` hiện có vẫn qua).
- **AC-10** Request tới `/api/office` với `Host` lạ bị chặn 400 như các route khác (`TrustedHostMiddleware`).

### Frontend: khung ứng dụng

- **AC-11** Sidebar hiển thị trên mọi màn, có tiêu đề "TradingAgents" và các nhóm/mục theo thứ tự:
  nhóm `TỔNG QUAN`: "Văn phòng AI" (`#/office`), "Dashboard" (`#/`); nhóm `GIAO DỊCH`: "Điều khiển" (`#/control`),
  "Backtest" (`#/replay`), "Tài khoản" (`#/account`). Mục ứng với màn hiện tại có class `on` và `aria-current="page"`.
  Mở `#/chart/<SYM>` thì không mục nào `on`.
- **AC-12** Không có hash (`""`) thì mở màn Văn phòng AI. `#/` vẫn mở Dashboard. Hash không nhận ra (ví dụ `#/xyz`)
  mở Văn phòng AI. Các chuyển hướng cũ giữ nguyên: `#/status`→`#/control`, `#/alerts`→`#/`, `#/reports`→`#/control`.
  `#/chart/TCB` vẫn mở Chart của TCB.
- **AC-13** Thanh trên cùng có ô tìm trang với placeholder chứa "Tìm trang" và "Ctrl+K". Nhấn Ctrl+K (hoặc ⌘K) ở bất kỳ
  đâu thì ô tìm nhận focus. Gõ chữ thì hiện danh sách gợi ý gồm các mục sidebar có nhãn chứa chuỗi đó (không phân biệt
  hoa thường, không phân biệt dấu: "dieu" khớp "Điều khiển") và, nếu chuỗi là 2–5 ký tự chữ/số, một gợi ý
  "Chart <CHUỖI IN HOA>" tới `#/chart/<CHUỖI IN HOA>`. Enter chọn gợi ý đầu, Escape xóa ô và đóng gợi ý. Chuỗi rỗng
  hoặc chỉ khoảng trắng thì không hiện gợi ý; không khớp gì thì hiện "Không tìm thấy".
- **AC-14** Thanh trên cùng hiện nhãn `LLM: <provider>` từ `/api/office` (`title` chứa model deep và quick); khi không
  tải được hoặc provider `null` thì hiện `LLM: —`. Thanh cũng hiện `host`.
- **AC-15** Nút đổi giao diện xoay vòng `Tối` → `Sáng` → `Theo hệ thống` → `Tối`; lựa chọn đặt `data-theme` trên
  `<html>` (`dark`, `light`, hoặc bỏ thuộc tính) và lưu ở `localStorage["theme"]`; tải lại trang giữ lựa chọn. Lần đầu
  (chưa lưu) là `Tối`. Giá trị lạ trong `localStorage` được coi như chưa lưu.
- **AC-16** `StatusBar` hiện có vẫn được hiển thị trên mọi màn.
- **AC-17** Màn rộng dưới 900px: sidebar ẩn, có nút mở sidebar (nhãn truy cập "Mở menu"); bấm mở, bấm một mục thì
  chuyển màn và sidebar đóng lại.

### Frontend: màn Văn phòng AI (`#/office`)

- **AC-18** Màn tải `/api/office` khi mở và tải lại mỗi 10 giây khi tab đang hiển thị (`document.visibilityState ===
  "visible"`); ngừng khi rời màn (không còn interval sau unmount).
- **AC-19** Trong lúc chưa có dữ liệu, hiện "Đang tải…". Tải lần đầu lỗi thì hiện banner `role="alert"` chứa "Không tải
  được văn phòng". Lần tải sau lỗi thì giữ dữ liệu cũ và hiện banner `role="status"` chứa "Số liệu có thể đã cũ".
- **AC-20** Trung tâm điều hành ("Trung tâm điều hành AI") nằm giữa, hiện: `Agent đang chạy x/7`, số mục cần chú ý,
  số cảnh báo hôm nay, số báo cáo hôm nay, và nếu `tower.run` đang `running` thì "Đang chạy: <command> từ <started_at>".
- **AC-21** Mỗi phòng trong `rooms` là một thẻ có tiêu đề `name`, các dòng `label` / `value`, và `note` nếu có. Bấm
  thẻ (hoặc Enter khi focus) chuyển tới `href`. Giá trị `null` hiện `—`; số phần trăm hiện theo định dạng `pct` của
  `format.ts`, tiền theo `vnd`/`signed`; `true/false` của KILL hiện "Bật"/"Tắt" (Bật có màu cảnh báo).
- **AC-22** Danh sách agent hiện mỗi agent một dòng: chấm màu + `name` + nhãn trạng thái tiếng Việt:
  `ready`→"Sẵn sàng", `running`→"Đang chạy", `blocked`→"Bị chặn", `off`→"Tắt"; `detail` hiện trong `title` của dòng.
  Mỗi trạng thái có class riêng (`state-ready`, `state-running`, `state-blocked`, `state-off`).
- **AC-23** Ô "Cần chú ý" liệt kê `attention` (mục `bad` và `warn` có class khác nhau, mỗi mục là link tới `href`);
  khi rỗng hiện "Không có gì cần chú ý".
- **AC-24** Dải "Đang diễn ra" ở cuối màn hiện các mục `activity` dạng `HH:MM · text`, mỗi mục là link tới `href` nếu
  có; khi rỗng hiện "Chưa có hoạt động hôm nay". Dải cuộn ngang tự động nhưng dừng khi rê chuột hoặc khi người dùng
  bật `prefers-reduced-motion`.
- **AC-25** Bố cục: màn ≥ 1200px đặt phòng thành lưới 3 cột với Trung tâm điều hành ở cột giữa hàng đầu và danh sách
  agent cạnh nó; 900–1199px lưới 2 cột; < 900px một cột, thứ tự: Cần chú ý, Trung tâm điều hành, Agent, các phòng,
  Đang diễn ra. Không có thanh cuộn ngang của trang ở 360px.

### Chất lượng

- **AC-26** `cd ui && npm run build` thành công (typecheck sạch) và `npx vitest run` qua, kể cả test cập nhật cho
  `App.test.tsx` (sidebar thay cho 3 tab ngang) và test mới cho Office, tìm trang, đổi giao diện.
- **AC-27** `.venv/bin/python -m pytest -q` qua; có test mới cho `views.office` và `GET /api/office` bao trùm AC-1…AC-10
  (kể cả trường hợp thiếu record, runner lỗi, TCBS hết hạn, KILL bật, hơn 20 hoạt động). `uvx ruff check tradingagents
  cli tests` không thêm lỗi mới. `.venv/bin/python scripts/codegraph.py --check` sạch sau khi sinh lại.
- **AC-28** Mục 3m của `HUONG_DAN.md` mô tả màn Văn phòng AI, ý nghĩa 4 trạng thái agent, ô Cần chú ý, tìm trang
  Ctrl+K và nút đổi giao diện.

### Bổ sung: phòng Tin tức và Bull & Bear

Các AC dưới đây dùng "báo cáo phân tích hôm nay": mỗi mục của `reports.list_reports(config)` có `type == "research"`,
`date == day` và `is_dir == false` (file `.md` do `reporting.save_final_report` ghi). Nhiều báo cáo cùng `ticker` trong
ngày thì chỉ tính báo cáo mới nhất (tên lớn nhất theo thứ tự chuỗi, vì tên chứa giờ `HH-MM-SS`). "Mã" là trường
`ticker` của mục đó.

- **AC-29** `rooms` có đúng 8 phòng: 6 phòng của AC-2 theo đúng thứ tự đó, rồi `news`, rồi `debate`:

  | id | name | href | metrics (label → value) |
  |---|---|---|---|
  | `news` | Phòng Tin tức | `#/control` | `Mã có tin hôm nay` → số mã mà báo cáo có một dòng đúng bằng `### News Analyst`; `Mã có tâm lý hôm nay` → số mã mà báo cáo có dòng `### Sentiment Analyst`; `Mã phân tích gần nhất` → `ticker` của báo cáo phân tích hôm nay mới nhất (`null` nếu không có) |
  | `debate` | Phòng Bull & Bear | `#/control` | `Phiên tranh luận` → số mã mà báo cáo có dòng `### Bull Researcher` hoặc `### Bear Researcher`; `Nghiêng Bull` → số mã có Rating `Buy` hoặc `Overweight`; `Trung lập` → Rating `Hold`; `Nghiêng Bear` → Rating `Underweight` hoặc `Sell`; `Chưa rõ` → mọi mã còn lại (Rating `REVIEW`, `n/a`, thiếu, hoặc giá trị khác) |

  Rating đọc từ dòng tiêu đề `- Rating: <X>` trong 2000 ký tự đầu của file (cùng regex `_REPORT_HEADER` của
  `tradingagents/memory/docgraph.py`), so sánh không phân biệt hoa thường, bỏ khoảng trắng và dấu `*` hai đầu. Tổng
  `Nghiêng Bull + Trung lập + Nghiêng Bear + Chưa rõ` bằng số mã có báo cáo phân tích hôm nay.
- **AC-30** Không có báo cáo phân tích hôm nay (kể cả khi `final_reports_dir` thiếu, không tồn tại hoặc rỗng): mọi
  bộ đếm của `news` và `debate` là `0`, `Mã phân tích gần nhất` là `null`, và cả hai phòng có
  `note == "Chưa có phân tích hôm nay"`. Có ít nhất một báo cáo thì `note` của hai phòng là `null`. Một file báo cáo
  không đọc được (lỗi quyền, lỗi giải mã UTF-8) được tính như không có mục nào và Rating thiếu (vào `Chưa rõ`), và
  `/api/office` vẫn trả 200. Báo cáo của ngày khác hoặc loại khác (`morning`, `evening`, `ranking`, `other`) không
  được tính.
- **AC-31** Trên màn Văn phòng, hai phòng mới hiển thị như mọi phòng (AC-21): bộ đếm là số nguyên; `Nghiêng Bull` > 0
  có màu `--up`, `Nghiêng Bear` > 0 có màu `--down`; `Mã phân tích gần nhất` hiện chuỗi, `null` hiện `—`. Thẻ phòng
  `news`/`debate` là link tới `href` của nó.

### Bổ sung: chế độ xem 3D

- **AC-32** Màn Văn phòng có nút chuyển chế độ xem, chữ "3D" khi đang ở chế độ phẳng và "Phẳng" khi đang ở chế độ 3D
  (tức là chữ chỉ chế độ sẽ chuyển sang), `aria-pressed="true"` khi đang 3D, và `aria-label`
  `"Chế độ xem: 3D. Bấm để chuyển sang Phẳng"` / `"Chế độ xem: Phẳng. Bấm để chuyển sang 3D"`. Phần tử gốc của lưới
  văn phòng có class `office-3d` khi 3D và `office-flat` khi phẳng. Lựa chọn lưu ở `localStorage["office-view"]`
  (`"3d"` hoặc `"flat"`); tải lại trang giữ lựa chọn; chưa lưu hoặc giá trị lạ thì là 3D.
- **AC-33** *(Không còn áp dụng: người phụ trách bác bỏ mặt sàn nghiêng; thay bằng AC-38…AC-40. Giữ lại để tra cứu.)*
  Ở chế độ 3D và màn ≥ 1200px, Trung tâm điều hành và 8 phòng nằm trên một "mặt sàn" (`.office-floor`) là
  lưới 3×3: hàng 1 `market` | `news` | `analysts`; hàng 2 `strategy` | Trung tâm điều hành | `debate`; hàng 3 `trading` |
  `risk` | `account`. Mỗi thẻ phòng có `data-room="<id>"`. Mặt sàn được nghiêng phối cảnh bằng CSS (`styles.css` có quy
  tắc cho `.office-3d .office-floor` dùng `perspective` và `transform` có `rotateX`), các thẻ phòng có độ dày (mặt bên
  thấy được, ví dụ bằng `box-shadow` nhiều lớp hoặc pseudo-element) và nhãn phòng vẫn đọc được (nhãn không bị nghiêng
  quá 60° so với mặt màn hình). "Cần chú ý" và danh sách agent nằm ngoài mặt sàn (không bị nghiêng), "Đang diễn ra"
  nằm dưới mặt sàn. Chế độ phẳng giữ đúng bố cục AC-25 (8 phòng xếp tiếp theo thứ tự `rooms`).
- **AC-34** Hai chế độ có cùng nội dung và cùng thứ tự DOM: các thẻ phòng xuất hiện trong DOM theo thứ tự `rooms` (vị
  trí trên mặt sàn chỉ đặt bằng CSS `grid-area`), vẫn là `<a href>`, thứ tự Tab giống nhau, và bấm chuột vào bất kỳ chỗ
  nào trên thẻ trong chế độ 3D đều mở `href` của đúng thẻ đó (không lớp nào đè lên chặn click). Rê chuột/focus một thẻ
  trong chế độ 3D có thể nâng thẻ lên (`translateZ`), nhưng với `prefers-reduced-motion: reduce` thì không có
  `transition`/animation nào ở mặt sàn hay thẻ phòng.
- **AC-35** Màn < 1200px luôn dùng bố cục phẳng (AC-25) bất kể lựa chọn, và nút chuyển chế độ bị ẩn; lựa chọn đã lưu
  không bị đổi. Ở 360px vẫn không có thanh cuộn ngang của trang.
- **AC-36** Có test pytest cho AC-29…AC-30 (không có báo cáo; một mã nhiều báo cáo trong ngày chỉ tính bản mới nhất;
  đủ 5 nhóm Rating kể cả `REVIEW` và thiếu dòng Rating; báo cáo thiếu mục News/Bull/Bear; báo cáo ngày khác; file
  không đọc được) và test vitest cho AC-31…AC-32, AC-34 (hiển thị hai phòng mới, nút 3D/Phẳng, `localStorage`,
  class `office-3d`/`office-flat`, thứ tự DOM của thẻ phòng giống nhau ở hai chế độ). Mục 3m của `HUONG_DAN.md` mô tả
  hai phòng mới (ý nghĩa các bộ đếm, Rating lấy từ quyết định cuối của báo cáo) và nút 3D/Phẳng. Các lệnh của
  AC-26/AC-27 vẫn qua.

### Sửa lần 2: mặt bằng nhìn từ trên xuống và bảng điện ở giữa

"Chế độ 3D" ở AC-32, AC-34, AC-35 từ đây là chế độ mặt bằng mô tả dưới đây (giữ tên nút "3D"/"Phẳng", class
`office-3d`/`office-flat` và khóa `localStorage["office-view"]` như AC-32).

- **AC-37** `GET /api/office` có thêm khóa cấp cao nhất `board` = `{as_of, kind, rows}`. `rows` có đúng một mục cho
  mỗi tile của `views.overview` có `held == true` (cùng `now`, cùng record), sắp theo `symbol` tăng dần, mỗi mục gồm:
  `symbol`; `shares` (số CP của dòng tài khoản cùng mã, `null` nếu thiếu); `price` (= `price` của tile); `ref` (= `ref`
  của tile); `change` = `price - ref` và `change_pct` = `price / ref - 1` (cả hai `null` khi `price` hoặc `ref` là
  `null` hoặc `ref == 0`); `cost` (= giá vốn của tile); `unrealized_pct` (của dòng tài khoản cùng mã, `null` nếu
  thiếu); `alert` (= `alert` của tile, `true`/`false`). `as_of` và `kind` là `account.as_of` và `account.source` của
  overview (`null` khi không có tài khoản). Không nắm giữ mã nào (hoặc không có record tài khoản) thì `rows == []` và
  `/api/office` vẫn trả 200. Mã trong kế hoạch nhưng chưa nắm giữ (`held == false`) không có trong `board`.
- **AC-38** Ở chế độ 3D và màn ≥ 1200px, `.office-floor` là mặt bằng **nhìn thẳng từ trên xuống**: trong `styles.css`
  không quy tắc nào cho `.office-floor`, thẻ phòng hay bảng điện dùng `rotateX`, `rotateY`, `rotateZ`, `skew` hay
  `perspective` (chữ luôn nằm ngang, không méo, đọc như ở chế độ phẳng). Mặt sàn có nền sàn (hoa văn gạch/vân lặp lại
  bằng `background-image`) khác nền trang, và có viền ngoài như tường bao.
- **AC-39** Mặt bằng là lưới 3×3: hàng 1 `market` | `news` | `analysts`; hàng 2 `strategy` | bảng điện | `debate`;
  hàng 3 `trading` | `risk` | `account`. Bảng điện (`<section class="board" aria-labelledby=…>`) nằm ở ô giữa và rộng hơn
  mỗi cột bên (cột giữa ≥ 1,3 lần cột bên). Trung tâm điều hành, "Cần chú ý" và danh sách agent nằm ở hàng phía trên mặt
  bằng (ngoài `.office-floor`), "Đang diễn ra" ở dưới mặt bằng. Thứ tự DOM của thẻ phòng vẫn theo `rooms` (AC-34).
- **AC-40** Ở chế độ 3D, mỗi thẻ phòng trông như một căn phòng nhìn từ trên: tường dày ≥ 4px (viền) có một khoảng hở
  làm cửa ở cạnh quay về phía bảng điện, và trong phòng có ít nhất 2 bàn làm việc (`.desk`, mỗi bàn có một màn hình
  `.desk-screen`) là phần tử trang trí `aria-hidden="true"`, không nhận focus, không chặn click (`pointer-events: none`)
  và không đè lên số liệu của phòng. Nhãn phòng (`.room-tag`) và các dòng số liệu của AC-21 vẫn hiện đủ và đọc được.
  Chế độ phẳng không hiện bàn (`.desk` ẩn).
- **AC-41** Bảng điện có tiêu đề "Bảng giá danh mục", dòng phụ "<Trực tiếp|Phiên gần nhất|Giá đóng cửa> · <stamp(as_of)>"
  theo `board.kind` = `live`/`last`/`close` (`kind` hoặc `as_of` `null` thì dòng phụ là "—"), và một bảng `<table>` với
  cột theo thứ tự: "Mã", "Giá", "+/-", "%", "KL", "Giá vốn", "Lãi/lỗ". Mỗi dòng `rows` là một `<tr>`; mã là link tới
  `#/chart/<symbol>`; "Giá"/"Giá vốn" dùng `vnd`, "+/-" dùng `signed`, "%" và "Lãi/lỗ" dùng `pct` của `format.ts`;
  giá trị `null` hiện "—". `rows == []` thì bảng không có `<tr>` dữ liệu và hiện "Chưa nắm giữ mã nào".
- **AC-42** Màu theo kiểu bảng điện: nền bảng tối hơn mặt sàn ở cả giao diện sáng và tối, chữ số dạng `tabular-nums`.
  Ô "Giá", "+/-", "%" của dòng có class `px-up` khi `change > 0`, `px-down` khi `change < 0`, `px-ref` khi
  `change == 0`, `px-none` khi `change` là `null` (màu lần lượt `--up`, `--down`, `--warn`, `--muted`). Ô "Lãi/lỗ" có
  class theo dấu `unrealized_pct` như vậy. Dòng có `alert == true` có class `board-alert` và một dấu hiệu không chỉ bằng
  màu (ví dụ ký hiệu "!" có chữ ẩn "Có cảnh báo").
- **AC-43** Khi lần tải định kỳ (AC-18) trả về `price` khác lần trước cho cùng `symbol`, ô "Giá" của dòng đó có class
  `flash-up` (giá tăng) hoặc `flash-down` (giá giảm) trong ≤ 2 giây rồi bỏ class; lần tải đầu, mã mới xuất hiện, hoặc giá
  không đổi thì không có class flash. Với `prefers-reduced-motion: reduce` không có animation/transition nhấp nháy (class
  vẫn có thể được đặt nhưng CSS không tạo chuyển động). Có hơn 8 dòng thì bảng cuộn bên trong (tiêu đề cột đứng yên),
  không làm mặt bằng cao hơn; trang ở 1200px không có thanh cuộn ngang.
- **AC-44** Chế độ phẳng và màn < 1200px cũng hiện bảng điện (cùng nội dung, không có bàn/tường trang trí): ≥ 1200px
  phẳng thì bảng điện là một hàng kéo hết 3 cột ngay sau hàng của Trung tâm điều hành; < 1200px bảng nằm ngay sau
  Trung tâm điều hành trong thứ tự một cột/hai cột của AC-25, và bảng cuộn ngang bên trong khung của nó ở 360px (trang
  vẫn không có thanh cuộn ngang).
- **AC-45** Test: pytest cho AC-37 (không có tài khoản; nắm giữ 0 mã; nhiều mã ra đúng thứ tự `symbol`; `ref` `null`
  hoặc `0`; mã trong kế hoạch chưa giữ không vào `board`; số liệu trùng `/api/overview` cùng `now`). Vitest cho
  AC-39…AC-43 (bảng điện nằm trong `.office-floor` ở 3D; thẻ phòng có `.desk` `aria-hidden`; cột và định dạng của bảng;
  class `px-*`, `board-alert`; "Chưa nắm giữ mã nào"; `flash-up`/`flash-down` sau lần tải thứ hai với fake timers) và
  một test đọc `ui/src/styles.css` kiểm AC-38 (không có `rotateX`/`rotateY`/`rotateZ`/`skew`/`perspective` trong các
  quy tắc chứa `.office-floor`, `.room`, `.board`). `design.md` và `mockup.html` cập nhật theo mặt bằng mới (bỏ mặt sàn
  nghiêng 32°, thêm bảng điện), có điểm UX mới cho AC-37…AC-44. Mục 3m của `HUONG_DAN.md` mô tả bảng điện (nguồn số
  liệu, ý nghĩa màu). Các lệnh của AC-26/AC-27 vẫn qua.

### Sửa lần 3: chữ không được tràn ra ngoài viền phòng

Người phụ trách giữ hướng thiết kế hiện tại nhưng báo chữ đang vượt ra ngoài viền (tường) của phòng. "Khung" dưới đây
là hộp viền của một thẻ phòng (`.room`), của bảng điện (`.board`), của Trung tâm điều hành, ô "Cần chú ý" và khối
Agent. "Nằm trong khung" nghĩa là hộp bao (`getBoundingClientRect()`) của phần tử chữ nằm trọn trong hộp padding của
khung (cho phép sai 1px), và chữ không bị cắt mất mà người dùng không xem lại được.

- **AC-46** Ở mọi chế độ (3D, phẳng) và mọi độ rộng 360px, 900px, 1200px, 1440px, cả giao diện sáng và tối: nhãn phòng
  (`.room-tag`), mọi `dt`/`dd` của dòng số liệu (AC-21), `note` của phòng, mũi tên `→` và bàn trang trí (`.desk`) đều
  nằm trong khung của thẻ phòng chứa nó; không phần tử chữ nào của thẻ có `scrollWidth > clientWidth` của thẻ. Áp
  dụng cả với nhãn `.room-tag` của Cần chú ý, Trung tâm điều hành, Agent và bảng điện (nhãn treo trên mép viền như
  hiện tại được phép, nhưng không được dài quá mép trái/phải của khung).
- **AC-47** Chữ dài thì xuống dòng hoặc rút gọn, không tràn: nhãn phòng dài hơn chiều rộng khung xuống dòng (hoặc
  hiện `…` và có `title` bằng tên đầy đủ); nhãn `dt` dài xuống dòng trong cột của nó; giá trị `dd` dài (ví dụ một
  `ticker` 10 ký tự, một số tiền `vnd` 15 chữ số, hay chuỗi không có khoảng trắng 40 ký tự) xuống dòng
  (`overflow-wrap: anywhere`) hoặc rút gọn bằng `…` có `title` bằng giá trị đầy đủ; `note` dài xuống dòng. Trong
  mọi trường hợp chữ không chồng lên chữ khác (nhãn không đè lên dòng số liệu đầu tiên, giá trị không đè lên nhãn của
  cùng dòng, mũi tên `→` không đè lên dòng cuối hay `note`).
- **AC-48** Ở chế độ 3D (≥ 1200px), phần trống làm "cửa" ở tường (AC-40) và bàn trang trí không làm chữ chạy ra ngoài
  tường: chữ nằm bên trong tường dày, không đè lên khoảng hở cửa ra ngoài mặt sàn; thẻ phòng cao đủ để chứa hết số
  liệu, `note` và một hàng bàn (bàn có thể bị ẩn bớt hoặc xuống hàng khi phòng hẹp, nhưng không chồng lên chữ). Các
  phòng cùng một hàng của lưới 3×3 có cùng chiều cao. Bảng điện ở ô giữa giữ cuộn bên trong như AC-43/AC-44, không
  làm cột bên hẹp tới mức chữ phòng tràn.
- **AC-49** Trong `ui/src/styles.css`: các ô lưới và thẻ phòng có `min-width: 0` (cột lưới dùng `minmax(0, …)`), thẻ
  phòng không có chiều cao cố định (`height`) mà chỉ có `min-height`, và không dùng `overflow: hidden` trên `.room`
  để che chữ tràn (cắt chữ chỉ được làm bằng `text-overflow: ellipsis` trên phần tử chữ, kèm `title`). Nhãn
  `.room-tag` có `max-width` không vượt khung (ví dụ `max-width: calc(100% - 24px)`).
- **AC-50** Test: một test vitest đọc `ui/src/styles.css` kiểm AC-49 (`.room` không có `height:` cố định hay
  `overflow: hidden`; `.room-tag` có `max-width`; có quy tắc `overflow-wrap`/`word-break` hoặc `text-overflow` cho
  `.metrics dd`, `.metrics dt`, `.room-note`); một test vitest render một phòng có tên dài, nhãn dài và giá trị dài
  (40 ký tự không khoảng trắng) và kiểm mọi chuỗi đó có trong DOM đầy đủ (trong nội dung hoặc `title`). `mockup.html`
  được sửa để đạt AC-46…AC-48 và có thêm một trạng thái mẫu với chữ dài như trên; `design.md` có điểm UX mới cho
  AC-46…AC-49 và ghi cách kiểm bằng trình duyệt (mở mockup ở 4 độ rộng của AC-46, đo hộp bao của chữ so với hộp
  của thẻ). Các lệnh của AC-26/AC-27 vẫn qua.

## 4. Notes for the team

- **Stack:** backend FastAPI trong `tradingagents/ui/` (`app.create_app(config, basket, loop, now, replay, runner)`;
  `loop` và `runner` có thể là `None`). Frontend React 19 + Vite 8 + TypeScript 7 + Vitest 5, không có thư viện UI hay
  CSS framework — giữ như vậy, CSS viết tay trong `ui/src/styles.css` dùng biến (`--bg`, `--panel`, …). Thêm biến màu
  cho giao diện mới qua `[data-theme="dark"]` / `[data-theme="light"]` và giữ `prefers-color-scheme` cho "Theo hệ thống".
- **Mẫu code sẵn có:** tách view thuần và component tải dữ liệu (`StatusBarView`/`StatusBar`, `DashboardView`);
  tải định kỳ chỉ khi tab hiển thị như `StatusBar.tsx`; types và hàm gọi API đặt trong `ui/src/api.ts`; fixture trong
  `ui/src/fixtures.ts`; định dạng số dùng `ui/src/format.ts`.
- **Nguồn số liệu cho `views.office`:** dùng lại `views.overview(config, basket, loop, now)` (indices, width, plan,
  rerank, alerts, account, tiles, scan, tcbs), `views.status(...)` (docgraph), `reports.list_reports(config)`,
  `runner.status()`, `guard.killed(config)`. Chỉ đọc `loop.state` một lần mỗi lần dựng (xem HANDOFF). Không gọi
  TCBS/vnstock trực tiếp.
- **Test:** pytest dùng fake truyền qua tham số; `tests/conftest.py` chặn socket, cố định `rank.hanoi_now`, cô lập
  `results_dir`. Test app dùng `create_app(...)` với `loop`/`runner` giả như `tests/test_ui_app.py`. Vitest mock
  component con như `App.test.tsx`; `test-setup.ts` đã mock `matchMedia`.
- **Ngôn ngữ:** code, identifier, docstring tiếng Anh; nhãn hiển thị cho người dùng tiếng Việt. Id phòng/agent và giá
  trị `state` giữ đúng chữ trong AC-2/AC-4 (tiếng Anh) để frontend và test khớp nhau.
- **Lệnh:** `.venv/bin/python -m pytest -q`; `uvx ruff check tradingagents cli tests`;
  `cd ui && npm install && npm run build && npx vitest run`; `.venv/bin/python scripts/codegraph.py`.
- **Ràng buộc:** UI chỉ chạy trên 127.0.0.1 và chỉ đọc; không thêm route ghi. "LLM lập kế hoạch, code thực thi" —
  không có nút nào trên màn mới đặt lệnh. Ảnh thiết kế chỉ là tham khảo bố cục/tông màu, không dùng nội dung hay tên
  thương hiệu trong ảnh.
- **Bổ sung (phòng mới, 3D):** tên mục báo cáo (`### News Analyst`, `### Sentiment Analyst`, `### Bull Researcher`,
  `### Bear Researcher`) do `reporting._SECTIONS` / `complete_report_markdown` sinh ra; dòng `- Rating:` do
  `reporting._header`. Dùng lại `_REPORT_HEADER` của `memory/docgraph.py` thay vì viết regex mới. Chỉ đọc file, không
  gọi LLM hay mạng. Chế độ 3D chỉ là CSS trong `ui/src/styles.css` (không thêm package vào `ui/package.json`); jsdom
  không tính layout, nên test vitest kiểm class/thuộc tính/thứ tự DOM, còn bố cục 3D kiểm bằng mockup và CSS.
  `design.md` và `mockup.html` hiện mô tả 6 phòng và bố cục phẳng: cần cập nhật thêm điểm kiểm tra UX cho 8 phòng và
  mặt sàn 3D (AC-29…AC-35) — các UX-n cũ vẫn áp dụng cho chế độ phẳng.
- **Bổ sung (sửa lần 2, bảng điện):** `board` dựng từ `tiles` (`held`, `price`, `ref`, `cost`, `alert`) và
  `account.rows` (`shares`, `unrealized_pct`) mà `views.overview` đã tính — không đọc thêm nguồn giá nào, không gọi
  mạng; công thức `change_pct` giống `Dashboard.tsx` (`price / ref - 1`). Thông tin trần/sàn không có trong record
  nên bảng điện không tô màu trần/sàn. Ảnh tham khảo là góc cao từ trên xuống: chiều sâu chỉ tạo bằng tường (viền),
  bóng (`box-shadow`) và nền sàn, không dùng transform phối cảnh; vẫn không có nhân vật, logo hay ảnh render.
- **Bổ sung (sửa lần 3, chữ tràn viền):** jsdom không tính layout, nên AC-46…AC-48 được kiểm trên mockup/app thật bằng
  trình duyệt (so `getBoundingClientRect()` của chữ với thẻ phòng); vitest chỉ kiểm CSS và nội dung DOM (AC-50). Mockup
  hiện tại có các chỗ dễ tràn: `.room .room-tag` treo `position:absolute; top:-11px` không giới hạn chiều rộng,
  `.metrics dd` có `max-width:60%` nhưng không xuống dòng, và `.arrow` đặt tuyệt đối ở góc dưới — cần sửa ở cả
  `mockup.html` và `ui/src/styles.css`. Không đổi nội dung/nhãn của AC-21, AC-29 để né tràn; chỉ sửa trình bày.
