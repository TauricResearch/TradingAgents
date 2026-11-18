# Todo: tích hợp BTC

Mục tiêu trước mắt là nghiên cứu và đo trên tài khoản ảo. Tài liệu này không bao gồm đặt lệnh thật.

**Điều kiện bắt đầu từ giai đoạn 2:** đã có 2–3 tháng kết quả tài khoản ảo cổ phiếu so với ETF VN30 (tính từ 03/11/2026), để không phải đánh giá hai hệ thống chưa kiểm chứng cùng lúc.

## Đã có
- [x] BTC trong bảng thị trường thế giới của `morning` và `rank`, kèm thay đổi 5 và 20 phiên (`global_markets.py`).
- [x] Pipeline phân tích một mã chạy được với `BTC-USD`: giá Yahoo, Reddit, StockTwits. Mới thử một lần, ngày 07/11/2026, lúc tin tức Yahoo và Polymarket đang lỗi.

## Giai đoạn 0: Quyết định trước khi viết code
- [ ] Kiểm chứng quy định hiện hành về crypto cho cá nhân tại Việt Nam và sàn nào được phép.
- [ ] Chọn sàn hoặc nguồn dữ liệu chính. Sàn này quyết định nến, phí và thiết kế về sau.
- [ ] Chọn vai trò của BTC: chỉ phân tích theo yêu cầu, hay thêm một tài khoản ảo riêng.
- [ ] Chốt giờ cắt nến ngày. Đề xuất 00:00 UTC, tức 07:00 giờ Hà Nội.

## Giai đoạn 1: Sửa dữ liệu của pipeline phân tích
- [ ] **Chỉ dùng nến đã đóng.** Một lượt chạy dated D chỉ được đọc nến đã kết thúc trước giờ cắt. Lỗi đã thấy: "giá đóng cửa" 75.761 lấy từ nến 07/11 chưa kết thúc. Xem `rank.closed_bars` và `dataflows/vendors/yahoo/ohlcv.py`.
- [ ] **Cảnh báo khi thiếu nến.** Yahoo không có nến BTC ngày 06/11/2026. Báo cáo phải nêu khoảng trống này, kể cả trong `yahoo/snapshot.py`. Với mã 24/7, mỗi ngày phải có một nến.
- [ ] **Ghi rõ số phiên là số ngày** trong prompt và báo cáo, vì SMA-200 của BTC là 200 ngày lịch.
- [ ] **Không giả định vị thế.** Khi không có danh mục, báo cáo không được viết "bán một nửa vị thế hiện có" hay tự đặt tỷ trọng 10%. Xem `get_portfolio_context_from_state` trong `agents/context.py`.
- [ ] Chạy lại `BTC-USD` khi Yahoo và Polymarket hoạt động, rồi đánh giá chất lượng phần tin tức.

Xong giai đoạn này khi: có test cho nến chưa đóng và nến thiếu, và một lượt chạy thật không còn các lỗi trên.

## Giai đoạn 2: Thêm dữ liệu riêng của crypto
- [ ] Nến từ sàn đã chọn, kèm một nguồn dự phòng để đối chiếu. Thêm vendor trong `dataflows/vendors/` và khai báo trong `dataflows/router.py`.
- [ ] Tin crypto không phụ thuộc Yahoo.
- [ ] Dòng tiền ETF BTC.
- [ ] Funding rate, open interest và thanh lý.
- [ ] On-chain cơ bản, chỉ giữ chỉ số nào chứng minh được có ích.
- [ ] Đảm bảo point-in-time cho từng nguồn: chỉ đọc số liệu đã công bố trước ngày chạy.
- [ ] Nguồn lỗi thì routine vẫn chạy tiếp và báo rõ phần thiếu.

Xong giai đoạn này khi: mỗi nguồn có fake trong test, và báo cáo BTC không còn phải ghi "không có dữ liệu dòng tiền".

## Giai đoạn 3: Tài khoản ảo crypto
Làm riêng với tài khoản cổ phiếu. Không dùng lại luật HOSE trong `paper.py` và `guard.py`: lô 100, bước giá, biên độ ±7%, T+2, phiên ATO/ATC.

- [ ] Luật giao dịch của sàn: khối lượng lẻ tối thiểu, bước giá, phí maker/taker.
- [ ] Mô hình khớp lệnh theo nến 1 phút, có trượt giá và phí.
- [ ] Bộ giới hạn riêng trong `guard`: tỷ trọng BTC tối đa, lỗ tối đa theo ngày và theo tuần, không đòn bẩy.
- [ ] Lịch chạy 24/7. Đồng thời xác định rõ cuối tuần xử lý thế nào, vì hiện bạn chạy routine bằng tay và không có ai theo dõi khi giá biến động lúc đêm.
- [ ] Thước đo: so với mua và giữ BTC, trừ phí, kèm mức sụt giảm lớn nhất.
- [ ] Lưu bản ghi bằng `write_json`, có `schema_version`; warehouse dựng lại được từ bản ghi.

Xong giai đoạn này khi: chạy một lần thật trên `results_dir` tạm, và đã cập nhật `HUONG_DAN.md`.

## Giai đoạn 4: Đánh giá
- [ ] Chạy tài khoản ảo tối thiểu 2–3 tháng.
- [ ] Quyết định giữ, sửa hay bỏ dựa trên kết quả sau phí so với mua và giữ.

## Chưa làm
- Đặt lệnh thật, đòn bẩy, phái sinh.
- Altcoin.
- Dùng BTC để điều chỉnh trực tiếp tỷ trọng cổ phiếu, khi chưa có kiểm chứng rằng tín hiệu này có ích.
