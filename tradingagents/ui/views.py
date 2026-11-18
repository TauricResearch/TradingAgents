"""What each screen of the UI shows: built from the records (the journal, the latest ranking,
``market.db``) and the scan loop's latest reading. Read only: nothing here writes, and every
price carries its time and whether it is a live match or a close."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from tradingagents import daily, executions, guard, paper, rank
from tradingagents.ui import pnl
from tradingagents.ui.scanloop import EVERY, RED_AFTER, LoopState

NO_ACCOUNT = ("Chưa có dữ liệu tài khoản: chạy `tradingagents evening VN30 --portfolio tcbs`, "
              "hoặc mở giao diện trong phiên.")
__all__ = ["EVERY", "account", "chart", "overview", "scan_status", "status"]


def _hm(t: datetime | None) -> str | None:
    return t.strftime("%H:%M") if t else None


def _recent(config: dict, basket: str, day: str, keep: int = 15) -> list[tuple[str, dict]]:
    """The last ``keep`` recorded days up to ``day``, oldest first: the tail of ``daily.journal``."""
    stems = sorted(p.stem for p in rank.journal_dir(config, basket).glob("*.json") if p.stem <= day)
    return [(d, daily.read_day(config, basket, d)) for d in stems[-keep:]]


def _evenings(days: list[tuple[str, dict]], day: str) -> list[tuple[str, dict]]:
    return [(d, b["evening"]) for d, b in days if d <= day and b.get("evening")]


def _latest(days: list[tuple[str, dict]], part: str, day: str) -> dict:
    return next((b[part] for d, b in reversed(days) if d <= day and b.get(part)), {})


def _stops(days: list[tuple[str, dict]], day: str) -> dict[str, float | None]:
    """Each holding's stop from the latest review in ``days`` (as ``scan.latest_levels`` reads it)."""
    for d, body in reversed(days):
        if d > day:
            continue
        for part in ("morning", "evening"):
            positions = ((body.get(part) or {}).get("holdings_review") or {}).get("positions")
            if positions:
                return {p["symbol"].upper(): p.get("stop") for p in positions}
    return {}


def _ranking(config: dict, basket: str) -> dict:
    rankings = rank.load_rankings(config, basket)
    return rankings[-1][1] if rankings else {}


def _zones(ranking: dict, prices: dict[str, float | None] | None = None) -> dict[str, list[float]]:
    """Each pick's entry zone; with the listing's price known, only levels within half to double of it."""
    out = {}
    for p in ranking.get("picks") or []:
        levels = rank.vnd_levels(p.get("entry_zone"))
        px = (prices or {}).get(p["symbol"])
        if px:
            levels = [v for v in levels if px / 2 <= v <= px * 2]
        if len(levels) >= 2:
            out[p["symbol"]] = sorted(levels[:2])
    return out


def scan_status(loop, now: datetime, state: LoopState | None = None) -> dict:
    """The scan loop's health for the banner, from one snapshot of its state."""
    if loop is None:
        return {"running": False}
    s, day = state or loop.state, now.date().isoformat()
    in_session = loop.in_session(now, s)
    return {"running": True, "in_session": in_session, "last_ok": _hm(s.last_ok), "last_try": _hm(s.last_try),
            "next_at": _hm(s.last_try + loop.every) if in_session and s.last_try else None,
            "error": s.error, "failures": s.failures, "red": s.failures >= RED_AFTER, "stale": loop.stale(now, s),
            "no_session": s.no_session == day, "book_error": s.book_error}


def account(config: dict, basket: str, loop, now: datetime, moves: dict | None = None, *,
            state: LoopState | None = None, days: list[tuple[str, dict]] | None = None,
            ranking: dict | None = None) -> dict:
    """The real account's rows and totals (``pnl.table``), or after ``moves`` (``pnl.whatif``):
    in the session from the loop's book and quotes, else from the last evening's record.
    ``state``, ``days`` and ``ranking`` are what the caller has already read."""
    day = now.date().isoformat()
    days = _recent(config, basket, day) if days is None else days
    ranking = _ranking(config, basket) if ranking is None else ranking
    state = state or (loop.state if loop is not None else None)
    result = state.result if state is not None else None
    quotes = (getattr(result, "quotes", None) or {}) if getattr(result, "day", None) == day else {}
    ref_as_of = None
    evenings = _evenings(days, day)
    closed = rank.session_closed(day, now)
    book_today = state is not None and state.book is not None and state.book_at and state.book_at.date() == now.date()
    if book_today and not (closed and evenings and evenings[-1][0] == day):   # a written evening is the final word
        holdings = [pnl.Holding(symbol=r["symbol"], shares=r["shares"], cost=r["cost"],
                                price=(quotes.get(r["symbol"]) or {}).get("price") or r["price"],
                                ref=(quotes.get(r["symbol"]) or {}).get("ref") or None,
                                available=r["available"], settling=r["settling"])
                    for r in pnl.holdings_from_book(state.book)]
        cash, as_of, fills_day = pnl.cash_from_book(state.book), state.book_at.isoformat(timespec="minutes"), day
        source = "last" if closed else "live"
    else:
        if not evenings:
            return {"source": None, "as_of": None, "rows": [], "message": NO_ACCOUNT,
                    "book_error": state.book_error if state else ""}
        as_of, ev = evenings[-1]
        fills_day = as_of
        before = (evenings[-2][1].get("account") or {}).get("positions") or {} if len(evenings) > 1 else {}
        ref_as_of = evenings[-2][0] if len(evenings) > 1 else None
        acc = ev.get("account") or {}
        holdings = [pnl.Holding(symbol=s, shares=p["shares"], cost=p.get("cost"), price=p.get("price"),
                                ref=(before.get(s) or {}).get("price"))
                    for s, p in (acc.get("positions") or {}).items()]
        cash, source = acc.get("cash"), "close"
    fills = [{k: m[k] for k in ("symbol", "side", "shares", "price")}
             for m in executions.kept(dict(days).get(fills_day, {}))]
    stops = _stops(days, day)
    zones = _zones(ranking, {h.symbol: h.price for h in holdings})
    for h in holdings:
        h.stop = stops.get(h.symbol)
        h.zone = tuple(zones[h.symbol]) if h.symbol in zones else None
    fee, tax = guard.Limits.from_config(config).fee_pct, paper.TAX_PCT
    figures = pnl.whatif(holdings, cash, fills, fee, tax, **moves) if moves else pnl.table(holdings, cash, fills, fee, tax)
    return {"source": source, "as_of": as_of, "ref_as_of": ref_as_of, "message": "",
            "book_error": state.book_error if state else "", "fee_pct": fee, "tax_pct": tax, **figures}


def _indices(scans: dict, evenings: list[tuple[str, dict]], day: str, closed: bool) -> dict:
    """The indices: today's scan (``live``, or ``last`` once the session is over) until the evening
    is written, else the evening's closes against the one before."""
    if scans.get("indices") and not (evenings and evenings[-1][0] == day):
        kind = "last" if closed else "live"
        return {code: ({**v, "kind": "close", "as_of": v["date"]} if v.get("date") and v["date"] < day
                       else {**v, "kind": kind, "as_of": f"{day} {scans.get('last_at')}"})
                for code, v in scans["indices"].items()}
    if not evenings:
        return {}
    ev_day, ev = evenings[-1]
    prev = (evenings[-2][1].get("closes") or {}) if len(evenings) > 1 else {}
    prev_day = evenings[-2][0] if len(evenings) > 1 else None
    return {code: {"last": last, "prev": prev.get(code), "change": last / prev[code] - 1 if prev.get(code) else None,
                   "kind": "close", "as_of": ev_day, "prev_as_of": prev_day}
            for code, last in (ev.get("closes") or {}).items()}


def _plan(ranking: dict, evenings: list[tuple[str, dict]]) -> dict | None:
    if not ranking:
        return None
    stance = ranking.get("stance") or {}
    ev_plan = (evenings[-1][1].get("plan") or {}) if evenings else {}
    return {"ranked_on": ranking.get("as_of"), "stance": stance.get("stance"),
            "exposure_pct": ev_plan.get("exposure_pct", stance.get("exposure_pct")),
            "target_pct": stance.get("target_pct"), "triggers": ev_plan.get("triggers") or {}}


def _bars(config: dict, symbols: list[str], day: str) -> tuple[dict[str, list], str | None]:
    """Each listing's minute closes of the latest collected day up to ``day``, as ``[HH:MM, close]``,
    and that day."""
    from tradingagents import collect

    out: dict[str, list] = {s: [] for s in symbols}
    path = collect.db_path(config)
    if not symbols or not path.is_file():
        return out, None
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.5)
    try:
        latest = conn.execute("SELECT MAX(day) FROM bars_1m WHERE day <= ?", (day,)).fetchone()[0]
        if latest is None:
            return out, None
        marks = ",".join("?" * len(symbols))
        for symbol, ts, close in conn.execute(
                f"SELECT symbol, ts, close FROM bars_1m WHERE day = ? AND symbol IN ({marks}) ORDER BY ts",
                (latest, *symbols)):
            out[symbol].append([ts[11:16], close])
    except sqlite3.Error:
        return {s: [] for s in symbols}, None
    finally:
        conn.close()
    return out, latest


def _tiles(config: dict, scans: dict, acc: dict, ranking: dict, day: str, kind: str) -> list[dict]:
    """A tile per holding and pick. ``kind`` labels today's scan points (live, last or close). A
    listing with none reads the day's collected minutes, else its row's close: a close either way.
    The account's price and reference serve only when the account is the session's own."""
    rows = {r["symbol"]: r for r in acc.get("rows") or []}
    own = acc.get("source") in ("live", "last")
    symbols = list(dict.fromkeys([*rows, *(p["symbol"] for p in ranking.get("picks") or [])]))
    points: dict[str, list] = {s: [] for s in symbols}
    for p in scans.get("points") or []:
        for s, price in (p.get("prices") or {}).items():
            if s in points:
                points[s].append([p["at"], price])
    stamp = f"{day} {scans['last_at']}" if scans.get("last_at") else day
    bare = [s for s in symbols if not points[s]]
    bars, bars_day = _bars(config, bare, day)
    prices, tiles = {}, []
    for s in symbols:
        r, line = rows.get(s, {}), points[s]
        if line:
            tile_kind, as_of = kind, stamp
        else:
            line = bars.get(s) or []
            tile_kind, as_of = "close", bars_day if line else (acc.get("as_of") if r else None)
        row_price = r.get("price") if (own or not points[s]) else None
        prices[s] = row_price if row_price is not None else (line[-1][1] if line else None)
        tiles.append({"symbol": s, "held": s in rows, "ref": r.get("ref") if own or not points[s] else None,
                      "points": line, "kind": tile_kind, "as_of": as_of, "stop": r.get("stop"),
                      "cost": r.get("cost"), "weight": r.get("weight"), "alert": False})
    picks = {p["symbol"]: p for p in ranking.get("picks") or []}
    zones = _zones(ranking, prices)
    alerting = {a["symbol"] for a in scans.get("alerts") or [] if a.get("level") in ("action", "watch")}
    for t in tiles:
        s = t["symbol"]
        t["price"], t["zone"], t["alert"] = prices[s], zones.get(s), s in alerting
        pick = picks.get(s)
        t["action"] = pick.get("action") if pick else None
        t["buy_on"] = int(pick["buy_on"]) if pick and pick.get("buy_on") is not None else None
        t["entry_zone"] = rank.vnd_levels(pick["entry_zone"]) or None if pick and pick.get("entry_zone") else None
    return tiles


def _tcbs(now: datetime) -> dict:
    from tradingagents.dataflows.vendors import tcbs

    exp = tcbs.token_claims().get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        exp = None
    expired = bool(exp) and exp <= now.timestamp()
    return {"signed_in": tcbs.signed_in() and not expired,
            "expires_at": datetime.fromtimestamp(exp, tz=now.tzinfo).isoformat(timespec="minutes") if exp else None,
            "seconds_left": max(0, int(exp - now.timestamp())) if exp else None, "expired": expired}


def overview(config: dict, basket: str, loop, now: datetime) -> dict:
    """The home screen: indices, plan, alerts, the account and a tile per listing, each with its time and kind."""
    day = now.date().isoformat()
    state = loop.state if loop is not None else None
    days = _recent(config, basket, day)
    scans = dict(days).get(day, {}).get("scans") or {}
    evenings = _evenings(days, day)
    ranking = _ranking(config, basket)
    acc = account(config, basket, loop, now, state=state, days=days, ranking=ranking)
    has_evening = bool(evenings and evenings[-1][0] == day)
    closed = rank.session_closed(day, now) or has_evening
    last_rerank = (evenings[-1][1].get("rerank") or []) if evenings else []
    keys = ("source", "as_of", "capital", "stocks", "cash", "unrealized", "unrealized_pct", "day", "if_sold",
            "sell_costs", "complete", "book_error", "message", "ref_as_of")
    return {"day": day, "now": now.isoformat(timespec="seconds"),
            "indices": _indices(scans, evenings, day, closed),
            "breadth": evenings[-1][1].get("breadth") if evenings else None,
            "width": scans.get("width"),
            "world": _latest(days, "morning", day).get("world") or [],
            "plan": _plan(ranking, evenings),
            "rerank": list(dict.fromkeys([*last_rerank, *(scans.get("replan") or [])])),
            "alerts": list(reversed(scans.get("alerts") or [])),
            "account": {k: acc.get(k) for k in keys},
            "tiles": _tiles(config, scans, acc, ranking, day, "close" if has_evening else "last" if closed else "live"),
            "scan": scan_status(loop, now, state),
            "tcbs": _tcbs(now)}


def _last_collect(config: dict) -> dict | None:
    from tradingagents import collect

    path = collect.db_path(config)
    if not path.is_file():
        return None
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.5)
    try:
        row = conn.execute("SELECT day, at FROM collect_runs WHERE status = 'ok' ORDER BY at DESC LIMIT 1").fetchone()
    except sqlite3.Error:
        row = None
    finally:
        conn.close()
    return {"day": row[0], "at": row[1]} if row else None


def status(config: dict, loop, now: datetime) -> dict:
    """The status page: the scan loop, the TCBS sign-in, DocGraph and the last collection."""
    state = loop.state if loop is not None else None
    return {"scan": scan_status(loop, now, state), "tcbs": _tcbs(now),
            "docgraph": {"configured": bool(config.get("docgraph_url")), "url": config.get("docgraph_url")},
            "collect": _last_collect(config)}


def _candle(points: list, t: str) -> dict:
    """One candle from ``[time, price]`` points (no volume is known for them)."""
    prices = [p[1] for p in points]
    return {"t": t, "o": prices[0], "h": max(prices), "l": min(prices), "c": prices[-1], "v": 0.0}


def chart(config: dict, basket: str, symbol: str, loop, now: datetime, tf: str = "day",
          days: int | None = None) -> dict | None:
    """Everything the chart of one listing draws: daily candles from ``market.db``, today's line (scan
    points, else the collected minutes), the plan's levels, real and paper trades and the day's alerts.
    ``None`` when the listing is neither held nor in the latest ranking. Only ``tf="day"`` is built."""
    from tradingagents import collect, scan

    symbol = symbol.upper()
    day = now.date().isoformat()
    recent = _recent(config, basket, day, keep=120)
    ranking = _ranking(config, basket)
    acc = account(config, basket, loop, now, days=recent, ranking=ranking)
    row = next((r for r in acc.get("rows") or [] if r["symbol"] == symbol), None)
    if row is None and symbol not in {p["symbol"] for p in ranking.get("picks") or []}:
        return None
    scans = dict(recent).get(day, {}).get("scans") or {}
    closed = rank.session_closed(day, now)

    # Prefer bars_1m for today when collect has already run (spec 4b / section 8).
    bars_today, bars_day = _bars(config, [symbol], day)
    scan_line = [[p["at"], p["prices"][symbol]] for p in scans.get("points") or [] if symbol in (p.get("prices") or {})]
    if bars_day == day and bars_today.get(symbol):
        line, source = bars_today[symbol], "bars"
    elif scan_line:
        line, source = scan_line, "scan"
    else:
        line, source = [], "scan"
    today = {"candle": _candle(line, day), "points": scan_line or line, "source": source} if line else None

    candles = [{"t": b["day"], "o": b["open"], "h": b["high"], "l": b["low"], "c": b["close"], "v": b["volume"]}
               for b in collect.daily_bars(collect.db_path(config), [symbol]) if not (today and b["day"] == day)]
    if days:
        candles = candles[-days:]

    px = (row or {}).get("price") or (line[-1][1] if line else None)
    zone = _zones(ranking, {symbol: px}).get(symbol)
    levels = {"entry_zone": zone, "stop": _stops(recent, day).get(symbol),
              "take_profit": scan.latest_levels(config, basket, day).get(symbol, {}).get("take_profit"),
              "cost": (row or {}).get("cost")}

    real = []
    for d, body in recent:
        for m in executions.kept(body):
            if (m.get("symbol") or "").upper() != symbol:
                continue
            at = m.get("time") or ""
            real.append({"day": at[:10] or d, "time": at[11:16], "side": "buy" if m["side"] == "O" else m["side"],
                         "price": m["price"], "shares": m["shares"], "odd": m["side"] == "O"})
    held_paper = paper.load(config, basket) or {}
    sim = [{"day": t["day"], "time": t.get("time") or "", "side": t["side"], "price": t["price"], "shares": t["shares"]}
           for t in held_paper.get("trades") or [] if (t.get("symbol") or "").upper() == symbol]

    alerts = [{k: a.get(k) for k in ("at", "level", "kind", "message")}
              for a in scans.get("alerts") or [] if a.get("symbol") == symbol]
    last = candles[-1]["t"] if candles else None
    return {"symbol": symbol, "tf": tf, "candles": candles, "today": today, "levels": levels,
            "real_trades": real, "paper_trades": sim, "alerts": alerts, "held": row is not None,
            "as_of": day if today else last, "kind": "close" if closed or not today else "live"}
