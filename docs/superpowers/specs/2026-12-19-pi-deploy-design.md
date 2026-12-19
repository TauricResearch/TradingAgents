# Triển khai TradingAgents lên Raspberry Pi 4 với deploy tự động — thiết kế

Ngày: 2026-12-19. Trạng thái: chờ duyệt. Thay đổi an ninh (mục 4–5) cần người dùng duyệt rõ.

## Mục đích và lý do
Hiện TradingAgents chạy trên Mac của người dùng, các routine chạy tay. Người dùng muốn nó chạy thường trực trên một
Raspberry Pi 4 (Linux), và khi Office làm xong một việc thì chỉ cần đẩy code lên git là Pi tự lấy về, cài lại, khởi động lại.
Pi **chỉ phân tích và xuất báo cáo, không đặt lệnh**.

## Mục tiêu
- Pi **thay hẳn Mac**: dữ liệu `~/.tradingagents` chép từ Mac sang một lần; bot và các lịch chạy trên Mac tắt.
- Pi chạy 24/7 giao diện web (`tradingagents ui`), mở được từ bất cứ đâu qua tên miền của người dùng trên Cloudflare,
  **chỉ người dùng** vào được (Cloudflare Access).
- Pi chạy liên tục bot Telegram (`tradingagents telegram`) và chạy theo lịch, các ngày thứ Hai đến thứ Sáu:
  `tradingagents morning` (trước phiên), `tradingagents evening` (sau khi đóng cửa), `tradingagents rank-watch` (sau khi đóng cửa).
- Code đi theo đường: Office mở PR vào nhánh `vn-market` trên repo `MasonPhan2110/TradingAgents` → CI xanh → merge → Pi tự
  deploy trong vòng 5 phút.
- Deploy hỏng (cài lỗi, kiểm tra nhanh lỗi) thì Pi quay về commit đang chạy trước đó và báo qua Telegram.

## Không làm (non-goals)
- Không chạy DocGraph trên Pi. Chỉ giữ `TRADINGAGENTS_DOCGRAPH_URL` trong `.env` của Pi để sau này trỏ sang máy chạy DocGraph.
- Không dùng Docker trên Pi (cài thẳng venv + systemd).
- Không dùng self-hosted runner của GitHub Actions (repo public).
- Không đưa Crawl lên Pi (Crawl chỉ chạy trên macOS).
- Không tự động `rank`, `scan`, `collect`, `backtest`: vẫn chạy tay khi cần.

## Điều phải tránh (anti-goals)
- Pi đặt được lệnh thật. (Code hiện không có chức năng đặt lệnh thật; `KILL` chỉ chặn tài khoản paper nên **không** tạo `KILL`.)
- Giao diện mở ra internet mà không qua Cloudflare Access: giao diện không có đăng nhập, lại có nút chạy lệnh (tốn token)
  và đăng nhập TCBS.
- Deploy làm mất `~/.tradingagents` (journal, DB, báo cáo, token TCBS) hoặc `.env`.
- Code chưa qua CI chạy trên Pi.
- Office đẩy nhánh hay mở PR lên repo gốc `TauricResearch/TradingAgents`.

## Ràng buộc
- Repo `MasonPhan2110/TradingAgents` là **public**; `.env` đã nằm trong `.gitignore`.
- Office chỉ push và mở PR qua remote tên `origin` (`docs/features/repo.md` của Office). Hiện `origin` của repo trên Mac là repo
  gốc TauricResearch, `fork` mới là repo của người dùng.
- Nhánh `vn-market` trên Mac đang đi trước `fork/vn-market` 94 commit.
- CI (`.github/workflows/ci.yml`) chỉ chạy khi push lên `main`/tag và khi có PR.
- Python trên Pi: `requires-python >= 3.11`; Raspberry Pi OS 64-bit (bookworm) có sẵn 3.11.
- Chặn lệnh có sẵn: file `<results_dir>/KILL` hoặc `risk_kill_switch` (`tradingagents/guard.py`).
- Giờ giao dịch HOSE: 9:00–15:00 (giờ Việt Nam).
- Giao diện (`tradingagents/ui/app.py`) chỉ nghe `127.0.0.1:8700` và `TrustedHostMiddleware` chỉ nhận `127.0.0.1`/`localhost`.
  Trang build từ `ui/` bằng npm (vite 8, cần Node ≥ 20.19), chưa commit bản build.
- Người dùng đã có tài khoản Cloudflare và một tên miền.

## Các cách đã cân nhắc
- **A. Pi tự kéo theo lịch (systemd timer 5 phút) — đã chọn.** Không mở cổng vào Pi, không cài runner, script ngắn.
  Chỉ code đã qua CI vào `vn-market` nhờ branch protection.
- B. Self-hosted runner trên Pi: GitHub khuyến cáo không dùng cho repo public (PR lạ chạy code trên Pi có `.env`). Loại.
- C. Build image arm64 trên GitHub + Watchtower: build giả lập chậm, Dockerfile thiếu Chromium/`ui/`, nặng nhất. Loại.

## Thiết kế
### Thay đổi trong repo TradingAgents (làm qua Office)
1. **CI**: thêm `vn-market` vào `on.push.branches` của `.github/workflows/ci.yml`. PR vào `vn-market` đã kích hoạt CI sẵn.
2. **`deploy/pi/deploy.sh`** (bash, `set -euo pipefail`), được timer gọi mỗi 5 phút:
   - Khoá bằng `flock` để hai lượt không chồng nhau.
   - `git fetch origin vn-market`; nếu `origin/vn-market` trùng commit đang chạy thì thoát.
   - Ghi commit cũ; `git checkout --detach <commit mới>`; `.venv/bin/pip install -e .`; kiểm tra nhanh:
     `.venv/bin/python -c "import tradingagents, cli.main"` và `.venv/bin/tradingagents --help`.
   - Nếu `ui/` đổi giữa hai commit: `npm ci && npm run build` trong `ui/`.
   - Không deploy (thoát, đợi lượt sau) khi `tradingagents-morning`, `-evening` hoặc `-rank-watch` đang chạy.
   - `systemctl --user restart tradingagents-telegram.service tradingagents-ui.service`; đợi 10 giây; cả hai phải `is-active`.
   - Bước nào lỗi: checkout lại commit cũ, cài/build lại, khởi động lại, ghi commit hỏng vào `~/.tradingagents/run/deploy.bad`
     và **bỏ qua commit đó** ở các lượt sau cho tới khi `origin/vn-market` sang commit khác; gửi tin Telegram tới mọi người trong
     `TELEGRAM_ALLOWED_USERS` (bot token `TELEGRAM_BOT_TOKEN`) nêu commit hỏng và bước hỏng. Thành công cũng gửi một tin ngắn.
   - Ghi log vào `~/.tradingagents/run/deploy.log`.
3. **Unit systemd (user)** trong `deploy/pi/systemd/`:
   - `tradingagents-telegram.service`: `tradingagents telegram`, `Restart=on-failure`, đọc `.env` bằng `EnvironmentFile`.
   - `tradingagents-ui.service`: `tradingagents ui --port 8700`, `Restart=always`.
   - `tradingagents-deploy.service` + `.timer` (mỗi 5 phút).
   - `tradingagents-morning`, `-evening`, `-rank-watch` (`.service` + `.timer`), thứ Hai–thứ Sáu, theo giờ Việt Nam:
     morning 08:15, evening 15:20, rank-watch 15:40, múi giờ `Asia/Ho_Chi_Minh` ghi rõ trong `OnCalendar`. Tham số mặc định như
     khi chạy tay. Timer dùng `Persistent=false` (không chạy bù khi Pi tắt).
4. **Cho giao diện nhận tên miền công khai**: khóa cấu hình mới `ui_allowed_hosts` (biến `TRADINGAGENTS_UI_ALLOWED_HOSTS`,
   danh sách tên miền, phân cách dấu phẩy) được **thêm vào** `127.0.0.1`/`localhost` của `TrustedHostMiddleware`. Không đặt → như cũ.
   Server vẫn chỉ nghe `127.0.0.1`.
5. **Kiểm tra Cloudflare Access ngay trong app** (lớp bảo vệ thứ hai, phòng khi policy Access bị cấu hình sai): khi Host của
   request là một tên trong `ui_allowed_hosts`, request phải có header `Cf-Access-Jwt-Assertion` hợp lệ: chữ ký đúng theo khóa
   công khai của team (`https://<team>.cloudflareaccess.com/cdn-cgi/access/certs`, lưu tạm), `aud` đúng AUD tag của ứng dụng
   Access, chưa hết hạn. Sai hoặc thiếu → 403. Cấu hình: `TRADINGAGENTS_CF_ACCESS_TEAM`, `TRADINGAGENTS_CF_ACCESS_AUD`; đặt
   `ui_allowed_hosts` mà thiếu hai biến này thì `tradingagents ui` không khởi động và báo lỗi rõ. Request tới `127.0.0.1`/`localhost`
   không bị kiểm (như cũ).
6. **`deploy/pi/README.md`** (tiếng Việt): cài Raspberry Pi OS 64-bit; dữ liệu trên SSD USB; `apt install git python3-venv
   chromium`; Node 22 (NodeSource); `cloudflared`; clone repo; tạo venv; chép `.env` (không commit); `tradingagents login tcbs` (Smart OTP, làm lại khi hết hạn —
   `tradingagents status` báo ngày hết hạn); chép `~/.tradingagents` từ Mac bằng `rsync` (bỏ `cache/`) rồi `tradingagents down` trên Mac và tắt lịch chạy trên Mac;
   Cloudflare: tạo tunnel trỏ `https://<tên miền>` → `http://localhost:8700`, chạy `cloudflared` bằng systemd, tạo ứng dụng
   Access cho tên miền với policy chỉ cho email của người dùng, chép team và AUD tag vào `.env`; `loginctl enable-linger`; cài và bật unit; cách xem log; cách quay về
   commit trước bằng tay.

### Việc làm tay một lần (không thuộc code; người dùng làm, hoặc Claude làm khi được duyệt từng bước)
7. Quét lịch sử 94 commit chưa push tìm secret, token, số tài khoản TCBS, dữ liệu cá nhân **trước** khi push lên repo public.
8. Trên Mac: đổi tên remote `origin` → `upstream`, `fork` → `origin`; push `vn-market` lên `origin`.
9. GitHub: branch protection cho `vn-market`: yêu cầu PR và yêu cầu các job CI xanh, theo đúng tên job hiển thị (mỗi phiên bản
    Python một tên, ví dụ `tests (py3.11)`).
10. Office: bật **Tạo PR trên GitHub** cho dự án TradingAgents (chỉ sau bước 8).
11. Dựng Pi và Cloudflare theo `deploy/pi/README.md`.

## Tiêu chí chấp nhận
- `deploy.sh` chạy hai lần liền không có commit mới: lần hai thoát ngay, không cài, không khởi động lại.
- Có commit mới hợp lệ: checkout đúng commit đó, cài, kiểm tra nhanh, khởi động lại bot, gửi tin thành công.
- Commit mới làm hỏng import: Pi trở về commit cũ, bot chạy bản cũ, có tin báo lỗi nêu commit hỏng.
- Hai lượt chạy cùng lúc: lượt thứ hai thoát vì khoá.
- Sau mọi lượt deploy, `~/.tradingagents` (trừ log deploy và `deploy.bad`) và `.env` không đổi.
- Commit đã đánh dấu hỏng: các lượt sau bỏ qua, không gửi thêm tin; có commit mới hơn thì thử lại.
- Một routine đang chạy: deploy không làm gì lượt đó.
- Bot hoặc giao diện không `is-active` sau 10 giây: quay về commit cũ.
- `ui_allowed_hosts` không đặt: giao diện cư xử y như trước (test cũ xanh).
- Host là tên miền công khai: thiếu JWT → 403; JWT sai chữ ký / sai `aud` / hết hạn → 403; JWT đúng → 200.
- Host lạ (không thuộc danh sách) → 400 như trước.
- Đặt `ui_allowed_hosts` mà thiếu team/AUD: `tradingagents ui` thoát với lỗi rõ.
- CI chạy khi push lên `vn-market`.
- Script có test tự động (bats hoặc pytest gọi bash) dựng một repo git tạm và `systemctl`/`pip`/gửi Telegram giả.

## Để lại cho người làm
- Cách giả `systemctl`, `pip` và gửi Telegram trong test.
- Thư viện kiểm JWT (ưu tiên thứ đã có trong phụ thuộc, ví dụ `cryptography`; thêm `PyJWT` vào extra `ui` nếu cần).
- Nội dung chi tiết README.
