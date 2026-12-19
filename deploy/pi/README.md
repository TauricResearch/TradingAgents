# Chạy TradingAgents trên Raspberry Pi 4

Pi chạy 24/7: bot Telegram, giao diện web (`tradingagents ui`) và các routine morning/evening/rank-watch theo lịch.
Pi chỉ phân tích và xuất báo cáo, **không đặt lệnh**. Mỗi 5 phút Pi tự kéo commit mới của `vn-market`, cài lại,
khởi động lại; nếu hỏng thì quay về commit trước và báo Telegram.

Các unit systemd giả định repo nằm ở `~/TradingAgents` (xem mục "Đổi đường dẫn").

## Cài đặt

1. Cài Raspberry Pi OS 64-bit lên SSD USB (không dùng thẻ SD) và bật SSH.
2. Cài gói và Node 22:

   ```bash
   sudo apt update
   sudo apt install git python3-venv chromium
   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
   sudo apt install nodejs
   ```

3. Cài `cloudflared` (gói `.deb` arm64 từ trang phát hành của Cloudflare).
4. Clone repo và tạo venv:

   ```bash
   git clone <url-repo> ~/TradingAgents
   cd ~/TradingAgents
   git checkout vn-market
   python3 -m venv .venv
   .venv/bin/pip install -e ".[ui]"
   (cd ui && npm ci && npm run build)
   ```

   Extra `ui` (fastapi/uvicorn) và bản build của `ui/` (Node 22) phải có trước khi bật unit, nếu không
   `tradingagents ui` thoát lỗi và `tradingagents-ui.service` chạy lại liên tục. Lần `pip install -e .` của deploy
   về sau giữ nguyên các extra đã cài.

5. Chép `.env` vào `~/TradingAgents/.env` (khoá API, token Telegram, ...). Không commit file này.

## Đăng nhập TCBS

Đăng nhập TCBS một lần trên Pi (chạy lệnh đăng nhập của `tradingagents`, cần `chromium`) để lưu phiên;
làm lại khi phiên hết hạn.

## Chép dữ liệu từ Mac

Trên Mac, chép dữ liệu sang Pi, bỏ thư mục `cache/`:

```bash
rsync -av --exclude 'cache/' ~/.tradingagents/ pi@<ten-pi>:~/.tradingagents/
```

## Tắt trên Mac

Để Mac và Pi không chạy trùng:

```bash
tradingagents down
```

Rồi tắt các lịch (launchd/cron) của morning, evening, rank-watch trên Mac.

## Cloudflare Tunnel

```bash
cloudflared tunnel login
cloudflared tunnel create tradingagents
cloudflared tunnel route dns tradingagents ta.example.com
```

Cấu hình `~/.cloudflared/config.yml` để chuyển `ta.example.com` về `http://127.0.0.1:8700`, rồi chạy
`sudo cloudflared service install`. Server giao diện chỉ nghe trên `127.0.0.1`; chỉ tunnel mới ra ngoài được.

## Cloudflare Access

1. Trong Zero Trust, tạo Access application cho `ta.example.com`.
2. Policy: **Allow** chỉ đúng email của bạn; không thêm quy tắc nào khác.
3. Chép team name và AUD tag của application vào `.env`:

   ```
   TRADINGAGENTS_UI_ALLOWED_HOSTS=ta.example.com
   TRADINGAGENTS_CF_ACCESS_TEAM=<ten-team>
   TRADINGAGENTS_CF_ACCESS_AUD=<aud-tag>
   ```

Với tên miền công khai, app kiểm JWT của Access; thiếu hoặc sai JWT sẽ bị trả 403.

## Bật unit

```bash
loginctl enable-linger $USER
mkdir -p ~/.config/systemd/user
cp ~/TradingAgents/deploy/pi/systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now tradingagents-telegram.service tradingagents-ui.service \
  tradingagents-deploy.timer tradingagents-morning.timer tradingagents-evening.timer \
  tradingagents-rank-watch.timer
```

## Xem log

```bash
journalctl --user -u tradingagents-telegram -f
journalctl --user -u tradingagents-ui -f
journalctl --user -u tradingagents-deploy
systemctl --user list-timers
```

Log của deploy còn nằm trong file `deploy.log`.

## Quay về commit trước bằng tay

Trước hết dừng timer deploy, nếu không trong vòng 5 phút nó sẽ đưa HEAD về lại `origin/vn-market`
(hoặc thêm SHA hỏng vào `deploy.bad` để deploy bỏ qua nó):

```bash
systemctl --user disable --now tradingagents-deploy.timer
cd ~/TradingAgents
git checkout <sha-truoc>
.venv/bin/pip install -e .
systemctl --user restart tradingagents-telegram tradingagents-ui
```

Commit hỏng được ghi vào `deploy.bad` để không thử lại. Muốn thử lại một commit, xoá dòng SHA của nó khỏi
`deploy.bad`.

## Đổi đường dẫn

Nếu repo không ở `~/TradingAgents`, sửa mọi `%h/TradingAgents` trong các file `.service` (đã chép vào
`~/.config/systemd/user/`) thành đường dẫn mới, ví dụ:

```bash
sed -i 's#%h/TradingAgents#%h/code/TradingAgents#g' ~/.config/systemd/user/tradingagents-*.service
systemctl --user daemon-reload
```
