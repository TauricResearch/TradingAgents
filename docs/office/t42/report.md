# t42 report: Mục Cần chú ý và Đang diễn ra trỏ đúng đích

## 1. What was built

Two streams, both merged into `office/t42/main` (`f319dd3` Merge s1, `61f3308` Merge s2). No stream was skipped.

### Backend (`tradingagents/ui/views.py`, stream s1)

- New constants `_MARKET_LINK = ("#/office?room=market", "Mở bảng Phòng Thị trường")` and
  `_RUN_LINK = ("#/control?section=run", "Mở Điều khiển: khối nút lệnh")`.
- New function `_alert_link(a, indices) -> (href, title)`. It upper-cases the symbol and drops everything from the
  first `.`. It returns `_MARKET_LINK` when the code is empty, is `VNINDEX`/`VN30`, is a key of `indices`, or does not
  match `[A-Z0-9]+`. Otherwise it returns `#/chart/<SYM>` / `Mở biểu đồ <SYM>`. `_href` and `_symbol_href` were not
  changed, so room `details` links stay as they were.
- **AC-1**: the `add()` helper in `_attention` now takes `title` and builds `{level, text, href, title}`. Activity items
  are `{at, text, href, title}`.
- **AC-2**: TCBS expired → `#/control?section=login`, "Mở Điều khiển: khối đăng nhập TCBS".
- **AC-3, AC-5**: `scan.red` and a last run that ended in error → `_RUN_LINK`.
- **AC-4**: KILL → `#/office?room=risk`, "Mở bảng Phòng Rủi ro".
- **AC-6**: `book_error` keeps `#/control` and gets the title "Mở Điều khiển".
- **AC-7**: stale data → `_MARKET_LINK`.
- **AC-8, AC-9, AC-11**: alerts in both Cần chú ý and Đang diễn ra go through `_alert_link`. Alert `text` still uses the
  original symbol.
- **AC-10**: Cần chú ý still takes only `action` alerts (that condition was not changed).
- **AC-12**: `_report_activity` returns `_report_href(name)` and `"Mở báo cáo " + name`.
- **AC-13**: the run start, finished and error entries in `_activity` use `_RUN_LINK`.
- **AC-14**: text, level, at, sort order and the 20-item limit were not changed.
- **AC-15**: `rooms` and `_href`/`_symbol_href` were not changed.

### Frontend (stream s2)

- **AC-16** `ui/src/api.ts`: `Attention.title: string` and `Activity.title?: string | null`.
- **AC-17** `ui/src/Office.tsx` `AttentionBox`: `title={a.title || undefined}`. An entry with a missing or empty title
  gets no `title` attribute.
- **AC-18** `Entry`: the title is `"<HH:MM|—> · <text> — <title>"` when the item has a title, and the old form when it
  does not. The `li.dup` copy uses the same `Entry`, so it gets the same title.
- **AC-19**: items with `href: null` are still rendered as a `<span>` (no change).
- **AC-20**: the links are plain `<a href>` elements, so clicking one on `#/office` changes the hash, and the room dialog
  opens through the existing `useHashParams` (t40). A test covers this.
- `ui/src/fixtures.ts` was updated with the new `href`/`title` values.

### Docs (stream s1)

- **AC-21, AC-22** `HUONG_DAN.md`, "Văn phòng AI" section:
  - The **Cần chú ý** paragraph now gives the destination of each entry type. It includes
    `#/control?section=login`, `#/control?section=run`, `#/office?room=risk` and `#/office?room=market`, and says that
    hovering an entry shows where it will open. The old sentence "của chỉ số thì về Dashboard" was replaced.
  - The **Đang diễn ra** paragraph says a report opens `#/control?report=<tên>`, a run entry opens the run block, and
    alerts follow the same rule as Cần chú ý.

## 2. Tests

- **Backend** (`tests/test_ui_office.py`, AC-23):
  - Old assertions were updated to the new href and title values.
  - New tests: `test_table_a_rows_for_attention`, `test_alert_links_in_attention_and_activity` (parametrized over
    `TCB`, `fpt.vn`, `VNINDEX`, `VN30`, `None`, `""`, `"A B"`, `"VN-30"` and similar), and
    `test_every_alert_level_links_in_activity_but_only_action_is_attention`.
  - Also new: `test_an_overview_index_key_links_to_the_market`,
    `test_a_report_activity_names_its_report_in_the_link` (space and `&` encoding),
    `test_a_report_folder_activity_links_to_it` and `test_the_room_links_are_unchanged` (AC-15).
- **Frontend** (`ui/src/Office.test.tsx`, AC-24):
  - Existing tests were updated to the new values.
  - New tests: "AC-17 an attention entry without a title has no title attribute", "AC-18/19 ticker titles join the
    destination, also on the copy; null href stays a span", "AC-20 attention links open room panels" (run for both
    `risk` and `market`) and "AC-17/18 empty or null titles never print undefined or null".
- **Test command**: `.venv/bin/python -m pytest -q`
  - Latest result: **2115 passed, 1 skipped, 1 deselected, 24 warnings in 44.59s**.
  - The skip is `test_bedrock_provider.py` (`langchain_aws` is not installed).
  - Before the results, the output shows NumPy 1.x/2.x import tracebacks. They come from `tests/conftest.py` importing
    `yfinance` → pandas → numexpr/bottleneck under `/opt/anaconda3`. They are environment noise and did not fail the run.
- **Frontend tests**: `cd ui && npm test` was **not** part of the latest output given to me. When I tried
  `npx vitest run` while writing this report, it failed with `ERR_MODULE_NOT_FOUND` because `ui/node_modules` is not
  installed in this worktree. I did not install dependencies. The coder and tester for s2 ran the vitest suite in their
  own worktree, but I have not seen that output, so **AC-25 (the `npm test` half) and the `tsc` check of AC-16 are not
  confirmed by the test output given to me**.

## 3. Open risks

- **Frontend tests and type check not run here.** Run `cd ui && npm install && npm test && npm run build` on
  `office/t42/main` before merging. This also confirms that the doc tests (`officeDocs.test.ts`,
  `deepLinkDocs.test.ts`) still pass with the new `HUONG_DAN.md` text (AC-22).
- **Fixture inconsistency (minor).** In `ui/src/fixtures.ts`, the activity item "Báo cáo research FPT" was given
  `href: "#/control?section=run"` and the title "Mở Điều khiển: khối nút lệnh". Under table A, the backend would send
  `#/control?report=<tên>` / "Mở báo cáo <tên>" for a report. This is test data only and does not affect runtime, but
  it does not show a real backend item.
- **Login section may not show.** `#/control?section=login` only scrolls to the login block when TCBS needs login.
  Otherwise the parameter is ignored (t39 behaviour), which is fine because the entry only exists when the session has
  expired.
- **Not checked by hand in a browser:**
  - hover tooltips;
  - opening the dialog in a real page (the jsdom test covers AC-20);
  - Ctrl/⌘-click opening a new tab (UX-18).
- **Python environment noise.** The pytest run mixes `.venv` and `/opt/anaconda3` packages, which causes the NumPy ABI
  tracebacks. It does not affect the result, but it is worth cleaning up.

## 4. Where it is

- All work is on the integration branch **`office/t42/main`**. The base branch is `office/t42/base`.
- Nothing was merged into the base branch and nothing was pushed.
