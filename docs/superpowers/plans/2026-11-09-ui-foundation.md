# UI Foundation (Project A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local web UI (`tradingagents ui`) with three screens (Overview, Account, Status) that scans every 2 minutes in the session and pushes each result to the browser, read only.

**Architecture:** One process: FastAPI serves read-only `GET` routes, an SSE stream and the React build; a background thread (`ScanLoop`) runs the existing `scan.run` every 2 minutes in the session with the account read once per scan. Screens are built by pure functions (`views.py`, `pnl.py`) from the journal, the latest ranking, `market.db` and the loop's in-memory state.

**Tech Stack:** Python 3.13, FastAPI, uvicorn, pytest; React, TypeScript, Vite, Vitest, Testing Library, lightweight-charts v5.

**Spec:** `docs/superpowers/specs/2026-11-09-ui-foundation-design.md`

## Project rules every task follows

- Read `CLAUDE.md` at the repo root first. Code, identifiers and docstrings in English; text shown to the user in Vietnamese.
- **Do not commit.** The project commits only when the user asks. Leave changes in the working tree.
- **Do not touch** `tradingagents/llm_clients/`, `tradingagents/services.py`, `tests/test_services.py`, or the `services`/`up`/`down`/`status` parts of `cli/main.py`: they are the user's pending work.
- Tests never reach the network; fakes are passed as parameters. `tests/conftest.py` already isolates paths.
- Run Python with `.venv/bin/python`. Lint with `uvx ruff check tradingagents cli tests` (5 old warnings in screen.py, screen_backtest.py, test_screen.py, test_vnstock_source.py are expected; add none).

## File map

| File | Create/Modify | Responsibility |
|---|---|---|
| `tradingagents/dataflows/vendors/tcbs.py` | Modify | Split `portfolio_from_book(data)` out of `portfolio()` |
| `tradingagents/scan.py` | Modify | `index_levels` dates; `Scan.quotes`; `scans.points` in the journal |
| `tradingagents/ui/__init__.py` | Create | Package marker |
| `tradingagents/ui/pnl.py` | Create | Profit and loss, pure |
| `tradingagents/ui/scanloop.py` | Create | Background scan every 2 minutes |
| `tradingagents/ui/views.py` | Create | Data for each screen, pure over records |
| `tradingagents/ui/app.py` | Create | FastAPI app, SSE, static build |
| `cli/main.py` | Modify | `tradingagents ui` command |
| `pyproject.toml`, `.gitignore` | Modify | `ui` extra; ignore `ui/node_modules`, `ui/dist` |
| `ui/` | Create | React app: Overview, Account, Status |
| `tests/test_tcbs.py`, `tests/test_scan.py` | Modify | New tests |
| `tests/test_ui_pnl.py`, `tests/test_ui_scanloop.py`, `tests/test_ui_views.py`, `tests/test_ui_app.py` | Create | Backend tests |
| `HUONG_DAN.md`, `CLAUDE.md`, `docs/codegraph/*` | Modify | Docs |

## Models per task

| Task | Model |
|---|---|
| 1 tcbs split | haiku |
| 2 scan additions | sonnet |
| 3 pnl | haiku |
| 4 scanloop | sonnet |
| 5 views | sonnet |
| 6 app + CLI | sonnet |
| 7 frontend scaffold | sonnet |
| 8 Overview screen | sonnet |
| 9 Account + Status screens | sonnet |
| 10 docs | haiku |
| Reviews (spec, quality, final) | opus |

---

### Task 1: `tcbs.portfolio_from_book`

**Files:**
- Modify: `tradingagents/dataflows/vendors/tcbs.py` (function `portfolio`, around line 757)
- Test: `tests/test_tcbs.py` (append)

- [ ] **Step 1: Write the failing tests** (append to `tests/test_tcbs.py`; check the file's existing imports and add `pytest` / `VendorUnavailableError` imports only if missing — `VendorUnavailableError` lives in `tradingagents.dataflows.errors`)

```python
@pytest.mark.unit
def test_a_book_read_once_gives_the_portfolio():
    data = {"accounts": [
        {"accountNo": "1", "error": None, "cash": 400_000.0, "holdings": [
            {"symbol": "TCB", "stock": True, "quantity": 400.0, "avgPrice": 23_000.0},
            {"symbol": "BOND1", "stock": False, "quantity": 5.0, "avgPrice": 100_000.0}]},
        {"accountNo": "2", "error": None, "cash": 3_969.0, "holdings": [
            {"symbol": "TCB", "stock": True, "quantity": 33.0, "avgPrice": 21_800.0}]}],
        "derivatives": {}}
    book = tcbs.portfolio_from_book(data)
    [tcb] = book.positions
    assert tcb.ticker == "TCB" and tcb.quantity == 433
    assert tcb.average_price == pytest.approx((400 * 23_000 + 33 * 21_800) / 433)
    assert book.cash == 403_969


@pytest.mark.unit
def test_a_partial_book_is_refused():
    data = {"accounts": [{"accountNo": "1", "error": "timeout", "cash": None, "holdings": []}], "derivatives": {}}
    with pytest.raises(VendorUnavailableError, match="could not serve the whole book"):
        tcbs.portfolio_from_book(data)
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/test_tcbs.py -q -k "book_read_once or partial_book"`
Expected: FAIL with `AttributeError: module ... has no attribute 'portfolio_from_book'`

- [ ] **Step 3: Split the function.** Replace the head of `portfolio()` so it reads:

```python
def portfolio():
    """The signed-in account's book as a ``PortfolioContext`` for a run: positions
    summed across the stock sub-accounts (average price weighted by quantity),
    cash summed, in VND. Raises when any sub-account could not be read, since a
    partial book would misstate the position."""
    return portfolio_from_book(book())


def portfolio_from_book(data: dict):
    """``portfolio()`` from a book already read with ``book()``, so a caller that keeps the
    book (the UI's scan) reads the account once."""
    from tradingagents.portfolio import PortfolioContext, Position

    failed = [a for a in data["accounts"] if a["error"]]
```

The rest of the old body (from `if failed:` to the final `return PortfolioContext(...)`) moves unchanged into `portfolio_from_book`. Delete the old `data = book()` line.

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_tcbs.py -q`
Expected: all pass (the existing `portfolio()` tests too).

---

### Task 2: scan records prices, quotes and index dates

**Files:**
- Modify: `tradingagents/scan.py` (`Scan` dataclass ~line 57, `index_levels` ~line 102, `run` ~line 244)
- Test: `tests/test_scan.py` (append)

- [ ] **Step 1: Write the failing test** (append to `tests/test_scan.py`; helpers `_watch`, `_q`, `_book`, `daily` already exist there)

```python
@pytest.mark.unit
def test_a_scan_keeps_its_prices_its_quotes_and_the_index_s_date(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, TCB=100)
    table = lambda: {"TCB": _q(21_000, 21_200), "ZZZ": _q(50_000)}  # noqa: E731
    first = scan.run(config, "VN30", book, table=table, index_bars=lambda c, t: bars)
    scan.run(config, "VN30", book, table=table, index_bars=lambda c, t: bars)
    points = daily.read_day(config, "VN30", "2026-11-04")["scans"]["points"]
    assert len(points) == 2 and points[0] == {"at": "09:50", "prices": {"TCB": 21_000}}   # ZZZ: neither held nor planned
    assert first.quotes["TCB"]["price"] == 21_000 and first.quotes["TCB"]["ref"] == 21_200
    assert "ZZZ" not in first.quotes
    assert first.indices["VN30"]["date"] == "2026-11-04"
```

- [ ] **Step 2: Run it to see it fail**

Run: `.venv/bin/python -m pytest tests/test_scan.py -q -k keeps_its_prices`
Expected: FAIL with `KeyError: 'points'`

- [ ] **Step 3: Implement**

In the `Scan` dataclass, after `news: list = field(default_factory=list)`, add:

```python
    quotes: dict[str, dict] = field(default_factory=dict)   # the live quotes of the listings held or planned
```

In `index_levels`, change the line that builds `out[code]` to:

```python
        out[code] = {"last": last, "prev": prev, "change": last / prev - 1 if prev else None,
                     "date": pd.Timestamp(b["Date"].iloc[-1]).date().isoformat()}
```

In `run`, right after `result = Scan(basket.upper(), day, now.strftime("%H:%M"), indices, width, rows, alerts, replan)`, add:

```python
    result.quotes = {s: live[s] for s in symbols if s in live}
```

In `run`, replace the line `kept.update(runs=kept["runs"] + 1, last_at=result.at, replan=replan, width=width, indices=indices)` with:

```python
    points = (kept.get("points") or []) + [
        {"at": result.at, "prices": {s: q["price"] for s, q in result.quotes.items() if q.get("price")}}]
    kept.update(runs=kept["runs"] + 1, last_at=result.at, replan=replan, width=width, indices=indices, points=points)
```

Update the module docstring's paragraph about the journal by appending one sentence after "Alerts are kept in the day's journal under ``scans``, so a later scan marks only what is new,": " and each scan's prices of the listings held or planned are kept under ``scans.points`` for the UI's charts,". Keep the sentence grammatical.

- [ ] **Step 4: Run the scan tests**

Run: `.venv/bin/python -m pytest tests/test_scan.py tests/test_telegram_bot.py tests/test_daily.py -q`
Expected: all pass.

---

### Task 3: `pnl.py`

**Files:**
- Create: `tradingagents/ui/__init__.py`, `tradingagents/ui/pnl.py`
- Test: `tests/test_ui_pnl.py`

- [ ] **Step 1: Write the failing tests** — create `tests/test_ui_pnl.py`:

```python
"""The UI's profit and loss on the real account, checked on the account's numbers of 2026-11-06."""

import pytest

from tradingagents.ui import pnl

CASH = 403_969.0


def _book():
    rows = [("HDB", 5, 21_806, 22_500, 22_450, None), ("MWG", 5, 72_222, 73_700, 75_000, None),
            ("MSN", 2, 68_921, 73_000, 71_600, None), ("GAS", 5, 75_522, 74_100, 74_600, 73_000),
            ("TCB", 433, 22_909, 21_650, 21_950, 20_350), ("TCX", 10, 28_957, 29_000, 28_900, None)]
    return [pnl.Holding(symbol=s, shares=n, cost=c, price=p, ref=r, stop=stop) for s, n, c, p, r, stop in rows]


@pytest.mark.unit
def test_the_account_s_gain_today_and_if_sold_now():
    t = pnl.table(_book(), CASH)
    tcb = next(r for r in t["rows"] if r["symbol"] == "TCB")
    assert tcb["unrealized"] == pytest.approx(-545_147) and tcb["unrealized_pct"] == pytest.approx(-0.05496, abs=1e-4)
    assert tcb["at_stop"] == pytest.approx(-1_108_047) and tcb["weight"] == pytest.approx(0.8471, abs=1e-4)
    assert t["capital"] == pytest.approx(11_065_919) and t["stocks"] == pytest.approx(10_661_950)
    assert t["unrealized"] == pytest.approx(-532_809) and t["unrealized_pct"] == pytest.approx(-532_809 / 11_194_759)
    assert t["day"] == pytest.approx(-134_850)
    assert t["sell_costs"] == pytest.approx(26_654.875) and t["if_sold"] == pytest.approx(-559_463.875)
    assert t["complete"] is True
    assert next(r for r in t["rows"] if r["symbol"] == "MWG")["at_stop"] is None       # no stop: no guess


@pytest.mark.unit
def test_today_s_buys_count_from_their_price_and_sales_from_the_reference():
    h = pnl.Holding(symbol="X", shares=15, cost=100, price=102, ref=100)
    fills = [{"symbol": "X", "side": "buy", "shares": 5, "price": 101},
             {"symbol": "X", "side": "sell", "shares": 4, "price": 103},
             {"symbol": "Y", "side": "buy", "shares": 9, "price": 1}]
    assert pnl.day_change(h, fills) == pytest.approx((102 - 100) * 10 + (102 - 101) * 5 + (103 - 100) * 4)


@pytest.mark.unit
def test_a_missing_price_is_left_out_not_guessed():
    book = _book()
    book[0].price = None
    t = pnl.table(book, CASH)
    hdb = t["rows"][0]
    assert hdb["unrealized"] is None and hdb["value"] is None and hdb["day"] is None
    assert t["complete"] is False and t["unrealized"] == pytest.approx(-532_809 - 3_470)


@pytest.mark.unit
def test_what_if_a_price_changes():
    t = pnl.whatif(_book(), CASH, price={"TCB": 21_000})
    tcb = next(r for r in t["rows"] if r["symbol"] == "TCB")
    assert tcb["price"] == 21_000 and tcb["unrealized"] == pytest.approx(-826_597)
    assert tcb["change"] == pytest.approx(-281_450) and tcb["weight"] == pytest.approx(0.8432, abs=1e-4)
    assert t["unrealized"] == pytest.approx(-814_259) and t["change"] == pytest.approx(-281_450)


@pytest.mark.unit
def test_one_move_per_listing_price_then_percent_then_all():
    t = pnl.whatif(_book(), CASH, all_pct=-10, pct={"TCB": 0, "HDB": 10}, price={"HDB": 20_000})
    rows = {r["symbol"]: r for r in t["rows"]}
    assert rows["HDB"]["price"] == 20_000                                     # the price wins
    assert rows["TCB"]["price"] == 21_650                                     # its own 0% replaces the -10%
    assert rows["MWG"]["price"] == pytest.approx(73_700 * 0.9)


@pytest.mark.unit
def test_the_book_is_summed_across_sub_accounts():
    data = {"accounts": [
        {"accountNo": "1", "error": None, "cash": 400_000.0, "holdings": [
            {"symbol": "TCB", "stock": True, "quantity": 400.0, "available": 400.0, "settling": 0.0,
             "avgPrice": 23_000.0, "currentPrice": 21_650.0},
            {"symbol": "BOND1", "stock": False, "quantity": 5.0, "avgPrice": 100_000.0}]},
        {"accountNo": "2", "error": None, "cash": 3_969.0, "holdings": [
            {"symbol": "TCB", "stock": True, "quantity": 33.0, "available": 13.0, "settling": 20.0,
             "avgPrice": 21_800.0, "currentPrice": 21_650.0}]}]}
    [tcb] = pnl.holdings_from_book(data)
    assert tcb["symbol"] == "TCB" and tcb["shares"] == 433 and tcb["available"] == 413 and tcb["settling"] == 20
    assert tcb["cost"] == pytest.approx((400 * 23_000 + 33 * 21_800) / 433) and tcb["price"] == 21_650
    assert pnl.cash_from_book(data) == 403_969 and pnl.cash_from_book({"accounts": []}) is None
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/test_ui_pnl.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'tradingagents.ui'`

- [ ] **Step 3: Implement.** Create `tradingagents/ui/__init__.py`:

```python
"""The local web UI: an overview of the market and the plan, the real account's profit and loss,
and the system's state, read only, with a scan every two minutes in the session."""
```

Create `tradingagents/ui/pnl.py`:

```python
"""Profit and loss of the real account, for the UI: computed by code from TCBS's numbers, never
by a model. Prices are in VND; a number that is missing leaves its result None, never a guess."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass
class Holding:
    symbol: str
    shares: float
    cost: float | None                       # average cost price
    price: float | None                      # the last scan's match in the session, else the close
    ref: float | None = None                 # the reference: the last close before today
    available: float | None = None           # the part that can be sold now
    settling: float | None = None            # the part still arriving (T+2)
    stop: float | None = None                # from the latest holdings review
    zone: tuple[float, float] | None = None  # the plan's entry zone


def holdings_from_book(data: dict) -> list[dict]:
    """The stock holdings of ``tcbs.book()`` summed across its sub-accounts, by symbol: shares,
    available, settling, cost (weighted by quantity) and TCBS's price."""
    totals: dict[str, dict] = {}
    for account in data.get("accounts") or []:
        for h in account.get("holdings") or []:
            if not h.get("stock"):
                continue
            slot = totals.setdefault(h["symbol"], {"symbol": h["symbol"], "shares": 0.0, "available": 0.0,
                                                   "settling": 0.0, "price": h.get("currentPrice"),
                                                   "spent": 0.0, "priced": 0.0})
            slot["shares"] += h["quantity"]
            slot["available"] += h.get("available") or 0.0
            slot["settling"] += h.get("settling") or 0.0
            if h.get("avgPrice") is not None:
                slot["spent"] += h["avgPrice"] * h["quantity"]
                slot["priced"] += h["quantity"]
    out = []
    for symbol in sorted(totals):
        slot = totals[symbol]
        spent, priced = slot.pop("spent"), slot.pop("priced")
        out.append({**slot, "cost": spent / priced if priced else None})
    return out


def cash_from_book(data: dict) -> float | None:
    """The cash of the book's sub-accounts summed; None when none reports any."""
    values = [a["cash"] for a in data.get("accounts") or [] if a.get("cash") is not None]
    return sum(values) if values else None


def unrealized(h: Holding) -> float | None:
    if h.price is None or h.cost is None:
        return None
    return (h.price - h.cost) * h.shares


def day_change(h: Holding, fills: list[dict]) -> float | None:
    """Today's change: the shares held since yesterday from the reference, those bought today
    from their price, and those sold today from the reference to their price."""
    if h.price is None or h.ref is None:
        return None
    mine = [f for f in fills if f["symbol"] == h.symbol]
    bought = [f for f in mine if f["side"] == "buy"]
    sold = [f for f in mine if f["side"] == "sell"]
    change = (h.price - h.ref) * (h.shares - sum(f["shares"] for f in bought))
    change += sum((h.price - f["price"]) * f["shares"] for f in bought)
    change += sum((f["price"] - h.ref) * f["shares"] for f in sold)
    return change


def table(holdings: list[Holding], cash: float | None, fills=(), fee_pct: float = 0.15,
          tax_pct: float = 0.1) -> dict:
    """Each holding's row and the account's totals; ``complete`` is False when a holding has no
    price or no cost, and the totals then leave it out."""
    fills = list(fills)
    stocks = sum(h.price * h.shares for h in holdings if h.price is not None)
    capital = stocks + (cash or 0.0)
    rows = []
    for h in holdings:
        value = h.price * h.shares if h.price is not None else None
        gain = unrealized(h)
        basis = h.cost * h.shares if h.cost is not None else None
        rows.append({"symbol": h.symbol, "shares": h.shares, "available": h.available, "settling": h.settling,
                     "cost": h.cost, "price": h.price, "ref": h.ref, "value": value,
                     "day": day_change(h, fills), "unrealized": gain,
                     "unrealized_pct": gain / basis if gain is not None and basis else None,
                     "weight": value / capital if value is not None and capital else None,
                     "stop": h.stop,
                     "at_stop": (h.stop - h.cost) * h.shares if h.stop is not None and h.cost is not None else None,
                     "zone": list(h.zone) if h.zone else None})
    known = [r for r in rows if r["unrealized"] is not None]
    gain = sum(r["unrealized"] for r in known)
    basis = sum(r["cost"] * r["shares"] for r in known)
    days = [r["day"] for r in rows if r["day"] is not None]
    sell_costs = stocks * (fee_pct + tax_pct) / 100
    return {"rows": rows, "capital": capital, "stocks": stocks, "cash": cash,
            "unrealized": gain, "unrealized_pct": gain / basis if basis else None,
            "day": sum(days) if days else None, "sell_costs": sell_costs, "if_sold": gain - sell_costs,
            "complete": len(known) == len(rows)}


def whatif(holdings: list[Holding], cash: float | None, fills=(), fee_pct: float = 0.15, tax_pct: float = 0.1,
           all_pct: float | None = None, pct: dict[str, float] | None = None,
           price: dict[str, float] | None = None) -> dict:
    """``table`` after moving prices: each listing takes one move from its price now, its own
    ``price`` if given, else its own ``pct``, else ``all_pct``. Each row and the total carry
    ``change``, the difference in unrealized gain from now."""
    pct, price = pct or {}, price or {}
    moved = []
    for h in holdings:
        p = h.price
        if h.symbol in price:
            p = price[h.symbol]
        elif p is not None and h.symbol in pct:
            p = p * (1 + pct[h.symbol] / 100)
        elif p is not None and all_pct is not None:
            p = p * (1 + all_pct / 100)
        moved.append(replace(h, price=p))
    before = table(holdings, cash, fills, fee_pct, tax_pct)
    after = table(moved, cash, fills, fee_pct, tax_pct)
    for row, was in zip(after["rows"], before["rows"], strict=True):
        both = row["unrealized"] is not None and was["unrealized"] is not None
        row["change"] = row["unrealized"] - was["unrealized"] if both else None
    after["change"] = after["unrealized"] - before["unrealized"]
    return after
```

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_ui_pnl.py -q`
Expected: 6 passed.

---

### Task 4: `scanloop.py`

**Files:**
- Create: `tradingagents/ui/scanloop.py`
- Test: `tests/test_ui_scanloop.py`

- [ ] **Step 1: Write the failing tests** — create `tests/test_ui_scanloop.py`:

```python
"""The UI's scan: every two minutes in the session, never on a weekend or a holiday, a failure
kept and tried again at the next beat, and never the model's review."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from tradingagents import rank
from tradingagents.ui.scanloop import ScanLoop

MONDAY = datetime(2026, 11, 9, 9, 50, tzinfo=rank.HANOI)
BOOK = {"accounts": [{"accountNo": "1", "error": None, "cash": 100.0,
                      "holdings": [{"symbol": "TCB", "stock": True, "quantity": 10.0, "avgPrice": 20_000.0}]}],
        "derivatives": {}}


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def _loop(clock, index_date="2026-11-09", fail=None, book=None):
    calls = []

    def run(config, basket, portfolio, **kw):
        calls.append({"portfolio": portfolio, **kw})
        if fail and fail():
            raise RuntimeError("TCBS 500")
        return SimpleNamespace(day=clock().date().isoformat(), indices={"VN30": {"date": index_date}}, quotes={})

    def read_book():
        if book is not None:
            return book()
        return BOOK

    loop = ScanLoop({"results_dir": "/unused"}, "VN30", now=clock, run=run, read_book=read_book,
                    matches=lambda: [])
    return loop, calls


@pytest.mark.unit
def test_it_scans_every_two_minutes_in_the_session_only():
    clock = Clock(MONDAY)
    loop, calls = _loop(clock)
    assert loop.tick() is True and len(calls) == 1
    clock.now = MONDAY + timedelta(minutes=1)
    assert loop.tick() is False
    clock.now = MONDAY + timedelta(minutes=2)
    assert loop.tick() is True and len(calls) == 2 and loop.version == 2
    for when in (datetime(2026, 11, 9, 8, 59, tzinfo=rank.HANOI), datetime(2026, 11, 9, 15, 0, tzinfo=rank.HANOI),
                 datetime(2026, 11, 7, 10, 0, tzinfo=rank.HANOI)):              # before, after, a Saturday
        clock.now = when
        assert loop.tick() is False
    assert all("review" not in c for c in calls)


@pytest.mark.unit
def test_the_account_is_read_once_and_handed_to_the_scan():
    clock = Clock(MONDAY)
    loop, calls = _loop(clock)
    loop.tick()
    assert calls[0]["portfolio"].positions[0].ticker == "TCB" and callable(calls[0]["capture"])
    assert loop.state.book == BOOK and loop.state.book_at == MONDAY and loop.state.book_error == ""


@pytest.mark.unit
def test_without_the_account_the_scan_still_reads_the_market():
    clock = Clock(MONDAY)

    def no_sign_in():
        raise RuntimeError("TCBS is not signed in")

    loop, calls = _loop(clock, book=no_sign_in)
    loop.tick()
    assert calls[0]["portfolio"] is None and calls[0]["capture"] is None
    assert loop.state.book_error == "TCBS is not signed in" and loop.state.last_ok == MONDAY


@pytest.mark.unit
def test_failures_are_kept_and_turn_red_after_three():
    clock = Clock(MONDAY)
    failing = [True, True, True, False]
    loop, _calls = _loop(clock, fail=lambda: failing.pop(0))
    for i in range(3):
        clock.now = MONDAY + timedelta(minutes=2 * i)
        loop.tick()
    assert loop.state.failures == 3 and loop.red() and loop.state.error == "TCBS 500" and loop.version == 3
    clock.now = MONDAY + timedelta(minutes=6)
    loop.tick()
    assert loop.state.failures == 0 and not loop.red() and loop.state.error == ""


@pytest.mark.unit
def test_a_holiday_stops_the_scans_for_the_day():
    early = datetime(2026, 11, 9, 9, 10, tzinfo=rank.HANOI)
    clock = Clock(early)
    loop, calls = _loop(clock, index_date="2026-11-06")
    loop.tick()
    assert loop.state.no_session is None                         # before 09:20 the index may not have traded yet
    clock.now = datetime(2026, 11, 9, 9, 25, tzinfo=rank.HANOI)
    loop.tick()
    assert loop.state.no_session == "2026-11-09"
    clock.now = datetime(2026, 11, 9, 9, 40, tzinfo=rank.HANOI)
    assert loop.tick() is False and len(calls) == 2 and not loop.stale(clock.now)


@pytest.mark.unit
def test_a_machine_that_slept_scans_once_on_waking_and_shows_stale_data_before():
    clock = Clock(MONDAY)
    loop, calls = _loop(clock)
    loop.tick()
    assert not loop.stale(MONDAY + timedelta(minutes=4))
    assert loop.stale(MONDAY + timedelta(minutes=6))
    clock.now = MONDAY + timedelta(hours=1, minutes=40)
    assert loop.tick() is True and loop.tick() is False and len(calls) == 2
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/test_ui_scanloop.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'tradingagents.ui.scanloop'`

- [ ] **Step 3: Implement** — create `tradingagents/ui/scanloop.py`:

```python
"""The UI's scan: ``scan.run`` every two minutes in the session, inside the UI's process.

Each scan reads the account once (``tcbs.book()``), hands the scan the summed portfolio and the
day's matches, and keeps the book and the scan's result in memory for the screens; what the scan
records goes to the journal as with ``tradingagents scan``. It never asks for the review, so it
calls no model. A failure is kept with its time and tried again at the next beat, never sooner;
a weekend is skipped, and a day whose index has not traded by 09:20 is taken for a holiday."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from tradingagents import rank

logger = logging.getLogger(__name__)

EVERY = timedelta(minutes=2)
STALE = timedelta(minutes=5)       # in the session, data older than this is shown as stale
RED_AFTER = 3                      # failures in a row that turn the banner red
HOLIDAY_CHECK = time(9, 20)        # an index with no bar of the day by then: no session today
TICK_S = 15                        # how often the thread looks at the clock


@dataclass
class LoopState:
    last_try: datetime | None = None
    last_ok: datetime | None = None
    error: str = ""
    failures: int = 0
    no_session: str | None = None   # a day found to have no session
    book: dict | None = None        # the last whole book read (``tcbs.book()``)
    book_at: datetime | None = None
    book_error: str = ""
    result: object | None = None    # the last scan's ``scan.Scan``


def _no_session(result, day: str) -> bool:
    dates = [v.get("date") for v in (getattr(result, "indices", None) or {}).values() if v.get("date")]
    return bool(dates) and all(d < day for d in dates)


class ScanLoop:
    def __init__(self, config: dict, basket: str = "VN30", *, now: Callable[[], datetime] | None = None,
                 run: Callable | None = None, read_book: Callable | None = None, matches: Callable | None = None,
                 every: timedelta = EVERY):
        if run is None:
            from tradingagents import scan

            run = scan.run
        if read_book is None or matches is None:
            from tradingagents.dataflows.vendors import tcbs

            read_book, matches = read_book or tcbs.book, matches or tcbs.all_matches
        self.config, self.basket, self.every = config, basket, every
        self._now, self._run, self._read_book, self._matches = now or rank.hanoi_now, run, read_book, matches
        self.state = LoopState()
        self.version = 0                # bumped after every scan, good or failed; the SSE stream watches it
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def in_session(self, now: datetime) -> bool:
        day = now.date().isoformat()
        return now.weekday() < 5 and self.state.no_session != day and rank.session_open(day, now)

    def due(self, now: datetime) -> bool:
        return self.in_session(now) and (self.state.last_try is None or now - self.state.last_try >= self.every)

    def stale(self, now: datetime) -> bool:
        return self.in_session(now) and (self.state.last_ok is None or now - self.state.last_ok > STALE)

    def red(self) -> bool:
        return self.state.failures >= RED_AFTER

    def tick(self) -> bool:
        """Scan if one is due; True when it did."""
        now = self._now()
        if not self.due(now):
            return False
        self.scan_once(now)
        return True

    def scan_once(self, now: datetime) -> None:
        from tradingagents.dataflows.vendors import tcbs

        with self._lock:
            s = self.state
            s.last_try, portfolio = now, None
            try:
                data = self._read_book()
                portfolio = tcbs.portfolio_from_book(data)
                s.book, s.book_at, s.book_error = data, now, ""
            except Exception as exc:  # noqa: BLE001 — the market is still read without the account
                s.book_error = str(exc)
            try:
                result = self._run(self.config, self.basket, portfolio,
                                   capture=self._matches if portfolio is not None else None)
            except Exception as exc:  # noqa: BLE001 — kept and tried again at the next beat
                s.failures, s.error = s.failures + 1, str(exc)
                logger.warning("The UI's scan failed (%d in a row): %s", s.failures, exc)
            else:
                s.failures, s.error, s.last_ok, s.result = 0, "", now, result
                day = now.date().isoformat()
                if now.time() >= HOLIDAY_CHECK and _no_session(result, day):
                    s.no_session = day
            self.version += 1

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="ui-scan", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:  # noqa: BLE001 — the thread must outlive any one scan
                logger.exception("The UI's scan loop failed")
            if self._stop.wait(TICK_S):
                return
```

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_ui_scanloop.py -q`
Expected: 6 passed.

---

### Task 5: `views.py`

**Files:**
- Create: `tradingagents/ui/views.py`
- Test: `tests/test_ui_views.py`

- [ ] **Step 1: Write the failing tests** — create `tests/test_ui_views.py`:

```python
"""What each screen shows, from the records and the scan loop's latest reading."""

import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from tradingagents import collect, daily, rank
from tradingagents.ui import views
from tradingagents.ui.scanloop import LoopState

DAY = "2026-11-09"
IN_SESSION = datetime(2026, 11, 9, 10, 0, tzinfo=rank.HANOI)
AFTER = datetime(2026, 11, 9, 16, 0, tzinfo=rank.HANOI)


def _records(config):
    for day, closes, prices in (("2026-11-05", {"VNINDEX": 1740.73, "VN30": 1865.23}, {"TCB": 21_950, "HDB": 22_450}),
                                ("2026-11-06", {"VNINDEX": 1725.36, "VN30": 1846.39}, {"TCB": 21_650, "HDB": 22_500})):
        daily.write_day(config, "VN30", day, "evening", {
            "breadth": {"above_ma50": 0.33, "above_ma200": 0.23, "up_20d": 0.53, "foreign_net": -0.057},
            "closes": closes, "rerank": [],
            "plan": {"ranked_on": "2026-11-03", "exposure_pct": 30.0, "triggers": {"1": None, "cut": None}},
            "account": {"cash": 403_969.0, "positions": {
                "TCB": {"shares": 433.0, "price": prices["TCB"], "cost": 22_909.0},
                "HDB": {"shares": 5.0, "price": prices["HDB"], "cost": 21_806.0}}},
            "holdings_review": {"positions": [{"symbol": "TCB", "stop": 20_350.0}]}})
    daily.write_day(config, "VN30", "2026-11-06", "morning", {
        "world": [{"name": "Bitcoin", "symbol": "BTC-USD", "kind": "price", "close": 75_942.0, "change": -0.0555,
                   "change_5": -0.0193, "change_20": -0.0682, "date": "2026-11-05"}]})
    folder = rank.rankings_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "VN30_2026-11-03_075537.json").write_text(json.dumps({
        "as_of": "2026-11-03", "stance": {"stance": "defensive", "exposure_pct": 30.0, "target_pct": 90.0},
        "picks": [{"symbol": "HDB", "entry_zone": "21.600-22.000", "stop": "20.700"},
                  {"symbol": "GAS", "entry_zone": "75.500-77.500", "stop": "73.000"}]}))


def _live(config):
    daily.write_top(config, "VN30", DAY, "scans", {
        "runs": 2, "last_at": "09:58", "replan": [],
        "indices": {"VNINDEX": {"last": 1730.0, "prev": 1725.36, "change": 0.0027, "date": DAY}},
        "width": {"listings": 30, "up": 0.4, "down": 0.5, "foreign_net": 0.01},
        "alerts": [{"at": "09:56", "level": "watch", "symbol": "TCB", "kind": "to_sell", "message": "cần bán"},
                   {"at": "09:58", "level": "info", "symbol": "HDB", "kind": "in_zone", "message": "trong vùng mua"}],
        "points": [{"at": "09:56", "prices": {"TCB": 21_700, "HDB": 22_400}},
                   {"at": "09:58", "prices": {"TCB": 21_750, "HDB": 22_450}}]})
    book = {"accounts": [{"accountNo": "1", "error": None, "cash": 403_969.0, "holdings": [
        {"symbol": "TCB", "stock": True, "quantity": 433.0, "available": 433.0, "settling": 0.0,
         "avgPrice": 22_909.0, "currentPrice": 21_700.0}]}]}
    result = SimpleNamespace(day=DAY, quotes={"TCB": {"price": 21_750.0, "ref": 21_650.0}})
    state = LoopState(last_try=IN_SESSION, last_ok=IN_SESSION, book=book, book_at=IN_SESSION, result=result)
    return SimpleNamespace(state=state, every=views.EVERY, in_session=lambda now: True,
                           stale=lambda now: False, red=lambda: False)


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


@pytest.mark.unit
def test_after_the_close_the_screens_read_the_evening(config):
    _records(config)
    o = views.overview(config, "VN30", None, AFTER)
    vni = o["indices"]["VNINDEX"]
    assert (vni["last"], vni["prev"], vni["kind"], vni["as_of"]) == (1725.36, 1740.73, "close", "2026-11-06")
    assert vni["change"] == pytest.approx(1725.36 / 1740.73 - 1)
    assert o["plan"]["stance"] == "defensive" and o["plan"]["exposure_pct"] == 30.0
    assert o["world"][0]["name"] == "Bitcoin" and o["breadth"]["above_ma50"] == 0.33
    assert o["scan"] == {"running": False}
    a = o["account"]
    assert a["source"] == "close" and a["as_of"] == "2026-11-06"
    assert a["unrealized"] == pytest.approx((21_650 - 22_909) * 433 + (22_500 - 21_806) * 5)
    assert a["day"] == pytest.approx((21_650 - 21_950) * 433 + (22_500 - 22_450) * 5)
    tiles = {t["symbol"]: t for t in o["tiles"]}
    assert list(tiles) == ["TCB", "HDB", "GAS"] and tiles["HDB"]["zone"] == [21_600, 22_000]
    assert tiles["TCB"]["stop"] == 20_350 and tiles["GAS"]["held"] is False


@pytest.mark.unit
def test_in_the_session_the_screens_read_the_scan(config):
    _records(config)
    loop = _live(config)
    o = views.overview(config, "VN30", loop, IN_SESSION)
    assert o["indices"]["VNINDEX"]["kind"] == "live" and o["indices"]["VNINDEX"]["last"] == 1730.0
    assert [a["symbol"] for a in o["alerts"]] == ["HDB", "TCB"]                         # newest first
    assert o["width"]["up"] == 0.4
    tiles = {t["symbol"]: t for t in o["tiles"]}
    assert tiles["TCB"]["points"] == [["09:56", 21_700], ["09:58", 21_750]] and tiles["TCB"]["kind"] == "live"
    assert tiles["TCB"]["alert"] is True and tiles["HDB"]["alert"] is False             # info is not worth a frame
    a = views.account(config, "VN30", loop, IN_SESSION)
    [tcb] = a["rows"]
    assert a["source"] == "live" and tcb["price"] == 21_750 and tcb["ref"] == 21_650 and tcb["available"] == 433
    assert tcb["day"] == pytest.approx(100 * 433) and tcb["stop"] == 20_350
    assert o["scan"]["running"] is True and o["scan"]["next_at"] == "10:02"


@pytest.mark.unit
def test_what_if_goes_through_the_account(config):
    _records(config)
    a = views.account(config, "VN30", None, AFTER, moves={"all_pct": None, "pct": {}, "price": {"TCB": 21_000}})
    tcb = next(r for r in a["rows"] if r["symbol"] == "TCB")
    assert tcb["unrealized"] == pytest.approx((21_000 - 22_909) * 433) and a["change"] == pytest.approx(-650 * 433)


@pytest.mark.unit
def test_after_the_session_the_tiles_read_the_collected_minutes(config):
    _records(config)
    conn = collect.connect(config)
    conn.executemany("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)",
                     [("TCB", "2026-11-06 09:15", "2026-11-06", 21_650, 21_650, 21_650, 21_650, 100),
                      ("TCB", "2026-11-06 09:16", "2026-11-06", 21_700, 21_700, 21_700, 21_700, 100)])
    conn.commit()
    conn.close()
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", None, AFTER)["tiles"]}
    assert tiles["TCB"]["points"] == [["09:15", 21_650], ["09:16", 21_700]] and tiles["TCB"]["kind"] == "close"


@pytest.mark.unit
def test_empty_records_say_what_to_run(config):
    o = views.overview(config, "VN30", None, AFTER)
    assert o["indices"] == {} and o["plan"] is None and o["tiles"] == [] and o["alerts"] == []
    assert "tradingagents evening" in o["account"]["message"]


@pytest.mark.unit
def test_the_status_reads_the_sign_in_and_the_last_collect(config, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "token_claims", lambda: {"exp": AFTER.timestamp() + 1800})
    monkeypatch.setattr(tcbs, "signed_in", lambda: True)
    conn = collect.connect(config)
    conn.execute("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                 "VALUES ('TCB', '2026-11-06', 'bars', 'ok', 10, 1, '', '2026-11-06T16:34:18')")
    conn.commit()
    conn.close()
    s = views.status({**config, "docgraph_url": "http://127.0.0.1:8088"}, None, AFTER)
    assert s["tcbs"]["signed_in"] is True and s["tcbs"]["seconds_left"] == 1800
    assert s["docgraph"] == {"configured": True, "url": "http://127.0.0.1:8088"}
    assert s["collect"] == {"day": "2026-11-06", "at": "2026-11-06T16:34:18"}
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/test_ui_views.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'tradingagents.ui.views'`

- [ ] **Step 3: Implement** — create `tradingagents/ui/views.py`:

```python
"""What each screen of the UI shows: built from the records (the journal, the latest ranking,
``market.db``) and the scan loop's latest reading. Read only: nothing here writes, and every
price carries its time and whether it is a live match or a close."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from tradingagents import daily, executions, guard, paper, rank, scan
from tradingagents.ui import pnl
from tradingagents.ui.scanloop import EVERY

NO_ACCOUNT = ("Chưa có dữ liệu tài khoản: chạy `tradingagents evening VN30 --portfolio tcbs`, "
              "hoặc mở giao diện trong phiên.")
__all__ = ["EVERY", "account", "overview", "scan_status", "status"]


def _hm(t: datetime | None) -> str | None:
    return t.strftime("%H:%M") if t else None


def _evenings(days: list[tuple[str, dict]], day: str) -> list[tuple[str, dict]]:
    return [(d, b["evening"]) for d, b in days if d <= day and b.get("evening")]


def _latest(days: list[tuple[str, dict]], part: str, day: str) -> dict:
    return next((b[part] for d, b in reversed(days) if d <= day and b.get(part)), {})


def _ranking(config: dict, basket: str) -> dict:
    rankings = rank.load_rankings(config, basket)
    return rankings[-1][1] if rankings else {}


def _zones(ranking: dict) -> dict[str, list[float]]:
    out = {}
    for p in ranking.get("picks") or []:
        levels = rank.vnd_levels(p.get("entry_zone"))
        if len(levels) >= 2:
            out[p["symbol"]] = sorted(levels[:2])
    return out


def scan_status(loop, now: datetime) -> dict:
    if loop is None:
        return {"running": False}
    s, day = loop.state, now.date().isoformat()
    in_session = loop.in_session(now)
    return {"running": True, "in_session": in_session, "last_ok": _hm(s.last_ok), "last_try": _hm(s.last_try),
            "next_at": _hm(s.last_try + loop.every) if in_session and s.last_try else None,
            "error": s.error, "failures": s.failures, "red": loop.red(), "stale": loop.stale(now),
            "no_session": s.no_session == day, "book_error": s.book_error}


def account(config: dict, basket: str, loop, now: datetime, moves: dict | None = None) -> dict:
    """The real account's rows and totals (``pnl.table``), or after ``moves`` (``pnl.whatif``):
    in the session from the loop's book and quotes, else from the last evening's record."""
    day = now.date().isoformat()
    days = daily.journal(config, basket)
    state = loop.state if loop is not None else None
    result = state.result if state is not None else None
    quotes = (getattr(result, "quotes", None) or {}) if getattr(result, "day", None) == day else {}
    if state is not None and state.book is not None and state.book_at and state.book_at.date() == now.date():
        holdings = [pnl.Holding(symbol=r["symbol"], shares=r["shares"], cost=r["cost"],
                                price=(quotes.get(r["symbol"]) or {}).get("price") or r["price"],
                                ref=(quotes.get(r["symbol"]) or {}).get("ref"),
                                available=r["available"], settling=r["settling"])
                    for r in pnl.holdings_from_book(state.book)]
        cash, source, as_of = pnl.cash_from_book(state.book), "live", state.book_at.isoformat(timespec="minutes")
        fills = [{k: m[k] for k in ("symbol", "side", "shares", "price")}
                 for m in executions.kept(dict(days).get(day, {}))]
    else:
        evenings = _evenings(days, day)
        if not evenings:
            return {"source": None, "as_of": None, "rows": [], "message": NO_ACCOUNT,
                    "book_error": state.book_error if state else ""}
        as_of, ev = evenings[-1]
        before = (evenings[-2][1].get("account") or {}).get("positions") or {} if len(evenings) > 1 else {}
        acc = ev.get("account") or {}
        holdings = [pnl.Holding(symbol=s, shares=p["shares"], cost=p.get("cost"), price=p.get("price"),
                                ref=(before.get(s) or {}).get("price"))
                    for s, p in (acc.get("positions") or {}).items()]
        cash, source, fills = acc.get("cash"), "close", []
    stops = {s: v.get("stop") for s, v in scan.latest_levels(config, basket, day).items()}
    zones = _zones(_ranking(config, basket))
    for h in holdings:
        h.stop = stops.get(h.symbol)
        h.zone = tuple(zones[h.symbol]) if h.symbol in zones else None
    fee, tax = guard.Limits.from_config(config).fee_pct, paper.TAX_PCT
    figures = pnl.whatif(holdings, cash, fills, fee, tax, **moves) if moves else pnl.table(holdings, cash, fills, fee, tax)
    return {"source": source, "as_of": as_of, "message": "", "book_error": state.book_error if state else "",
            "fee_pct": fee, "tax_pct": tax, **figures}


def _indices(scans: dict, evenings: list[tuple[str, dict]], day: str) -> dict:
    if scans.get("indices") and not (evenings and evenings[-1][0] == day):
        return {code: {**v, "kind": "live", "as_of": f"{day} {scans.get('last_at')}"}
                for code, v in scans["indices"].items()}
    if not evenings:
        return {}
    ev_day, ev = evenings[-1]
    prev = (evenings[-2][1].get("closes") or {}) if len(evenings) > 1 else {}
    return {code: {"last": last, "prev": prev.get(code), "change": last / prev[code] - 1 if prev.get(code) else None,
                   "kind": "close", "as_of": ev_day}
            for code, last in (ev.get("closes") or {}).items()}


def _plan(ranking: dict, evenings: list[tuple[str, dict]]) -> dict | None:
    if not ranking:
        return None
    stance = ranking.get("stance") or {}
    ev_plan = (evenings[-1][1].get("plan") or {}) if evenings else {}
    return {"ranked_on": ranking.get("as_of"), "stance": stance.get("stance"),
            "exposure_pct": ev_plan.get("exposure_pct", stance.get("exposure_pct")),
            "target_pct": stance.get("target_pct"), "triggers": ev_plan.get("triggers") or {}}


def _bars(config: dict, symbols: list[str], day: str) -> dict[str, list]:
    """Each listing's minute closes of the latest collected day up to ``day``, as ``[HH:MM, close]``."""
    from tradingagents import collect

    out: dict[str, list] = {s: [] for s in symbols}
    path = collect.db_path(config)
    if not symbols or not path.is_file():
        return out
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        latest = conn.execute("SELECT MAX(day) FROM bars_1m WHERE day <= ?", (day,)).fetchone()[0]
        if latest is None:
            return out
        marks = ",".join("?" * len(symbols))
        for symbol, ts, close in conn.execute(
                f"SELECT symbol, ts, close FROM bars_1m WHERE day = ? AND symbol IN ({marks}) ORDER BY ts",
                (latest, *symbols)):
            out[symbol].append([ts[11:16], close])
    except sqlite3.Error:
        return {s: [] for s in symbols}
    finally:
        conn.close()
    return out


def _tiles(config: dict, scans: dict, acc: dict, ranking: dict, day: str) -> list[dict]:
    rows = {r["symbol"]: r for r in acc.get("rows") or []}
    symbols = list(dict.fromkeys([*rows, *(p["symbol"] for p in ranking.get("picks") or [])]))
    points: dict[str, list] = {s: [] for s in symbols}
    for p in scans.get("points") or []:
        for s, price in (p.get("prices") or {}).items():
            if s in points:
                points[s].append([p["at"], price])
    kind = "live"
    if not any(points.values()):
        points, kind = _bars(config, symbols, day), "close"
    zones = _zones(ranking)
    alerting = {a["symbol"] for a in scans.get("alerts") or [] if a.get("level") in ("action", "watch")}
    tiles = []
    for s in symbols:
        r, line = rows.get(s, {}), points.get(s) or []
        price = r.get("price") if r.get("price") is not None else (line[-1][1] if line else None)
        tiles.append({"symbol": s, "held": s in rows, "price": price, "ref": r.get("ref"), "points": line,
                      "kind": kind, "stop": r.get("stop"), "zone": zones.get(s), "cost": r.get("cost"),
                      "weight": r.get("weight"), "alert": s in alerting})
    return tiles


def _tcbs(now: datetime) -> dict:
    from tradingagents.dataflows.vendors import tcbs

    exp = tcbs.token_claims().get("exp")
    return {"signed_in": tcbs.signed_in(),
            "expires_at": datetime.fromtimestamp(exp, tz=now.tzinfo).isoformat(timespec="minutes") if exp else None,
            "seconds_left": max(0, int(exp - now.timestamp())) if exp else None}


def overview(config: dict, basket: str, loop, now: datetime) -> dict:
    day = now.date().isoformat()
    days = daily.journal(config, basket)
    scans = dict(days).get(day, {}).get("scans") or {}
    evenings = _evenings(days, day)
    ranking = _ranking(config, basket)
    acc = account(config, basket, loop, now)
    last_rerank = (evenings[-1][1].get("rerank") or []) if evenings else []
    keys = ("source", "as_of", "capital", "stocks", "cash", "unrealized", "unrealized_pct", "day", "if_sold",
            "sell_costs", "complete", "book_error", "message")
    return {"day": day, "now": now.isoformat(timespec="seconds"),
            "indices": _indices(scans, evenings, day),
            "breadth": evenings[-1][1].get("breadth") if evenings else None,
            "width": scans.get("width"),
            "world": _latest(days, "morning", day).get("world") or [],
            "plan": _plan(ranking, evenings),
            "rerank": list(dict.fromkeys([*last_rerank, *(scans.get("replan") or [])])),
            "alerts": list(reversed(scans.get("alerts") or [])),
            "account": {k: acc.get(k) for k in keys},
            "tiles": _tiles(config, scans, acc, ranking, day),
            "scan": scan_status(loop, now),
            "tcbs": _tcbs(now)}


def _last_collect(config: dict) -> dict | None:
    from tradingagents import collect

    path = collect.db_path(config)
    if not path.is_file():
        return None
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT day, at FROM collect_runs WHERE status = 'ok' ORDER BY at DESC LIMIT 1").fetchone()
    except sqlite3.Error:
        row = None
    finally:
        conn.close()
    return {"day": row[0], "at": row[1]} if row else None


def status(config: dict, loop, now: datetime) -> dict:
    return {"scan": scan_status(loop, now), "tcbs": _tcbs(now),
            "docgraph": {"configured": bool(config.get("docgraph_url")), "url": config.get("docgraph_url")},
            "collect": _last_collect(config)}
```

Note for the implementer: `overview` calls `_tcbs`, which reads the stored TCBS token. In `test_after_the_close...`, `test_in_the_session...`, `test_after_the_session...` and `test_empty_records...` that token may not exist: `token_claims()` then returns `{}` and `signed_in()` returns False, which is fine. If either raises in the test environment, monkeypatch them in those tests as `test_the_status...` does, rather than changing `views.py`.

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_ui_views.py -q`
Expected: 6 passed. If a number differs, recheck the test's own arithmetic against the fixture before touching the code, and report it.

---

### Task 6: FastAPI app, `tradingagents ui`, the `ui` extra

**Files:**
- Create: `tradingagents/ui/app.py`
- Modify: `cli/main.py` (add a command; do not touch `up`/`down`/`status`), `pyproject.toml`, `.gitignore`
- Test: `tests/test_ui_app.py`

- [ ] **Step 1: Install the extra's packages in the venv**

Run: `uv pip install --python .venv/bin/python "fastapi>=0.115" "uvicorn>=0.32" httpx`
Expected: installs (httpx is what FastAPI's TestClient needs; it may already be present).

- [ ] **Step 2: Write the failing tests** — create `tests/test_ui_app.py`:

```python
"""The UI's web server: read-only routes, server-sent events after each scan, bound to this machine."""

import asyncio
import inspect

import pytest

pytest.importorskip("fastapi")

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from cli import main as cli  # noqa: E402
from tradingagents.ui import app as ui_app  # noqa: E402


@pytest.fixture
def client(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    return TestClient(ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build"))


@pytest.mark.unit
def test_every_route_only_reads(client):
    routes = [r for r in client.app.routes if isinstance(r, APIRoute)]
    assert {r.path for r in routes} == {"/api/overview", "/api/account", "/api/account/whatif", "/api/status",
                                        "/api/events"}
    assert all(r.methods <= {"GET", "HEAD"} for r in routes)
    assert client.post("/api/overview").status_code == 405


@pytest.mark.unit
def test_the_screens_answer_with_empty_records(client):
    body = client.get("/api/overview").json()
    assert body["indices"] == {} and body["scan"] == {"running": False}
    assert client.get("/api/account").json()["rows"] == []
    assert client.get("/api/status").json()["docgraph"]["configured"] is False


@pytest.mark.unit
def test_what_if_reads_its_moves_and_refuses_the_rest(client):
    assert ui_app.parse_moves({"all": "-5", "pct.tcb": "2", "price.HDB": "21000"}) == {
        "all_pct": -5.0, "pct": {"TCB": 2.0}, "price": {"HDB": 21000.0}}
    assert client.get("/api/account/whatif?price.TCB=21000").status_code == 200
    assert client.get("/api/account/whatif?foo=1").status_code == 400
    assert client.get("/api/account/whatif?pct.TCB=abc").status_code == 400


@pytest.mark.unit
def test_the_stream_sends_the_overview_after_each_scan_and_keeps_alive():
    versions = iter([0, 0, 1, 1, 1, 1])
    current = {"v": 0}

    def version():
        current["v"] = next(versions, current["v"])
        return current["v"]

    ticks = {"n": 0}

    async def disconnected():
        ticks["n"] += 1
        return ticks["n"] > 4

    async def no_wait(_s):
        return None

    async def collect():
        return [chunk async for chunk in ui_app.sse_stream(version, lambda: {"day": "2026-11-09"}, disconnected,
                                                           sleep=no_wait, poll_s=1.0, keepalive_s=2.0)]

    chunks = asyncio.run(collect())
    assert chunks[0] == 'event: overview\ndata: {"day": "2026-11-09"}\n\n'
    assert ": keepalive\n\n" in chunks


@pytest.mark.unit
def test_the_server_only_listens_on_this_machine():
    assert ui_app.HOST == "127.0.0.1"
    assert "host" not in inspect.signature(cli.ui).parameters
```

- [ ] **Step 3: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/test_ui_app.py -q`
Expected: FAIL with `ImportError` / `AttributeError` (no `app` module, no `cli.ui`).

- [ ] **Step 4: Implement** — create `tradingagents/ui/app.py`:

```python
"""The UI's web server: read-only routes over ``views``, a server-sent event stream that carries
the overview after each scan, and the React build. The CLI binds it to 127.0.0.1; it has no
route that writes, and none that places an order."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from tradingagents import rank
from tradingagents.ui import views

HOST = "127.0.0.1"
DIST = Path(__file__).resolve().parents[2] / "ui" / "dist"
POLL_S = 1.0          # how often the stream looks at the loop's version (in this process, no request)
KEEPALIVE_S = 15.0


def parse_moves(params) -> dict:
    """``all=<pct>``, ``pct.<CODE>=<pct>``, ``price.<CODE>=<VND>`` as ``views.account``'s moves;
    anything else, or a value that is not a number, is a 400."""
    moves: dict = {"all_pct": None, "pct": {}, "price": {}}
    for key, value in params.items():
        try:
            number = float(value)
        except ValueError:
            raise HTTPException(400, f"{key}: không phải số") from None
        if key == "all":
            moves["all_pct"] = number
        elif key.startswith("pct.") and len(key) > 4:
            moves["pct"][key[4:].upper()] = number
        elif key.startswith("price.") and len(key) > 6:
            moves["price"][key[6:].upper()] = number
        else:
            raise HTTPException(400, f"tham số không hợp lệ: {key}")
    return moves


async def sse_stream(version: Callable[[], int], build: Callable[[], dict],
                     disconnected: Callable[[], Awaitable[bool]], sleep=asyncio.sleep,
                     poll_s: float = POLL_S, keepalive_s: float = KEEPALIVE_S) -> AsyncIterator[str]:
    """The overview each time the loop's ``version`` moves, and a comment now and then so that
    nothing between the browser and here closes a quiet connection."""
    seen, quiet = version(), 0.0
    while not await disconnected():
        await sleep(poll_s)
        if version() != seen:
            seen, quiet = version(), 0.0
            yield "event: overview\ndata: " + json.dumps(build(), ensure_ascii=False, default=str) + "\n\n"
        else:
            quiet += poll_s
            if quiet >= keepalive_s:
                quiet = 0.0
                yield ": keepalive\n\n"


def create_app(config: dict, basket: str = "VN30", loop=None, now: Callable = rank.hanoi_now,
               dist: Path = DIST) -> FastAPI:
    app = FastAPI(title="TradingAgents", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/api/overview")
    def overview():
        return views.overview(config, basket, loop, now())

    @app.get("/api/account")
    def account():
        return views.account(config, basket, loop, now())

    @app.get("/api/account/whatif")
    def whatif(request: Request):
        return views.account(config, basket, loop, now(), moves=parse_moves(request.query_params))

    @app.get("/api/status")
    def status():
        return views.status(config, loop, now())

    @app.get("/api/events")
    async def events(request: Request):
        stream = sse_stream(lambda: loop.version if loop is not None else 0,
                            lambda: views.overview(config, basket, loop, now()), request.is_disconnected)
        return StreamingResponse(stream, media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    if (Path(dist) / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
    return app
```

In `cli/main.py`, add this command after the `research_ingest` command (find `def research_ingest(` and its end; place the new command right after it):

```python
@app.command()
def ui(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    port: Annotated[int, typer.Option("--port", help="The port on 127.0.0.1")] = 8700,
    open_page: Annotated[bool, typer.Option("--open/--no-open", help="Open the page in a browser")] = False,
):
    """The web UI on this machine: the overview, the real account's profit and loss, and the
    system's state, with a scan every 2 minutes in the session (no model). Read only: it places
    no order."""
    import socket
    import webbrowser

    try:
        import uvicorn

        from tradingagents.ui.app import DIST, HOST, create_app
        from tradingagents.ui.scanloop import ScanLoop
    except ImportError:
        console.print('[red]Giao diện cần extra "ui": uv pip install --python .venv/bin/python -e ".[ui]"[/red]')
        raise typer.Exit(code=1) from None
    from tradingagents.dataflows.config import get_config

    if not (DIST / "index.html").is_file():
        console.print(f"[red]Chưa build giao diện ({DIST}): chạy `npm install && npm run build` trong thư mục ui/.[/red]")
        raise typer.Exit(code=1)
    with socket.socket() as probe:
        if probe.connect_ex((HOST, port)) == 0:
            console.print(f"[red]Cổng {port} đang được dùng: chọn cổng khác bằng --port.[/red]")
            raise typer.Exit(code=1)
    config = get_config()
    loop = ScanLoop(config, basket.upper())
    loop.start()
    url = f"http://{HOST}:{port}"
    console.print(f"Giao diện TradingAgents: {url} (Ctrl+C để dừng). Trong phiên, quét mỗi 2 phút, không gọi model.")
    if open_page:
        webbrowser.open(url)
    try:
        uvicorn.run(create_app(config, basket.upper(), loop), host=HOST, port=port, log_level="warning")
    finally:
        loop.stop()
```

In `pyproject.toml`, under `[project.optional-dependencies]`, after the `research` extra, add:

```toml
# The local web UI (`tradingagents ui`); the page itself is built from ui/ with npm.
ui = [
    "fastapi>=0.115",
    "uvicorn>=0.32",
]
```

In `.gitignore`, append:

```
# The web UI's npm install and build
ui/node_modules/
ui/dist/
```

- [ ] **Step 5: Run the tests and the CLI help**

Run: `.venv/bin/python -m pytest tests/test_ui_app.py tests/test_ui_views.py tests/test_ui_scanloop.py tests/test_ui_pnl.py -q && .venv/bin/tradingagents ui --help`
Expected: all pass; the help shows `--port` and `--open/--no-open` and no host option.

---

### Task 7: Frontend scaffold, API client, number formats

**Files:**
- Create: `ui/package.json`, `ui/tsconfig.json`, `ui/vite.config.ts`, `ui/index.html`, `ui/src/main.tsx`, `ui/src/App.tsx`, `ui/src/styles.css`, `ui/src/format.ts`, `ui/src/api.ts`, `ui/src/format.test.ts`, `ui/src/test-setup.ts`

- [ ] **Step 1: Create the project files**

`ui/package.json`:

```json
{
  "name": "tradingagents-ui",
  "private": true,
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc --noEmit && vite build",
    "test": "vitest run"
  }
}
```

Then install, from `ui/`:

Run: `cd ui && npm install react react-dom lightweight-charts@^5 && npm install -D vite @vitejs/plugin-react typescript @types/react @types/react-dom vitest jsdom @testing-library/react @testing-library/jest-dom`
Expected: `package.json` gains `dependencies` and `devDependencies`; `package-lock.json` is created.

`ui/tsconfig.json`:

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "lib": ["ES2022", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "moduleResolution": "Bundler",
    "jsx": "react-jsx",
    "strict": true,
    "noEmit": true,
    "skipLibCheck": true,
    "types": ["vitest/globals", "@testing-library/jest-dom"]
  },
  "include": ["src", "vite.config.ts"]
}
```

`ui/vite.config.ts`:

```ts
/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8700" } },
  test: { environment: "jsdom", globals: true, setupFiles: ["./src/test-setup.ts"] },
});
```

`ui/src/test-setup.ts`:

```ts
import "@testing-library/jest-dom/vitest";
```

`ui/index.html`:

```html
<!doctype html>
<html lang="vi">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>TradingAgents</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

- [ ] **Step 2: Write the failing format tests** — `ui/src/format.test.ts`:

```ts
import { idx, pct, priceLabel, signed, tone, vnd, worldChange } from "./format";

test("money is written the Vietnamese way", () => {
  expect(vnd(11065919)).toBe("11.065.919");
  expect(vnd(null)).toBe("—");
  expect(signed(-532809)).toBe("−532.809");
  expect(signed(7390)).toBe("+7.390");
  expect(signed(0)).toBe("0");
});

test("percentages and index levels", () => {
  expect(pct(-0.0476)).toBe("−4,76%");
  expect(pct(0.0205, 1)).toBe("+2,1%");
  expect(pct(undefined)).toBe("—");
  expect(idx(1725.36)).toBe("1.725,36");
});

test("tone, price kind, and a yield's change in basis points", () => {
  expect(tone(-1)).toBe("down");
  expect(tone(2)).toBe("up");
  expect(tone(0)).toBe("flat");
  expect(priceLabel("live")).toBe("giá đang khớp");
  expect(priceLabel("close")).toBe("giá đóng cửa");
  expect(worldChange({ kind: "yield", change: -5.7 })).toBe("−6 bp");
  expect(worldChange({ kind: "price", change: -0.0555 })).toBe("−5,55%");
});
```

- [ ] **Step 3: Run them to see them fail**

Run: `cd ui && npx vitest run`
Expected: FAIL, cannot resolve `./format`.

- [ ] **Step 4: Implement `ui/src/format.ts`**

```ts
const MINUS = "−";
const whole = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 });
const two = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

type Num = number | null | undefined;

const sign = (v: number) => (v > 0 ? "+" : v < 0 ? MINUS : "");

export const vnd = (v: Num) => (v == null ? "—" : whole.format(Math.round(v)));

export const signed = (v: Num) => (v == null ? "—" : sign(Math.round(v)) + whole.format(Math.abs(Math.round(v))));

export const pct = (v: Num, digits = 2) => {
  if (v == null) return "—";
  const f = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return sign(v) + f.format(Math.abs(v * 100)) + "%";
};

export const idx = (v: Num) => (v == null ? "—" : two.format(v));

export const tone = (v: Num) => (v == null || v === 0 ? "flat" : v > 0 ? "up" : "down");

export const priceLabel = (kind: string | null | undefined) =>
  kind === "live" ? "giá đang khớp" : kind === "close" ? "giá đóng cửa" : "";

export const worldChange = (row: { kind: string; change: Num }) =>
  row.kind === "yield"
    ? row.change == null ? "—" : sign(Math.round(row.change)) + Math.abs(Math.round(row.change)) + " bp"
    : pct(row.change);
```

- [ ] **Step 5: Implement the API client** — `ui/src/api.ts`:

```ts
import { useEffect, useState } from "react";

export type Index = { last: number; prev: number | null; change: number | null; kind: string; as_of: string };
export type Alert = { at: string; level: "action" | "watch" | "info"; symbol: string; kind: string; message: string };
export type Tile = {
  symbol: string; held: boolean; price: number | null; ref: number | null; points: [string, number][];
  kind: string; stop: number | null; zone: [number, number] | null; cost: number | null;
  weight: number | null; alert: boolean;
};
export type ScanStatus = {
  running: boolean; in_session?: boolean; last_ok?: string | null; last_try?: string | null;
  next_at?: string | null; error?: string; failures?: number; red?: boolean; stale?: boolean;
  no_session?: boolean; book_error?: string;
};
export type Tcbs = { signed_in: boolean; expires_at: string | null; seconds_left: number | null };
export type AccountSummary = {
  source: "live" | "close" | null; as_of: string | null; capital?: number; stocks?: number; cash?: number | null;
  unrealized?: number; unrealized_pct?: number | null; day?: number | null; if_sold?: number;
  sell_costs?: number; complete?: boolean; book_error?: string; message?: string;
};
export type WorldRow = { name: string; kind: string; close: number; change: number | null;
  change_5?: number | null; change_20?: number | null; date: string };
export type Overview = {
  day: string; now: string; indices: Record<string, Index>;
  breadth: { above_ma50?: number; above_ma200?: number; up_20d?: number; foreign_net?: number } | null;
  width: { up?: number; down?: number; foreign_net?: number } | null;
  world: WorldRow[];
  plan: { ranked_on: string; stance: string; exposure_pct: number; target_pct: number | null;
    triggers: Record<string, string | null> } | null;
  rerank: string[]; alerts: Alert[]; account: AccountSummary; tiles: Tile[]; scan: ScanStatus; tcbs: Tcbs;
};
export type AccountRow = {
  symbol: string; shares: number; available: number | null; settling: number | null; cost: number | null;
  price: number | null; ref: number | null; value: number | null; day: number | null;
  unrealized: number | null; unrealized_pct: number | null; weight: number | null; stop: number | null;
  at_stop: number | null; zone: [number, number] | null; change?: number | null;
};
export type Account = AccountSummary & { rows: AccountRow[]; fee_pct?: number; tax_pct?: number; change?: number };
export type Status = {
  scan: ScanStatus; tcbs: Tcbs; docgraph: { configured: boolean; url: string | null };
  collect: { day: string; at: string } | null;
};

export async function getJSON<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json() as Promise<T>;
}

/** The overview: one GET on load and on each reconnect, then whatever the server pushes. */
export function useOverview() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () =>
      getJSON<Overview>("/api/overview")
        .then((o) => alive && (setData(o), setError(null)))
        .catch((e: Error) => alive && setError(e.message));
    load();
    const events = new EventSource("/api/events");
    let opened = false;
    events.onopen = () => {
      if (opened) load();
      opened = true;
    };
    events.addEventListener("overview", (e) => alive && setData(JSON.parse((e as MessageEvent).data)));
    events.onerror = () => alive && setError("Mất kết nối, đang kết nối lại…");
    return () => {
      alive = false;
      events.close();
    };
  }, []);
  return { data, error };
}
```

- [ ] **Step 6: App shell, entry and styles**

`ui/src/main.tsx`:

```tsx
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
```

`ui/src/App.tsx` (screens are placeholders here; Tasks 8 and 9 replace them):

```tsx
import { useEffect, useState } from "react";

const SCREENS = [
  { hash: "#/", label: "Tổng quan" },
  { hash: "#/account", label: "Tài khoản" },
  { hash: "#/status", label: "Trạng thái" },
];

function useHash() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => setHash(window.location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}

export default function App() {
  const hash = useHash();
  return (
    <div className="app">
      <nav className="nav">
        <strong>TradingAgents</strong>
        {SCREENS.map((s) => (
          <a key={s.hash} href={s.hash} className={hash === s.hash ? "on" : ""}>{s.label}</a>
        ))}
      </nav>
      <main>{hash === "#/account" ? <p>Tài khoản</p> : hash === "#/status" ? <p>Trạng thái</p> : <p>Tổng quan</p>}</main>
    </div>
  );
}
```

`ui/src/styles.css`:

```css
:root {
  --bg: #f7f7f5; --panel: #ffffff; --text: #1d1d1b; --muted: #6b6b66; --line: #e2e1dc;
  --up: #1f8a4c; --down: #c93b3b; --warn: #b7791f; --bad-bg: #fbe9e9; --warn-bg: #fdf3e1;
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif; font-size: 14px;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #141413; --panel: #1e1e1c; --text: #ecebe6; --muted: #9b9a94; --line: #33322f;
    --up: #4cc27f; --down: #ef6b6b; --warn: #e2a64a; --bad-bg: #3a1f1f; --warn-bg: #3a2f1c;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); }
.app { max-width: 1400px; margin: 0 auto; padding: 0 16px 32px; }
.nav { display: flex; gap: 16px; align-items: center; padding: 12px 0; border-bottom: 1px solid var(--line); margin-bottom: 12px; }
.nav a { color: var(--muted); text-decoration: none; }
.nav a.on { color: var(--text); font-weight: 600; }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; }
.label { font-size: 11px; text-transform: uppercase; letter-spacing: .04em; color: var(--muted); margin-bottom: 4px; }
.big { font-size: 20px; font-weight: 600; font-variant-numeric: tabular-nums; }
.num { font-variant-numeric: tabular-nums; text-align: right; }
.muted { color: var(--muted); font-size: 12px; }
.up { color: var(--up); } .down { color: var(--down); } .flat { color: var(--muted); }
.banner { padding: 8px 12px; border-radius: 6px; margin-bottom: 8px; background: var(--warn-bg); }
.banner.bad { background: var(--bad-bg); }
.row { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
.row > .panel { flex: 1 1 160px; min-width: 0; }
.layout { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 12px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 8px; margin-bottom: 8px; }
.tile.alert { border-color: var(--warn); border-width: 2px; }
.alerts .alert { padding: 6px 0; border-bottom: 1px solid var(--line); }
.alerts .action { color: var(--down); font-weight: 600; } .alerts .watch { color: var(--warn); }
table { width: 100%; border-collapse: collapse; }
th, td { padding: 6px 8px; border-bottom: 1px solid var(--line); white-space: nowrap; }
th { font-size: 11px; text-transform: uppercase; color: var(--muted); text-align: right; }
th:first-child, td:first-child { text-align: left; }
.tablewrap { overflow-x: auto; }
input[type=range] { width: 120px; }
@media (max-width: 900px) { .layout { grid-template-columns: 1fr; } }
```

- [ ] **Step 7: Run tests and build**

Run: `cd ui && npx vitest run && npm run build`
Expected: 3 tests pass; `ui/dist/index.html` exists.

---

### Task 8: Overview screen

**Files:**
- Create: `ui/src/Sparkline.tsx`, `ui/src/Overview.tsx`, `ui/src/fixtures.ts`, `ui/src/Overview.test.tsx`
- Modify: `ui/src/App.tsx`

- [ ] **Step 1: Fixtures shared by the screen tests** — `ui/src/fixtures.ts`:

```ts
import type { Account, Overview, Status } from "./api";

export const overview: Overview = {
  day: "2026-11-06", now: "2026-11-06T13:14:00+07:00",
  indices: {
    VNINDEX: { last: 1725.36, prev: 1740.73, change: -0.00883, kind: "live", as_of: "2026-11-06 13:14" },
    VN30: { last: 1846.39, prev: 1865.23, change: -0.0101, kind: "live", as_of: "2026-11-06 13:14" },
  },
  breadth: { above_ma50: 0.333, above_ma200: 0.233, up_20d: 0.533, foreign_net: -0.057 },
  width: { up: 0.33, down: 0.63, foreign_net: -0.026 },
  world: [{ name: "S&P 500", kind: "index", close: 7353.73, change: -0.0436, change_5: -0.0268, change_20: -0.0556, date: "2026-11-05" }],
  plan: { ranked_on: "2026-11-03", stance: "defensive", exposure_pct: 30, target_pct: 90, triggers: { "1": null, cut: null } },
  rerank: [],
  alerts: [
    { at: "13:14", level: "watch", symbol: "TCB", kind: "to_sell", message: "theo kế hoạch cần bán (đang 84.7% vốn, mục tiêu 4.3%)." },
    { at: "10:49", level: "info", symbol: "HDB", kind: "in_zone", message: "giá 22,000 trong vùng mua 21,600-22,000." },
  ],
  account: { source: "live", as_of: "2026-11-06T13:14", capital: 11065919, stocks: 10661950, cash: 403969,
    unrealized: -532809, unrealized_pct: -0.0476, day: -134850, if_sold: -559464, sell_costs: 26655,
    complete: true, book_error: "", message: "" },
  tiles: [
    { symbol: "TCB", held: true, price: 21650, ref: 21950, points: [["09:15", 21900], ["13:14", 21650]], kind: "live",
      stop: 20350, zone: null, cost: 22909, weight: 0.847, alert: true },
    { symbol: "HDB", held: true, price: 22500, ref: 22450, points: [["09:15", 22400], ["13:14", 22500]], kind: "live",
      stop: null, zone: [21600, 22000], cost: 21806, weight: 0.0102, alert: false },
  ],
  scan: { running: true, in_session: true, last_ok: "13:14", last_try: "13:14", next_at: "13:16", error: "",
    failures: 0, red: false, stale: false, no_session: false, book_error: "" },
  tcbs: { signed_in: true, expires_at: "2026-11-07T09:00", seconds_left: 70000 },
};

export const account: Account = {
  ...overview.account, fee_pct: 0.15, tax_pct: 0.1,
  rows: [
    { symbol: "TCB", shares: 433, available: 433, settling: 0, cost: 22909, price: 21650, ref: 21950, value: 9374450,
      day: -129900, unrealized: -545147, unrealized_pct: -0.055, weight: 0.8471, stop: 20350, at_stop: -1108047, zone: null },
    { symbol: "HDB", shares: 5, available: 5, settling: 0, cost: 21806, price: 22500, ref: 22450, value: 112500,
      day: 250, unrealized: 3470, unrealized_pct: 0.0318, weight: 0.0102, stop: null, at_stop: null, zone: [21600, 22000] },
  ],
};

export const status: Status = {
  scan: overview.scan, tcbs: overview.tcbs,
  docgraph: { configured: true, url: "http://127.0.0.1:8088" },
  collect: { day: "2026-11-06", at: "2026-11-06T16:34:18" },
};
```

- [ ] **Step 2: Write the failing test** — `ui/src/Overview.test.tsx`:

```tsx
import { render, screen } from "@testing-library/react";
import { OverviewView } from "./Overview";
import { overview } from "./fixtures";

vi.mock("./Sparkline", () => ({ default: () => <div data-testid="spark" /> }));

test("the overview shows the indices, the account, the tiles and the alerts", () => {
  render(<OverviewView data={overview} />);
  expect(screen.getByText("1.725,36")).toBeInTheDocument();
  expect(screen.getByText("11.065.919")).toBeInTheDocument();
  expect(screen.getByText("−532.809")).toBeInTheDocument();
  expect(screen.getAllByTestId("spark")).toHaveLength(2);
  expect(screen.getByText(/cần bán/)).toBeInTheDocument();
  expect(screen.getByText(/Lần quét tới: 13:16/)).toBeInTheDocument();
  expect(screen.queryByText(/Số liệu cũ/)).not.toBeInTheDocument();
});

test("stale data, a red scan and a missing sign-in are said plainly", () => {
  const data = { ...overview, scan: { ...overview.scan, stale: true, red: true, failures: 3, error: "TCBS 500",
    book_error: "TCBS is not signed in" }, tcbs: { ...overview.tcbs, seconds_left: 1200 } };
  render(<OverviewView data={data} />);
  expect(screen.getByText(/Số liệu cũ/)).toBeInTheDocument();
  expect(screen.getByText(/Quét lỗi 3 lần liên tiếp: TCBS 500/)).toBeInTheDocument();
  expect(screen.getByText(/tradingagents login tcbs/)).toBeInTheDocument();
  expect(screen.getByText(/Đăng nhập TCBS còn 20 phút/)).toBeInTheDocument();
});

test("no plan and no account say what to run", () => {
  const data = { ...overview, plan: null, tiles: [], alerts: [],
    account: { source: null, as_of: null, message: "Chưa có dữ liệu tài khoản: chạy `tradingagents evening VN30 --portfolio tcbs`" } };
  render(<OverviewView data={data} />);
  expect(screen.getByText(/tradingagents rank VN30/)).toBeInTheDocument();
  expect(screen.getByText(/Chưa có dữ liệu tài khoản/)).toBeInTheDocument();
});
```

- [ ] **Step 3: Run it to see it fail**

Run: `cd ui && npx vitest run src/Overview.test.tsx`
Expected: FAIL, cannot resolve `./Overview`.

- [ ] **Step 4: Implement `ui/src/Sparkline.tsx`**

```tsx
import { useEffect, useRef } from "react";
import { createChart, LineSeries, LineStyle, type UTCTimestamp } from "lightweight-charts";

type Props = { day: string; points: [string, number][]; stop: number | null; zone: [number, number] | null };

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** A listing's line in the session, with the plan's levels drawn across it. */
export default function Sparkline({ day, points, stop, zone }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current || points.length === 0) return;
    const chart = createChart(ref.current, {
      autoSize: true,
      layout: { background: { color: "transparent" }, textColor: cssVar("--muted"), attributionLogo: false },
      grid: { vertLines: { visible: false }, horzLines: { visible: false } },
      rightPriceScale: { visible: false }, leftPriceScale: { visible: false },
      timeScale: { visible: false }, crosshair: { vertLine: { visible: false }, horzLine: { visible: false } },
      handleScroll: false, handleScale: false,
    });
    const series = chart.addSeries(LineSeries, {
      color: cssVar("--text"), lineWidth: 2, priceLineVisible: false, lastValueVisible: false,
    });
    const [y, m, d] = day.split("-").map(Number);
    series.setData(points.map(([hm, price]) => {
      const [h, mi] = hm.split(":").map(Number);
      return { time: (Date.UTC(y, m - 1, d, h, mi) / 1000) as UTCTimestamp, value: price };
    }));
    if (stop != null) series.createPriceLine({ price: stop, color: cssVar("--down"), lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: false });
    for (const level of zone ?? []) {
      series.createPriceLine({ price: level, color: cssVar("--up"), lineStyle: LineStyle.Dotted, lineWidth: 1, axisLabelVisible: false });
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [day, points, stop, zone]);
  return <div ref={ref} style={{ height: 48 }} />;
}
```

- [ ] **Step 5: Implement `ui/src/Overview.tsx`**

```tsx
import type { ReactNode } from "react";
import { useOverview, type Overview as Data, type Tile } from "./api";
import { idx, pct, priceLabel, signed, tone, vnd, worldChange } from "./format";
import Sparkline from "./Sparkline";

const STANCE: Record<string, string> = { defensive: "phòng thủ", neutral: "trung tính", aggressive: "tích cực" };

function Banners({ data }: { data: Data }) {
  const { scan, tcbs } = data;
  const out: ReactNode[] = [];
  if (scan.red) out.push(<div key="red" className="banner bad">Quét lỗi {scan.failures} lần liên tiếp: {scan.error}</div>);
  if (scan.stale) out.push(<div key="stale" className="banner">Số liệu cũ: lần quét thành công cuối lúc {scan.last_ok ?? "—"}.</div>);
  if (scan.book_error) out.push(<div key="book" className="banner">Không đọc được tài khoản ({scan.book_error}). Đăng nhập lại: <code>tradingagents login tcbs</code></div>);
  if (tcbs.signed_in && tcbs.seconds_left != null && tcbs.seconds_left < 3600) {
    out.push(<div key="tcbs" className="banner">Đăng nhập TCBS còn {Math.floor(tcbs.seconds_left / 60)} phút.</div>);
  }
  if (scan.no_session) out.push(<div key="holiday" className="banner">Hôm nay không có phiên: dừng quét đến ngày mai.</div>);
  return <>{out}</>;
}

function TileView({ day, t }: { day: string; t: Tile }) {
  const change = t.price != null && t.ref ? t.price / t.ref - 1 : null;
  return (
    <div className={"panel tile" + (t.alert ? " alert" : "")}>
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <strong>{t.symbol}</strong>
        <span className={tone(change)}>{vnd(t.price)} <span className="muted">{pct(change)}</span></span>
      </div>
      {t.points.length > 0 ? <Sparkline day={day} points={t.points} stop={t.stop} zone={t.zone} /> : <div className="muted" style={{ height: 48 }}>Chưa có giá trong ngày</div>}
      <div className="muted">
        {t.held ? `Giá vốn ${vnd(t.cost)} · ${pct(t.weight, 1)} vốn` : "Trong kế hoạch"}
        {t.stop != null && ` · cắt lỗ ${vnd(t.stop)}`}
        {t.zone && ` · vùng mua ${vnd(t.zone[0])}–${vnd(t.zone[1])}`}
      </div>
    </div>
  );
}

export function OverviewView({ data }: { data: Data }) {
  const a = data.account;
  const b = data.breadth;
  return (
    <>
      <Banners data={data} />
      <div className="layout">
        <section>
          <div className="row">
            {Object.entries(data.indices).map(([code, i]) => (
              <div key={code} className="panel">
                <div className="label">{code} · {priceLabel(i.kind)}</div>
                <div className="big">{idx(i.last)} <span className={tone(i.change)}>{pct(i.change)}</span></div>
              </div>
            ))}
            <div className="panel">
              <div className="label">Độ rộng VN30</div>
              {b ? <>MA50 {pct(b.above_ma50, 0)} · MA200 {pct(b.above_ma200, 0)} · tăng 20 phiên {pct(b.up_20d, 0)}</> : "—"}
              <div className="muted">Khối ngoại {pct(data.width?.foreign_net ?? b?.foreign_net, 1)} khối lượng</div>
            </div>
          </div>

          <div className="row">
            {a.source == null ? <div className="panel">{a.message}</div> : <>
              <div className="panel"><div className="label">Tổng tài sản · {priceLabel(a.source)}</div><div className="big">{vnd(a.capital)}</div><div className="muted">CP {vnd(a.stocks)} · tiền {vnd(a.cash)}</div></div>
              <div className="panel"><div className="label">Lãi/lỗ chưa chốt</div><div className={"big " + tone(a.unrealized)}>{signed(a.unrealized)}</div><div className="muted">{pct(a.unrealized_pct)}{a.complete === false && " · thiếu giá vài mã"}</div></div>
              <div className="panel"><div className="label">Lãi/lỗ hôm nay</div><div className={"big " + tone(a.day)}>{signed(a.day)}</div></div>
              <div className="panel"><div className="label">Nếu bán hết bây giờ</div><div className={"big " + tone(a.if_sold)}>{signed(a.if_sold)}</div><div className="muted">phí và thuế {vnd(a.sell_costs)}</div></div>
            </>}
          </div>

          <div className="label">Mã đang giữ và trong kế hoạch</div>
          <div className="tiles">{data.tiles.map((t) => <TileView key={t.symbol} day={data.day} t={t} />)}</div>

          <div className="row">
            <div className="panel">
              <div className="label">Kế hoạch</div>
              {data.plan
                ? <>Xếp hạng {data.plan.ranked_on} · {STANCE[data.plan.stance] ?? data.plan.stance} · {data.plan.exposure_pct}% vốn vào cổ phiếu
                    <div className="muted">{Object.entries(data.plan.triggers).map(([k, v]) => `${k === "cut" ? "cắt" : "đợt " + k}: ${v ?? "chưa"}`).join(" · ")}</div></>
                : <>Chưa có kế hoạch: chạy <code>tradingagents rank VN30 --portfolio tcbs</code></>}
              {data.rerank.length > 0 && <div className="banner">Nên xếp hạng lại: {data.rerank.join("; ")}</div>}
            </div>
            <div className="panel">
              <div className="label">Thế giới</div>
              {data.world.map((w) => <div key={w.name}>{w.name} <span className={tone(w.change)}>{worldChange(w)}</span> <span className="muted">20 phiên {worldChange({ kind: w.kind, change: w.change_20 ?? null })}</span></div>)}
            </div>
          </div>
        </section>

        <aside className="panel alerts">
          <div className="label">Cảnh báo {data.scan.last_ok ? `· quét lúc ${data.scan.last_ok}` : ""}</div>
          {data.alerts.length === 0 && <div className="muted">Chưa có cảnh báo hôm nay.</div>}
          {data.alerts.map((al, i) => <div key={i} className={"alert " + al.level}>{al.at} {al.symbol}: {al.message}</div>)}
          {data.scan.next_at && <div className="muted">Lần quét tới: {data.scan.next_at}</div>}
        </aside>
      </div>
    </>
  );
}

export default function Overview() {
  const { data, error } = useOverview();
  if (!data) return <p>{error ? `Không đọc được dữ liệu: ${error}` : "Đang tải…"}</p>;
  return <>{error && <div className="banner">{error}</div>}<OverviewView data={data} /></>;
}
```

- [ ] **Step 6: Wire it in `App.tsx`**: add `import Overview from "./Overview";` and replace `<p>Tổng quan</p>` with `<Overview />`.

- [ ] **Step 7: Run tests and build**

Run: `cd ui && npx vitest run && npm run build`
Expected: all tests pass; the build succeeds. If lightweight-charts v5 rejects an option name in `Sparkline.tsx` (type error at build), fix it to that version's API and say so in the report.

---

### Task 9: Account and Status screens

**Files:**
- Create: `ui/src/Account.tsx`, `ui/src/Status.tsx`, `ui/src/Account.test.tsx`
- Modify: `ui/src/App.tsx`

- [ ] **Step 1: Write the failing tests** — `ui/src/Account.test.tsx`:

```tsx
import { render, screen } from "@testing-library/react";
import { AccountView } from "./Account";
import { StatusView } from "./Status";
import { account, status } from "./fixtures";

test("the account lists each holding with its gain, its stop and the costs of selling", () => {
  render(<AccountView data={account} onMove={() => {}} />);
  expect(screen.getByText("−545.147")).toBeInTheDocument();
  expect(screen.getByText("−1.108.047")).toBeInTheDocument();
  expect(screen.getByText(/chưa trừ lãi vay margin/)).toBeInTheDocument();
  expect(screen.getByText(/0,15%/)).toBeInTheDocument();
});

test("a what-if result shows its change", () => {
  const moved = { ...account, change: -281450, rows: account.rows.map((r) => (r.symbol === "TCB" ? { ...r, price: 21000, change: -281450 } : r)) };
  render(<AccountView data={moved} onMove={() => {}} />);
  expect(screen.getAllByText("−281.450").length).toBeGreaterThan(0);
});

test("the status shows the scan, the sign-in, DocGraph and the last collect", () => {
  render(<StatusView data={status} />);
  expect(screen.getByText(/13:14/)).toBeInTheDocument();
  expect(screen.getByText(/2026-11-07T09:00/)).toBeInTheDocument();
  expect(screen.getByText(/127.0.0.1:8088/)).toBeInTheDocument();
  expect(screen.getByText(/2026-11-06T16:34:18/)).toBeInTheDocument();
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd ui && npx vitest run src/Account.test.tsx`
Expected: FAIL, cannot resolve `./Account`.

- [ ] **Step 3: Implement `ui/src/Account.tsx`**

```tsx
import { useCallback, useEffect, useRef, useState } from "react";
import { getJSON, type Account as Data } from "./api";
import { pct, priceLabel, signed, tone, vnd } from "./format";

export type Moves = { all: number; pct: Record<string, number> };

const query = (m: Moves) => {
  const p = new URLSearchParams();
  if (m.all) p.set("all", String(m.all));
  for (const [s, v] of Object.entries(m.pct)) if (v) p.set(`pct.${s}`, String(v));
  return p.toString();
};

export function AccountView({ data, onMove, moves = { all: 0, pct: {} } }: { data: Data; onMove: (m: Moves) => void; moves?: Moves }) {
  if (data.source == null) return <div className="panel">{data.message}</div>;
  const moved = data.change != null;
  return (
    <>
      {data.book_error && <div className="banner">Không đọc được tài khoản ({data.book_error}): đang hiện số lúc {data.as_of}. Đăng nhập lại: <code>tradingagents login tcbs</code></div>}
      <div className="row">
        <div className="panel"><div className="label">Tổng tài sản · {priceLabel(data.source)} · {data.as_of}</div><div className="big">{vnd(data.capital)}</div></div>
        <div className="panel"><div className="label">Lãi/lỗ chưa chốt</div><div className={"big " + tone(data.unrealized)}>{signed(data.unrealized)}</div><div className="muted">{pct(data.unrealized_pct)}</div></div>
        <div className="panel"><div className="label">Hôm nay</div><div className={"big " + tone(data.day)}>{signed(data.day)}</div></div>
        <div className="panel"><div className="label">Nếu bán hết bây giờ</div><div className={"big " + tone(data.if_sold)}>{signed(data.if_sold)}</div><div className="muted">phí {(data.fee_pct ?? 0).toLocaleString("vi-VN")}% mỗi chiều, thuế {(data.tax_pct ?? 0).toLocaleString("vi-VN")}%</div></div>
        {moved && <div className="panel"><div className="label">Chênh so với hiện tại</div><div className={"big " + tone(data.change)}>{signed(data.change)}</div></div>}
      </div>
      <div className="panel">
        <div className="label">Giả sử giá thay đổi · cả danh mục {moves.all}%</div>
        <input type="range" min={-10} max={10} step={1} value={moves.all} aria-label="Cả danh mục"
          onChange={(e) => onMove({ ...moves, all: Number(e.target.value) })} />
      </div>
      <div className="panel tablewrap" style={{ marginTop: 8 }}>
        <table>
          <thead><tr><th>Mã</th><th>SL (bán được)</th><th>Giá vốn</th><th>Giá</th><th>Hôm nay</th><th>Lãi/lỗ</th><th>%</th><th>Tỷ trọng</th><th>Cắt lỗ</th><th>Nếu chạm cắt lỗ</th><th>Giả sử</th>{moved && <th>Chênh</th>}</tr></thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.symbol}>
                <td><strong>{r.symbol}</strong></td>
                <td className="num">{vnd(r.shares)}{r.available != null && ` (${vnd(r.available)})`}</td>
                <td className="num">{vnd(r.cost)}</td>
                <td className="num">{vnd(r.price)}</td>
                <td className={"num " + tone(r.day)}>{signed(r.day)}</td>
                <td className={"num " + tone(r.unrealized)}>{signed(r.unrealized)}</td>
                <td className={"num " + tone(r.unrealized_pct)}>{pct(r.unrealized_pct)}</td>
                <td className="num">{pct(r.weight, 1)}</td>
                <td className="num">{vnd(r.stop)}</td>
                <td className={"num " + tone(r.at_stop)}>{signed(r.at_stop)}</td>
                <td><input type="range" min={-10} max={10} step={1} value={moves.pct[r.symbol] ?? 0} aria-label={`Giả sử ${r.symbol}`}
                  onChange={(e) => onMove({ ...moves, pct: { ...moves.pct, [r.symbol]: Number(e.target.value) } })} /> {moves.pct[r.symbol] ?? 0}%</td>
                {moved && <td className={"num " + tone(r.change)}>{signed(r.change)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted">"Bán được" là phần đã về tài khoản. Lãi lỗ chưa trừ lãi vay margin; giá vốn là số TCBS báo. Mã đã bán hết trong ngày không có trong bảng.</p>
      </div>
    </>
  );
}

export default function Account() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [moves, setMoves] = useState<Moves>({ all: 0, pct: {} });
  const timer = useRef<number | undefined>(undefined);
  const load = useCallback((m: Moves) => {
    const q = query(m);
    getJSON<Data>(q ? `/api/account/whatif?${q}` : "/api/account").then((d) => { setData(d); setError(null); })
      .catch((e: Error) => setError(e.message));
  }, []);
  useEffect(() => load(moves), []); // eslint-disable-line react-hooks/exhaustive-deps
  const onMove = (m: Moves) => {
    setMoves(m);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => load(m), 200);
  };
  if (!data) return <p>{error ? `Không đọc được dữ liệu: ${error}` : "Đang tải…"}</p>;
  return <AccountView data={data} onMove={onMove} moves={moves} />;
}
```

- [ ] **Step 4: Implement `ui/src/Status.tsx`**

```tsx
import { useEffect, useState } from "react";
import { getJSON, type Status as Data } from "./api";

export function StatusView({ data }: { data: Data }) {
  const s = data.scan;
  return (
    <div className="row">
      <div className="panel">
        <div className="label">Vòng quét</div>
        {!s.running ? "Không chạy" : <>
          {s.in_session ? "Đang trong phiên" : "Ngoài phiên"}{s.no_session && " · hôm nay không có phiên"}
          <div>Thành công cuối: {s.last_ok ?? "—"} · thử cuối: {s.last_try ?? "—"} · tới: {s.next_at ?? "—"}</div>
          {s.error && <div className="down">Lỗi ({s.failures} lần): {s.error}</div>}
          {s.book_error && <div className="down">Tài khoản: {s.book_error}</div>}
        </>}
      </div>
      <div className="panel">
        <div className="label">Đăng nhập TCBS</div>
        {data.tcbs.signed_in ? <>Hết hạn lúc {data.tcbs.expires_at}{data.tcbs.seconds_left != null && ` (còn ${Math.floor(data.tcbs.seconds_left / 3600)} giờ ${Math.floor((data.tcbs.seconds_left % 3600) / 60)} phút)`}</> : <>Chưa đăng nhập: <code>tradingagents login tcbs</code></>}
      </div>
      <div className="panel">
        <div className="label">DocGraph</div>
        {data.docgraph.configured ? <>Đã cấu hình: {data.docgraph.url}</> : "Chưa cấu hình"}
        <div className="muted">Không kiểm tra server có đang chạy.</div>
      </div>
      <div className="panel">
        <div className="label">Thu thập dữ liệu (collect)</div>
        {data.collect ? <>Ngày {data.collect.day}, lúc {data.collect.at}</> : "Chưa chạy"}
      </div>
    </div>
  );
}

export default function Status() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { getJSON<Data>("/api/status").then(setData).catch((e: Error) => setError(e.message)); }, []);
  if (!data) return <p>{error ? `Không đọc được dữ liệu: ${error}` : "Đang tải…"}</p>;
  return <StatusView data={data} />;
}
```

- [ ] **Step 5: Wire them in `App.tsx`**: import `Account` and `Status`; replace `<p>Tài khoản</p>` with `<Account />` and `<p>Trạng thái</p>` with `<Status />`.

- [ ] **Step 6: Run tests and build**

Run: `cd ui && npx vitest run && npm run build`
Expected: all tests pass; the build succeeds.

---

### Task 10: Docs and code graph

**Files:**
- Modify: `HUONG_DAN.md`, `CLAUDE.md`, `docs/codegraph/MODULES.md`, `docs/codegraph/SYMBOLS.md`

- [ ] **Step 1: `HUONG_DAN.md`** — add a new section right after section `## 3k. Báo cáo phân tích của công ty chứng khoán` (and before the next `## ` heading):

```markdown
## 3l. Giao diện web: `ui`

Một trang web chạy trên máy bạn, chỉ đọc, không đặt lệnh.

```bash
uv pip install --python .venv/bin/python -e ".[ui]"     # một lần
cd ui && npm install && npm run build && cd ..          # một lần, và sau mỗi lần cập nhật giao diện
tradingagents ui --open                                 # http://127.0.0.1:8700
```

- **Tổng quan**: VN-Index, VN30, độ rộng, khối ngoại, bốn ô tài khoản (tổng tài sản, lãi/lỗ chưa chốt, hôm nay, nếu bán hết), chart nhỏ của mã đang giữ và mã trong kế hoạch (vùng mua tô xanh, mức cắt lỗ đường đứt), kế hoạch, thị trường thế giới, và cột cảnh báo.
- **Tài khoản**: từng mã với số lượng (phần bán được), giá vốn, lãi/lỗ hôm nay và chưa chốt, tỷ trọng, lãi/lỗ nếu chạm mức cắt lỗ; kéo thanh để xem lãi/lỗ khi giá một mã hay cả danh mục thay đổi.
- **Trạng thái**: vòng quét, thời hạn đăng nhập TCBS, DocGraph, lần `collect` gần nhất.

Trong phiên (09:00–15:00, thứ Hai đến thứ Sáu), giao diện tự chạy `scan` mỗi 2 phút (không gọi model), đọc tài khoản TCBS và đẩy số mới lên trang. Cảnh báo, giá và lệnh khớp trong ngày được ghi vào nhật ký như khi bạn chạy `scan`. Ngoài phiên, trang đọc số của `morning`/`evening`. Mỗi số có nhãn "giá đang khớp" hoặc "giá đóng cửa" và giờ.

- TCBS hết đăng nhập: trang giữ số cũ kèm giờ và nhắc `tradingagents login tcbs`.
- Quá 5 phút không quét được trong phiên: số liệu hiện nhãn "cũ". Lỗi 3 lần liên tiếp: dải báo đỏ.
- Ngày lễ: sau 9:20 nếu chỉ số chưa có phiên hôm nay, giao diện dừng quét đến hôm sau.
- Lãi/lỗ chưa trừ lãi vay margin (API không trả dư nợ), dùng phí 0,15% mỗi chiều và thuế 0,1% (đổi phí trong `risk_limits.fee_pct`).
- Trang chỉ nghe trên 127.0.0.1: không mở được từ máy khác.
```

- [ ] **Step 2: `CLAUDE.md`** — in the commands block, add `ui` to the CLI list line (`# the CLI: up, down, status, rank, ...`): insert `ui, ` right after `status, `. In "Architecture (Vietnam layer)", item 4 "Measuring", add a bullet after the `services.py` bullet:

```markdown
   - `ui/` (React) and `tradingagents/ui/` (FastAPI): `tradingagents ui`, read only on 127.0.0.1; `scanloop` runs `scan.run` every 2 minutes in the session (no review), `views` builds each screen from the records, `pnl` computes the account's profit and loss.
```

- [ ] **Step 3: Regenerate the code graph**

Run: `.venv/bin/python scripts/codegraph.py && .venv/bin/python scripts/codegraph.py --check`
Expected: "Code graph is up to date."

- [ ] **Step 4: Full checks**

Run: `.venv/bin/python -m pytest -q && uvx ruff check tradingagents cli tests && (cd ui && npx vitest run && npm run build)`
Expected: all Python tests pass; ruff shows only the 5 known warnings; frontend tests pass and the build succeeds.
