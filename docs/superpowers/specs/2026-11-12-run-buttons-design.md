# Dự án E: Nút chạy morning / evening / collect trên giao diện

## Mục đích

Cho phép người dùng chạy ba lệnh CLI (`morning`, `evening`, `collect`)
từ giao diện web thay vì phải mở terminal. Morning và evening gọi model
(tốn tiền) nên cần xác nhận trước khi chạy; collect chỉ thu thập dữ liệu
thị trường nên không cần xác nhận.

## Vị trí

Thêm một hàng trên **màn Trạng thái** (`#/status`), dưới các ô hiện có
(scan, TCBS, DocGraph, collect). Ba nút: **Morning**, **Evening**,
**Collect**.

## Luồng

1. Bấm nút → nếu là morning/evening, hiện dialog xác nhận: "Lệnh này gọi
   model, tốn tiền. Chạy?" với hai nút Chạy / Hủy. Nếu là collect, chạy
   ngay.
2. Khi đang chạy: nút chuyển thành "Đang chạy…" (disabled), các nút khác
   cũng disabled — chỉ cho chạy một lệnh tại một thời điểm.
3. Xong: hiện "Xong lúc HH:MM" bên cạnh nút, nút trở lại bình thường.
4. Lỗi: hiện "Lỗi: <message>" bằng màu đỏ.

## Backend

Thêm vào `app.py`:

- `POST /api/run/{command}` — `command` ∈ {morning, evening, collect}.
  Trả 409 nếu đã có lệnh đang chạy. Trả 400 nếu command không hợp lệ.
  Chạy lệnh trong background thread, trả `{ status: "started", command }`.
- `GET /api/run` — trạng thái hiện tại:
  `{ status: "idle" | "running" | "done" | "error", command, started_at,
    finished_at, error }`.

Lệnh chạy bằng cách gọi hàm Python tương ứng, **không** subprocess:
- `morning` → `daily.morning(config, basket)` (cần xem signature chính xác)
- `evening` → `daily.evening(config, basket)`
- `collect` → `collect.run(config)`

## Không làm

- Streaming log / output.
- Chạy nhiều lệnh song song.
- Chạy lệnh khác ngoài 3 lệnh trên.
- Truyền tham số cho lệnh (dùng config mặc định).

## Ràng buộc

- Code English, labels Vietnamese.
- Không đụng vào `services.py` hay phần `up`/`down`/`status` trong CLI.
- Test không gọi network; mock hàm daily/collect.
- Guard: chỉ chấp nhận 3 command cố định, không eval hay subprocess.
