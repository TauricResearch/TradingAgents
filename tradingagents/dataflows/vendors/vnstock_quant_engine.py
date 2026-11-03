"""Indicators and ratios computed by ``vnstock_quant`` over data vnstock loaded.

vnstock_quant (vnstocks.com) is vnstock's compute library: it fetches nothing, it
computes on the frames it is given, in a Rust core. Install it from vnstock's own
index, like vnstock itself::

    pip install --extra-index-url https://vnstocks.com/api/packages vnstock_quant

Its rights follow the vnstock account on the machine. The Community tier computes
ten indicators (SMA, EMA, RSI, MACD, Stoch, BBands, ATR, OBV, VWAP, Pivots) and ten
ratios (P/E, P/B, EPS, BVPS, ROE, ROA, gross and net margin, current ratio,
liabilities to equity), 30 computations a day between them; Silver computes every
indicator, Bronze every ratio. Whatever it will not compute (not installed, a
higher tier, the day's trial spent, an expired release) returns None here and the
caller computes it as before, with stockstats or from the statements.

Only the single-listing analysis uses it. The screener scores a basket and would
spend the day's trial on its first few listings, so it keeps its own arithmetic.
"""

from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)

# stockstats names the analysts ask for -> (vnstock_quant indicator, parameters,
# column prefix of a multi-line result). Parameters match stockstats' defaults.
INDICATORS = {
    "close_50_sma": ("sma", {"length": 50}, None),
    "close_200_sma": ("sma", {"length": 200}, None),
    "close_10_ema": ("ema", {"length": 10}, None),
    "macd": ("macd", {"fast": 12, "slow": 26, "signal": 9}, "MACD_"),
    "macds": ("macd", {"fast": 12, "slow": 26, "signal": 9}, "MACDs_"),
    "macdh": ("macd", {"fast": 12, "slow": 26, "signal": 9}, "MACDh_"),
    "rsi": ("rsi", {"length": 14}, None),
    "boll": ("bbands", {"length": 20, "std": 2.0}, "BBM_"),
    "boll_ub": ("bbands", {"length": 20, "std": 2.0}, "BBU_"),
    "boll_lb": ("bbands", {"length": 20, "std": 2.0}, "BBL_"),
    "atr": ("atr", {"length": 14}, None),
    "vwma": ("vwma", {"length": 14}, None),
    "mfi": ("mfi", {"length": 14}, None),
}

# The Community tier's ratios, in the order they are shown.
RATIOS = ("RT_VALUE_PE", "RT_VALUE_PB", "RT_VALUE_EPS", "RT_VALUE_BVPS", "RT_PRT_ROE", "RT_PRT_ROA",
          "RT_PRT_GROSS_MARGIN", "RT_PRT_NET_MARGIN", "RT_LQD_CR", "RT_LEV_DE")

# Why vnstock_quant stopped computing for the rest of the process (quota spent,
# rights unverifiable, release expired); None while it still may.
_stopped: str | None = None
# Results already computed this process, by (symbol, as_of, indicator, parameters):
# MACD's three lines and the bands' three are one computation each, not three.
_computed: dict[tuple, pd.Series | pd.DataFrame] = {}


def _library():
    """The vnstock_quant module, or None when it is not installed or has stopped."""
    if _stopped is not None:
        return None
    try:
        import vnstock_quant
    except ImportError:
        return None
    return vnstock_quant


def available() -> bool:
    """Whether vnstock_quant is installed and has not stopped for this process."""
    return _library() is not None


def _refused(vq, what: str, exc: Exception) -> None:
    """Log why vnstock_quant did not compute ``what``; stop asking it when the refusal
    holds for every later call too."""
    global _stopped
    if isinstance(exc, (vq.QuotaExceededError, vq.AuthError, vq.ReleaseExpiredError)):
        _stopped = f"{type(exc).__name__}: {exc}"
        logger.warning("vnstock_quant stopped for this run, computing locally instead: %s", _stopped)
    else:
        logger.info("vnstock_quant did not compute %s, computing it locally: %s", what, exc)


def indicator_values(symbol: str, indicator: str, as_of_date: str, bars: pd.DataFrame) -> dict | None:
    """``{YYYY-mm-dd: value}`` of a stockstats-named indicator over ``bars`` (the vendor's
    frame: Date, Open, High, Low, Close, Volume), or None when vnstock_quant will not
    compute it. Values print as stockstats' do, "N/A" before the warm-up ends."""
    spec = INDICATORS.get(indicator)
    vq = _library()
    if spec is None or vq is None or bars is None or bars.empty:
        return None
    name, params, prefix = spec
    key = (symbol, as_of_date, name, tuple(sorted(params.items())))
    result = _computed.get(key)
    if result is None:
        frame = bars.rename(columns=str.lower).rename(columns={"date": "time"}).set_index("time")
        try:
            result = vq.compute(frame[["open", "high", "low", "close", "volume"]].astype("float64"), name, **params)
        except vq.VnstockQuantError as exc:
            _refused(vq, indicator, exc)
            return None
        if result is None:  # shorter than the warm-up
            result = pd.Series(float("nan"), index=frame.index)
        _computed[key] = result
    if isinstance(result, pd.DataFrame):
        column = next((c for c in result.columns if prefix and str(c).startswith(prefix)), None)
        if column is None:
            logger.info("vnstock_quant's %s has no %s* column (%s)", name, prefix, list(result.columns))
            return None
        result = result[column]
    return {pd.Timestamp(t).strftime("%Y-%m-%d"): ("N/A" if pd.isna(v) else str(v)) for t, v in result.items()}


def indicator_window(symbol: str, indicator: str, as_of_date: str, look_back_days: int, load) -> str:
    """The indicator's window over the bars ``load(symbol, as_of_date)`` serves (a
    Vietnamese vendor's), computed by vnstock_quant when it will, else by stockstats.
    The bars are read once either way."""
    from tradingagents.dataflows.vendors.yahoo.market import get_stock_stats_indicators_window

    loaded: dict[tuple, pd.DataFrame] = {}

    def loader(sym: str, as_of: str) -> pd.DataFrame:
        if (sym, as_of) not in loaded:
            loaded[(sym, as_of)] = load(sym, as_of)
        return loaded[(sym, as_of)]

    def compute(sym: str, name: str, as_of: str) -> dict | None:
        if name not in INDICATORS or not available():
            return None
        return indicator_values(sym, name, as_of, loader(sym, as_of))

    return get_stock_stats_indicators_window(symbol, indicator, as_of_date, look_back_days, loader=loader,
                                             compute=compute)


def _format(value: float, unit: str) -> str:
    if unit == "ratio":
        return f"{value * 100:,.1f}%"
    if unit.startswith("VND"):
        return f"{value:,.0f} {unit}"
    return f"{value:,.2f}"


def ratio_lines(code: str, income: pd.DataFrame, balance: pd.DataFrame, price_vnd: float | None,
                shares: float | None, as_of_date: str | None = None) -> list[str] | None:
    """The latest quarter's trailing ratios, one line each, from the quarterly statements
    (vnstock's long format, already cut to what was filed by ``as_of_date``), the price
    in VND and the listed share count; None when vnstock_quant will not compute them."""
    vq = _library()
    if vq is None or income is None or income.empty:
        return None
    day = pd.Timestamp(as_of_date or pd.Timestamp.today()).normalize()
    prices = None
    if price_vnd and shares:
        prices = {code: pd.DataFrame({"time": [day], "close": [float(price_vnd)], "total_shares": [float(shares)]})}
    try:
        data = vq.fa.Dataset.from_frames({code: [income, balance]}, prices=prices, as_of=day)
        table = vq.fa.ratios(data, ids=list(RATIOS), period="quarter")
    except vq.VnstockQuantError as exc:
        _refused(vq, f"{code} ratios", exc)
        return None
    if table.empty:
        return None
    names = table.attrs.get("dictionary") or {}
    latest = table[table["period"] == table["period"].max()]
    rows = {r["id"]: r for _, r in latest.iterrows()}
    lines = []
    for ratio in RATIOS:
        row = rows.get(ratio)
        if row is None:
            continue
        label = (names.get(ratio) or {}).get("name_en", ratio)
        value = row["value"]
        if pd.isna(value):
            reason = row.get("reason")
            lines.append(f"{label}: n/a ({reason})" if isinstance(reason, str) and reason else f"{label}: n/a")
        else:
            lines.append(f"{label}: {_format(float(value), str(row.get('unit') or ''))}")
    return [f"Ratios for {latest['period'].iloc[0]}, trailing four quarters (computed by vnstock_quant):"] + lines
