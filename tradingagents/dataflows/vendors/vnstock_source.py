"""Vietnamese company statements and profiles through the ``vnstock`` library.

vnstock (vnstocks.com) reads Vietnamese market data from VCI, KBS and others. It
is not on PyPI; install it from its own index::

    pip install --extra-index-url https://vnstocks.com/api/packages vnstock

The guest tier serves prices and the company overview. The statements need a
free Community account: set ``VNSTOCK_API_KEY`` (vnstocks.com/account#api-key)
and this vendor signs in once per process. Ratios need the Sponsor tier. The
library's licence covers personal research; each person installs and registers
for themselves, which is why vnstock is not a dependency of this package.

Point in time: vnstock dates a statement by the period it covers, not by when it
was published. Vietnamese issuers file quarterly statements within 20 days of
the quarter's end (30 days with subsidiaries), reviewed half-year statements
within 45 days and audited annual statements within 90 days (Circular
96/2020/TT-BTC). A run dated in the past is served only the periods whose
latest filing deadline had passed by its date, under that rule, and the header
says so.

Symbols are the exchange code (``FPT``) or Yahoo's ``FPT.VN``; a symbol that is
not a Vietnamese listing is reported as no data without a request.
"""

from __future__ import annotations

import logging
import numbers
import os
import re
from datetime import date, timedelta
from typing import Annotated

import pandas as pd

from tradingagents.dataflows.date_window import (
    is_historical,
    withhold_live_profile,
    withhold_undisclosed_trades,
)
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.vendors.tcbs import vn_symbol

logger = logging.getLogger(__name__)

INSTALL_HINT = ("vnstock is not installed; run "
                "`pip install --extra-index-url https://vnstocks.com/api/packages vnstock`.")
KEY_HINT = ("vnstock's guest tier does not serve this; register a free account at vnstocks.com, "
            "take the API key from vnstocks.com/account#api-key and set VNSTOCK_API_KEY.")
TIER_HINT = ("not in your vnstock tier; statements need the Community tier, ratios and the company's "
             "events, officers and insider deals the Sponsor tier (vnstocks.com/insiders-program).")
# Days after a period's end by which its statement must be filed (Circular 96/2020).
FILING_DAYS = {"quarter": 30, "half_year": 45, "year": 90}

_PERIOD = re.compile(r"^(?P<year>\d{4})(?:-Q(?P<quarter>[1-4]))?$")
_signed_in = False


# --- the library -----------------------------------------------------------------------

def _vnstock():
    """The vnstock module, signed in with ``VNSTOCK_API_KEY`` once per process."""
    global _signed_in
    try:
        import vnstock
    except ImportError:
        raise VendorNotConfiguredError(INSTALL_HINT) from None
    key = os.environ.get("VNSTOCK_API_KEY")
    if key is not None and not key.strip():
        # An empty value (a .env line left blank) makes the library refuse even
        # guest calls; unset it so the guest tier serves what it can.
        os.environ.pop("VNSTOCK_API_KEY", None)
        key = None
    if key and not _signed_in:
        try:
            vnstock.login(key)
        except Exception as exc:  # noqa: BLE001 — a refused key reads as not configured below
            raise VendorNotConfiguredError(f"vnstock refused VNSTOCK_API_KEY ({type(exc).__name__}: {exc})") from None
        _signed_in = True
    return vnstock


def _exceptions():
    """vnstock's exception module, or None when the library is not installed."""
    try:
        from vnstock.core import exceptions
    except ImportError:
        return None
    return exceptions


def _call(what: str, func):
    """``func()`` with vnstock's failures typed for the router."""
    errors = _exceptions()
    if errors is None:
        return func()
    try:
        return func()
    except (errors.EntitlementError, errors.AuthError) as exc:
        hint = TIER_HINT if os.environ.get("VNSTOCK_API_KEY") else KEY_HINT
        raise VendorNotConfiguredError(f"{what}: {hint} ({exc})") from None
    except errors.UnsupportedError as exc:
        raise VendorUnavailableError(f"vnstock no longer serves {what}: {exc}") from None
    except errors.NetworkError as exc:
        raise VendorUnavailableError(f"vnstock could not reach its source for {what}: {type(exc).__name__}") from None
    except errors.InputError as exc:
        raise NoMarketDataError(what, what, f"vnstock rejected the request: {exc}") from None
    except errors.VnstockError as exc:
        raise VendorUnavailableError(f"vnstock failed for {what}: {type(exc).__name__}: {exc}") from None


def _code(symbol: str) -> str:
    code, kind = vn_symbol(symbol)
    if kind != "stock":
        raise NoMarketDataError(symbol, code, "vnstock serves company data for listings, not indices or futures")
    return code


def _market_code(symbol: str) -> tuple[str, str]:
    """``(code, kind)`` for a symbol vnstock prices: a listing or a VN30 future."""
    code, kind = vn_symbol(symbol)
    if kind not in ("stock", "futures"):
        raise NoMarketDataError(symbol, code, "vnstock prices listings and VN30 futures, not indices")
    return code, kind


# One VN30 index point is worth this much per contract.
FUTURES_MULTIPLIER_VND = 100_000


def futures_quote(code: str) -> dict:
    """The contract's live quote: the HNX code it resolves to, last, basis to the VN30
    index, open interest, volume, foreign buy and sell, reference, ceiling, floor."""
    vn = _vnstock()
    q = _call(f"{code} futures quote", lambda: vn.Market().futures(code).quote())
    if not isinstance(q, pd.DataFrame) or q.empty:
        raise NoMarketDataError(code, code, "vnstock has no quote for the contract")
    row = q.iloc[0]
    get = lambda k: None if k not in q.columns or pd.isna(row[k]) else float(row[k])  # noqa: E731
    return {"hnx_code": str(row.get("symbol", "")), "last": get("close_price"), "reference": get("reference_price"),
            "ceiling": get("ceiling_price"), "floor": get("floor_price"), "open": get("open_price"),
            "high": get("high_price"), "low": get("low_price"), "volume": get("total_volume"), "basis": get("basis"),
            "open_interest": get("open_interest"), "foreign_buy": get("foreign_buy_volume"),
            "foreign_sell": get("foreign_sell_volume"), "bid": get("bid_price_1"), "ask": get("ask_price_1")}


def futures_snapshot(code: str) -> str:
    """The contract's facts and live quote as lines the analysts read."""
    from tradingagents.dataflows.vendors.tcbs import contract_facts, contract_from_hnx

    quote = futures_quote(code)
    contract = contract_from_hnx(quote["hnx_code"]) or code
    facts = contract_facts(contract)
    fmt = lambda v, d=1: "n/a" if v is None else f"{v:,.{d}f}"  # noqa: E731
    lines = [f"# VN30 index futures snapshot: {code} = contract {contract} (HNX {quote['hnx_code']})"]
    if facts:
        lines.append(f"Expiry (last trading day): {facts['expiry']:%Y-%m-%d}, {facts['days_to_expiry']} days away; "
                     f"cash-settled on the VN30 index's closing value that day")
    lines += [
        f"Last: {fmt(quote['last'])} points (1 point = {FUTURES_MULTIPLIER_VND:,} VND per contract); "
        f"reference {fmt(quote['reference'])}, ceiling {fmt(quote['ceiling'])}, floor {fmt(quote['floor'])} (±7%)",
        f"Open / High / Low: {fmt(quote['open'])} / {fmt(quote['high'])} / {fmt(quote['low'])}",
        f"Basis (future minus VN30 index): {fmt(quote['basis'], 2)} points"
        + (" (contango, future above spot)" if (quote["basis"] or 0) > 0 else
           " (backwardation, future below spot)" if (quote["basis"] or 0) < 0 else ""),
        f"Open interest: {fmt(quote['open_interest'], 0)} contracts; volume today: {fmt(quote['volume'], 0)}",
        f"Foreign buy / sell today: {fmt(quote['foreign_buy'], 0)} / {fmt(quote['foreign_sell'], 0)} contracts",
        f"Best bid / ask: {fmt(quote['bid'])} / {fmt(quote['ask'])}",
    ]
    return "\n".join(lines)


# --- prices --------------------------------------------------------------------------------

def _frame(df) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    columns = {"time": "Date", "open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"}
    if any(c not in df.columns for c in columns):
        return pd.DataFrame()
    frame = df[list(columns)].rename(columns=columns).copy()
    stamps = pd.to_datetime(frame["Date"], errors="coerce")
    if getattr(stamps.dt, "tz", None) is not None:
        stamps = stamps.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None)
    frame["Date"] = stamps.dt.normalize()
    return frame.dropna(subset=["Date"]).sort_values("Date").drop_duplicates("Date", keep="last").reset_index(drop=True)


def fetch_bars(code: str, start: str, end: str, kind: str = "stock") -> pd.DataFrame:
    """Daily bars between the dates, as VCI reports them: thousand VND for a listing,
    index points for a VN30 future or an index (VNINDEX, VN30)."""
    vn = _vnstock()
    market = getattr(vn.Market(), kind if kind in ("futures", "index") else "equity")(code)
    return _frame(_call(f"{code} prices", lambda: market.ohlcv(start=start, end=end)))


def load_ohlcv(symbol: str, as_of_date: str, fill_gaps: bool = True) -> pd.DataFrame:
    """Five years of daily bars up to ``as_of_date``, for the indicator functions."""
    from tradingagents.dataflows.vendors.yahoo.ohlcv import (
        _assert_ohlcv_not_stale,
        _fill_price_gaps,
    )

    code, kind = _market_code(symbol)
    as_of = pd.to_datetime(as_of_date).normalize()
    # A dated contract trades for a few months; an alias rolls, so five years is one series.
    start = (as_of - pd.DateOffset(years=5)).strftime("%Y-%m-%d")
    data = fetch_bars(code, start, as_of.strftime("%Y-%m-%d"), kind)
    data = data[data["Date"] <= as_of]
    if data.empty:
        raise NoMarketDataError(symbol, code, f"vnstock has no bars on or before {as_of_date}")
    data = _fill_price_gaps(data) if fill_gaps else data.dropna(subset=["Close"]).copy()
    _assert_ohlcv_not_stale(data, as_of_date, symbol, code)
    return data


def get_stock_data(
    symbol: Annotated[str, "ticker symbol of the company"],
    start_date: Annotated[str, "Start date in yyyy-mm-dd format"],
    end_date: Annotated[str, "End date in yyyy-mm-dd format"],
) -> str:
    code, kind = _market_code(symbol)
    data = fetch_bars(code, start_date, end_date, kind)
    data = data[(data["Date"] >= pd.to_datetime(start_date)) & (data["Date"] <= pd.to_datetime(end_date))].copy()
    if data.empty:
        raise NoMarketDataError(symbol, code, f"no bars between {start_date} and {end_date}")
    data["Date"] = data["Date"].dt.strftime("%Y-%m-%d")
    if kind == "futures":
        out = (f"# VN30 index futures data for {code} from {start_date} to {end_date} (vnstock/VCI; prices in "
               f"index points, 1 point = {FUTURES_MULTIPLIER_VND:,} VND per contract)\n"
               f"# Total records: {len(data)}\n\n" + data.to_csv(index=False))
        if not is_historical(end_date):
            try:
                out += "\n" + futures_snapshot(code)
            except (VendorNotConfiguredError, VendorUnavailableError, NoMarketDataError) as exc:
                logger.warning("vnstock futures quote for %s not added: %s", code, exc)
        return out
    return (f"# Stock data for {code} from {start_date} to {end_date} (vnstock/VCI; prices in thousand VND)\n"
            f"# Total records: {len(data)}\n\n" + data.to_csv(index=False))


def get_indicators(
    symbol: Annotated[str, "ticker symbol of the company"],
    indicator: Annotated[str, "technical indicator to get the analysis and report of"],
    as_of_date: Annotated[str, "The current trading date you are trading on, YYYY-mm-dd"],
    look_back_days: Annotated[int, "how many days to look back"],
) -> str:
    from tradingagents.dataflows.vendors.vnstock_quant_engine import indicator_window

    _market_code(symbol)
    return indicator_window(symbol, indicator, as_of_date, look_back_days, load_ohlcv)


# --- statements ------------------------------------------------------------------------------

def period_end(period: str) -> date | None:
    """The last day of a vnstock period label: ``2025`` or ``2025-Q3``."""
    match = _PERIOD.match(str(period).strip())
    if not match:
        return None
    year, quarter = int(match.group("year")), match.group("quarter")
    if quarter is None:
        return date(year, 12, 31)
    month = int(quarter) * 3
    return date(year + (month == 12), (month % 12) + 1, 1) - timedelta(days=1)


def published_by(period: str) -> date | None:
    """The latest day a period's statement had to be filed, under Circular 96/2020."""
    end = period_end(period)
    if end is None:
        return None
    match = _PERIOD.match(str(period).strip())
    quarter = match.group("quarter")
    kind = "year" if quarter is None else "half_year" if quarter == "2" else "quarter"
    return end + timedelta(days=FILING_DAYS[kind])


def _periods_known_by(periods, as_of_date: str | None) -> list[str]:
    """The periods whose statements were on file by ``as_of_date`` (all, when no date)."""
    if not as_of_date:
        return list(periods)
    cutoff = date.fromisoformat(as_of_date)
    return [p for p in periods if (due := published_by(p)) is not None and due <= cutoff]


def _statement(method: str, title: str, symbol: str, freq: str, as_of_date: str | None) -> str:
    code = _code(symbol)
    vn = _vnstock()
    period = "year" if freq.lower().startswith("a") or freq.lower() == "year" else "quarter"
    equity = vn.Fundamental().equity(code)
    df = _call(f"{code} {title.lower()}", lambda: getattr(equity, method)(period=period, lang="en", format="long"))
    if not isinstance(df, pd.DataFrame) or df.empty or not {"period", "name", "value"} <= set(df.columns):
        raise NoMarketDataError(symbol, code, f"vnstock has no {title.lower()} for it")
    periods = sorted({str(p) for p in df["period"]}, key=lambda p: period_end(p) or date.min, reverse=True)
    known = _periods_known_by(periods, as_of_date)
    if not known:
        raise NoMarketDataError(symbol, code, f"no {freq} {title.lower()} was on file by {as_of_date}")
    table = df[df["period"].astype(str).isin(known)].pivot_table(index="name", columns="period", values="value",
                                                                  aggfunc="first", sort=False)
    table = table.reindex(columns=known)
    # Whole amounts print as integers: "13810340987151" reads better than "13810340987151.0".
    table = table.map(lambda v: int(v) if isinstance(v, float) and v == v and v.is_integer() else v)
    unit = next((str(u) for u in df.get("unit", pd.Series(dtype=str)).dropna().unique()[:1]), "")
    rule = ("" if not as_of_date else
            f"# Periods shown are those whose filing deadline (20-30 days after a quarter, 45 after a half year, "
            f"90 after a year end; Circular 96/2020) had passed by {as_of_date}; later periods are withheld.\n")
    return (f"# {title} data for {code} ({period}ly, vnstock; values in {unit or 'VND'})\n{rule}" + table.to_csv())


def get_balance_sheet(ticker, freq: str = "quarterly", as_of_date: str | None = None) -> str:
    """Balance sheet by period, limited to the periods filed by ``as_of_date``."""
    return _statement("balance_sheet", "Balance Sheet", ticker, freq, as_of_date)


def get_income_statement(ticker, freq: str = "quarterly", as_of_date: str | None = None) -> str:
    """Income statement by period, limited to the periods filed by ``as_of_date``."""
    return _statement("income_statement", "Income Statement", ticker, freq, as_of_date)


def get_cashflow(ticker, freq: str = "quarterly", as_of_date: str | None = None) -> str:
    """Cash flow statement by period, limited to the periods filed by ``as_of_date``."""
    return _statement("cash_flow", "Cash Flow", ticker, freq, as_of_date)


# --- the company -------------------------------------------------------------------------------

def get_fundamentals(ticker, as_of_date: str | None = None) -> str:
    """The company overview (guest tier) and, on the Sponsor tier, the latest ratios.
    A run dated in the past is told the live profile is withheld."""
    code, kind = _market_code(ticker)
    if kind == "futures":
        if is_historical(as_of_date):
            return (f"# Contract facts for {code}\n# Point-in-time as of: {as_of_date}\n\n"
                    f"The live quote (basis, open interest) is withheld for a run dated in the past; "
                    f"the contract's expiry follows from its code.")
        return f"# Contract facts for {code}\n\n" + futures_snapshot(code)
    withheld = withhold_live_profile(as_of_date, code)
    if withheld:
        return withheld
    vn = _vnstock()
    overview = _call(f"{code} overview", lambda: vn.Reference().company(code).overview(lang="en"))
    if not isinstance(overview, pd.DataFrame) or overview.empty:
        raise NoMarketDataError(ticker, code, "vnstock has no company overview for it")
    row = overview.iloc[0]
    lines = []
    for column in overview.columns:
        value = row[column]
        if value is None or (isinstance(value, float) and pd.isna(value)) or column == "symbol":
            continue
        text = " ".join(str(value).split())
        if hasattr(value, "strftime"):
            text = value.strftime("%Y-%m-%d")
        elif isinstance(value, numbers.Number) and not isinstance(value, bool) and float(value).is_integer():
            text = f"{int(value):,}"
        if column == "profile" and len(text) > 1200:
            text = text[:1200] + "…"
        lines.append(f"{column.replace('_', ' ').title()}: {text}")
    lines += valuation_lines(code, as_of_date)
    try:
        ratios = _call(f"{code} ratios", lambda: vn.Fundamental().equity(code).ratio(period="quarter", lang="en",
                                                                                      format="long"))
    except VendorNotConfiguredError:
        ratios, note = None, "\n\n(vnstock's own ratio table needs its Sponsor tier; the valuation above is computed here.)"
    else:
        note = ""
    if isinstance(ratios, pd.DataFrame) and not ratios.empty and {"period", "name", "value"} <= set(ratios.columns):
        latest = max((str(p) for p in ratios["period"]), key=lambda p: period_end(p) or date.min)
        lines.append(f"\nRatios for {latest}:")
        for _, r in ratios[ratios["period"].astype(str) == latest].iterrows():
            if pd.notna(r["value"]):
                lines.append(f"{r['name']}: {r['value']}")
    return f"# Company Fundamentals for {code} (vnstock)\n\n" + "\n".join(lines) + note


def _price_and_shares(code: str) -> tuple[float | None, float | None, str]:
    """The last price in VND and the listed share count: TCBS when signed in, else
    vnstock's last bar and the overview's issued shares. Returns the source too."""
    from tradingagents.dataflows.vendors import tcbs

    price = shares = None
    source = "vnstock"
    if tcbs.signed_in():
        try:
            quote, _date = tcbs.fetch_quote(code)
            info = tcbs.fetch_security(code).get("securitiesInfo") or {}
            price, shares = tcbs._number(quote.get("matchPrice")), tcbs._number(info.get("listingQtty"))
            source = "TCBS"
        except VendorError as exc:
            logger.warning("TCBS price or listing for %s unavailable: %s", code, exc)
    if price is None:
        bars = fetch_bars(code, (date.today() - timedelta(days=20)).isoformat(), date.today().isoformat())
        price = float(bars["Close"].iloc[-1]) * 1000 if not bars.empty else None
    if shares is None:
        vn = _vnstock()
        overview = _call(f"{code} overview", lambda: vn.Reference().company(code).overview(lang="en"))
        if isinstance(overview, pd.DataFrame) and not overview.empty and "issued_share" in overview.columns:
            value = overview.iloc[0]["issued_share"]
            shares = float(value) if value is not None and not pd.isna(value) else None
    return price, shares, source


def _yahoo_ratios(code: str) -> dict:
    """Yahoo's trailing ratios for the listing, to set beside the computed ones; {} when unavailable."""
    try:
        from tradingagents.dataflows.vendors.yahoo.fundamentals import get_company_profile

        info = get_company_profile(f"{code}.VN") or {}
    except Exception as exc:  # noqa: BLE001 — a cross-check, never a requirement
        logger.debug("Yahoo ratios for %s unavailable: %s", code, exc)
        return {}
    return {k: info.get(k) for k in ("trailingPE", "priceToBook", "trailingEps", "returnOnEquity", "bookValue")}


def valuation_lines(code: str, as_of_date: str | None = None) -> list[str]:
    """P/E, P/B, EPS, book value per share, ROE and growth, computed from the latest
    filed statements (vnstock), the listed share count and the last price (TCBS when
    signed in), with Yahoo's trailing figures beside them for a cross-check. The
    ratios are vnstock_quant's when it computes them (with ROA, margins, current
    ratio and leverage besides), else this module's own arithmetic."""
    from tradingagents.dataflows.vendors import vnstock_quant_engine
    from tradingagents.screen import _filed_by, fundamental_metrics

    vn = _vnstock()
    equity = vn.Fundamental().equity(code)
    try:
        income = _call(f"{code} income", lambda: equity.income_statement(period="quarter", lang="en", format="long"))
        balance = _call(f"{code} balance", lambda: equity.balance_sheet(period="quarter", lang="en", format="long"))
    except VendorError as exc:
        return [f"\nValuation: not computed ({exc})"]
    try:
        price, shares, source = _price_and_shares(code)
    except VendorError as exc:
        return [f"\nValuation: not computed, no price or share count ({exc})"]
    metrics = fundamental_metrics(income, balance, shares, price, as_of_date)
    ttm = metrics["market_cap"] / metrics["pe"] if metrics.get("pe") and metrics.get("market_cap") else None
    book = metrics["market_cap"] / metrics["pb"] if metrics.get("pb") and metrics.get("market_cap") else None
    fmt = lambda v, d=1: "n/a" if v is None else f"{v:,.{d}f}"  # noqa: E731
    lines = [f"\nValuation (computed from statements filed through {metrics.get('latest_period') or 'n/a'}, "
             f"price and share count from {source}):",
             f"Price: {fmt(price, 0)} VND; listed shares: {fmt(shares, 0)}; market cap: {fmt(metrics.get('market_cap'), 0)} VND",
             f"Net profit, trailing 4 quarters (parent shareholders): {fmt(ttm, 0)} VND"]
    quant = vnstock_quant_engine.ratio_lines(code, _filed_by(income, as_of_date), _filed_by(balance, as_of_date),
                                             price, shares, as_of_date)
    lines += quant or [
        f"EPS (TTM): {fmt(ttm / shares if ttm and shares else None, 0)} VND",
        f"P/E (TTM): {fmt(metrics.get('pe'))}; P/B: {fmt(metrics.get('pb'), 2)}; "
        f"book value per share: {fmt(book / shares if book and shares else None, 0)} VND; "
        f"ROE (TTM): {fmt(metrics['roe'] * 100 if metrics.get('roe') is not None else None)}%"]
    lines.append(
        f"Profit growth: latest quarter on a year earlier {fmt(metrics['profit_growth_q'] * 100 if metrics.get('profit_growth_q') is not None else None)}%; "
        f"revenue growth, same basis: {fmt(metrics['revenue_growth_q'] * 100 if metrics.get('revenue_growth_q') is not None else None)}%")
    yahoo = _yahoo_ratios(code) if not is_historical(as_of_date) else {}
    if any(v is not None for v in yahoo.values()):
        lines.append(f"Yahoo Finance, trailing, for comparison: P/E {fmt(yahoo.get('trailingPE'))}; "
                     f"P/B {fmt(yahoo.get('priceToBook'), 2)}; EPS {fmt(yahoo.get('trailingEps'), 0)} VND; "
                     f"ROE {fmt(yahoo['returnOnEquity'] * 100 if yahoo.get('returnOnEquity') is not None else None)}%")
    return lines


def get_insider_transactions(ticker, as_of_date: str | None = None) -> str:
    """Insider deals as vnstock lists them, for a run dated today; the list carries
    no filing date, so a run dated in the past is told they are withheld."""
    code = _code(ticker)
    withheld = withhold_undisclosed_trades(as_of_date, code)
    if withheld:
        return withheld
    vn = _vnstock()
    deals = _call(f"{code} insider deals", lambda: vn.Reference().company(code).insider_trading())
    if not isinstance(deals, pd.DataFrame) or deals.empty:
        return f"No insider transactions reported for symbol '{code}'"
    return f"# Insider Transactions data for {code} (vnstock)\n" + deals.head(50).to_csv(index=False)
