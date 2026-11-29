# t17 — "Văn phòng AI": report

Integration branch: **`office/t17/main`**. All four planned streams (s1–s4) were built and merged into this branch.
No stream was skipped.

## 1. What was built

### Backend: `GET /api/office` (stream s1, AC-1…AC-10, AC-27, AC-29, AC-30, AC-36, AC-37, AC-45)

- `tradingagents/ui/views.py` has a new read-only builder `views.office(...)`. `tradingagents/ui/app.py` exposes it as
  `GET /api/office`, behind the existing `TrustedHostMiddleware`, so a foreign `Host` gets 400 (AC-10).
- **AC-1 / AC-37**: the top-level keys are `now`, `day`, `tower`, `rooms`, `agents`, `attention`, `activity`, `llm`,
  `host` and `board`.
- **AC-2 / AC-3**: the six base rooms (`market`, `strategy`, `analysts`, `trading`, `risk`, `account`) are built from
  one `views.overview(...)` call plus `reports.list_reports`.
  - A value that cannot be known is `null`.
  - A counter whose source is empty is `0`.
  - `strategy` shows the note "Chưa có kế hoạch" when there is no ranking.
- **AC-29 / AC-30**: two more rooms, `news` and `debate`, come from today's saved `research` reports.
  - Only the newest report per ticker counts.
  - The code counts lines that are exactly `### News Analyst`, `### Sentiment Analyst` and `### Bull/Bear Researcher`.
  - The Rating is read with `_REPORT_HEADER` from `memory/docgraph.py` and sorted into Nghiêng Bull, Trung lập,
    Nghiêng Bear or Chưa rõ.
  - When there are no reports, both rooms show the note "Chưa có phân tích hôm nay".
  - A file that cannot be read counts as having no sections and no Rating.
- **AC-4 / AC-5**: there are 7 agents (`scan`, `morning`, `evening`, `collect`, `research`, `tcbs`, `docgraph`) with
  the states ready, running, blocked and off. KILL never changes an agent's state. `tower` holds the running count,
  the total, the attention count, today's alerts, today's reports and a copy of `run`.
- **AC-6**: `attention` lists the conditions in the fixed order, with level `bad` or `warn`. Action alerts link to
  `#/chart/<SYM>` for a stock and to `#/` for an index.
- **AC-7**: `activity` merges today's alerts, runner start/finish/error events and today's reports, newest first,
  with at most 20 items.
- **AC-8**: `llm` comes from the config keys, and `host` is the fixed string "127.0.0.1 · trên máy này".
- **AC-9**: the route makes no network calls and writes no files. Existing routes are unchanged.
- **AC-37**: `board` holds the held tiles, sorted by symbol, with `shares` and `unrealized_pct` taken from the account
  rows. `change` and `change_pct` are `null` when `ref` is `null` or 0. `as_of` and `kind` come from the account.
- Tests: `tests/test_ui_office.py` (565 lines). It covers missing records, a runner error, expired TCBS, KILL on, more
  than 20 activity items, a foreign Host, no writes under `results_dir`, every News/Bull & Bear case listed in AC-36,
  and every board case listed in AC-45, including "numbers equal `/api/overview` for the same now".

### Frontend: app frame (stream s2, AC-11…AC-17, AC-26)

- **AC-11 / AC-17**: `ui/src/App.tsx` replaces the horizontal nav with a grouped sidebar, defined in `ui/src/nav.ts`.
  - Groups: TỔNG QUAN (Văn phòng AI, Dashboard) and GIAO DỊCH (Điều khiển, Backtest, Tài khoản).
  - The current item gets `on` and `aria-current="page"`.
  - Below 900px the sidebar becomes a drawer opened by "☰". It has the accessible name "Mở menu" and closes on an item
    click, the overlay, Escape or "✕".
- **AC-12**: routing
  - `""` and unknown hashes open Văn phòng AI.
  - `#/` opens Dashboard.
  - The old redirects still work, and so does `#/chart/<SYM>`.
- **AC-13**: `ui/src/PageSearch.tsx` is the page search.
  - Ctrl+K or ⌘K focuses it.
  - Matching ignores case and accents.
  - It also suggests "Chart <SYM>" when the text is 2–5 letters or digits.
  - ↑/↓ move through the list, Enter opens, Escape clears, and "Không tìm thấy" shows when nothing matches.
- **AC-14**: `ui/src/TopbarInfo.tsx` shows `LLM: <provider>` with the deep and quick models in its `title`. It shows
  `LLM: —` on an error or when the provider is `null`. It also shows the host.
- **AC-15**: `ui/src/ThemeButton.tsx` cycles Tối → Sáng → Theo hệ thống and stores the choice in
  `localStorage["theme"]`. A small inline script in `ui/index.html` applies the theme before React starts.
- **AC-16**: `StatusBar` is kept on every screen.
- Other changes: the theme variables in `ui/src/styles.css`, the `Office` types and fetch helper in `ui/src/api.ts`,
  and an office fixture in `ui/src/fixtures.ts`.
- Tests: `App.test.tsx` (updated), `PageSearch.test.tsx`, `ThemeButton.test.tsx`, `Shell.test.tsx` and
  `ShellEdges.test.tsx`.

### Frontend: Văn phòng AI screen (stream s3, AC-18…AC-25, AC-31…AC-35, AC-38…AC-50)

- **AC-18 / AC-19**: `ui/src/Office.tsx` loads `/api/office` when the screen opens and every 10 s while the tab is
  visible, and cleans up when the screen closes.
  - While waiting it shows "Đang tải…".
  - If the first load fails it shows a `role="alert"` banner.
  - If a later load fails it shows a `role="status"` "Số liệu có thể đã cũ" banner and keeps the old data.
- **AC-20 / AC-21**: Trung tâm điều hành shows the tower numbers. The room cards are links. Values are formatted with
  `format.ts`, KILL shows Bật/Tắt, and `null` shows "—".
- **AC-22 / AC-23 / AC-24**: the Agent list uses `state-*` classes. Cần chú ý shows `bad` and `warn` links, or
  "Không có gì cần chú ý" when empty. The Đang diễn ra ticker pauses on hover/focus, has a pause button, and does not
  move under reduced motion.
- **AC-31**: the `news` and `debate` rooms are shown. Nghiêng Bull uses the `--up` colour and Nghiêng Bear the
  `--down` colour.
- **AC-32 / AC-34 / AC-35**: a 3D/Phẳng toggle.
  - It uses `aria-pressed` and the required `aria-label`s.
  - The choice is stored in `localStorage["office-view"]`.
  - The root gets the class `office-3d` or `office-flat`.
  - Room cards keep the same DOM order in both modes.
  - Below 1200px the toggle is hidden and the stored choice is left alone.
- **AC-38…AC-40**: the "3D" mode is a top-down floor plan.
  - It is a 3×3 grid with the price board in the middle; the middle column is 1.5fr.
  - It has a tiled floor, an outer wall, room walls with a door gap, and decorative `.desk`/`.desk-screen` elements
    marked `aria-hidden` and `pointer-events: none`.
  - No rule uses `rotate*`, `skew` or `perspective`.
- **AC-41…AC-44**: `ui/src/PriceBoard.tsx` is the "Bảng giá danh mục" price board.
  - It has the subline (live/last/close) and the columns Mã, Giá, +/-, %, KL, Giá vốn, Lãi/lỗ.
  - Cells get the classes `px-up`, `px-down`, `px-ref` and `px-none`.
  - Rows with an alert get `board-alert` and a "!" mark with hidden text.
  - When nothing is held it shows "Chưa nắm giữ mã nào".
  - A changed price gets `flash-up` or `flash-down` for 1.5 s.
  - The table scrolls inside its frame and keeps its header in place.
  - In flat mode the board spans the full row.
- **AC-46…AC-49**: the CSS keeps text inside the room walls.
  - Grid cells and rooms have `min-width: 0`.
  - `.room` has only a `min-height`, with no fixed height and no `overflow: hidden`.
  - The room tag is in the normal flow, with `max-width` and `overflow-wrap: anywhere`.
  - The `.metrics` grid uses `minmax(0,1fr) fit-content(60%)` and wraps its text.
  - The arrow and desks sit in a `.room-foot` row.
- Tests: `Office.test.tsx`, `PriceBoard.test.tsx` and `officeStyles.test.ts`. The last one reads `styles.css` to check
  AC-38 and AC-49/AC-50. There is also a long-text room test for AC-50.

### Docs (stream s4, AC-28, AC-36, AC-45 docs part)

- **AC-28**: section 3m of `HUONG_DAN.md` was rewritten. It covers:
  - the frame: sidebar, Ctrl+K and the theme button;
  - the Văn phòng AI screen: Trung tâm điều hành and the 8 rooms with what each counter means, including News and
    Bull & Bear with the Rating taken from each report's final decision;
  - the 4 agent states, Cần chú ý and Đang diễn ra;
  - the 3D/Phẳng toggle;
  - the price board: where its numbers come from and what the colours, alert mark and flash mean;
  - that `/api/office` is read-only.
- `tests/test_ui_docs.py` checks the section.
- The code graph (`docs/codegraph/`) was regenerated.
- `docs/office/t17/design/design.md` and `mockup.html` describe the top-down plan, the price board, a long-text
  sample and the steps for checking in a browser.

## 2. Tests

- **Python**: the new tests are `tests/test_ui_office.py` and `tests/test_ui_docs.py`. `tests/test_vnnews.py` also got
  a small fix so an existing test does not depend on the machine it runs on.
  - Command: `pytest -q`.
  - Latest result: **2066 passed, 1 skipped, 1 deselected, 24 warnings in 46.36s**.
  - The skip is `test_bedrock_provider.py`, because `langchain_aws` is not installed.
  - The run printed NumPy 1.x/2.x ABI tracebacks while `conftest.py` imported `yfinance`. They come from optional
    pandas add-ons (`numexpr`, `bottleneck`) in the Anaconda environment used to run pytest, not from this change, and
    the session still completed. The project's `.venv` would likely not show them.
- **Frontend**: the vitest suites are `App.test.tsx`, `PageSearch.test.tsx`, `ThemeButton.test.tsx`,
  `Shell.test.tsx`, `ShellEdges.test.tsx`, `Office.test.tsx`, `PriceBoard.test.tsx` and `officeStyles.test.ts`.
  - Command: `cd ui && npm install && npm run build && npx vitest run`.
  - I could not run it while writing this report: `ui/node_modules` is not installed in this worktree (`tsc: command
    not found`).
  - The s2, s3 and s4 stream testers passed these commands in their own worktrees. The integrated branch was not
    re-run here.
- **Not re-run while writing this report**: `uvx ruff check tradingagents cli tests` and
  `.venv/bin/python scripts/codegraph.py --check`. Both were part of stream s4's acceptance.

## 3. Open risks / check by hand

- **Frontend on the merged branch**: run `cd ui && npm install && npm run build && npx vitest run` on
  `office/t17/main` once before using it. It was not run on the integrated result while writing this report.
- **Layout (AC-25, AC-35, AC-43, AC-44, AC-46…AC-48)**: jsdom does not compute layout, so vitest only checks CSS text,
  classes and DOM order. Check these by hand, following the procedure in `design.md` §2.5.8:
  - room text stays inside the walls;
  - same-row rooms have equal height;
  - the page does not scroll sideways at 360px or 1200px;
  - the board scrolls inside its frame;
  - the 1.5× middle column.

  Do this at 360, 900, 1200 and 1440 px, in both the light and dark themes, in both 3D and Phẳng mode.
- **Real data**: the backend was tested only with fakes. Open the screen once against your real records (ranking,
  journal, TCBS account, saved research reports) to confirm the counts match the Dashboard and the reports list.
- **Not in the requirements and not built**: ceiling/floor price colours on the board (that data is not in the
  records), the "Duyệt" approval button, and the extra sidebar items from the reference picture.
- **AC-33** (the tilted perspective floor) is retired by the requirements and was deliberately not built.

## 4. Where it is

Everything is on the integration branch **`office/t17/main`**, merged from `office/t17/s1` … `office/t17/s4`. Nothing
was merged into the base branch `vn-market`, and nothing was pushed.
