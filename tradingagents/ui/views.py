"""What each screen of the UI shows: built from the records (the journal, the latest ranking,
``market.db``) and the scan loop's latest reading. Read only: nothing here writes, and every
price carries its time and whether it is a live match or a close."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from tradingagents import daily, executions, guard, paper, rank
from tradingagents.ui import pnl, reports
from tradingagents.ui.scanloop import EVERY, RED_AFTER, LoopState

NO_ACCOUNT = ("Chưa có dữ liệu tài khoản: chạy `tradingagents evening VN30 --portfolio tcbs`, "
              "hoặc mở giao diện trong phiên.")
__all__ = ["EVERY", "account", "chart", "office", "overview", "scan_status", "status"]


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
    alerting = {a.get("symbol") for a in scans.get("alerts") or [] if a.get("level") in ("action", "watch")}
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


def overview(config: dict, basket: str, loop, now: datetime, *, account_rows: dict | None = None) -> dict:
    """The home screen: indices, plan, alerts, the account and a tile per listing, each with its time and kind.
    ``account_rows``, when given, is filled with the account's rows by symbol (the screen itself has only totals)."""
    day = now.date().isoformat()
    state = loop.state if loop is not None else None
    days = _recent(config, basket, day)
    scans = dict(days).get(day, {}).get("scans") or {}
    evenings = _evenings(days, day)
    ranking = _ranking(config, basket)
    acc = account(config, basket, loop, now, state=state, days=days, ranking=ranking)
    if account_rows is not None:
        account_rows.update({r["symbol"]: r for r in acc.get("rows") or []})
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


# --- the office screen ----------------------------------------------------------------------------

OFFICE_HOST = "127.0.0.1 · trên máy này"
_INDEX_CODES = {"VNINDEX", "VN30"}
_ACTIVITY_LIMIT = 20
_RUN_AGENTS = (("morning", "Báo cáo sáng"), ("evening", "Báo cáo chiều"),
               ("collect", "Thu thập dữ liệu"), ("research", "Phân tích mã"))
_LEANS = (("Nghiêng Bull", {"buy", "overweight"}), ("Trung lập", {"hold"}),
          ("Nghiêng Bear", {"underweight", "sell"}))
_REPORT_TIME = re.compile(r"_\d{4}-\d{2}-\d{2}_(\d{2})-(\d{2})-\d{2}(?:\.md)?$")


def _room(room_id: str, name: str, href: str, metrics: list[tuple[str, object]], note: str | None = None,
          details: list[dict] | None = None) -> dict:
    return {"id": room_id, "name": name, "href": href,
            "metrics": [{"label": label, "value": value} for label, value in metrics], "note": note,
            "details": details or []}


def _row(kind: str, href: str, **values) -> dict:
    """One line of a room's details: its kind first, where it leads last."""
    return {"kind": kind, **values, "href": href}


def _href(symbol: str | None, indices: dict) -> str:
    return "#/" if not symbol or symbol in _INDEX_CODES or symbol in indices else f"#/chart/{symbol}"


def _symbol_href(symbol: str | None, indices: dict) -> str:
    """A detail row's link to one listing's chart: the code upper-case without its exchange suffix,
    and the dashboard when that is not a code the chart route takes."""
    code = str(symbol or "").upper().split(".")[0]
    return _href(code, indices) if re.fullmatch(r"[A-Z0-9]+", code) else "#/"


def _report_href(name: str) -> str:
    return f"#/control?report={quote(name, safe='')}"


def _report_time(name: str) -> str | None:
    """``HH:MM`` from a report's name; ``None`` when the name has no time."""
    m = _REPORT_TIME.search(name)
    return f"{m[1]}:{m[2]}" if m else None


def _analysis(config: dict, report: dict) -> tuple[set[str], str]:
    """One saved analysis: its lines, and the final rating from its header in lower case. A file
    that cannot be read has neither."""
    from tradingagents.memory.docgraph import _REPORT_HEADER

    try:
        text = (Path(config["final_reports_dir"]).expanduser() / report["name"]).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return set(), ""
    rating = next((v for k, v in _REPORT_HEADER.findall(text[:2000]) if k == "Rating"), "")
    return set(text.splitlines()), rating.strip().strip("*").strip().lower()


def _debate_rooms(config: dict, today: list[dict]) -> list[dict]:
    """The news and the bull/bear rooms, from the newest analysis of each listing among ``today``'s."""
    newest: dict[str, dict] = {}
    for r in sorted((r for r in today if r["type"] == "research" and not r["is_dir"]), key=lambda r: r["name"]):
        newest[r["ticker"]] = r
    analyses = {ticker: _analysis(config, r) for ticker, r in newest.items()}
    read = list(analyses.values())
    leans = {label: sum(rating in ratings for _, rating in read) for label, ratings in _LEANS}
    # what follows the ticker in a name is the report's date and time
    latest = max(newest.values(), key=lambda r: r["name"].split("_", 1)[1], default=None)
    note = None if newest else "Chưa có phân tích hôm nay"

    def having(*agents: str) -> int:
        return sum(any(f"### {a}" in lines for a in agents) for lines, _ in read)

    def rows(**flags: str) -> list[dict]:
        """A row per listing, by ticker: whether its analysis has each of ``flags``'s sections."""
        out = []
        for ticker, r in sorted(newest.items()):
            lines, rating = analyses[ticker]
            out.append(_row("analysis", _report_href(r["name"]), ticker=ticker, symbol=ticker.split(".")[0],
                            at=_report_time(r["name"]), report=r["name"],
                            **{key: f"### {agent}" in lines for key, agent in flags.items()},
                            rating=rating or None))
        return out

    return [
        _room("news", "Phòng Tin tức", "#/control", [
            ("Mã có tin hôm nay", having("News Analyst")),
            ("Mã có tâm lý hôm nay", having("Sentiment Analyst")),
            ("Mã phân tích gần nhất", latest["ticker"] if latest else None)], note,
            rows(news="News Analyst", sentiment="Sentiment Analyst")),
        _room("debate", "Phòng Bull & Bear", "#/control", [
            ("Phiên tranh luận", having("Bull Researcher", "Bear Researcher")),
            *leans.items(),
            ("Chưa rõ", len(read) - sum(leans.values()))], note,
            rows(bull="Bull Researcher", bear="Bear Researcher")),
    ]


def _listings(width: dict) -> tuple[int | None, int | None]:
    """How many listings are up and down: the width holds shares of the basket."""
    total = width.get("listings")
    up, down = (round(width[k] * total) if total and width.get(k) is not None else None for k in ("up", "down"))
    return up, down


def _market_details(o: dict) -> list[dict]:
    width, breadth = o["width"] or {}, o["breadth"] or {}
    up, down = _listings(width)
    indices = [_row("index", "#/", code=code,
                    **{k: (o["indices"].get(code) or {}).get(k) for k in ("last", "change", "as_of")})
               for code in ("VNINDEX", "VN30")]
    net, source = width.get("foreign_net"), "live"
    if net is None:
        net, source = breadth.get("foreign_net"), "close"
    return [*indices,
            _row("width", "#/", up=up, down=down, listings=width.get("listings")),
            _row("breadth", "#/", **{k: breadth.get(k) for k in ("above_ma50", "above_ma200", "up_20d")}),
            _row("foreign", "#/", net=net, source=source if net is not None else None)]


def _strategy_details(o: dict, ranking: dict) -> list[dict]:
    plan = o["plan"] or {}
    tiles = {t["symbol"]: t for t in o["tiles"]}
    out = [_row("stance", "#/control",
                **{k: plan.get(k) for k in ("stance", "exposure_pct", "target_pct", "ranked_on")})]
    for pick in ranking.get("picks") or []:
        tile = tiles.get(pick["symbol"]) or {}
        stop = tile.get("stop")
        if stop is None:
            stop = next(iter(rank.vnd_levels(pick.get("stop"))), None)
        out.append(_row("pick", _symbol_href(pick["symbol"], o["indices"]), symbol=pick["symbol"],
                        held=bool(tile.get("held")),
                        **{k: tile.get(k) for k in ("action", "buy_on", "entry_zone")}, stop=stop))
    return out + [_row("rerank", "#/control", text=text) for text in o["rerank"]]


def _analyst_details(today: list[dict]) -> list[dict]:
    return [_row("report", _report_href(r["name"]), **{k: r[k] for k in ("name", "type", "ticker", "basket")},
                 at=_report_time(r["name"])) for r in today]


def _trading_details(o: dict, account_rows: dict[str, dict]) -> list[dict]:
    return [_row("position", _symbol_href(t["symbol"], o["indices"]), symbol=t["symbol"], held=t["held"],
                 shares=(account_rows.get(t["symbol"]) or {}).get("shares") if t["held"] else None,
                 **{k: t.get(k) for k in ("price", "action", "buy_on", "entry_zone")},
                 buy_today=t.get("action") in ("buy", "add"))
            for t in o["tiles"]]


def _risk_details(o: dict, killed: bool) -> list[dict]:
    alerts = [_row("alert", _symbol_href(a.get("symbol"), o["indices"]), level=a["level"], symbol=a.get("symbol"),
                   alert_kind=a.get("kind"), message=a.get("message"), at=a.get("at"))
              for a in o["alerts"] if a.get("level") in ("action", "watch")]
    return [_row("kill", "#/", on=killed), *alerts]


def _account_details(o: dict, account_rows: dict[str, dict]) -> list[dict]:
    totals = ("capital", "cash", "stocks", "unrealized", "day", "source", "as_of")
    holding = ("shares", "cost", "price", "value", "weight", "unrealized_pct")
    holdings = [_row("holding", _symbol_href(symbol, o["indices"]), symbol=symbol,
                     **{k: row.get(k) for k in holding})
                for symbol, row in sorted(account_rows.items())]
    return [_row("totals", "#/account", **{k: o["account"].get(k) for k in totals}), *holdings]


def _rooms(config: dict, o: dict, today: list[dict], killed: bool, account_rows: dict[str, dict],
           ranking: dict) -> list[dict]:
    indices, plan, acc = o["indices"], o["plan"] or {}, o["account"]
    up, down = _listings(o["width"] or {})
    up_down = f"{up}/{down}" if up is not None and down is not None else None
    levels = [a.get("level") for a in o["alerts"]]
    return [
        _room("market", "Phòng Thị trường", "#/", [
            *((code, (indices.get(code) or {}).get("change")) for code in ("VNINDEX", "VN30")),
            ("Tăng/giảm", up_down)], details=_market_details(o)),
        _room("strategy", "Phòng Chiến lược", "#/control", [
            ("Quan điểm", plan.get("stance")), ("Tỷ trọng CP", plan.get("exposure_pct")),
            ("Mục tiêu", plan.get("target_pct")), ("Xếp hạng ngày", plan.get("ranked_on")),
            ("Tín hiệu xếp lại", len(o["rerank"]))], None if o["plan"] else "Chưa có kế hoạch",
            _strategy_details(o, ranking)),
        _room("analysts", "Phòng Phân tích", "#/control", [
            ("Báo cáo hôm nay", len(today)),
            ("Phân tích mã hôm nay", sum(r["type"] == "research" for r in today))],
            details=_analyst_details(today)),
        _room("trading", "Phòng Giao dịch", "#/", [
            ("Mã trong kế hoạch", sum(not t["held"] for t in o["tiles"])),
            ("Mã đang giữ", sum(t["held"] for t in o["tiles"])),
            ("Lệnh mua hôm nay", sum(t["action"] in ("buy", "add") for t in o["tiles"]))],
            details=_trading_details(o, account_rows)),
        _room("risk", "Phòng Rủi ro", "#/", [
            ("Cảnh báo hành động", levels.count("action")), ("Cảnh báo theo dõi", levels.count("watch")),
            ("Khóa lệnh (KILL)", killed)], details=_risk_details(o, killed)),
        _room("account", "Phòng Tài khoản", "#/account", [
            ("Tổng tài sản", acc.get("capital")), ("Lãi/lỗ chưa chốt", acc.get("unrealized")),
            ("Hôm nay", acc.get("day"))], details=_account_details(o, account_rows)),
        *_debate_rooms(config, today),
    ]


def _agent(agent_id: str, name: str, state: str, detail: str | None = None) -> dict:
    return {"id": agent_id, "name": name, "state": state, "detail": detail}


def _agents(scan: dict, tcbs: dict, docgraph: dict, run: dict | None) -> list[dict]:
    """What each agent is doing (ready, running, blocked or off), with a line saying more."""
    if not scan.get("running"):
        agents = [_agent("scan", "Quét giá", "off")]
    elif scan.get("red"):       # failing outranks being in the session
        agents = [_agent("scan", "Quét giá", "blocked", scan.get("error") or None)]
    else:
        last = f"Lần quét cuối {scan['last_ok']}" if scan.get("last_ok") else None
        agents = [_agent("scan", "Quét giá", "running" if scan.get("in_session") else "ready", last)]

    for command, name in _RUN_AGENTS:
        mine = run is not None and run.get("command") == command
        if run is None:
            agents.append(_agent(command, name, "off"))
        elif mine and run.get("status") == "running":
            agents.append(_agent(command, name, "running"))
        elif mine and run.get("status") == "error":
            agents.append(_agent(command, name, "blocked", run.get("error")))
        else:
            agents.append(_agent(command, name, "ready"))

    if tcbs["expired"]:
        agents.append(_agent("tcbs", "Đăng nhập TCBS", "blocked", "Phiên TCBS đã hết hạn"))
    else:
        agents.append(_agent("tcbs", "Đăng nhập TCBS", "ready" if tcbs["signed_in"] else "off"))
    agents.append(_agent("docgraph", "DocGraph", "ready" if docgraph["configured"] else "off"))
    return agents


_MARKET_LINK = ("#/office?room=market", "Mở bảng Phòng Thị trường")
_RUN_LINK = ("#/control?section=run", "Mở Điều khiển: khối nút lệnh")


def _alert_link(a: dict, indices: dict) -> tuple[str, str]:
    """Where an alert opens: its listing's chart, or the market room for an index or a code the chart
    route does not take."""
    code = str(a.get("symbol") or "").upper().split(".")[0]
    if not code or code in _INDEX_CODES or code in indices or not re.fullmatch(r"[A-Z0-9]+", code):
        return _MARKET_LINK
    return f"#/chart/{code}", f"Mở biểu đồ {code}"


def _attention(o: dict, run: dict | None, killed: bool) -> list[dict]:
    """What needs a person: the failures first, then the warnings."""
    scan, out = o["scan"], []

    def add(level: str, text: str, href: str, title: str) -> None:
        out.append({"level": level, "text": text, "href": href, "title": title})

    if o["tcbs"]["expired"]:
        add("bad", "Phiên TCBS đã hết hạn — đăng nhập lại", "#/control?section=login",
            "Mở Điều khiển: khối đăng nhập TCBS")
    if scan.get("red"):
        add("bad", f"Quét lỗi {scan.get('failures')} lần liên tiếp: {scan.get('error')}", *_RUN_LINK)
    if killed:
        add("bad", "KILL đang bật — không mua mới", "#/office?room=risk", "Mở bảng Phòng Rủi ro")
    if run and run.get("status") == "error":
        add("bad", f"Lệnh {run.get('command')} lỗi: {run.get('error')}", *_RUN_LINK)
    if scan.get("book_error"):
        add("warn", f"Không đọc được tài khoản ({scan['book_error']})", "#/control", "Mở Điều khiển")
    if scan.get("stale"):
        last = f"lần quét thành công cuối lúc {scan['last_ok']}" if scan.get("last_ok") else "chưa quét được lần nào"
        add("warn", f"Số liệu cũ: {last}", *_MARKET_LINK)
    for a in o["alerts"]:
        if a.get("level") == "action":
            add("warn", f"{a.get('symbol')}: {a.get('message')}", *_alert_link(a, o["indices"]))
    return out


def _report_activity(r: dict) -> dict:
    """A report as an activity, timed by its name (``""`` when the name has no time)."""
    text = {"research": f"Báo cáo phân tích {r['ticker']}", "ranking": f"Xếp hạng {r['basket']}",
            "morning": f"Báo cáo sáng {r['basket']}", "evening": f"Báo cáo chiều {r['basket']}"}
    return {"at": _report_time(r["name"]) or "", "text": text.get(r["type"], f"Báo cáo {r['name']}"),
            "href": _report_href(r["name"]), "title": f"Mở báo cáo {r['name']}"}


def _activity(o: dict, today: list[dict], run: dict | None) -> list[dict]:
    """The day's alerts, the runner's last run and the day's reports, newest first."""
    items = []
    if run and run.get("command"):
        command = run["command"]
        href, title = _RUN_LINK
        if run.get("finished_at"):      # listed before the start: the newer of the two within one minute
            text = (f"Lệnh {command} lỗi: {run.get('error')}" if run.get("status") == "error"
                    else f"Lệnh {command} đã xong")
            items.append({"at": run["finished_at"], "text": text, "href": href, "title": title})
        if run.get("started_at"):
            items.append({"at": run["started_at"], "text": f"Bắt đầu lệnh {command}", "href": href, "title": title})
    for a in o["alerts"]:
        href, title = _alert_link(a, o["indices"])
        items.append({"at": a.get("at") or "", "text": f"{a.get('symbol')}: {a.get('message')}",
                      "href": href, "title": title})
    items += [_report_activity(r) for r in today]
    return sorted(items, key=lambda i: i["at"], reverse=True)[:_ACTIVITY_LIMIT]


def _board(acc: dict, tiles: list[dict], rows: dict[str, dict]) -> dict:
    """The price board: a row per listing held, with its price against the reference."""
    out = []
    for t in sorted((t for t in tiles if t["held"]), key=lambda t: t["symbol"]):
        row, price, ref = rows.get(t["symbol"]) or {}, t["price"], t["ref"]
        known = price is not None and bool(ref)
        out.append({"symbol": t["symbol"], "shares": row.get("shares"), "price": price, "ref": ref,
                    "change": price - ref if known else None, "change_pct": price / ref - 1 if known else None,
                    "cost": t["cost"], "unrealized_pct": row.get("unrealized_pct"), "alert": t["alert"]})
    return {"as_of": acc.get("as_of"), "kind": acc.get("source"), "rows": out}


def office(config: dict, basket: str, loop, now: datetime, runner=None) -> dict:
    """The office screen: the rooms (each with its detail rows), the agents, what needs attention, what
    has happened today and the price board of the holdings, from the overview, the latest ranking, the
    saved reports and the runner."""
    rows: dict[str, dict] = {}
    o = overview(config, basket, loop, now, account_rows=rows)
    docgraph = status(config, None, now)["docgraph"]     # no loop: its state is read once, by the overview
    today = [r for r in reports.list_reports(config) if r["date"] == o["day"]]
    run = runner.status() if runner is not None else None
    killed = guard.killed(config)
    agents = _agents(o["scan"], o["tcbs"], docgraph, run)
    attention = _attention(o, run, killed)
    tower = {"agents_running": sum(a["state"] == "running" for a in agents), "agents_total": len(agents),
             "attention": len(attention), "alerts": len(o["alerts"]), "reports_today": len(today),
             "run": dict(run) if run is not None else None}
    llm = {"provider": config.get("llm_provider"), "deep": config.get("deep_think_llm"),
           "quick": config.get("quick_think_llm")}
    rooms = _rooms(config, o, today, killed, rows, _ranking(config, basket))
    return {"now": o["now"], "day": o["day"], "tower": tower, "rooms": rooms,
            "agents": agents, "attention": attention, "activity": _activity(o, today, run), "llm": llm,
            "host": OFFICE_HOST, "board": _board(o["account"], o["tiles"], rows)}
