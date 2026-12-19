"""The day around a ranking's plan: a morning check before the session and an evening
record after the close.

A ranking (``rank``) decides the plan for weeks; the days only carry it out and
measure it, so neither routine changes the plan, and only the morning's news check
calls a model.

- **Evening** (after the close, before TCBS's overnight processing): the basket's
  screen refreshed on the day's closes, its breadth recorded (the plan's breadth
  triggers are checked on it), the plan checked on the closes, the real account set
  against it, the morning's orders checked for whether they were carried out, the
  account's return since the plan began against the VN30's, and the signals that
  call for a new ranking.
- **Morning** (before the session): the world's markets at their last close, the
  analysts' views on the market since the last session, the plan's orders for the day on the real account, and the overnight news of every listing held or planned, read by a quick
  model for what would break a thesis.

Each day's records are kept as ``results_dir/journal/<BASKET>/<date>.json`` with a
``morning`` and an ``evening`` part, so the weeks can be reviewed later.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from tradingagents import global_markets, guard, paper, rank, research, screen, tracing
from tradingagents.agents.context import get_language_instruction
from tradingagents.agents.structured import NO_EXTERNAL_TOOLS, ask_model

logger = logging.getLogger(__name__)

STALE_SESSIONS = 15          # a plan older than this many sessions calls for a new ranking
STOPS_FOR_RERANK = 3         # this many picks under their stops calls for one too
BREADTH_TURN = 0.5           # the share above MA50 crossing this, either way, since the plan began
_HEADLINES = 8
_HEADLINE = re.compile(r"^### (.+?) \(source: ([^,]+), [^,]+, ([^)]+)\)$", re.M)


# --- the journal --------------------------------------------------------------------------------

def _path(config: dict, basket: str, day: str):
    return rank.journal_dir(config, basket) / f"{day}.json"


def read_day(config: dict, basket: str, day: str) -> dict:
    path = _path(config, basket, day)
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError) as exc:
        logger.warning("Journal %s unreadable: %s", path.name, exc)
        return {}


SCHEMA_VERSION = 1
KEEP_RUNS = 5                # earlier runs of a part kept beside the latest


def _update_day(config: dict, basket: str, day: str, change) -> None:
    """Read the day's journal, ``change`` it, write it back whole, one writer at a time."""
    from tradingagents.dataflows.files import locked, write_json

    path = _path(config, basket, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    with locked(path):
        body = read_day(config, basket, day)
        change(body)
        body["schema_version"] = SCHEMA_VERSION
        write_json(path, body)


def write_day(config: dict, basket: str, day: str, part: str, record: dict) -> None:
    """Keep ``record`` as the day's ``part`` (morning or evening), the other part untouched. A part
    run again that day keeps its earlier runs (the last few) under ``<part>_runs``."""
    def change(body):
        if body.get(part):
            body[f"{part}_runs"] = (body.get(f"{part}_runs") or [])[-(KEEP_RUNS - 1):] + [
                {k: v for k, v in body[part].items() if k != "opening"}]
        body[part] = {**record, "written_at": datetime.now().isoformat(timespec="seconds")}

    _update_day(config, basket, day, change)


def write_top(config: dict, basket: str, day: str, key: str, value) -> None:
    """Keep ``value`` under ``key`` in the day's journal, beside its morning and evening."""
    _update_day(config, basket, day, lambda body: body.__setitem__(key, value))


def update_top(config: dict, basket: str, day: str, key: str, change) -> None:
    """Replace the day's ``key`` with ``change(its current value or None)``, read and written under
    the lock, so that writers which add to it (scans from the CLI, the bot and the UI) never drop
    each other's additions."""
    _update_day(config, basket, day, lambda body: body.__setitem__(key, change(body.get(key))))


def journal(config: dict, basket: str) -> list[tuple[str, dict]]:
    """Every recorded day of the basket, oldest first."""
    return [(p.stem, read_day(config, basket, p.stem)) for p in sorted(rank.journal_dir(config, basket).glob("*.json"))]


# --- the account against the plan ---------------------------------------------------------------

def account(plan: rank.Rebalance, book=None) -> dict:
    """The account as the rebalance priced it: capital, cash, each position (with its average cost
    when ``book`` has it), the stocks' share."""
    costs = {p.ticker.upper().removesuffix(".VN"): p.average_price for p in (book.positions if book else [])}
    positions = {o.symbol: {"shares": o.held, "price": o.price, "pct": round(o.held_pct, 2), "cost": costs.get(o.symbol)}
                 for o in plan.orders if o.held}
    return {"capital": plan.capital, "cash": plan.cash, "positions": positions,
            "stocks_pct": round(sum(p["pct"] for p in positions.values()), 2), "unpriced": plan.unpriced}


def drift(plan: rank.Rebalance) -> float:
    """How far the account is from the plan: half the summed gaps, in percentage points of capital
    (0 when it matches, 100 when nothing overlaps)."""
    return round(sum(abs(o.target_pct - o.held_pct) for o in plan.orders) / 2, 2)


def orders(plan: rank.Rebalance) -> list[dict]:
    return [{"symbol": o.symbol, "side": o.side, "shares": o.shares + o.odd, "price": o.price, "notes": o.notes}
            for o in plan.orders if o.side]


def carried_out(morning: dict, positions: dict) -> list[dict]:
    """The morning's orders against the evening's positions: each one done, partly done or not
    done, from the change in its listing's shares since the morning. The day's first morning
    (``opening``) counts when the morning was run again later."""
    morning = morning.get("opening") or morning
    before = (morning.get("account") or {}).get("positions") or {}
    out = []
    for o in morning.get("orders") or []:
        had = (before.get(o["symbol"]) or {}).get("shares", 0)
        has = (positions.get(o["symbol"]) or {}).get("shares", 0)
        moved = (has - had) if o["side"] == "buy" else (had - has)
        done = min(1.0, max(0.0, moved / o["shares"])) if o["shares"] else 0.0
        out.append({**o, "done": round(done, 2)})
    return out


# --- what calls for a new ranking ---------------------------------------------------------------

def guard_real(config: dict, basket: str, plan: rank.Rebalance, day: str) -> list[guard.Decision]:
    """The risk guard's decisions on the real account's orders: what the limits would let through."""
    marks = [r["evening"]["account"]["capital"] for d, r in journal(config, basket)
             if d < day and ((r.get("evening") or {}).get("account") or {}).get("capital")]
    account_ = guard.Account(cash=plan.cash,
                             positions={o.symbol: guard.Position(o.held, o.price) for o in plan.orders if o.held},
                             equity_last_evening=marks[-1] if marks else None,
                             equity_week_ago=marks[-5] if len(marks) >= 5 else None)
    return guard.check(guard.proposals_from(plan), account_, guard.Limits.from_config(config), config)


def decisions_record(decisions: list[guard.Decision]) -> list[dict]:
    return [{"symbol": d.proposal.symbol, "side": d.proposal.side, "asked": d.proposal.shares, "shares": d.shares,
             "status": d.status, "reasons": d.reasons} for d in decisions]


def rerank_signals(w: rank.Watch, plan: rank.Rebalance | None, history: list[tuple[str, dict]],
                   sessions: int | None) -> list[str]:
    """Why the plan should be ranked again, if it should: its cut has triggered, several picks
    sit under their stops, the basket's breadth has turned since the plan began, or the plan is
    old. Empty while the plan stands."""
    out = []
    cut = next((t for t in w.triggers if t.label == "cut"), None)
    if cut is not None and cut.hit:
        out.append(f"the cut triggered on {cut.hit}")
    if plan is not None:
        under = [o.symbol for o in plan.orders if any(n.startswith("under its stop") for n in o.notes)]
        if len(under) >= STOPS_FOR_RERANK:
            out.append(f"{len(under)} picks under their stops ({', '.join(under)})")
    since = [b for d, b in history if d > w.ranked_on and b.get("above_ma50") is not None]
    if len(since) >= 2:
        first, last = since[0]["above_ma50"], since[-1]["above_ma50"]
        if (first < BREADTH_TURN) != (last < BREADTH_TURN):
            out.append(f"breadth turned: listings above MA50 from {first:.0%} to {last:.0%}")
    if sessions is not None and sessions > STALE_SESSIONS:
        out.append(f"the plan is {sessions} sessions old")
    return out


def sessions_since(bars, day: str) -> int | None:
    """Trading sessions after ``day`` in an index's bars."""
    import pandas as pd

    if bars is None or bars.empty:
        return None
    return int((bars["Date"] > pd.Timestamp(day)).sum())


# --- each position over time ------------------------------------------------------------------

def position_history(config: dict, basket: str, day: str, held: list[str]) -> dict[str, dict]:
    """For each listing held, what the journal's evenings before ``day`` recorded of it: the first
    evening of the current holding, how many evenings since, its price then, and its low and high."""
    out: dict[str, dict] = {}
    for d, r in journal(config, basket):
        if d >= day:
            continue
        positions = ((r.get("evening") or {}).get("account") or {}).get("positions") or {}
        for code in held:
            p = positions.get(code)
            if not p or not p.get("price"):
                if code in out and not p:
                    del out[code]            # sold since: a later holding starts afresh
                continue
            h = out.setdefault(code, {"since": d, "evenings": 0, "price_then": p["price"], "low": p["price"],
                                      "high": p["price"]})
            h["evenings"] += 1
            h["low"], h["high"] = min(h["low"], p["price"]), max(h["high"], p["price"])
    return out


def history_line(h: dict | None, price: float | None) -> str:
    if not h:
        return ""
    change = f", price {price / h['price_then'] - 1:+.1%} since" if price and h["price_then"] else ""
    return (f"Held since {h['since']} ({h['evenings']} evenings recorded){change}; range {h['low']:,.0f}-"
            f"{h['high']:,.0f}")


# --- deep analysis of a holding ------------------------------------------------------------------

DEEP_WEIGHT = 30.0           # a listing above this share of the capital carries the account: analyse it in full


def deep_candidates(holdings: list[dict], review=None, alerts: list | None = None) -> list[dict]:
    """The listings held that deserve a full analysis, each with why: most of the capital in one
    name, high-severity news about it, or a price at or under its stop."""
    stops = {p.symbol.upper(): p.stop for p in (review.positions if review else []) if p.stop}
    urgent = {a.symbol.upper() for a in alerts or [] if a.severity == "high"}
    out = []
    for h in holdings:
        why = []
        if h.get("weight") is not None and h["weight"] >= DEEP_WEIGHT:
            why.append(f"{h['weight']:.0f}% of capital")
        if h["symbol"] in urgent:
            why.append("high-severity news")
        stop = stops.get(h["symbol"])
        if stop and h.get("price") and h["price"] <= stop:
            why.append(f"price {h['price']:,.0f} at or under its stop {stop:,.0f}")
        if why:
            out.append({"symbol": h["symbol"], "why": why})
    return out


def analysed_on(config: dict, code: str, day: str) -> dict | None:
    """The latest full analysis of the listing dated ``day`` in ``final_reports_dir`` (its rating, its
    decision's summary, when it was made), or None when there is none."""
    from pathlib import Path

    from tradingagents.memory.docgraph import _summary, saved_reports

    folder = config.get("final_reports_dir")
    if not folder or not Path(folder).expanduser().is_dir():
        return None
    after = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    today = [r for r in saved_reports(folder, f"{code}.VN", after) if r["date"] == day]
    if not today:
        return None
    r = today[-1]
    return {"symbol": code, "rating": r["rating"], "decision": _summary(r["decision"]),
            "source": f"analysed earlier today ({r['generated'] or r['filename']})"}


def deep_analysis(config: dict, code: str, day: str, book=None, graph: Callable | None = None) -> dict:
    """A full run of the analysis (analysts, debate, trader, risk, portfolio manager) on the listing
    against the real book; it is logged, kept in the memory log and written to ``final_reports_dir``
    like any run. Returns its rating and decision."""
    if graph is None:
        from tradingagents.graph.trading_graph import TradingAgentsGraph

        graph = lambda: TradingAgentsGraph(config=config)  # noqa: E731
    final_state, rating = graph().propagate(f"{code}.VN", day, portfolio=book)
    return {"symbol": code, "rating": rating, "decision": (final_state.get("final_trade_decision") or "")[:2000]}


def _deep(config: dict, holdings: list[dict], review, alerts, day: str, book, deep: int, graph) -> tuple[list, list]:
    """The suggestions (listings not yet analysed today) and the analyses: today's earlier ones for the
    listings that have one, then the runs made for the first ``deep`` of the rest."""
    suggested, runs = [], []
    for c in deep_candidates(holdings, review, alerts):
        earlier = analysed_on(config, c["symbol"], day)
        if earlier:
            runs.append({**earlier, "why": c["why"]})
        else:
            suggested.append(c)
    for c in suggested[:deep]:
        try:
            runs.append({**deep_analysis(config, c["symbol"], day, book, graph), "why": c["why"]})
        except Exception as exc:  # noqa: BLE001 — the routine goes on without it
            logger.warning("Deep analysis of %s failed: %s", c["symbol"], exc)
            runs.append({"symbol": c["symbol"], "rating": "failed", "decision": str(exc)})
    return suggested, runs


# --- evening ------------------------------------------------------------------------------------

@dataclass
class Evening:
    basket: str
    day: str
    breadth: dict
    watch: rank.Watch | None
    plan: rank.Rebalance | None = None
    carried: list[dict] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    account_return: float | None = None      # since the first evening of this plan
    index_return: float | None = None         # the VN30's over the same evenings
    since: str | None = None
    closes: dict = field(default_factory=dict)
    review: HoldingsReview | None = None
    holdings: list[dict] = field(default_factory=list)
    history: dict[str, dict] = field(default_factory=dict)
    deep_suggested: list[dict] = field(default_factory=list)
    deep_runs: list[dict] = field(default_factory=list)
    guarded: list[guard.Decision] = field(default_factory=list)
    paper: paper.Evening | None = None
    executions: list[dict] = field(default_factory=list)   # the real account's matched trades of the day
    reports: research.Scan | None = None                   # the broker's list, looked at this evening


@tracing.run("evening")
def evening(config: dict, basket: str = "VN30", book=None, today: str | None = None,
            index_bars: Callable | None = None, price: Callable | None = None,
            rows: list[dict] | None = None, holdings: bool = True, llm=None, metrics: Callable | None = None,
            deep: int = 0, graph: Callable | None = None, progress: Callable[[str], None] | None = None,
            paper_bar: Callable | None = None, paper_minutes: Callable | None = None,
            executions: Callable | None = None, reports: Callable | None = None) -> Evening:
    """The day's record after the close (see the module's docstring). With ``holdings`` and a book,
    each listing held is reviewed on the day's closes (one quick model call); the first ``deep``
    listings that call for it are analysed in full. ``reports(config, symbols)`` reads what is new
    on the broker's list about the basket and the holdings (one quick model call per report)."""
    today = today or date.today().isoformat()
    bars_of = index_bars or rank._index_bars
    say = progress or (lambda _msg: None)
    say(f"evening {basket} ngày {today}")
    if rows is None:
        seen = []

        def step(code):
            seen.append(code)
            say(f"screening {code} ({len(seen)})")

        say("chạy screen…")
        rows = screen.run_screen(basket, as_of=today, refresh=True, progress=step)
    say("tính breadth và triggers…")
    width = rank.breadth(rows)
    history = [(d, b) for d, b in rank.breadth_history(config, basket) if d != today] + [(today, width)]
    w = rank.watch(config, basket, today, index_bars=bars_of, breadth=history)

    closes, vn30 = {}, None
    for code in rank.INDICES:
        try:
            bars = bars_of(code, today)
        except Exception as exc:  # noqa: BLE001 — the record keeps what it could read
            logger.warning("Index %s unavailable: %s", code, exc)
            continue
        if not bars.empty:
            closes[code] = float(bars["Close"].iloc[-1])
            vn30 = bars if code == "VN30" else vn30
    say("đọc chỉ số và kế hoạch…")
    result = Evening(basket.upper(), today, width, w, closes=closes)
    record: dict = {"breadth": width, "closes": closes}
    if executions is not None:
        # TCBS keeps the day's matched trades for the day only: add what it still has to what the
        # session's captures kept.
        from tradingagents import executions as ex

        try:
            result.executions, _added = ex.capture(config, basket, today, executions)
        except Exception as exc:  # noqa: BLE001 — the evening goes on without them
            logger.warning("The day's executions could not be read: %s", exc)
            result.executions = ex.kept(read_day(config, basket, today))
    if w is not None:
        record["plan"] = {"ranked_on": w.ranked_on, "exposure_pct": w.exposure_pct,
                          "triggers": {t.label: t.hit for t in w.triggers}, "holdings": w.holdings}
        if book is not None:
            result.plan = rank.rebalance(w, book, price)
            record["account"] = account(result.plan, book)
            record["drift"] = drift(result.plan)
            record["orders"] = orders(result.plan)
            result.guarded = guard_real(config, basket, result.plan, today)
            record["guard"] = decisions_record(result.guarded)
            result.carried = carried_out(read_day(config, basket, today).get("morning") or {},
                                         record["account"]["positions"])
            record["carried_out"] = result.carried
        result.signals = rerank_signals(w, result.plan, history, sessions_since(vn30, w.ranked_on))
        record["rerank"] = result.signals
        _performance(result, config, basket, w.ranked_on, record)
    held = rank.held_codes(book)
    if book is not None and held:
        result.history = position_history(config, basket, today, held)
        if holdings:
            say("reviewing the holdings")
            context = "\n".join(p for p in (
                "The day's closes: " + ", ".join(f"{k} {v:,.2f}" for k, v in closes.items()),
                f"The basket's breadth: {share_text(width)}",
                f"The plan's stance: {w.stance.stance}, {w.exposure_pct:g}% of the capital in stocks today." if w else "",
            ) if p)
            result.holdings = holding_inputs(config, book, result.plan, w, today, {}, metrics, result.history)
            if llm is None:
                from tradingagents.llm_clients import create_tier_client

                llm = create_tier_client(config, "quick").get_llm()
            result.review = review_holdings(llm, result.holdings, today, result.plan.cash if result.plan else book.cash,
                                            result.plan.capital if result.plan else None, context,
                                            session="after the close of")
            record["holdings_review"] = result.review.model_dump() if result.review else None
            result.deep_suggested, result.deep_runs = _deep(config, result.holdings, result.review, [], today, book,
                                                            deep, graph)
            record["deep"] = {"suggested": result.deep_suggested, "runs": result.deep_runs}
    if paper.active(config, basket) and not rank.session_closed(today):
        logger.warning("The session of %s is not closed: the paper account is not filled yet", today)
    elif paper.active(config, basket):
        say("filling the paper account")
        result.paper = paper.fill(config, basket, today, bar=paper_bar, vn30_close=closes.get("VN30"),
                                  minutes=paper_minutes)
        if result.paper is not None:
            record["paper"] = {"equity": result.paper.equity, "return": result.paper.account_return,
                               "trades": result.paper.trades, "expired": result.paper.expired}
    if reports is not None:
        say("looking for new research reports")
        try:
            result.reports = reports(config, sorted({r["symbol"] for r in rows} | set(rank.held_codes(book))))
        except Exception as exc:  # noqa: BLE001 — the evening goes on and shows the gap
            result.reports = research.Scan(problem=str(exc))
        record["reports"] = asdict(result.reports)
    write_day(config, basket, today, "evening", record)
    _sync_warehouse(config, basket, today)
    return result


def _sync_warehouse(config: dict, basket: str, day: str) -> None:
    """Bring the warehouse up to date with the day just written; a failure only warns."""
    try:
        from tradingagents import warehouse

        warehouse.sync(config, basket, days=[day])
    except Exception as exc:  # noqa: BLE001 — the records are written; the warehouse can be rebuilt
        logger.warning("The warehouse could not be updated (run `tradingagents db rebuild`): %s", exc)


def share_text(width: dict) -> str:
    share = lambda v: "n/a" if v is None else f"{v:.0%}"  # noqa: E731
    return (f"above MA50 {share(width.get('above_ma50'))}, above MA200 {share(width.get('above_ma200'))}, up over 20 "
            f"sessions {share(width.get('up_20d'))}")


def _performance(result: Evening, config: dict, basket: str, ranked_on: str, record: dict) -> None:
    """The account's return since the plan's first recorded evening, and the VN30's. Deposits and
    withdrawals are not told apart from gains."""
    first = next(((d, r["evening"]) for d, r in journal(config, basket)
                  if d > ranked_on and d < result.day and (r.get("evening") or {}).get("account")), None)
    if first is None or "account" not in record:
        return
    day, then = first
    if then["account"].get("capital"):
        result.account_return = record["account"]["capital"] / then["account"]["capital"] - 1
    if then.get("closes", {}).get("VN30") and record["closes"].get("VN30"):
        result.index_return = record["closes"]["VN30"] / then["closes"]["VN30"] - 1
    result.since = day
    record["since"] = {"day": day, "account_return": result.account_return, "vn30_return": result.index_return}


# --- morning ------------------------------------------------------------------------------------

class NewsAlert(BaseModel):
    symbol: str
    severity: Literal["high", "medium"] = Field(
        description="high: it could break the thesis or move the price past the stop; medium: worth reading first")
    headline: str = Field(description="The headline, as written")
    why: str = Field(description="One sentence: what it means for the plan's action on this listing")


class NewsAlerts(BaseModel):
    alerts: list[NewsAlert] = Field(default_factory=list,
                                    description="Only the news that matters for the plan; empty when none does")


class HoldingStrategy(BaseModel):
    """What to do with one listing held, and the levels that say so."""
    symbol: str
    action: Literal["hold", "add", "trim", "sell"] = Field(
        description="hold: keep as is; add: buy more; trim: sell part; sell: sell all")
    conviction: int = Field(ge=1, le=5, description="1 weak to 5 strong")
    stop: float | None = Field(default=None, description="The close in VND that ends the thesis; null when selling all")
    take_profit: float | None = Field(default=None, description="A price in VND to take part of the profit; null when none")
    add_low: float | None = Field(default=None, description="The low end of a zone to add in, VND; null unless adding")
    add_high: float | None = Field(default=None, description="The high end of that zone, VND; null unless adding")
    reason: str = Field(description="Two or three sentences with their numbers: why this action now")
    change_if: str = Field(description="What would change this view, concretely (a close, a result, a flow)")


class HoldingsReview(BaseModel):
    summary: str = Field(description="Two or three sentences on the holdings as a whole: concentration, risk, cash")
    positions: list[HoldingStrategy]


@dataclass
class Morning:
    basket: str
    day: str
    watch: rank.Watch | None
    plan: rank.Rebalance | None = None
    alerts: list[NewsAlert] = field(default_factory=list)
    headlines: dict[str, list[str]] = field(default_factory=dict)
    yesterday: dict = field(default_factory=dict)     # the last evening's record
    world: list[dict] = field(default_factory=list)   # the world's markets at their last close
    commentary: list[str] = field(default_factory=list)   # analysts' views on the market since the last session
    research: list[dict] = field(default_factory=list)    # brokers' reports ingested since the last morning
    review: HoldingsReview | None = None                  # the strategy for each listing held
    holdings: list[dict] = field(default_factory=list)    # what the review read about each one
    history: dict[str, dict] = field(default_factory=dict)
    deep_suggested: list[dict] = field(default_factory=list)
    deep_runs: list[dict] = field(default_factory=list)
    guarded: list[guard.Decision] = field(default_factory=list)
    paper_orders: list[guard.Decision] = field(default_factory=list)


def headlines(text: str) -> list[str]:
    """The headlines of a news block, "title (outlet, when)"."""
    return [f"{t} ({o}, {w})" for t, o, w in _HEADLINE.findall(text or "")][:_HEADLINES]


def _since(day: str) -> str:
    """The first calendar day the morning's news covers: the last session's, so a Monday reads
    the weekend."""
    d = date.fromisoformat(day)
    return (d - timedelta(days=3 if d.weekday() == 0 else 1)).isoformat()


@tracing.tool("overnight_news")
def overnight_news(symbols: list[str], day: str, fetch: Callable | None = None) -> dict[str, list[str]]:
    """Each listing's headlines since the last session."""
    from tradingagents.dataflows.router import route_to_vendor

    fetch = fetch or (lambda s, start, end: str(route_to_vendor("get_news", f"{s}.VN", start, end)))
    out = {}
    for symbol in symbols:
        try:
            out[symbol] = headlines(fetch(symbol, _since(day), day))
        except Exception as exc:  # noqa: BLE001 — a listing without news is still checked
            logger.warning("News for %s unavailable: %s", symbol, exc)
            out[symbol] = []
    return out


def news_alerts(llm, news: dict[str, list[str]], context: dict[str, str], day: str) -> list[NewsAlert]:
    """The headlines that matter for the plan, read by one quick model call."""
    blocks = [f"**{s}** ({context.get(s, 'held')}):\n" + "\n".join(f"- {h}" for h in items)
              for s, items in news.items() if items]
    if not blocks:
        return []
    prompt = f"""You watch a Vietnam equity plan before the session of {day}. Below, each listing held or planned,
what the plan does with it, and its headlines since the last session.

Flag only the news that matters for the plan: results, guidance, dividends or rights issues, legal or
regulatory action, management changes, large insider or foreign deals, anything that could break the thesis
or carry the price past its stop. Ignore market wrap-ups, price-move stories without a cause, and repeats.
Return no alert when nothing matters.

{chr(10).join(blocks)}

{NO_EXTERNAL_TOOLS}""" + get_language_instruction()
    answer = ask_model(llm, prompt, NewsAlerts, "News Watch")
    known = set(news)
    return [a for a in (answer.alerts if answer else []) if a.symbol.upper() in known]


@tracing.tool("market_commentary")
def _commentary(start: str, end: str) -> str:
    from tradingagents.dataflows.vendors import vnnews

    try:
        return vnnews.market_commentary(start, end)
    except Exception as exc:  # noqa: BLE001 — the morning goes on without them
        logger.warning("Market commentary unavailable: %s", exc)
        return ""


def _plan_context(w: rank.Watch, held: list[str]) -> dict[str, str]:
    out = dict.fromkeys(held, "held, not in the plan")
    for p in w.picks:
        k = rank.buy_on(p)
        out[p["symbol"]] = (f"{rank.action(p)} {'now' if k == 0 else f'on tranche {k}'}, stop {p.get('stop', 'n/a')}; "
                            f"{p.get('reason', '')}")
    return out


def holding_inputs(config: dict, book, plan: rank.Rebalance | None, w: rank.Watch | None, day: str,
                   news: dict[str, list[str]], metrics: Callable | None = None,
                   history: dict[str, dict] | None = None, recall: bool = False) -> list[dict]:
    """What the review reads about each listing held: shares, cost, price, profit, weight, what the
    plan does with it, the screen's numbers, the brokers' calls, the earlier calls and the news;
    with ``recall``, passages of its earlier full analyses from DocGraph, dated before ``day``."""
    metrics = metrics or (lambda code: screen.listing_metrics(code, as_of=day))
    orders_by = {o.symbol: o for o in (plan.orders if plan else [])}
    picks = {p["symbol"]: p for p in (w.picks if w else [])}
    entries = rank._memory_entries(config)
    out = []
    for position in book.positions:
        code = position.ticker.upper().removesuffix(".VN")
        if code not in rank.held_codes(book):
            continue
        order = orders_by.get(code)
        try:
            row = {**metrics(code), "symbol": code}
        except Exception as exc:  # noqa: BLE001 — the review reads what it has
            logger.warning("Numbers for %s unavailable: %s", code, exc)
            row = {"symbol": code}
        price = (order.price if order else None) or row.get("price_vnd")
        cost = position.average_price
        pick = picks.get(code)
        out.append({
            "symbol": code, "shares": position.quantity, "cost": cost, "price": price,
            "profit": (price / cost - 1) if price and cost else None,
            "weight": order.held_pct if order else None,
            "plan": (f"{rank.action(pick)}, target {order.target_pct:.1f}% of capital, stop {pick.get('stop', 'n/a')}"
                     if pick and order else "not in the plan: sell"),
            "screen": screen.reasons(row), "levels": rank.price_line(row),
            "brokers": rank.broker_views(config, code, day, row),
            "prior": rank._prior_calls(code, day, config, entries),
            "recalled": rank._recall(f"{code}.VN", day, config, entries) if recall else "",
            "news": news.get(code, []),
            "history": history_line((history or {}).get(code), price),
        })
    return out


def _holding_block(h: dict) -> str:
    money = lambda v: "n/a" if v is None else f"{v:,.0f}"  # noqa: E731
    lines = [f"**{h['symbol']}**: {h['shares']:,.0f} shares, cost {money(h['cost'])}, price {money(h['price'])}"
             + (f", {h['profit']:+.1%}" if h["profit"] is not None else "")
             + (f", {h['weight']:.1f}% of capital" if h["weight"] is not None else ""),
             f"- The ranking's plan: {h['plan']}", f"- Screen: {h['screen']}"]
    lines += [f"- {h['levels']}"] if h["levels"] else []
    lines += [f"- {h['history']}"] if h.get("history") else []
    lines += [f"- {h['brokers']}"] if h["brokers"] else []
    lines += ["- Earlier calls:\n" + h["prior"]] if h["prior"] else []
    lines += ["- Earlier analyses (DocGraph; check the thesis and levels against today's numbers):\n"
              + h["recalled"]] if h.get("recalled") else []
    lines += ["- News since the last session:\n" + "\n".join(f"  - {n}" for n in h["news"])] if h["news"] else []
    return "\n".join(lines)


def review_holdings(llm, holdings: list[dict], day: str, cash: float | None, capital: float | None,
                    context: str = "", session: str = "before the session of") -> HoldingsReview | None:
    """The strategy for each listing held: one quick model call over all of them."""
    if not holdings:
        return None
    money = "" if capital is None else f"Capital {capital:,.0f} VND, cash {cash or 0:,.0f} VND.\n"
    prompt = f"""You manage a Vietnamese investor's holdings {session} {day}. For each listing held,
decide what to do today and set its levels, from the numbers below.

{money}{context}
{chr(10).join(_holding_block(h) for h in holdings)}

Rules:
- The ranking's plan is the baseline. Depart from it only on evidence newer than the plan (news, a broken
  level, a broker's new call), and say so in the reason.
- Every level is a price in VND taken from the numbers above (cost, price, averages, broker targets), not a
  rule of thumb. A stop is a close; mind that shares bought within two sessions cannot be sold yet (T+2).
- Weigh the position's size: a listing that is most of the capital carries the account's whole risk.
- An earlier analysis is dated and may be stale: where today's numbers have broken its thesis or a level, say so.
- reason: two or three sentences, each with its number. change_if: what would change the view.

{NO_EXTERNAL_TOOLS}""" + get_language_instruction()
    review = ask_model(llm, prompt, HoldingsReview, "Holdings Review")
    if review is None:
        return None
    known = {h["symbol"] for h in holdings}
    return review.model_copy(update={"positions": [p for p in review.positions if p.symbol.upper() in known]})


@tracing.run("morning")
def morning(config: dict, basket: str = "VN30", book=None, today: str | None = None, news: bool = True,
            llm=None, index_bars: Callable | None = None, price: Callable | None = None,
            fetch_news: Callable | None = None, world_closes: Callable | None = None,
            commentary: Callable | None = None, holdings: bool = True, metrics: Callable | None = None,
            deep: int = 0, graph: Callable | None = None, progress: Callable[[str], None] | None = None) -> Morning:
    """The day's orders and news before the session (see the module's docstring)."""
    today = today or date.today().isoformat()
    say = progress or (lambda _msg: None)
    say(f"morning {basket} ngày {today}")
    say("đọc kế hoạch…")
    w = rank.watch(config, basket, today, index_bars=index_bars)
    last = next((r["evening"] for d, r in reversed(journal(config, basket)) if d < today and r.get("evening")), {})
    result = Morning(basket.upper(), today, w, yesterday=last)
    say("đọc thị trường thế giới…")
    result.world = global_markets.snapshot(today, world_closes)
    record: dict = {"world": result.world}
    if news:
        result.commentary = headlines((commentary or _commentary)(_since(today), today))
        record["commentary"] = result.commentary
    held = rank.held_codes(book)
    if w is not None and book is not None:
        result.plan = rank.rebalance(w, book, price)
        record.update(account=account(result.plan, book), drift=drift(result.plan), orders=orders(result.plan))
        result.guarded = guard_real(config, basket, result.plan, today)
        record["guard"] = decisions_record(result.guarded)
    if w is not None and paper.active(config, basket):
        result.paper_orders = paper.place(config, basket, w, today, price)
        record["paper_orders"] = decisions_record(result.paper_orders)
    since = next((r["morning"].get("written_at") for d, r in reversed(journal(config, basket))
                  if d < today and r.get("morning")), None)
    try:
        planned = held + [p["symbol"] for p in (w.picks if w else [])]
        result.research = research.new_since(config, since, planned)
        record["research"] = [n["note"] for n in result.research]
    except Exception as exc:  # noqa: BLE001 — the morning goes on without them
        logger.warning("Research notes unreadable: %s", exc)
    if llm is None and ((news and (w is not None or held)) or (holdings and held)):
        from tradingagents.llm_clients import create_tier_client

        llm = create_tier_client(config, "quick").get_llm()
    if news and (w is not None or held):
        say("đọc tin tức qua đêm…")
        symbols = list(dict.fromkeys(held + [p["symbol"] for p in (w.picks if w else [])]))
        result.headlines = overnight_news(symbols, today, fetch_news)
        say("phân tích tin tức (gọi model)…")
        result.alerts = news_alerts(llm, result.headlines, _plan_context(w, held) if w else {}, today)
        record["alerts"] = [a.model_dump() for a in result.alerts]
    if holdings and held:
        say("review danh mục (gọi model)…")
        result.history = position_history(config, basket, today, held)
        result.holdings = holding_inputs(config, book, result.plan, w, today, result.headlines, metrics, result.history,
                                         recall=True)
        context = "\n".join(p for p in (
            ("The world's markets at their last close:\n" + global_markets.table(result.world)) if result.world else "",
            ("Analysts' views on the market since the last session:\n" + "\n".join(f"- {c}" for c in result.commentary))
            if result.commentary else "",
            (f"The plan's stance: {w.stance.stance}, {w.exposure_pct:g}% of the capital in stocks today.") if w else "",
        ) if p)
        result.review = review_holdings(llm, result.holdings, today, result.plan.cash if result.plan else book.cash,
                                        result.plan.capital if result.plan else None, context,
                                        session="during the session of" if rank.session_open(today) else "before the session of")
        record["holdings_review"] = result.review.model_dump() if result.review else None
        result.deep_suggested, result.deep_runs = _deep(config, result.holdings, result.review, result.alerts, today,
                                                        book, deep, graph)
        record["deep"] = {"suggested": result.deep_suggested, "runs": result.deep_runs}
    # The day's first morning is what the evening measures the orders against: a later run the same
    # day refreshes the review, the news and the orders, but keeps that opening book and its orders.
    earlier = read_day(config, basket, today).get("morning") or {}
    opening = earlier.get("opening") or ({"account": earlier["account"], "orders": earlier.get("orders") or [],
                                          "written_at": earlier.get("written_at")} if earlier.get("account") else None)
    if opening is None and record.get("account"):
        opening = {"account": record["account"], "orders": record.get("orders") or []}
    if opening is not None:
        record["opening"] = opening
    write_day(config, basket, today, "morning", record)
    _sync_warehouse(config, basket, today)
    return result


# --- the reports --------------------------------------------------------------------------------

_NOTE_VI = (("not in the plan: sell", "không có trong kế hoạch: bán"), ("tranche", "đợt"), ("(waiting)", "(chờ)"),
            ("(met)", "(đã đạt)"), ("now", "ngay"), ("in the entry zone", "trong vùng mua"),
            ("above the entry zone", "trên vùng mua, chờ giá về"), ("below the entry zone", "dưới vùng mua"),
            ("under its stop", "đã dưới mức cắt lỗ"), ("no price", "không lấy được giá"),
            ("held; its tranche has not triggered, so it is left as it is", "đang giữ; đợt chưa đạt nên để nguyên"),
            ("hold: under its share, but the plan buys no more", "thấp hơn mục tiêu nhưng kế hoạch không mua thêm"),
            ("trim: under its share, but the plan buys no more", "kế hoạch chỉ bán bớt, không mua vào"),
            ("buy,", "mua mới,"), ("add,", "mua thêm,"), ("hold,", "giữ,"), ("trim,", "bán bớt,"))
SIDE_VI = {"buy": "MUA", "sell": "BÁN", "": "giữ nguyên"}
HOLDING_VI = {"hold": "giữ", "add": "mua thêm", "trim": "bán bớt", "sell": "bán hết"}


def vi(text: str) -> str:
    """The rebalance's plan and notes in Vietnamese."""
    for en, out in _NOTE_VI:
        text = text.replace(en, out)
    return text


def _table(headers: list[str], rows: list[list]) -> str:
    cell = lambda v: str(v).replace("|", "/").replace("\n", " ")  # noqa: E731
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
                     + ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows])


def _money(v) -> str:
    return "-" if v is None else f"{v:,.0f}"


def _pct(v, signed: bool = True) -> str:
    return "n/a" if v is None else (f"{v:+.1%}" if signed else f"{v:.1%}")


def plan_markdown(w: rank.Watch) -> str:
    """The plan: its stance, its triggers and their state, and each pick's share today."""
    s = w.stance
    lines = [f"Kế hoạch từ xếp hạng {w.basket} ngày {w.ranked_on} ({s.stance}): {s.exposure_pct:g}% cổ phiếu ngay, "
             f"tối đa {s.target_pct:g}%. Theo kế hoạch hôm nay giữ **{w.exposure_pct:g}%** vốn bằng cổ phiếu.", ""]
    rows = []
    for t in w.triggers:
        checks = ([t.rule.describe()] if t.rule else []) + [b.describe() for b in t.breadth_rules]
        state = (f"đạt ngày {t.hit}" if t.hit else "tự kiểm tra" if not t.checkable
                 else f"chưa đạt ({t.rule.index} {t.last_close:,.2f}, cách {t.distance:+.1%})"
                 if t.rule and t.last_close else "chưa đạt")
        rows.append(["Giảm" if t.label == "cut" else t.label, t.change, t.trigger, "; ".join(checks) or "-", state])
    lines += [_table(["Đợt", "Thay đổi", "Điều kiện", "Kiểm tra theo", "Trạng thái"], rows), ""]
    met = {int(t.label) for t in w.triggers if t.hit and t.label != "cut"}
    picks = []
    for p in w.picks:
        k = rank.buy_on(p)
        when = "ngay" if k == 0 else f"đợt {k} ({'đã đạt' if k in met else 'chờ'})"
        share = w.holdings.get(p["symbol"], 0.0)
        picks.append([p["rank"], p["symbol"], rank.ACTION_VI[rank.action(p)], when, f"{share:.1f}%" if share else "-",
                      p.get("entry_zone", ""), p.get("stop", "")])
    lines.append(_table(["#", "Mã", "Hành động", "Khi nào", "% vốn hôm nay", "Vùng mua", "Cắt lỗ"], picks))
    return "\n".join(lines)


GUARD_VI = {"accepted": "qua", "reduced": "giảm", "blocked": "chặn"}


def guard_text(d: guard.Decision | None) -> str:
    if d is None:
        return "-"
    return GUARD_VI[d.status] + (f" còn {d.shares:,}" if d.status == "reduced" else "") + (
        f": {'; '.join(d.reasons)}" if d.reasons else "")


def orders_markdown(plan: rank.Rebalance, decisions: list[guard.Decision] | None = None) -> str:
    """The account against the plan, the orders that close the gap, what the risk guard lets
    through, and the cash after them."""
    by = {(d.proposal.symbol, d.proposal.side): d for d in decisions or []}
    rows = [[o.symbol, vi(o.plan), _money(o.held), f"{o.held_pct:.1f}%", f"{o.target_pct:.1f}%", SIDE_VI[o.side],
             (" + ".join(([f"{o.shares:,}"] if o.shares else []) + ([f"{o.odd} lẻ"] if o.odd else [])) if o.side else "-"),
             _money(o.price), guard_text(by.get((o.symbol, o.side))) if o.side else "-", vi("; ".join(o.notes))]
            for o in plan.orders]
    after = plan.cash + plan.sells - plan.buys
    return "\n".join([
        _table(["Mã", "Kế hoạch", "Đang có", "% vốn thật", "% mục tiêu", "Lệnh", "Số lượng", "Giá", "Rủi ro", "Ghi chú"],
               rows), "",
        f"Tổng tài sản {plan.capital:,.0f} VND, tiền mặt {plan.cash:,.0f}. Bán {plan.sells:,.0f}, mua {plan.buys:,.0f}; "
        f"tiền mặt sau lệnh khoảng {after:,.0f} VND. Lệch kế hoạch {drift(plan):.1f} điểm % vốn.",
        "", "Lô chẵn 100 cổ; phần lẻ đặt ở bảng lô lẻ. Giá là giá khớp gần nhất, chưa phải giá đặt lệnh."])


def executions_markdown(executions: list[dict]) -> str:
    """The real account's matched trades of the day."""
    return _table(["Giờ", "Mã", "Lệnh", "Đặt", "Giá đặt", "Khớp", "Giá khớp", "Loại"],
                  [[m.get("time", ""), m["symbol"], SIDE_VI.get(m["side"], m["side"]), _money(m.get("order_shares")),
                    _money(m.get("order_price")), _money(m.get("shares")), _money(m.get("price")),
                    "lô lẻ" if (m.get("order_shares") or 0) < paper.LOT else "lô chẵn"] for m in executions])


def paper_orders_markdown(decisions: list[guard.Decision]) -> str:
    """The paper account's orders for the session, as the guard let them through."""
    return _table(["Mã", "Lệnh", "Đề xuất", "Được đặt", "Rủi ro"],
                  [[d.proposal.symbol, SIDE_VI.get(d.proposal.side, d.proposal.side), f"{d.proposal.shares:,}",
                    f"{d.shares:,}" if d.ok else "-", guard_text(d)] for d in decisions])


def paper_evening_markdown(p: paper.Evening) -> str:
    """The paper account after the day's fills: equity, returns, the fills and what expired."""
    lines = [f"Giá trị {p.equity:,.0f} VND (tiền mặt {p.cash:,.0f}), từ {p.started}: {p.account_return:+.2%}; "
             f"VN30 {_pct(p.vn30_return)}; sụt giảm lớn nhất {p.max_drawdown:.2%}."]
    if p.trades:
        lines += ["", _table(["Mã", "Lệnh", "Số lượng", "Giá khớp", "Phí"],
                             [[t["symbol"], SIDE_VI.get(t["side"], t["side"]), f"{t['shares']:,}", _money(t["price"]),
                               _money(t["fees"])] for t in p.trades])]
    if p.expired:
        lines += ["", "Hết hạn: " + "; ".join(f"{e['side']} {e['symbol']} ({e['why']})" for e in p.expired)]
    return "\n".join(lines)


def review_markdown(review: HoldingsReview, holdings: list[dict]) -> str:
    """The strategy for each listing held: a table of levels, then each one's reasons."""
    facts = {h["symbol"]: h for h in holdings}
    rows = []
    for p in review.positions:
        h = facts.get(p.symbol.upper(), {})
        zone = f"{_money(p.add_low)}-{_money(p.add_high)}" if p.add_low or p.add_high else "-"
        rows.append([p.symbol, _money(h.get("shares")), _money(h.get("cost")), _money(h.get("price")),
                     _pct(h.get("profit")), "-" if h.get("weight") is None else f"{h['weight']:.1f}%",
                     f"**{HOLDING_VI[p.action]}**", f"{p.conviction}/5", _money(p.stop), _money(p.take_profit), zone])
    lines = [review.summary, "", _table(["Mã", "Đang có", "Giá vốn", "Giá", "Lãi/lỗ", "% vốn", "Hành động", "Tin cậy",
                                         "Cắt lỗ", "Chốt lời", "Vùng mua thêm"], rows)]
    for p in review.positions:
        lines += ["", f"**{p.symbol}: {HOLDING_VI[p.action]}.** {p.reason}", f"- Đổi quan điểm khi: {p.change_if}"]
    return "\n".join(lines)


def history_rows(history: dict[str, dict], holdings: list[dict]) -> list[list]:
    """One row per listing held: since when, how many evenings, its price then and now, its range,
    its cost and its profit on cost."""
    facts = {h["symbol"]: h for h in holdings}
    rows = []
    for code, h in history.items():
        f = facts.get(code, {})
        price = f.get("price")
        rows.append([code, h["since"], h["evenings"], _money(h["price_then"]), _money(price),
                     _pct(price / h["price_then"] - 1 if price and h["price_then"] else None), _money(h["low"]),
                     _money(h["high"]), _money(f.get("cost")), _pct(f.get("profit"))])
    return rows


def holdings_entries(review, holdings: list[dict], history: dict, suggested: list[dict], runs: list[dict]) -> list:
    """The holdings section's entries: the strategy, the history, the full analyses."""
    out = []
    if review is not None:
        out.append(("Chiến lược", "holdings.md", review_markdown(review, holdings)))
    if history:
        out.append(("Lịch sử vị thế", "history.md", _table(
            ["Mã", "Giữ từ", "Số buổi", "Giá khi đó", "Giá nay", "Thay đổi", "Thấp", "Cao", "Giá vốn", "Lãi/lỗ"],
            history_rows(history, holdings))))
    done = {r["symbol"] for r in runs}
    lines = [f"- **Nên phân tích sâu {c['symbol']}** ({'; '.join(c['why'])}): "
             f"`tradingagents --ticker {c['symbol']}.VN --portfolio tcbs`" for c in suggested if c["symbol"] not in done]
    lines += [f"**{r['symbol']}: {r['rating']}**" + (f" ({r['source']})" if r.get("source") else "")
              + (f", vì {'; '.join(r['why'])}" if r.get("why") else "") + f"\n\n{r['decision']}" for r in runs]
    if lines:
        out.append(("Phân tích sâu", "deep.md", "\n\n".join(lines)))
    return out


def morning_parts(r: Morning) -> list:
    """The morning's report in reading order, as ``reporting`` lays sections out."""
    parts = []
    held = holdings_entries(r.review, r.holdings, r.history, r.deep_suggested, r.deep_runs)
    if held:
        parts.append(("I. Mã đang giữ", "1_holdings", held))
    today = []
    if r.plan is not None:
        today.append(("Lệnh hôm nay", "orders.md", orders_markdown(r.plan, r.guarded)))
    if r.paper_orders:
        today.append(("Tài khoản giả lập", "paper.md", paper_orders_markdown(r.paper_orders)))
    if r.watch is not None:
        today.append(("Kế hoạch", "plan.md", plan_markdown(r.watch)))
    if today:
        parts.append(("II. Lệnh và kế hoạch", "2_orders", today))
    news = []
    if r.yesterday.get("rerank"):
        news.append(("Tín hiệu xếp hạng lại", "rerank.md", "Tối qua: " + "; ".join(r.yesterday["rerank"])))
    if r.alerts:
        news.append(("Tin cần đọc", "alerts.md", "\n".join(
            f"- **{'CAO' if a.severity == 'high' else 'vừa'} {a.symbol}**: {a.headline}. {a.why}" for a in r.alerts)))
    if r.research:
        news.append(("Báo cáo phân tích mới", "research.md", "\n".join(
            f"- {n['broker']} {n['report_date']}: {n['title']}"
            + "".join(f"; {c['symbol']} {c['rating']}" + (f" {c['target_price']:,.0f}" if c.get("target_price") else "")
                      for c in n.get("calls") or [])
            + (f"; nhắc đến {', '.join(m['symbol'] for m in n['mentions'])}" if n.get("mentions") else "")
            for n in r.research)))
    if r.commentary:
        news.append(("Nhận định thị trường", "commentary.md", "\n".join(f"- {c}" for c in r.commentary)))
    if news:
        parts.append(("III. Tin tức và nhận định", "3_news", news))
    if r.world:
        parts.append(("IV. Thị trường thế giới", "4_world", [("Phiên gần nhất", "world.md", global_markets.table(r.world))]))
    return parts


def reports_markdown(scan: research.Scan) -> str:
    """What the evening's look at the broker's list found, with what it could not do in plain view."""
    if scan.problem:
        return f"**Không quét được danh sách báo cáo**: {scan.problem}. Báo cáo mới trong ngày chưa được nạp."
    lines = [f"- {r['title']}" + (f" ({', '.join(r['symbols'])})" if r["symbols"] else "") for r in scan.read]
    lines += [f"- **Chưa đọc được** {f['file']}: {f['problem']}" for f in scan.failed]
    lines.append(f"Mới nạp {len(scan.read)}; đã có từ trước {scan.seen}; bỏ qua {len(scan.skipped)} báo cáo về mã "
                 "ngoài rổ và ngoài danh mục" + (f" ({', '.join(scan.skipped)})." if scan.skipped else "."))
    return "\n".join(lines)


def evening_parts(r: Evening) -> list:
    """The evening's report in reading order."""
    b = r.breadth
    share = lambda v: "n/a" if v is None else f"{v:.0%}"  # noqa: E731
    day = [", ".join(f"{k} {v:,.2f}" for k, v in r.closes.items()) + ".",
           f"Độ rộng rổ {r.basket}: trên MA50 {share(b.get('above_ma50'))}, trên MA200 {share(b.get('above_ma200'))}, "
           f"tăng 20 phiên {share(b.get('up_20d'))}, khối ngoại {_pct(b.get('foreign_net'))} khối lượng."]
    if r.since:
        day.append(f"Từ {r.since}: tài khoản {_pct(r.account_return)}, VN30 {_pct(r.index_return)} (chưa tách tiền nạp/rút).")
    day.append(("**Nên xếp hạng lại**: " + "; ".join(r.signals)) if r.signals
               else "Kế hoạch vẫn giữ nguyên; chưa cần xếp hạng lại.")
    parts = [("I. Phiên hôm nay", "1_day", [("Tổng kết", "day.md", "\n\n".join(day))])]
    account = []
    if r.plan is not None:
        account.append(("Tài khoản so với kế hoạch", "orders.md", orders_markdown(r.plan, r.guarded)))
    if r.executions:
        account.append(("Lệnh khớp thật", "executions.md", executions_markdown(r.executions)))
    if r.paper is not None:
        account.append(("Tài khoản giả lập", "paper.md", paper_evening_markdown(r.paper)))
    if r.carried:
        account.append(("Lệnh sáng nay", "carried.md", _table(
            ["Mã", "Lệnh", "Số lượng", "Đã thực hiện"],
            [[o["symbol"], SIDE_VI.get(o["side"], o["side"]), o["shares"], f"{o['done']:.0%}"] for o in r.carried])))
    if account:
        parts.append(("II. Tài khoản", "2_account", account))
    held = holdings_entries(r.review, r.holdings, r.history, r.deep_suggested, r.deep_runs)
    if held:
        parts.append(("III. Mã đang giữ", "3_holdings", held))
    if r.watch is not None:
        parts.append((f"{'IV' if held else 'III'}. Kế hoạch", "4_plan", [("Kế hoạch", "plan.md", plan_markdown(r.watch))]))
    if r.reports is not None:
        number = ("I", "II", "III", "IV", "V")[len(parts)]
        parts.append((f"{number}. Báo cáo phân tích", "5_reports", [("Báo cáo mới của TCBS", "reports.md", reports_markdown(r.reports))]))
    return parts


_INLINE_THRESHOLD = 500


def write_parts_dir(dir_path: Path, header: str, parts: list) -> None:
    """Write *parts* as a directory tree with an ``_index.md`` at the root.

    Each section ``(heading, folder, entries)`` becomes a subfolder unless every
    entry is shorter than ``_INLINE_THRESHOLD`` chars, in which case its content
    is inlined in ``_index.md``.  Empty sections are skipped.
    """
    dir_path.mkdir(parents=True, exist_ok=True)
    index_lines = [header, ""]
    for heading, folder, entries in parts:
        if not entries:
            continue
        all_short = all(len(text) < _INLINE_THRESHOLD for _agent, _fn, text in entries)
        if all_short:
            index_lines.append(f"## {heading}\n")
            for agent, _fn, text in entries:
                index_lines.append(f"### {agent}\n{text}\n")
        else:
            sub = dir_path / folder
            sub.mkdir(parents=True, exist_ok=True)
            index_lines.append(f"## {heading}\n")
            for agent, filename, text in entries:
                (sub / filename).write_text(text, encoding="utf-8")
                index_lines.append(f"- [{agent}]({folder}/{filename})")
            index_lines.append("")
    (dir_path / "_index.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")


def write_report(config: dict, kind: str, basket: str, day: str, parts: list) -> tuple:
    """The routine's report as a directory in ``final_reports_dir`` and as an HTML page
    under ``results_dir/reports``. Returns (dir_path, page); either is None when not written."""
    from pathlib import Path

    from tradingagents.report_html import render_report

    generated = datetime.now()
    name = f"DAILY-{basket.upper()}-{kind}"
    dir_path = None
    if config.get("final_reports_dir") and parts:
        header = "\n".join([f"# Daily {kind} report: {basket.upper()}", "",
                            f"- Analysis date: {day}",
                            f"- Generated: {generated.strftime('%Y-%m-%d %H:%M:%S')}"])
        dest = Path(config["final_reports_dir"]).expanduser()
        dest.mkdir(parents=True, exist_ok=True)
        dir_path = dest / f"{name}_{day}_{generated.strftime('%H-%M-%S')}"
        write_parts_dir(dir_path, header, parts)
    page = None
    if parts:
        page_dir = Path(config["results_dir"]).expanduser() / "reports" / f"{name}_{generated.strftime('%Y%m%d_%H%M%S')}"
        page_dir.mkdir(parents=True, exist_ok=True)
        page = page_dir / "complete_report.html"
        page.write_text(render_report(f"{basket.upper()} {kind}", {"trade_date": day}, None, parts), encoding="utf-8")
    return dir_path, page
