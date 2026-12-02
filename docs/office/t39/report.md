# t39 report: Deep links into Dashboard and Control

## 1. What was built

All three planned streams (s1, s2, s3) were built and merged into the integration branch. No stream was skipped.

### Shared hash-param reader (s1): `ui/src/hashParams.ts`

- **AC-1 to AC-6**: `hashParams(hash = window.location.hash)` returns a `URLSearchParams` built from everything after
  the first `?` of the hash. It is empty when there is no `?`. Values are URL-decoded and `+` reads as a space.
  `get` returns the first value of a repeated key. Construction is wrapped in try/catch, so malformed input
  (`%E0%A4%A`, `??`, `&&=`) does not throw.
- **AC-7**: the `useHashParams()` hook listens to `hashchange` and returns `{ params, query }`, where `query` is the
  raw string the screens use as an effect key. It also re-reads the hash once on mount, in case the hash changed
  between the first render and the effect.
- **AC-29, AC-30, AC-33**: `highlight(el)` does the following, in order:
  1. Drops any previous highlight and cancels its timer.
  2. Sets `tabIndex = -1` on the target only.
  3. Calls `scrollIntoView({ behavior, block: "start" })`. `behavior` is `"auto"` under
     `prefers-reduced-motion: reduce` and `"smooth"` otherwise; it falls back to smooth when `matchMedia` is missing.
  4. Calls `focus({ preventScroll: true })`.
  5. Adds the `deep-target` class and removes it after 2000 ms. Focus stays on the element.

  It returns a cancel function that the screens call when they unmount.
- **AC-31**: `ui/src/styles.css` has the following rules:
  - `scroll-margin-top: 64px` on `[data-section]` and `tr[data-symbol]`.
  - `.deep-target` gets an accent outline and a one-shot 2 s `deep-pulse` animation. Table rows tint their cells
    with `deep-row` instead.
  - Focused targets without `deep-target` show no focus ring.
  - Inside the existing `@media (prefers-reduced-motion: reduce)` block, `animation: none; transition: none` is set,
    and a static tint is kept for rows.
- **AC-34**: `App.tsx` was not changed. New tests in `App.test.tsx` confirm that the sidebar marks the right item
  (`nav-item on`, `aria-current="page"`) for `#/control?report=x`, `#/control?section=run`, `#/?section=alerts` and
  `#/?symbol=FPT`.
- **AC-37**: `HUONG_DAN.md` (web UI section) now has a "Liên kết sâu" table. It covers `report`, `filter`, Control
  `section`, Dashboard `section` and `symbol`, says that params combine and that `symbol` beats `section`, and says
  that invalid params are ignored.

### Control (s2): `ui/src/Control.tsx`

- **Markup (AC-32, AC-33)**:
  - `.control-buttons` has `data-section="run"`, `role="group"` and `aria-label="Chạy lệnh"`.
  - The TCBS banner has `data-section="login"` and `aria-labelledby` pointing at its warning text.
  - `.control-reports` is now `<section data-section="reports" aria-label="Danh sách báo cáo">`.
  - No element has a tabindex by default.
- **AC-8, AC-9, AC-10**: `?report=<name>` is matched against `Report.name` only after `/api/reports` has answered
  (`reportsSettled`). On a match it calls `setSelected`, the same path as a user click, so content, tree and full
  load as usual. No match, an empty value or a list error selects nothing.
  - Each query string is applied once (`appliedReportQuery` ref).
  - A run that had already finished when the screen opened no longer replaces the linked report (`openedByLink` /
    `watchedRun` refs).
- **AC-11, AC-12, AC-13**: `?filter=` is checked against `FILTERS` (case-sensitive) and applied once per query
  string. Invalid values keep `all`, and the chips stay clickable.
- **AC-14 to AC-17, AC-19**: `ControlView` takes the `targetSection` and `linkKey` props (the view stays pure). It
  highlights the matching `[data-section]` block inside its own root. This happens only once data has rendered
  (never during "Đang tải…" or on error), and once per `linkKey`.
  - `login` only works when the banner is visible.
  - Invalid values (`foo`, empty, `RUN`) do nothing.
- **AC-18, AC-35, AC-36**: params combine. Unknown params change nothing. A same-screen `hashchange` applies the new
  filter, report or section and drops the old highlight.

### Dashboard (s3): `ui/src/Dashboard.tsx`

- **Markup (AC-32, AC-33)**:
  - `.dashboard-table` has `data-section="holdings"` and `aria-label="Danh mục"`.
  - `.dashboard-alerts` and `.dashboard-market` have `data-section="alerts"` / `"market"` and keep their aria-labels.
  - Every holdings `<tr>` has `data-symbol`.
- **AC-20 to AC-26**: `?section=holdings|alerts|market` (case-sensitive) highlights that block.
  - `?symbol=` matches `data-symbol` without regard to case and highlights the row.
  - When both `symbol` and `section` are valid, the row wins. An invalid symbol falls back to a valid section.
  - Unknown values do nothing.
- **AC-27**: the row's click handler was not changed, and a test confirms that it still opens `#/chart/<SYM>`.
- **AC-28, AC-36**: the effect runs only after `overview` has loaded and is keyed on `[query, ready]`, so refreshes
  do not highlight again. A same-screen hashchange moves the highlight, and unmount cancels it.

## 2. Tests

Vitest tests added or extended on this branch:

| File | Covers |
|---|---|
| `ui/src/hashParams.test.ts` | AC-1 to AC-7; highlight order (scroll, then focus, then class), AC-29 (fake timers, 2000 ms), AC-30 (stubbed `matchMedia`, true → `auto`, false → `smooth`), no `matchMedia`, replacing the target, restarting the timer, stale cancel |
| `ui/src/deepLinkDocs.test.ts` | AC-37 (`HUONG_DAN.md` lists each link), documented sections match the code constants, only the first `?` counts, a broken value leaves other params readable, animations run once |
| `ui/src/officeStyles.test.ts` | AC-31 (pulse rule, and `animation: none` inside the reduced-motion block) |
| `ui/src/App.test.tsx` | AC-34 (sidebar marking for the four deep-link hashes) |
| `ui/src/ControlDeepLink.test.tsx` (new) | AC-8 (file and directory reports), AC-9, AC-10/19 (refreshes), AC-11, AC-12, AC-13, AC-14/15, AC-16 (banner shown or hidden), AC-17 (including focus not moved), AC-18, AC-19 (loading/error), AC-32/33, AC-35, AC-36 (filter, section, report), unmount |
| `ui/src/Dashboard.test.tsx` | markup and no default tabindex (AC-32/33), AC-20 to AC-22, AC-23 + AC-27, AC-24/26/35 (`#/`, `?foo=bar`, `ZZZ`, empty, `foo`, `HOLDINGS`, malformed), AC-25, AC-28, AC-36, unmount |

The Control tests were put in a new file, `ControlDeepLink.test.tsx`, not in `Control.test.tsx` as the plan said.
`Control.test.tsx` itself was not changed.

**Commands and results**

- `pytest -q` (the configured test command): **2066 passed, 1 skipped, 1 deselected**, 24 warnings. The skip is
  `test_bedrock_provider.py` (no `langchain_aws`). A NumPy 1.x/2.x ABI traceback is printed during `conftest.py`
  import of yfinance/pandas, but it does not fail the run. It comes from the local Python environment and is not
  related to this change.
- **pytest does not run any of the UI tests above.** The UI is tested with `cd ui && npx vitest run` and
  `npm run typecheck`. When this report was written, `npx vitest run` in this worktree failed before running any
  test, because `ui/node_modules` does not exist (`Cannot find package 'vite'`). The coders' and testers' commit
  history says the streams were tested, but **no vitest or typecheck result was observed on the merged integration
  branch.**

## 3. Open risks

- **Vitest and typecheck were not run on the merged branch** (see above). Before merging, run
  `cd ui && npm ci && npx vitest run && npm run typecheck && npm run build`. Merge conflicts or interactions between
  s2 and s3 (both depend on `hashParams.ts`) are only covered once that passes.
- **`highlight()` keeps module-level state** (`cancelCurrent`): only one element is highlighted at a time across the
  whole app. This is intended, but tests that do not clean up could leak state between each other.
- **Dashboard searches the whole document**, not only its own root (`document.querySelector('[data-section=…]')`),
  unlike Control, which searches inside `rootRef`. Today the section names do not collide across screens. A future
  screen that reuses `holdings`, `alerts` or `market` could be matched.
- **Dashboard effect skips exhaustive-deps** (eslint-disable). It reads `params` from the render that matches
  `query`, so this is correct today, but it is fragile to edit.
- **Control filter link**: a later hash without `filter` keeps the current filter rather than resetting to `all`.
  This is a deliberate choice; the requirements say nothing about it.
- **Not checked by hand in a browser**: these all need a check in a real browser:
  - smooth scrolling and the `scroll-margin-top: 64px` offset under the sticky top bar;
  - how the pulse and row tint look;
  - the screen-reader announcement on focus;
  - real OS reduced-motion behaviour.

  The UX checkpoints of `docs/office/t39/design/design.md` and `mockup.html` were not compared against the running
  app.
- **Out of scope, as the requirements say**: the Account screen does not read params. Existing links ("Cần chú ý",
  "Đăng nhập lại") were not changed to point at deep links. `REDIRECTS` does not keep params.

## 4. Where it is

Everything is on the integration branch **`office/t39/main`**, which merges `office/t39/s1`, `office/t39/s2` and
`office/t39/s3` on top of the docs commits (requirements, design, plan). Nothing was merged into the base branch
`vn-market`, and nothing was pushed.
