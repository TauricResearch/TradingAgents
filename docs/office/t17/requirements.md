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

### Ngoài phạm vi

- Ảnh văn phòng 3D/isometric dựng sẵn, nhân vật, logo, tên thương hiệu trong ảnh ("LN Marketing OS", "Luân Nguyễn
  Mobile"…): không sao chép. Phòng được vẽ bằng HTML/CSS (lưới thẻ có bố cục như mặt bằng), không cần tài nguyên ảnh.
- Các mục trong sidebar của ảnh không có trong hệ thống (CRM, Marketing, Kịch bản, Video, Fanpage, Leads…): không làm.
- Nút "Duyệt" (hàng đợi phê duyệt) của ảnh: không làm — hệ thống không có hàng đợi duyệt (LLM không đặt lệnh).
- Không thêm lệnh chạy mới, không đổi `CommandRunner`, `scanloop`, `replay` ngoài việc đọc trạng thái của chúng.
- Không đặt lệnh, không ghi record nào; `/api/office` chỉ đọc.
- Không đổi nội dung các màn Dashboard/Điều khiển/Backtest/Tài khoản/Chart (chỉ đổi khung bao quanh và CSS chung).

## 3. Acceptance criteria

### Backend: `GET /api/office`

- **AC-1** `GET /api/office` trả 200 và JSON có đủ các khóa cấp cao nhất: `now`, `day`, `tower`, `rooms`, `agents`,
  `attention`, `activity`, `llm`, `host`.
- **AC-2** `rooms` là danh sách đúng 6 phòng theo thứ tự cố định, mỗi phòng có `id`, `name` (tiếng Việt), `href`,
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
