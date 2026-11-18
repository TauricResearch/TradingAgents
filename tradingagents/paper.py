"""Paper trading: the plan carried out on a pretend account, at real prices, to measure it.

``tradingagents paper start`` opens an account with a starting capital. Then each
day, with no money at risk:

- **morning**: the plan's orders for the paper account (``rank.rebalance`` on the paper
  book), each passed through the risk guard; the ones it accepts wait for the session.
- **evening**: each waiting order is filled on the day's one-minute bars, in time order
  from the opening auction (09:15): a buy in the first minutes that trade at or under its
  limit, at the minute's open or the limit, whichever is lower; a sale from the open. No
  minute fills more than a tenth of its volume, so a large order fills over several minutes
  at their average, or only in part. The odd lot (the shares past the last 100) trades on
  the odd-lot board, which has no opening or closing auction and fills behind the main
  board: a buy only in a continuous-session minute whose low is a tick or more under its
  limit, a sale only when the high is a tick or more over it, and always at the limit.
  Without minute bars, the day's bar stands in the same way. Fees (0.15% a side by default) and the 0.1% sales tax
  are paid, shares bought cannot be sold for two sessions (T+2), an order not filled
  expires with the day. The account is then marked to the close and set against the VN30.
- **stops**: a listing held that closed under its pick's stop is sold whole the next
  morning: the plan's stop is the close that ends the thesis.

The account lives in ``results_dir/paper/<BASKET>.json``: its cash, each lot bought (for
its cost and when it settles), the waiting orders, every fill and the equity each evening.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from tradingagents import guard

logger = logging.getLogger(__name__)

TAX_PCT = 0.1                 # Vietnam's tax on the value sold
SETTLE_SESSIONS = 2           # T+2: shares bought are sellable from the second session after
PARTICIPATION = 0.10          # the most of a minute's volume an order takes
LOT = 100
OPEN_AUCTION, CLOSE_AUCTION = "09:15", "14:45"   # the odd-lot board trades in neither


def tick(price: float) -> float:
    """HOSE's price step at ``price``: 10 VND under 10,000, 50 under 50,000, 100 above."""
    return 10.0 if price < 10_000 else 50.0 if price < 50_000 else 100.0


def _path(config: dict, basket: str) -> Path:
    return Path(config["results_dir"]).expanduser() / "paper" / f"{basket.upper()}.json"


def load(config: dict, basket: str) -> dict | None:
    path = _path(config, basket)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


SCHEMA_VERSION = 1


def save(config: dict, basket: str, state: dict) -> None:
    """Write the account whole (a crash leaves the old file or the new one, never half of one)."""
    from tradingagents.dataflows.files import write_json

    write_json(_path(config, basket), {**state, "schema_version": SCHEMA_VERSION})


def active(config: dict, basket: str) -> bool:
    return _path(config, basket).is_file()


def start(config: dict, basket: str, capital: float, day: str | None = None, replace: bool = False) -> dict:
    """Open the paper account with ``capital`` VND in cash; an existing one is kept unless ``replace``."""
    if active(config, basket) and not replace:
        raise FileExistsError(f"a paper account for {basket.upper()} exists; pass replace to start again")
    day = day or date.today().isoformat()
    state = {"basket": basket.upper(), "started": day, "initial": float(capital), "cash": float(capital),
             "lots": [], "pending": [], "trades": [], "equity": [], "decisions": {}}
    save(config, basket, state)
    return state


# --- the paper book ------------------------------------------------------------------------------

def _shares(state: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for lot in state["lots"]:
        out[lot["symbol"]] = out.get(lot["symbol"], 0) + lot["shares"]
    return {s: q for s, q in out.items() if q > 0}


def _cost(state: dict, symbol: str) -> float | None:
    lots = [lot for lot in state["lots"] if lot["symbol"] == symbol and lot["shares"] > 0]
    total = sum(lot["shares"] for lot in lots)
    return sum(lot["shares"] * lot["price"] for lot in lots) / total if total else None


def sessions_between(start: str, end: str) -> int:
    """Weekday sessions after ``start`` up to and including ``end`` (holidays not known)."""
    return max(0, len(pd.bdate_range(start, end)) - 1)


def sellable(state: dict, symbol: str, day: str) -> float:
    """The shares of the listing settled by ``day`` (T+2)."""
    return sum(lot["shares"] for lot in state["lots"]
               if lot["symbol"] == symbol and lot["shares"] > 0 and sessions_between(lot["day"], day) >= SETTLE_SESSIONS)


def book(state: dict):
    """The paper account as the book a rebalance reads."""
    from tradingagents.portfolio import PortfolioContext, Position as BookPosition

    return PortfolioContext(cash=state["cash"], currency="VND", positions=[
        BookPosition(ticker=s, quantity=q, average_price=_cost(state, s)) for s, q in sorted(_shares(state).items())])


def _equity_marks(state: dict) -> tuple[float | None, float | None]:
    marks = [e["value"] for e in state["equity"]]
    return (marks[-1] if marks else None), (marks[-5] if len(marks) >= 5 else None)


# --- morning: orders through the guard -----------------------------------------------------------

def place(config: dict, basket: str, w, day: str, price: Callable | None = None,
          limits: guard.Limits | None = None) -> list[guard.Decision]:
    """The plan's orders for the paper account today, through the risk guard; the accepted ones
    wait for the session (an earlier list of the same day is replaced)."""
    from tradingagents import rank

    state = load(config, basket)
    if state is None or w is None:
        return []
    now = rank.hanoi_now()
    in_session = rank.session_open(day, now)
    # The day's orders are placed once: a run in the session keeps those placed before it, and an
    # order first placed in the session fills only from that minute. After the close it is too late.
    if (in_session and any(p["day"] == day for p in state["pending"])) or (
            day == now.date().isoformat() and rank.session_closed(day, now)):
        return []
    limits = limits or guard.Limits.from_config(config)
    plan = rank.rebalance(w, book(state), price)
    for o in plan.orders:
        # The pick's stop is a close: one held that closed under it is sold whole. In the session
        # the price is not a close.
        if not in_session and o.held and any(n.startswith("under its stop") for n in o.notes):
            whole = int(o.held)
            o.side, o.shares, o.odd, o.target_pct = "sell", whole // LOT * LOT, whole % LOT, 0.0
            o.notes.append("stop: sell all")
    prices = {o.symbol: o.price for o in plan.orders}
    last, week = _equity_marks(state)
    account = guard.Account(
        cash=state["cash"],
        positions={s: guard.Position(q, prices.get(s), sellable(state, s, day)) for s, q in _shares(state).items()},
        equity_last_evening=last, equity_week_ago=week)
    decisions = guard.check(guard.proposals_from(plan), account, limits, config)
    state["pending"] = [p for p in state["pending"] if p["day"] != day] + [
        {"day": day, "symbol": d.proposal.symbol, "side": d.proposal.side, "shares": d.shares, "limit": d.proposal.price,
         **({"after": now.strftime("%H:%M")} if in_session else {})}
        for d in decisions if d.ok]
    state["decisions"][day] = [{"symbol": d.proposal.symbol, "side": d.proposal.side, "asked": d.proposal.shares,
                                "shares": d.shares, "status": d.status, "reasons": d.reasons} for d in decisions]
    save(config, basket, state)
    return decisions


# --- evening: fills and the mark -----------------------------------------------------------------

def day_bar(code: str, day: str) -> dict | None:
    """The listing's bar of ``day`` in VND (VCI's bars are in thousands)."""
    from tradingagents.dataflows.vendors import vnstock_source as vs

    bars = vs.fetch_bars(code, day, day)
    bars = bars[bars["Date"] == pd.Timestamp(day)]
    if bars.empty:
        return None
    row = bars.iloc[-1]
    return {k: float(row[k]) * 1000 for k in ("Open", "High", "Low", "Close")}


def fill_price(order: dict, bar: dict) -> float | None:
    """Where the order fills on the day's bar, or None: a buy at the open when it is at or under
    the limit, at the limit when the day traded down to it; a sale at the open."""
    if order["side"] == "sell":
        return bar["Open"]
    if bar["Open"] <= order["limit"]:
        return bar["Open"]
    return order["limit"] if bar["Low"] <= order["limit"] else None


def minute_bars(code: str, day: str) -> list[dict] | None:
    """The listing's one-minute bars of ``day`` in VND, oldest first (the first is the opening
    auction, the last the closing one); None when there are none."""
    from tradingagents.dataflows.vendors import vnstock_source as vs

    vn = vs._vnstock()
    df = vs._call(f"{code} minutes", lambda: vn.Market(source="tcbs").equity(code).ohlcv(start=day, end=day, interval="1m"))
    if df is None or len(df) == 0:
        return None
    times = pd.to_datetime(df["time"])
    if getattr(times.dt, "tz", None) is not None:
        times = times.dt.tz_convert("Asia/Ho_Chi_Minh")
    out = [{"time": t.strftime("%H:%M"), "open": float(o) * 1000, "high": float(h) * 1000, "low": float(lo) * 1000,
            "close": float(c) * 1000, "volume": float(v)}
           for t, o, h, lo, c, v in zip(times, df["open"], df["high"], df["low"], df["close"], df["volume"], strict=True)
           if t.strftime("%Y-%m-%d") == day]
    return out or None


def fill_minutes(order: dict, minutes: list[dict], participation: float = PARTICIPATION,
                 odd: bool = False, odd_ticks: int = 1) -> tuple[int, float | None, str | None]:
    """``(shares, average price, first fill's time)`` of the order walked through the day's
    minutes, never more than ``participation`` of a minute's volume. A round lot: a buy in the
    minutes whose low reaches its limit, at the minute's open or the limit, whichever is lower;
    a sale at each minute's open from the auction. An odd lot (``odd``): only in the continuous
    session, a buy when the low is ``odd_ticks`` price steps or more under the limit, a sale when
    the high is as far over it, at the limit."""
    left, filled, paid, first = int(order["shares"]), 0, 0.0, None
    step = tick(order["limit"])
    for m in minutes:
        if left <= 0:
            break
        if m["time"] < order.get("after", ""):      # placed in the session: the minutes before it are gone
            continue
        if odd:
            if m["time"] <= OPEN_AUCTION or m["time"] >= CLOSE_AUCTION:
                continue
            beyond = (m["low"] <= order["limit"] - step * odd_ticks if order["side"] == "buy"
                      else m["high"] >= order["limit"] + step * odd_ticks)
            if not beyond:
                continue
            px = order["limit"]
        elif order["side"] == "buy":
            if m["low"] > order["limit"]:
                continue
            px = min(m["open"], order["limit"])
        else:
            px = m["open"]
        take = min(left, int(m["volume"] * participation))
        if take <= 0:
            continue
        filled, paid, left = filled + take, paid + take * px, left - take
        first = first or m["time"]
    return filled, (paid / filled if filled else None), first


def fill_bar(order: dict, bar: dict, odd: bool = False, odd_ticks: int = 1) -> float | None:
    """Where the order fills on the day's bar alone, or None (see ``fill_price``); an odd lot only
    when the day traded a tick or more beyond its limit, at the limit."""
    if not odd:
        return fill_price(order, bar)
    step = tick(order["limit"])
    beyond = (bar["Low"] <= order["limit"] - step * odd_ticks if order["side"] == "buy"
              else bar["High"] >= order["limit"] + step * odd_ticks)
    return order["limit"] if beyond else None


def fill_order(order: dict, minutes: list[dict] | None, bar: dict | None,
               participation: float = PARTICIPATION, odd_ticks: int = 1) -> tuple[int, float | None, dict]:
    """``(shares, average price, legs)`` of the order: its round lots and its odd lot filled
    apart, on the minutes when there are any, else on the day's bar; ``legs`` tells each one."""
    round_part, odd_part = int(order["shares"]) // LOT * LOT, int(order["shares"]) % LOT
    legs, filled, paid = {}, 0, 0.0
    for name, size, odd in (("round", round_part, False), ("odd", odd_part, True)):
        if not size:
            continue
        leg = {**order, "shares": size}
        if minutes:
            got, px, when = fill_minutes(leg, minutes, participation, odd, odd_ticks)
        else:
            px = fill_bar(leg, bar, odd, odd_ticks) if bar else None
            got, when = (size if px is not None else 0), None
        legs[name] = {"asked": size, "shares": got, "price": px, "time": when}
        if got:
            filled, paid = filled + got, paid + got * px
    return filled, (paid / filled if filled else None), legs


@dataclass
class Evening:
    trades: list[dict]
    expired: list[dict]
    equity: float
    cash: float
    initial: float
    started: str
    vn30_return: float | None
    max_drawdown: float

    @property
    def account_return(self) -> float:
        return self.equity / self.initial - 1


def fill(config: dict, basket: str, day: str, bar: Callable | None = None, vn30_close: float | None = None,
         limits: guard.Limits | None = None, minutes: Callable | None = None) -> Evening | None:
    """Fill the orders waiting for ``day`` on its minute bars (``minutes``; the day's bar, ``bar``,
    when a listing has none), sales first, mark the account to the close and record the evening;
    None when there is no paper account."""
    state = load(config, basket)
    if state is None:
        return None
    limits = limits or guard.Limits.from_config(config)
    bar = bar or day_bar
    minutes = minute_bars if minutes is None else minutes
    participation = float(config.get("paper_participation") or PARTICIPATION)
    # How far past its limit the main board must trade before an odd lot fills; set it from the
    # real odd-lot fills (`tradingagents executions`).
    odd_ticks = int(config.get("paper_odd_ticks") or 1)
    bars: dict[str, dict | None] = {}
    minute_cache: dict[str, list[dict] | None] = {}

    def minutes_of(code):
        if code not in minute_cache:
            try:
                minute_cache[code] = minutes(code, day)
            except Exception as exc:  # noqa: BLE001 — the day's bar stands in
                logger.warning("No minute bars for %s on %s: %s", code, day, exc)
                minute_cache[code] = None
        return minute_cache[code]

    def bar_of(code):
        if code not in bars:
            try:
                bars[code] = bar(code, day)
            except Exception as exc:  # noqa: BLE001 — an order without a bar expires
                logger.warning("No bar for %s on %s: %s", code, day, exc)
                bars[code] = None
        return bars[code]

    trades, expired = [], []
    waiting = [p for p in state["pending"] if p["day"] == day]
    for order in sorted(waiting, key=lambda o: o["side"] != "sell"):
        asked = order["shares"]
        if order["side"] == "sell":
            order = {**order, "shares": min(order["shares"], int(sellable(state, order["symbol"], day)))}
            if order["shares"] <= 0:
                expired.append({**order, "why": "no settled shares"})
                continue
        elif not limits.allow_margin:
            # Cash first: an order no larger than what the cash pays at its limit.
            order = {**order, "shares": min(order["shares"],
                                            int(state["cash"] // (order["limit"] * (1 + limits.fee_pct / 100))))}
            if order["shares"] <= 0:
                expired.append({**order, "why": "no cash"})
                continue
        mins = minutes_of(order["symbol"])
        b = None if mins else bar_of(order["symbol"])
        source = "minutes" if mins else "day bar"
        if not mins and b is None:
            expired.append({**order, "why": "no bar"})
            continue
        shares, px, legs = fill_order(order, mins, b, participation, odd_ticks)
        for name, leg in legs.items():
            if leg["shares"] < leg["asked"]:
                why = ("odd lot: the board never traded a tick beyond the limit" if name == "odd"
                       else "the day did not reach the limit" if order["side"] == "buy" else "no volume")
                expired.append({**order, "shares": leg["asked"] - leg["shares"], "why": why})
        if not shares:
            continue
        when = min((leg["time"] for leg in legs.values() if leg["time"]), default=None)
        if order["side"] == "sell":
            value = shares * px
            fees = value * (limits.fee_pct + TAX_PCT) / 100
            left = shares
            for lot in state["lots"]:                     # first in, first out
                if lot["symbol"] == order["symbol"] and lot["shares"] > 0 and left > 0 \
                        and sessions_between(lot["day"], day) >= SETTLE_SESSIONS:
                    take = min(lot["shares"], left)
                    lot["shares"] -= take
                    left -= take
            state["cash"] += value - fees
        else:
            value = shares * px
            fees = value * limits.fee_pct / 100
            state["cash"] -= value + fees
            state["lots"].append({"symbol": order["symbol"], "shares": shares, "price": px, "day": day})
        trades.append({"day": day, "symbol": order["symbol"], "side": order["side"], "shares": shares,
                       "price": round(px, 2), "fees": round(fees), "limit": order["limit"], "time": when,
                       "asked": asked, "source": source, "legs": legs})
    state["lots"] = [lot for lot in state["lots"] if lot["shares"] > 0]
    state["pending"] = [p for p in state["pending"] if p["day"] > day]
    state["trades"] += trades

    marks = {}
    for code in _shares(state):
        mins = minutes_of(code)
        b = None if mins else bar_of(code)
        marks[code] = (mins[-1]["close"] if mins else b["Close"] if b
                       else next((lot["price"] for lot in reversed(state["lots"]) if lot["symbol"] == code), 0))
    equity = state["cash"] + sum(q * marks[s] for s, q in _shares(state).items())
    state["equity"] = [e for e in state["equity"] if e["day"] != day] + [
        {"day": day, "value": round(equity), "cash": round(state["cash"]), "vn30": vn30_close,
         "written_at": datetime.now().isoformat(timespec="seconds")}]
    save(config, basket, state)
    return summary(state, trades, expired)


def summary(state: dict, trades: list[dict] | None = None, expired: list[dict] | None = None) -> Evening:
    """The account's equity, its return and the VN30's since it started, and its worst fall."""
    curve = [e["value"] for e in state["equity"]] or [state["initial"]]
    peak, worst = state["initial"], 0.0
    for v in curve:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    closes = [e["vn30"] for e in state["equity"] if e.get("vn30")]
    vn30 = closes[-1] / closes[0] - 1 if len(closes) >= 2 else None
    return Evening(trades or [], expired or [], curve[-1], state["cash"], state["initial"], state["started"], vn30, worst)
