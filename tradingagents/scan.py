"""The scan: what has moved in the session, and what it means for the plan.

``tradingagents scan`` reads the live quotes (one TCBS request for the basket, one for each
listing outside it) and the index, sets them against the plan's levels and the holdings' levels
from the latest review, and raises alerts. It calls no model and never changes the plan:

- a holding at or under its stop, near it, at its take-profit, near its floor or ceiling, or
  moving sharply on the day;
- a pick due to be bought inside its entry zone, or under its stop;
- an index level of a tranche or of the cut being crossed: a plan's level counts at the close, so
  in the session it is only a warning;
- the market falling broadly, with the signals that a new ranking may be due.

``review=True`` adds the news and the holdings review (quick model calls) on what the scan found.
Alerts are kept in the day's journal under ``scans``, so a later scan marks only what is new,
each scan's prices of the listings held or planned are kept under ``scans.points`` for the UI's charts,
and each scan with a TCBS account also captures the day's executions.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from tradingagents import daily, rank, tracing

logger = logging.getLogger(__name__)

NEAR_STOP = 0.01             # within this of a stop or an index level is worth a look
NEAR_INDEX = 0.005
MOVE_WATCH, MOVE_ACT = 0.03, 0.05    # a day's move in a listing
NEAR_BAND = 0.01             # within this of the floor or the ceiling
INDEX_WATCH, INDEX_ACT = -0.015, -0.03
STOPS_FOR_REPLAN = 3
BROAD_UP_SHARE = 0.10        # at most this share of the basket up, on a falling index, is a broad fall
LATE = (14, 15)              # from here a stop is decided today: the closing auction is near

LEVEL_VI = {"action": "CẦN XỬ LÝ", "watch": "theo dõi", "info": "thông tin"}
_ORDER = {"action": 0, "watch": 1, "info": 2}


@dataclass
class Alert:
    level: str                   # "action", "watch" or "info"
    symbol: str                  # a listing, an index, or "THỊ TRƯỜNG"
    kind: str
    message: str
    new: bool = True

    @property
    def key(self) -> str:
        return f"{self.symbol}:{self.kind}:{self.level}"


@dataclass
class Scan:
    basket: str
    day: str
    at: str
    indices: dict[str, dict]
    width: dict
    rows: list[dict]
    alerts: list[Alert]
    replan: list[str]
    executions_added: int | None = None
    review: daily.HoldingsReview | None = None
    review_holdings: list[dict] = field(default_factory=list)
    news: list = field(default_factory=list)
    quotes: dict[str, dict] = field(default_factory=dict)   # the live quotes of the listings held or planned


# --- reading the market ---------------------------------------------------------------------------

def _quote(row: dict) -> dict:
    from tradingagents.dataflows.vendors import tcbs

    n = tcbs._number
    return {"price": n(row.get("matchPrice")) or n(row.get("refPrice")), "ref": n(row.get("refPrice")),
            "ceil": n(row.get("ceilPrice")), "floor": n(row.get("floorPrice")), "high": n(row.get("high")),
            "low": n(row.get("low")), "volume": n(row.get("totalVol")), "foreign_buy": n(row.get("buyForeignQtty")),
            "foreign_sell": n(row.get("sellForeignQtty"))}


@tracing.tool("quotes")
def quotes(basket: str, symbols: list[str]) -> dict[str, dict]:
    """Live quotes of the basket, in one request, and of the other ``symbols``; in VND."""
    from tradingagents.dataflows.vendors import tcbs

    body = tcbs._get(tcbs.QUOTES_PATH, {"index": tcbs.BASKETS[basket.upper()]})
    out = {str(r["symbol"]).upper(): {**_quote(r), "in_basket": True}
           for r in (body.get("data") or []) if isinstance(r, dict) and r.get("symbol")}
    for code in symbols:
        if code not in out:
            try:
                row, _date = tcbs.fetch_quote(code)
                if row:
                    out[code] = {**_quote(row), "in_basket": False}
            except Exception as exc:  # noqa: BLE001 — that listing is shown as unread
                logger.warning("No quote for %s: %s", code, exc)
    return out


def index_levels(day: str, bars: Callable | None = None) -> dict[str, dict]:
    """Each index's latest price and the close of the bar before it."""
    import pandas as pd

    bars = bars or rank._index_bars
    out = {}
    for code in rank.INDICES:
        try:
            b = bars(code, day)
        except Exception as exc:  # noqa: BLE001 — the scan goes on with the listings
            logger.warning("Index %s unavailable: %s", code, exc)
            continue
        if b is None or b.empty:
            continue
        # the bar before the last one: a last bar older than ``day`` (before the open, a holiday) still has a change
        last, prev = float(b["Close"].iloc[-1]), float(b["Close"].iloc[-2]) if len(b) > 1 else None
        out[code] = {"last": last, "prev": prev, "change": last / prev - 1 if prev else None,
                     "date": pd.Timestamp(b["Date"].iloc[-1]).date().isoformat()}
    return out


def basket_width(table: dict[str, dict]) -> dict:
    """How the basket trades now: the share up and down on the reference, and its foreign flow."""
    rows = [q for q in table.values() if q.get("in_basket", True) and q.get("price") and q.get("ref")]
    if not rows:
        return {}
    volume = sum(r["volume"] or 0 for r in rows)
    net = sum((r["foreign_buy"] or 0) - (r["foreign_sell"] or 0) for r in rows)
    return {"listings": len(rows), "up": sum(r["price"] > r["ref"] for r in rows) / len(rows),
            "down": sum(r["price"] < r["ref"] for r in rows) / len(rows),
            "foreign_net": net / volume if volume else None}


def latest_levels(config: dict, basket: str, day: str) -> dict[str, dict]:
    """Each holding's stop and take-profit from the latest review in the journal."""
    for d, body in reversed(daily.journal(config, basket)):
        if d > day:
            continue
        for part in ("morning", "evening"):
            positions = ((body.get(part) or {}).get("holdings_review") or {}).get("positions")
            if positions:
                return {p["symbol"].upper(): p for p in positions}
    return {}


# --- what it means --------------------------------------------------------------------------------

def _near(levels: list[float], price: float) -> list[float]:
    return [v for v in levels if price / 2 <= v <= price * 2]


def evaluate(w: rank.Watch | None, held: dict[str, dict], table: dict[str, dict], indices: dict[str, dict],
             width: dict, levels: dict[str, dict], now: datetime, capital: float | None = None) -> tuple[list[dict], list[Alert], list[str]]:
    """``(rows, alerts, replan)`` from the live numbers; no model, no request."""
    alerts: list[Alert] = []
    rows: list[dict] = []
    picks = {p["symbol"]: p for p in (w.picks if w else [])}
    late = (now.hour, now.minute) >= LATE
    met = {int(t.label) for t in w.triggers if t.hit and t.label != "cut"} if w else set()
    under = []

    for symbol in list(held) + [s for s in picks if s not in held]:
        q, pick, h = table.get(symbol), picks.get(symbol), held.get(symbol)
        if not q or not q.get("price"):
            rows.append({"symbol": symbol, "role": "giữ" if h else "kế hoạch", "price": None})
            alerts.append(Alert("watch", symbol, "no_quote", "không đọc được giá"))
            continue
        price, ref = q["price"], q.get("ref")
        change = price / ref - 1 if ref else None
        review = levels.get(symbol) or {}
        stops = _near(rank.vnd_levels(pick.get("stop")), price) if pick else []
        stop = review.get("stop") or (stops[0] if stops else None)
        target = review.get("take_profit")
        buying = bool(pick) and rank.action(pick) in ("buy", "add")
        zone = _near(rank.vnd_levels(pick.get("entry_zone")), price)[:2] if buying else []
        k = rank.buy_on(pick) if pick else None
        rows.append({"symbol": symbol, "role": "giữ" if h else (f"chờ đợt {k}" if k and k not in met else "mua"),
                     "price": price, "change": change, "low": q.get("low"), "high": q.get("high"), "stop": stop,
                     "take_profit": target, "zone": zone, "profit": (price / h["cost"] - 1) if h and h.get("cost") else None})
        if h:
            share = h["shares"] * price / capital * 100 if capital else None
            due = review.get("action") == "sell" or (
                w is not None and pick is None) or (
                bool(pick) and rank.action(pick) == "trim" and share is not None and share > w.holdings.get(symbol, 0) + 0.5)
            if due:
                alerts.append(Alert("watch", symbol, "to_sell", "theo kế hoạch cần bán"
                                    + (f" (đang {share:.1f}% vốn, mục tiêu {w.holdings.get(symbol, 0):.1f}%)." if share is not None and w else ".")))
            if stop and price <= stop:
                under.append(symbol)
                alerts.append(Alert("action" if late else "watch", symbol, "stop",
                                    f"giá {price:,.0f} đang dưới mức cắt lỗ {stop:,.0f}. Mức này tính theo giá đóng cửa"
                                    + (": quyết định trước phiên ATC." if late else ", chưa phải tín hiệu bán.")))
            elif stop and price <= stop * (1 + NEAR_STOP):
                alerts.append(Alert("watch", symbol, "near_stop", f"giá {price:,.0f} sát mức cắt lỗ {stop:,.0f}."))
            if target and price >= target:
                alerts.append(Alert("action", symbol, "take_profit", f"giá {price:,.0f} đã tới mức chốt lời {target:,.0f}."))
        if h or (k == 0 or k in met):
            if q.get("floor") and price <= q["floor"] * (1 + NEAR_BAND):
                alerts.append(Alert("action", symbol, "floor", f"giá {price:,.0f} sát giá sàn {q['floor']:,.0f}: có thể không bán được."))
            elif q.get("ceil") and price >= q["ceil"] * (1 - NEAR_BAND):
                alerts.append(Alert("action", symbol, "ceiling", f"giá {price:,.0f} sát giá trần {q['ceil']:,.0f}."))
            elif change is not None and abs(change) >= MOVE_ACT:
                alerts.append(Alert("action", symbol, "move", f"biến động mạnh {change:+.1%} trong ngày, cần tìm nguyên nhân."))
            elif change is not None and abs(change) >= MOVE_WATCH:
                alerts.append(Alert("watch", symbol, "move", f"biến động {change:+.1%} trong ngày."))
        if buying and (k == 0 or k in met):
            short = (h["shares"] * price / capital * 100 if h and capital else 0) < (w.holdings.get(symbol, 0) - 0.5)
            if short and stops and price <= stops[0]:
                alerts.append(Alert("watch", symbol, "buy_under_stop", f"giá {price:,.0f} dưới mức cắt lỗ {stops[0]:,.0f} của kế hoạch: đừng mua theo."))
            elif short and len(zone) == 2 and min(zone) <= price <= max(zone):
                alerts.append(Alert("info", symbol, "in_zone", f"giá {price:,.0f} trong vùng mua {min(zone):,.0f}-{max(zone):,.0f}."))

    replan = []
    for t in (w.triggers if w else []):
        q = indices.get(t.rule.index) if t.rule else None
        if t.hit or not q:
            continue
        name = "ngưỡng giảm tỷ trọng" if t.label == "cut" else f"điều kiện đợt {t.label}"
        crossed = q["last"] >= t.rule.level if t.rule.direction == "above" else q["last"] <= t.rule.level
        if crossed:
            alerts.append(Alert("action" if t.label == "cut" else "watch", t.rule.index, f"cross_{t.label}",
                                f"{q['last']:,.2f} đang vượt {name} ({t.rule.describe()}). Chỉ tính khi đóng cửa."))
            if t.label == "cut":
                replan.append(f"{t.rule.index} đang vượt ngưỡng giảm tỷ trọng")
        elif abs(q["last"] / t.rule.level - 1) <= NEAR_INDEX:
            alerts.append(Alert("info", t.rule.index, f"near_{t.label}", f"{q['last']:,.2f} sát {name} ({t.rule.describe()})."))

    change = (indices.get("VNINDEX") or {}).get("change")
    if change is not None and change <= INDEX_ACT:
        alerts.append(Alert("action", "VNINDEX", "fall", f"giảm {change:+.1%} trong ngày."))
        replan.append(f"VN-Index giảm {change:+.1%} trong ngày")
    elif change is not None and change <= INDEX_WATCH:
        alerts.append(Alert("watch", "VNINDEX", "fall", f"giảm {change:+.1%} trong ngày."))
    if len(under) >= STOPS_FOR_REPLAN:
        replan.append(f"{len(under)} mã đang giữ dưới mức cắt lỗ ({', '.join(under)})")
    if width.get("up") is not None and width["up"] <= BROAD_UP_SHARE and change is not None and change <= INDEX_WATCH:
        replan.append(f"Giảm trên diện rộng: chỉ {width['up']:.0%} số mã trong rổ tăng")
    alerts.sort(key=lambda a: _ORDER[a.level])
    return rows, alerts, replan


# --- a scan ----------------------------------------------------------------------------------------

def run(*args, review: bool = False, **kwargs) -> Scan:
    """One scan (see ``_scan``); a Lookout run only with ``review``, the one scan that calls a model."""
    with tracing.run("scan") if review else contextlib.nullcontext():
        return _scan(*args, review=review, **kwargs)


def _scan(config: dict, basket: str = "VN30", book=None, day: str | None = None, review: bool = False, llm=None,
        table: Callable | None = None, index_bars: Callable | None = None, capture: Callable | None = None,
        metrics: Callable | None = None, fetch_news: Callable | None = None) -> Scan:
    """One scan: read, evaluate, mark what is new since the day's earlier scans, record."""
    from tradingagents import executions, screen

    now = rank.hanoi_now()
    day = day or now.date().isoformat()
    w = rank.watch(config, basket, day, index_bars=index_bars)
    positions = {p.ticker.upper().removesuffix(".VN"): p for p in (book.positions if book else [])}
    codes = rank.held_codes(book)
    held = {c: {"shares": positions[c].quantity, "cost": positions[c].average_price} for c in codes}
    symbols = list(dict.fromkeys(codes + [p["symbol"] for p in (w.picks if w else [])]))
    live = (table or (lambda: quotes(basket, symbols)))()
    indices = index_levels(day, index_bars)
    width = basket_width(live)
    capital = None
    if book is not None:
        capital = (book.cash or 0) + sum(h["shares"] * (live.get(c, {}).get("price") or 0) for c, h in held.items())
    rows, alerts, replan = evaluate(w, held, live, indices, width, latest_levels(config, basket, day), now, capital)
    result = Scan(basket.upper(), day, now.strftime("%H:%M"), indices, width, rows, alerts, replan)
    result.quotes = {s: live[s] for s in symbols if s in live}

    if capture is not None:
        try:
            _kept, result.executions_added = executions.capture(config, basket, day, capture)
        except Exception as exc:  # noqa: BLE001 — the scan stands without them
            logger.warning("The day's executions could not be read: %s", exc)

    if review and codes:
        if llm is None:
            from tradingagents.llm_clients import create_tier_client

            llm = create_tier_client(config, "quick").get_llm()
        news = daily.overnight_news(symbols, day, fetch_news)
        result.news = daily.news_alerts(llm, news, daily._plan_context(w, codes) if w else {}, day)
        plan = rank.rebalance(w, book, lambda s: (live.get(s) or {}).get("price")) if w else None
        result.review_holdings = daily.holding_inputs(config, book, plan, w, day, news,
                                                      metrics or (lambda c: screen.listing_metrics(c, as_of=day)))
        found = "\n".join(f"- {a.symbol}: {a.message}" for a in alerts)
        context = (f"The plan's stance: {w.stance.stance}, {w.exposure_pct:g}% of the capital in stocks today.\n" if w else "") + (
            f"What the scan found at {result.at}:\n{found}\n" if found else "")
        result.review = daily.review_holdings(llm, result.review_holdings, day, book.cash, capital, context,
                                              session=f"at {result.at}, during the session of")

    def merge(kept):
        kept = kept or {"runs": 0, "alerts": []}
        seen = {f"{a['symbol']}:{a['kind']}:{a['level']}" for a in kept["alerts"]}
        for a in alerts:
            a.new = a.key not in seen
        kept["alerts"] += [{"at": result.at, "level": a.level, "symbol": a.symbol, "kind": a.kind, "message": a.message}
                           for a in alerts if a.new]
        # A scan that read no price still adds its point, with empty prices: the chart shows the gap.
        # Two scans in the same minute leave one point, and a slow
        # scan merging late still leaves the points sorted by time.
        point = {"at": result.at, "prices": {s: q["price"] for s, q in result.quotes.items() if q.get("price")}}
        points = kept.get("points") or []
        earlier = next((p for p in points if p["at"] == result.at), None)
        if earlier and earlier["prices"] and not point["prices"]:
            point = earlier                 # the same minute already has prices: an empty point adds nothing
        points = sorted([p for p in points if p["at"] != result.at] + [point], key=lambda p: p["at"])
        kept["runs"] = kept["runs"] + 1
        kept["points"] = points
        kept["alerts"].sort(key=lambda a: a["at"])
        if result.at >= (kept.get("last_at") or ""):      # a slow scan merging late keeps the newer snapshot
            kept.update(last_at=result.at, replan=replan, width=width, indices=indices)
            if result.review is not None:
                kept["review"] = {"at": result.at, **result.review.model_dump()}
        return kept

    daily.update_top(config, basket, day, "scans", merge)
    daily._sync_warehouse(config, basket, day)
    return result
