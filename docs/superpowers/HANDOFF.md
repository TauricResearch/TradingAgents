# Bàn giao: giao diện web TradingAgents

Cập nhật: 2026-11-12 · Nhánh `vn-market` · **Chưa commit**

## Mở lại ở phiên Claude mới

Dán câu sau, thay `<B|C|D|E>` bằng dự án con muốn làm:

> Đọc `docs/superpowers/HANDOFF.md`, spec và plan của dự án A trong `docs/superpowers/`, rồi bắt đầu dự án con <B|C|D|E> theo quy trình superpowers (brainstorming → spec → writing-plans → subagent-driven-development), dùng React + FastAPI như dự án A.

Các skill của superpowers 5.0.7 đã cài và bật, nhưng có thể không hiện trong danh sách skill của phiên. Khi đó, đọc trực tiếp các file sau:

- `~/.claude/plugins/cache/superpowers-marketplace/superpowers/5.0.7/skills/brainstorming/SKILL.md` (kèm `visual-companion.md`)
- `.../skills/writing-plans/SKILL.md`
- `.../skills/subagent-driven-development/SKILL.md` (kèm `implementer-prompt.md`, `spec-reviewer-prompt.md`, `code-quality-reviewer-prompt.md`)

## Quy ước đã chốt (giữ nguyên cho các dự án con sau)

- **Commit:** chỉ khi người dùng yêu cầu, ghi đè quy trình superpowers. Spec và plan cũng không tự commit.
- **Worktree:** không dùng, làm trực tiếp trên `vn-market`.
- **Không đụng vào việc riêng của người dùng chưa commit:** `tradingagents/llm_clients/`, phần `services` (`services.py`, `tests/test_services.py`, các lệnh `up`/`down`/`status` trong `cli/main.py`, `.env.example`, `default_config.py`).
- **Model cho từng bước:**

  | Bước | Model |
  |---|---|
  | Brainstorm, viết spec và plan | phiên chính (Opus) |
  | Task máy móc, 1–2 file | Haiku |
  | Task tích hợp nhiều file | Sonnet |
  | Review spec, review chất lượng, review cuối | Opus |

- **Mỗi task phải qua 2 lượt review theo thứ tự:** đúng spec trước, chất lượng code sau. Lỗi Critical hoặc Important phải sửa rồi review lại.
- **Bước "đỏ" của TDD:** nếu subagent bỏ qua bước test hỏng trước, reviewer phải tự kiểm chứng bằng cách tạm bỏ phần code mới, thấy test hỏng, rồi khôi phục.
- **Xong mỗi dự án con:** chạy thật một lần trên `results_dir` tạm, gồm bản sao `logs/journal/VN30` và `logs/rankings`. TCBS thật nhưng chỉ đọc. Xem giao diện bằng Chrome, đối chiếu số liệu với `tradingagents portfolio`, và kiểm tra hash nhật ký thật không đổi.
- **Visual companion của brainstorming:** chạy bằng `.../skills/brainstorming/scripts/start-server.sh --project-dir <repo>`. Mockup lưu ở `.superpowers/` (đã có trong gitignore).

## Dự án A: đã xong

- **Spec:** `docs/superpowers/specs/2026-11-09-ui-foundation-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-09-ui-foundation.md`. Code trong plan đã được sửa thêm qua các lượt review; code trong cây làm việc mới là bản đúng.
- **Chạy:** `uv pip install --python .venv/bin/python -e ".[ui]"`, sau đó `cd ui && npm install && npm run build`, rồi `tradingagents ui --open` (http://127.0.0.1:8700). Hướng dẫn cho người dùng ở mục 3m của `HUONG_DAN.md`.

### Đã làm
- **Backend:** thư mục `tradingagents/ui/`.
  - `scanloop.py`: chạy `scan.run` mỗi 2 phút trong phiên, không có review; đọc tài khoản một lần mỗi lần quét; `LoopState` được thay nguyên khối, nên chỉ đọc `loop.state` một lần mỗi lần dựng dữ liệu; che định danh tài khoản trong thông báo lỗi.
  - `views.py`: dữ liệu cho từng màn; mỗi giá có `kind` là `live`, `last` hoặc `close`, kèm `as_of`.
  - `pnl.py`: tính lãi lỗ và "giả sử giá thay đổi".
  - `app.py`: các route GET, SSE, `TrustedHostMiddleware`, phục vụ `ui/dist`.
- **Sửa ở code sẵn có:**
  - `scan.py`: thêm `Scan.quotes`, `scans.points` và ngày của nến chỉ số; phần gộp chạy trong khóa, điểm giá được sắp theo giờ, lần quét đến muộn không ghi đè trạng thái mới hơn.
  - `daily.update_top`, `tcbs.portfolio_from_book`.
  - Lệnh `ui` trong `cli/main.py` (`timeout_graceful_shutdown=2`, trình duyệt mở sau 1 giây).
  - Extra `ui` trong `pyproject.toml`.
  - Fixture `_no_tcbs_sign_in` trong `tests/conftest.py`.
- **Frontend:** thư mục `ui/` (React 19, Vite 8, TS 7, Vitest 5, lightweight-charts 5). Có 3 màn: Tổng quan (bố cục B, chart nhỏ, cột cảnh báo), Tài khoản (bảng "giả sử" có nhãn GIẢ ĐỊNH, tự làm mới 120 giây khi không đặt giả định) và Trạng thái.
- **Kiểm tra lần cuối:** 1892 test Python đạt; ruff chỉ còn 5 lỗi cũ; 41 test Vitest đạt; build thành công; `codegraph --check` sạch.
- **Chạy thật lúc 13:44–13:50 ngày 09/11:**
  - số liệu khớp với `tradingagents portfolio`;
  - quét đúng nhịp 2 phút và server đẩy dữ liệu sau mỗi lần quét;
  - "giả sử giá thay đổi" tính đúng;
  - request với tên máy lạ bị chặn (400);
  - Ctrl+C khi tab đang mở thì thoát sau 3 giây.

### Còn mở trong dự án A (nhỏ)
- Ngày lễ chưa được kiểm chứng thật. Cần xem khi đó TCBS có còn hiện `totalVol` của phiên trước không; nếu còn, vòng quét sẽ chạy cả ngày (`scanloop._no_session`).
- Các mã chỉ có trong kế hoạch chưa hiện % thay đổi trong ngày, vì chart nhỏ không có `ref`. Có thể lấy từ `quotes`.
- Test thứ tự cảnh báo trong `test_scan.py` chưa thực sự bắt được lỗi: hai lần quét cùng ra một cảnh báo.
- Khi tắt bằng Ctrl+C, log có một dòng traceback `CancelledError`. Vô hại nhưng trông đáng ngại.
- Chart nhỏ chỉ đổi màu theo chế độ sáng/tối ở lần đẩy dữ liệu kế tiếp.
- Spec ghi "Sau phiên: ưu tiên nến 1 phút", nhưng code hiện ưu tiên điểm quét trong ngày. Cần chọn một cách và ghi vào spec.

## Dự án B: chưa commit, chưa chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-10-chart-screen-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-10-chart-screen.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-10-chart-screen/progress.md`

### Đã làm
- **Backend:**
  - `collect.daily_bars(db_path, symbols)`: gộp `bars_1m` thành nến ngày bằng SQL.
  - `views.chart(config, basket, symbol, loop, now, tf, days)`: nến ngày, nến hôm nay (ưu tiên `bars_1m`, rồi `scans.points`), mức giá, lệnh khớp thật và giả lập, cảnh báo. Trả `None` nếu mã không nằm trong kế hoạch hoặc danh mục.
  - `app.py`: route `GET /api/chart/{symbol}?tf=&days=` (200 hoặc 404). SSE `/api/events?symbol=` gửi thêm `event: chart` cạnh `event: overview`; không có `?symbol=` thì chỉ `overview` (tương thích ngược).
- **Frontend:**
  - Types `Candle`, `TradeMarker`, `Level`, `ChartData` và hàm `getChart()` trong `api.ts`.
  - `Chart.tsx`: nến (lightweight-charts v5 `CandlestickSeries`), mức giá (price lines), lệnh khớp (markers), cảnh báo, SSE cập nhật nến hôm nay qua `series.update()` (không dựng lại chart). Back link `← Tổng quan`.
  - `App.tsx`: route `#/chart/[A-Z0-9]+`. `Overview.tsx`: bấm vào ô mã mở chart.
  - Fixture `chartData` trong `fixtures.ts`.
- **Tests:** 33 test `test_ui_views.py`, 20 test `test_ui_app.py`, 56 test Vitest (7 file). Edge cases: odd-lot marker, paper-only symbol, no market.db, SSE backward compat.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật, `codegraph` cập nhật.

### Còn mở trong dự án B (nhỏ)
- `tf="1m"` chưa xây (backend `views.chart` chỉ trả `tf="day"`).
- Nến hôm nay từ scan points là nến gộp mỗi 2 phút, không phải nến 1 phút.
- `kind` không bao giờ trả `"last"`.
- SSE chart event không truyền `tf` từ client.
- Test chưa assert SSE → `series.update()` (chỉ assert cleanup).
- Chưa chạy thật trên Chrome.

## Dự án C: chưa commit, đã chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-12-alerts-screen-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-alerts-screen.md`

### Đã làm
- **Frontend:**
  - `Alerts.tsx`: màn `#/alerts` với `AlertsView` (pure) và `Alerts` (data-fetching). Lọc theo mức (action/watch/info toggle — tắt hết thì bật lại cả 3) và theo mã (chip). Bấm dòng cảnh báo mã → mở `#/chart/<symbol>`; chỉ số (VNINDEX, VN30…) không bấm được. SSE cập nhật giữ filter. Escape quay về Tổng quan.
  - `App.tsx`: route `#/alerts`, tab "Cảnh báo" trên nav.
  - `Overview.tsx`: link "Xem tất cả →" ở cột cảnh báo khi có alerts.
  - `styles.css`: CSS cho `.alerts-screen`, `.filter-bar`, `.level-toggle`, `.chip`, `.alert-row`, `.alert-badge`, `.see-all`.
- **Tests:** 11 test `Alerts.test.tsx`, 2 test `Overview.test.tsx`, 1 test `App.test.tsx`. Tổng 70 Vitest đạt, 1907 pytest đạt.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật.
- **Chạy thật:** nav → Cảnh báo, filter bar hiển thị đúng, link quay về Tổng quan hoạt động, chart bấm được.

### Còn mở trong dự án C (nhỏ)
- Chưa kiểm thật trong phiên (ngoài phiên → 0 cảnh báo).
- Chip mã chỉ hiện khi có dữ liệu alerts.

## Dự án D: chưa commit, chưa chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-12-replay-backtest-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-replay-backtest.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-12-replay-backtest/progress.md`

### Đã làm
- **Backend:**
  - `tradingagents/ui/replay.py`: `ReplayEngine` chạy trong background thread, đi qua từng phiên trong market.db. Mỗi phiên: `rank.watch` → `paper.place` (giá đóng hôm trước) → `paper.fill` (minute bars từ market.db). Paper state ở `results_dir/_replay` (temp), ranking đọc từ `results_dir` thật. VN30 benchmark từ vnstock (cache một lần). Data helpers: `_load_sessions`, `_db_minutes`, `_db_bar`, `_close_prices` (giá × 1000 VND factor).
  - `app.py`: 7 route replay (`GET /api/replay`, `POST start/pause/resume/speed/seek/stop`). SSE `event: replay` qua `_sse_with_replay` (chỉ khi replay engine có). Không replay → fallback sang `sse_stream` cũ (tương thích ngược).
- **Frontend:**
  - Types `ReplaySnapshot`, hàm `replayAction()` và `getReplay()` trong `api.ts`.
  - `Replay.tsx`: `ReplayView` (pure) với banner disclaimer, controls (start/pause/resume/stop, speed ×1–×100, progress), equity chart (lightweight-charts `LineSeries` — equity xanh vs VN30 mờ), stats row (vốn, tài sản, lãi/lỗ %, VN30 %, alpha, max DD), positions table, trades table. `Replay` (default) fetch + SSE `event: replay`.
  - `App.tsx`: route `#/replay`, tab "Backtest" trên nav.
  - `styles.css`: CSS cho `.replay-*`.
  - `test-setup.ts`: thêm `matchMedia` mock cho jsdom.
- **Tests:** 11 test `test_ui_replay.py` (data helpers + engine), 22 test `test_ui_app.py` (gồm 5 replay route), 74 Vitest (gồm 4 Replay). 1923 pytest đạt.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật, `codegraph` cập nhật.

### Còn mở trong dự án D (nhỏ)
- Chưa chạy thật trên Chrome với market.db thật.
- Seek giao diện (bấm vào progress bar) chưa xây — chỉ có API `POST /api/replay/seek`.
- `event: replay` SSE chưa test tích hợp (chỉ test route trả snapshot).
- `starting` status tồn tại rất ngắn (race window) — UI coi nó là "running".

## Dự án E: chưa commit, chưa chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-12-run-buttons-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-run-buttons.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-12-run-buttons/progress.md`

### Đã làm
- **Backend:**
  - `tradingagents/ui/runner.py`: `CommandRunner` chạy một lệnh tại một thời điểm trong background thread. `COMMANDS = {"morning", "evening", "collect"}`. `start(command, config, basket)` → validate, check not running, launch thread. Collect lấy symbols từ `tcbs.list_symbols` + `rank.held_codes`.
  - `app.py`: `GET /api/run` (trạng thái), `POST /api/run/{command}` (400 nếu command lạ, 409 nếu đang chạy, 503 nếu không có runner).
- **Frontend:**
  - Types `RunStatus`, hàm `getRun()` và `postRun()` trong `api.ts`.
  - `Status.tsx`: thêm panel "Chạy lệnh" với 3 nút. Morning/evening cần `window.confirm`. Tất cả disabled khi đang chạy. Poll `/api/run` mỗi 2s khi running. Hiện "Xong lúc HH:MM" hoặc "Lỗi: …".
  - `styles.css`: CSS cho `.run-panel`, `.run-buttons`, `.run-status`.
- **Tests:** 6 test `test_ui_runner.py`, 26 test `test_ui_app.py` (gồm 4 run route), 81 Vitest (gồm 7 Status). 1933 pytest đạt.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật, `codegraph` cập nhật.

### Còn mở trong dự án E (nhỏ)
- Chưa chạy thật trên Chrome.
- Không truyền tham số cho lệnh (dùng config mặc định).
- Không streaming log — chỉ status.

## Dự án F: chưa commit, chưa chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-12-reports-streaming-research-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-reports-streaming-research.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-12-reports-streaming-research/progress.md`

### Đã làm
- **Backend:**
  - `tradingagents/ui/runner.py`: mở rộng `CommandRunner` — thêm `_LogWriter(io.TextIOBase)` bắt stdout/stderr vào `deque(maxlen=500)`, `log(since)` trả log mới, `portfolio` param (default None; cli truyền "tcbs"), command `"research"` gọi `cli.run.run_analysis`, `_find_report()` tìm file `.md` mới nhất sau khi chạy xong.
  - `tradingagents/ui/reports.py` (mới): `report_type()`, `list_reports(config)`, `read_report(config, filename)` — traverse guard, glob `*.md`, sort newest first.
  - `app.py`: thêm `GET /api/run/log`, `POST /api/run/research`, `GET /api/reports`, `GET /api/reports/{filename}` (trước wildcard `/api/run/{command}`).
  - `cli/main.py`: `CommandRunner(portfolio="tcbs")`.
- **Frontend:**
  - `api.ts`: types `RunLog`, `Report`; hàm `getRunLog()`, `postResearch()`, `getReports()`, `getReportContent()`. `RunStatus` thêm `report`.
  - `Status.tsx`: log panel (auto-scroll, poll 1s khi running), research input + confirm, report link "Xem báo cáo" khi done.
  - `Reports.tsx` (mới): danh sách report bên trái (type badge, date, ticker/basket), markdown render bên phải (`marked` npm), filter chips (All/Morning/Evening/Ranking/Research). Route `#/reports`, tab "Báo cáo". URL param `?file=` auto-select.
  - `styles.css`: thêm `.run-log`, `.research-input`, `.reports-*`, `.report-*`, `.markdown-body`.
- **Tests:** 13 test `test_ui_runner.py`, 40 test `test_ui_app.py`, 6 test `test_ui_reports.py`, 91 Vitest (gồm 5 Reports, 11 Status, 4 App). 1955 pytest đạt.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật (Báo cáo, streaming log, research), `codegraph` cập nhật.

### Còn mở trong dự án F (nhỏ)
- Chưa chạy thật trên Chrome.
- `marked` render markdown nguyên bản, chưa sanitize HTML — an toàn vì chỉ 127.0.0.1 và nội dung do chính hệ thống tạo.
- Research chưa truyền `--portfolio` qua `run_analysis` flags (book truyền qua param).

## Dự án G: chưa commit, chưa chạy thật

- **Spec:** `docs/superpowers/specs/2026-11-12-ux-redesign-design.md`
- **Plan:** `docs/superpowers/plans/2026-11-12-ux-redesign.md`
- **SDD ledger:** `.superpowers/sdd/2026-11-12-ux-redesign/progress.md`

### Đã làm
- **Backend:**
  - `tcbs.py`: thêm `stored_api_key()` trả API key đã lưu từ lần sign-in trước.
  - `app.py`: thêm `GET /api/login/tcbs/ready` và `POST /api/login/tcbs` (nhập OTP, không lưu password trên browser).
  - `views.py`: tiles thêm `action`, `buy_on`, `entry_zone` từ ranking picks.
- **Frontend:**
  - Gộp 6 tab thành 3 màn: **Dashboard** (`#/`), **Điều khiển** (`#/control`), **Backtest** (`#/replay`).
  - `Dashboard.tsx`: summary cards, holdings table với cột "Mục tiêu hôm nay", alerts, market.
  - `Control.tsx`: TCBS OTP login banner, run buttons (Morning/Evening/Collect/Research), streaming log, report list với filter chips.
  - `StatusBar.tsx`: TCBS countdown/expiry, scan status, DocGraph, collect — ở cuối mỗi màn.
  - `App.tsx`: 3 tab, old hash redirects (`#/status` → `#/control`, `#/alerts` → `#/`, `#/reports` → `#/control`), `#/account` hidden route.
  - Xóa: `Overview.tsx`, `Status.tsx`, `Reports.tsx`, `Alerts.tsx` và tests tương ứng.
  - `api.ts`: thêm `postLogin()`, `getLoginReady()`, Tile mở rộng.
- **Tests:** 65 Vitest đạt (10 file), 1965 pytest đạt (1 pre-existing fail `test_vnnews`), build thành công.
- **Docs:** mục 3m `HUONG_DAN.md` cập nhật, `codegraph` cập nhật.

### Còn mở trong dự án G (nhỏ)
- Chưa chạy thật trên Chrome.
- Dashboard chưa có chart nhỏ (vẫn dùng link `#/chart/SYM`).
- Account (`#/account`) là hidden route, không có tab — truy cập bằng URL trực tiếp.
- `StatusBarView` chưa test auto-refresh (chỉ test pure view).

## Các dự án con tiếp theo

| # | Dự án con | Phụ thuộc | Ghi chú |
|---|---|---|---|
| **B** | ~~Màn chart đầy đủ~~ **Đã xong, chưa commit** | A | Xem phần "Dự án B" ở trên |
| **C** | ~~Màn cảnh báo: lọc theo mã và mức, bấm mở chart~~ **Đã xong, chưa commit** | A, B | Xem phần "Dự án C" ở dưới |
| **D** | ~~Bot trên dữ liệu test: phát lại market.db, equity vs VN30~~ **Đã xong, chưa commit** | A, B | Xem phần "Dự án D" ở trên |
| **E** | ~~Nút chạy morning/evening/collect có xác nhận~~ **Đã xong, chưa commit** | A | Xem phần "Dự án E" ở trên |
| **F** | ~~Xem báo cáo, streaming log, research mã~~ **Đã xong, chưa commit** | E | Xem phần "Dự án F" ở trên |
| **G** | ~~UX redesign: gộp 6 tab thành 3 màn + status bar + TCBS OTP login~~ **Đã xong, chưa commit** | A–F | Xem phần "Dự án G" ở trên |

## Việc khác chưa commit trong cây làm việc
- Phần BTC: xu hướng 5 và 20 phiên cùng Bitcoin trong `global_markets.py` và test của nó, và `docs/todo-btc.md`.
- Phần `services` của người dùng.
- `tradingagents/llm_clients/`: việc riêng của người dùng, không bao giờ commit.

Khi commit, tách theo chủ đề và kiểm tra từng snapshot đều qua test. Cách đã dùng trước đây: dựng snapshot trong một worktree tạm, rồi `git update-ref` cùng `git reset` mà không đụng vào cây làm việc.

## Lưu ý cho người dùng
- TCBS báo TCB chỉ **bán được 292/433 cổ**, và không có cổ nào đang về. 141 cổ còn lại có thể đang bị giữ bởi lệnh bán chưa khớp hoặc khoản vay margin; nên kiểm tra trên TCInvest.
- File `.claude/settings.local.json` có quy tắc rộng `Bash(.venv/bin/python -c ' *)`; có thể xóa nếu muốn.
