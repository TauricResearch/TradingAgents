"""Rank a basket: which listings of the VN30 are the best to own now, and why.

The pipeline for one listing answers "should I hold it?". A ranking answers a
different question, "of thirty, which ten deserve the money, and why is the
tenth better than the eleventh?", so the listings are made to compete:

0. **Screen**: the numbers-only pass (``screen.run_screen``), free.
1. **Market context**, once for the basket: a macro analyst (rates, credit,
   currency, growth, the day's news) and a sector analyst (where each sector
   stands, from the screen's numbers by sector).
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
   reserves, the cuts, sector exposure, and what changed since the last ranking.

Each ranking is written to ``final_reports_dir`` as ``<BASKET>_<date>_<time>.md``
(the DocGraph watcher indexes it), as an HTML page under ``results_dir/reports`` for
reading, and kept as JSON under ``results_dir/rankings``.
Once 20 sessions have traded, ``settle`` measures the picks against the VN30 ETF
and the basket, asks for the lesson, and the next ranking reads both. Only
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
from datetime import date, datetime, timedelta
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
    entry_zone: str = Field(description="Price zone to buy in, in VND, e.g. 22,000-22,800")
    stop: str = Field(description="The close that ends the thesis, in VND")
    reason: str = Field(description="One line: why it is here and above the next one")


class Note(BaseModel):
    symbol: str
    reason: str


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


def _news(symbol: str, as_of: str) -> str:
    from tradingagents.dataflows.router import route_to_vendor

    start = (date.fromisoformat(as_of) - timedelta(days=7)).isoformat()
    try:
        text = str(route_to_vendor("get_news", f"{symbol}.VN", start, as_of))
    except Exception as exc:  # noqa: BLE001 — a card without news is still a card
        return f"(news unavailable: {type(exc).__name__})"
    return text[:_NEWS_CHARS]


def _prior_calls(symbol: str, as_of: str, config: dict) -> str:
    from tradingagents.memory.docgraph import DocgraphMemory

    try:
        return DocgraphMemory({**config, "docgraph_track_record": 2}).track_record(f"{symbol}.VN", as_of)
    except Exception:  # noqa: BLE001 — earlier calls are context, not a requirement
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


# --- tier 2: cards --------------------------------------------------------------------------------

def card_prompt(row: dict, news: str, prior: str, context: str, as_of: str) -> str:
    symbol = row["symbol"]
    return f"""You are an equity analyst writing the first-look card for {symbol}.VN ({sector(symbol)}) in a ranking of
the VN30 as of {as_of}. Thirty listings compete for ten places: judge it against its peers, not alone.

Screen (scores are percentiles among the basket, 0-100; higher is better):
short {_pct(row.get('short'))}, long {_pct(row.get('long'))}, combined {_pct(row.get('combined'))}
{screen.reasons(row)}

{context}
News of the past week:
{news or '(none)'}

{('Earlier calls on this listing (newest first):' + chr(10) + prior + chr(10)) if prior else ''}
Give the verdict: candidate (it deserves one of the ten places), watch (close, but not now) or drop.
Conviction 1-5 says how sure you are. The thesis is one sentence; strengths and risks carry their numbers;
catalysts are events ahead. Use only the evidence above.

{NO_EXTERNAL_TOOLS}""" + get_language_instruction()


def _pct(value) -> str:
    return "n/a" if value is None else f"{value * 100:.0f}"


def write_card(llm, row: dict, as_of: str, config: dict, context: str = "") -> Card:
    """One listing's card; a model that fails leaves a watch card from the screen alone."""
    symbol = row["symbol"]
    card = ask_model(llm, card_prompt(row, _news(symbol, as_of), _prior_calls(symbol, as_of, config), context, as_of),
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

def committee_brief(symbols: list[str], rows: dict[str, dict], cards: dict[str, Card], dossiers: dict[str, dict],
                    context: str, book_text: str, history: str) -> str:
    """Everything the committee and the CIO read about the shortlist."""
    parts = [context, book_text, history, "**Shortlist cards**"]
    for symbol in symbols:
        parts.append(render_card(cards[symbol], rows.get(symbol)) + "\n- Screen: " + screen.reasons(rows.get(symbol, {})))
        if symbol in dossiers:
            parts.append(f"- Research Manager ({dossiers[symbol]['rating']}): {dossiers[symbol]['plan'][:1500]}")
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

def cio(deep_llm, brief: str, debate: dict[str, str], top: int, max_sector_pct: float, as_of: str):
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

{chr(10).join(f'{name}:{chr(10)}{text}{chr(10)}' for name, text in debate.items())}
{brief}

{NO_EXTERNAL_TOOLS}""" + get_language_instruction()
    return ask_model(deep_llm, prompt, RankingDecision, "CIO")


def render_decision(decision: RankingDecision) -> str:
    lines = [decision.summary, "", "| # | Symbol | Sector | Weight | Entry zone | Stop | Why |",
             "|---|---|---|---|---|---|---|"]
    for p in sorted(decision.picks, key=lambda p: p.rank):
        lines.append(f"| {p.rank} | {p.symbol} | {sector(p.symbol)} | {p.weight_pct:g}% | {p.entry_zone} | "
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
    out = []
    for path in sorted(rankings_dir(config).glob(f"{basket.upper()}_*.json")):
        try:
            out.append((path, json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError) as exc:
            logger.warning("Ranking %s unreadable: %s", path.name, exc)
    return out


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
        outcome = r.get("outcome")
        if outcome and outcome.get("exit_date", "9999") <= as_of:
            known = (f"after {HOLDING} sessions: picks {outcome['picks_return']:+.1%} weighted, "
                     f"basket {outcome['basket_return']:+.1%}, VN30 ETF {_signed(outcome.get('benchmark_return'))}; "
                     f"best {outcome['best']}, worst {outcome['worst']}")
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
        if quick_llm is not None:
            r["lesson"] = _lesson(quick_llm, r)
        path.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        settled += 1
    return settled


def _lesson(llm, ranking: dict) -> str:
    o = ranking["outcome"]
    lines = [f"{p['rank']}. {p['symbol']} ({sector(p['symbol'])}) {p['weight_pct']:g}%: "
             f"{_signed(o['returns'].get(p['symbol']))}" for p in ranking["picks"]]
    others = sorted(((s, v) for s, v in o["returns"].items() if s not in {p["symbol"] for p in ranking["picks"]}),
                    key=lambda kv: -kv[1])[:5]
    return _text(llm, f"""A committee ranked the {ranking['basket_name']} on {ranking['as_of']}. Over the next {HOLDING} sessions:
{chr(10).join(lines)}
Weighted picks {o['picks_return']:+.1%}, basket mean {o['basket_return']:+.1%}, VN30 ETF {_signed(o['benchmark_return'])}.
Best listings it left out: {', '.join(f'{s} {v:+.1%}' for s, v in others)}.
Its summary then: {ranking.get('summary', '')}

In two or three sentences, the lesson for the next ranking: what the committee's reasoning got right or wrong
(sector bets, momentum against value, the cut line), stated so it can be applied.""" + get_language_instruction())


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


def run(basket: str = "VN30", as_of: str | None = None, top: int = 10, size: int = 15, deep: int = 0,
        context: bool = True, book=None, config: dict | None = None, max_sector_pct: float = MAX_SECTOR_PCT,
        progress: Callable[[str], None] | None = None) -> Ranking:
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

    def one(row):
        say(f"Card {row['symbol']}")
        return write_card(quick, row, as_of, config, context_text)

    with ThreadPoolExecutor(_CARD_WORKERS) as pool:
        for row, result in zip(rows, pool.map(_guard(one, failures), rows), strict=True):
            if result is not None:
                cards[row["symbol"]] = result
    chosen = [s for s in shortlist(rows, cards, size) if s in cards]

    dossiers = {}
    for symbol in chosen[:deep]:
        say(f"Deep research {symbol}")
        try:
            dossiers[symbol] = dossier(symbol, as_of, config, book)
        except Exception as exc:  # noqa: BLE001 — the committee reads the card instead
            failures.append(f"dossier {symbol}: {exc}")

    brief = committee_brief(chosen, by_symbol, cards, dossiers, context_text, _book_text(book),
                            ranking_history(config, basket, as_of))
    say("Committee debate")
    debate = committee(quick, deep_llm, brief, top, max_sector_pct)
    say("CIO decision")
    decision = cio(deep_llm, brief, debate, top, max_sector_pct, as_of)

    result = Ranking(basket.upper(), as_of, decision, cards, chosen, debate=debate, failures=failures)
    result.report_path, result.html_path = write_report(result, rows, macro, sectors, dossiers, config)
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
    decision = render_decision(result.decision) if result.decision else "(the CIO's answer was unreadable)"
    if result.failures:
        decision += "\n\n**Not completed**: " + "; ".join(result.failures)[:500]
    cards = [c for c in (result.cards.get(r["symbol"]) for r in rows) if c is not None]
    table = ["| Symbol | Sector | Verdict | Conviction | Screen | Thesis |", "|---|---|---|---|---|---|"]
    table += [f"| {c.symbol} | {sector(c.symbol)} | {c.verdict} | {c.conviction}/5 | "
              f"{_pct(by_symbol.get(c.symbol, {}).get('combined'))} | {c.thesis} |" for c in cards]
    parts = [
        ("I. Chief Investment Officer Decision", "1_decision", [("CIO", "cio.md", decision)]),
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
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
