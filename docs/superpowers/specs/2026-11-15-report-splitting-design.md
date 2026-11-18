# Tách báo cáo theo phòng ban / mã / tổng hợp

## Ý định và lý do

Hiện tại mỗi lần chạy ranking, morning, evening tạo **một file markdown lớn** (30–60 KB).
DocGraph chunk theo heading `##`/`###`, nhưng một chunk có thể gộp cả macro, nhiều mã, cả
committee debate — khiến recall trả quá nhiều nội dung không liên quan. Người dùng trên UI cũng
phải cuộn qua toàn bộ báo cáo để tìm phần cần đọc.

Thay đổi: mỗi lần chạy tạo **một thư mục** chứa nhiều file nhỏ, mỗi file là một chủ đề
(một phòng ban, một mã, một quyết định). DocGraph index từng file riêng, UI hiện tree view
thay vì flat list.

## Mục tiêu

1. Mỗi phòng ban / mã / quyết định là một file riêng (~1–5 KB), DocGraph chunk chính xác.
2. UI hiện cấu trúc thư mục (tree view) thay vì danh sách flat — bấm file nào thì render file đó.
3. Backward compatible: `_index.md` ở root thư mục giữ header cũ để `saved_reports` parse được;
   HTML report vẫn render từ `parts` như cũ.

## Không phải mục tiêu

- Không thay đổi Journal JSON, paper account, warehouse — chúng là records.
- Không thay đổi HTML report (`report_html.render_report`) — nó nhận `parts` và không đổi.
- Không thay đổi ranking logic, morning/evening logic — chỉ thay đổi cách `write_report` ghi file.
- Không thay đổi `services.py`, `cli/main.py` (phần services), `llm_clients/`.

## Anti-goals

- Báo cáo mà tìm "TCB" vẫn trả cả 50 KB.
- `_index.md` mất header regex → `saved_reports` không parse được → recall hỏng.
- Thêm network call hoặc model call mới.

## Cấu trúc thư mục

### Ranking (`VN30_2026-11-12/`)

Dựa trên `rank.report_parts` (L1398) hiện có 5 phần, mỗi phần có `folder`:

```
VN30_2026-11-12/
  _index.md                         ← tổng hợp: CIO picks + bảng xếp hạng + links
  1_decision/
    stance.md                       ← Market Strategist
    cio.md                          ← CIO decision
  2_committee/
    risk_analyst.md                 ← từng thành viên (tên file = agent.lower())
    growth_analyst.md
    value_analyst.md
  3_cards/
    TCB.md                          ← listing card per ticker (hiện tại gộp hết → tách)
    HDB.md
    FPT.md
  4_research/
    TCB.md                          ← deep research per ticker
  5_context/
    macro.md                        ← Macro Analyst
    sector.md                       ← Sector Analyst
    sectors.md                      ← Numbers by sector
```

### Morning (`DAILY-VN30-morning_2026-11-12/`)

Dựa trên `daily.morning_parts` (L923):

```
DAILY-VN30-morning_2026-11-12/
  _index.md                         ← tóm tắt + lệnh hôm nay + links
  1_holdings/
    TCB.md                          ← review mã TCB (hiện gộp → tách per ticker)
    HDB.md
  2_orders/
    orders.md                       ← lệnh, paper, plan
  3_news/
    rerank.md                       ← tín hiệu re-rank
    alerts.md                       ← cảnh báo
    research.md                     ← research notes
    commentary.md                   ← nhận định
  4_world/
    global.md                       ← thị trường thế giới
```

### Evening (`DAILY-VN30-evening_2026-11-12/`)

Dựa trên `daily.evening_parts` (L971):

```
DAILY-VN30-evening_2026-11-12/
  _index.md                         ← tổng kết phiên + links
  1_day/
    breadth.md                      ← breadth, closes, signals
  2_account/
    account.md                      ← lệnh khớp, executions, paper, carried
  3_holdings/
    TCB.md                          ← review per ticker
    HDB.md
  4_plan/
    plan.md                         ← kế hoạch
  5_reports/
    reports.md                      ← báo cáo TCBS mới
```

## Thay đổi code

### 1. Backend: `write_report` ghi thư mục thay vì 1 file

**Hiện tại:**

- `daily.write_report(config, kind, basket, day, parts)` → ghi 1 file
  `DAILY-{BASKET}-{kind}_{day}_{time}.md`
- `rank.write_report(result, rows, ...)` → ghi 1 file `{BASKET}_{date}_{time}.md`
- Cả hai join `parts` thành 1 chuỗi markdown rồi ghi.

**Mới:**

- Cùng signature, nhưng thay vì ghi 1 file, tạo thư mục cùng tên (không có `.md`).
- Mỗi entry `(agent, filename, text)` trong `parts` được ghi vào `{dir}/{folder}/{filename}`.
- `_index.md` được tạo ở root thư mục, chứa:
  - Header giữ format `_REPORT_HEADER` regex (để `saved_reports` parse).
  - Mục lục dạng markdown links tới các file con.
  - Nếu phần nào ngắn (< 500 chars), inline vào `_index.md` thay vì tạo file riêng.
- Trả về `(dir_path, html_path)` thay vì `(md_path, html_path)`.

### 2. Tách per-ticker cho holdings và cards

**Hiện tại:**

- `holdings_entries` (L904): trả `[("Chiến lược", "holdings.md", all_text)]` — gộp hết.
- `rank.report_parts` III: `("All listings", "cards.md", all_cards)` — gộp hết.

**Mới:**

- `holdings_entries` trả `[(symbol, f"{symbol}.md", text_for_symbol)]` — mỗi mã 1 entry.
  Phần lịch sử và phân tích sâu nằm trong cùng file `{symbol}.md`.
- `rank.report_parts` III: mỗi card thành 1 entry `(symbol, f"{symbol}.md", card_text)`.
- Phần outside-basket (mã đang giữ nhưng không trong VN30) cũng tách per-ticker.

### 3. Backend API: `reports.py` hỗ trợ thư mục

**Hiện tại:**

- `list_reports`: glob `*.md` → flat list `[{filename, type, date, ticker, basket}]`.
- `read_report(config, filename)`: đọc 1 file `.md`.

**Mới:**

- `list_reports`: glob thư mục (là report mới) VÀ file `.md` (backward compat cho báo cáo cũ).
  Trả thêm field `is_dir: bool`.
- Thêm `report_tree(config, dirname)`: trả cấu trúc tree của thư mục:
  ```python
  [
    {"type": "file", "name": "_index.md", "path": "_index.md"},
    {"type": "dir", "name": "1_holdings", "label": "I. Mã đang giữ", "children": [
      {"type": "file", "name": "TCB.md", "path": "1_holdings/TCB.md"},
      {"type": "file", "name": "HDB.md", "path": "1_holdings/HDB.md"},
    ]},
  ]
  ```
  Label đến từ heading ở dòng đầu `_index.md` hoặc tên folder.
- `read_report(config, dirname, path)`: đọc 1 file bên trong thư mục.
  Backward compat: nếu `dirname` là file `.md` (báo cáo cũ), đọc thẳng.

### 4. FastAPI routes

- `GET /api/reports` → danh sách (không đổi shape, thêm `is_dir`).
- `GET /api/reports/{name}/tree` → cấu trúc tree (mới). 404 nếu `name` là file cũ.
- `GET /api/reports/{name}` → nội dung `_index.md` (nếu thư mục) hoặc file `.md` (nếu cũ).
- `GET /api/reports/{name}/{path:path}` → nội dung file con.

### 5. Frontend: tree view

**Hiện tại (Control.tsx):**

- Sidebar phải: flat list `filtered.map(r => <div>...)`, bấm → `getReportContent(filename)`.
- Content trái: `dangerouslySetInnerHTML` từ `marked.parse(content)`.

**Mới:**

- Khi bấm report có `is_dir: true`:
  1. Gọi `GET /api/reports/{name}/tree` → lưu tree state.
  2. Sidebar hiện tree view: folder collapsible, file bấm được.
  3. Auto-select `_index.md` khi mở.
  4. Bấm file → gọi `GET /api/reports/{name}/{path}` → render markdown bên trái.
- Khi bấm report cũ (file `.md`): giữ nguyên behavior hiện tại.
- Tree có thể collapse/expand folder bằng bấm vào tên folder.
- Breadcrumb ở trên content: `VN30 Ranking 12/11 > Thẻ mã > TCB`.

### 6. DocGraph `saved_reports`

**Hiện tại (L54):** glob `{TICKER}_*.md`, parse header.

**Mới:** Thêm glob pattern cho thư mục: `*/3_cards/{TICKER}.md` (ranking card per ticker).
`_index.md` vẫn khớp pattern cũ nếu tên thư mục bắt đầu bằng `{TICKER}_`. Fallback:
nếu không tìm thấy per-ticker file, đọc `_index.md` như cũ.

## Constraints

- Không thêm npm dependency mới. `marked` đã có. Tree view bằng CSS/JS thuần.
- Không thêm Python dependency mới.
- Backward compatible: báo cáo cũ (file `.md`) vẫn đọc được trên UI và DocGraph.
- `_index.md` header giữ đúng regex `_REPORT_HEADER` hiện có.
- Không đụng `services.py`, `llm_clients/`, `cli/main.py` (phần services).
- Test không đụng mạng; fake passed as parameters.

## Làm rõ (từ builder check)

### `saved_reports` đọc thư mục ranking

`saved_reports` hiện glob `{TICKER}_*.md`, parse header, extract PM/CIO section. Với thư mục:

1. Glob thêm pattern `{BASKET}_*/` (thư mục ranking).
2. Đọc `_index.md` cho header (date, rating) — giữ đúng regex `_REPORT_HEADER`.
3. Đọc `3_cards/{TICKER}.md` cho nội dung card per ticker.
4. Đọc `1_decision/cio.md` cho CIO decision (thay PM section regex).
5. Fallback: nếu thư mục không có `3_cards/`, đọc `_index.md` toàn bộ.

Card file **không** cần header — header chỉ ở `_index.md`.

### `_index.md` ranking chứa gì

- Header (giữ `_REPORT_HEADER` regex: Analysis date, Rating, Generated).
- **Bảng xếp hạng** (CIO picks table): symbol, weight, action, entry zone, stop.
- **Tóm tắt** stance 1–2 câu.
- **Mục lục** links tới các file con.
- **Không** chứa full CIO decision text — cái đó ở `1_decision/cio.md`.

### `run.report` field

Hiện trả filename (e.g., `DAILY-VN30-morning_2026-11-12_08-30-00.md`).
Mới: trả directory name (e.g., `DAILY-VN30-morning_2026-11-12_08-30-00`), không có `.md`.
Frontend dùng `is_dir` từ report list để quyết định gọi `/tree` hay đọc thẳng.
Auto-select sau khi run xong: gọi `report_tree` → select `_index.md`.

### Inline < 500 chars

Nếu entry ngắn hơn 500 chars → inline vào `_index.md`, **không tạo file và không tạo folder**.
`report_tree` không trả entry cho nội dung đã inline — nó chỉ có trong `_index.md`.
Nếu cả section chỉ có 1 entry < 500 chars → bỏ folder section đó.

## Quyết định của builder

- Cách render tree view (CSS toggle, hoặc React state) — miễn không thêm dependency.
- Label tiếng Việt cho folder (lấy từ heading trong `parts`, hoặc mapping cứng) — khuyến khích
  lấy từ heading đã có trong `parts` tuple.
- Nếu 1 section chỉ có 1 entry (ví dụ `4_plan/plan.md`), builder chọn: tạo folder chứa 1 file,
  hoặc inline vào `_index.md`. Đề xuất: tạo folder cho consistency.
