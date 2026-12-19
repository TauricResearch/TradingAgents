# Báo cáo t322: chạy TradingAgents trên Raspberry Pi 4

Workflow: không có bước QC review riêng và không có Tester riêng được ghi nhận trong báo cáo này. Mọi kết quả dưới đây lấy từ git log, mã trên nhánh và đầu ra test mới nhất.

## 1. Đã làm gì (theo tiêu chí chấp nhận)

- **AC-1 (CI)**: `.github/workflows/ci.yml` chạy cả khi push lên `vn-market`; vẫn giữ `main`, mẫu tag và `pull_request`. Test: `tests/test_ci_workflow.py`.
- **AC-2…AC-6 (cấu hình, `AccessVerifier`, `ui_public_settings`)**:
  - `tradingagents/default_config.py` thêm ba biến `TRADINGAGENTS_UI_ALLOWED_HOSTS`, `TRADINGAGENTS_CF_ACCESS_TEAM` và `TRADINGAGENTS_CF_ACCESS_AUD`.
  - `.env.example` có ba dòng chú thích tương ứng.
  - `tradingagents/ui/cf_access.py` có `ui_public_settings`, báo lỗi tiếng Việt nêu tên biến thiếu.
- **AC-19…AC-22 (`AccessVerifier`)**:
  - Chỉ nhận RS256 và kiểm `aud`, `iss`, `exp`.
  - Khóa được lưu tạm 1 giờ.
  - `kid` lạ thì lấy lại khóa đúng một lần.
  - Mọi ngoại lệ đều trả `False`.
  - Module này không import fastapi.
- **AC-7…AC-18 (giao diện)**:
  - `create_app` nhận `public_hosts` và `access`.
  - Tên miền công khai mà không có `access` thì ném lỗi.
  - Với tên miền công khai, mọi đường dẫn thiếu hoặc sai JWT đều trả 403 `{"error": "cloudflare access required"}`.
  - Host `127.0.0.1` và `localhost` không bị kiểm.
  - Host được chuẩn hóa chữ thường và bỏ cổng.
  - `tradingagents ui` gọi `ui_public_settings` trước khi chạy, thoát mã 1 nếu cấu hình thiếu, và vẫn bind `127.0.0.1`.
  - Test: `tests/test_ui_cf_access.py`, `tests/test_ui_cf_access_app.py`.
- **AC-23…AC-41 (`deploy/pi/deploy.sh`)**:
  - Có `flock`, bỏ qua khi một routine đang chạy, và bỏ qua khi không có commit mới.
  - Deploy theo detached HEAD, cài lại bằng pip, build `ui/` khi cần.
  - Kiểm import và `--help`, restart rồi kiểm `is-active`.
  - Gửi tin Telegram tiếng Việt, đọc token từ môi trường hoặc `.env`.
  - Ghi `deploy.log`.
  - Khi lỗi thì quay về commit cũ, ghi SHA vào danh sách `deploy.bad`, báo lỗi. Quay về hỏng thì thoát mã khác 0.
  - Xử lý các ca force-push.
  - Không dùng `git clean`, mode 100755.
  - Test: `tests/test_pi_deploy.py`.
- **AC-42…AC-48 (systemd và README)**:
  - `deploy/pi/systemd/` có 6 service và 4 timer.
  - `deploy/pi/README.md` bằng tiếng Việt, gồm các mục cài đặt, TCBS, rsync từ Mac, tắt trên Mac, Cloudflare Tunnel, Cloudflare Access, bật unit, xem log, quay về tay và đổi đường dẫn.
  - Test: `tests/test_pi_units.py`.
- **AC-49, AC-50**: các stream đều chạy bộ test và `ruff` theo kế hoạch. Chi tiết xem mục Test.

## 2. Test

Lệnh: `.venv/bin/python -m pytest -q`

Kết quả mới nhất: **2227 passed, 2 skipped, 1 deselected, 24 warnings** (142,64 s).

- Skip 1: `tests/test_bedrock_provider.py` thiếu `langchain_aws`. Không liên quan task này.
- Skip 2: `tests/test_pi_deploy.py:251` do máy không có `flock` (macOS).
- Các cảnh báo là `RuntimeWarning` về tên model không nằm trong danh sách đã biết. Không liên quan task này.
- Các test âm của Cloudflare Access (thiếu hoặc sai JWT trả 403) không bị skip hay xfail.

## 3. Rủi ro còn lại

- Chưa chạy `ruff check .` trong lượt báo cáo này. Đầu ra test mới nhất không chứa kết quả `ruff`.
- Không có QC review riêng và không có Tester riêng được ghi nhận. Chưa có lượt đọc độc lập nào cho phần ranh giới truy cập.
- `deploy.sh` chỉ được kiểm bằng lệnh giả (`systemctl`, `pip`, `curl`, `flock`...). Chưa chạy trên Raspberry Pi thật. Test `flock` thật bị skip trên macOS, nên cần chạy trên máy Linux.
- Chưa kiểm với Cloudflare thật: lấy khóa từ `https://<team>.cloudflareaccess.com/cdn-cgi/access/certs`, định dạng JWT thật, Tunnel và Access policy.
- Phần việc làm tay thuộc mục 7–11 của thiết kế không thuộc task này và chưa làm. Đó là cài Pi, đăng nhập TCBS, chép dữ liệu, tắt trên Mac, cấu hình Tunnel và Access, bật unit. README chỉ hướng dẫn các bước đó.
- Các unit giả định repo nằm ở `~/TradingAgents`. Nếu đặt chỗ khác thì phải sửa đường dẫn như README mô tả.
- Pi chỉ phân tích và xuất báo cáo. Task này không thêm chức năng đặt lệnh.

## 4. Ở đâu

Nhánh tích hợp: `office/t322/main`. Chưa gộp gì vào nhánh gốc `vn-market` và chưa push gì.
