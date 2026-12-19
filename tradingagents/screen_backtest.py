"""Does the screen pick listings that go on to beat the basket? A test with no model.

For every date in a grid, the basket is scored as that day could have scored it
(bars up to the day, statements filed by then, no day quote), the top ``n`` by
each horizon are taken, and their returns over the next 20 and 60 sessions are
measured against the VN30 ETF and against the basket's own average. Entry is
the first close after the date, as the agents' decisions settle. A pass over
two years reads each listing once (its bars for the whole span and its latest
eight quarters), so it costs a minute and a half of vnstock's quota, not more.

The summary says, per horizon and holding window, the picks' mean return, mean
alpha against the ETF, the share of dates on which they beat the basket's
average, and the same for the bottom ``n``, so a horizon that only sorts noise
shows no spread between its top and bottom.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import pandas as pd

from tradingagents import screen
from tradingagents.backtest import iter_grid
from tradingagents.dataflows.errors import VendorError

logger = logging.getLogger(__name__)

HOLDINGS = (20, 60)             # sessions after entry
HORIZONS = ("short", "long", "combined")
BENCHMARK = "E1VFVN30.VN"       # the VN30 through its ETF on Yahoo


@dataclass
class Pick:
    date: str
    horizon: str
    rank: int
    symbol: str
    score: float
    entry_date: str | None = None
    returns: dict = field(default_factory=dict)      # holding -> raw return
    alphas: dict = field(default_factory=dict)       # holding -> return minus the ETF's


@dataclass
class Cell:
    """What one horizon's top or bottom ``n`` did over one holding window."""
    count: int
    mean_return: float
    mean_alpha: float
    beat_basket_rate: float


@dataclass
class ScreenBacktest:
    basket: str
    start: str
    end: str
    every: int
    top: int
    dates: list[str]
    picks: list[Pick]
    bottoms: list[Pick]
    cells: dict[tuple[str, str, int], Cell]          # (horizon, "top"|"bottom", holding) -> Cell
    basket_mean: dict[int, float]                    # holding -> the basket's mean return over the dates
    notes: list[str]


# --- data --------------------------------------------------------------------------------------

def load_basket(symbols: list[str], start: str, end: str, pace: float = screen.PACE_SECONDS,
                progress=None, refresh: bool = False) -> dict[str, dict]:
    """Every listing read once over the span (bars from 400 days before ``start`` for the
    averages, to 120 days after ``end`` for the forward returns); kept for the day under
    the data cache, so a second pass over the same span costs nothing."""
    import pickle
    from pathlib import Path

    from tradingagents.dataflows.config import get_config

    bars_start = (pd.Timestamp(start) - pd.DateOffset(days=400)).strftime("%Y-%m-%d")
    bars_end = min(pd.Timestamp(end) + pd.DateOffset(days=120), pd.Timestamp.today()).strftime("%Y-%m-%d")
    cache = Path(get_config()["data_cache_dir"]) / f"screen-history-{len(symbols)}-{bars_start}-{bars_end}.pkl"
    if cache.is_file() and not refresh:
        try:
            loaded = pickle.loads(cache.read_bytes())
            if isinstance(loaded, dict) and set(loaded) == set(symbols):
                return loaded
        except Exception as exc:  # noqa: BLE001 — a bad cache is read again
            logger.warning("Screen history cache unreadable: %s", exc)
    shares = _share_counts(symbols)
    data = {}
    for index, code in enumerate(symbols):
        if progress:
            progress(code)
        data[code] = screen.load_listing(code, bars_start, bars_end, shares.get(code))
        if screen._throttled(data[code]):
            time.sleep(screen.RETRY_SECONDS)
            data[code] = screen.load_listing(code, bars_start, bars_end, shares.get(code))
        if index < len(symbols) - 1:
            time.sleep(pace)
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(pickle.dumps(data))
    except OSError as exc:
        logger.warning("Screen history not cached: %s", exc)
    return data


def _share_counts(symbols: list[str]) -> dict[str, float | None]:
    """Listed share counts from TCBS when signed in, else nothing (vnstock then asks)."""
    from tradingagents.dataflows.vendors import tcbs

    if not tcbs.signed_in():
        return {}
    counts = {}
    for code in symbols:
        try:
            info = tcbs.fetch_security(code).get("securitiesInfo") or {}
            counts[code] = tcbs._number(info.get("listingQtty"))
        except VendorError:
            counts[code] = None
    return counts


def benchmark_closes(start: str, end: str) -> pd.Series:
    """The ETF's daily closes over the span, from Yahoo; empty when it cannot be read."""
    from tradingagents.memory.settlement import _by_day, get_closes

    try:
        until = (pd.Timestamp(end) + pd.DateOffset(days=125)).strftime("%Y-%m-%d")
        return _by_day(get_closes(BENCHMARK, start, until))
    except Exception as exc:  # noqa: BLE001 — the benchmark is a comparison, not a requirement
        logger.warning("Benchmark %s unavailable: %s", BENCHMARK, exc)
        return pd.Series(dtype=float)


# --- forward returns ---------------------------------------------------------------------------

def forward_return(bars: pd.DataFrame | None, date: str, holding: int) -> tuple[str | None, float | None]:
    """Entry date and the return from the first close after ``date`` to ``holding`` sessions later."""
    if bars is None or bars.empty:
        return None, None
    after = bars[bars["Date"] > pd.Timestamp(date)].reset_index(drop=True)
    if len(after) <= holding or not after.loc[0, "Close"]:
        return (after.loc[0, "Date"].strftime("%Y-%m-%d") if len(after) else None), None
    return after.loc[0, "Date"].strftime("%Y-%m-%d"), float(after.loc[holding, "Close"] / after.loc[0, "Close"] - 1)


def benchmark_return(closes: pd.Series, entry_date: str | None, bars: pd.DataFrame, date: str, holding: int) -> float | None:
    """The ETF's return over the same sessions as the listing's: valued at its last close by
    the listing's entry and exit dates."""
    if closes.empty or entry_date is None:
        return None
    after = bars[bars["Date"] > pd.Timestamp(date)].reset_index(drop=True)
    if len(after) <= holding:
        return None
    entry, exit_ = pd.Timestamp(entry_date), after.loc[holding, "Date"]
    if closes.index[0] > entry or closes.index[-1] < exit_:
        return None
    start, end = closes.asof(entry), closes.asof(exit_)
    return float(end / start - 1) if start else None


# --- the pass -----------------------------------------------------------------------------------

def run(basket: str = "VN30", start: str = "2025-01-01", end: str | None = None, every: int = 20, top: int = 5,
        data: dict[str, dict] | None = None, etf: pd.Series | None = None, progress=None) -> ScreenBacktest:
    """Score the basket at each grid date and measure what the top and bottom picks did."""
    end = end or (datetime.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    dates = iter_grid(start, end, every)
    symbols = screen.universe(basket) if data is None else list(data)
    data = data if data is not None else load_basket(symbols, start, end, progress=progress)
    etf = benchmark_closes(start, end) if etf is None else etf
    notes = []
    if etf.empty:
        notes.append(f"{BENCHMARK} unavailable: alphas are against the basket's mean instead")
    missing = [c for c, d in data.items() if d.get("bars") is None]
    if missing:
        notes.append("no prices: " + ", ".join(missing))

    picks, bottoms = [], []
    basket_returns: dict[int, list[float]] = {h: [] for h in HOLDINGS}
    basket_by_date: dict[int, dict[str, float]] = {h: {} for h in HOLDINGS}
    for date in dates:
        rows = screen.score([screen.metrics_as_of(data[c], date) for c in symbols])
        # The basket's own return over each window, for the beat rate.
        day_basket: dict[int, list[float]] = {h: [] for h in HOLDINGS}
        for code in symbols:
            for holding in HOLDINGS:
                _entry, ret = forward_return(data[code].get("bars"), date, holding)
                if ret is not None:
                    day_basket[holding].append(ret)
        for holding in HOLDINGS:
            if day_basket[holding]:
                basket_by_date[holding][date] = sum(day_basket[holding]) / len(day_basket[holding])
                basket_returns[holding].append(basket_by_date[holding][date])
        for horizon in HORIZONS:
            ranked = [r for r in rows if r.get(horizon) is not None]
            ranked.sort(key=lambda r: -r[horizon])
            for _group, chosen, target in (("top", ranked[:top], picks), ("bottom", ranked[-top:][::-1], bottoms)):
                for rank, row in enumerate(chosen, start=1):
                    pick = Pick(date=date, horizon=horizon, rank=rank, symbol=row["symbol"], score=row[horizon])
                    bars = data[row["symbol"]].get("bars")
                    for holding in HOLDINGS:
                        entry, ret = forward_return(bars, date, holding)
                        pick.entry_date = entry
                        if ret is None:
                            continue
                        pick.returns[holding] = ret
                        bench = benchmark_return(etf, entry, bars, date, holding) if not etf.empty else None
                        if bench is None and day_basket[holding]:
                            bench = sum(day_basket[holding]) / len(day_basket[holding])
                        if bench is not None:
                            pick.alphas[holding] = ret - bench
                    target.append(pick)

    cells = {}
    for horizon in HORIZONS:
        for group, source in (("top", picks), ("bottom", bottoms)):
            for holding in HOLDINGS:
                these = [p for p in source if p.horizon == horizon and holding in p.returns]
                if not these:
                    continue
                by_date: dict[str, list[float]] = {}
                for p in these:
                    by_date.setdefault(p.date, []).append(p.returns[holding])
                # Beat rate: dates on which the picks' mean beat the basket's mean that day.
                beats, counted = 0, 0
                for day, rets in by_date.items():
                    if day in basket_by_date[holding]:
                        counted += 1
                        beats += sum(rets) / len(rets) > basket_by_date[holding][day]
                alphas = [p.alphas[holding] for p in these if holding in p.alphas]
                cells[(horizon, group, holding)] = Cell(
                    count=len(these), mean_return=sum(p.returns[holding] for p in these) / len(these),
                    mean_alpha=(sum(alphas) / len(alphas)) if alphas else float("nan"),
                    beat_basket_rate=(beats / counted) if counted else float("nan"))
    basket_mean = {h: (sum(v) / len(v)) if v else float("nan") for h, v in basket_returns.items()}
    return ScreenBacktest(basket=basket.upper(), start=start, end=end, every=every, top=top, dates=dates,
                          picks=picks, bottoms=bottoms, cells=cells, basket_mean=basket_mean, notes=notes)


def picks_frame(result: ScreenBacktest) -> pd.DataFrame:
    """Every pick as a row, for a CSV."""
    rows = []
    for group, source in (("top", result.picks), ("bottom", result.bottoms)):
        for p in source:
            rows.append({"date": p.date, "horizon": p.horizon, "group": group, "rank": p.rank, "symbol": p.symbol,
                         "score": round(p.score, 4), "entry_date": p.entry_date,
                         **{f"ret_{h}d": p.returns.get(h) for h in HOLDINGS},
                         **{f"alpha_{h}d": p.alphas.get(h) for h in HOLDINGS}})
    return pd.DataFrame(rows)
