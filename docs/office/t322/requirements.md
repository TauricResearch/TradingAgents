# t322: Chạy TradingAgents trên Raspberry Pi 4 với deploy tự động và Cloudflare Access

UI: no

## 1. Goal

Cho TradingAgents chạy thường trực trên một Raspberry Pi 4 thay cho Mac: bot Telegram, giao diện web và các routine
morning/evening/rank-watch chạy bằng systemd (user), và Pi tự kéo commit mới của nhánh `vn-market` mỗi 5 phút, cài lại,
khởi động lại, quay về bản cũ và báo Telegram khi hỏng. Giao diện mở được qua tên miền công khai trên Cloudflare Tunnel,
và app tự kiểm JWT Cloudflare Access cho tên miền đó (lớp bảo vệ thứ hai). Pi chỉ phân tích và xuất báo cáo, không đặt lệnh.

Ràng buộc gốc: `docs/superpowers/specs/2026-12-19-pi-deploy-design.md` (mục 1–6 và "Tiêu chí chấp nhận") và
`docs/superpowers/plans/2026-12-19-pi-deploy.md` (Global Constraints, Review Focus, interface của 4 task).

`UI: no` vì thay đổi không có màn hình mới: giao diện web chỉ được thêm một lớp kiểm truy cập phía server (403 JSON),
không đổi trang hay thành phần nào người dùng thấy.

## 2. Scope

### Có trong phạm vi

1. **CI**: thêm `vn-market` vào `on.push.branches` của `.github/workflows/ci.yml`.
2. **Giao diện nhận tên miền công khai + kiểm Cloudflare Access**: `tradingagents/ui/cf_access.py` (mới, `AccessVerifier`),
   `tradingagents/ui/app.py` (`create_app` thêm `public_hosts`, `access`), `cli/main.py` (lệnh `ui`,
   `ui_public_settings`), `tradingagents/default_config.py` (ba biến môi trường mới), `.env.example`, `pyproject.toml`
   (extra `ui` thêm `PyJWT[crypto]` nếu dùng PyJWT).
3. **Script deploy** `deploy/pi/deploy.sh` (bash, thực thi được).
4. **Unit systemd (user)** trong `deploy/pi/systemd/` và **hướng dẫn** `deploy/pi/README.md` (tiếng Việt).
5. Test tự động cho cả 4 phần: `tests/test_ci_workflow.py`, `tests/test_ui_cf_access.py`, `tests/test_pi_deploy.py`,
   `tests/test_pi_units.py`.

### Ngoài phạm vi

- Mục 7–11 của spec (quét secret trong lịch sử, đổi tên remote, push, branch protection, bật PR trên Office, dựng Pi và
  Cloudflare thật): việc làm tay, không làm trong task này.
- Không Docker, không self-hosted runner, không DocGraph trên Pi, không Crawl trên Pi.
- Không tự động `rank`, `scan`, `collect`, `backtest`.
- Không tạo file `KILL`; không thêm chức năng đặt lệnh nào.
- Server giao diện không nghe địa chỉ nào khác `127.0.0.1`; không thêm đăng nhập riêng cho giao diện.
- Không đổi trang React trong `ui/` và không commit bản build.

## 3. Acceptance criteria

### CI

- **AC-1** `.github/workflows/ci.yml`: `on.push.branches` chứa `vn-market`, vẫn chứa `main` và mẫu tag
  `'v[0-9]+.[0-9]+.[0-9]+'`; `on.pull_request` vẫn còn. Các job hiện có (`test`, `smoke-install`, `lint`) không đổi.

### Cấu hình

- **AC-2** `_ENV_OVERRIDES` trong `tradingagents/default_config.py` ánh xạ `TRADINGAGENTS_UI_ALLOWED_HOSTS` →
  `ui_allowed_hosts`, `TRADINGAGENTS_CF_ACCESS_TEAM` → `cf_access_team`, `TRADINGAGENTS_CF_ACCESS_AUD` → `cf_access_aud`.
  Không đặt các biến: config dựng ra có ba khóa này với giá trị rỗng (`None` hoặc `""`), mọi khóa khác không đổi.
- **AC-3** `.env.example` có ba biến trên, mỗi biến ở dạng chú thích (`#TRADINGAGENTS_...=`) kèm dòng giải thích tiếng
  Việt, không có giá trị thật.

### `ui_public_settings`

- **AC-4** `ui_public_settings(config)` với `ui_allowed_hosts` không đặt / rỗng / chỉ khoảng trắng và dấu phẩy → trả
  `((), None)`.
- **AC-5** `ui_allowed_hosts = " TA.Example.com , b.example.org,"`, có team và aud → trả
  `(("ta.example.com", "b.example.org"), <AccessVerifier>)`: tách theo dấu phẩy, bỏ khoảng trắng, bỏ phần tử rỗng, chữ thường.
- **AC-6** Có `ui_allowed_hosts` mà thiếu `cf_access_aud` → ném lỗi có thông báo tiếng Việt chứa chuỗi
  `TRADINGAGENTS_CF_ACCESS_AUD`; thiếu `cf_access_team` → thông báo chứa `TRADINGAGENTS_CF_ACCESS_TEAM`; thiếu cả hai →
  thông báo chứa cả hai tên.
- **AC-7** Lệnh `tradingagents ui` khi AC-6 xảy ra: in lỗi rõ (tiếng Việt, nêu tên biến thiếu) và thoát mã khác 0,
  **không** khởi động uvicorn và không khởi động ScanLoop.
- **AC-8** Lệnh `tradingagents ui` khi cấu hình hợp lệ truyền `public_hosts` và `access` vào `create_app`; uvicorn vẫn
  chạy với `host="127.0.0.1"`. Khi không đặt `ui_allowed_hosts`: `create_app` nhận `public_hosts=()` và `access=None`
  (hành vi như trước).

### `create_app` và middleware

- **AC-9** `create_app` không có `public_hosts` (mặc định `()`): mọi test có sẵn trong `tests/test_ui_app.py` và các
  `tests/test_ui_*.py` khác vẫn xanh không cần sửa; Host `evil.example` → 400.
- **AC-10** `public_hosts=("ta.example.com",)`: `TrustedHostMiddleware` nhận `127.0.0.1`, `localhost` và
  `ta.example.com`; Host không thuộc ba tên đó (ví dụ `evil.example`) → 400 như trước, có hoặc không có JWT.
- **AC-11** Host `ta.example.com`, không có header `Cf-Access-Jwt-Assertion` → 403, thân JSON
  `{"error": "cloudflare access required"}`.
- **AC-12** Host `ta.example.com`, JWT hợp lệ (RS256, ký bằng khóa có trong bộ khóa của team, `aud` chứa AUD đã cấu
  hình, `iss` = `https://<team>.cloudflareaccess.com`, `exp` trong tương lai) → `GET /api/overview` trả 200.
- **AC-13** Host `ta.example.com` và JWT **sai** ở đúng một điểm → 403 với thân như AC-11, cho từng trường hợp:
  (a) chữ ký bằng khóa khác; (b) `aud` là AUD khác; (c) `exp` đã qua; (d) `iss` của team khác; (e) chuỗi không phải
  JWT (ví dụ `abc`); (f) header rỗng; (g) `alg` không phải RS256 (ví dụ `none` hoặc `HS256`); (h) `kid` không có trong
  bộ khóa kể cả sau khi lấy lại.
- **AC-14** Host `ta.example.com` khi lấy khóa công khai lỗi (hàm lấy khóa ném ngoại lệ mạng hoặc trả dữ liệu sai
  định dạng) → 403, không phải 500; cùng lúc đó Host `127.0.0.1` vẫn 200.
- **AC-15** Khi có `public_hosts`, request Host `127.0.0.1` hoặc `localhost` không có header → 200 (không bị kiểm).
- **AC-16** Host `TA.Example.com:443` (chữ hoa, có cổng) được coi là `ta.example.com`: không JWT → 403, JWT đúng → 200.
- **AC-17** Kiểm JWT áp dụng cho mọi đường dẫn khi Host là tên miền công khai, gồm `/api/*`, luồng sự kiện SSE, các
  route POST chạy lệnh/đăng nhập và file tĩnh của trang (ví dụ `/`): thiếu JWT → 403 ở mỗi loại.
- **AC-18** Tên miền công khai được cấu hình mà `access` là `None` → `create_app` ném lỗi (không bao giờ phục vụ tên miền
  công khai mà không kiểm).

### `AccessVerifier`

- **AC-19** `AccessVerifier(team, aud, fetch_keys=None, now=time.time).verify(token) -> bool`; mặc định lấy khóa từ
  `https://<team>.cloudflareaccess.com/cdn-cgi/access/certs` (trường `keys`, dạng JWK). `verify(None)` → `False`.
- **AC-20** Khóa được lưu tạm 1 giờ: hai lần `verify` cách nhau dưới 3600 giây (theo `now` giả) gọi `fetch_keys` một
  lần; sau 3600 giây gọi lại.
- **AC-21** Gặp `kid` không có trong khóa đã lưu: gọi lại `fetch_keys` đúng một lần trong lần `verify` đó; khóa mới có
  `kid` → `True`; vẫn không có → `False`.
- **AC-22** Mọi ngoại lệ bên trong `verify` (mạng, JSON, định dạng khóa, giải mã) → `False`, không lan ra ngoài.

### Script deploy `deploy/pi/deploy.sh`

Các tiêu chí dưới chạy trong test pytest gọi `bash deploy/pi/deploy.sh` với một repo bare tạm làm remote, một clone làm
`TA_DIR`, `HOME`/`TA_STATE_DIR` tạm, và thư mục lệnh giả đặt đầu `PATH` (`systemctl`, `pip`, `python`, `npm`, `curl`,
cùng `.venv/bin/pip`, `.venv/bin/python`, `.venv/bin/tradingagents` giả trong `TA_DIR`) ghi lời gọi ra file.
`TA_SETTLE_SECONDS=0` được phép trong test.

- **AC-23** Biến đọc được và mặc định: `TA_DIR` (thư mục repo chứa script), `TA_STATE_DIR` (`$HOME/.tradingagents/run`),
  `TA_REMOTE` (`origin`), `TA_BRANCH` (`vn-market`), `TA_SETTLE_SECONDS` (10). Script dùng `set -euo pipefail`.
- **AC-24** Không có commit mới (`<remote>/<branch>` trùng HEAD): không gọi `pip`, không gọi `systemctl --user restart`,
  không gửi tin, thoát 0. Chạy hai lần liền không có commit mới: lần hai cũng vậy.
- **AC-25** Có commit mới hợp lệ: HEAD = commit đó ở trạng thái detached; đã gọi `.venv/bin/pip install -e .`,
  `.venv/bin/python -c "import tradingagents, cli.main"`, `.venv/bin/tradingagents --help`,
  `systemctl --user restart tradingagents-telegram.service tradingagents-ui.service`, rồi `systemctl --user is-active`
  cho cả hai unit; gửi một tin thành công (tiếng Việt, nêu commit) bằng `curl` tới
  `https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/sendMessage` cho **từng** id trong `TELEGRAM_ALLOWED_USERS`
  (phân cách dấu phẩy); thoát 0.
- **AC-26** Commit mới có file đổi trong `ui/` so với commit đang chạy → gọi `npm ci` rồi `npm run build` với thư mục
  làm việc là `ui/`; không có file nào trong `ui/` đổi → không gọi `npm`.
- **AC-27** Kiểm import lỗi (python giả thoát khác 0) với commit mới: HEAD trở về commit cũ; `pip install -e .` được gọi
  lại sau khi checkout commit cũ; restart được gọi lại; `$TA_STATE_DIR/deploy.bad` chứa SHA đầy đủ của commit mới; gửi
  tin lỗi (tiếng Việt) nêu SHA (ít nhất 7 ký tự đầu) và tên bước hỏng; thoát 0.
- **AC-28** Lỗi ở bước bất kỳ khác (`pip install`, `tradingagents --help`, `npm ci`/`npm run build`, restart) cũng quay về
  như AC-27, tin lỗi nêu đúng bước đó.
- **AC-29** Sau restart, `is-active` trả khác `active` cho `tradingagents-ui.service` (hoặc telegram) → quay về như AC-27.
  Script chờ `TA_SETTLE_SECONDS` giây sau restart rồi mới kiểm.
- **AC-30** Lượt sau khi `<remote>/<branch>` vẫn là commit đã ghi trong `deploy.bad`: không checkout, không cài, không
  restart, **không gửi tin**, thoát 0.
- **AC-31** Có commit mới hơn (không có trong `deploy.bad`) → được thử deploy bình thường.
- **AC-32** `deploy.bad` ghi X; remote sang Y (deploy được), rồi force-push về X → X vẫn bị bỏ qua (không deploy, không
  gửi tin); Y không bị coi là hỏng. (`deploy.bad` giữ mọi SHA đã hỏng, không chỉ SHA gần nhất.)
- **AC-33** Remote bị force-push về một commit cũ hơn HEAD (không có trong `deploy.bad`) → deploy tới đúng commit đó
  (HEAD = commit đó), không kẹt.
- **AC-34** Một trong `tradingagents-morning.service`, `tradingagents-evening.service`,
  `tradingagents-rank-watch.service` đang `active` (theo `systemctl --user is-active` giả) và có commit mới → không
  checkout, không cài, không restart, không gửi tin, thoát 0; HEAD không đổi. Lượt sau khi routine đã xong thì deploy.
- **AC-35** Khóa `flock` trên file khóa trong `TA_STATE_DIR` đang bị tiến trình khác giữ → script thoát 0 ngay, không gọi
  `git fetch`, `pip`, `systemctl restart`.
- **AC-36** `TELEGRAM_BOT_TOKEN` không đặt (hoặc `TELEGRAM_ALLOWED_USERS` rỗng) → deploy vẫn chạy đủ bước như AC-25,
  không gọi `curl`, `deploy.log` có dòng nói không gửi được tin; thoát 0. `curl` lỗi khi gửi tin cũng không làm deploy
  hỏng hay quay về.
- **AC-37** Script đọc `TELEGRAM_BOT_TOKEN`/`TELEGRAM_ALLOWED_USERS` từ môi trường hoặc từ `$TA_DIR/.env` khi môi trường
  không có.
- **AC-38** Mọi lượt có việc ghi log kèm thời điểm vào `$TA_STATE_DIR/deploy.log`.
- **AC-39** Sau mọi trường hợp AC-24…AC-36: các file mẫu trong thư mục dữ liệu (`$HOME/.tradingagents`, trừ
  `run/deploy.log`, `run/deploy.bad` và file khóa) và `$TA_DIR/.env` giữ nguyên nội dung; script không xoá file chưa
  được git theo dõi trong `TA_DIR` (không `git clean`).
- **AC-40** Quay về cũng hỏng (ví dụ `pip install` lỗi cả với commit cũ) → script thoát mã khác 0, vẫn ghi
  `deploy.bad` và cố gửi tin lỗi.
- **AC-41** `deploy.sh` có quyền thực thi trong git (mode 100755).

### Unit systemd và README

- **AC-42** `deploy/pi/systemd/tradingagents-telegram.service`: `ExecStart` chạy `tradingagents telegram` (từ
  `.venv/bin` của repo), `Restart=on-failure`.
- **AC-43** `tradingagents-ui.service`: `ExecStart` chạy `tradingagents ui --port 8700`, `Restart=always`.
- **AC-44** Mọi `.service` (`telegram`, `ui`, `deploy`, `morning`, `evening`, `rank-watch`) có `WorkingDirectory=` và
  `EnvironmentFile=` trỏ `.env` của repo, dùng `%h` (giả định repo ở `%h/TradingAgents`).
- **AC-45** `tradingagents-deploy.service` chạy `deploy/pi/deploy.sh`; `tradingagents-deploy.timer` có
  `OnUnitActiveSec=5min` và `OnBootSec=`.
- **AC-46** Timer routine có `OnCalendar` đúng: morning `Mon..Fri *-*-* 08:15:00 Asia/Ho_Chi_Minh`, evening
  `Mon..Fri *-*-* 15:20:00 Asia/Ho_Chi_Minh`, rank-watch `Mon..Fri *-*-* 15:40:00 Asia/Ho_Chi_Minh`; service tương ứng
  chạy `tradingagents morning` / `evening` / `rank-watch` không thêm tham số.
- **AC-47** Mọi `.timer` (deploy, morning, evening, rank-watch) có `Persistent=false`.
- **AC-48** `deploy/pi/README.md` (tiếng Việt) có các mục, kiểm được bằng tiêu đề: cài đặt (Raspberry Pi OS 64-bit, SSD
  USB, `apt install git python3-venv chromium`, Node 22, `cloudflared`, clone, venv, chép `.env`), đăng nhập TCBS,
  chép dữ liệu từ Mac (`rsync`, bỏ `cache/`), tắt trên Mac (`tradingagents down`, tắt lịch), Cloudflare Tunnel,
  Cloudflare Access (policy chỉ email người dùng, chép team và AUD vào `.env`), bật unit (`loginctl enable-linger`),
  xem log, quay về commit trước bằng tay; và cách đổi đường dẫn nếu repo không ở `~/TradingAgents`.

### Toàn bộ

- **AC-49** `pytest -q` toàn bộ xanh và `ruff check .` sạch.
- **AC-50** Không có file `KILL` nào được tạo; không có `Dockerfile`/compose mới.

## 4. Notes for the team

- **Ngôn ngữ / công cụ**: Python ≥ 3.11, FastAPI/Starlette, Typer (CLI ở `cli/main.py`), pytest (`pytest -q`), ruff
  (`ruff check .`, cấu hình strict trong `pyproject.toml`). Bash cho script; không có `bats` và `shellcheck` trên máy này,
  nên test script bằng pytest gọi `bash` (dùng `subprocess`, repo git tạm trong `tmp_path`). Test bash cần `git` và
  `flock`; `flock` không có sẵn trên macOS — test nào cần `flock` thật phải `pytest.skip` khi thiếu, hoặc script cho phép
  thay `flock` qua PATH. CI chạy trên ubuntu nên có `flock`.
- **Test UI bị skip khi thiếu fastapi**: `tests/test_ui_app.py` dùng `pytest.importorskip("fastapi")`, và CI chỉ cài
  `.[dev]` (không có `fastapi`/`httpx`). Test mới cho `create_app`/middleware cũng importorskip như vậy; riêng
  `AccessVerifier` và `ui_public_settings` nên test được mà không cần fastapi (đặt trong `tradingagents/ui/cf_access.py`
  không import fastapi), để test âm của ranh giới truy cập chạy cả trên CI. Nếu dùng PyJWT thì nó phải import được khi
  chạy test (thêm vào extra `dev` hoặc importorskip có chủ đích; ưu tiên dùng `cryptography` đã có trong `dependencies`).
- **An ninh (không nới)**: AC-11…AC-18 là ranh giới truy cập. Không bỏ, không đánh dấu skip/xfail test âm. Chỉ chấp nhận
  RS256; không tin `alg` trong header token; kiểm `aud`, `iss`, `exp`, chữ ký. Lỗi lấy khóa → 403, không 500. So khớp Host
  bỏ cổng và chữ thường. Không bao giờ đổi `HOST = "127.0.0.1"` trong `tradingagents/ui/app.py`.
- **Code hiện có**: `create_app(config, basket, loop, now, dist, allowed_hosts=("127.0.0.1","localhost"), replay, runner)`
  ở `tradingagents/ui/app.py:126` gắn `TrustedHostMiddleware`; thêm `public_hosts`/`access` làm tham số từ khóa có mặc định
  để mọi nơi gọi cũ không đổi. Lệnh `ui` ở `cli/main.py:1227` in lỗi bằng `console.print("[red]...[/red]")` rồi
  `raise typer.Exit(code=1)` — làm theo kiểu đó; kiểm `ui_public_settings` trước khi khởi động `ScanLoop`.
- **Cấu hình**: biến môi trường vào `_ENV_OVERRIDES` (`tradingagents/default_config.py`), giá trị mặc định thêm vào dict
  của `build_default_config` cạnh `docgraph_url`. `.env.example` dùng dạng chú thích như các mục hiện có (ví dụ khối
  Telegram ở cuối file).
- **Thông báo cho người dùng** (lỗi CLI, tin Telegram, README) viết tiếng Việt; code, tên hàm, comment theo kiểu hiện có
  (tiếng Anh).
- **Commit**: mỗi task một commit với thông điệp trong kế hoạch (`ci: run on pushes to vn-market`,
  `feat(ui): public hostnames behind Cloudflare Access`, `feat(deploy): pull-based deploy script for the Pi`,
  `feat(deploy): systemd units and Pi setup guide`).
- **Quyết định của BA về chỗ spec mơ hồ**: spec nói bỏ qua commit hỏng "cho tới khi `origin/vn-market` sang commit khác",
  Review Focus 4 yêu cầu X vẫn bị bỏ qua sau khi quay lại X. Hai điều này khớp nhau khi `deploy.bad` là **danh sách** SHA
  hỏng (AC-32): commit khác luôn được thử, SHA đã hỏng không bao giờ được thử lại tự động. Người dùng muốn thử lại thì xoá
  dòng trong `deploy.bad` (README nên nói).
