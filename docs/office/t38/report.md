# t38 report: per-room details in `GET /api/office`

Every room in `GET /api/office` now carries a `details` list: one row per concrete item (an index, a listing, a
report, an alert…), each with its own `href`. The Control screen can now open a report from
`#/control?report=<name>`, so those report links lead somewhere. The current screens are unchanged: `Office.tsx` does
not draw `details` yet.

Three streams were planned and all three were merged into the integration branch:

| Stream | Content | Commits |
|---|---|---|
| s1 | Backend: build the rows in `tradingagents/ui/views.py`, plus tests in `tests/test_ui_office.py` | `67e1955`, `c3e4aa6` (merge `66a642c`) |
| s2 | Frontend types in `ui/src/api.ts`, fixtures in `ui/src/fixtures.ts`, `ui/src/officeDetails.test.ts` | `f8e6ddf`, `c5662cd` (merge `aca7acb`) |
| s3 | Control screen deep link in `ui/src/Control.tsx`, plus tests | `5100f4d` (merge `edaa42a`) |

No stream was skipped.

## 1. What was built

### General shape (AC-1, AC-2)
- `_room(...)` takes a new `details` argument and puts the `details` key after `note`. `id`, `name`, `href`,
  `metrics` and `note` are built the same way as before t38.
- Every row is built by `_row(kind, href, **values)`. `kind` always comes first and `href` always comes last.
  `details` is never `null`.

### Rooms
- **AC-3 market** (`_market_details`): always five rows: `index` VNINDEX, `index` VN30, `width`, `breadth` and
  `foreign`.
  - `width` counts listings through `_listings()`, the same helper the "Tăng/giảm" metric now uses.
  - `foreign` takes the live `width.foreign_net` first (`source: "live"`). If that is missing it uses
    `breadth.foreign_net` (`"close"`). If both are missing, `net` and `source` are `null`.
- **AC-4 to AC-6 strategy** (`_strategy_details`): rows come in this order:
  1. The `stance` row, built from `overview["plan"]`.
  2. One `pick` row per pick of the latest ranking. `office()` now reads that ranking with `_ranking(config, basket)`, a local file read.
     - The `stop` comes from the tile. If the tile has none, it is the first VND level of the pick's `stop`, taken with `rank.vnd_levels`.
  3. One `rerank` row per signal.
- **AC-7 analysts** (`_analyst_details`): one `report` row for each report dated today. This is the same list the
  "Báo cáo hôm nay" metric counts, in `list_reports` order. `at` comes from a new `_report_time()` helper, which
  `_report_activity` now uses too.
- **AC-8 trading** (`_trading_details`): one `position` row per overview tile.
  - `shares` comes from the account row of the same symbol, and only for held tiles.
  - `buy_today` is true when `action` is `buy` or `add`.
- **AC-9, AC-10 risk** (`_risk_details`): the `kill` row comes first, then one `alert` row for each `action` or `watch`
  alert, in the overview's order. A key missing from an alert gives `null`.
- **AC-11 account** (`_account_details`): the `totals` row comes first, then one `holding` row per account row,
  sorted by symbol from A to Z.
- **AC-12 news and debate**: `_debate_rooms` reads each listing's newest analysis once and keeps the result. It then
  builds `analysis` rows sorted by ticker.
  - `news` rows carry the `news` and `sentiment` flags; `debate` rows carry `bull` and `bear`.
  - `rating` is lower case, or `null`.
  - A report that cannot be read still gets a row, with all flags false and `rating: null`.

### Links
- **AC-13**: `_symbol_href()` upper-cases the symbol and strips its exchange suffix. If the result is not
  `[A-Z0-9]+`, or it is an index, the link is `#/`; otherwise it is `#/chart/<SYM>`.
- **AC-14**: `_report_href()` returns `#/control?report=` followed by `quote(name, safe="")`.
- **AC-15**: different listings or reports in the same room get different links. A test covers this.

### Missing data, read-only, foreign Host
- **AC-16 to AC-19**: tests cover each of these cases:
  - an empty system;
  - partial data: width without `listings`, breadth missing a key, an alert without `symbol`/`at`/`message`, a pick
    without `stop`/`entry_zone`, and a reports directory that is missing or does not exist;
  - the route returning exactly the JSON round-trip of `views.office` while writing nothing and creating no
    `results_dir`;
  - `market.db` being opened no more often than before;
  - `Host: evil.example` getting a 400 with no `details` in the body.
- One small change outside the scope: `_tiles` now reads `a.get("symbol")` instead of `a["symbol"]`, so an alert with
  no symbol (AC-17) no longer crashes the overview.

### Frontend
- **AC-20**: `ui/src/api.ts` has 14 detail interfaces and the `RoomDetail` union. `Room` gains
  `details: RoomDetail[]`.
- **AC-21**: `ui/src/fixtures.ts` gives all 8 rooms `details` rows of every kind each room can have.
  - `ui/src/officeDetails.test.ts` checks the fixture.
  - `Office.test.tsx` got only `details: []` added to one hand-built room.
- **AC-22**:
  - `Control.tsx` reads `report=` from the hash. It decodes the name inside a `try`, so a malformed name such as `%E0`
    selects nothing.
  - It selects the report only once `/api/reports` has loaded and a report has that exact name. The content then
    loads the same way a click loads it.
  - It follows `hashchange`. Reloading the list does not apply the link again.
  - The selected row gets `report-item-active` and `aria-current="true"` and is scrolled into view without smooth
    scrolling.
  - `ControlView` gets an optional `selected` prop.
  - `styles.css` only adds `overflow-wrap: anywhere` to `.report-item-name`.
  - `App.tsx` needed no change: it already drops the `?…` part when picking a route. `App.test.tsx` adds two hashes
    with a query.

## 2. Tests

- **Backend**: `tests/test_ui_office.py` now has 58 test functions; s1 added about 20 of them. All tests that existed
  before still pass unchanged.
- **Frontend**:
  - `ui/src/officeDetails.test.ts` is new.
  - `ui/src/Control.test.tsx` gained deep-link tests: a link preselects a listed report and loads its content;
    names with `%20` and `%2F`; unknown, empty and malformed names; and a `hashchange` to another report.
  - `ui/src/App.test.tsx` gained the two routing cases.
- **Test command**: `pytest -q` (from the repository root). Latest result:
  `2101 passed, 1 skipped, 1 deselected, 24 warnings in 44.29s`.
  - The skip is `tests/test_bedrock_provider.py`, because `langchain_aws` is not installed.
  - The output also starts with NumPy 1.x/2.x ABI tracebacks. They come from `numexpr`/`bottleneck` being imported
    through `yfinance` in `tests/conftest.py`. They are environment noise and did not fail any test.

## 3. Open risks

- **Frontend checks not run in the latest output.** The test command given is only `pytest`.
  - AC-20 requires `npm run typecheck` and AC-21/AC-22 require `npx vitest run`. Neither appears in the latest output.
  - This worktree has no `ui/node_modules`, so I could not run them while writing this report either.
  - Run `cd ui && npm install && npm run typecheck && npx vitest run` by hand before merging.
- **Lint** (`uvx ruff check tradingagents cli tests`) is not in the latest output.
- **One extra file read per `/api/office` call.** `office()` now reads the latest ranking with
  `_ranking(config, basket)` on top of the overview. It is a local read with no network, and a test checks that
  `market.db` is not opened more often. Still, it adds work to every call.
- **Details are not drawn on any screen yet**, as the scope says. The links have only been checked by tests, not by
  clicking in a browser.
  - The deep link was tested in jsdom only.
  - Check by hand that opening `#/control?report=<name>` in a real browser selects the report and scrolls its row into
    view.
- **The `_tiles` change** (`a.get("symbol")`) is a small change to existing overview code, made so that alerts
  without a symbol do not crash it.

## 4. Where it is

All work is on the integration branch **`office/t38/main`**. Nothing was merged into the base branch `vn-market`, and
nothing was pushed.
