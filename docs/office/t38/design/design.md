# t38: thiết kế — chi tiết phòng trong `/api/office` và link mở thẳng báo cáo

Nguồn: `docs/office/t38/requirements.md` (AC-1…AC-22), UI hiện có trong `ui/src/` (`Control.tsx`, `App.tsx`,
`Office.tsx`, `styles.css`, `fixtures.ts`). Không có ảnh hay ghi chú Figma cho việc này.

Phần lớn t38 là dữ liệu (khóa `details` trong mỗi phòng). Theo Scope, **màn Văn phòng AI không vẽ `details`**: nó
phải trông và chạy giống hệt trước t38. Thay đổi duy nhất người dùng *nhìn thấy* nằm ở màn **Điều khiển**
(`#/control`): mở `#/control?report=<tên>` thì báo cáo đó được chọn sẵn và nội dung của nó hiện ra (AC-22). Tài liệu
này thiết kế đúng phần đó, và ghi rõ cách mỗi dòng `details` dẫn người dùng tới đâu, để việc vẽ `details` sau này có
sẵn một đích đúng.

Nhãn hiển thị tiếng Việt, viết đúng như trong tài liệu này. Mọi chuỗi trong `"…"` là chữ chính xác. Không có chữ hiển
thị mới nào: t38 chỉ dùng lại chữ đã có trên màn Điều khiển.

---

## 1. Màn hình và luồng

### 1.1 Đích của từng dòng chi tiết

Mỗi dòng `details` có một `href`. Chỉ có ba loại đích, đều là route đã có:

| Dòng chi tiết | `href` | Người dùng tới |
|---|---|---|
| `index`, `width`, `breadth`, `foreign` (Thị trường), `kill` (Rủi ro), `alert` không có mã hoặc mã là chỉ số | `#/` | Bảng giá (Dashboard) |
| `pick`, `position`, `holding`, `alert` có mã | `#/chart/<SYM>` | Màn Chart của mã đó |
| `stance`, `rerank` (Chiến lược) | `#/control` | Màn Điều khiển, không chọn báo cáo nào |
| `report` (Phân tích), `analysis` (Tin tức, Bull & Bear) | `#/control?report=<tên mã hóa URL>` | Màn Điều khiển, **báo cáo đó được chọn sẵn** |
| `totals` (Tài khoản) | `#/account` | Màn Tài khoản |

`#/chart/<SYM>`, `#/`, `#/account`, `#/control` đã chạy (App.tsx). Chỉ `#/control?report=…` cần thêm hành vi, mục 1.2.

### 1.2 Luồng mở báo cáo bằng link

```
link #/control?report=FPT.VN_2026-11-06_10-00-00.md
   │  App.tsx bỏ "?…" khi chọn route → hiện Control (không đổi App.tsx)
   ▼
[A] Đang tải      — "Đang tải…" như hiện nay, cho tới khi /api/status về
   ▼
[B] Chờ danh sách — khung Điều khiển đã hiện; /api/reports chưa về
   ▼  /api/reports về
   ├─ tên có trong danh sách ──► [C] Đã chọn sẵn: báo cáo được chọn y như khi bấm vào nó;
   │                                  dòng của nó trong danh sách được đánh dấu
   └─ tên không có / tên hỏng ─► [D] Không tìm thấy: màn Điều khiển như bình thường,
                                      không chọn gì, không báo lỗi
```

- **Đọc tham số.** Lấy phần sau `?` của `window.location.hash`, đọc bằng `URLSearchParams`, lấy `report`.
  `URLSearchParams` tự giải mã `%20`, `%2F`… Tham số rỗng (`?report=`) hoặc không có thì coi như không có link: màn
  chạy như cũ. Không dùng `decodeURIComponent` trần (ném lỗi với `%E0`); nếu cần, bọc `try` và coi lỗi là [D].
- **Khi nào chọn.** Chỉ chọn sau khi `/api/reports` đã về, và chỉ khi có một `Report` với `name` **bằng đúng** tên
  đã giải mã. Chọn bằng cách gọi đúng `setSelected(name)` mà bấm chuột dùng, nên thư mục (`is_dir`) vẫn mở cây file
  và bản đầy đủ như khi bấm.
- **Bộ lọc.** Bộ lọc mở đầu là "Tất cả" như hiện nay, nên báo cáo được chọn luôn nhìn thấy trong danh sách. Không đổi
  bộ lọc theo link.
- **Đang ở Điều khiển rồi mà bấm link khác.** `ErrorBoundary` có `key` là route gốc `#/control`, nên Control
  **không** dựng lại. Control phải nghe `hashchange` và chọn lại theo tham số mới (khi danh sách đã có). Link không
  có `report` (`#/control`) thì **không** bỏ chọn báo cáo đang xem.
- **Sau khi đã chọn.** Bấm báo cáo khác trong danh sách vẫn chạy như hiện nay. Không viết lại hash khi người dùng bấm
  (giữ phạm vi nhỏ; tải lại trang sẽ mở lại báo cáo trong link, chấp nhận được).
- **Lệnh chạy xong.** Hành vi có sẵn "chạy xong thì chọn `run.report`" vẫn thắng nếu nó xảy ra sau.
- **Chọn một lần cho một link.** Danh sách báo cáo được tải lại (sau khi một lệnh chạy xong) thì **không** chọn lại
  báo cáo trong link, để không giật người dùng khỏi báo cáo họ vừa bấm.

---

## 2. Bố cục và thành phần

### 2.1 Văn phòng AI (`Office.tsx`) — không đổi

Không thêm phần tử nào. Thẻ phòng (`.room`) vẫn là một link tới `room.href` của phòng, với các `metrics`. `details`
có trong dữ liệu nhưng không được đọc ở `Office.tsx`. Kiểu `Room` có thêm `details: RoomDetail[]`; fixture `office`
có `details` cho cả 8 phòng (AC-21) nhưng test Office hiện có cho kết quả như cũ.

### 2.2 Điều khiển (`Control.tsx`) — bố cục giữ nguyên

`.control-main` vẫn là lưới hai cột (`1fr 280px`), hoặc ba cột khi có cây file (`200px 1fr 280px`):

1. `.control-tree-sidebar` (chỉ khi báo cáo là thư mục): nút `"Xem tất cả"` (`.chip.chip-full`) và cây file.
2. `.control-content`: nội dung markdown (`.markdown-body`) của báo cáo đang chọn, hoặc chữ chờ.
3. `.control-reports`: các chip lọc (`.chip`, `.chip-active`) và `.reports-list` gồm các `.report-item`.

Thay đổi duy nhất về hình: **dòng báo cáo đang chọn** dùng class đã có sẵn trong `styles.css` nhưng chưa dùng,
`.report-item-active` (`border-color: var(--up); background: var(--bg)`). Áp cho dòng có `name === selected`, dù
chọn bằng link, bằng chuột hay vì lệnh vừa chạy xong. `ControlView` nhận thêm prop tùy chọn `selected?: string | null`
(mặc định `null`) để biết dòng nào; các test `ControlView` hiện có không truyền prop này và vẫn qua.

Khi báo cáo được chọn bằng link, dòng của nó được **cuộn vào tầm nhìn** trong `.control-reports`
(`scrollIntoView({ block: "nearest" })`, không có `behavior: "smooth"`), vì danh sách có thể dài hơn 600px.

Không có thành phần mới, màu mới hay biến CSS mới. Quy tắc CSS duy nhất được thêm là `overflow-wrap: anywhere` cho
`.report-item-name` (mục 3, F).

---

## 3. Trạng thái

| # | Trạng thái | Khi nào | Người dùng thấy (chữ chính xác) |
|---|---|---|---|
| A | Đang tải | `/api/status` chưa về | `"Đang tải…"` (như hiện nay) |
| A′ | Lỗi tải | `/api/status` lỗi | `"Không đọc được dữ liệu: <lỗi>"` (như hiện nay) |
| B | Chờ danh sách | đã có status, `/api/reports` chưa về | Khung Điều khiển; ô nội dung `"Sẵn sàng. Bấm Morning hoặc Evening để bắt đầu."`; danh sách `"Không có báo cáo."` (như hiện nay, không thêm spinner) |
| C | Đã chọn sẵn | tên có trong danh sách | Dòng báo cáo có `.report-item-active`; ô nội dung hiện chữ chờ cho tới khi nội dung về, rồi hiện markdown của báo cáo. Thư mục: hiện thêm cây file bên trái |
| C′ | Nội dung lỗi | `getReportContent` lỗi | Như khi bấm hiện nay: dòng vẫn được đánh dấu, ô nội dung giữ chữ chờ. Không thêm thông báo |
| D | Không tìm thấy | tên không có trong danh sách, tên giải mã lỗi, `?report=` rỗng | Màn Điều khiển y như vào `#/control`: không dòng nào được đánh dấu, ô nội dung là chữ chờ. **Không** có banner hay thông báo lỗi |
| E | Danh sách lỗi | `/api/reports` lỗi | Như hiện nay (danh sách trống `"Không có báo cáo."`), coi như D |
| F | Tên rất dài / có dấu cách, `/` | ví dụ `VN30 basket/2026-11-06 10-00.md` | Link mang `%20`, `%2F`; tên giải mã ra đúng và khớp. Tên dài trong `.report-item-name` xuống dòng (thêm `overflow-wrap: anywhere` cho `.report-item-name`, quy tắc CSS duy nhất được thêm) chứ không tràn khỏi cột 280px |
| G | Rất nhiều báo cáo | hàng trăm dòng | Danh sách cuộn trong `.control-reports` (max-height 600px); dòng chọn sẵn được cuộn tới |
| H | Đang chạy lệnh | `run.status` là `running`/`started` | Như hiện nay: ô nội dung hiện log nếu chưa có nội dung; link vẫn chọn báo cáo và đánh dấu dòng |

Trạng thái "rỗng" của dữ liệu `details` (AC-16) không có hình trên màn nào, vì không màn nào vẽ `details`.

---

## 4. Cửa sổ hẹp

Không có điểm ngắt mới. Dưới 600px (`@media (max-width: 600px)` đã có), `.control-main` thành một cột: nội dung trên,
danh sách báo cáo dưới. Khi link chọn sẵn một báo cáo ở cửa sổ hẹp, **không** cuộn cả trang xuống danh sách: chỉ
cuộn bên trong `.control-reports` (`block: "nearest"` trên phần tử con của vùng cuộn), để người dùng nhìn thấy nội
dung báo cáo ngay ở trên. Dưới 900px sidebar điều hướng thành ngăn kéo như hiện nay; không đổi.

---

## 5. Trợ năng

- **Đánh dấu cho trình đọc màn hình.** Dòng đang chọn có `aria-current="true"` cùng lúc với `.report-item-active`;
  dòng khác không có thuộc tính này. Màu viền `--up` không phải là tín hiệu duy nhất.
- **Tiêu điểm.** Mở link **không** chuyển tiêu điểm vào danh sách hay nội dung: tiêu điểm ở đâu thì giữ đó, như mọi
  lần đổi route hiện nay (Shell không di chuyển tiêu điểm khi đổi route; link "bỏ qua" tới `#main` vẫn dùng được).
  Người dùng Tab vào nội dung như bình thường.
- **Thông báo.** Không thêm vùng `aria-live`; nội dung báo cáo hiện ra trong vùng chính mà người dùng vừa được đưa tới.
  Trạng thái D im lặng, đúng yêu cầu "như bình thường".
- **Bàn phím.** Không đổi thứ tự Tab. (`.report-item` vẫn là `div` có `onClick` như hiện nay; làm nó thành nút là
  việc ngoài phạm vi.)
- **Tương phản.** `--up` trên `--bg` là cặp màu đã dùng cho chữ tăng giá ở cả hai theme (≥ 3:1 cho viền).
- **Chuyển động.** Cuộn tới dòng chọn sẵn là tức thì, không `smooth`, nên không cần nhánh `prefers-reduced-motion`.

---

## 6. Hợp đồng dữ liệu (cho người làm frontend)

Khóa, thứ tự và giá trị đúng như AC-3…AC-12. Kiểu trong `ui/src/api.ts`:

- Một kiểu cho mỗi `kind` (`IndexDetail`, `WidthDetail`, …), mỗi kiểu có `kind: "<literal>"` và `href: string`;
  `RoomDetail` là union của cả 14 kiểu (AC-20). Giá trị có thể không biết thì `| null`: số → `number | null`,
  chữ → `string | null`, `entry_zone: [number, number] | null`, `source: "live" | "close" | null` (`foreign`).
  Các cờ `held`, `buy_today`, `on`, `news`, `sentiment`, `bull`, `bear` là `boolean` (không `null`).
- `level` của `alert` là `"action" | "watch"`.
- `Room` = `{ id; name; href; metrics; note; details: RoomDetail[] }`.

---

## 7. Checkpoints

1. **UX-1** Màn Văn phòng AI (`Office.tsx`) không đọc `room.details`; thẻ phòng vẫn link tới `room.href` và các test
   Office hiện có qua không sửa.
2. **UX-2** Mọi dòng `details` của một mã (`pick`, `position`, `holding`, `alert` có mã cổ phiếu) có `href`
   `#/chart/<SYM>` khớp `^#/chart/[A-Z0-9]+$`; dòng của chỉ số hoặc không có mã có `href` `#/`.
3. **UX-3** Mọi dòng `report` và `analysis` có `href` `#/control?report=<quote(name, safe="")>`; dòng `stance`,
   `rerank` có `#/control`; `totals` có `#/account`; `index`, `width`, `breadth`, `foreign`, `kill` có `#/`.
4. **UX-4** Mở `#/control?report=<tên mã hóa>` với tên có trong `/api/reports`: báo cáo được chọn (nội dung tải qua
   cùng đường như bấm vào nó — `getReportContent`, hoặc cây file + bản đầy đủ nếu `is_dir`) và nội dung hiện trong
   `.control-content`.
5. **UX-5** Tên chứa dấu cách hoặc `/` (link mang `%20`, `%2F`) được giải mã và khớp đúng `Report.name`.
6. **UX-6** Tên không có trong danh sách, `?report=` rỗng, hoặc tên giải mã lỗi (`%E0`): màn Điều khiển hiện như ở
   `#/control`, không dòng nào được đánh dấu, không có banner, không lỗi, không ném ngoại lệ.
7. **UX-7** Báo cáo chỉ được chọn sau khi `/api/reports` đã về và có `name` bằng đúng tên; trước đó màn hiện đúng
   như hiện nay (`"Đang tải…"`, rồi `"Sẵn sàng. Bấm Morning hoặc Evening để bắt đầu."`).
8. **UX-8** Dòng báo cáo đang chọn (bằng link, chuột hoặc lệnh chạy xong) có class `report-item-active` và
   `aria-current="true"`; các dòng khác không có cả hai.
9. **UX-9** `ControlView` nhận prop tùy chọn `selected` (mặc định `null`); các test `ControlView` hiện có qua không sửa.
10. **UX-10** Đang ở `#/control`, đổi hash sang `#/control?report=<tên khác>` chọn báo cáo mới mà không tải lại
    trang; đổi sang `#/control` (không tham số) không bỏ chọn báo cáo đang xem.
11. **UX-11** Danh sách báo cáo tải lại (sau khi lệnh chạy xong) không chọn lại báo cáo trong link; báo cáo người
    dùng đã bấm sau đó vẫn được giữ, trừ hành vi có sẵn chọn `run.report`.
12. **UX-12** Bấm báo cáo khác không viết lại `window.location.hash`.
13. **UX-13** Bộ lọc vẫn bắt đầu là `"Tất cả"` khi mở bằng link.
14. **UX-14** Dòng chọn sẵn được cuộn vào tầm nhìn trong `.control-reports` bằng `scrollIntoView({ block: "nearest" })`
    không `smooth`; trang không bị cuộn xuống ở cửa sổ hẹp hơn 600px chỉ vì việc này (gọi được bảo vệ khi
    `scrollIntoView` không có, như trong jsdom).
15. **UX-15** Tên báo cáo dài trong `.report-item-name` xuống dòng, không tràn khỏi cột danh sách 280px.
16. **UX-16** Không có chữ hiển thị mới, màu mới, biến CSS mới hay điểm ngắt mới; dòng chọn dùng `.report-item-active`
    đã có, và thay đổi CSS duy nhất là `overflow-wrap: anywhere` trên `.report-item-name`.
17. **UX-17** Mở link không chuyển tiêu điểm vào danh sách hay nội dung, và không thêm vùng `aria-live`.
18. **UX-18** `ui/src/api.ts` có `RoomDetail` là union phân biệt theo `kind` gồm đúng 14 kind ở AC-20, cờ boolean
    không `| null`, giá trị không biết `| null`, `href: string` ở mọi kind; `Room.details: RoomDetail[]`.
19. **UX-19** Có test vitest cho: link chọn sẵn báo cáo có trong danh sách (nội dung được tải, dòng được đánh dấu),
    và link với tên không có (không chọn gì, không lỗi).
