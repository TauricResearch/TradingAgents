"""A cheap first pass over a basket, before the agents look at anything.

The agents analyse one listing at a time and cost a model run each; a basket of
thirty is better narrowed first with numbers alone. For every listing this
reads a year of daily bars, two years of quarterly statements and the listing's
share count, and scores two things:

- **short**: momentum and participation over weeks: 20- and 60-day returns,
  price against its 50- and 200-day averages, RSI (a middle band scores best,
  an overbought one is penalised), volume against its 60-day norm, and the
  day's net foreign buying when TCBS serves the quote.
- **long**: value and quality over quarters: P/E and P/B (cheaper is better),
  return on equity, and the growth of parent-shareholder profit and revenue
  (the latest quarter on a year earlier, and the trailing four quarters on
  the four before).

Each factor is a percentile rank inside the basket, so a score says where a
listing stands among its peers, not in absolute terms; ``combined`` averages
the two horizons. Prices and statements come from vnstock (the Community tier
is enough), the day's quote from TCBS when signed in. The pass is cached per
day under the data cache, and the table it produces is meant to pick the few
listings worth a full run (``tradingagents screen VN30 --deep 3``).
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from tradingagents import tracing
from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.errors import VendorError
from tradingagents.dataflows.files import replace_file

logger = logging.getLogger(__name__)

BASKETS = ("VN30",)
# vnstock's Community tier allows 60 requests a minute; a listing takes three
# (bars, income statement, balance sheet), so a basket of thirty takes a little
# over a minute and a half at this pace. A throttled listing is read again once.
PACE_SECONDS = 3.2
RETRY_SECONDS = 20
MIN_FACTORS = {"short": 4, "long": 3}     # fewer known factors give no score for that horizon
PROFIT_ROWS = ("Profit After Tax for Shareholders of Parent Company", "Net Profit After Tax",
               "Lợi nhuận sau thuế của cổ đông công ty mẹ", "LỢI NHUẬN SAU THUẾ THU NHẬP DOANH NGHIỆP")
PROFIT_IDS = ("IS_PROFIT_AFTER_TAX_FOR_SHAREHOLDERS_OF_PARENT_COMPANY", "IS_NET_PROFIT_AFTER_TAX")
REVENUE_ROWS = ("Net Revenue", "Revenue", "Net Interest Income",
                "Doanh thu thuần về bán hàng và cung cấp dịch vụ", "DOANH THU BÁN HÀNG VÀ CUNG CẤP DỊCH VỤ",
                "Thu nhập lãi thuần")
REVENUE_IDS = ("IS_NET_REVENUE", "IS_REVENUE", "IS_NET_INTEREST_INCOME", "IS_TOTAL_OPERATING_INCOME")
EQUITY_ROWS = ("Owners Equity", "Equity", "VỐN CHỦ SỞ HỮU", "Vốn chủ sở hữu")
EQUITY_IDS = ("BS_OWNERS_EQUITY", "BS_EQUITY")
# Factor -> (horizon, higher is better). RSI is scored by its own curve below.
FACTORS = {
    "ret_20d": ("short", True), "ret_60d": ("short", True), "above_ma50": ("short", True),
    "above_ma200": ("short", True), "rsi_band": ("short", True), "volume_ratio": ("short", True),
    "foreign_net_ratio": ("short", True),
    "pe": ("long", False), "pb": ("long", False), "roe": ("long", True),
    "profit_growth_q": ("long", True), "profit_growth_ttm": ("long", True), "revenue_growth_q": ("long", True),
}


# --- the universe ---------------------------------------------------------------------------

def universe(basket: str = "VN30") -> list[str]:
    """The basket's listings, from TCBS when signed in (with the day's quote), else vnstock."""
    key = basket.strip().upper()
    if key not in BASKETS:
        raise ValueError(f"Unknown basket {basket!r}; one of {', '.join(BASKETS)}")
    from tradingagents.dataflows.vendors import tcbs

    if tcbs.signed_in():
        try:
            return [row["symbol"] for row in tcbs.list_symbols(key)]
        except VendorError as exc:
            logger.warning("TCBS could not list %s: %s", key, exc)
    raise VendorError(f"TCBS is not signed in; the basket listing for {key} needs a TCBS session")


def day_quotes(basket: str) -> dict[str, dict]:
    """TCBS's quote per symbol (price in VND, volume, foreign buy and sell, listed shares),
    or {} without a sign-in."""
    from tradingagents.dataflows.vendors import tcbs

    if not tcbs.signed_in():
        return {}
    try:
        body = tcbs._get(tcbs.QUOTES_PATH, {"index": tcbs.BASKETS[basket.upper()]})
    except VendorError as exc:
        logger.warning("TCBS quotes for %s unavailable: %s", basket, exc)
        return {}
    quotes = {}
    for row in (body.get("data") if isinstance(body, dict) else None) or []:
        if isinstance(row, dict) and row.get("symbol"):
            quotes[str(row["symbol"]).upper()] = {
                "price": tcbs._number(row.get("matchPrice")), "volume": tcbs._number(row.get("totalVol")),
                "foreign_buy": tcbs._number(row.get("buyForeignQtty")), "foreign_sell": tcbs._number(row.get("sellForeignQtty")),
            }
    # The listed share count, for market capitalisation, from TCBS's own quota.
    for code, quote in quotes.items():
        try:
            info = tcbs.fetch_security(code).get("securitiesInfo") or {}
            quote["shares"] = tcbs._number(info.get("listingQtty"))
        except VendorError as exc:
            logger.warning("TCBS listing for %s unavailable: %s", code, exc)
            quote["shares"] = None
    return quotes


# --- one listing's numbers -------------------------------------------------------------------

def _rsi(closes: pd.Series, period: int = 14) -> float | None:
    if len(closes) <= period:
        return None
    delta = closes.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    last_gain, last_loss = float(gain.iloc[-1]), float(loss.iloc[-1])
    if last_loss == 0:
        return 100.0
    return 100 - 100 / (1 + last_gain / last_loss)


def rsi_band(rsi: float | None) -> float | None:
    """How an RSI reads for accumulation: best from 45 to 65 (a trend with room), weaker
    when oversold, and penalised above 75, where a buy chases."""
    if rsi is None:
        return None
    if 45 <= rsi <= 65:
        return 1.0
    if rsi < 45:
        return max(0.0, (rsi - 20) / 25)
    if rsi <= 75:
        return 1.0 - (rsi - 65) / 10 * 0.5
    return max(0.0, 0.5 - (rsi - 75) / 25)


def momentum_metrics(bars: pd.DataFrame) -> dict:
    """From daily bars with ``Date`` and ``Close``/``Volume`` (any unit): returns, averages,
    RSI band and the volume ratio; None where the history is too short."""
    closes = bars["Close"].astype(float).reset_index(drop=True)
    volume = bars["Volume"].astype(float).reset_index(drop=True) if "Volume" in bars else pd.Series(dtype=float)
    n = len(closes)
    last = float(closes.iloc[-1]) if n else None

    def ret(days):
        return (last / float(closes.iloc[-1 - days]) - 1) if n > days and closes.iloc[-1 - days] else None

    def above(days):
        return (last / float(closes.iloc[-days:].mean()) - 1) if n >= days else None

    vol_ratio = None
    if len(volume) >= 60 and volume.iloc[-60:].mean():
        vol_ratio = float(volume.iloc[-5:].mean() / volume.iloc[-60:].mean())
    rsi = _rsi(closes)
    return {"last_close": last, "ret_20d": ret(20), "ret_60d": ret(60), "above_ma50": above(50),
            "above_ma200": above(200), "rsi": rsi, "rsi_band": rsi_band(rsi), "volume_ratio": vol_ratio}


def _series(statement: pd.DataFrame, names: tuple[str, ...], ids: tuple[str, ...] = ()) -> dict[str, float]:
    """``{period: value}`` for the first match the statement carries, latest first.
    Tries ``id`` column first (stable across languages), then ``name``."""
    if statement is None or statement.empty or not {"period", "name", "value"} <= set(statement.columns):
        return {}
    if ids and "id" in statement.columns:
        for row_id in ids:
            rows = statement[statement["id"] == row_id].dropna(subset=["value"])
            if not rows.empty:
                series = {str(p): float(v) for p, v in zip(rows["period"], rows["value"], strict=True)}
                return dict(sorted(series.items(), reverse=True))
    for name in names:
        rows = statement[statement["name"] == name].dropna(subset=["value"])
        if not rows.empty:
            series = {str(p): float(v) for p, v in zip(rows["period"], rows["value"], strict=True)}
            return dict(sorted(series.items(), reverse=True))
    return {}


def _growth(series: dict[str, float], span: int) -> float | None:
    """Growth of the latest ``span`` periods' sum on the ``span`` before (``span`` 1: the
    latest quarter on the same quarter a year earlier)."""
    values = list(series.values())
    if span == 1:
        if len(values) < 5 or not values[4]:
            return None
        base = values[4]
    else:
        if len(values) < 2 * span:
            return None
        base = sum(values[span:2 * span])
    if base <= 0:
        return None
    return sum(values[:span]) / base - 1


def _filed_by(statement: pd.DataFrame, as_of: str | None) -> pd.DataFrame:
    """The statement's rows for the periods filed by ``as_of`` (Circular 96/2020's deadlines,
    as the vnstock vendor applies them); every row when ``as_of`` is None."""
    if as_of is None or statement is None or statement.empty or "period" not in statement.columns:
        return statement
    from tradingagents.dataflows.vendors.vnstock_source import _periods_known_by

    known = set(_periods_known_by(statement["period"].astype(str).unique(), as_of))
    return statement[statement["period"].astype(str).isin(known)]


def fundamental_metrics(income: pd.DataFrame, balance: pd.DataFrame, shares: float | None, price_vnd: float | None,
                        as_of: str | None = None) -> dict:
    """Value and growth from quarterly statements (vnstock's long format), the share count
    and the price in VND: P/E and P/B on trailing figures, ROE, and growth. With ``as_of``,
    only the periods filed by then count, so a dated pass sees what that day could."""
    income, balance = _filed_by(income, as_of), _filed_by(balance, as_of)
    profit = _series(income, PROFIT_ROWS, PROFIT_IDS)
    revenue = _series(income, REVENUE_ROWS, REVENUE_IDS)
    equity = _series(balance, EQUITY_ROWS, EQUITY_IDS)
    ttm = sum(list(profit.values())[:4]) if len(profit) >= 4 else None
    latest_equity = next(iter(equity.values()), None)
    market_cap = shares * price_vnd if shares and price_vnd else None
    return {
        "market_cap": market_cap,
        "pe": (market_cap / ttm) if market_cap and ttm and ttm > 0 else None,
        "pb": (market_cap / latest_equity) if market_cap and latest_equity and latest_equity > 0 else None,
        "roe": (ttm / latest_equity) if ttm is not None and latest_equity and latest_equity > 0 else None,
        "profit_growth_q": _growth(profit, 1), "profit_growth_ttm": _growth(profit, 4),
        "revenue_growth_q": _growth(revenue, 1), "latest_period": next(iter(profit), None),
    }


def _statements_cache_path(code: str) -> Path:
    return Path(get_config()["data_cache_dir"]) / "statements" / f"{code.upper()}.json"


def _expected_quarter(as_of: str) -> str:
    """The latest quarter whose filing deadline has passed by *as_of* (Circular 96/2020:
    Q1 by 30 Apr, Q2 by 30 Jul, Q3 by 30 Oct, Q4 by 28 Feb next year)."""
    d = pd.Timestamp(as_of)
    deadlines = [(1, 30, 4), (2, 30, 7), (3, 30, 10)]
    for q, day, month in reversed(deadlines):
        if d >= pd.Timestamp(year=d.year, month=month, day=day):
            return f"{d.year}-Q{q}"
    if d >= pd.Timestamp(year=d.year, month=2, day=28):
        return f"{d.year - 1}-Q4"
    # before 28 Feb → previous year Q3 is the latest available
    return f"{d.year - 1}-Q3"


def _load_statements(code: str, as_of: str) -> tuple[pd.DataFrame | None, pd.DataFrame | None, list[str]]:
    """Income statement and balance sheet for *code*, cached on disk until a newer
    quarter's filing deadline passes."""
    cache = _statements_cache_path(code)
    expected_q = _expected_quarter(as_of)
    if cache.is_file():
        try:
            blob = json.loads(cache.read_text(encoding="utf-8"))
            if blob.get("quarter", "") >= expected_q:
                income = pd.DataFrame(blob["income"]) if blob.get("income") else None
                balance = pd.DataFrame(blob["balance"]) if blob.get("balance") else None
                return income, balance, []
        except (OSError, ValueError, KeyError):
            pass

    from tradingagents.dataflows.vendors import vnstock_source as vs
    notes: list[str] = []
    try:
        vn = vs._vnstock()
        equity = vn.Fundamental(source="fhsc").equity(code)
        income = vs._call(f"{code} income", lambda: equity.income_statement(period="quarter", format="long"))
        balance = vs._call(f"{code} balance", lambda: equity.balance_sheet(period="quarter", format="long"))
    except (VendorError, KeyError, ValueError, TypeError) as exc:
        notes.append(f"statements: {exc}")
        return None, None, notes

    latest_q = ""
    for df in (income, balance):
        if df is not None and not df.empty and "period" in df.columns:
            periods = sorted(df["period"].astype(str).unique(), reverse=True)
            if periods and periods[0] > latest_q:
                latest_q = periods[0]

    blob = {
        "quarter": latest_q,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "income": income.to_dict(orient="list") if income is not None else None,
        "balance": balance.to_dict(orient="list") if balance is not None else None,
    }
    os.makedirs(cache.parent, exist_ok=True)
    replace_file(cache, lambda temp: Path(temp).write_text(json.dumps(blob, default=str), encoding="utf-8"))
    return income, balance, notes


def load_listing(code: str, start: str, end: str, shares: float | None = None) -> dict:
    """Everything a listing's scores are computed from, read once: its daily bars over
    ``[start, end]``, its quarterly income statement and balance sheet (cached until
    a newer quarter's filing deadline passes), and its share count."""
    from tradingagents.dataflows.vendors import vnstock_source as vs

    data: dict = {"symbol": code, "bars": None, "income": None, "balance": None, "shares": shares, "notes": []}
    try:
        bars = vs.fetch_bars(code, start, end)
        if bars.empty:
            raise VendorError("no bars")
        data["bars"] = bars
    except (VendorError, KeyError, ValueError) as exc:
        data["notes"].append(f"prices: {exc}")

    income, balance, notes = _load_statements(code, end)
    data["income"] = income
    data["balance"] = balance
    data["notes"].extend(notes)

    if data["shares"] is None:
        from tradingagents.dataflows.vendors import tcbs
        try:
            info = tcbs.fetch_security(code).get("securitiesInfo") or {}
            data["shares"] = tcbs._number(info.get("listingQtty"))
        except VendorError as exc:
            logger.warning("TCBS listing for %s unavailable: %s", code, exc)
    return data


def metrics_as_of(data: dict, as_of: str, quote: dict | None = None) -> dict:
    """A listing's factors as of a date, from what ``load_listing`` read: bars up to the
    date, statements filed by it, and the day's quote only when the date is today."""
    out: dict = {"symbol": data["symbol"], "notes": list(data.get("notes", []))}
    bars = data.get("bars")
    if bars is not None:
        bars = bars[bars["Date"] <= pd.Timestamp(as_of)]
        if bars.empty:
            out["notes"].append(f"prices: no bar on or before {as_of}")
        else:
            out.update(momentum_metrics(bars))
            out["price_vnd"] = out["last_close"] * 1000 if out["last_close"] else None   # VCI quotes in thousand VND
    quote = quote or {}
    if quote.get("price"):
        out["price_vnd"] = quote["price"]
    buy, sell, volume = quote.get("foreign_buy"), quote.get("foreign_sell"), quote.get("volume")
    out["foreign_net_ratio"] = ((buy or 0) - (sell or 0)) / volume if volume and (buy is not None or sell is not None) else None
    if data.get("income") is not None:
        out.update(fundamental_metrics(data["income"], data.get("balance"), data.get("shares"), out.get("price_vnd"), as_of))
    return out


@tracing.tool("listing_metrics")
def listing_metrics(code: str, quote: dict | None = None, as_of: str | None = None) -> dict:
    """Every number the scorer reads for one listing as of a date (today by default);
    a missing source leaves its factors None and is named in ``notes``."""
    as_of = as_of or date.today().isoformat()
    start = (pd.Timestamp(as_of) - pd.DateOffset(days=400)).strftime("%Y-%m-%d")
    quote = quote or {}
    return metrics_as_of(load_listing(code, start, as_of, quote.get("shares")), as_of, quote)


def _throttled(row: dict) -> bool:
    """Whether a listing's notes say vnstock refused for the moment (quota), not for the tier."""
    return any("tier" in note or "rate" in note.lower() or "quota" in note.lower() for note in row.get("notes", []))


# --- scoring ---------------------------------------------------------------------------------

def _ranks(values: list[float | None], higher_is_better: bool) -> list[float | None]:
    """Percentile rank of each value among the non-missing ones, 1 the best."""
    present = sorted(v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v)))
    if len(present) < 2:
        return [None if v is None else 0.5 for v in values]
    out = []
    for v in values:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            out.append(None)
            continue
        below = sum(1 for p in present if p < v)
        equal = sum(1 for p in present if p == v)
        rank = (below + 0.5 * equal) / len(present)
        out.append(rank if higher_is_better else 1 - rank)
    return out


def score(rows: list[dict]) -> list[dict]:
    """Each listing's ``short``, ``long`` and ``combined`` scores (0 to 1, a percentile among
    peers), with the factor ranks under ``ranks``; rows sorted by ``combined`` descending."""
    rank_table = {name: _ranks([r.get(name) for r in rows], better) for name, (_, better) in FACTORS.items()}
    scored = []
    for index, row in enumerate(rows):
        ranks = {name: rank_table[name][index] for name in FACTORS}
        per_horizon = {}
        for horizon in ("short", "long"):
            values = [ranks[name] for name, (h, _) in FACTORS.items() if h == horizon and ranks[name] is not None]
            # A score from one or two factors would rank a listing on noise; it is withheld.
            per_horizon[horizon] = sum(values) / len(values) if len(values) >= MIN_FACTORS[horizon] else None
        known = [v for v in per_horizon.values() if v is not None]
        scored.append({**row, "ranks": ranks, "short": per_horizon["short"], "long": per_horizon["long"],
                       "combined": sum(known) / len(known) if known else None})
    return sorted(scored, key=lambda r: (r["combined"] is None, -(r["combined"] or 0)))


def reasons(row: dict) -> str:
    """A few words on why a listing scores as it does."""
    parts = []
    pct = lambda v: f"{v * 100:+.1f}%"  # noqa: E731
    if row.get("ret_20d") is not None:
        parts.append(f"20d {pct(row['ret_20d'])}")
    if row.get("ret_60d") is not None:
        parts.append(f"60d {pct(row['ret_60d'])}")
    if row.get("above_ma50") is not None:
        parts.append(f"{'above' if row['above_ma50'] >= 0 else 'below'} MA50 {pct(row['above_ma50'])}")
    if row.get("rsi") is not None:
        parts.append(f"RSI {row['rsi']:.0f}")
    if row.get("volume_ratio") is not None:
        parts.append(f"vol {row['volume_ratio']:.1f}x")
    if row.get("foreign_net_ratio") is not None:
        parts.append(f"foreign net {pct(row['foreign_net_ratio'])} of vol")
    if row.get("pe") is not None:
        parts.append(f"P/E {row['pe']:.1f}")
    if row.get("pb") is not None:
        parts.append(f"P/B {row['pb']:.2f}")
    if row.get("roe") is not None:
        parts.append(f"ROE {row['roe'] * 100:.1f}%")
    if row.get("profit_growth_q") is not None:
        parts.append(f"profit YoY {pct(row['profit_growth_q'])}")
    if row.get("profit_growth_ttm") is not None:
        parts.append(f"TTM {pct(row['profit_growth_ttm'])}")
    if row.get("short") is None and row.get("long") is None:
        parts.insert(0, "no score: too few factors")
    if row.get("notes"):
        parts.append("missing: " + "; ".join(row["notes"])[:80])
    return ", ".join(parts)


# --- the pass ----------------------------------------------------------------------------------

def _cache_path(basket: str, as_of: str) -> Path:
    return Path(get_config()["data_cache_dir"]) / f"screen-{basket.upper()}-{as_of}.json"


@tracing.tool("screen")
def run_screen(basket: str = "VN30", as_of: str | None = None, refresh: bool = False,
               progress=None) -> list[dict]:
    """Score the basket as of ``as_of`` (today by default); cached per day. ``progress``
    is called with each symbol as it is read."""
    as_of = as_of or date.today().isoformat()
    cache = _cache_path(basket, as_of)
    if cache.is_file() and not refresh:
        try:
            rows = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(rows, list) and rows:
                return score(rows)
        except (OSError, ValueError):
            pass
    symbols = universe(basket)
    quotes = day_quotes(basket) if as_of == date.today().isoformat() else {}
    rows = []
    for index, code in enumerate(symbols):
        if progress:
            progress(code)
        row = listing_metrics(code, quotes.get(code), as_of)
        if _throttled(row):
            time.sleep(RETRY_SECONDS)
            row = listing_metrics(code, quotes.get(code), as_of)
        rows.append(row)
        if index < len(symbols) - 1:
            time.sleep(PACE_SECONDS)
    for row in rows:
        row["as_of"] = as_of
        row["read_at"] = datetime.now().isoformat(timespec="seconds")
    os.makedirs(cache.parent, exist_ok=True)
    replace_file(cache, lambda temp: Path(temp).write_text(json.dumps(rows, default=str), encoding="utf-8"))
    return score(rows)
