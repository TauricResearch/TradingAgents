# t40 report: Room details panel in the AI office

## 1. What was built

Both planned streams were built and merged into the integration branch: s1 (panel, cards, URL sync, CSS, tests) and
s2 (HUONG_DAN.md section 3m and its docs test). No stream was skipped. The change is frontend only. No backend
changes, no changes to `GET /api/office` or `ui/src/api.ts` types, no new dependencies, and `App.tsx` is unchanged.

Files: `ui/src/RoomPanel.tsx` (new), `ui/src/Office.tsx`, `ui/src/styles.css`, `HUONG_DAN.md`, plus the tests listed in
section 2.

### Room cards and opening the panel

- **AC-1**: `RoomCard` in `ui/src/Office.tsx` is now `<a class="room" data-room={id} href="#/office?room=<id>">` in
  both 3D and Flat modes. It no longer uses `room.href`. A plain left click records that the panel was opened from a card. Clicks
  with a modifier key (Ctrl, Cmd, Shift, Alt) behave like a normal link.
- **AC-2**: the `→` `.arrow` is removed. `.room-foot` now has the visible text `<span class="room-more">Xem chi tiết</span>`.
  The `.desks` element (`aria-hidden`) is still there. The card's accessible name includes the room name. The card of
  the open room gets the `room-open` class.
- **AC-3**: `styles.css` adds `.room:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px }`. Hover
  and focus make `.room-more` accent-coloured and underlined. `.room-open` gets an accent border. No
  rotate/skew/perspective/translateZ, fixed height or `overflow: hidden` was added to `.room`.
- **AC-4 / AC-5**: `OfficeView` reads `room` with `useHashParams()`. The panel opens only when the data has loaded
  and the id is in `data.rooms`, matched by id. An empty, wrong, upper-case or unknown id shows no panel and no
  message, and the hash is left alone. If the key is repeated, the first value is used.
- **AC-6**: changing `?room=` re-renders the same single dialog with the new room's content.

### Panel content (`ui/src/RoomPanel.tsx`)

- **AC-7**: the panel is rendered through a portal into `document.body` as `div.room-panel-layer` > scrim +
  `div.room-panel[role=dialog][aria-modal=true][aria-labelledby=room-panel-h]`. The title is
  `h2#room-panel-h` (`tabIndex=-1`) holding `room.name`.
- **AC-8**: the metrics `dl` uses the same `figure()` function as the card, now exported from `Office.tsx`, in the
  same order. The debate room also shows the `LeanBar`. `note` is shown when it is not null. The header shows
  "Cập nhật lúc …".
- **AC-9 / AC-10**: one `li > a.room-item` per `details` row, in order, with `href` equal to the row's `href`.
  `detailText()` uses a `switch` that covers all 14 `RoomDetail` kinds. Missing values show as `—`. Alerts get
  `lvl-action` / `lvl-watch`.
- **AC-11**: when `details` is empty, the panel shows only `p.room-items-empty` "Chưa có mục nào". There is no list
  and no "Mục (0)" heading.
- **AC-12**: `.room-panel-body` has `flex: 1; min-height: 0; overflow-y: auto; overflow-wrap: anywhere`. The header
  and footer stay outside the scrolling area.
- **AC-13**: item links and the "Mở …" link are plain `<a>` elements. Nothing intercepts their clicks.
- **AC-14**: there is exactly one `a.room-panel-open`, driven by the `ROOM_OPEN` constant. Its values match the
  table in the requirements for all 8 rooms. For example, risk links to `#/?section=alerts` with "Mở Dashboard", and
  analysts links to `#/control?section=reports` with "Mở Điều khiển".

### URL sync and closing

- **AC-15**: Escape, ✕ and a scrim click all call `close()`. If the panel was opened by a card click in this
  session, `close()` calls `history.back()`; otherwise it calls `location.replace("#/office")`.
- **AC-16**: Back closes the panel through `hashchange`. Forward reopens it.
- **AC-17**: the close button is `button.icon-btn.room-panel-close` with `type="button"`, `aria-label="Đóng"` and text `✕`.
- **AC-18**: only the scrim has the close handler. Clicks inside `.room-panel` do not close it.
- **AC-19**: Escape is handled by a `keydown` listener that exists only while the panel is mounted. With no panel,
  Escape does nothing.

### Focus and keyboard

- **AC-20**: the heading is focused when the panel opens and when the room changes (effect keyed on `room.id`). It
  is not refocused on data refresh.
- **AC-21**: on close, a microtask after unmount focuses `.room[data-room=<last id>]`. If the card is gone, focus
  goes to `h1.office-title`, which now has `tabIndex=-1`.
- **AC-22**: the Tab trap is recomputed on every key press over `a[href], button:not([disabled])` inside the panel.
  Tab on the last element goes to the first. Shift+Tab on the first element or on the heading goes to the last.
- **AC-23**: while the panel is open, `inert` is set on every other child of `document.body` that did not already
  have it, and `overflow: hidden` is set on `<html>`. Both are restored on close, removing only the `inert`
  attributes the panel added.

### Data refresh

- **AC-24**: the panel is selected by id and is not remounted on refresh (list keys are `index-href`), so its
  content updates in place, the focused element keeps focus, and the hash does not change.
- **AC-25**: if a reload fails while the panel is open, the old data stays and a `role=status` banner reads "Số liệu
  có thể đã cũ — lần tải được cuối lúc HH:MM."
- **AC-26**: if the open room disappears from `data.rooms`, the panel closes, the hash is replaced with `#/office`,
  and focus falls back to the office title.

### Layout

- **AC-27**: a `/* Room panel (t40) */` block in `styles.css` adds:
  - a fixed full-viewport layer (`z-index: 40`) with a `#0008` scrim;
  - a drawer at `top/right/bottom: 0`, `width: min(440px, 100%)`;
  - under `@media (max-width: 899.98px)`: `inset: 0; width: 100%`, a ✕ button of at least 32×32, and a full-width open link.
- **AC-28**: the panel is rendered once from `OfficeView`, outside the 3D/Flat layout, so switching view keeps the
  same panel DOM.
- **AC-29**: the `.18s` slide and fade animations are turned off under `prefers-reduced-motion: reduce`.

### Tests and docs

- **AC-30 / AC-31**: see section 2. In `officeDetails.test.ts`, the old "Office.tsx does not read room.details"
  test was replaced by "the room panel is the only reader of room.details". In `Office.test.tsx`, the card href and
  the `→` assertion were updated.
- **AC-32**: in `HUONG_DAN.md` §3m "Văn phòng AI", the sentence "Bấm vào một phòng để sang màn liên quan" is
  replaced by a description of the panel. The description covers:
  - the "Xem chi tiết" label;
  - the drawer and full-screen layouts;
  - links into charts and reports;
  - `#/office?room=<id>` with the 8 ids;
  - closing with Back, Escape, ✕ or the backdrop;
  - the 10 s refresh;
  - an 8-row table of the "Mở <màn hình>" links.

## 2. Tests

New or changed vitest files in `ui/src/`:

- `RoomPanel.test.tsx` (18 tests): card click, direct URL and invalid ids, room switch, content and the single open
  link, empty room, all 14 kinds without null/undefined/NaN, 40 items, ✕/Escape/scrim via `history.back` and via
  `replace`, clicks inside, Back/Forward, focus and Tab trap, inert, Tab with no items, refresh keeping focus, stale
  banner, room gone, 3D/Flat switch.
- `RoomPanelAc14.test.tsx`: the open link of all 8 rooms against the literal AC-14 table.
- `RoomPanelExtra.test.tsx`: metric order and format (AC-8), plain links (AC-13).
- `roomPanelStyles.test.ts`: reads `styles.css` for AC-3, AC-12, AC-27 and AC-29.
- `officeDocs.test.ts`: reads `../HUONG_DAN.md` §3m for AC-32.
- Updated: `Office.test.tsx`, `officeDetails.test.ts` (AC-31) and `ControlDeepLink.test.tsx` (see risks).

UI check command: `cd ui && npm run typecheck && npx vitest run`.

The test command for this run was `.venv/bin/python -m pytest -q`. Result: **2101 passed, 1 skipped (`langchain_aws`
not installed), 1 deselected**, with 24 warnings about unknown model names. Before the run, the log shows a NumPy
1.x/2.x ABI traceback raised while `tests/conftest.py` imported `yfinance` → pandas (`numexpr`, `bottleneck`). The
session still went on and passed. This is an environment problem, not something t40 caused. pytest covers only the
Python backend, which t40 did not touch.

**The vitest suite and `npm run typecheck` were not run for this report**: `ui/node_modules` is not installed in this
worktree. The coder and tester of each stream were required to make them pass before merging, but this report
cannot confirm a result on the merged branch.

## 3. Open risks

- **Run the UI suite on the merged branch**: `cd ui && npm install && npm run typecheck && npx vitest run`. Neither
  was verified here.
- **A test outside the scope was changed.** Commit `17cd0d0` changed two assertions in `ui/src/ControlDeepLink.test.tsx`
  from "no scroll" to "scroll is called once/twice", relabelled "row revealed (t38)". This matches existing Control
  behaviour and not anything t40 changed, but AC-31 says Control tests must not change result. Check that this test
  was already failing on `office/t40/base`, and that the new expectation describes the intended behaviour.
- **Nothing was checked by hand in a real browser**:
  - drawer and full-screen layout at around 900px;
  - the slide animation and reduced motion;
  - `inert` and focus behaviour with a screen reader;
  - scroll locking on mobile Safari.

  jsdom does not do layout, so the CSS tests only check that the rules are present.
- **Close-path heuristic**: a ref (`viaCard`) records whether the panel was opened by a card click, which decides
  between `history.back()` and `location.replace`. Some edge cases are untested, for example opening by card, then
  editing the hash by hand to another room and closing. In that case `history.back()` returns to the previous room's
  URL rather than `#/office`.
- **Focus return runs in a microtask after unmount.** When a user follows an item link (for example `#/chart/FPT`),
  the office unmounts and the focus target no longer exists. This is harmless, but untested.
- Some test titles cite different AC numbers from the requirements: "item links … (AC-17)" covers AC-13, and "focus
  … (AC-21, AC-22, AC-23)" also covers AC-20. These are labels only.
- `.gitignore` gained `/node_modules/` at the repo root. This is a harmless side change.

## 4. Where it is

Everything is on the integration branch **`office/t40/main`** (base `office/t40/base`). Nothing was merged into the
base branch and nothing was pushed.
