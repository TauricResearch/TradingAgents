# Hướng dẫn sử dụng TradingAgents cho thị trường Việt Nam

Tài liệu này liệt kê mọi lệnh đã có sau khi bổ sung TCBS, vnstock, báo chí Việt Nam, F319, World Bank, hợp đồng tương lai VN30, danh mục thật, sàng lọc VN30 và xuất PDF. Mọi lệnh chạy trong thư mục dự án sau khi kích hoạt môi trường ảo.

```bash
cd /Users/nhatminhphan/Desktop/Code/TradingAgents
source .venv/bin/activate
```

Nếu chưa có môi trường ảo:

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
uv pip install --python .venv/bin/python --extra-index-url https://vnstocks.com/api/packages vnstock vnstock_quant
```

`vnstock_quant` (tuỳ chọn) tính chỉ báo kỹ thuật và chỉ số tài chính cho mã Việt Nam trên dữ liệu đã tải. Cấp Community tính 10 chỉ báo (SMA, EMA, RSI, MACD, Bollinger, ATR...) và 10 chỉ số (P/E, P/B, EPS, BVPS, ROE, ROA, biên gộp, biên ròng, thanh toán hiện thời, nợ/vốn chủ), chung 30 lượt/ngày. Chỉ báo hay chỉ số ngoài cấp, hết lượt, hoặc chưa cài thì tự tính như cũ (stockstats, công thức nội bộ). Lệnh `screen`/`screen-backtest` không dùng nó để khỏi tiêu hết lượt.

---

## 1. Cấu hình một lần

### File `.env`

Nằm ở gốc dự án, không bị commit. Các dòng quan trọng:

| Biến | Để làm gì | Lấy ở đâu |
|---|---|---|
| `ANTHROPIC_API_KEY` | Chạy Claude qua API key | console.anthropic.com, tài khoản Console có nạp tiền |
| `TRADINGAGENTS_LLM_PROVIDER` | `anthropic`, `claude` (đăng nhập), `chatgpt`, `openai`, `google`, ... | |
| `TRADINGAGENTS_DEEP_THINK_LLM` / `TRADINGAGENTS_QUICK_THINK_LLM` | Model cho tầng sâu (manager) và tầng nhanh (analyst) | ví dụ `claude-opus-5-5` và `claude-sonnet-5-5` |
| `TRADINGAGENTS_ANTHROPIC_EFFORT` | `low`, `medium`, `high` | |
| `TCBS_API_KEY` | Key TCBS để `login tcbs` chỉ hỏi OTP | Tạo trên TCInvest |
| `VNSTOCK_API_KEY` | Báo cáo tài chính Việt Nam | vnstocks.com, tài khoản Community miễn phí, key ở `/account#api-key` |
| `FRED_API_KEY` | Vĩ mô Mỹ và toàn cầu | fred.stlouisfed.org, miễn phí |
| `SEC_EDGAR_USER_AGENT` | Email liên hệ khi đọc báo cáo công ty Mỹ | tự điền |
| `TRADINGAGENTS_OUTPUT_LANGUAGE` | `Vietnamese` để báo cáo tiếng Việt | |
| `TRADINGAGENTS_MAX_DEBATE_ROUNDS` / `TRADINGAGENTS_MAX_RISK_ROUNDS` | Số vòng tranh luận, 1 là rẻ nhất | |

Đặt đủ các biến `TRADINGAGENTS_*` ở trên thì mọi lệnh chạy không hỏi gì.

### Đăng nhập

```bash
tradingagents login tcbs        # API key từ .env, hỏi Smart OTP từ app TCInvest; JWT sống ~24 giờ
tradingagents login claude      # đăng nhập Anthropic qua Anthropic CLI (brew install anthropics/tap/ant); tính phí tổ chức Console
tradingagents login chatgpt     # dùng gói ChatGPT Plus/Pro qua trình duyệt
tradingagents logout tcbs|claude|chatgpt
```

Token TCBS hết hạn mỗi ngày, khi lệnh báo "Not signed in to TCBS" thì đăng nhập lại.

---

## 2. Tra cứu nhanh

### Danh sách mã theo rổ

```bash
tradingagents tickers                 # VN30, bảng giá trong phiên
tradingagents tickers HOSE            # HOSE, VN30, HNX, HNX30, UPCOM, VN100, VN50, MIDCAP, ...
tradingagents tickers VN30 --plain    # mỗi dòng một mã dạng FPT.VN, để đưa vào script
```

Cần đăng nhập TCBS.

### Danh mục thật từ TCBS

```bash
tradingagents portfolio                   # cổ phiếu, giá vốn, giá trị, lãi lỗ, tiền mặt, tài khoản phái sinh
tradingagents portfolio --ticker TCB.VN   # thêm dòng: mã này có đang cầm không
```

---

## 3. Sàng lọc VN30 trước khi phân tích sâu

Không tốn token. Mỗi mã nhận hai điểm là thứ hạng phần trăm trong rổ: **ngắn hạn** (động lượng 20 và 60 ngày, vị trí so với MA50 và MA200, dải RSI, khối lượng, khối ngoại trong phiên) và **dài hạn** (P/E, P/B, ROE, tăng trưởng lợi nhuận và doanh thu). Mã thiếu dữ liệu không được xếp hạng.

```bash
tradingagents screen VN30 --top 10                 # bảng gộp, cache theo ngày
tradingagents screen VN30 --horizon short          # xếp theo động lượng
tradingagents screen VN30 --horizon long           # xếp theo định giá và tăng trưởng
tradingagents screen VN30 --as-of 2026-06-30       # chấm như ngày đó có thể thấy
tradingagents screen VN30 --refresh                # đọc lại, bỏ cache hôm nay
tradingagents screen VN30 --deep 3 --portfolio tcbs    # rồi phân tích sâu 3 mã đầu, lưu HTML và PDF
```

Lưu ý: backtest 34 ngày từ 1/2025 cho thấy trọng số hiện tại chưa có sức dự báo rõ. Dùng `screen` như danh sách rút gọn, không dùng như tín hiệu mua.

### Kiểm chứng tầng sàng lọc

```bash
tradingagents screen-backtest VN30 --start 2025-01-01 --every 20 --top 5 --csv picks.csv
```

Xếp hạng tại mỗi ngày trong lưới, đo lợi nhuận 20 và 60 phiên sau của top và bottom so với ETF VN30 và trung bình rổ. Dữ liệu tải một lần và cache theo ngày. Khung dài hạn chỉ chấm được khoảng một năm trở lại do vnstock Community chỉ cho 8 quý.

---

## 3b. Xếp hạng top 10 VN30 bằng hội đồng agent

Khác `screen` (chỉ chấm điểm bằng số), `rank` cho các mã cạnh tranh nhau qua các tầng:

1. **Sàng lọc** bằng số liệu (như `screen`).
2. **Bối cảnh**: analyst vĩ mô và analyst ngành viết một lần cho cả rổ.
3. **Thẻ mã** cho cả 30 mã: luận điểm, điểm mạnh, rủi ro, chất xúc tác, và nhãn Ứng viên / Theo dõi / Loại. Mỗi thẻ đọc cả các lần nhận định trước của mã đó.
4. **Phân tích sâu** (tuỳ chọn `--deep N`): analyst và tranh luận Bull/Bear tới Research Manager cho N mã đầu danh sách rút gọn.
5. **Hội đồng**: người ủng hộ tăng trưởng, người ủng hộ giá trị, người phản biện danh mục (giới hạn ngành, rủi ro trùng nhau, mã đang cầm), và trọng tài ở ranh giới hạng 10.
6. **CIO** chốt top 10 với tỷ trọng, vùng mua, cắt lỗ; thêm 5 mã dự bị, các mã bị loại, tỷ trọng theo ngành và thay đổi so với lần trước.

```bash
tradingagents rank VN30 --portfolio tcbs                 # top 10, danh sách rút gọn 15 mã
tradingagents rank VN30 --deep 5 --portfolio tcbs        # thêm phân tích sâu cho 5 mã đầu
tradingagents rank VN30 --top 8 --max-sector 30          # top 8, mỗi ngành tối đa 30%
tradingagents rank VN30 --as-of 2026-06-30 --no-context  # xếp hạng như ngày đó có thể làm
tradingagents rank VN30 --open                           # chạy xong mở luôn báo cáo HTML, không hỏi
```

Chi phí: không có `--deep` khoảng 2–3 lượt phân tích một mã; mỗi mã `--deep` thêm khoảng 60% một lượt.

Báo cáo mở đầu bằng quyết định của CIO (top 10), rồi tới tranh luận của hội đồng, thẻ từng mã và bối cảnh thị trường. Bản HTML để xem ở `~/.tradingagents/logs/reports/VN30_<thời gian>/complete_report.html` (lệnh in ra đường dẫn khi chạy xong); bản `.md` ở `~/.tradingagents/final_reports/VN30_<ngày>_<giờ>.md` cho DocGraph index; bản JSON ở `~/.tradingagents/logs/rankings/`. Sau khoảng 20 phiên, lần chạy `rank` kế tiếp tự chấm lần xếp hạng cũ (lợi nhuận top 10 so với cả rổ và ETF VN30), rút bài học, và đưa vào hội đồng.

---

## 4. Phân tích sâu một mã

```bash
tradingagents                                                        # menu tương tác
tradingagents --ticker TCB.VN --date 2026-10-26                      # không hỏi gì nếu .env đủ
tradingagents --ticker TCB.VN --date 2026-10-26 --portfolio tcbs     # agent biết vị thế và tiền mặt thật
tradingagents --ticker TCB.VN --date 2026-10-26 --analysts market,news,fundamentals   # bỏ Sentiment
tradingagents --ticker VN30F1M --date 2026-10-26                     # hợp đồng tương lai VN30, tự nhận diện
tradingagents --ticker NVDA --date 2026-10-24                        # cổ phiếu Mỹ vẫn chạy như cũ
```

Cờ thường dùng:

| Cờ | Ý nghĩa |
|---|---|
| `--ticker` | Mã. Việt Nam ghi `FPT.VN`; `FPT` trần cũng được khi TCBS đã đăng nhập |
| `--date` | Ngày phân tích, YYYY-MM-DD. Ngày quá khứ sẽ tự ẩn dữ liệu chưa công bố lúc đó |
| `--analysts` | `market,social,news,fundamentals`; `social` là Sentiment Analyst |
| `--portfolio` | `tcbs` hoặc file JSON `{"cash":..., "currency":"VND", "positions":[{"ticker":"TCB","quantity":276,"average_price":34379}]}` |
| `--save/--no-save`, `--show/--no-show` | Lưu báo cáo, hiện báo cáo cuối run |
| `--html/--no-html`, `--pdf/--no-pdf` | Trang HTML và bản PDF (PDF in từ HTML bằng Chrome hoặc WeasyPrint) |
| `--checkpoint` | Lưu tiến độ để chạy tiếp nếu gián đoạn |

Hợp đồng tương lai: `VN30F1M`, `VN30F2M` (tháng gần, tháng kế), `VN30F1Q`, `VN30F2Q` (quý), hoặc `VN30F2611`. Rating Sell nghĩa là short.

### Báo cáo được lưu ở đâu

`~/.tradingagents/results/reports/<MÃ>_<thời gian>/`:

- `complete_report.md`, `complete_report.html`, `complete_report.pdf`
- từng mục trong thư mục con theo analyst

Mọi lượt chạy (kể cả khi không chọn lưu, và backtest) đều ghi báo cáo cuối dạng `.md` vào một thư mục phẳng `~/.tradingagents/final_reports/`, tên `<MÃ>_<YYYY-MM-DD>_<HH-MM-SS>.md` theo lúc tạo (ví dụ `TCX.VN_2026-10-29_10-13-02.md`). File HTML và PDF chỉ nằm ở thư mục báo cáo ở trên để xem. Chỉ thêm, không ghi đè hay xoá. Đổi chỗ bằng `TRADINGAGENTS_FINAL_REPORTS_DIR`.

Lượt phân tích sau của cùng mã đọc lại thư mục này:

- **Lịch sử nhận định**: 5 ngày phân tích gần nhất trước ngày đang phân tích (mỗi ngày lấy báo cáo mới nhất), gồm rating, tóm tắt của Portfolio Manager, và khi đã chấm thì lợi nhuận thực tế cùng bài học từ memory log. Đọc thẳng từ file, không cần DocGraph. Bull, Bear, Trader, ba Risk Analyst, Research Manager và Portfolio Manager đều nhận, và được yêu cầu nói rõ hôm nay khác lần trước ở đâu.
- **Đoạn liên quan** từ DocGraph (cần `TRADINGAGENTS_DOCGRAPH_URL` và watcher trỏ vào thư mục này): Bull, Bear, Research Manager và Portfolio Manager nhận thêm.

Chỉ báo cáo có ngày phân tích trước ngày đang phân tích mới được đọc, nên backtest không thấy dữ liệu tương lai.

Mục **V. Portfolio Manager Decision** là kết luận cuối cùng. Rating theo thang Strong Buy, Overweight, Hold, Underweight, Strong Sell.

---

## 5. Backtest pipeline agent

```bash
tradingagents backtest FPT.VN,TCB.VN --start 2026-09-01 --end 2026-10-20 --every 7
tradingagents backtest VN30F1M --start 2026-09-01 --end 2026-10-20 --asset-type futures
tradingagents backtest FPT.VN --start ... --end ... --run-id <id>    # chạy tiếp lưới dở
```

Mỗi ô là một lượt phân tích đầy đủ, tốn token. Kết quả chấm sau 5 phiên so với ETF VN30, ghi vào memory log `~/.tradingagents/memory/trading_memory.md` và được Portfolio Manager đọc ở các lần sau. Với mã Việt Nam, tin tức và diễn đàn chỉ có vài ngày gần nhất nên backtest lùi xa thiếu hai analyst.

---

## 6. Nguồn dữ liệu theo loại

| Dữ liệu | Mã Việt Nam | Mã Mỹ |
|---|---|---|
| Giá, chỉ báo | TCBS, rồi vnstock, rồi Yahoo; chỉ báo do vnstock_quant tính nếu có cài, không thì stockstats | Yahoo |
| Quote trong phiên, room ngoại | TCBS | |
| Báo cáo tài chính, P/E, P/B, EPS, ROE | vnstock (cần `VNSTOCK_API_KEY`); chỉ số do vnstock_quant tính (không có thì tự tính) từ báo cáo đã nộp, số cổ phiếu và giá TCBS, kèm số Yahoo để đối chiếu | SEC EDGAR, rồi Yahoo |
| Tin doanh nghiệp | Trang tin theo mã của CafeF (bài báo và công bố thông tin, lùi được vài tháng), rồi RSS CafeF, Vietstock, VnEconomy, VnExpress, Thanh Niên, Tuổi Trẻ | Yahoo |
| Tin toàn cầu | Yahoo | Yahoo |
| Tâm lý nhà đầu tư | Diễn đàn F319 (newf319.com) | StockTwits, Reddit |
| Vĩ mô | World Bank (`vn_cpi`, `vn_gdp_growth`, `vn_lending_rate`, ...) và FRED | FRED |
| Thị trường dự đoán | Polymarket, chỉ khi ngày phân tích là hôm nay | |

---

## 7. Lỗi hay gặp

| Thông báo | Nguyên nhân và cách xử lý |
|---|---|
| `Not signed in to TCBS` | Token hết hạn, chạy `tradingagents login tcbs` |
| `không thuộc quyền của cấp Khách` / `Cộng đồng` | vnstock thiếu key hoặc tính năng thuộc hạng Sponsor; điền `VNSTOCK_API_KEY` |
| `FRED_API_KEY environment variable is not set` | Điền key FRED vào `.env` |
| Polymarket bị chặn | Ngày phân tích trong quá khứ; chạy với ngày hôm nay |
| StockTwits HTTPError, Reddit refused | Nguồn Mỹ không có mã Việt Nam và bị chặn mạng; mã `.VN` đã tự dùng F319 |
| `PDF report not written` | Cài Google Chrome hoặc `pip install weasyprint` |
| `no score: too few factors` trong `screen` | Mã thiếu dữ liệu giá hoặc báo cáo; không phải lỗi |

---

## 8. Kiểm tra mã nguồn

```bash
.venv/bin/python -m pytest -q          # toàn bộ test, không cần mạng
uvx ruff check .                       # lint
```
