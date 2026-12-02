# Hướng dẫn sử dụng TradingAgents cho thị trường Việt Nam

Tài liệu này liệt kê mọi lệnh cho thị trường Việt Nam: tra cứu, sàng lọc và xếp hạng VN30, kế hoạch giải ngân, lịch chạy hằng ngày, quét trong phiên, tài khoản giả lập, lớp rủi ro và lưu trữ dữ liệu. Công cụ chỉ đọc tài khoản và đề xuất lệnh, **không tự đặt lệnh**: bạn tự đặt lệnh trên TCInvest. Mọi lệnh chạy trong thư mục dự án sau khi kích hoạt môi trường ảo.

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

## Bật và tắt dịch vụ nền

```bash
tradingagents up              # bật DocGraph; chờ tối đa 90 giây tới khi sẵn sàng
tradingagents up --telegram   # bật cả bot Telegram
tradingagents status          # DocGraph, bot, hạn đăng nhập TCBS, ổ đĩa trống
tradingagents down            # tắt những gì `up` đã bật
```

Lần đầu, thêm vào `.env` đường dẫn tới thư mục mã nguồn DocGraph: `TRADINGAGENTS_DOCGRAPH_DIR=...` (`up` tìm môi trường Poetry đã cài DocGraph của thư mục đó và chạy `docgraph serve`).

- Hai dịch vụ này chạy độc lập với terminal, nên đóng terminal không làm chúng tắt. Khởi động lại máy thì chạy lại `up`.
- Log và pid nằm ở `~/.tradingagents/run/`.
- DocGraph không nạp sẵn mô hình xếp hạng lại (reranker) để đỡ tốn RAM, nên lần tìm kiếm đầu tiên cần tới nó sẽ chậm hơn. Muốn nạp sẵn thì đặt `DOCGRAPH_RERANK_PREWARM=true` trong shell trước khi chạy `up` (đặt trong `.env` của dự án này không có tác dụng).
- DocGraph do nơi khác bật vẫn được nhận ra và dùng tiếp, nhưng `down` không tắt nó.
- `up` không chạy `morning`, `evening` hay `collect`: các lệnh này vẫn do bạn chạy.

## Một ngày giao dịch

| Lúc | Lệnh | Để làm gì |
|---|---|---|
| Trước 9:00 | `tradingagents login tcbs` | Lấy token mới (sống 24 giờ) để không hết hạn giữa phiên |
| Trước 9:00 | `tradingagents morning VN30 --portfolio tcbs` | Thế giới, nhận định, tin qua đêm, chiến lược mã đang giữ, lệnh cần đặt; đặt lệnh cho tài khoản ảo |
| Trong phiên | `tradingagents scan VN30 --portfolio tcbs` | So giá trực tiếp với các mức của kế hoạch, báo biến động, tự lưu lệnh khớp thật |
| Sau 15:00, trước nửa đêm | `tradingagents evening VN30 --portfolio tcbs` | Chấm lại theo giá đóng cửa, khớp tài khoản ảo, cho biết có nên xếp hạng lại không |
| Sau 15:00, cùng ngày | `tradingagents collect VN30 --portfolio tcbs` | Lưu nến 1 phút và từng lệnh khớp của cả thị trường; dữ liệu từng lệnh khớp chỉ có trong ngày |
| Khi `evening` hoặc `scan` báo cần, hoặc 1–2 tuần một lần | `tradingagents rank VN30 --portfolio tcbs` | Lập lại kế hoạch (tốn chi phí model nhất) |
| Bất cứ lúc nào | `tradingagents paper status`, `tradingagents db summary` | Xem tài khoản ảo so với tài khoản thật và VN30 |

Nguyên tắc: `rank` lập kế hoạch cho vài tuần; các lần chạy hằng ngày chỉ để thực hiện và đo kết quả. Lãi/lỗ của một ngày không phải lý do để đổi kế hoạch.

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

Token TCBS sống 24 giờ tính từ lúc đăng nhập, và mỗi lần đăng nhập cần OTP. Nếu hôm qua đăng nhập lúc 14:00 thì hôm nay token hết hạn lúc 14:00, giữa phiên, nên hãy đăng nhập lại trước giờ mở cửa. Khi lệnh báo "Not signed in to TCBS" thì đăng nhập lại.

**Chỉ cần đăng nhập 1 lần:** `tradingagents login tcbs` hoặc `vnstock auth tcbs` đều được — token tự đồng bộ giữa hai bên. Không cần đăng nhập riêng cho vnstock nữa.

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
2b. **Mức giải ngân** (tắt bằng `--no-stance`): Market Strategist đọc xu hướng VN-Index và VN30 (lợi nhuận 20/60 phiên, MA50, MA200, khoảng cách tới đỉnh 1 năm, RSI, biến động) độ rộng của rổ (bao nhiêu mã trên MA50/MA200, tăng trong 20 phiên, khối ngoại mua/bán ròng), thị trường thế giới, nhận định của Vietstock trong 3 ngày và báo cáo chiến lược của công ty chứng khoán trong 30 ngày. Agent này quyết định: bao nhiêu % vốn vào cổ phiếu **ngay**, phần còn lại giữ tiền mặt và giải ngân theo **từng đợt** với điều kiện cụ thể (ví dụ "VN-Index đóng cửa trên 1.800"), và tín hiệu để **giảm tỷ trọng**.
3. **Thẻ mã** cho cả 30 mã, và cho mã đang giữ nằm ngoài rổ: luận điểm, điểm mạnh, rủi ro, chất xúc tác, và nhãn Ứng viên / Theo dõi / Loại. Mỗi thẻ đọc giá và MA50/MA200 bằng VND, các lần nhận định trước của mã đó, và khuyến nghị của công ty chứng khoán nếu có.
4. **Phân tích sâu** (tuỳ chọn `--deep N`): analyst và tranh luận Bull/Bear tới Research Manager cho N mã đầu danh sách rút gọn.
5. **Hội đồng**: người ủng hộ tăng trưởng, người ủng hộ giá trị, người phản biện danh mục (giới hạn ngành, rủi ro trùng nhau, mã đang cầm), và trọng tài ở ranh giới hạng 10. Mã đang giữ không lọt danh sách rút gọn vẫn được đưa vào kèm thẻ, để quyết định giữ hay bán dựa trên số liệu của chính nó.
6. **CIO** chốt top 10 với tỷ trọng, vùng mua, cắt lỗ; thêm 5 mã dự bị, các mã bị loại, tỷ trọng theo ngành và thay đổi so với lần trước. Danh mục được chọn theo mức giải ngân (thận trọng thì ưu tiên mã ít biến động).

Bảng kết quả của CIO:
- **Hành động**: mua mới / mua thêm / giữ, không mua thêm / bán bớt về mức này. "Giữ" và "bán bớt" không bao giờ tạo lệnh mua.
- **Khi nào**: ngay, hoặc chờ đợt nào.
- **Tỷ trọng**: tỷ lệ trong phần tiền đã giải ngân.
- **Vốn ngay** và **Đủ kế hoạch**: % tổng vốn lúc này và khi mọi đợt đã đạt. Phần giải ngân ngay chỉ chia cho các mã mua ngay; mỗi đợt chia cho các mã chờ đợt đó.

```bash
tradingagents rank VN30 --portfolio tcbs                 # top 10, danh sách rút gọn 15 mã
tradingagents rank VN30 --deep 5 --portfolio tcbs        # thêm phân tích sâu cho 5 mã đầu
tradingagents rank VN30 --top 8 --max-sector 30          # top 8, mỗi ngành tối đa 30%
tradingagents rank VN30 --as-of 2026-06-30 --no-context  # xếp hạng như ngày đó có thể làm
tradingagents rank VN30 --open                           # chạy xong mở luôn báo cáo HTML, không hỏi
tradingagents rank VN30 --no-stance                      # bỏ tầng giải ngân: danh mục chiếm 100% vốn
```

Chi phí: không có `--deep` khoảng 2–3 lượt phân tích một mã (tầng giải ngân thêm 1 lần gọi model deep); mỗi mã `--deep` thêm khoảng 60% một lượt.

Báo cáo mở đầu bằng quyết định của CIO (top 10), rồi tới tranh luận của hội đồng, thẻ từng mã và bối cảnh thị trường. Bản HTML để xem ở `~/.tradingagents/logs/reports/VN30_<thời gian>/complete_report.html` (lệnh in ra đường dẫn khi chạy xong); bản `.md` ở `~/.tradingagents/final_reports/VN30_<ngày>_<giờ>.md` cho DocGraph index; bản JSON ở `~/.tradingagents/logs/rankings/`. Sau khoảng 20 phiên, lần chạy `rank` kế tiếp tự chấm lần xếp hạng cũ (lợi nhuận top 10 so với cả rổ và ETF VN30, và lợi nhuận trên tổng vốn khi tính phần tiền mặt), rút bài học (kể cả việc giữ tiền mặt là đúng hay sai), và đưa vào hội đồng lẫn Market Strategist. Khi chấm, tiền mặt được tính lợi nhuận 0 và các đợt giải ngân sau không được mô phỏng lại.

### Trí nhớ: memory log và DocGraph

- **Thẻ mã** đọc 2 lần nhận định gần nhất của mã đó, lấy từ `final_reports`. Mỗi lần nhận định đã có kết quả thì kèm lợi nhuận và bài học từ memory log.
- **Chiến lược mã đang giữ trong `morning`** đọc các đoạn trích từ những lần phân tích trước của mã đó. `evening` và `scan --review` không đọc phần này.
- **Hội đồng và CIO** đọc thêm các đoạn trích từ những lần phân tích đầy đủ trước của mỗi mã trong danh sách rút gọn (luận điểm, rủi ro, giá mục tiêu, cắt lỗ). Các đoạn này lấy từ DocGraph bằng tìm kiếm theo ngữ nghĩa. Mã chạy `--deep` tự đọc phần này trong lần phân tích của nó.
- **Market Strategist** đọc các đoạn trích từ các báo cáo `VN30_*.md` trước (nhận định thị trường, mức giải ngân, lý do) để xem lần trước đúng hay sai.

Phần đọc từ DocGraph cần `TRADINGAGENTS_DOCGRAPH_URL` và server DocGraph đang chạy. Server tắt thì các phần này được bỏ qua, lần chạy vẫn tiếp tục.

### Theo dõi các đợt giải ngân

Mỗi đợt giải ngân và điều kiện giảm tỷ trọng có điều kiện máy kiểm tra được:
- theo chỉ số, ví dụ `VNINDEX >= 1,800.00, 2 closes in a row`, đối chiếu với giá đóng cửa từ sau ngày xếp hạng;
- theo độ rộng hoặc khối ngoại, ví dụ `listings above MA50 >= 50%, 2 evenings in a row`, đối chiếu với số liệu `evening` đã ghi.

Đợt không có điều kiện nào kiểm tra được thì hiện "tự kiểm tra". Phiên chưa đóng cửa không được tính.

```bash
tradingagents rank-watch VN30                    # đợt nào đã đạt, cách bao nhiêu %, mức giải ngân hôm nay
tradingagents rank-watch VN30 --portfolio tcbs   # thêm so với tài khoản thật và in lệnh cần đặt
tradingagents rank-watch VN30 --as-of 2026-11-05 # như ngày đó
```

Lệnh không gọi model. `morning` và `evening` đã gồm phần này.

---

## 3c. Trước phiên: `morning`

Chạy trước 9:00. Chạy trong phiên vẫn được, nhưng lệnh sẽ cảnh báo: giá là giá đang khớp, điều kiện các đợt chỉ tính phiên đã đóng cửa, và tài khoản ảo giữ lệnh đã đặt trước đó. Bản ghi đầu tiên trong ngày là mốc để `evening` đo lệnh đã thực hiện, nên hãy chạy lần đầu trước khi đặt lệnh.

```bash
tradingagents morning VN30 --portfolio tcbs            # đầy đủ
tradingagents morning VN30 --portfolio tcbs --deep 1   # phân tích đầy đủ tối đa 1 mã cần thiết
tradingagents morning VN30 --portfolio tcbs --no-news --no-holdings   # không gọi model
```

Lệnh in:
- **Thị trường thế giới** ở phiên đã đóng cửa gần nhất: S&P 500, Nasdaq, Nikkei, Hang Seng, dầu Brent, vàng, chỉ số USD, lợi suất Mỹ 10 năm, USD/VND, Bitcoin. Báo cáo ghi thay đổi so với phiên trước, 5 phiên và 20 phiên; Bitcoin giao dịch mọi ngày nên mỗi "phiên" của nó là một ngày. Các số này chỉ là bối cảnh cho cổ phiếu, hệ thống không giao dịch ngoại hối hay crypto.
- **Nhận định thị trường** từ phiên trước (Vietstock).
- **Báo cáo phân tích mới nạp** về mã đang giữ hoặc trong kế hoạch.
- **Tín hiệu cần xếp hạng lại**, nếu tối qua có.
- **Kế hoạch** và **lệnh cần đặt** trên tài khoản thật, kèm cột "Rủi ro".
- **Lệnh của tài khoản ảo** cho phiên hôm nay.
- **Tin cần đọc** của mã đang giữ và mã trong kế hoạch: một lần gọi model nhẹ, lọc tin về kết quả kinh doanh, cổ tức, phát hành thêm, pháp lý, nhân sự. `--no-news` để bỏ.
- **Chiến lược từng mã đang giữ**: một lần gọi model nhẹ, `--no-holdings` để bỏ. Gồm giá vốn, lãi/lỗ, % vốn, hành động (giữ / mua thêm / bán bớt / bán hết), mức cắt lỗ, chốt lời, vùng mua thêm, lý do và điều kiện đổi quan điểm. Kế hoạch của `rank` là mốc; chỉ đi ngược khi có thông tin mới hơn kế hoạch. Model cũng đọc các đoạn trích từ những lần phân tích trước của mã đó qua DocGraph (chỉ tài liệu có ngày trước hôm chạy), để so luận điểm và các mức giá cũ với số liệu hôm nay. Server DocGraph tắt thì phần này được bỏ qua.
- **Lịch sử vị thế** theo nhật ký buổi tối: giữ từ ngày nào, giá khi đó và hiện nay, thấp/cao nhất, lãi/lỗ.
- **Phân tích sâu**: mã chiếm từ 30% vốn, có tin mức "CAO", hoặc giá đã chạm mức cắt lỗ được gợi ý phân tích đầy đủ. `--deep N` chạy luôn cho tối đa N mã, mỗi mã tốn một lượt đầy đủ. Mã đã phân tích trong ngày thì hiện kết quả của bản đó.

---

## 3d. Trong phiên: `scan`

```bash
tradingagents scan VN30 --portfolio tcbs             # quét một lần, không gọi model
tradingagents scan VN30 --portfolio tcbs --every 5   # quét lại mỗi 5 phút tới 15:00 (Ctrl-C để dừng)
tradingagents scan VN30 --portfolio tcbs --review    # thêm đọc tin và phân tích lại mã đang giữ (gọi model nhẹ)
```

Lệnh đọc giá trực tiếp từ TCBS, so với mức cắt lỗ, chốt lời của phân tích gần nhất và vùng mua của kế hoạch, rồi báo theo 3 mức (**cần xử lý / theo dõi / thông tin**), đánh dấu **MỚI** những gì chưa báo trong ngày:
- **Mã đang giữ:** cần bán theo kế hoạch, dưới hoặc sát mức cắt lỗ, tới mức chốt lời, sát giá sàn hoặc trần, biến động từ 3%.
- **Mã cần mua:** giá trong vùng mua, hoặc đã dưới mức cắt lỗ.
- **Chỉ số:** đang vượt điều kiện một đợt hoặc ngưỡng giảm tỷ trọng, VN-Index giảm từ 1,5%.
- **Có thể cần xếp hạng lại:** chỉ số vượt ngưỡng giảm tỷ trọng, VN-Index giảm từ 3%, từ 3 mã đang giữ dưới mức cắt lỗ, hoặc giảm trên diện rộng.

**Kế hoạch không tự đổi trong phiên.** Mức cắt lỗ và điều kiện các đợt tính theo giá đóng cửa, nên trong phiên chúng chỉ là cảnh báo. Từ 14:15, cảnh báo cắt lỗ chuyển thành "cần xử lý" để kịp quyết định trước ATC. Với `--portfolio tcbs`, mỗi lần quét cũng tự lưu lệnh khớp thật. Có cảnh báo mới ở mức "cần xử lý" thì terminal kêu một tiếng.

---

## 3e. Sau phiên: `evening`

Chạy sau 15:00 và trước nửa đêm, vì sau đó TCBS tạm không trả số dư. Chạy trước 15:00 thì lệnh cảnh báo số liệu là tạm thời và chưa khớp tài khoản ảo; chạy lại sau 15:00 là được.

```bash
tradingagents evening VN30 --portfolio tcbs                  # đầy đủ
tradingagents evening VN30 --portfolio tcbs --no-holdings    # không gọi model
```

Lệnh này:
- chấm lại rổ theo giá đóng cửa (khoảng 1,5–2 phút, dòng trạng thái hiện tiến độ) và ghi **độ rộng thị trường**;
- kiểm tra kế hoạch theo giá đóng cửa;
- so tài khoản với kế hoạch: mức lệch, và lệnh trong bản `morning` đầu tiên đã thực hiện được bao nhiêu;
- khớp lệnh của **tài khoản ảo** theo nến phút của ngày;
- lưu thêm **lệnh khớp thật** nếu TCBS vẫn còn dữ liệu;
- phân tích lại từng mã đang giữ theo giá đóng cửa (`--no-holdings` để bỏ), kèm lịch sử vị thế và gợi ý phân tích sâu (`--deep N`);
- in lợi nhuận tài khoản từ ngày bắt đầu kế hoạch so với VN30 (chưa tách tiền nạp/rút);
- cho biết có **nên xếp hạng lại** không: ngưỡng giảm tỷ trọng đã chạm, từ 3 mã dưới mức cắt lỗ, độ rộng đổi chiều qua mốc 50% số mã trên MA50, hoặc kế hoạch đã quá 15 phiên.

**Báo cáo của `morning` và `evening`:**
- Trang **HTML** ở `~/.tradingagents/logs/reports/DAILY-VN30-<morning|evening>_<thời gian>/complete_report.html`. Lệnh in đường dẫn và hỏi có mở trình duyệt không; `--open` mở luôn, `--no-open` không hỏi.
- File **markdown** ở `~/.tradingagents/final_reports/DAILY-VN30-<morning|evening>_<ngày>_<giờ>.md` để DocGraph index. Tiền tố `DAILY-` giữ chúng tách khỏi các phân tích mã và các lần xếp hạng `VN30_*.md`.
- **Nhật ký** mỗi ngày ở `~/.tradingagents/logs/journal/VN30/<ngày>.json`, gồm `morning`, `evening`, `scans`, `executions`.

---

## 3f. Lớp rủi ro

**Lớp rủi ro** (`tradingagents/guard.py`) xét **mọi lệnh** trước khi đặt, cả lệnh trên tài khoản thật (`morning`, `evening`, `rank-watch --portfolio`, cột "Rủi ro") lẫn lệnh của tài khoản giả lập. Lớp này là code thuần, không dùng model. Mỗi lệnh có một trong ba kết quả: **qua**, **giảm** (còn bao nhiêu cổ), hoặc **chặn**, kèm lý do:

| Luật | Mặc định |
|---|---|
| Nút dừng khẩn cấp: có file `~/.tradingagents/logs/KILL` thì chặn mọi lệnh | tắt |
| Không dùng margin: lệnh mua bị cắt cho vừa tiền mặt sau khi trừ tiền bán (lệnh bán được xét trước) | bật |
| Một mã sau lệnh tối đa | 30% vốn |
| Một ngành sau lệnh tối đa | 45% vốn |
| Một lệnh tối đa | 20% vốn |
| Giá lệnh trong biên độ của sàn / lệch giá khớp gần nhất tối đa | ±7% / 3% |
| Lỗ trong ngày / trong 5 buổi vượt mức thì dừng mua (vẫn cho bán) | 3% / 7% |
| Chỉ bán cổ phiếu đã về tài khoản (T+2) | bật |
| Số lệnh mỗi ngày tối đa; một mã một chiều mỗi ngày | 12 |

Đổi giới hạn trong cấu hình bằng `risk_limits`, ví dụ `{"max_position_pct": 25, "daily_loss_pct": 2}`.

Bảng lệnh của `morning`, `evening`, `rank-watch --portfolio` có cột "Rủi ro" với kết quả cho từng lệnh. Công cụ không tự đặt lệnh, nên trên tài khoản thật cột này là khuyến nghị.

---

## 3g. Tài khoản giả lập

Tài khoản ảo thực hiện đúng kế hoạch theo giá thật, không đụng tới tiền thật. Mục đích là đo xem chiến lược có thực sự sinh lời sau phí, trước khi nghĩ tới tự động đặt lệnh. Dữ liệu chỉ nằm trên máy, ở `~/.tradingagents/logs/paper/VN30.json`.

```bash
tradingagents paper start --capital 10000000   # mở tài khoản ảo (--replace để làm lại từ đầu)
tradingagents paper status                     # giá trị, lợi nhuận so với VN30, sụt giảm lớn nhất, vị thế, phí
```

Sau khi mở, không cần làm gì thêm ngoài chạy `morning` và `evening`:
- **`morning`** đặt lệnh của kế hoạch qua lớp rủi ro, mỗi ngày một lần. Chạy lại trong phiên thì giữ lệnh đã đặt. Nếu lần đầu chạy trong phiên thì lệnh chỉ khớp từ phút đặt.
- **`evening`** khớp lệnh theo **nến 1 phút** của ngày, lần lượt từ phiên ATO 09:15 tới phiên ATC 14:45:
  - lô chẵn mua khớp ở phút đầu tiên giá chạm giới hạn, giá khớp là min(giá mở của phút đó, giá giới hạn); bán khớp từ giá mở ATO;
  - mỗi phút khớp tối đa **10% khối lượng** của phút đó (`paper_participation`), nên lệnh lớn có thể khớp dần hoặc chỉ **khớp một phần**;
  - **lô lẻ** (phần dưới 100 cổ) khớp riêng, không tham gia ATO/ATC, chỉ khớp khi bảng chính đã vượt giá giới hạn ít nhất `paper_odd_ticks` bước giá (mặc định 1), và luôn khớp đúng giá giới hạn;
  - không có nến phút thì dùng nến ngày theo cùng quy tắc;
  - phí 0,15% mỗi chiều, thuế bán 0,1%, T+2, lệnh không khớp hết hạn trong ngày;
  - cuối ngày tính giá trị theo giá ATC, ghi kèm VN30.
- **Cắt lỗ:** mã đóng cửa dưới mức cắt lỗ của kế hoạch thì sáng hôm sau bị bán hết.

Mô hình vẫn là ước lượng: chưa có sổ lệnh thật và khối lượng thật của bảng lô lẻ, chưa tính tác động của chính lệnh lên giá, chưa biết ngày nghỉ lễ (T+2 tính theo ngày làm việc).

---

## 3h. Lệnh khớp thật và hiệu chỉnh lô lẻ

TCBS chỉ giữ chi tiết khớp lệnh **trong ngày** và không công bố giờ xóa, nên cần đọc trong phiên. `scan --portfolio tcbs` đã tự làm việc này. Nếu không chạy `scan`:

```bash
tradingagents executions --capture --quiet    # đọc lệnh khớp hôm nay, gộp vào nhật ký, in một dòng
tradingagents executions --capture            # như trên, rồi hiện bảng đo
tradingagents executions                      # chỉ xem các lệnh đã lưu và bảng đo
```

- Mỗi lần đọc chỉ thêm lần khớp mới, không xóa dữ liệu đã lưu, nên chạy nhiều lần cũng không sao.
- Mỗi lần đọc ghi lại thời điểm và số bản ghi (`executions.reads` trong nhật ký). Sau vài ngày sẽ thấy TCBS xóa dữ liệu khoảng mấy giờ.
- Lệnh đo từng lần khớp lô lẻ so với nến phút của bảng chính, **tính từ lúc lệnh được đặt**: bảng chính chạm giá lúc nào, khớp trễ bao nhiêu phút (không tính giờ nghỉ trưa), đã vượt giá bao nhiêu bước. Lần khớp không có giờ đặt vẫn được liệt kê nhưng không tính vào phép đo.
- Từ 10 lần khớp lô lẻ trở lên, lệnh gợi ý giá trị `paper_odd_ticks` cho tài khoản ảo.

---

## 3i. Thu thập dữ liệu thị trường: `collect`

Lưu lại **nến 1 phút** và **từng lệnh khớp của toàn thị trường** (giờ, giá, khối lượng, mua hay bán chủ động) cho VN30 và các mã đang giữ, để sau này backtest. Dữ liệu này ẩn danh và chỉ có bảng chính, không có lô lẻ.

```bash
tradingagents collect VN30 --portfolio tcbs --backfill   # lần đầu: tải bù nến 1 phút xa nhất có thể
tradingagents collect VN30 --portfolio tcbs              # các ngày sau, một lần sau 15:00
tradingagents collect --symbols HDB,FPT                  # chỉ vài mã
tradingagents collect --status                           # xem đã lưu được gì
```

- **Phải chạy trong ngày:** TCBS chỉ giữ từng lệnh khớp của ngày hiện tại, ngày nào không lưu là mất ngày đó. Nến 1 phút thì lùi được khoảng 27 phiên, nên lỡ vài ngày thì lần chạy sau tự lấy bù. Lệnh không chạy khi phiên còn đang giao dịch.
- **Thời gian:** ước lượng khoảng 10 phút và 1.800 request một ngày cho VN30. Lần `--backfill` đầu tiên tốn thêm khoảng 900 request nữa.
- **Tốc độ:** mặc định 3 request/giây (`--rate`), dưới mức TCBS khuyên là 10. TCBS không trả lời thì đợi 5, 15, 45 giây rồi thử lại; vẫn lỗi thì dừng. Chạy lại lệnh sẽ làm tiếp từ chỗ dừng, không tải lại phần đã có.
- **Kiểm tra ngày:** dữ liệu từng lệnh khớp không có trường ngày, nên lệnh lấy ngày từ nến 1 phút và chỉ lưu khi tổng khối lượng hai bên lệch không quá 5%. Lệch nhiều hơn thì không lưu và báo "lệch khối lượng".
- **Nơi lưu:** `~/.tradingagents/data/market.db` (SQLite), gồm bảng `bars_1m`, `ticks`, `collect_runs`. Dữ liệu này **không dựng lại được** và đã nằm trong `tradingagents backup`.

---

## 3j. Dùng qua Telegram

Nhắn lệnh cho bot và nhận phân tích, báo cáo ngay trong chat.

**Cài đặt một lần:**
1. Trên Telegram, nhắn `@BotFather`, gửi `/newbot`, đặt tên, rồi lấy token.
2. Thêm vào `.env`: `TELEGRAM_BOT_TOKEN=<token>`. Đừng dán token vào chat nào khác.
3. Chạy `tradingagents telegram`, rồi nhắn cho bot một tin bất kỳ. Bot trả lời ID của bạn.
4. Thêm vào `.env`: `TELEGRAM_ALLOWED_USERS=<ID>`, tắt bot (Ctrl-C) và chạy lại.

**Chạy:** `tradingagents telegram`, để cửa sổ terminal mở. Bot chạy ngay trên máy này: máy ngủ hoặc tắt terminal thì bot ngừng trả lời. Không cần máy chủ, không mở cổng.

| Lệnh | Việc | Chi phí |
|---|---|---|
| `/scan` | Quét giá trong phiên, tự lưu lệnh khớp | Không gọi model |
| `/plan` | Kế hoạch, các đợt, lệnh cần đặt | Không gọi model |
| `/morning` | Báo cáo trước phiên, kèm file HTML | Vài lần gọi model nhẹ |
| `/evening` | Báo cáo sau 15:00, kèm file HTML | Gọi model nhẹ, khoảng 2 phút |
| `/paper`, `/summary` | Tài khoản ảo; thật, ảo, VN30 | Không gọi model |
| `/capture`, `/collect` | Lưu lệnh khớp; lưu nến và từng lệnh khớp | Không gọi model |
| `/report morning`, `evening` hoặc `rank` | Gửi lại báo cáo gần nhất | Không gọi model |
| `/analyze TCB ok` | Phân tích đầy đủ một mã | Một lượt đầy đủ |
| `/rank ok` | Lập lại kế hoạch VN30 | Nhiều nhất |

Gõ `/` trong chat để xem danh sách lệnh gợi ý; bot tự đăng ký danh sách này mỗi khi khởi động. Chọn một lệnh trong danh sách là gửi đi ngay. `/analyze` và `/rank` thiếu chữ `ok` thì bot chỉ hỏi xác nhận, không chạy; `/report` không kèm gì thì gửi báo cáo sáng.

**An toàn:**
- Bot **không có lệnh đặt lệnh giao dịch**, và chỉ nhận đúng các lệnh trên: tin nhắn thường không được đưa cho model.
- Chỉ trả lời ID trong `TELEGRAM_ALLOWED_USERS`, trong chat riêng. Người khác nhắn không nhận được gì.
- Mỗi lúc chạy một lệnh. Lệnh gửi lúc bot đang tắt bị bỏ qua khi bot khởi động, nên `/rank ok` cũ không tự chạy lại.
- Số dư và lệnh của bạn sẽ đi qua máy chủ Telegram, và chat với bot **không mã hóa đầu cuối**. Nếu lộ token, vào `@BotFather` đổi ngay bằng `/revoke`.
- Không gửi OTP cho bot. Token TCBS hết hạn thì bot báo, và bạn chạy `tradingagents login tcbs` trên máy.

---

## 3k. Báo cáo phân tích của công ty chứng khoán

Có hai cách nạp báo cáo. Nếu email có link tải (như email của TCBS), dán link vào lệnh. Nếu đã có file PDF từ trang của các công ty chứng khoán (Vietcap, SSI Research, VNDIRECT, MBS, KBSV, BSC…) hoặc từ TCInvest, bỏ file vào `~/.tradingagents/research/inbox/`.

```bash
uv pip install --python .venv/bin/python "pdfplumber>=0.11"   # một lần, để đọc PDF
tradingagents research-ingest                                 # đọc các file trong inbox
tradingagents research-ingest --url 'link1, link2'            # tải theo link rồi đọc; nhớ để link trong dấu nháy đơn
tradingagents research-ingest --reread                        # đọc lại toàn bộ archive, tốn một lần gọi model cho mỗi báo cáo
tradingagents research-ingest --reread --only MWG --only VCB  # chỉ đọc lại các file có tên chứa từ này
```

- Link theo dõi trong email được gỡ tự động để tải thẳng file gốc. Link cần đăng nhập hoặc không trả về PDF sẽ được báo trong cột "Vấn đề"; khi đó hãy tải tay rồi bỏ vào inbox.
- Mỗi báo cáo tốn một lần gọi model nhẹ để trích ra: công ty chứng khoán, ngày, từng mã với khuyến nghị và giá mục tiêu, các mã được nhắc đến nhưng không có khuyến nghị (như bảng so sánh trong báo cáo ngành), nhận định thị trường (với báo cáo chiến lược), luận điểm, rủi ro.
- Báo cáo đã đọc rồi không tốn thêm lần gọi model nào, kể cả khi đổi tên file. Nếu model lỗi giữa chừng, những báo cáo đã đọc vẫn được giữ, báo cáo lỗi nằm lại trong inbox để lần sau đọc tiếp.
- File không phải PDF, markdown hay text được báo trong cột "Vấn đề" và giữ nguyên trong inbox.
- Kết quả lưu ở `~/.tradingagents/research/reports/` (markdown, có kèm toàn văn để DocGraph index nếu bạn thêm thư mục này vào watcher) và `index.json`. File gốc được chuyển vào `archive/`.
- PDF dạng ảnh scan không có chữ thì không đọc được; file đó được giữ lại trong inbox.

`rank` dùng các báo cáo này như sau:
- thẻ mã, hội đồng và CIO thấy khuyến nghị hiện hành của từng công ty chứng khoán kèm luận điểm và rủi ro (mỗi công ty lấy báo cáo mới nhất trong 180 ngày, chỉ những báo cáo có ngày trước ngày xếp hạng; báo cáo ra đúng ngày chạy phải chờ đến hôm sau), mức đồng thuận, và giá mục tiêu trung bình so với giá hiện tại. Báo cáo không có khuyến nghị hiện là "no rating" và không được tính như một khuyến nghị;
- thẻ của một mã cũng thấy các báo cáo khác nói gì về mã đó, nếu có nhắc đến (tối đa 4 báo cáo mới nhất);
- báo cáo của TCBS về TCB và TCX được đánh dấu là không độc lập (cùng nhóm), để hội đồng không coi đó là ý kiến bên ngoài; công ty chứng khoán khác thì không bị đánh dấu;
- Market Strategist đọc tối đa 5 báo cáo chiến lược và 3 báo cáo ngành trong 30 ngày.

**Lấy báo cáo mới của TCBS:** [trang danh sách](https://www.tcbs.com.vn/thong-tin/bao-cao-phan-tich/) trả về 403 với lệnh tự động (Cloudflare) nên `evening` mặc định không quét. Có hai cách:
- Trong phiên Claude Code, nói "quét báo cáo": Claude mở trang bằng Chrome của bạn, lấy link mới rồi nạp bằng `--url`, bỏ qua báo cáo đã có.
- Tự dán link trong email vào `research-ingest --url`.

`evening --reports` vẫn thử trang một lần; nếu bị chặn, báo cáo của `evening` sẽ ghi rõ.

`morning` liệt kê các báo cáo mới nạp về mã đang giữ hoặc trong kế hoạch, kể cả báo cáo chỉ nhắc đến mã đó. Phần xem xét từng mã đang giữ cũng đọc luận điểm và rủi ro như trên.

---

## 3l. Lưu trữ dữ liệu

Dữ liệu được chia thành 3 lớp:

| Lớp | Ở đâu | Đặc điểm |
|---|---|---|
| **Gốc** (sự kiện thật) | `~/.tradingagents/logs/journal/VN30/<ngày>.json`, `logs/paper/VN30.json`, `logs/rankings/`, `research/`, `memory/`, `data/market.db`, log từng lần phân tích | Không dựng lại được, cần sao lưu. Ghi an toàn (file tạm → fsync → đổi tên, có khóa khi ghi), có `schema_version`. Chạy lại `morning`/`evening` trong ngày thì 5 lần chạy trước được giữ ở `morning_runs`/`evening_runs` |
| **Dẫn xuất** | `~/.tradingagents/data/tradingagents.db` (SQLite) | Dựng lại được từ lớp gốc. Tự cập nhật sau mỗi lần `morning`/`scan`/`evening` |
| **Trình bày và dữ liệu tạm** | `logs/reports/` (trang HTML), `cache/` | Xóa thoải mái. Bản markdown trong `final_reports/` vẫn giữ cho DocGraph |

**Kho SQLite** có các bảng `days`, `equity_daily`, `positions_daily`, `orders`, `guard_decisions`, `executions`, `paper_trades`, `holdings_reviews`, `scan_alerts`, `rankings`, `picks`, `research_calls`, `accounts`, và view `v_equity` (tài khoản thật, tài khoản ảo và VN30 tính từ lúc bắt đầu).

```bash
tradingagents db summary                                  # thật / ảo / VN30, lớp rủi ro, khớp giả lập, khớp thật
tradingagents db sql "SELECT day, account, capital FROM v_equity ORDER BY day"
tradingagents db rebuild                                  # dựng lại toàn bộ từ các file JSON
```

Có thể mở file `.db` bằng bất kỳ công cụ SQLite nào (DB Browser for SQLite, DBeaver, pandas `read_sql`).

**Dọn dẹp và sao lưu:**

```bash
tradingagents housekeeping                                # liệt kê trang HTML > 60 ngày, cache > 30 ngày
tradingagents housekeeping --yes                          # xóa chúng
tradingagents backup --dest /Volumes/USB/backup           # một file .tar.gz có ngày
```

File sao lưu gồm: nhật ký, tài khoản ảo, các lần xếp hạng, log phân tích, `final_reports`, `research`, memory log và kho SQLite. **Không** gồm token TCBS (`tcbs-auth.json`), cache, trang HTML, file khóa. Nhật ký và tài khoản ảo chứa số dư và lệnh thật của bạn: nên sao lưu ra ổ ngoài, hoặc nếu dùng cloud thì mã hóa trước.

---

## 3m. Giao diện web: `ui`

Một trang web chạy trên máy bạn, chỉ đọc, không đặt lệnh.

```bash
uv pip install --python .venv/bin/python -e ".[ui]"     # một lần
cd ui && npm install && npm run build && cd ..          # một lần, và sau mỗi lần cập nhật giao diện
tradingagents ui --open                                 # http://127.0.0.1:8700
```

Mở trang không kèm đường dẫn (hoặc đường dẫn lạ) thì vào **Văn phòng AI**.

### Khung trang

- **Sidebar** bên trái, chia nhóm: `TỔNG QUAN` gồm "Văn phòng AI" (`#/office`) và "Dashboard" (`#/`); `GIAO DỊCH` gồm "Điều khiển" (`#/control`), "Backtest" (`#/replay`), "Tài khoản" (`#/account`). Màn đang xem được tô sáng; ở trang biểu đồ mã không mục nào được tô. Màn hẹp dưới 900px thì sidebar ẩn, bấm nút ☰ ("Mở menu") để mở; chọn một mục, bấm ra ngoài, bấm ✕ hoặc Escape thì đóng.
- **Tìm trang** (ô trên thanh trên cùng): nhấn **Ctrl+K** (macOS: **⌘K**) từ bất kỳ đâu. Gõ tên trang, không cần dấu và không phân biệt hoa thường ("dieu" ra "Điều khiển"). Gõ 2–5 chữ hoặc số thì có thêm gợi ý "Chart <MÃ>" mở biểu đồ mã đó. Mũi tên lên/xuống để chọn, Enter để mở gợi ý đang chọn (mặc định là gợi ý đầu), Escape để xóa ô. Không khớp gì thì hiện "Không tìm thấy".
- **Nhãn LLM**: `LLM: <provider>` theo cấu hình; rê chuột để xem model deep và quick. Chưa đọc được thì hiện `LLM: —`. Cạnh đó là nhãn máy chủ `127.0.0.1 · trên máy này` (ẩn trên màn rất hẹp).
- **Nút giao diện**: bấm để xoay vòng **Tối → Sáng → Theo hệ thống → Tối**. Lần đầu là Tối; lựa chọn được trình duyệt nhớ lại.
- **Thanh trạng thái** ở cuối mỗi màn: TCBS (còn bao lâu / hết hạn), vòng quét, DocGraph, lần collect gần nhất.

### Văn phòng AI (`#/office`)

Một màn để biết hệ thống đang làm gì và có gì cần xử lý. Số liệu lấy từ `GET /api/office`; endpoint này **chỉ đọc**: không ghi file nào, không gọi mạng, không gọi model. Màn tự tải lại mỗi 10 giây khi tab đang hiển thị; tải lại lỗi thì giữ số cũ và báo "Số liệu có thể đã cũ". Số chưa biết hiện `—` (khác với `0`). Bấm vào một thẻ phòng (nhãn "Xem chi tiết", cả chế độ 3D và Phẳng) mở bảng chi tiết phòng: ngăn kéo bên phải từ 900px, toàn màn dưới 900px. Bảng có tên phòng, các con số của phòng và danh sách mục; mỗi mục là một liên kết (biểu đồ của một mã hoặc một báo cáo, qua liên kết sâu). Trạng thái mở nằm trong URL `#/office?room=<id>` với 8 id `market`, `strategy`, `analysts`, `trading`, `risk`, `account`, `news`, `debate`, nên chia sẻ được; id sai thì vẫn hiện văn phòng, không có bảng. Back, Escape, nút ✕ hoặc bấm vào nền đều đóng bảng. Khi bảng đang mở, số liệu vẫn tự tải lại mỗi 10 giây. Nút "Mở <màn hình>" trong bảng dẫn tới đúng khối của màn liên quan:

| Phòng (`room`) | Liên kết | Nút |
|---|---|---|
| `market` | `#/?section=market` | Mở Dashboard |
| `strategy` | `#/control?filter=ranking` | Mở Điều khiển |
| `analysts` | `#/control?section=reports` | Mở Điều khiển |
| `trading` | `#/?section=holdings` | Mở Dashboard |
| `risk` | `#/?section=alerts` | Mở Dashboard |
| `account` | `#/account` | Mở Tài khoản |
| `news` | `#/control?filter=research` | Mở Điều khiển |
| `debate` | `#/control?filter=research` | Mở Điều khiển |

Không có nút nào trên màn này chạy lệnh hay đặt lệnh.

**Trung tâm điều hành AI**: số agent đang chạy (x/7), số mục cần chú ý, số cảnh báo hôm nay, số báo cáo hôm nay, và khi có lệnh đang chạy thì tên lệnh kèm giờ bắt đầu.

**8 phòng** và ý nghĩa các số:

| Phòng | Số liệu |
|---|---|
| Thị trường | `VNINDEX`, `VN30`: % thay đổi của chỉ số. `Tăng/giảm`: số mã tăng/số mã giảm trong rổ theo lần quét gần nhất trong ngày (hôm nay chưa quét thì `—`) |
| Chiến lược | `Quan điểm`, `Tỷ trọng CP`, `Mục tiêu`, `Xếp hạng ngày`: theo kế hoạch từ lần xếp hạng gần nhất (`Tỷ trọng CP` lấy theo báo cáo chiều gần nhất nếu có ghi). `Tín hiệu xếp lại`: số tín hiệu đề nghị xếp hạng lại, từ báo cáo chiều gần nhất và các lần quét hôm nay. Chưa có xếp hạng thì ghi "Chưa có kế hoạch" |
| Phân tích | `Báo cáo hôm nay`: mọi báo cáo đề ngày hôm nay. `Phân tích mã hôm nay`: số báo cáo phân tích mã trong đó (một mã chạy hai lần tính hai) |
| Giao dịch | `Mã trong kế hoạch`: mã của kế hoạch **chưa** nắm giữ. `Mã đang giữ`: mã đang nắm giữ. `Lệnh mua hôm nay`: số mã mà kế hoạch hiện hành ghi hành động mua hoặc mua thêm; đây không phải số lệnh đã đặt hay đã khớp |
| Rủi ro | `Cảnh báo hành động`, `Cảnh báo theo dõi`: cảnh báo hôm nay theo mức. `Khóa lệnh (KILL)`: Bật (không mua mới) hoặc Tắt |
| Tài khoản | `Tổng tài sản`, `Lãi/lỗ chưa chốt`, `Hôm nay`: cùng số với Dashboard |
| Tin tức | `Mã có tin hôm nay`: số mã mà báo cáo có mục News Analyst. `Mã có tâm lý hôm nay`: số mã có mục Sentiment Analyst. `Mã phân tích gần nhất`: mã của báo cáo mới nhất hôm nay. Phòng này không tải tin mới |
| Bull & Bear | `Phiên tranh luận`: số mã mà báo cáo có phần Bull Researcher hoặc Bear Researcher. `Nghiêng Bull` (Buy, Overweight), `Trung lập` (Hold), `Nghiêng Bear` (Underweight, Sell), `Chưa rõ` (REVIEW, không có Rating, giá trị khác, hoặc file không đọc được) |

Phòng Tin tức và Phòng Bull & Bear đếm từ các **báo cáo phân tích mã đã lưu hôm nay** trong thư mục `final_reports` (xem mục 4); không tính báo cáo morning, evening, xếp hạng. Mỗi mã chỉ tính **báo cáo mới nhất** trong ngày. Rating lấy từ dòng `- Rating:` ở phần đầu báo cáo (2.000 ký tự đầu), tức quyết định cuối cùng của báo cáo, không phải ý kiến của Bull hay Bear. Bốn nhóm cộng lại bằng số mã được phân tích hôm nay. Chưa có báo cáo nào thì cả hai phòng ghi "Chưa có phân tích hôm nay".

**Agent**: 7 agent (Quét giá, Báo cáo sáng, Báo cáo chiều, Thu thập dữ liệu, Phân tích mã, Đăng nhập TCBS, DocGraph), mỗi agent một trong 4 trạng thái. Agent có thông tin thêm (ví dụ lỗi) thì rê chuột để xem; agent bị chặn hiện luôn lý do dưới tên.

| Trạng thái | Quét giá | Sáng, chiều, thu thập, phân tích mã | Đăng nhập TCBS | DocGraph |
|---|---|---|---|---|
| Sẵn sàng | vòng quét đang bật, ngoài phiên, chưa lỗi tới 3 lần liên tiếp | không đang chạy và không phải lệnh vừa lỗi | đã đăng nhập, chưa hết hạn | đã cấu hình `docgraph_url` |
| Đang chạy | vòng quét đang bật, trong phiên | lệnh này đang chạy | — | — |
| Bị chặn | quét lỗi 3 lần liên tiếp (kể cả trong phiên) | lần chạy gần nhất là lệnh này và bị lỗi | phiên đã hết hạn | — |
| Tắt | không có hoặc không bật vòng quét | giao diện không có bộ chạy lệnh | chưa đăng nhập | chưa cấu hình |

Giao diện chỉ nhớ lần chạy lệnh gần nhất, nên "Bị chặn" của một lệnh mất đi khi bạn chạy lệnh khác. KILL không đổi trạng thái agent nào; nó hiện ở Phòng Rủi ro và ô Cần chú ý.

**Cần chú ý**: việc cần bạn xem, mỗi mục bấm được. Theo thứ tự: TCBS hết hạn, quét lỗi 3 lần liên tiếp, KILL đang bật, lệnh chạy gần nhất bị lỗi (bốn loại này là nghiêm trọng, màu đỏ); không đọc được tài khoản, số liệu cũ, và từng cảnh báo mức hành động (màu vàng). Mỗi mục mở đúng chỗ liên quan: TCBS hết hạn mở khối đăng nhập TCBS ở Điều khiển (`#/control?section=login`); quét lỗi và lệnh lỗi mở khối nút lệnh (`#/control?section=run`); KILL đang bật mở bảng Phòng Rủi ro (`#/office?room=risk`); số liệu cũ mở bảng Phòng Thị trường (`#/office?room=market`); cảnh báo của một mã mở biểu đồ mã đó, cảnh báo của chỉ số (hoặc mã không hợp lệ) mở bảng Phòng Thị trường; không đọc được tài khoản mở Điều khiển. Rê chuột lên một mục để xem mô tả nơi nó sẽ mở. Cảnh báo mức theo dõi không vào ô này. Không có gì thì ghi "Không có gì cần chú ý".

**Đang diễn ra** (dải ở cuối màn): tối đa 20 hoạt động trong ngày, mới nhất trước, dạng `HH:MM · nội dung`, gồm cảnh báo, lần chạy lệnh gần nhất từ khi mở giao diện (bắt đầu, xong hoặc lỗi) và báo cáo hôm nay. Bấm một báo cáo thì mở đúng báo cáo đó ở Điều khiển (`#/control?report=<tên>`); bấm mục lệnh thì mở khối nút lệnh; bấm cảnh báo thì theo quy tắc như Cần chú ý (mã mở biểu đồ, chỉ số mở bảng Phòng Thị trường). Lần chạy lệnh chỉ ghi giờ, nên giao diện để mở qua đêm vẫn hiện lần chạy hôm trước. Từ 4 mục trở lên thì dải tự chạy ngang; dải dừng khi rê chuột, khi focus vào một mục, hoặc khi bấm nút tạm dừng. Máy bật "giảm chuyển động" thì dải đứng yên, cuộn tay. Chưa có gì thì ghi "Chưa có hoạt động hôm nay".

**Bảng giá danh mục** (bảng điện): mỗi dòng là một mã **đang nắm giữ**, xếp theo mã, với các cột Mã, Giá, +/-, % (so với giá tham chiếu), KL (số cổ phiếu), Giá vốn, Lãi/lỗ (%). Mã trong kế hoạch nhưng chưa mua không có ở đây. Bảng không lấy thêm nguồn giá nào: giá, tham chiếu, giá vốn và cảnh báo lấy từ các ô mã đang giữ của Dashboard; KL và Lãi/lỗ lấy từ dòng tài khoản cùng mã. Dòng phụ cho biết loại số của tài khoản ("Trực tiếp", "Phiên gần nhất" hoặc "Giá đóng cửa") và giờ.

- Màu của Giá, +/-, %: **xanh** là cao hơn tham chiếu, **đỏ** là thấp hơn, **vàng** là bằng tham chiếu, **xám** là không biết (thiếu giá hoặc tham chiếu). Cột Lãi/lỗ tô theo dấu của lãi/lỗ: xanh lãi, đỏ lỗ, vàng hòa, xám không biết. Bảng không tô màu trần/sàn.
- Mã có cảnh báo hôm nay (mức hành động hoặc theo dõi) có dấu **!** trước mã và dòng được tô nền.
- Khi lần tải mới có giá khác lần trước, ô Giá **nháy** xanh (tăng) hoặc đỏ (giảm) trong chốc lát; bật "giảm chuyển động" thì không nháy.
- Hơn 8 mã thì cuộn trong bảng. Không giữ mã nào thì ghi "Chưa nắm giữ mã nào".

**Chế độ xem 3D / Phẳng**: chỉ có trên màn rộng từ 1200px. **3D** (mặc định) là **mặt bằng văn phòng nhìn thẳng từ trên xuống**, không nghiêng phối cảnh: 8 phòng có tường, cửa và bàn làm việc xếp quanh bảng điện ở giữa; Trung tâm điều hành, Cần chú ý và Agent nằm phía trên, Đang diễn ra ở dưới. **Phẳng** là lưới thẻ, bảng điện kéo hết chiều ngang. Chữ trên nút là chế độ sẽ chuyển sang; lựa chọn được trình duyệt nhớ lại. Màn dưới 1200px luôn hiện dạng phẳng và ẩn nút.

### Các màn khác

- **Dashboard** (`#/`): bốn ô tài khoản (tổng tài sản, lãi/lỗ chưa chốt, hôm nay, nếu bán hết), bảng danh mục với cột "Mục tiêu hôm nay" (hành động, đợt mua, vùng giá từ kế hoạch), cảnh báo và thị trường. Bấm vào mã để mở biểu đồ.
- **Điều khiển** (`#/control`): chạy lệnh Morning / Evening / Collect / Research, streaming log, danh sách báo cáo (lọc theo loại). Nếu TCBS hết đăng nhập, nhập Smart OTP ngay trên trang (tài khoản và mật khẩu đã lưu từ CLI). Morning và evening gọi model (tốn tiền) nên cần xác nhận.
- **Backtest** (`#/replay`): phát lại dữ liệu 1 phút từ market.db qua hệ thống paper account. Đặt vốn, bấm Bắt đầu, xem đường equity so với mua-và-giữ VN30. Tốc độ ×1 đến ×100. Kết quả chỉ mang tính tham khảo.

**Liên kết sâu**: thêm tham số sau dấu `?` để mở đúng chỗ thay vì đầu trang.

| Liên kết | Kết quả |
|---|---|
| `#/control?report=…` | Mở sẵn báo cáo có tên đó |
| `#/control?filter=all\|morning\|evening\|ranking\|research` | Chọn sẵn bộ lọc báo cáo |
| `#/control?section=run\|login\|reports` | Cuộn tới và làm nổi khối nút lệnh, khối đăng nhập TCBS (chỉ khi đang hiện) hoặc danh sách báo cáo |
| `#/?section=holdings\|alerts\|market` | Cuộn tới và làm nổi bảng danh mục, cảnh báo hoặc thị trường |
| `#/?symbol=…` | Cuộn tới và làm nổi dòng của mã trong bảng danh mục (không phân biệt hoa thường) |

Các tham số kết hợp được bằng `&`, ví dụ `#/control?filter=ranking&section=reports`. Khi có cả `symbol` và `section` hợp lệ, chỉ dòng của mã được làm nổi. Phần được làm nổi nhận focus bàn phím; viền nổi mất sau 2 giây, và không có hiệu ứng chuyển động nếu hệ điều hành bật giảm chuyển động. Tham số sai hoặc không tồn tại sẽ bị bỏ qua, màn mở như bình thường.

### Dữ liệu và vận hành

Trong phiên (09:00–15:00, thứ Hai đến thứ Sáu), giao diện tự chạy `scan` mỗi 2 phút (không gọi model), đọc tài khoản TCBS và đẩy số mới lên trang. Cảnh báo, giá và lệnh khớp trong ngày được ghi vào nhật ký như khi bạn chạy `scan`. Ngoài phiên, trang đọc số của `morning`/`evening`. Mỗi số có nhãn "giá đang khớp", "giá quét cuối phiên" (sau 15:00 trước khi `evening` chạy), hoặc "giá đóng cửa" và giờ.

- **Tài khoản - giả định giá**: thanh trượt cho phép kéo giá một mã hay toàn danh mục để xem lãi/lỗ tức thời. Khi đang xem giá giả định, trang hiện dải "GIẢ ĐỊNH" và các nhãn có kèm "(giả định)"; "Đặt lại" hoặc "Tải lại" trở về số thực. Khi không đặt giả định, trang Tài khoản tự tải lại số thật mỗi 2 phút.
- **Biểu đồ mã**: bấm vào mã trên Dashboard hoặc Bảng giá danh mục để xem biểu đồ nến ngày, các mức giá (cắt lỗ, chốt lời, giá vốn, vùng mua), lệnh khớp thật và giả lập, cảnh báo trong phiên. Trong phiên, nến hôm nay cập nhật mỗi 2 phút theo giá quét; ngoài phiên dùng nến 1 phút đã thu thập. Mã không nằm trong kế hoạch hoặc danh mục thì không có biểu đồ.
- **Làm dừng**: Ctrl+C dừng server trong vài giây, kể cả khi trang đang mở.
- **An toàn**: trang chỉ nghe trên 127.0.0.1 hoặc localhost, từ chối yêu cầu từ máy khác.
- TCBS hết đăng nhập: trang giữ số cũ kèm giờ và nhắc `tradingagents login tcbs`.
- Quá 5 phút không quét được trong phiên: màn Dashboard hiện dải báo "Số liệu cũ" kèm giờ quét thành công cuối. Lỗi 3 lần liên tiếp: dải báo đỏ.
- Ngày lễ: sau 9:20 nếu chỉ số chưa có phiên hôm nay, giao diện dừng quét đến hôm sau.
- Lãi/lỗ chưa trừ lãi vay margin (API không trả dư nợ), dùng phí 0,15% mỗi chiều và thuế 0,1% (đổi phí trong `risk_limits.fee_pct`).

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
| Tin doanh nghiệp | Trang tin theo mã của CafeF (bài báo và công bố thông tin, lùi được vài tháng), rồi RSS CafeF, Vietstock, VnEconomy, VnExpress, VTV, Thanh Niên, Tuổi Trẻ | Yahoo |
| Nhận định thị trường | RSS Vietstock: Nhận định thị trường, Phân tích kỹ thuật, Ý kiến chuyên gia | |
| Báo cáo công ty chứng khoán | PDF bạn tự tải hoặc link trong email, qua `research-ingest` | |
| Thị trường thế giới trong `morning` và `rank` | Yahoo | |
| Nến 1 phút, chỉ số VN-Index/VN30 | vnstock | |
| Lưu trữ nến 1 phút và từng lệnh khớp (`collect`) | TCBS | |
| Lệnh khớp thật, số dư | TCBS | |
| Tin toàn cầu | Yahoo | Yahoo |
| Tâm lý nhà đầu tư | Diễn đàn F319 (newf319.com) | StockTwits, Reddit |
| Vĩ mô | World Bank (`vn_cpi`, `vn_gdp_growth`, `vn_lending_rate`, ...) và FRED | FRED |
| Thị trường dự đoán | Polymarket, chỉ khi ngày phân tích là hôm nay | |

---

## 7. Lỗi hay gặp

| Thông báo | Nguyên nhân và cách xử lý |
|---|---|
| `Not signed in to TCBS` | Token hết hạn (sống 24 giờ), chạy `tradingagents login tcbs` |
| `Se info not found` (806003) ở mọi tiểu khoản | TCBS đang xử lý ban đêm, khoảng từ nửa đêm; thử lại vào buổi sáng, hoặc dùng file JSON danh mục |
| `TCBS could not list VN30: ReadTimeout` | TCBS chậm một lần; lệnh tự lấy danh sách từ vnstock và chạy tiếp |
| `vnstock không lấy được chính sách máy khách` | Chỉ là cảnh báo; vnstock dùng bản đã lưu trên máy |
| `Vietstock ... feed failed: HTTPError` | Một feed tạm lỗi; lệnh bỏ qua feed đó và chạy tiếp với các nguồn khác |
| `market.equity.odd_lot không thuộc quyền` | Dữ liệu bảng lô lẻ cần gói vnstock trả phí |
| `the session is still trading` khi chạy `collect` | Chạy lại sau 15:00 |
| `TCBS refused ... waiting 5s` khi chạy `collect` | TCBS chậm hoặc từ chối một lần; lệnh tự thử lại |
| `Đã dừng vì TCBS từ chối` khi chạy `collect` | Thử lại sau, lệnh làm tiếp từ chỗ dừng. Nếu lặp lại nhiều, giảm `--rate` |
| Lệnh `evening` đứng yên một lúc | Đang chấm 30 mã, khoảng 1,5–2 phút; xem tiến độ ở dòng trạng thái |
| `không thuộc quyền của cấp Khách` / `Cộng đồng` | vnstock thiếu key hoặc tính năng thuộc hạng Sponsor; điền `VNSTOCK_API_KEY` |
| `FRED_API_KEY environment variable is not set` | Điền key FRED vào `.env` |
| Polymarket bị chặn | Ngày phân tích trong quá khứ; chạy với ngày hôm nay |
| StockTwits HTTPError, Reddit refused | Nguồn Mỹ không có mã Việt Nam và bị chặn mạng; mã `.VN` đã tự dùng F319 |
| `PDF report not written` | Cài Google Chrome hoặc `pip install weasyprint` |
| `no score: too few factors` trong `screen` | Mã thiếu dữ liệu giá hoặc báo cáo; không phải lỗi |

---

## 7b. Theo dõi bằng Lookout

Khi máy có cài `lookout` (SDK của Lookout), mỗi lần chạy `rank`, `morning`, `evening`, `scan`,
`research-ingest` hay phân tích một mã hiện thành một run riêng trên Lookout, mang đúng tên lệnh. Mọi lần
gọi model của lần chạy đó (kèm token và chi phí) nằm bên dưới run, cùng các bước lấy dữ liệu dưới dạng
`tool.*`: `tool.screen`, `tool.listing_metrics`, `tool.index_bars`, `tool.world_markets`, `tool.news`,
`tool.market_views`, `tool.recall`, `tool.prior_calls`, `tool.broker_views`, `tool.overnight_news`,
`tool.market_commentary`, `tool.quotes` (tham số, thời gian, lỗi và 2.000 ký tự đầu của kết quả). Phân tích
sâu chạy trong `morning` hay `rank` nằm dưới run của lệnh đó. `scan` chỉ thành một run khi có `--review`
(lần quét có gọi model); các lần quét 2 phút của giao diện web không tạo run. Bảng bên trái của run
hiện input (tham số của lệnh: rổ, ngày, tuỳ chọn; config và danh mục chỉ ghi tên kiểu) và output (2.000 ký tự
đầu của kết quả); `scan --review` và phân tích một mã qua giao diện web chưa ghi phần này. Collector đọc ở `LOOKOUT_ENDPOINT` (mặc định `http://127.0.0.1:4318`).

Không cài Lookout, hoặc collector không chạy, thì các lệnh chạy như cũ, chỉ không có trace.

## 8. Kiểm tra mã nguồn

```bash
.venv/bin/python -m pytest -q          # toàn bộ test, không cần mạng
uvx ruff check .                       # lint
.venv/bin/python scripts/codegraph.py  # cập nhật sơ đồ code trong docs/codegraph sau khi sửa code
```
