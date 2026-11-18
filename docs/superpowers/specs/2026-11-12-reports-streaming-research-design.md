# Dự án F: báo cáo, streaming log, research mã

## Ý đồ

Người dùng muốn dùng UI như nơi vận hành duy nhất: bấm chạy morning/evening,
thấy output đang chạy trên màn hình, xong thì đọc report ngay; thấy tín hiệu
→ nhập mã → chạy research → đọc kết quả. Không cần mở terminal hay tìm file.

## Mục tiêu

1. **Xem báo cáo**: danh sách report đã tạo (morning, evening, ranking,
   research per-ticker), bấm đọc nội dung markdown render trên UI.
2. **Streaming log**: khi chạy morning/evening/research, output (stdout/stderr)
   hiện dần trên màn hình theo thời gian thực.
3. **Research mã**: nhập mã bất kỳ (VD `TCB.VN`), bấm chạy, xem log rồi đọc
   report khi xong.
4. **Portfolio luôn tcbs**: mọi lệnh morning/evening/research truyền
   `--portfolio tcbs` mặc định, không cần UI chọn.

## Không mục tiêu

- Chạy `rank` (xếp hạng toàn bộ rổ) từ UI — quá nặng, giữ trên terminal.
- Edit/xóa report.
- Streaming cho `collect` — nó chạy nhanh, trạng thái là đủ.
- Chọn portfolio khác tcbs từ UI.

## Anti-goal

- UI thay thế terminal hoàn toàn. Rank, login, housekeeping vẫn ở terminal.

## Hiện trạng

- Report markdown nằm ở `~/.tradingagents/final_reports/`:
  - `DAILY-VN30-morning_YYYY-MM-DD_HH-MM-SS.md`
  - `DAILY-VN30-evening_YYYY-MM-DD_HH-MM-SS.md`
  - `VN30_YYYY-MM-DD_HH-MM-SS.md` (ranking)
  - `TCB.VN_YYYY-MM-DD_HH-MM-SS.md` (research per-ticker)
- `CommandRunner` chạy background thread, chỉ trả status (done/error), không
  capture output.
- `daily.morning(config, basket)` và `daily.evening(config, basket)` dùng
  `print()` và `logging` để output. Research chạy qua CLI entry point
  `tradingagents --ticker TCB.VN --portfolio tcbs`.

## Thiết kế

### F1. Report viewer

**Backend** — `GET /api/reports`:
- Quét `final_reports/` trong `results_dir`, trả danh sách:
  `[{filename, type, date, ticker?, basket?}, ...]` sắp theo ngày mới nhất.
- `type` suy từ tên file: `morning`, `evening`, `ranking`, `research`.
- `GET /api/reports/{filename}` trả nội dung markdown dạng text.

**Frontend** — tab mới "Báo cáo" trên nav:
- Danh sách bên trái (tên, ngày, loại), bấm chọn → nội dung hiện bên phải.
- Render markdown thành HTML. Dùng `marked` (đã có trên CDN) hoặc render
  server-side. Lựa chọn builder: client-side với `marked` đơn giản hơn.
- Filter theo loại (morning/evening/ranking/research) và/hoặc search mã.

### F2. Streaming log

**Backend** — nâng `CommandRunner`:
- Capture stdout/stderr của lệnh đang chạy vào một buffer (ring buffer hoặc
  deque capped ở ~500 dòng).
- Dùng `contextlib.redirect_stdout` + `redirect_stderr` trong thread, hoặc
  đơn giản hơn: chạy command qua `subprocess.Popen` với pipe, đọc line-by-line.
  → **Quyết định builder**: `subprocess` đơn giản và cách ly hơn redirect,
  nhưng cần build command line. Morning/evening là Python function call, không
  phải CLI. Nên dùng redirect + custom stream object ghi vào buffer.
- `GET /api/run/log?since=N` trả các dòng log từ line N. Frontend poll mỗi 1s
  khi running.
- Hoặc dùng SSE riêng: `GET /api/run/stream` — mỗi dòng log là event.
  → Quyết định builder: poll đơn giản hơn, ít phức tạp, phù hợp (1 dòng/giây
  là đủ nhanh). Dùng poll.

**Frontend** — panel log trên trang Trạng thái:
- Khi running, hiện khung log (monospace, scroll-to-bottom) dưới nút chạy.
- Poll `GET /api/run/log?since=N` mỗi 1s, append dòng mới.
- Khi done/error, giữ log cho đến lần chạy sau.

### F3. Research mã

**Backend** — thêm command `research` vào `CommandRunner`:
- `COMMANDS = {"morning", "evening", "collect", "research"}`.
- `start("research", config, basket, ticker="TCB.VN")` → chạy analysis cho mã
  đó với portfolio tcbs.
- Research gọi core function (không qua CLI subprocess): import và gọi trực
  tiếp, tương tự morning/evening.
- Khi xong, report mới xuất hiện trong `/api/reports`.

**Frontend** — trên tab Trạng thái hoặc tab riêng:
- Input field cho mã (text, placeholder "VD: TCB.VN").
- Nút "Research". Cần confirm (gọi model, tốn tiền).
- Log streaming như morning/evening.
- Khi xong, link tới report mới trong tab Báo cáo.

**API route**: `POST /api/run/research` body `{"ticker": "TCB.VN"}`.

### F4. Portfolio tcbs mặc định

- `create_app` nhận `portfolio="tcbs"` cố định.
- Runner truyền `portfolio` cho morning/evening/research.
- `daily.morning(config, basket)` đã nhận portfolio qua config; cần kiểm tra
  config có `portfolio` key không, hoặc truyền riêng.

## Chi tiết kỹ thuật đã rõ

- `daily.morning(config, basket, book)` và `daily.evening(config, basket, book)`
  nhận `book` — khi portfolio=tcbs thì `book = tcbs.portfolio()`.
- Research per-ticker: core entry point là `tradingagents` main CLI command
  (trong `cli/main.py` callback) với `--ticker TCB.VN --portfolio tcbs`. Runner
  cần gọi hàm phân tích tương đương, hoặc chạy subprocess. Subprocess an toàn
  hơn (cùng cách ly stdout) — builder chọn.
- Report files dùng naming convention đã có: `final_reports/` dưới `results_dir`.
- `results_dir` lấy từ `config["results_dir"]` hoặc `default_config._TRADINGAGENTS_HOME`.

## Ràng buộc

- Report là file markdown — UI render client-side, không lưu HTML.
- Log buffer tối đa ~500 dòng, cũ nhất bị xóa khi tràn.
- Chỉ 1 command chạy tại một thời điểm (giữ nguyên logic hiện có).
- Research cũng cần confirm (tốn tiền model).
- Report path dùng `results_dir` từ config (mặc định `~/.tradingagents`),
  sub-path `final_reports/`.
- Không sửa file trong `tradingagents/llm_clients/`, `tradingagents/services.py`,
  `tests/test_services.py`.

## Thứ tự build gợi ý

1. F4 (portfolio tcbs) — nhỏ nhất, ảnh hưởng tất cả.
2. F2 (streaming log) — nâng CommandRunner, frontend log panel.
3. F1 (report viewer) — backend list + read, frontend tab mới.
4. F3 (research) — thêm command, input + confirm, link tới report.
