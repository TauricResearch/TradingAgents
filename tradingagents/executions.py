"""The account's real executions, and what they teach the paper account about odd lots.

TCBS keeps a sub-account's matched trades for the day only (``tcbs.matching_details``),
and when it drops them is not documented, so they are captured during the session
(``capture``, run every few minutes by ``tradingagents executions --capture``) and again
in the evening: each read adds the trades not yet kept to the day's journal and notes
when it read and how many it found, so the drop's hour shows in the reads. Each odd-lot fill (an order of under 100 shares) is then set against the main
board's minute bars of its day, from when the order was placed: when the board first traded at the limit, how far past
the limit it had gone by the fill (in price steps), how many minutes later the fill came,
and whether the fill was at the limit or better. Their medians say how the paper
account's odd lots should fill (``paper_odd_ticks``), in place of a guess.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from statistics import median

from tradingagents import paper

logger = logging.getLogger(__name__)

_TIME = re.compile(r"(\d{1,2}):(\d{2})")
MIN_SAMPLES = 10              # fewer odd-lot fills than this suggest nothing


def fill_time(text: str) -> str | None:
    """``HH:MM`` of an execution time as TCBS writes it ("09:16:05", "03/11/2026 09:16:05", ISO)."""
    found = _TIME.search(str(text or ""))        # a date is written with / or -, so the first HH:MM is the time
    return f"{int(found.group(1)):02d}:{found.group(2)}" if found else None


def _minutes(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def is_odd(m: dict) -> bool:
    """Whether the execution belongs to an odd-lot order (1-99 shares)."""
    q = m.get("order_shares") or m.get("shares")
    return bool(q) and q < paper.LOT


def _key(m: dict) -> tuple:
    return (m.get("account"), m.get("trade_id") or (m.get("order_id"), m.get("time"), m.get("shares"), m.get("price")))


def kept(day_record: dict) -> list[dict]:
    """The executions a day's journal keeps: those captured, and an evening's of an older journal."""
    out, seen = [], set()
    for m in ((day_record.get("executions") or {}).get("trades") or []) + \
            ((day_record.get("evening") or {}).get("executions") or []):
        if _key(m) not in seen:
            seen.add(_key(m))
            out.append(m)
    return out


def capture(config: dict, basket: str, day: str, fetch: Callable) -> tuple[list[dict], int]:
    """Read the day's executions (``fetch()``) and add those not yet kept to the day's journal;
    returns ``(every execution kept for the day, how many this read added)``. A read that finds
    fewer than before (TCBS has dropped them) keeps what was kept."""
    from datetime import datetime

    from tradingagents.daily import read_day, write_top

    found = fetch()
    body = read_day(config, basket, day)
    fresh = {_key(m): m for m in found}
    # A trade kept before a later read learned more (when its order was placed) takes it in.
    trades = [{**m, "order_time": fresh[_key(m)].get("order_time")}
              if not m.get("order_time") and fresh.get(_key(m), {}).get("order_time") else m for m in kept(body)]
    seen = {_key(m) for m in trades}
    new = [m for m in found if _key(m) not in seen]
    reads = ((body.get("executions") or {}).get("reads") or []) + [
        {"at": datetime.now().isoformat(timespec="seconds"), "found": len(found), "added": len(new)}]
    write_top(config, basket, day, "executions", {"trades": trades + new, "reads": reads})
    return trades + new, len(new)


def recorded(config: dict, basket: str) -> list[tuple[str, dict]]:
    """``(day, execution)`` of every execution the journal keeps, oldest first."""
    from tradingagents.daily import journal

    return [(d, m) for d, r in journal(config, basket) for m in kept(r)]


def measure(m: dict, minutes: list[dict]) -> dict | None:
    """What one odd-lot fill says, against the main board's minutes of its day; None when its
    time, its limit or the minutes are missing."""
    when, limit, price = fill_time(m.get("time")), m.get("order_price"), m.get("price")
    if not when or not limit or not price or not minutes:
        return None
    step = paper.tick(limit)
    session = [x for x in minutes if paper.OPEN_AUCTION < x["time"] < paper.CLOSE_AUCTION]
    # Only the minutes the order existed say anything about how it fills. Without its time, the
    # board's earlier moves would pass for a lag, so the fill is shown but not measured.
    placed = fill_time(m.get("order_time"))
    if placed:
        session = [x for x in session if x["time"] >= placed]
    buy = m["side"] == "buy"
    reached = [x for x in session if (x["low"] <= limit if buy else x["high"] >= limit)]
    if not reached:
        return {"symbol": m["symbol"], "side": m["side"], "limit": limit, "price": price, "time": when,
                "touched": None, "delay": None, "ticks_beyond": None, "better_ticks": 0}
    touched = reached[0]["time"]
    upto = [x for x in session if touched <= x["time"] <= when]
    extreme = min(x["low"] for x in upto) if buy else max(x["high"] for x in upto)
    beyond = int(round((limit - extreme) / step)) if buy else int(round((extreme - limit) / step))
    if not placed:
        return {"symbol": m["symbol"], "side": m["side"], "limit": limit, "price": price, "time": when,
                "touched": touched, "delay": None, "ticks_beyond": None,
                "better_ticks": int(round((limit - price) / step)) if buy else int(round((price - limit) / step))}
    start, end = _minutes(touched), _minutes(when)
    delay = end - start
    if start <= _minutes("11:30") and end >= _minutes("13:00"):   # the lunch break is not waiting
        delay -= 90
    better = int(round((limit - price) / step)) if buy else int(round((price - limit) / step))
    return {"symbol": m["symbol"], "side": m["side"], "limit": limit, "price": price, "time": when,
            "touched": touched, "delay": max(delay, 0), "ticks_beyond": max(beyond, 0), "better_ticks": better}


def calibrate(config: dict, basket: str = "VN30", minutes: Callable | None = None) -> dict:
    """The journal's odd-lot fills measured against the board, and what they suggest:
    ``{samples, measured, median_ticks_beyond, median_delay, at_limit, suggested_odd_ticks}``;
    the suggestion is None under ``MIN_SAMPLES`` fills."""
    minutes = minutes or paper.minute_bars
    cache: dict[tuple[str, str], list[dict] | None] = {}
    measured = []
    for day, m in recorded(config, basket):
        if not is_odd(m):
            continue
        key = (m["symbol"], day)
        if key not in cache:
            try:
                cache[key] = minutes(m["symbol"], day)
            except Exception as exc:  # noqa: BLE001 — that fill is left unmeasured
                logger.warning("No minute bars for %s on %s: %s", m["symbol"], day, exc)
                cache[key] = None
        row = measure(m, cache[key] or [])
        if row is not None:
            measured.append({**row, "day": day})
    beyond = [r["ticks_beyond"] for r in measured if r["ticks_beyond"] is not None]
    delays = [r["delay"] for r in measured if r["delay"] is not None]
    return {"samples": len(measured), "measured": measured,
            "median_ticks_beyond": median(beyond) if beyond else None,
            "median_delay": median(delays) if delays else None,
            "at_limit": (sum(1 for r in measured if r["better_ticks"] == 0) / len(measured)) if measured else None,
            "suggested_odd_ticks": (max(1, int(round(median(beyond)))) if len(beyond) >= MIN_SAMPLES else None)}
