"""Rank a basket: which listings of the VN30 are the best to own now, and why.

The pipeline for one listing answers "should I hold it?". A ranking answers a
different question, "of thirty, which ten deserve the money, and why is the
tenth better than the eleventh?", so the listings are made to compete:

0. **Screen**: the numbers-only pass (``screen.run_screen``), free.
1. **Market context**, once for the basket: a macro analyst (rates, credit,
   currency, growth, the day's news) and a sector analyst (where each sector
   stands, from the screen's numbers by sector).
1b. **Market stance** (``stance``): a strategist reads the VN-Index's and the
   VN30's trend, the basket's breadth and the briefs, and decides how much of the
   capital goes into stocks now, the tranches to add and their triggers, and the
   signal to cut. The picks' weights split the part put in; the rest waits in cash.
2. **Cards**: one quick model call per listing: thesis, strengths, risks,
   catalysts and a verdict (candidate / watch / drop) with a conviction. The
   candidates, then the watch list, fill the shortlist.
3. **Dossiers** (optional, ``deep``): the analysts' reports and the bull/bear
   debate up to the Research Manager's plan for the first few of the shortlist.
   Sizing is left to the basket, so the trader and risk team do not run.
4. **Committee**: a growth advocate and a value advocate each propose their
   top N, a portfolio critic attacks concentration and overlap, and a judge
   settles the names on the cut line pair by pair.
5. **CIO**: the ranked top N with weights, entry zones and stops, the
   reserves, the cuts, sector exposure, and what changed since the last ranking,
   fitted to the stance.

Each ranking is written to ``final_reports_dir`` as ``<BASKET>_<date>_<time>.md``
(the DocGraph watcher indexes it), as an HTML page under ``results_dir/reports`` for
reading, and kept as JSON under ``results_dir/rankings``.
Once 20 sessions have traded, ``settle`` measures the picks against the VN30 ETF
and the basket, and what the stance's cash made of them, asks for the lesson, and
the next ranking reads both. Only
rankings dated before ``as_of`` and outcomes known by then are read, so a past
date can be ranked as that day could have.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from tradingagents import screen
from tradingagents.agents.context import get_language_instruction
from tradingagents.agents.rating import extract_rating
from tradingagents.agents.structured import NO_EXTERNAL_TOOLS, bind_structured, invoke_structured

logger = logging.getLogger(__name__)

# Sector of each listing that has been in the VN30; one not here is "Khác".
SECTORS = {
    **dict.fromkeys(("ACB", "BID", "CTG", "EIB", "HDB", "LPB", "MBB", "SHB", "SSB", "STB", "TCB", "TPB",
                     "VCB", "VIB", "VPB"), "Ngân hàng"),
    **dict.fromkeys(("SSI", "TCX", "VCI", "VND", "HCM"), "Chứng khoán"),
    **dict.fromkeys(("BVH",), "Bảo hiểm"),
    **dict.fromkeys(("BCM", "KDH", "NVL", "PDR", "VHM", "VIC", "VRE"), "Bất động sản"),
    **dict.fromkeys(("BSR", "GAS", "PLX"), "Dầu khí"),
    **dict.fromkeys(("POW", "REE"), "Điện & tiện ích"),
    **dict.fromkeys(("GVR", "HPG", "DGC", "DCM", "DPM"), "Nguyên vật liệu"),
    **dict.fromkeys(("MCH", "MSN", "SAB", "VNM", "KDC"), "Tiêu dùng thiết yếu"),
    **dict.fromkeys(("MWG", "PNJ", "FRT"), "Bán lẻ"),
    **dict.fromkeys(("FPT", "CMG"), "Công nghệ"),
    **dict.fromkeys(("VJC", "HVN"), "Hàng không"),
    **dict.fromkeys(("VPL",), "Du lịch & giải trí"),
}

HOLDING = 20                 # sessions after the ranking a pick is measured over
MAX_SECTOR_PCT = 35          # default cap on one sector's share of the picks' weight
_NEWS_CHARS = 2500
_CARD_WORKERS = 4


def sector(symbol: str) -> str:
    return SECTORS.get(symbol.upper().removesuffix(".VN"), "Khác")


# --- what the models return --------------------------------------------------------------------

class Card(BaseModel):
    """One listing's card: the first look every listing gets."""
    symbol: str = Field(description="The listing's code, e.g. HDB")
    verdict: Literal["candidate", "watch", "drop"] = Field(
        description="candidate: worth a place in the top picks; watch: not now but close; drop: not this round")
    conviction: int = Field(ge=1, le=5, description="1 weak to 5 strong: how sure the verdict is")
    thesis: str = Field(description="One sentence: why it would outperform the basket, or why not")
    strengths: list[str] = Field(description="Up to three strengths, each with its number")
    risks: list[str] = Field(description="Up to three risks, each with its number or trigger")
    catalysts: list[str] = Field(default_factory=list, description="Events ahead that could move it, with dates if known")


class Pick(BaseModel):
    rank: int = Field(description="1 is the best")
    symbol: str
    weight_pct: float = Field(description="Suggested share of the money put into the picks, in percent")
    action: Literal["buy", "add", "hold", "trim"] = Field(
        default="buy", description="buy: a new position; add: buy more of one held; hold: keep one held, buy no "
                                   "more; trim: sell part of one held down to its weight")
    buy_on: int = Field(default=0, ge=0, description="0: bought now, with the part the stance puts in now; "
                                                     "n: waits for the stance's tranche n and is bought with it")
    entry_zone: str = Field(description="Price zone to buy in, in VND, e.g. 22,000-22,800")
    stop: str = Field(description="The close that ends the thesis, in VND")
    reason: str = Field(description="One line: why it is here and above the next one")


class Note(BaseModel):
    symbol: str
    reason: str


class PriceRule(BaseModel):
    """The checkable part of a trigger: an index closing above or below a level for a run of sessions."""
    index: Literal["VNINDEX", "VN30"]
    direction: Literal["above", "below"] = Field(description="above: closes at or over the level; below: at or under it")
    level: float = Field(gt=0, description="The index level, in points")
    sessions: int = Field(default=1, ge=1, le=10, description="How many closes in a row must meet it")

    def describe(self) -> str:
        sign = ">=" if self.direction == "above" else "<="
        return f"{self.index} {sign} {self.level:,.2f}" + (f", {self.sessions} closes in a row" if self.sessions > 1 else "")


class BreadthRule(BaseModel):
    """A breadth condition on the basket, checked on the evening screens' readings."""
    measure: Literal["above_ma50", "above_ma200", "up_20d", "foreign_net"] = Field(
        description="above_ma50 / above_ma200: share of the basket's listings above that average; up_20d: share up "
                    "over 20 sessions; foreign_net: the basket's mean foreign net buying, in percent of volume")
    direction: Literal["above", "below"]
    level: float = Field(description="In percent: 50 for half the listings, 0 for foreign buying turning net positive")
    sessions: int = Field(default=1, ge=1, le=10, description="How many evenings in a row must meet it")

    def describe(self) -> str:
        names = {"above_ma50": "listings above MA50", "above_ma200": "listings above MA200",
                 "up_20d": "listings up over 20 sessions", "foreign_net": "foreign net of volume"}
        sign = ">=" if self.direction == "above" else "<="
        return (f"{names[self.measure]} {sign} {self.level:g}%"
                + (f", {self.sessions} evenings in a row" if self.sessions > 1 else ""))

    def value(self, reading: dict) -> float | None:
        """This rule's measure in a breadth reading (``breadth``'s fractions), in percent."""
        v = reading.get(self.measure)
        return None if v is None else float(v) * 100

    def meets(self, reading: dict) -> bool:
        v = self.value(reading)
        return v is not None and (v >= self.level if self.direction == "above" else v <= self.level)


class Tranche(BaseModel):
    pct: float = Field(ge=0, le=100, description="Share of the total capital this tranche adds to stocks, in percent")
    trigger: str = Field(description="What puts it in: a VN-Index close or zone, a breadth or foreign-flow reading, "
                                     "or a date; never 'now'")
    rule: PriceRule | None = Field(default=None, description="The trigger's index condition, so it can be checked from "
                                                             "the closes; null when the trigger is not an index level")
    breadth_rules: list[BreadthRule] = Field(default_factory=list,
                                             description="The trigger's breadth or foreign-flow conditions, all of "
                                                         "which must hold on the same evening; empty when it has none")


class MarketStance(BaseModel):
    """The strategist's answer to "how much goes in, and when"."""
    stance: Literal["aggressive", "neutral", "defensive", "cash"] = Field(
        description="aggressive: buy fully now; neutral: most now, the rest on confirmation; "
                    "defensive: a small part now, more only on the triggers; cash: wait")
    exposure_pct: float = Field(ge=0, le=100, description="Share of the total capital to hold in stocks now, in percent")
    tranches: list[Tranche] = Field(default_factory=list,
                                    description="Later additions in order, each with its trigger; empty when all is in now")
    reduce_if: str = Field(description="The signal that cuts the exposure, and to how much")
    reduce_rule: PriceRule | None = Field(default=None, description="reduce_if's index condition; null when it is not "
                                                                    "an index level")
    reduce_to_pct: float | None = Field(default=None, ge=0, le=100,
                                        description="The exposure reduce_if cuts to, in percent of the capital")
    rationale: str = Field(description="Three to five sentences, each claim with its number")

    @property
    def target_pct(self) -> float:
        """The exposure once every tranche has triggered, at most 100."""
        return min(100.0, self.exposure_pct + sum(t.pct for t in self.tranches))


class RankingDecision(BaseModel):
    """The CIO's ranking."""
    summary: str = Field(description="Three to five sentences: the market view and how the picks express it")
    picks: list[Pick]
    reserves: list[Note] = Field(description="The next listings in, in order, each with what would bring it in")
    excluded: list[Note] = Field(description="Listings cut that the committee argued for, and why")
    sector_exposure: str = Field(description="The picks' weight by sector, and how the cap was kept")
    changes: str = Field(description="What changed since the last ranking and why; 'first ranking' when none")
    risks: str = Field(description="What would make this ranking wrong, and the signal to watch")


def ask_model(llm, prompt: str, schema: type[BaseModel], name: str):
    """A typed answer: structured output, else the model's JSON read back, else None."""
    result = invoke_structured(bind_structured(llm, schema, name), prompt, name)
    if result is not None:
        return result
    reply = llm.invoke(prompt + "\n\nAnswer with one JSON object only, matching this JSON schema:\n"
                       + json.dumps(schema.model_json_schema(), ensure_ascii=False)).content
    match = re.search(r"\{.*\}", reply if isinstance(reply, str) else str(reply), re.S)
    try:
        return schema.model_validate_json(match.group(0)) if match else None
    except ValidationError as exc:
        logger.warning("%s: the answer did not match its schema: %s", name, exc)
        return None


def _text(llm, prompt: str) -> str:
    content = llm.invoke(prompt).content
    return content if isinstance(content, str) else str(content)


# --- inputs -------------------------------------------------------------------------------------

def _book_text(book) -> str:
    """The holdings the ranking works against, or nothing."""
    if book is None:
        return ""
    lines = [f"- {p.ticker}: {p.quantity:g} units" + (f" at {p.average_price:,.0f}" if p.average_price else "")
             for p in book.positions]
    cash = f"Cash: {book.cash:,.0f} {book.currency or ''}".strip() if book.cash is not None else ""
    return "**Current holdings**\n" + "\n".join(lines + ([cash] if cash else [])) + "\n"


def held_codes(book) -> list[str]:
    """The listings held (stock codes, not futures), in the book's order."""
    from tradingagents.dataflows.errors import NoMarketDataError
    from tradingagents.dataflows.vendors.tcbs import vn_symbol

    codes = []
    for p in (book.positions if book is not None else []):
        try:
            code, kind = vn_symbol(p.ticker)
        except NoMarketDataError:
            continue
        if kind == "stock" and p.quantity and code not in codes:
            codes.append(code)
    return codes


def _news(symbol: str, as_of: str) -> str:
    from tradingagents.dataflows.router import route_to_vendor

    start = (date.fromisoformat(as_of) - timedelta(days=7)).isoformat()
    try:
        text = str(route_to_vendor("get_news", f"{symbol}.VN", start, as_of))
    except Exception as exc:  # noqa: BLE001 — a card without news is still a card
        return f"(news unavailable: {type(exc).__name__})"
    return text[:_NEWS_CHARS]


_RECALL_CHARS = 2500
_MARKET_QUERY = ("VN30 market stance, share of capital in stocks and in cash, tranches and their triggers, VN-Index "
                 "trend, breadth, foreign flows, macro view. Nhận định thị trường, tỷ trọng giải ngân, tiền mặt, các "
                 "đợt mua, xu hướng VN-Index, độ rộng, khối ngoại, vĩ mô")


def _memory_entries(config: dict) -> list[dict]:
    """The memory log's entries (decisions, their outcomes and lessons), or none."""
    from tradingagents.memory import TradingMemoryLog

    try:
        return TradingMemoryLog(config).load_entries()
    except Exception as exc:  # noqa: BLE001 — earlier calls are context, not a requirement
        logger.warning("Reading the memory log failed: %s", exc)
        return []


def _prior_calls(symbol: str, as_of: str, config: dict, entries: list[dict] | None = None) -> str:
    """The listing's latest calls before ``as_of``, each with its outcome and lesson once settled."""
    from tradingagents.memory.docgraph import DocgraphMemory

    try:
        return DocgraphMemory({**config, "docgraph_track_record": 2}).track_record(
            f"{symbol}.VN", as_of, log_entries=entries, as_of=as_of)
    except Exception:  # noqa: BLE001 — earlier calls are context, not a requirement
        return ""


def _recall(ticker: str, as_of: str, config: dict, entries: list[dict] | None = None, query: str | None = None) -> str:
    """Passages of earlier analyses of ``ticker`` (or rankings of a basket) from DocGraph, dated
    before ``as_of``; empty when DocGraph is off or cannot be read."""
    from tradingagents.memory.docgraph import DocgraphMemory

    memory = DocgraphMemory(config)
    if not memory.enabled:
        return ""
    try:
        return memory.recall(ticker, as_of, query=query, log_entries=entries, as_of=as_of)[:_RECALL_CHARS]
    except Exception as exc:  # noqa: BLE001 — a server that is down never stops a ranking
        logger.warning("DocGraph recall for %s failed: %s", ticker, exc)
        return ""


def sector_table(rows: list[dict]) -> str:
    """The screen's numbers by sector: listings, mean 20/60-day return, foreign flow, P/E, profit growth."""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(sector(row["symbol"]), []).append(row)

    def mean(group, key):
        values = [r[key] for r in group if r.get(key) is not None]
        return sum(values) / len(values) if values else None

    def pct(v):
        return "n/a" if v is None else f"{v * 100:+.1f}%"

    lines = ["| Sector | Listings | 20d | 60d | Foreign net | P/E | Profit YoY |", "|---|---|---|---|---|---|---|"]
    for name, group in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        pe = mean(group, "pe")
        lines.append(f"| {name} | {', '.join(r['symbol'] for r in group)} | {pct(mean(group, 'ret_20d'))} | "
                     f"{pct(mean(group, 'ret_60d'))} | {pct(mean(group, 'foreign_net_ratio'))} | "
                     f"{'n/a' if pe is None else f'{pe:.1f}'} | {pct(mean(group, 'profit_growth_q'))} |")
    return "\n".join(lines)


def _macro_data(as_of: str) -> str:
    """Vietnam's macro series from the World Bank, and the week's news, as of the date."""
    from tradingagents.dataflows.router import route_to_vendor
    from tradingagents.dataflows.vendors import worldbank

    parts = []
    for alias in ("vn_gdp_growth", "vn_cpi", "vn_lending_rate", "vn_usd_vnd", "vn_private_credit"):
        try:
            parts.append(worldbank.get_macro_data(alias, as_of)[:800])
        except Exception as exc:  # noqa: BLE001
            parts.append(f"{alias}: unavailable ({type(exc).__name__})")
    try:
        parts.append(str(route_to_vendor("get_global_news", as_of, 7, 25))[:4000])
    except Exception as exc:  # noqa: BLE001
        parts.append(f"News unavailable ({type(exc).__name__})")
    return "\n\n".join(parts)


# --- tier 1: market context ---------------------------------------------------------------------

def market_context(llm, rows: list[dict], as_of: str) -> tuple[str, str]:
    """The macro and the sector reports, written once for the whole basket."""
    macro = _text(llm, f"""You are the Macro Analyst for a Vietnam equity committee ranking the VN30 as of {as_of}.
From the data below, write a short brief (under about 250 words) on what the market environment favours:
rates and credit, the dong, growth and inflation, foreign flows, and the news that matters for listed
companies. End with three bullets: which kinds of listings this environment favours, which it hurts, and
the one macro risk to watch in the next month.

{_macro_data(as_of)}

{NO_EXTERNAL_TOOLS}""" + get_language_instruction())
    sectors = _text(llm, f"""You are the Sector Analyst for the same committee, as of {as_of}.
The screen's numbers by sector (mean over each sector's listings in the basket):

{sector_table(rows)}

Macro brief:
{macro}

Write a short brief (under about 250 words): for each sector, where it stands (momentum, foreign flow,
valuation, profit growth) and whether the macro brief supports it. Name the two sectors with the best
setup and the two with the worst, with their numbers. Note how heavily the basket leans on one sector.

{NO_EXTERNAL_TOOLS}""" + get_language_instruction())
    return macro, sectors


# --- tier 1b: market stance ---------------------------------------------------------------------

INDICES = ("VNINDEX", "VN30")


def _index_bars(code: str, as_of: str):
    from tradingagents.dataflows.vendors import vnstock_source as vs

    start = (date.fromisoformat(as_of) - timedelta(days=420)).isoformat()
    bars = vs.fetch_bars(code, start, as_of, kind="index")
    return bars[bars["Date"] <= as_of] if not bars.empty else bars


def index_metrics(bars) -> dict:
    """An index's trend from its daily bars: the screen's returns and averages, the fall
    from its high of the past year, the 20-session volatility, annualised, and the
    levels of the averages and the high, for triggers to name."""
    if bars is None or bars.empty:
        return {}
    closes = bars["Close"].astype(float).reset_index(drop=True)
    out = screen.momentum_metrics(bars)
    out["high_1y"] = float(closes.iloc[-252:].max())
    out["drawdown"] = float(closes.iloc[-1] / out["high_1y"] - 1)
    out["ma50"] = float(closes.iloc[-50:].mean()) if len(closes) >= 50 else None
    out["ma200"] = float(closes.iloc[-200:].mean()) if len(closes) >= 200 else None
    daily = closes.pct_change().iloc[-20:].dropna()
    out["volatility_20d"] = float(daily.std() * 252 ** 0.5) if len(daily) >= 10 else None
    out["date"] = bars["Date"].iloc[-1].strftime("%Y-%m-%d")
    return out


def breadth(rows: list[dict]) -> dict:
    """The basket's breadth from the screen: the share of listings above their 50- and
    200-day averages and up over 20 sessions, the mean foreign net ratio and median RSI."""
    def share(key):
        known = [r[key] for r in rows if r.get(key) is not None]
        return sum(1 for v in known if v > 0) / len(known) if known else None

    flows = [r["foreign_net_ratio"] for r in rows if r.get("foreign_net_ratio") is not None]
    rsis = sorted(r["rsi"] for r in rows if r.get("rsi") is not None)
    return {"listings": len(rows), "above_ma50": share("above_ma50"), "above_ma200": share("above_ma200"),
            "up_20d": share("ret_20d"), "foreign_net": sum(flows) / len(flows) if flows else None,
            "median_rsi": rsis[len(rsis) // 2] if rsis else None}


def regime_table(indices: dict[str, dict], width: dict) -> str:
    """The numbers the strategist reads, as two small tables."""
    def pct(v):
        return "n/a" if v is None else f"{v * 100:+.1f}%"

    def num(v, d=0):
        return "n/a" if v is None else f"{v:,.{d}f}"

    lines = ["| Index | Close | 20d | 60d | MA50 | MA200 | 1y high | RSI | Vol 20d |",
             "|---|---|---|---|---|---|---|---|---|"]
    for code, m in indices.items():
        if not m:
            lines.append(f"| {code} | unavailable | | | | | | | |")
            continue
        vol = "n/a" if m["volatility_20d"] is None else f"{m['volatility_20d'] * 100:.0f}%"
        lines.append(f"| {code} ({m['date']}) | {num(m['last_close'], 2)} | {pct(m['ret_20d'])} | {pct(m['ret_60d'])} | "
                     f"{num(m['ma50'], 2)} ({pct(m['above_ma50'])}) | {num(m['ma200'], 2)} ({pct(m['above_ma200'])}) | "
                     f"{num(m['high_1y'], 2)} ({pct(m['drawdown'])}) | {num(m['rsi'])} | {vol} |")
    share = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"  # noqa: E731
    lines += ["", "In brackets: the close's distance from the average or the high."]
    lines += ["", f"Breadth of the basket ({width['listings']} listings): above MA50 {share(width['above_ma50'])}, "
                  f"above MA200 {share(width['above_ma200'])}, up over 20 sessions {share(width['up_20d'])}, "
                  f"mean foreign net {pct(width['foreign_net'])} of volume, median RSI {num(width['median_rsi'])}"]
    return "\n".join(lines)


def market_views(as_of: str, days: int = 3, config: dict | None = None) -> str:
    """Analysts' and experts' views on the Vietnamese market in the press over the last few days,
    and, with ``config``, the brokers' strategy and sector reports of the last month from the research notes."""
    from tradingagents import research
    from tradingagents.dataflows.vendors import vnnews

    start = (date.fromisoformat(as_of) - timedelta(days=days)).isoformat()
    parts = []
    try:
        parts.append(vnnews.market_commentary(start, as_of))
    except Exception as exc:  # noqa: BLE001 — the strategist reads the numbers without them
        logger.warning("Market commentary unavailable: %s", exc)
    if config is not None:
        try:
            reports = research.market_reports(config, as_of)
            parts.append(f"Brokers' strategy and sector reports:\n{reports}" if reports else "")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Research notes unreadable: %s", exc)
    return "\n\n".join(p for p in parts if p)


def strategist(llm, regime: str, context: str, book_text: str, history: str, as_of: str,
               recalled: str = "", views: str = "") -> MarketStance | None:
    """How much of the capital goes into stocks now, the tranches to add and the signal to cut."""
    prompt = f"""You are the Market Strategist of a Vietnam equity committee, as of {as_of}. Before any listing is
chosen, decide how much of the total capital belongs in VN30 stocks over the next one to three months, and how
much waits in cash (cash earns about the deposit rate).

Index trend and the basket's breadth:
{regime}

{context}
{book_text}
{history}
{('Passages of earlier rankings (their market view, the stance, the reasoning), for what was right and wrong:'
  + chr(10) + recalled + chr(10)) if recalled else ''}
{('Analysts and experts in the Vietnamese press over the last days (opinions: weigh them against the numbers '
  'above, and say where you disagree):' + chr(10) + views + chr(10)) if views else ''}
Rules:
- exposure_pct is what goes in now. A falling index (below its 200-day average, a deep fall from its high, weak
  breadth, foreign selling) argues for less now and the rest in tranches; a broad uptrend argues for more now.
- Each tranche has its own trigger, concrete enough to check from a close: a VN-Index level or zone (a pullback
  to buy, or a breakout to confirm), a breadth reading, a run of foreign buying. No tranche is "now".
- exposure_pct plus the tranches stays at or under 100.
- reduce_if names the signal that cuts the exposure, and the exposure it cuts to.
- Wherever a trigger (or reduce_if) is an index close, also fill its rule (index, above/below, level, closes in a
  row), and reduce_to_pct, so the plan can be checked every day without you. Wherever a trigger is a breadth or
  foreign-flow reading, fill its breadth_rules the same way (measure, above/below, level in percent, evenings). A zone to buy on a pullback is
  "below" its upper edge; a breakout is "above" the level.
- Where an earlier stance lost money by being in or missed a rise by waiting, say what is different now.
- Every claim in the rationale carries its number from above.

{NO_EXTERNAL_TOOLS}""" + get_language_instruction()
    return ask_model(llm, prompt, MarketStance, "Market Strategist")


def render_stance(stance: MarketStance) -> str:
    lines = [f"**Stance: {stance.stance}**: {stance.exposure_pct:g}% of the capital in stocks now, "
             f"{100 - stance.exposure_pct:g}% in cash" + (f"; up to {stance.target_pct:g}% on the tranches"
                                                          if stance.tranches else ""),
             "", stance.rationale]
    if stance.tranches:
        lines += ["", "| Tranche | Adds | Trigger |", "|---|---|---|"]
        lines += [f"| {i} | {t.pct:g}% | {t.trigger} |" for i, t in enumerate(stance.tranches, 1)]
    lines += ["", f"**Cut exposure if**: {stance.reduce_if}"]
    return "\n".join(lines)


# --- tier 2: cards --------------------------------------------------------------------------------

def card_prompt(row: dict, news: str, prior: str, context: str, as_of: str, brokers: str = "") -> str:
    symbol = row["symbol"]
    return f"""You are an equity analyst writing the first-look card for {symbol}.VN ({sector(symbol)}) in a ranking of
the VN30 as of {as_of}. Thirty listings compete for ten places: judge it against its peers, not alone.

Screen (scores are percentiles among the basket, 0-100; higher is better):
short {_pct(row.get('short'))}, long {_pct(row.get('long'))}, combined {_pct(row.get('combined'))}
{screen.reasons(row)}
{price_line(row)}

{context}
News of the past week:
{news or '(none)'}

{('Earlier calls on this listing (newest first):' + chr(10) + prior + chr(10)) if prior else ''}
{(brokers + chr(10)) if brokers else ''}
Give the verdict: candidate (it deserves one of the ten places), watch (close, but not now) or drop.
Conviction 1-5 says how sure you are. The thesis is one sentence; strengths and risks carry their numbers;
catalysts are events ahead. Use only the evidence above.

{NO_EXTERNAL_TOOLS}""" + get_language_instruction()


def _pct(value) -> str:
    return "n/a" if value is None else f"{value * 100:.0f}"


def price_line(row: dict) -> str:
    """The listing's price and its 50- and 200-day averages in VND, for entry zones and stops."""
    price, last = row.get("price_vnd"), row.get("last_close")
    if not price:
        return ""
    parts = [f"{price:,.0f}"]
    for key, label in (("above_ma50", "MA50"), ("above_ma200", "MA200")):
        if last and row.get(key) is not None:
            parts.append(f"{label} {last * 1000 / (1 + row[key]):,.0f}")     # VCI's bars are in thousand VND
    return "Price (VND): " + ", ".join(parts)


def broker_views(config: dict, symbol: str, as_of: str, row: dict | None = None) -> str:
    """The brokers' current calls on the listing from the research notes; empty when none."""
    from tradingagents import research

    try:
        return research.broker_views(config, symbol, as_of, (row or {}).get("price_vnd"))
    except Exception as exc:  # noqa: BLE001 — a card without the brokers is still a card
        logger.warning("Research notes for %s unreadable: %s", symbol, exc)
        return ""


def write_card(llm, row: dict, as_of: str, config: dict, context: str = "", entries: list[dict] | None = None) -> Card:
    """One listing's card; a model that fails leaves a watch card from the screen alone."""
    symbol = row["symbol"]
    card = ask_model(llm, card_prompt(row, _news(symbol, as_of), _prior_calls(symbol, as_of, config, entries), context,
                                      as_of, broker_views(config, symbol, as_of, row)),
                     Card, f"Card {symbol}")
    if card is None:
        return Card(symbol=symbol, verdict="watch", conviction=1, thesis="(no card: the model's answer was unreadable)",
                    strengths=[screen.reasons(row)], risks=[])
    return card.model_copy(update={"symbol": symbol})


def shortlist(rows: list[dict], cards: dict[str, Card], size: int) -> list[str]:
    """Candidates first, then the watch list, each by conviction and then the screen."""
    order = {"candidate": 0, "watch": 1, "drop": 2}

    def key(row):
        card = cards.get(row["symbol"])
        return (order[card.verdict] if card else 2, -(card.conviction if card else 0), -(row.get("combined") or 0))

    kept = [r for r in rows if cards.get(r["symbol"]) is None or cards[r["symbol"]].verdict != "drop"]
    return [r["symbol"] for r in sorted(kept, key=key)[:size]]


def render_card(card: Card, row: dict | None = None) -> str:
    lines = [f"**{card.symbol}** ({sector(card.symbol)}) | {card.verdict}, conviction {card.conviction}/5"
             + (f" | screen {_pct(row.get('combined'))}" if row else ""),
             f"- Thesis: {card.thesis}"]
    if card.strengths:
        lines.append("- Strengths: " + "; ".join(card.strengths))
    if card.risks:
        lines.append("- Risks: " + "; ".join(card.risks))
    if card.catalysts:
        lines.append("- Catalysts: " + "; ".join(card.catalysts))
    return "\n".join(lines)


# --- tier 3: dossiers ------------------------------------------------------------------------------

def dossier(symbol: str, as_of: str, config: dict, book=None, analysts=("market", "social", "news", "fundamentals")) -> dict:
    """The analysts and the bull/bear debate up to the Research Manager's plan; not logged as a decision."""
    from tradingagents.dataflows.config import run_config
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    graph = TradingAgentsGraph(list(analysts), config={**config, "graph_through": "research"})
    with run_config(graph.config):
        state = graph.graph.invoke(graph.create_run_state(f"{symbol}.VN", as_of, "stock", book),
                                   **graph.propagator.get_graph_args())
    plan = state.get("investment_plan") or ""
    return {"symbol": symbol, "rating": extract_rating(plan) or "n/a", "plan": plan}


# --- tier 4: committee ---------------------------------------------------------------------------

def _listing_block(symbol: str, row: dict | None, card: Card, brokers: str = "") -> str:
    price = price_line(row or {})
    return (render_card(card, row) + "\n- Screen: " + screen.reasons(row or {})
            + (f"\n- {price}" if price else "") + (f"\n- {brokers}" if brokers else ""))


def committee_brief(symbols: list[str], rows: dict[str, dict], cards: dict[str, Card], dossiers: dict[str, dict],
                    context: str, book_text: str, history: str, recalled: dict[str, str] | None = None,
                    held: list[str] | None = None, brokers: dict[str, str] | None = None) -> str:
    """Everything the committee and the CIO read about the shortlist: with ``recalled``, the
    passages of each listing's earlier full analyses (thesis, risks, targets, stops); with
    ``held``, the cards of the listings held that did not make the shortlist, so keeping or
    selling each is decided on its own numbers."""
    recalled, brokers = recalled or {}, brokers or {}
    parts = [context, book_text, history, "**Shortlist cards**"]
    for symbol in symbols:
        parts.append(_listing_block(symbol, rows.get(symbol), cards[symbol], brokers.get(symbol, "")))
        if symbol in dossiers:
            parts.append(f"- Research Manager ({dossiers[symbol]['rating']}): {dossiers[symbol]['plan'][:1500]}")
        elif recalled.get(symbol):
            parts.append(f"- Earlier analyses of {symbol} (DocGraph; check the thesis and levels against today's "
                         f"numbers):\n{recalled[symbol]}")
    outside = [s for s in held or [] if s not in symbols and s in cards]
    if outside:
        parts.append("**Holdings outside the shortlist** (held now; decide for each whether to keep, trim or sell, "
                     "from its card):")
        parts += [_listing_block(s, rows.get(s), cards[s], brokers.get(s, "")) for s in outside]
    return "\n\n".join(p for p in parts if p)


def committee(quick_llm, deep_llm, brief: str, top: int, max_sector_pct: float) -> dict[str, str]:
    """The ranking debate: two advocates, a portfolio critic, then a judge on the cut line."""
    rule = (f"Rank the best {top} for the next one to three months. Every claim carries its number from the brief. "
            "Where an earlier ranking's pick lost to the basket, say what is different before backing it again.")
    growth = _text(quick_llm, f"""You are the Growth Advocate on a committee choosing the {top} best listings of the shortlist.
Argue for the listings with the strongest profit growth and price momentum, and against those whose growth is
fading. Give your ordered top {top}, one line each, then the two strongest names you left out and why.
{rule}

{brief}

{NO_EXTERNAL_TOOLS}""" + get_language_instruction())
    value = _text(quick_llm, f"""You are the Value Advocate on the same committee.
Argue for the listings cheapest for their quality (P/E, P/B against ROE and growth), and against the expensive
ones whose price already counts on everything going right. Give your ordered top {top}, one line each, then the
two strongest names you left out and why. Answer the Growth Advocate where you disagree.
{rule}

Growth Advocate:
{growth}

{brief}

{NO_EXTERNAL_TOOLS}""" + get_language_instruction())
    critic = _text(deep_llm, f"""You are the Portfolio Critic. Attack both lists as a portfolio, not as names:
one sector above {max_sector_pct:.0f}% of the weight, names that would fall together for the same reason,
listings too illiquid for the size, overlap with what is already held, and any pick backed only by momentum
in a falling market or only by cheapness with no catalyst. Propose the swaps that fix it, each as "out X, in Y"
with the reason.

Growth Advocate:
{growth}

Value Advocate:
{value}

{brief}

{NO_EXTERNAL_TOOLS}""" + get_language_instruction())
    judge = _text(deep_llm, f"""You are the judge on the cut line. Take the names that at least one advocate puts in
the top {top} and another leaves out, and those the critic swaps. Compare them in pairs ("A or B?"), each
decided in two or three sentences on the evidence, and end with the names that belong in the top {top}.

Growth Advocate:
{growth}

Value Advocate:
{value}

Portfolio Critic:
{critic}

{brief}

{NO_EXTERNAL_TOOLS}""" + get_language_instruction())
    return {"Growth Advocate": growth, "Value Advocate": value, "Portfolio Critic": critic, "Cut-line Judge": judge}


# --- tier 5: CIO -------------------------------------------------------------------------------------

def cio(deep_llm, brief: str, debate: dict[str, str], top: int, max_sector_pct: float, as_of: str,
        stance: MarketStance | None = None):
    fit = ("" if stance is None else f"""- The Market Strategist puts {stance.exposure_pct:g}% of the capital in stocks now ({stance.stance}),
  up to {stance.target_pct:g}% on its tranches. Your weights split the stocks' part. Fit the picks to the stance
  (a defensive stance favours listings that fall less and pay their way; an aggressive one, the leaders), and say
  in the summary which picks are bought now and which wait for the tranches.
- Each pick's action against the current holdings: buy (new), add (held, buy more), hold (held, buy no more) or
  trim (held, sell down to its weight); a listing held but not picked is sold, say so in the summary.
- Each pick's buy_on: 0 when it is bought now, else the number of the tranche it waits for. The part put in
  now is split among the buy_on 0 picks by weight, and each tranche among the picks that wait for it.
""")
    prompt = f"""You are the Chief Investment Officer. Decide the ranking of the {top} best listings to own from
{as_of} for the next one to three months, from the committee's debate and the brief.

Rules:
- Exactly {top} picks, ranked; weights sum to 100. No sector above {max_sector_pct:.0f}% of the weight.
- Each pick: an entry zone and a stop close in VND, from the numbers in the brief, and one line on why it
  ranks above the next.
- Weigh the arguments on their merits; the debate's majority is not a reason. Where you overrule the judge,
  say so in the reason.
- Against the current holdings: say which to keep, add to or cut, inside the summary.
- Reserves: the next five in order, each with what would bring it in. Excluded: names an advocate backed that
  you cut, and why.
- Changes: what moved since the last ranking and why; "first ranking" when there is none.
{fit}
{chr(10).join(f'{name}:{chr(10)}{text}{chr(10)}' for name, text in debate.items())}
{brief}

{NO_EXTERNAL_TOOLS}""" + get_language_instruction()
    return ask_model(deep_llm, prompt, RankingDecision, "CIO")


_TRANCHE_WORD = re.compile(r"(?:tranche|đợt)\s*(\d+)", re.I)


def buy_on(pick: Pick | dict) -> int:
    """The tranche a pick waits for, 0 when it is bought now. A ranking written before picks
    carried it is read from the entry zone's words ("khi có tranche 1")."""
    data = pick.model_dump() if isinstance(pick, Pick) else pick
    if data.get("buy_on") is not None:
        return int(data["buy_on"])
    match = _TRANCHE_WORD.search(str(data.get("entry_zone", "")))
    return int(match.group(1)) if match else 0


_HOLD_WORDS = re.compile(r"không mua thêm|giữ nguyên|chỉ giữ|no more|do not add|hold only", re.I)
_TRIM_WORDS = re.compile(r"\b(?:giảm|cắt|bán bớt|bán phần|trim|cut)\b.{0,30}\b(?:về|xuống|to)\b", re.I)


def action(pick: Pick | dict) -> str:
    """What to do with the pick: buy, add, hold or trim. A ranking written before picks carried
    it is read from the entry zone's words ("Không mua thêm" is a hold)."""
    data = pick.model_dump() if isinstance(pick, Pick) else pick
    if data.get("action"):
        return data["action"]
    zone = str(data.get("entry_zone", ""))
    return "trim" if _TRIM_WORDS.search(zone) else "hold" if _HOLD_WORDS.search(zone) else "buy"


ACTION_VI = {"buy": "mua mới", "add": "mua thêm", "hold": "giữ, không mua thêm", "trim": "bán bớt về mức này"}


def allocate(picks: list, stance: MarketStance | None, met: set[int] | None = None) -> dict[str, float]:
    """Each pick's share of the total capital, in percent, once the tranches in ``met`` have
    triggered: the part put in now split by weight among the picks bought now, and each tranche
    met among the picks that wait for it, or, when none waits for it, among those already open.
    Without a stance the weights are the shares."""
    if stance is None:
        return {_symbol(p): _weight(p) for p in picks}
    met = met or set()
    out = {_symbol(p): 0.0 for p in picks}

    def spread(amount: float, among: list) -> None:
        total = sum(_weight(p) for p in among)
        for p in among:
            out[_symbol(p)] += amount * _weight(p) / total if total else 0.0

    spread(stance.exposure_pct, [p for p in picks if buy_on(p) == 0])
    for k in sorted(met):
        if 1 <= k <= len(stance.tranches):
            waiting = [p for p in picks if buy_on(p) == k]
            spread(stance.tranches[k - 1].pct, waiting or [p for p in picks if buy_on(p) == 0 or buy_on(p) in met])
    return out


def _symbol(p) -> str:
    return p.symbol if isinstance(p, Pick) else p["symbol"]


def _weight(p) -> float:
    return p.weight_pct if isinstance(p, Pick) else float(p["weight_pct"])


def render_decision(decision: RankingDecision, stance: MarketStance | None = None) -> str:
    picks = sorted(decision.picks, key=lambda p: p.rank)
    if stance is None:
        lines = [decision.summary, "", "| # | Symbol | Sector | Weight | Entry zone | Stop | Why |", "|---" * 7 + "|"]
    else:
        now = allocate(picks, stance)
        full = allocate(picks, stance, set(range(1, len(stance.tranches) + 1)))
        lines = [decision.summary, "", "| # | Symbol | Sector | Weight | Action | When | Of capital now | Full plan | "
                 "Entry zone | Stop | Why |", "|---" * 11 + "|"]
    for p in picks:
        extra = "" if stance is None else (f" {p.action} | {'now' if buy_on(p) == 0 else f'tranche {buy_on(p)}'} | "
                                           f"{now[p.symbol]:.1f}% | {full[p.symbol]:.1f}% |")
        lines.append(f"| {p.rank} | {p.symbol} | {sector(p.symbol)} | {p.weight_pct:g}% |{extra} {p.entry_zone} | "
                     f"{p.stop} | {p.reason} |")
    lines += ["", "**Reserves**"] + [f"- {n.symbol}: {n.reason}" for n in decision.reserves]
    lines += ["", "**Excluded**"] + [f"- {n.symbol}: {n.reason}" for n in decision.excluded]
    lines += ["", f"**Sector exposure**: {decision.sector_exposure}", "",
              f"**Changes since the last ranking**: {decision.changes}", "", f"**Risks**: {decision.risks}"]
    return "\n".join(lines)


# --- memory: earlier rankings and their outcomes ---------------------------------------------------

def rankings_dir(config: dict) -> Path:
    return Path(config["results_dir"]).expanduser() / "rankings"


def load_rankings(config: dict, basket: str) -> list[tuple[Path, dict]]:
    """The basket's rankings, oldest first: by the date ranked, then by when the file was written
    (a name's time is when the pass ended, so a pass that runs past midnight sorts first by name)."""
    out = []
    for path in sorted(rankings_dir(config).glob(f"{basket.upper()}_*.json")):
        try:
            out.append((path, json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError) as exc:
            logger.warning("Ranking %s unreadable: %s", path.name, exc)
    return sorted(out, key=lambda pr: (pr[1].get("as_of", ""), pr[0].stat().st_mtime))


def ranking_history(config: dict, basket: str, as_of: str, keep: int = 3) -> str:
    """The latest rankings made before ``as_of``, with outcomes and lessons known by then."""
    earlier = [r for _, r in load_rankings(config, basket) if r["as_of"] < as_of]
    if not earlier:
        return ""
    latest = {}
    for r in earlier:
        latest[r["as_of"]] = r      # the day's last ranking
    parts = []
    for day in sorted(latest, reverse=True)[:keep]:
        r = latest[day]
        picks = ", ".join(f"{p['rank']}. {p['symbol']} {p['weight_pct']:g}%" for p in r["picks"])
        stance = r.get("stance")
        if stance:
            picks += f"\nStance: {stance['stance']}, {stance['exposure_pct']:g}% in stocks"
        outcome = r.get("outcome")
        if outcome and outcome.get("exit_date", "9999") <= as_of:
            known = (f"after {HOLDING} sessions: picks {outcome['picks_return']:+.1%} weighted, "
                     f"basket {outcome['basket_return']:+.1%}, VN30 ETF {_signed(outcome.get('benchmark_return'))}; "
                     f"best {outcome['best']}, worst {outcome['worst']}")
            if outcome.get("capital_return") is not None:
                known += f"; on the whole capital, with the stance's cash, {outcome['capital_return']:+.1%}"
            lesson = f"\nLesson: {r['lesson']}" if r.get("lesson") else ""
        else:
            known, lesson = "outcome not yet known", ""
        parts.append(f"[{day} | {known}]\nPicks: {picks}{lesson}")
    return ("**Earlier rankings of this basket** (newest first). Check today's ranking against them: say what "
            "changed, and do not back again a pick that lost to the basket without new evidence:\n"
            + "\n\n".join(parts) + "\n")


def _signed(value) -> str:
    return "n/a" if value is None else f"{value:+.1%}"


def settle(config: dict, basket: str, quick_llm=None, today: str | None = None,
           load: Callable | None = None, benchmark: Callable | None = None) -> int:
    """Measure every ranking whose picks have traded ``HOLDING`` sessions; return how many were settled.

    The picks' weighted return from the first close after the ranking, the basket's mean over the
    same sessions, the VN30 ETF's, and (with ``quick_llm``) the lesson in two or three sentences.
    ``load`` and ``benchmark`` read the bars and the ETF's closes (``screen_backtest``'s by default).
    """
    import pandas as pd

    from tradingagents import screen_backtest as sb

    today = today or date.today().isoformat()
    # About HOLDING sessions in calendar days, with room for holidays.
    due = timedelta(days=HOLDING * 7 // 5 + 2)
    pending = [(p, r) for p, r in load_rankings(config, basket)
               if not r.get("outcome") and (date.fromisoformat(r["as_of"]) + due).isoformat() < today]
    if not pending:
        return 0
    start = min(r["as_of"] for _, r in pending)
    symbols = sorted({s for _, r in pending for s in r["basket"]})
    data = (load or sb.load_basket)(symbols, start, today)
    closes = (benchmark or sb.benchmark_closes)(start, today)
    settled = 0
    for path, r in pending:
        returns, exit_date, bench = {}, None, None
        for symbol in r["basket"]:
            bars = (data.get(symbol) or {}).get("bars")
            entry, ret = sb.forward_return(bars, r["as_of"], HOLDING)
            if ret is None:
                continue
            returns[symbol] = ret
            if bench is None:
                bench = sb.benchmark_return(closes, entry, bars, r["as_of"], HOLDING)
            if exit_date is None:
                after = bars[bars["Date"] > pd.Timestamp(r["as_of"])].reset_index(drop=True)
                exit_date = after.loc[HOLDING, "Date"].strftime("%Y-%m-%d")
        weights = {p["symbol"]: p["weight_pct"] for p in r["picks"] if p["symbol"] in returns}
        if not weights or len(returns) < len(r["basket"]) // 2:
            continue
        picked = {s: returns[s] for s in weights}
        r["outcome"] = {
            "exit_date": exit_date,
            "picks_return": sum(returns[s] * w for s, w in weights.items()) / sum(weights.values()),
            "basket_return": sum(returns.values()) / len(returns),
            "benchmark_return": bench,
            "beat_basket": sum(1 for v in picked.values() if v > sum(returns.values()) / len(returns)),
            "best": "{} {:+.1%}".format(*max(picked.items(), key=lambda kv: kv[1])),
            "worst": "{} {:+.1%}".format(*min(picked.items(), key=lambda kv: kv[1])),
            "returns": returns,
        }
        if r.get("stance"):
            # Cash is counted flat: the tranches' triggers are not replayed.
            r["outcome"]["capital_return"] = r["outcome"]["picks_return"] * r["stance"]["exposure_pct"] / 100
        if quick_llm is not None:
            r["lesson"] = _lesson(quick_llm, r)
        path.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        settled += 1
    return settled


def _stance_line(ranking: dict) -> str:
    stance, o = ranking.get("stance"), ranking["outcome"]
    if not stance:
        return ""
    return (f"The strategist held {stance['exposure_pct']:g}% in stocks ({stance['stance']}): "
            f"{_signed(o.get('capital_return'))} on the whole capital against {o['picks_return']:+.1%} fully invested.\n")


def _lesson(llm, ranking: dict) -> str:
    o = ranking["outcome"]
    lines = [f"{p['rank']}. {p['symbol']} ({sector(p['symbol'])}) {p['weight_pct']:g}%: "
             f"{_signed(o['returns'].get(p['symbol']))}" for p in ranking["picks"]]
    others = sorted(((s, v) for s, v in o["returns"].items() if s not in {p["symbol"] for p in ranking["picks"]}),
                    key=lambda kv: -kv[1])[:5]
    return _text(llm, f"""A committee ranked the {ranking['basket_name']} on {ranking['as_of']}. Over the next {HOLDING} sessions:
{chr(10).join(lines)}
Weighted picks {o['picks_return']:+.1%}, basket mean {o['basket_return']:+.1%}, VN30 ETF {_signed(o['benchmark_return'])}.
{_stance_line(ranking)}Best listings it left out: {', '.join(f'{s} {v:+.1%}' for s, v in others)}.
Its summary then: {ranking.get('summary', '')}

In two or three sentences, the lesson for the next ranking: what the committee's reasoning got right or wrong
(sector bets, momentum against value, the cut line, and how much it held in cash), stated so it can be applied.""" + get_language_instruction())


# --- watching the stance's triggers ---------------------------------------------------------------

HANOI = timezone(timedelta(hours=7))


def hanoi_now() -> datetime:
    return datetime.now(HANOI)


def session_open(day: str, now: datetime | None = None) -> bool:
    """Whether ``day``'s session has begun and its close is not final yet (09:00 to 15:00, Hanoi)."""
    now = now or hanoi_now()
    return day == now.date().isoformat() and 9 <= now.hour < 15


def session_closed(day: str, now: datetime | None = None) -> bool:
    """Whether ``day``'s close is final: an earlier day, or that day from 15:00."""
    now = now or hanoi_now()
    today = now.date().isoformat()
    return day < today or (day == today and now.hour >= 15)


def closed_bars(bars, day: str, now: datetime | None = None):
    """The bars whose close is final: without ``day``'s, which is a live price until 15:00."""
    if bars is None or bars.empty or session_closed(day, now):
        return bars
    import pandas as pd

    return bars[bars["Date"] < pd.Timestamp(day)]


def first_hit(bars, after: str, rule: PriceRule) -> str | None:
    """The close after ``after`` that completes the rule's run of closes, as a date; None while it has not."""
    import pandas as pd

    if bars is None or bars.empty:
        return None
    run = 0
    for day, close in zip(bars["Date"], bars["Close"], strict=True):
        if day <= pd.Timestamp(after):
            continue
        meets = close >= rule.level if rule.direction == "above" else close <= rule.level
        run = run + 1 if meets else 0
        if run >= rule.sessions:
            return day.strftime("%Y-%m-%d")
    return None


@dataclass
class Trigger:
    label: str                   # "1", "2"... for a tranche, "cut" for reduce_if
    change: str                  # "+20%" or "-> 10%"
    trigger: str
    rule: PriceRule | None
    hit: str | None = None       # the date the rule was met
    last_close: float | None = None
    breadth_rules: list[BreadthRule] = field(default_factory=list)
    breadth_now: dict | None = None   # the latest evening's breadth reading, when there is one

    @property
    def checkable(self) -> bool:
        return self.rule is not None or bool(self.breadth_rules)

    @property
    def distance(self) -> float | None:
        """How far the index's last close is from the level, as a fraction of the close."""
        return None if self.rule is None or not self.last_close else self.rule.level / self.last_close - 1


@dataclass
class Watch:
    basket: str
    ranked_on: str
    today: str
    stance: MarketStance
    triggers: list[Trigger]
    exposure_pct: float          # the plan's exposure today, after the triggers met so far
    picks: list[dict] = field(default_factory=list)
    holdings: dict[str, float] = field(default_factory=dict)   # each pick's share of the capital today


def journal_dir(config: dict, basket: str) -> Path:
    """Where the evening and morning records of a basket's plan are kept, one file a day."""
    return Path(config["results_dir"]).expanduser() / "journal" / basket.upper()


def breadth_history(config: dict, basket: str) -> list[tuple[str, dict]]:
    """``(date, breadth)`` of every evening recorded for the basket, oldest first."""
    out = []
    for path in sorted(journal_dir(config, basket).glob("*.json")):
        try:
            evening = json.loads(path.read_text(encoding="utf-8")).get("evening") or {}
        except (OSError, ValueError) as exc:
            logger.warning("Journal %s unreadable: %s", path.name, exc)
            continue
        if evening.get("breadth"):
            out.append((path.stem, evening["breadth"]))
    return out


def first_breadth_hit(history: list[tuple[str, dict]], after: str, rules: list[BreadthRule]) -> str | None:
    """The evening after ``after`` on which every rule has held for its run of evenings."""
    runs = [0] * len(rules)
    for day, reading in history:
        if day <= after:
            continue
        runs = [run + 1 if rule.meets(reading) else 0 for run, rule in zip(runs, rules, strict=True)]
        if all(run >= rule.sessions for run, rule in zip(runs, rules, strict=True)):
            return day
    return None


def watch(config: dict, basket: str, today: str | None = None, index_bars: Callable | None = None,
          breadth: list[tuple[str, dict]] | None = None) -> Watch | None:
    """The latest ranking's stance checked against the index closes since, and against the
    evenings' breadth readings (``breadth``, the journal's by default): which tranches have
    triggered, whether the cut has, and the exposure the plan calls for today.
    None when there is no ranking, or the latest was made without a stance."""
    today = today or date.today().isoformat()
    ranked = [r for _, r in load_rankings(config, basket) if r["as_of"] <= today]
    if not ranked or not ranked[-1].get("stance"):
        return None                  # an older plan is not today's when the latest ranking had none
    latest = ranked[-1]
    stance = MarketStance.model_validate(latest["stance"])
    triggers = [Trigger(str(i), f"+{t.pct:g}%", t.trigger, t.rule, breadth_rules=list(t.breadth_rules))
                for i, t in enumerate(stance.tranches, 1)]
    triggers.append(Trigger("cut", "" if stance.reduce_to_pct is None else f"-> {stance.reduce_to_pct:g}%",
                            stance.reduce_if, stance.reduce_rule))
    bars = {}
    for code in sorted({t.rule.index for t in triggers if t.rule}):
        try:
            bars[code] = (index_bars or _index_bars)(code, today)
        except Exception as exc:  # noqa: BLE001 — its triggers stay unchecked
            logger.warning("Index %s unavailable: %s", code, exc)
    history = [(d, b) for d, b in (breadth_history(config, basket) if breadth is None else breadth) if d <= today]
    for t in triggers:
        hits = []
        if t.rule:
            series = bars.get(t.rule.index)
            if series is not None and not series.empty:
                hits.append(first_hit(closed_bars(series, today), latest["as_of"], t.rule))
                t.last_close = float(series["Close"].iloc[-1])
            else:
                hits.append(None)
        if t.breadth_rules:
            hits.append(first_breadth_hit(history, latest["as_of"], t.breadth_rules))
            t.breadth_now = history[-1][1] if history else None
        # Every condition of a trigger must have held; it triggers on the last of them.
        t.hit = max(hits) if hits and all(hits) else None
    exposure = stance.exposure_pct
    for t in sorted((t for t in triggers if t.hit), key=lambda t: t.hit):
        if t.label == "cut":
            exposure = exposure if stance.reduce_to_pct is None else min(exposure, stance.reduce_to_pct)
        else:
            exposure = min(100.0, exposure + stance.tranches[int(t.label) - 1].pct)
    met = {int(t.label) for t in triggers if t.hit and t.label != "cut"}
    holdings = allocate(latest["picks"], stance, met)
    held = sum(holdings.values())
    if held > exposure and held:   # the cut scales every holding down
        holdings = {k: v * exposure / held for k, v in holdings.items()}
    return Watch(basket.upper(), latest["as_of"], today, stance, triggers, exposure,
                 sorted(latest["picks"], key=lambda p: p["rank"]), holdings)


# --- the plan against the account -----------------------------------------------------------------

LOT = 100                    # HOSE's board lot; 1-99 shares trade on the odd-lot board
_MIN_ORDER_PCT = 0.5         # a gap under this share of the capital is left alone

_VND = re.compile(r"\d{1,3}(?:[.,]\d{3})+|\d{4,}")


def vnd_levels(text: str) -> list[float]:
    """The VND prices written in ``text`` ("21.600-22.000", "20,700"), in order; index
    points and percentages (under 1,000) are not prices."""
    values = [float(re.sub(r"[.,]", "", m)) for m in _VND.findall(str(text or ""))]
    return [v for v in values if v >= 1000]


def last_price(code: str) -> float | None:
    """The listing's price in VND: TCBS's last match when signed in, else vnstock's last close."""
    from tradingagents.dataflows.vendors import tcbs, vnstock_source as vs

    if tcbs.signed_in():
        try:
            price = tcbs._number(tcbs.fetch_quote(code)[0].get("matchPrice"))
            if price:
                return float(price)
        except Exception as exc:  # noqa: BLE001 — vnstock answers instead
            logger.warning("TCBS quote for %s unavailable: %s", code, exc)
    start = (date.today() - timedelta(days=20)).isoformat()
    bars = vs.fetch_bars(code, start, date.today().isoformat())
    return float(bars["Close"].iloc[-1]) * 1000 if not bars.empty else None


@dataclass
class Order:
    symbol: str
    plan: str                    # the pick's action and when, or "not in the plan"
    held: float                  # shares held
    price: float | None
    held_pct: float
    target_pct: float
    side: str                    # "buy", "sell" or "" for none
    shares: int = 0              # round lots
    odd: int = 0                 # odd-lot shares besides
    notes: list[str] = field(default_factory=list)

    @property
    def value(self) -> float:
        return (self.shares + self.odd) * (self.price or 0)


@dataclass
class Rebalance:
    capital: float               # cash plus the listed positions at their prices
    cash: float
    orders: list[Order]
    unpriced: list[str] = field(default_factory=list)

    @property
    def buys(self) -> float:
        return sum(o.value for o in self.orders if o.side == "buy")

    @property
    def sells(self) -> float:
        return sum(o.value for o in self.orders if o.side == "sell")


def rebalance(w: Watch, book, price: Callable[[str], float | None] | None = None) -> Rebalance:
    """The orders that bring the account to the plan's holdings today: each pick to its share
    of the capital, a listing held that the plan does not name sold, a pick waiting for its
    tranche left as it is. Shares are rounded to lots of 100, the rest shown as odd lots;
    a gap under half a percent of the capital is left alone. Each order notes whether the price
    is in the pick's entry zone and whether it has closed under its stop."""
    price = price or last_price
    picks = {p["symbol"]: p for p in w.picks}
    held = {p.ticker.upper().removesuffix(".VN"): p.quantity for p in book.positions if p.quantity}
    symbols = list(picks) + sorted(s for s in held if s not in picks)
    prices, unpriced = {}, []
    for symbol in symbols:
        try:
            prices[symbol] = price(symbol)
        except Exception as exc:  # noqa: BLE001 — one listing unpriced does not stop the rest
            logger.warning("No price for %s: %s", symbol, exc)
            prices[symbol] = None
        if not prices[symbol]:
            unpriced.append(symbol)
    cash = float(book.cash or 0)
    capital = cash + sum(q * prices[s] for s, q in held.items() if prices.get(s))
    met = {int(t.label) for t in w.triggers if t.hit and t.label != "cut"}
    orders = []
    for symbol in symbols:
        p, px, qty = picks.get(symbol), prices[symbol], held.get(symbol, 0.0)
        held_pct = qty * px / capital * 100 if px and capital else 0.0
        if p is None:
            plan, target = "not in the plan: sell", 0.0
        else:
            k = buy_on(p)
            plan = f"{action(p)}, " + ("now" if k == 0 else f"tranche {k}" + (" (met)" if k in met else " (waiting)"))
            target = w.holdings.get(symbol, 0.0)
        order = Order(symbol, plan, qty, px, held_pct, target, "")
        if px is None:
            order.notes.append("no price")
            orders.append(order)
            continue
        waiting = p is not None and buy_on(p) not in met and buy_on(p) != 0
        gap = (target - held_pct) * capital / 100
        if waiting and qty:
            order.notes.append("held; its tranche has not triggered, so it is left as it is")
        elif abs(gap) >= capital * _MIN_ORDER_PCT / 100:
            n = int(abs(gap) // px)
            if gap < 0:
                n = min(n, int(qty)) if target else int(qty)      # a full exit sells everything
            order.side = "buy" if gap > 0 else "sell"
            order.shares, order.odd = n // LOT * LOT, n % LOT
            if p is not None and action(p) in ("hold", "trim") and gap > 0:
                # A hold or a trim is about shares already held: under its share, nothing is bought.
                order.side, order.shares, order.odd = "", 0, 0
                order.notes.append(f"{action(p)}: under its share, but the plan buys no more")
        if p is not None:
            # A level far from the price is not this listing's (an index level, say).
            zone, stop = ([v for v in vnd_levels(p.get(key)) if px / 2 <= v <= px * 2] for key in ("entry_zone", "stop"))
            if stop and px < stop[0]:
                order.notes.append(f"under its stop {stop[0]:,.0f}")
            if order.side == "buy" and len(zone) >= 2:
                low, high = min(zone[:2]), max(zone[:2])
                order.notes.append("in the entry zone" if low <= px <= high
                                   else f"{'above' if px > high else 'below'} the entry zone {low:,.0f}-{high:,.0f}")
        orders.append(order)
    return Rebalance(capital, cash, orders, unpriced)


# --- the pass ----------------------------------------------------------------------------------------

@dataclass
class Ranking:
    basket: str
    as_of: str
    decision: RankingDecision | None
    cards: dict[str, Card]
    shortlist: list[str]
    report_path: Path | None = None
    html_path: Path | None = None
    json_path: Path | None = None
    debate: dict[str, str] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    stance: MarketStance | None = None
    regime: str = ""


def run(basket: str = "VN30", as_of: str | None = None, top: int = 10, size: int = 15, deep: int = 0,
        context: bool = True, book=None, config: dict | None = None, max_sector_pct: float = MAX_SECTOR_PCT,
        progress: Callable[[str], None] | None = None, stance: bool = True,
        index_bars: Callable | None = None) -> Ranking:
    """Rank the basket as of ``as_of`` (today by default) and write the report."""
    from tradingagents.dataflows.config import set_config
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.llm_clients import create_tier_client

    config = config or DEFAULT_CONFIG
    set_config(config)
    as_of = as_of or date.today().isoformat()
    say = progress or (lambda _msg: None)
    quick = create_tier_client(config, "quick").get_llm()
    deep_llm = create_tier_client(config, "deep").get_llm()

    say("Settling earlier rankings")
    try:
        settle(config, basket, quick, today=as_of)
    except Exception as exc:  # noqa: BLE001 — an unsettled ranking stays pending
        logger.warning("Settling earlier rankings failed: %s", exc)

    say(f"Screening {basket.upper()}")
    rows = screen.run_screen(basket, as_of=as_of)
    by_symbol = {r["symbol"]: r for r in rows}

    macro = sectors = ""
    if context:
        say("Macro and sector analysts")
        macro, sectors = market_context(quick, rows, as_of)
    context_text = "\n\n".join(p for p in (f"**Macro brief**\n{macro}" if macro else "",
                                           f"**Sector brief**\n{sectors}" if sectors else "") if p)

    cards: dict[str, Card] = {}
    failures: list[str] = []
    history = ranking_history(config, basket, as_of)
    entries = _memory_entries(config)

    market_stance, regime = None, ""
    if stance:
        say("Market strategist")
        indices = {}
        for code in INDICES:
            try:
                indices[code] = index_metrics((index_bars or _index_bars)(code, as_of))
            except Exception as exc:  # noqa: BLE001 — the strategist reads the breadth alone
                indices[code] = {}
                failures.append(f"index {code}: {exc}")
        regime = regime_table(indices, breadth(rows))
        try:
            from tradingagents import global_markets

            world = global_markets.table(global_markets.snapshot(as_of))
        except Exception as exc:  # noqa: BLE001 — the strategist reads Vietnam's numbers alone
            world = ""
            logger.warning("World markets unavailable: %s", exc)
        if world:
            regime += "\n\nThe world's markets at their last close before the day:\n" + world
        market_stance = strategist(deep_llm, regime, context_text, _book_text(book), history, as_of,
                                   _recall(basket.upper(), as_of, config, query=_MARKET_QUERY),
                                   market_views(as_of, config=config))
        if market_stance is None:
            failures.append("market stance: the strategist's answer was unreadable")

    def one(row):
        say(f"Card {row['symbol']}")
        return write_card(quick, row, as_of, config, context_text, entries)

    with ThreadPoolExecutor(_CARD_WORKERS) as pool:
        for row, result in zip(rows, pool.map(_guard(one, failures), rows), strict=True):
            if result is not None:
                cards[row["symbol"]] = result
    chosen = [s for s in shortlist(rows, cards, size) if s in cards]

    # A listing held outside the basket gets its numbers and its card like the basket's.
    held = held_codes(book)
    extra_rows = []
    for code in (c for c in held if c not in by_symbol):
        say(f"Card {code} (held)")
        try:
            row = {**screen.listing_metrics(code, as_of=as_of), "symbol": code}
            by_symbol[code] = row
            extra_rows.append(row)
            cards[code] = write_card(quick, row, as_of, config, context_text, entries)
        except Exception as exc:  # noqa: BLE001 — the committee still sees it in the holdings
            failures.append(f"card {code} (held): {exc}")

    dossiers = {}
    for symbol in chosen[:deep]:
        say(f"Deep research {symbol}")
        try:
            dossiers[symbol] = dossier(symbol, as_of, config, book)
        except Exception as exc:  # noqa: BLE001 — the committee reads the card instead
            failures.append(f"dossier {symbol}: {exc}")

    # A dossier's run read its own recall; the rest of the shortlist reads theirs here.
    say("Recalling earlier analyses")
    with ThreadPoolExecutor(_CARD_WORKERS) as pool:
        recalled = dict(zip(chosen, pool.map(lambda s: "" if s in dossiers else _recall(f"{s}.VN", as_of, config, entries),
                                             chosen), strict=True))
    brokers = {s: broker_views(config, s, as_of, by_symbol.get(s)) for s in list(chosen) + held}
    stance_text = f"**Market stance**\n{render_stance(market_stance)}" if market_stance else ""
    brief = committee_brief(chosen, by_symbol, cards, dossiers, "\n\n".join(p for p in (context_text, stance_text) if p),
                            _book_text(book), history, recalled, held, brokers)
    say("Committee debate")
    debate = committee(quick, deep_llm, brief, top, max_sector_pct)
    say("CIO decision")
    decision = cio(deep_llm, brief, debate, top, max_sector_pct, as_of, market_stance)

    result = Ranking(basket.upper(), as_of, decision, cards, chosen, debate=debate, failures=failures,
                     stance=market_stance, regime=regime)
    result.report_path, result.html_path = write_report(result, rows + extra_rows, macro, sectors, dossiers, config)
    if decision is not None:
        result.json_path = _write_json(result, rows, config)
    return result


def _guard(fn, failures: list[str]):
    def wrapped(row):
        try:
            return fn(row)
        except Exception as exc:  # noqa: BLE001 — one listing's failure does not end the ranking
            failures.append(f"card {row['symbol']}: {exc}")
            return None
    return wrapped


# --- outputs ---------------------------------------------------------------------------------------

def report_parts(result: Ranking, rows: list[dict], macro: str, sectors: str, dossiers: dict) -> list:
    """The report's sections in reading order, the decision first, as ``reporting`` lays them out:
    ``(heading, folder, [(agent, filename, text)])``."""
    by_symbol = {r["symbol"]: r for r in rows}
    decision = (render_decision(result.decision, result.stance) if result.decision
                else "(the CIO's answer was unreadable)")
    if result.failures:
        decision += "\n\n**Not completed**: " + "; ".join(result.failures)[:500]
    cards = [c for c in (result.cards.get(r["symbol"]) for r in rows) if c is not None]
    table = ["| Symbol | Sector | Verdict | Conviction | Screen | Thesis |", "|---|---|---|---|---|---|"]
    table += [f"| {c.symbol} | {sector(c.symbol)} | {c.verdict} | {c.conviction}/5 | "
              f"{_pct(by_symbol.get(c.symbol, {}).get('combined'))} | {c.thesis} |" for c in cards]
    parts = [
        ("I. Chief Investment Officer Decision", "1_decision",
         ([("Market Strategist", "stance.md", (render_stance(result.stance) if result.stance
                                               else "(the strategist's answer was unreadable)")
            + "\n\n**Index trend and breadth**\n\n" + result.regime)] if result.regime else [])
         + [("CIO", "cio.md", decision)]),
        ("II. Ranking Committee", "2_committee",
         [(name, f"{name.lower().replace(' ', '_')}.md", text) for name, text in result.debate.items()]),
        ("III. Listing Cards", "3_cards",
         [("All listings", "cards.md", "\n".join(table) + "\n\n" + "\n\n".join(
             render_card(c, by_symbol.get(c.symbol)) for c in cards))]),
    ]
    if dossiers:
        parts.append(("IV. Deep Research", "4_research",
                      [(f"{s} ({d['rating']})", f"{s}.md", d["plan"]) for s, d in dossiers.items()]))
    if macro or sectors:
        parts.append((f"{'V' if dossiers else 'IV'}. Market Context", "5_context",
                      [("Macro Analyst", "macro.md", macro), ("Sector Analyst", "sector.md", sectors),
                       ("Numbers by sector", "sectors.md", sector_table(rows))]))
    return parts


def write_report(result: Ranking, rows: list[dict], macro: str, sectors: str, dossiers: dict,
                 config: dict) -> tuple[Path | None, Path | None]:
    """The ranking as markdown in ``final_reports_dir`` (<BASKET>_<date>_<time>.md, for the watcher)
    and as an HTML page under ``results_dir/reports``, for reading. Returns (markdown, page)."""
    from tradingagents.report_html import render_report

    generated = datetime.now()
    parts = report_parts(result, rows, macro, sectors, dossiers)
    md_path = None
    if config.get("final_reports_dir"):
        head = [f"# Basket Ranking Report: {result.basket}", "", f"- Analysis date: {result.as_of}",
                f"- Generated: {generated.strftime('%Y-%m-%d %H:%M:%S')}",
                f"- Shortlist: {', '.join(result.shortlist)}"]
        sections = ["## " + heading + "\n\n" + "\n\n".join(f"### {agent}\n{text}" for agent, _f, text in written)
                    for heading, _folder, written in parts]
        dest = Path(config["final_reports_dir"]).expanduser()
        dest.mkdir(parents=True, exist_ok=True)
        candidate = dest / f"{result.basket}_{generated.strftime('%Y-%m-%d_%H-%M-%S')}.md"
        if not candidate.exists():
            candidate.write_text("\n".join(head) + "\n\n" + "\n\n".join(sections) + "\n", encoding="utf-8")
            md_path = candidate
    page_dir = Path(config["results_dir"]).expanduser() / "reports" / f"{result.basket}_{generated.strftime('%Y%m%d_%H%M%S')}"
    page_dir.mkdir(parents=True, exist_ok=True)
    page = page_dir / "complete_report.html"
    page.write_text(render_report(result.basket, {"trade_date": result.as_of}, None, parts), encoding="utf-8")
    return md_path, page


def _write_json(result: Ranking, rows: list[dict], config: dict) -> Path:
    directory = rankings_dir(config)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{result.basket}_{result.as_of}_{datetime.now().strftime('%H%M%S')}.json"
    body = {
        "basket_name": result.basket, "as_of": result.as_of, "basket": [r["symbol"] for r in rows],
        "shortlist": result.shortlist, "summary": result.decision.summary,
        "picks": [p.model_dump() for p in sorted(result.decision.picks, key=lambda p: p.rank)],
        "reserves": [n.symbol for n in result.decision.reserves],
    }
    if result.stance is not None:
        body["stance"] = {**result.stance.model_dump(), "target_pct": result.stance.target_pct}
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
