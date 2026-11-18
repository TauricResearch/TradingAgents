# Report Splitting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split ranking, morning and evening reports from one large markdown file into a directory of small per-department/per-ticker files, and show them as a tree view on the web UI.

**Architecture:** A shared `write_parts_dir` helper writes the `parts` tuple list into a directory tree. `daily.write_report` and `rank.write_report` call it instead of joining parts into one string. The existing `parts` structure already carries `(heading, folder, [(agent, filename, text)])` — the `folder` and `filename` fields become real paths. Per-ticker splitting happens at the `parts` construction level (`holdings_entries`, `report_parts`). The UI adds a tree endpoint and a collapsible sidebar.

**Tech Stack:** Python (FastAPI, pathlib), React/TypeScript (marked, CSS-only tree)

**Spec:** `docs/superpowers/specs/2026-11-15-report-splitting-design.md`

**Note on DocGraph:** The spec's section 6 describes adding glob patterns to `saved_reports` for
ranking directories. Research found that `saved_reports` reads per-ticker **research** reports
(`TCB.VN_*.md`), not ranking/daily reports. The per-ticker files in new directories will be
indexed by DocGraph's watcher automatically (it indexes all files). Explicit `saved_reports`
glob changes for ranking cards are deferred — they add new recall capability rather than
maintaining existing behavior.

## Global Constraints

- No new Python or npm dependencies.
- Do not modify `services.py`, `llm_clients/`, `cli/main.py` (services section).
- Tests never reach the network; fakes passed as parameters.
- Backward compatible: old `.md` reports still readable on UI and by `saved_reports`.
- `_index.md` header must match `_REPORT_HEADER = re.compile(r"^- (Analysis date|Rating|Generated): (.+)$", re.M)`.
- Entries shorter than 500 chars are inlined into `_index.md`; their folder is not created.

## Review Focus

1. **Old `.md` report still renders on UI after the change** — `list_reports` must still glob `*.md` alongside directories; `read_report` with a `.md` filename must still work. Add test in Task 3: `test_read_old_md_report`.
2. **Path traversal on `report_tree` and nested `read_report`** — `GET /api/reports/{name}/{path:path}` must reject `..` components. Add test in Task 3: `test_report_tree_traversal_guard`.
3. **`_find_report` in runner picks up directory, not leftover `.md`** — if both exist for different runs, newest wins regardless of type. Add test in Task 3: `test_find_report_dir`.
4. **`_index.md` header parseable by `_REPORT_HEADER` regex** — the header format must exactly match. Add test in Task 1: `test_index_header_matches_report_header_regex`.
5. **Empty parts section (no entries) produces no folder and no `_index.md` entry** — a section with `entries=[]` should be silently skipped. Add test in Task 1: `test_empty_section_skipped`.

---

### Task 1: Directory writer + daily.write_report

**Files:**
- Modify: `tradingagents/daily.py:1007-1030` (write_report) and add `write_parts_dir` above it
- Test: `tests/test_daily_report_dir.py` (new — focused test file for the directory writer)

**Interfaces:**
- Consumes: existing `parts` structure `list[tuple[str, str, list[tuple[str, str, str]]]]`
- Produces: `write_parts_dir(dir_path: Path, header: str, parts: list) -> None` — used by Task 2

- [ ] **Step 1: Write failing tests**

```python
# tests/test_daily_report_dir.py
import re
from pathlib import Path

def test_write_parts_dir_creates_structure(tmp_path):
    """Directory has _index.md and subfolders with files."""
    from tradingagents.daily import write_parts_dir
    parts = [
        ("I. Mã đang giữ", "1_holdings", [
            ("TCB", "TCB.md", "Review of TCB" * 50),
            ("HDB", "HDB.md", "Review of HDB" * 50),
        ]),
        ("II. Lệnh", "2_orders", [
            ("Orders", "orders.md", "Today's orders" * 50),
        ]),
    ]
    d = tmp_path / "report"
    write_parts_dir(d, "# Test Report\n- Analysis date: 2026-11-12\n- Generated: 2026-11-12 09:00", parts)
    assert (d / "_index.md").exists()
    assert (d / "1_holdings" / "TCB.md").read_text().startswith("Review of TCB")
    assert (d / "1_holdings" / "HDB.md").exists()
    assert (d / "2_orders" / "orders.md").exists()

def test_index_has_header_and_toc(tmp_path):
    from tradingagents.daily import write_parts_dir
    parts = [("I. Section", "1_sec", [("Agent", "file.md", "Long content " * 100)])]
    d = tmp_path / "report"
    write_parts_dir(d, "# Report\n- Analysis date: 2026-11-12\n- Generated: now", parts)
    index = (d / "_index.md").read_text()
    assert "Analysis date: 2026-11-12" in index
    assert "1_sec/file.md" in index  # TOC link

def test_index_header_matches_report_header_regex(tmp_path):
    from tradingagents.daily import write_parts_dir
    parts = [("I. Sec", "1_s", [("A", "a.md", "x" * 600)])]
    d = tmp_path / "r"
    write_parts_dir(d, "# R\n- Analysis date: 2026-11-12\n- Generated: 2026-11-12 09:00", parts)
    header_re = re.compile(r"^- (Analysis date|Rating|Generated): (.+)$", re.M)
    index = (d / "_index.md").read_text()
    assert header_re.findall(index)

def test_short_entry_inlined(tmp_path):
    """Entry < 500 chars is inlined in _index.md, no separate file."""
    from tradingagents.daily import write_parts_dir
    parts = [("I. Short", "1_short", [("Agent", "short.md", "Brief note")])]
    d = tmp_path / "r"
    write_parts_dir(d, "# R\n- Analysis date: 2026-11-12\n- Generated: now", parts)
    assert not (d / "1_short").exists()
    assert "Brief note" in (d / "_index.md").read_text()

def test_empty_section_skipped(tmp_path):
    from tradingagents.daily import write_parts_dir
    parts = [("I. Empty", "1_empty", []), ("II. Full", "2_full", [("A", "a.md", "x" * 600)])]
    d = tmp_path / "r"
    write_parts_dir(d, "# R\n- Analysis date: 2026-11-12\n- Generated: now", parts)
    assert not (d / "1_empty").exists()
    assert (d / "2_full" / "a.md").exists()

def test_daily_write_report_creates_dir(tmp_path):
    """daily.write_report now creates a directory, not a .md file."""
    from tradingagents.daily import write_report
    config = {"final_reports_dir": str(tmp_path), "results_dir": str(tmp_path)}
    parts = [("I. Test", "1_test", [("Agent", "agent.md", "Content " * 100)])]
    md_path, _ = write_report(config, "morning", "VN30", "2026-11-12", parts)
    assert md_path.is_dir()
    assert (md_path / "_index.md").exists()
    assert md_path.name.startswith("DAILY-VN30-morning_2026-11-12")
    assert not md_path.name.endswith(".md")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_daily_report_dir.py -v`
Expected: FAIL — `write_parts_dir` not defined; `write_report` creates a file not a directory

- [ ] **Step 3: Implement `write_parts_dir` in `daily.py`**

Add `write_parts_dir(dir_path: Path, header: str, parts: list) -> None` before `write_report`.
Algorithm: create `dir_path`, iterate parts; for each section, if all entries < 500 chars, inline
under `## heading` in `_index.md`; otherwise create `dir_path / folder /` and write each
`(agent, filename, text)` as `folder/filename`. Build `_index.md` with: header, then per section
either inline content or `## heading` + bulleted links `- [agent](folder/filename)`.

Modify `write_report` (L1007): instead of joining parts into one string and writing one `.md`,
compute `dir_name` (same stem as before but without `.md`), call `write_parts_dir`, return
`(dir_path, page_path)`. HTML report path stays unchanged — `report_html.render_report` still
receives `parts`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_daily_report_dir.py -v`
Expected: PASS 6/6

- [ ] **Step 5: Run full suite**

Run: `.venv/bin/python -m pytest -q --no-header 2>&1 | tail -5`
Expected: all pass (except pre-existing `test_vnnews` fail)

- [ ] **Step 6: Commit**

```bash
git add tradingagents/daily.py tests/test_daily_report_dir.py
git commit -m "feat(daily): write reports as directories instead of single markdown files"
```

---

### Task 2: Per-ticker splits + rank.write_report

**Files:**
- Modify: `tradingagents/daily.py:904-920` (holdings_entries)
- Modify: `tradingagents/rank.py:1398-1450` (report_parts, write_report)
- Test: `tests/test_daily_report_dir.py` (add tests)
- Test: `tests/test_rank_report_dir.py` (new)

**Interfaces:**
- Consumes: `write_parts_dir` from Task 1
- Produces: per-ticker entries in parts; `rank.write_report` creates directories

- [ ] **Step 1: Write failing tests**

```python
# tests/test_daily_report_dir.py (append)
def test_holdings_entries_per_ticker(tmp_path):
    """holdings_entries returns one entry per ticker, not one block."""
    from tradingagents.daily import holdings_entries
    # holdings_entries needs a result object with holdings review per ticker
    # The exact call depends on the result structure; use a fake with 2 tickers
    # Assert: entries list has at least one entry per ticker symbol
    # Each entry's agent field is a ticker symbol, filename is "{SYMBOL}.md"
    pass  # implementer fills based on holdings_entries signature

# tests/test_rank_report_dir.py (new)
def test_report_parts_cards_per_ticker():
    """report_parts section III has one entry per listing, not 'All listings'."""
    from tradingagents.rank import report_parts
    # Create minimal result with 2 listings
    # Assert: section III entries each have agent == symbol and filename == "{SYMBOL}.md"
    pass  # implementer fills

def test_rank_write_report_creates_dir(tmp_path):
    """rank.write_report creates a directory with per-ticker card files."""
    # Requires a minimal Ranking result — see existing rank tests for fixtures
    pass  # implementer fills
```

Note: the implementer must read the existing `holdings_entries` (L904) and `report_parts`
(L1398) signatures to write concrete assertions. The pattern is:
- `holdings_entries` currently returns `[("Chiến lược", "holdings.md", all_text), ...]` —
  change to return `[(symbol, f"{symbol}.md", text_for_that_symbol), ...]` per ticker.
  The history and deep analysis for each ticker go into the same `{symbol}.md`.
- `report_parts` III currently has one entry `("All listings", "cards.md", concatenated)` —
  change to `[(symbol, f"{symbol}.md", card_text), ...]` per listing.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_daily_report_dir.py tests/test_rank_report_dir.py -v`
Expected: FAIL — entries still lumped together

- [ ] **Step 3: Implement per-ticker splits**

In `daily.py` `holdings_entries` (L904): iterate holdings, build text per ticker (review +
history + deep analysis for that ticker), return one `(symbol, f"{symbol}.md", text)` per ticker.

In `rank.py` `report_parts` (L1398): section III — instead of concatenating all cards into one
entry, return `[(symbol, f"{symbol}.md", card_text) for symbol, card_text in cards]`.

In `rank.py` `write_report` (L1432): import `write_parts_dir` from `daily`, build header,
compute `dir_name` (same stem without `.md`), call `write_parts_dir`. Return `(dir_path, page_path)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_daily_report_dir.py tests/test_rank_report_dir.py -v`
Expected: PASS

- [ ] **Step 5: Run full suite**

Run: `.venv/bin/python -m pytest -q --no-header 2>&1 | tail -5`
Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add tradingagents/daily.py tradingagents/rank.py tests/test_daily_report_dir.py tests/test_rank_report_dir.py
git commit -m "feat(reports): split holdings and cards into per-ticker files"
```

---

### Task 3: Backend API — directory support + runner

**Files:**
- Modify: `tradingagents/ui/reports.py`
- Modify: `tradingagents/ui/app.py` (report routes)
- Modify: `tradingagents/ui/runner.py:115-127` (_find_report)
- Test: `tests/test_ui_reports.py` (extend)
- Test: `tests/test_ui_app.py` (extend)

**Interfaces:**
- Consumes: directory structure from Tasks 1-2
- Produces: `list_reports` returns `Report` with `is_dir: bool`; `report_tree(config, name) -> list[dict]`; `read_report_file(config, name, path) -> str`; API routes `GET /api/reports/{name}/tree`, `GET /api/reports/{name}/{path:path}`

- [ ] **Step 1: Write failing tests for reports.py**

```python
# tests/test_ui_reports.py (append)

def test_list_reports_includes_dirs(tmp_path):
    from tradingagents.ui.reports import list_reports
    d = tmp_path / "final_reports"
    d.mkdir()
    # Old file
    (d / "DAILY-VN30-morning_2026-11-10_09-00-00.md").write_text("# old")
    # New directory
    rd = d / "DAILY-VN30-morning_2026-11-12_09-00-00"
    rd.mkdir()
    (rd / "_index.md").write_text("# new")
    reports = list_reports({"final_reports_dir": str(d)})
    assert len(reports) == 2
    dir_report = next(r for r in reports if r["is_dir"])
    assert dir_report["name"] == "DAILY-VN30-morning_2026-11-12_09-00-00"
    file_report = next(r for r in reports if not r["is_dir"])
    assert file_report["name"] == "DAILY-VN30-morning_2026-11-10_09-00-00.md"

def test_report_tree(tmp_path):
    from tradingagents.ui.reports import report_tree
    d = tmp_path / "final_reports" / "VN30_2026-11-12_09-00-00"
    d.mkdir(parents=True)
    (d / "_index.md").write_text("# Index")
    (d / "1_holdings").mkdir()
    (d / "1_holdings" / "TCB.md").write_text("TCB review")
    (d / "1_holdings" / "HDB.md").write_text("HDB review")
    tree = report_tree({"final_reports_dir": str(d.parent)}, "VN30_2026-11-12_09-00-00")
    # tree has _index.md + 1_holdings dir with 2 children
    assert any(n["name"] == "_index.md" for n in tree)
    holdings = next(n for n in tree if n["name"] == "1_holdings")
    assert holdings["type"] == "dir"
    assert len(holdings["children"]) == 2

def test_report_tree_traversal_guard(tmp_path):
    from tradingagents.ui.reports import report_tree
    import pytest
    d = tmp_path / "final_reports"
    d.mkdir()
    with pytest.raises(ValueError):
        report_tree({"final_reports_dir": str(d)}, "../etc")

def test_read_report_file_in_dir(tmp_path):
    from tradingagents.ui.reports import read_report_file
    d = tmp_path / "final_reports" / "DAILY-VN30-morning_2026-11-12"
    d.mkdir(parents=True)
    (d / "1_holdings").mkdir()
    (d / "1_holdings" / "TCB.md").write_text("TCB content")
    result = read_report_file({"final_reports_dir": str(d.parent)}, "DAILY-VN30-morning_2026-11-12", "1_holdings/TCB.md")
    assert result == "TCB content"

def test_read_old_md_report(tmp_path):
    from tradingagents.ui.reports import read_report
    d = tmp_path / "final_reports"
    d.mkdir()
    (d / "old.md").write_text("# Old report")
    assert read_report({"final_reports_dir": str(d)}, "old.md")["content"] == "# Old report"

def test_find_report_dir(tmp_path):
    from tradingagents.ui.runner import _find_report
    d = tmp_path / "final_reports"
    d.mkdir()
    rd = d / "DAILY-VN30-morning_2026-11-12_09-00-00"
    rd.mkdir()
    (rd / "_index.md").write_text("# Report")
    import time; time.sleep(0.01)
    result = _find_report(d, 0)  # start_time=0 means find anything
    assert result == "DAILY-VN30-morning_2026-11-12_09-00-00"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_ui_reports.py tests/test_ui_app.py -v -k "dir or tree or old_md or find_report_dir"`
Expected: FAIL — functions not defined or wrong behavior

- [ ] **Step 3: Implement reports.py changes**

In `reports.py`:
- `list_reports`: glob both `*.md` (files) and `*/` (directories with `_index.md`). Each result
  has `name` (filename or dirname), `type`, `date`, `ticker`, `basket`, `is_dir`.
- Add `report_tree(config, name) -> list[dict]`: traverse directory, return tree nodes
  `{"type": "file"|"dir", "name": str, "path": str, "children": [...]}`. Traversal guard on `name`.
- Add `read_report_file(config, name, path) -> str`: read `final_reports_dir / name / path`.
  Traversal guard on both `name` and `path` (reject `..`).
- `read_report` unchanged for backward compat.

In `app.py`:
- `GET /api/reports/{name}/tree` → `report_tree(config, name)`. 404 if not a directory.
- `GET /api/reports/{name}/{path:path}` → `read_report_file(config, name, path)`. 404 if missing.
- Existing `GET /api/reports/{name}` → if directory, read `_index.md`; if `.md`, read file.
  Order routes: `/tree` before `/{path:path}`.

In `runner.py` `_find_report` (L115):
- Glob both `*.md` and directories with `_index.md`. Pick newest by mtime. Return name
  (filename for `.md`, dirname for directory).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_ui_reports.py tests/test_ui_app.py -v`
Expected: PASS

- [ ] **Step 5: Run full suite**

Run: `.venv/bin/python -m pytest -q --no-header 2>&1 | tail -5`
Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add tradingagents/ui/reports.py tradingagents/ui/app.py tradingagents/ui/runner.py tests/test_ui_reports.py tests/test_ui_app.py
git commit -m "feat(ui): support directory reports in API and runner"
```

---

### Task 4: Frontend tree view

**Files:**
- Modify: `ui/src/api.ts` (add types and functions)
- Modify: `ui/src/Control.tsx` (tree sidebar)
- Modify: `ui/src/Control.test.tsx` (tree tests)
- Modify: `ui/src/styles.css` (tree CSS)
- Modify: `ui/src/fixtures.ts` (tree fixtures)

**Interfaces:**
- Consumes: `GET /api/reports` with `is_dir`, `GET /api/reports/{name}/tree`, `GET /api/reports/{name}/{path:path}` from Task 3

- [ ] **Step 1: Write failing tests**

```typescript
// ui/src/Control.test.tsx (append)

test("control shows tree when directory report selected", () => {
  const tree = [
    { type: "file", name: "_index.md", path: "_index.md" },
    { type: "dir", name: "1_holdings", label: "I. Mã đang giữ", children: [
      { type: "file", name: "TCB.md", path: "1_holdings/TCB.md" },
      { type: "file", name: "HDB.md", path: "1_holdings/HDB.md" },
    ]},
  ];
  render(<ControlView {...defaultProps} reportTree={tree} reportContent="# Index" />);
  expect(screen.getByText("TCB.md")).toBeInTheDocument();
  expect(screen.getByText("HDB.md")).toBeInTheDocument();
});

test("control shows flat content for old md report", () => {
  render(<ControlView {...defaultProps} reportTree={undefined} reportContent="# Old" />);
  expect(screen.queryByText("TCB.md")).not.toBeInTheDocument();
  expect(document.querySelector(".markdown-body")).toBeInTheDocument();
});

test("clicking tree file calls onSelectFile", () => {
  const onSelectFile = vi.fn();
  const tree = [
    { type: "dir", name: "1_holdings", label: "Holdings", children: [
      { type: "file", name: "TCB.md", path: "1_holdings/TCB.md" },
    ]},
  ];
  render(<ControlView {...defaultProps} reportTree={tree} onSelectFile={onSelectFile} />);
  fireEvent.click(screen.getByText("TCB.md"));
  expect(onSelectFile).toHaveBeenCalledWith("1_holdings/TCB.md");
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd ui && npx vitest run src/Control.test.tsx`
Expected: FAIL — `reportTree` prop not recognized, tree elements not rendered

- [ ] **Step 3: Implement frontend changes**

In `api.ts`:
- Add `Report.is_dir: boolean` field.
- Add `TreeNode = { type: "file" | "dir"; name: string; path?: string; label?: string; children?: TreeNode[] }`.
- Add `getReportTree(name: string): Promise<TreeNode[]>` → `GET /api/reports/${name}/tree`.
- Add `getReportFile(name: string, path: string): Promise<{content: string}>` → `GET /api/reports/${name}/${path}`.

In `Control.tsx`:
- Add `reportTree?: TreeNode[]` and `onSelectFile?: (path: string) => void` props to `ControlView`.
- In the reports sidebar: when `reportTree` is set, render a tree view instead of the flat report
  content. Each dir node is collapsible (CSS + React state). Each file node is clickable.
- The `Control` (data-fetching) component: when a directory report is selected, fetch its tree,
  auto-select `_index.md`, and on file click fetch that file's content.
- Breadcrumb above content area: `Report name > folder > file`.

In `styles.css`:
- `.report-tree` container, `.tree-folder` collapsible with CSS `details`/`summary` or
  `max-height` toggle, `.tree-file` clickable, indent per nesting level.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd ui && npx vitest run`
Expected: all Vitest tests pass

- [ ] **Step 5: Build check**

Run: `cd ui && npm run build`
Expected: build succeeds with no errors

- [ ] **Step 6: Commit**

```bash
git add ui/src/api.ts ui/src/Control.tsx ui/src/Control.test.tsx ui/src/styles.css ui/src/fixtures.ts
git commit -m "feat(ui): tree view for directory reports"
```
