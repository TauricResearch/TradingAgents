"""Vietnamese market data from the TCBS iFlash Open API (developers.tcbs.com.vn).

TCBS serves prices for HOSE, HNX and UPCOM listings: daily OHLCV bars, the
day's quote with ceiling, floor and reference prices, foreign buying and
selling and the remaining foreign room. It serves no financial statements and
no news, so those tools stay with the next vendor in the chain (Yahoo serves
``.VN`` listings).

Symbols are the exchange code, ``FPT``; ``FPT.VN`` (Yahoo's spelling) is
accepted and the suffix dropped, so one ticker works across the chain. A
symbol TCBS cannot hold (a dotted non-Vietnamese suffix, a future, an index
alias) is reported as no data without a request, so the chain moves on.

Signing in: an API key generated on TCInvest, with a Smart OTP from the app, is
exchanged once for a JWT. Either ``tradingagents login tcbs`` or
``vnstock auth tcbs`` works — TCBS allows only one session per API key, so the
two sides share the same token: tradingagents reads vnstock's stored session as
a fallback, and ``tradingagents login tcbs`` writes its token back to vnstock's
store. The token lives in ``~/.tradingagents/tcbs-auth.json``, vnstock's
keyring / state directory, or ``TCBS_TOKEN``. When TCBS refuses it, the vendor
reports itself as not configured and the run goes on with the next vendor.
"""

from __future__ import annotations

import base64
import functools
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated

import pandas as pd
import requests

from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.date_window import is_historical, withhold_live_profile
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.files import replace_file
from tradingagents.dataflows.symbols import safe_ticker_component
from tradingagents.dataflows.vendors.yahoo.ohlcv import (
    _assert_ohlcv_not_stale,
    _cache_is_fresh,
    _clean_dataframe,
    _fill_price_gaps,
)
from tradingagents.default_config import _TRADINGAGENTS_HOME

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://openapi.tcbs.com.vn"
TOKEN_PATH = "/gaia/v1/oauth2/openapi/token"
APIKEY_INFO_PATH = "/gaia/v1/oauth2/openapi/apikey/info"
BARS_PATH = "/nyx/v2/stock/bars-long-term"
QUOTES_PATH = "/tartarus/v1/tickerCommons"
PROFILE_PATH = "/eros/v2/get-profile/by-username/{custody}"
HOLDINGS_PATH = "/aion/v1/accounts/{account}/se"
CASH_PATH = "/aion/v1/accounts/{account}/cashInvestments"
SECURITIES_PATH = "/ananke/v1/securities"
AUTH_FILE = Path(_TRADINGAGENTS_HOME) / "tcbs-auth.json"
TIMEOUT = 15.0
# Five years of daily bars, the span the Yahoo cache holds, with room for holidays.
COUNT_BACK = 1500
LOGIN_HINT = "Not signed in to TCBS; run `vnstock auth tcbs` or `tradingagents login tcbs`."

_EXCHANGES = {"001": "HOSE", "002": "HNX", "005": "UPCOM"}
# TCBS's basket ids for the quote endpoint's ``index`` parameter.
BASKETS = {"HOSE": 1, "VN30": 2, "HNX": 3, "HNX30": 4, "UPCOM": 5, "MIDCAP": 10, "VN100": 11,
           "VNALLSHARE": 12, "VNSMALLCAP": 13, "VNXALLSHARE": 14, "VN50": 15, "VNSI": 16}
_CODE = re.compile(r"^[A-Z0-9]{1,10}$")
# VN30 index futures: a dated contract (VN30F2611) or a rolling alias (VN30F1M, VN30F2M, VN30F1Q, VN30F2Q).
_FUTURES = re.compile(r"^VN30F(?:\d{4}|[12][MQ])$")
# HNX contract codes: 41I1 + year letter (A = 2020) + month code (1-9, A = Oct, B = Nov, C = Dec) + 000.
_HNX_FUTURES = re.compile(r"^41I1([A-Z])([1-9A-C])000$")
_MONTH_CODES = "123456789ABC"
# Yahoo's suffix for Vietnamese listings, and the odd broker spelling of each board.
_VN_SUFFIXES = (".VN", ".HM", ".HN", ".UPCOM")


# --- symbols ----------------------------------------------------------------------

def vn_symbol(symbol: str) -> tuple[str, str]:
    """``(code, type)`` as TCBS wants it: ``FPT.VN`` -> ``("FPT", "stock")``,
    ``^VNINDEX`` or ``VNINDEX`` -> ``("VNINDEX", "index")``.

    Raises NoMarketDataError, without a request, for a symbol TCBS does not
    hold: a dotted suffix of another market, a future, a forex pair.
    """
    raw = (symbol or "").strip().upper()
    code = raw[1:] if raw.startswith("^") else raw
    for suffix in _VN_SUFFIXES:
        if code.endswith(suffix):
            code = code[: -len(suffix)]
            break
    if not _CODE.fullmatch(code):
        raise NoMarketDataError(symbol, raw, "not a Vietnamese listing TCBS can serve")
    if _FUTURES.fullmatch(code):
        return code, "futures"
    kind = "index" if raw.startswith("^") or code in ("VNINDEX", "VN30", "HNXINDEX", "UPCOMINDEX") else "stock"
    return code, kind


# --- VN30 futures contracts ------------------------------------------------------------

def futures_expiry(year: int, month: int):
    """A VN30 futures contract's last trading day: the third Thursday of its month."""
    from datetime import date as _date

    first = _date(year, month, 1)
    return first + timedelta(days=(3 - first.weekday()) % 7 + 14)


def contract_from_hnx(code: str) -> str | None:
    """``41I1GB000`` -> ``VN30F2611``; None for a code that is not a VN30 future."""
    match = _HNX_FUTURES.fullmatch(code.strip().upper())
    if not match:
        return None
    year = 2020 + ord(match.group(1)) - ord("A")
    month = _MONTH_CODES.index(match.group(2)) + 1
    return f"VN30F{year % 100:02d}{month:02d}"


def hnx_from_contract(contract: str) -> str | None:
    """``VN30F2611`` -> ``41I1GB000``; None for a rolling alias or another code."""
    match = re.fullmatch(r"VN30F(\d{2})(\d{2})", contract.strip().upper())
    if not match:
        return None
    year, month = 2000 + int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        return None
    return f"41I1{chr(ord('A') + year - 2020)}{_MONTH_CODES[month - 1]}000"


def contract_facts(contract: str, today=None) -> dict | None:
    """What a dated contract's code says: its expiry and the days left; None for an alias."""
    from datetime import date as _date

    match = re.fullmatch(r"VN30F(\d{2})(\d{2})", contract.strip().upper())
    if not match or not 1 <= int(match.group(2)) <= 12:
        return None
    expiry = futures_expiry(2000 + int(match.group(1)), int(match.group(2)))
    today = today or _date.today()
    return {"contract": contract.upper(), "hnx_code": hnx_from_contract(contract), "expiry": expiry,
            "days_to_expiry": (expiry - today).days}


def futures_contracts() -> list[dict]:
    """TCBS's quote for every listed VN30 future: contract, HNX code, expiry, last, change,
    open interest, volume, foreign buy and sell."""
    body = _get("/tartarus/v1/derivatives", {})
    rows = body.get("data") if isinstance(body, dict) else body
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        contract = contract_from_hnx(str(r.get("symbol", "")))
        if contract is None:
            continue
        out.append({"contract": contract, "hnx_code": str(r["symbol"]), "expiry": str(r.get("expiryDate") or ""),
                    "last": _number(r.get("matchPrice")), "change": _number(r.get("change")),
                    "change_percent": _number(r.get("changePercent")), "open_interest": _number(r.get("openVol")),
                    "volume": _number(r.get("totalVol")), "foreign_buy": _number(r.get("buyForeignQtty")),
                    "foreign_sell": _number(r.get("sellForeignQtty"))})
    return sorted(out, key=lambda c: c["expiry"])


# --- signing in -------------------------------------------------------------------

def base_url() -> str:
    return (os.environ.get("TCBS_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")


def _read_auth() -> dict:
    try:
        data = json.loads(AUTH_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_auth(data: dict) -> None:
    """Write the auth file whole, readable only by its owner."""
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = AUTH_FILE.with_name(f"{AUTH_FILE.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(temp, AUTH_FILE)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def stored_api_key() -> str | None:
    """The API key saved at the last sign-in, or ``None``."""
    val = _read_auth().get("api_key")
    return val if isinstance(val, str) and val else None


def _vnstock_session() -> tuple[str | None, float]:
    """The TCBS token and its obtained_at from vnstock's store, or (None, 0)."""
    try:
        from vnstock_oapi.core.session_store import SessionStore

        data = SessionStore("tcbs", "default").get()
        if data and isinstance(data.get("access_token"), str) and data["access_token"]:
            expires_at = float(data.get("expires_at", 0))
            if expires_at > time.time():
                return data["access_token"], float(data.get("obtained_at", 0))
    except Exception:  # noqa: BLE001
        pass
    return None, 0


def _share_to_vnstock(jwt: str, now: float) -> None:
    """Write the JWT into vnstock's session store so both sides share one token."""
    try:
        from vnstock_oapi.core.auth import jwt_expiry
        from vnstock_oapi.core.session_store import SessionStore

        expires_at = jwt_expiry(jwt)
        if expires_at <= 0:
            expires_at = now + 24 * 3600
        SessionStore("tcbs", "default").put({
            "access_token": jwt, "expires_at": expires_at,
            "refresh_token": "", "refresh_expires_at": 0.0, "obtained_at": now,
        })
    except Exception:  # noqa: BLE001
        logger.debug("Could not share TCBS token to vnstock store")


def token() -> str | None:
    """The JWT, newest wins: ``TCBS_TOKEN`` env → the newer of own file / vnstock store."""
    env = os.environ.get("TCBS_TOKEN")
    if env:
        return env
    own = _read_auth()
    own_token, own_at = own.get("token"), float(own.get("signed_in_at", 0))
    vn_token, vn_at = _vnstock_session()
    if vn_token and vn_at > own_at:
        _write_auth({"token": vn_token, "signed_in_at": vn_at})
        return vn_token
    return own_token or vn_token


def signed_in() -> bool:
    return token() is not None


def _error_text(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    if isinstance(body, dict):
        for key in ("message", "error_description", "error", "msg"):
            if isinstance(body.get(key), str):
                return body[key]
    return f"HTTP {response.status_code}"


def sign_in(api_key: str, otp: str) -> dict:
    """Exchange a TCInvest API key and a Smart OTP for a JWT and keep it.

    Returns what was kept: the sign-in time and, when TCBS says, the API key's
    expiry. Raises VendorNotConfiguredError when TCBS refuses, and
    VendorUnavailableError when it cannot be reached.
    """
    api_key, otp = api_key.strip(), otp.strip()
    if not api_key or not otp:
        raise VendorNotConfiguredError("TCBS sign-in needs both the API key and a Smart OTP.")
    try:
        response = requests.post(f"{base_url()}{TOKEN_PATH}", timeout=TIMEOUT,
                                 json={"apiKey": api_key, "otp": otp})
    except requests.RequestException as exc:
        raise VendorUnavailableError(f"Could not reach TCBS to sign in ({type(exc).__name__}).") from None
    if response.status_code != 200:
        raise VendorNotConfiguredError(f"TCBS did not sign you in ({_error_text(response)}).")
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("token"), str) or not body["token"]:
        raise VendorUnavailableError("TCBS's answer to the sign-in could not be read; try again.")
    now = time.time()
    record = {"token": body["token"], "signed_in_at": now, "api_key": api_key, "api_key_expires": api_key_expiry(api_key)}
    _write_auth(record)
    _share_to_vnstock(body["token"], now)
    return record


def api_key_expiry(api_key: str) -> str | None:
    """When the API key expires, as TCBS reports it, or None when it does not say."""
    try:
        response = requests.post(f"{base_url()}{APIKEY_INFO_PATH}", timeout=TIMEOUT, json={"apiKey": api_key})
        body = response.json() if response.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        return None
    expires = body.get("expireDate") if isinstance(body, dict) else None
    return expires if isinstance(expires, str) else None


def sign_out() -> bool:
    """Forget the sign-in. Returns whether there was one. TCBS has no revoke endpoint."""
    had = bool(_read_auth().get("token"))
    if AUTH_FILE.exists():
        AUTH_FILE.unlink()
    return had


# --- requests ---------------------------------------------------------------------

def _get(path: str, params: dict) -> dict:
    """A signed GET, with every failure typed for the router.

    A refused token is a configuration problem (sign in again), a throttle or an
    outage is the vendor's, and a 404 is TCBS saying it has nothing.
    """
    jwt = token()
    if not jwt:
        raise VendorNotConfiguredError(LOGIN_HINT)
    try:
        response = requests.get(f"{base_url()}{path}", params=params, timeout=TIMEOUT,
                                headers={"Authorization": f"Bearer {jwt}", "Accept": "application/json",
                                         "Content-Type": "application/json"})
    except requests.RequestException as exc:
        raise VendorUnavailableError(f"TCBS request failed: {type(exc).__name__}") from None
    if response.status_code in (401, 403):
        raise VendorNotConfiguredError(
            f"TCBS refused the sign-in ({_error_text(response)}); run `tradingagents login tcbs` again.")
    if response.status_code == 404:
        return {}
    if response.status_code == 429 or response.status_code >= 500:
        raise VendorUnavailableError(f"TCBS could not answer ({_error_text(response)})")
    if response.status_code != 200:
        raise VendorUnavailableError(f"TCBS answered {_error_text(response)} for {path}")
    try:
        body = response.json()
    except ValueError:
        raise VendorUnavailableError(f"TCBS's answer for {path} was not JSON") from None
    return body if isinstance(body, dict) else {}


# --- OHLCV ------------------------------------------------------------------------

def _bars_frame(body: dict) -> pd.DataFrame:
    """TCBS's bars as the ``Date, Open, High, Low, Close, Volume`` frame the indicators read."""
    rows = body.get("data") if isinstance(body, dict) else None
    if not isinstance(rows, list) or not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    columns = {"tradingDate": "Date", "open": "Open", "high": "High", "low": "Low",
               "close": "Close", "volume": "Volume"}
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        return pd.DataFrame()
    frame = frame[list(columns)].rename(columns=columns)
    # Bars are stamped at UTC midnight-ish of the Hanoi session; keep the local date.
    frame["Date"] = pd.to_datetime(frame["Date"], errors="coerce", utc=True).dt.tz_convert(
        "Asia/Ho_Chi_Minh").dt.tz_localize(None).dt.normalize()
    frame = frame.dropna(subset=["Date"]).sort_values("Date").drop_duplicates("Date", keep="last")
    return frame.reset_index(drop=True)


def fetch_bars(code: str, kind: str, to: datetime | None = None, count_back: int = COUNT_BACK) -> pd.DataFrame:
    """Daily bars ending at ``to`` (now by default), the latest ``count_back`` of them."""
    to_epoch = int((to or datetime.now()).timestamp())
    body = _get(BARS_PATH, {"ticker": code, "type": kind, "resolution": "D",
                            "to": to_epoch, "countBack": count_back})
    return _bars_frame(body)


def load_ohlcv(symbol: str, as_of_date: str, fill_gaps: bool = True) -> pd.DataFrame:
    """Daily OHLCV up to ``as_of_date``, cached per symbol like the Yahoo loader.

    One download of the latest five years serves a day's calls; rows after
    ``as_of_date`` are dropped so a backtest never reads a later price.
    """
    code, kind = vn_symbol(symbol)
    if kind == "futures":
        raise NoMarketDataError(symbol, code, "TCBS serves no bars for a VN30 future; vnstock does")
    canonical = code if kind == "stock" else f"^{code}"
    safe_symbol = safe_ticker_component(canonical)
    config = get_config()
    as_of_dt = pd.to_datetime(as_of_date).normalize()
    now = pd.Timestamp.today()

    os.makedirs(config["data_cache_dir"], exist_ok=True)
    data_file = os.path.join(config["data_cache_dir"], f"{safe_symbol}-TCBS-data.csv")

    data = None
    if os.path.exists(data_file):
        cached = pd.read_csv(data_file, on_bad_lines="skip", encoding="utf-8")
        if not cached.empty and "Close" in cached.columns and _cache_is_fresh(data_file, as_of_dt, now):
            data = cached

    if data is None:
        downloaded = fetch_bars(code, kind)
        if downloaded.empty:
            raise NoMarketDataError(symbol, canonical, "TCBS has no price bars for it")
        replace_file(data_file, lambda temp: downloaded.to_csv(temp, index=False, encoding="utf-8"))
        data = downloaded

    data = _clean_dataframe(data)
    data = data[data["Date"] <= as_of_dt]
    if data.empty or data["Close"].notna().sum() == 0:
        raise NoMarketDataError(symbol, canonical, f"no closed bar on or before {as_of_date}")
    data = _fill_price_gaps(data) if fill_gaps else data.dropna(subset=["Close"]).copy()
    _assert_ohlcv_not_stale(data, as_of_date, symbol, canonical)
    return data


def get_stock_data(
    symbol: Annotated[str, "ticker symbol of the company"],
    start_date: Annotated[str, "Start date in yyyy-mm-dd format"],
    end_date: Annotated[str, "End date in yyyy-mm-dd format"],
) -> str:
    """OHLCV between the dates as CSV, prices in VND. A window ending today also
    carries the day's quote: ceiling, floor, reference and foreign flows."""
    start_dt = pd.to_datetime(datetime.strptime(start_date, "%Y-%m-%d"))
    datetime.strptime(end_date, "%Y-%m-%d")
    code, kind = vn_symbol(symbol)
    data = load_ohlcv(symbol, end_date, fill_gaps=False)
    data = data[data["Date"] >= start_dt].copy()
    if data.empty:
        raise NoMarketDataError(symbol, code, f"no bars between {start_date} and {end_date}")
    for col in ("Open", "High", "Low", "Close"):
        data[col] = data[col].round(2)
    data["Date"] = data["Date"].dt.strftime("%Y-%m-%d")
    label = code if code == symbol.strip().upper() else f"{code} (from {symbol})"
    out = (f"# Stock data for {label} from {start_date} to {end_date} (TCBS, prices in VND)\n"
           f"# Total records: {len(data)}\n\n" + data.to_csv(index=False))
    if kind == "stock" and not is_historical(end_date):
        try:
            out += "\n" + quote_snapshot(code)
        except (VendorNotConfiguredError, VendorUnavailableError, NoMarketDataError) as exc:
            logger.warning("TCBS quote for %s not added to the price data: %s", code, exc)
    return out


def get_indicators(
    symbol: Annotated[str, "ticker symbol of the company"],
    indicator: Annotated[str, "technical indicator to get the analysis and report of"],
    as_of_date: Annotated[str, "The current trading date you are trading on, YYYY-mm-dd"],
    look_back_days: Annotated[int, "how many days to look back"],
) -> str:
    """An indicator window over TCBS bars, computed by vnstock_quant when it will, else stockstats."""
    from tradingagents.dataflows.vendors.vnstock_quant_engine import indicator_window

    vn_symbol(symbol)  # a symbol TCBS cannot serve is reported before any request
    return indicator_window(symbol, indicator, as_of_date, look_back_days, load_ohlcv)


# --- the day's quote ------------------------------------------------------------------

def _number(value):
    try:
        return None if value is None or value == "" else float(value)
    except (TypeError, ValueError):
        return None


def _fmt(value, unit: str = "") -> str | None:
    number = _number(value)
    if number is None:
        return None
    text = f"{number:,.0f}" if number == int(number) else f"{number:,.2f}"
    return f"{text} {unit}".strip()


def _change(quote: dict) -> str | None:
    change, percent = _number(quote.get("change")), _number(quote.get("changePercent"))
    if change is None:
        return None
    return f"{change:+,.0f} VND" + (f" ({percent:+.2f}%)" if percent is not None else "")


def fetch_quote(code: str) -> tuple[dict, str | None]:
    """The day's quote for ``code`` and the trading date TCBS stamps it with."""
    body = _get(QUOTES_PATH, {"tickers": code})
    rows = body.get("data") if isinstance(body, dict) else None
    quote = next((r for r in rows or [] if isinstance(r, dict) and str(r.get("symbol", "")).upper() == code), None)
    return quote or {}, body.get("tradingDate") if isinstance(body, dict) else None


def fetch_security(code: str) -> dict:
    """The listing record for ``code``: issuer, board, listed quantity, foreign room."""
    # Without ``fields=all`` the listing comes back as its internal id only.
    body = _get(SECURITIES_PATH, {"filter": f"symbol={code}", "fields": "all"})
    rows = body.get("content") if isinstance(body, dict) else None
    return next((r for r in rows or [] if isinstance(r, dict) and str(r.get("symbol", "")).upper() == code), {})


def list_symbols(basket: str = "VN30") -> list[dict]:
    """Every listing in a basket with its day's quote: ``symbol``, ``price`` (last match),
    ``change_percent``, ``volume``, ``ceiling``, ``floor``, ``reference``. Sorted by symbol."""
    key = basket.strip().upper().replace("-", "").replace("_", "")
    if key not in BASKETS:
        raise ValueError(f"Unknown basket {basket!r}; one of {', '.join(BASKETS)}")
    body = _get(QUOTES_PATH, {"index": BASKETS[key]})
    rows = body.get("data") if isinstance(body, dict) else None
    if not rows:
        raise NoMarketDataError(basket, key, "TCBS returned no listings for the basket")
    out = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("symbol"):
            continue
        out.append({"symbol": str(row["symbol"]).upper(), "price": _number(row.get("matchPrice")),
                    "change_percent": _number(row.get("changePercent")), "volume": _number(row.get("totalVol")),
                    "ceiling": _number(row.get("ceilPrice")), "floor": _number(row.get("floorPrice")),
                    "reference": _number(row.get("refPrice"))})
    return sorted(out, key=lambda r: r["symbol"])


def quote_snapshot(code: str) -> str:
    """The day's quote and listing facts as lines the analysts can read."""
    quote, trading_date = fetch_quote(code)
    security = fetch_security(code)
    if not quote and not security:
        raise NoMarketDataError(code, code, "TCBS has no quote or listing for it")
    info = security.get("securitiesInfo") if isinstance(security.get("securitiesInfo"), dict) else {}
    listed = _number(info.get("listingQtty"))
    last = _number(quote.get("matchPrice"))
    market_cap = listed * last if listed is not None and last is not None else None
    foreign_buy, foreign_sell = _number(quote.get("buyForeignQtty")), _number(quote.get("sellForeignQtty"))
    net_foreign = (foreign_buy - foreign_sell) if foreign_buy is not None and foreign_sell is not None else None
    fields = [
        ("Name", (security.get("issuerName") or "").strip() or None),
        ("Exchange", _EXCHANGES.get(str(security.get("tradePlace")), security.get("tradePlace"))),
        ("Trading date", trading_date),
        ("Last price", _fmt(quote.get("matchPrice"), "VND")),
        ("Change", _change(quote)),
        ("Reference price", _fmt(quote.get("refPrice"), "VND")),
        ("Ceiling price", _fmt(quote.get("ceilPrice"), "VND")),
        ("Floor price", _fmt(quote.get("floorPrice"), "VND")),
        ("Open / High / Low", None if _number(quote.get("open")) is None else
         f"{_fmt(quote.get('open'))} / {_fmt(quote.get('high'))} / {_fmt(quote.get('low'))} VND"),
        ("Average price", _fmt(quote.get("avg"), "VND")),
        ("Volume", _fmt(quote.get("totalVol"), "shares")),
        ("Value", _fmt(quote.get("totalVal"), "VND")),
        ("Best bid / ask", None if _number(quote.get("bidPrice01")) is None else
         f"{_fmt(quote.get('bidPrice01'))} x {_fmt(quote.get('bidQtty01'))} / "
         f"{_fmt(quote.get('offerPrice01'))} x {_fmt(quote.get('offerQtty01'))}"),
        ("Foreign buy / sell", None if foreign_buy is None else
         f"{_fmt(foreign_buy)} / {_fmt(foreign_sell)} shares (net {net_foreign:+,.0f})"),
        ("Foreign room remaining", _fmt(info.get("currentRoom"), "shares")),
        ("Listed shares", _fmt(listed, "shares")),
        ("Market cap", _fmt(market_cap, "VND")),
        ("Trading lot", _fmt(info.get("tradeLot") if info.get("tradeLot") is not None else info.get("tradeUnit"), "shares")),
        ("Par value", _fmt(security.get("parValue"), "VND")),
        ("Max margin ratio", info.get("securedRatioMax")),
        ("Status", {"001": "normal", "002": "suspended"}.get(str(info.get("status")), info.get("status"))),
    ]
    lines = [f"{label}: {value}" for label, value in fields if value is not None]
    if not lines:
        raise NoMarketDataError(code, code, "TCBS quote has no usable fields")
    return f"# TCBS market snapshot for {code} (today's session; daily price limit ±7% HOSE, ±10% HNX, ±15% UPCOM)\n" + "\n".join(lines)


def get_fundamentals(
    ticker: Annotated[str, "ticker symbol of the company"],
    as_of_date: Annotated[str, "analysis date in YYYY-MM-DD format"] = None,
) -> str:
    """The listing and the day's quote, for a run dated today. TCBS serves no
    statements or ratios; a run dated in the past is told the snapshot is withheld."""
    code, kind = vn_symbol(ticker)
    if kind != "stock":
        raise NoMarketDataError(ticker, code, "an index or a future has no company fundamentals")
    withheld = withhold_live_profile(as_of_date, code)
    if withheld:
        return withheld
    return f"# Company Fundamentals for {code}\n\n" + quote_snapshot(code)


# --- the person's book ----------------------------------------------------------------

def token_claims() -> dict:
    """The claims in the signed-in JWT, read without verification: TCBS issued it and
    the API verifies it; here it only names the account (``custodyID``) and expiry."""
    jwt = token()
    if not jwt or jwt.count(".") != 2:
        return {}
    payload = jwt.split(".")[1]
    try:
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (ValueError, UnicodeDecodeError):
        return {}
    return claims if isinstance(claims, dict) else {}


def custody_code() -> str:
    """The custody account the sign-in belongs to (``105C...``), from the token."""
    code = os.environ.get("TCBS_CUSTODY_CODE") or token_claims().get("custodyID")
    if not code:
        raise VendorNotConfiguredError("The TCBS sign-in names no custody account; set TCBS_CUSTODY_CODE "
                                       "(the 105C... number) or sign in again.")
    return str(code)


# Sub-account types that hold listed stock; a derivative account holds futures.
STOCK_ACCOUNT_TYPES = ("NORMAL", "MARGIN")


def sub_accounts() -> list[dict]:
    """The stock sub-accounts of the signed-in custody account: ``accountNo``,
    ``accountType``, ``accountName``, ``status``. ``TCBS_ACCOUNT_NO`` (comma-separated)
    names them directly and skips the profile request."""
    named = os.environ.get("TCBS_ACCOUNT_NO")
    if named:
        return [{"accountNo": a.strip(), "accountType": "NORMAL", "accountName": a.strip(), "status": "ACTIVE"}
                for a in named.split(",") if a.strip()]
    body = _get(PROFILE_PATH.format(custody=custody_code()), {"fields": "basicInfo,bankSubAccounts"})
    accounts = body.get("bankSubAccounts") if isinstance(body, dict) else None
    if not isinstance(accounts, list):
        raise NoMarketDataError("portfolio", custody_code(), "TCBS returned no sub-accounts for the custody account")
    return [a for a in accounts if isinstance(a, dict) and a.get("accountNo")
            and str(a.get("accountType", "")).upper() in STOCK_ACCOUNT_TYPES]


# TCBS security types in a holdings row: common stock is what a run analyses.
STOCK_SEC_TYPE = "001"


def holdings(account_no: str) -> list[dict]:
    """The securities held in a sub-account.

    TCBS answers with a ``stock`` list (the documentation shows ``assets``; both are
    read) whose rows carry the total quantity (``totalQtty``), the part that can be
    sold now (``availableTrading``), the part still settling (``t0``, ``t1``, ``t2``),
    the part pledged for margin (``mortgaged``), the cost price and the current
    price, in VND. Each row here: ``symbol``, ``secType``, ``stock`` (whether it is
    common stock), ``quantity``, ``available``, ``settling``, ``mortgaged``,
    ``avgPrice``, ``currentPrice``, ``marketValue``.
    """
    body = _get(HOLDINGS_PATH.format(account=account_no), {})
    rows = (body.get("stock") if isinstance(body, dict) and isinstance(body.get("stock"), list)
            else body.get("assets") if isinstance(body, dict) else None)
    out = []
    for a in rows or []:
        if not isinstance(a, dict) or not a.get("symbol"):
            continue
        quantity = _number(a.get("totalQtty"))
        if quantity is None:
            parts = [_number(a.get(k)) or 0 for k in ("availableTrading", "t0", "t1", "t2", "blocked", "mortgaged")]
            quantity = sum(parts) if any(k in a for k in ("availableTrading", "t0")) else _number(a.get("quantity"))
        if not quantity:
            continue
        price = _number(a.get("currentPrice"))
        cost = _number(a.get("costPrice"))
        if cost is None:
            cost = _number(a.get("avgPrice"))
        value = _number(a.get("marketValue"))
        if value is None and price is not None:
            value = price * quantity
        sec_type = str(a.get("secType") or STOCK_SEC_TYPE)
        out.append({"symbol": str(a["symbol"]).upper(), "secType": sec_type, "stock": sec_type == STOCK_SEC_TYPE,
                    "quantity": quantity, "available": _number(a.get("availableTrading")),
                    "settling": sum(_number(a.get(k)) or 0 for k in ("t0", "t1", "t2")),
                    "mortgaged": _number(a.get("mortgaged")) or 0,
                    "avgPrice": cost, "currentPrice": price, "marketValue": value})
    return out


MATCHING_PATH = "/aion/v1/accounts/{account}/matching-details"
_MATCH_PAGES = 20


def _price_vnd(value) -> float | None:
    """A price in VND; a figure under 1,000 is read as thousands, as some TCBS answers quote it."""
    v = _number(value)
    return None if v is None else (v * 1000 if 0 < v < 1000 else v)


def matching_details(account_no: str) -> list[dict]:
    """The sub-account's matched trades as TCBS keeps them (the day's, until its overnight
    processing): each ``{account, order_id, trade_id, side, symbol, order_shares, order_price,
    shares, price, time}``, prices in VND, side "buy" or "sell"."""
    out, page = [], 0
    while page < _MATCH_PAGES:
        body = _get(MATCHING_PATH.format(account=account_no), {"pageIndex": page, "pageSize": 100} if page else {})
        rows = body.get("data") if isinstance(body, dict) else None
        rows = [r for r in rows or [] if isinstance(r, dict) and r.get("symbol")]
        for r in rows:
            out.append({"account": account_no, "order_id": str(r.get("orderId") or ""), "trade_id": str(r.get("tradeId") or ""),
                        "side": {"B": "buy", "S": "sell"}.get(str(r.get("side", "")).upper()[:1], str(r.get("side"))),
                        "symbol": str(r["symbol"]).upper(), "order_shares": _number(r.get("quoteQtty")),
                        "order_price": _price_vnd(r.get("quotePrice")), "shares": _number(r.get("qtty")),
                        "price": _price_vnd(r.get("price")), "time": str(r.get("timeExec") or "")})
        total = _number(body.get("totalCount")) if isinstance(body, dict) else None
        if not rows or total is None or len(out) >= total:
            break
        page += 1
    return out


@functools.lru_cache(maxsize=256)
def order_time(account_no: str, order_id: str) -> str:
    """When the order was placed, as TCBS writes ``txtime``; empty when it cannot be read."""
    try:
        body = _get(f"/aion/v1/accounts/{account_no}/orders/{order_id}", {})
    except (VendorUnavailableError, VendorNotConfiguredError, NoMarketDataError) as exc:
        logger.warning("TCBS order %s unavailable: %s", order_id, exc)
        return ""
    data = body.get("data") if isinstance(body, dict) else None
    row = data[0] if isinstance(data, list) and data else data
    return str(row.get("txtime") or "") if isinstance(row, dict) else ""


def all_matches() -> list[dict]:
    """The matched trades of every stock sub-account, each once (by trade id), with when each order
    was placed (``order_time``)."""
    seen, out = set(), []
    for account in sub_accounts():
        for m in matching_details(str(account["accountNo"])):
            key = (m["account"], m["trade_id"] or (m["order_id"], m["time"], m["shares"], m["price"]))
            if key not in seen:
                seen.add(key)
                out.append({**m, "order_time": order_time(m["account"], m["order_id"]) if m["order_id"] else ""})
    return out


def cash(account_no: str) -> float | None:
    """The sub-account's cash balance in VND, or None when TCBS reports none."""
    body = _get(CASH_PATH.format(account=account_no), {})
    rows = body.get("data") if isinstance(body, dict) else None
    row = next((r for r in rows or [] if isinstance(r, dict)), None)
    return _number(row.get("cashBalance")) if row else None


DERIVATIVES_STATUS_PATH = "/khronos/v1/account/status"
DERIVATIVES_POSITIONS_PATH = "/khronos/v1/account/portfolio/status"


def derivatives_account() -> dict | None:
    """The derivative sub-account's cash and margin, and its open futures positions, or
    None when the custody account has no derivative sub-account.

    TCBS answers the positions call with totals when nothing is open; a list, under
    ``data`` or a list-valued key inside it, carries the open positions."""
    profile = _get(PROFILE_PATH.format(custody=custody_code()), {"fields": "basicInfo,bankSubAccounts"})
    accounts = profile.get("bankSubAccounts") if isinstance(profile, dict) else None
    sub = next((a for a in accounts or [] if isinstance(a, dict)
                and str(a.get("accountType", "")).upper() == "DERIVATIVE" and a.get("accountNo")), None)
    if sub is None:
        return None
    params = {"accountId": custody_code(), "subAccountId": str(sub["accountNo"])}
    status = (_get(DERIVATIVES_STATUS_PATH, {**params, "getType": 0}) or {}).get("data") or {}
    answer = (_get(DERIVATIVES_POSITIONS_PATH, params) or {}).get("data")
    rows = answer if isinstance(answer, list) else next(
        (v for v in (answer or {}).values() if isinstance(v, list)), []) if isinstance(answer, dict) else []
    positions = []
    for r in rows:
        if not isinstance(r, dict) or not r.get("symbol"):
            continue
        net = _number(r.get("net"))
        if net is None:
            net = (_number(r.get("receive")) or 0) - (_number(r.get("deliver")) or 0)
        if not net:
            continue
        hnx = str(r["symbol"]).upper()
        positions.append({"symbol": contract_from_hnx(hnx) or hnx, "hnx_code": hnx, "net": net,
                          "avgPrice": _number(r.get("avg_remain")), "lastPrice": _number(r.get("lastPrice")),
                          "unrealized": _number(r.get("vmValue")), "margin": _number(r.get("mrValue")),
                          "expiry": str(r.get("duedate") or "")})
    return {"accountNo": str(sub["accountNo"]), "cash": _number(status.get("cash")),
            "available": _number(status.get("avaiCash")), "initial_margin": _number(status.get("im")),
            "variation_margin": _number(status.get("vm")), "margin_required": _number(status.get("mrRequire")),
            "positions": positions}


def book() -> dict:
    """Everything the decision agents and the CLI read about the account: the stock
    sub-accounts, each with its holdings and cash, and the totals across them.

    Raises VendorNotConfiguredError without a sign-in and VendorUnavailableError
    when TCBS cannot answer; a sub-account whose holdings cannot be read is listed
    with the error so a partial book is never passed off as the whole one.
    """
    accounts = []
    for account in sub_accounts():
        number = str(account["accountNo"])
        entry = {"accountNo": number, "accountType": account.get("accountType"), "accountName": account.get("accountName"),
                 "holdings": [], "cash": None, "error": None}
        try:
            entry["holdings"] = holdings(number)
            entry["cash"] = cash(number)
        except (VendorUnavailableError, NoMarketDataError) as exc:
            entry["error"] = str(exc)
        accounts.append(entry)
    try:
        derivatives = derivatives_account()
    except (VendorUnavailableError, NoMarketDataError) as exc:
        derivatives = {"error": str(exc)}
    return {"custody": custody_code(), "accounts": accounts, "derivatives": derivatives,
            "token_expires_at": token_claims().get("exp")}


def portfolio():
    """The signed-in account's book as a ``PortfolioContext`` for a run: positions
    summed across the stock sub-accounts (average price weighted by quantity),
    cash summed, in VND. Raises when any sub-account could not be read, since a
    partial book would misstate the position."""
    return portfolio_from_book(book())


def portfolio_from_book(data: dict):
    """``portfolio()`` from a book already read with ``book()``, for a caller that keeps the book and
    should not read the account twice. Raises the same ``VendorUnavailableError`` on a partial book."""
    from tradingagents.portfolio import PortfolioContext, Position

    failed = [a for a in data["accounts"] if a["error"]]
    if failed:
        message = "TCBS could not serve the whole book: " + "; ".join(f"{a['accountNo']}: {a['error']}" for a in failed)
        if all("Se info not found" in a["error"] for a in failed) and len(failed) == len(data["accounts"]):
            # Seen for every sub-account at once while TCBS runs its overnight processing.
            message += (". Every sub-account answered so at once, as TCBS does while it processes the day "
                        "overnight; try again in the morning, or pass a JSON portfolio.")
        raise VendorUnavailableError(message)
    totals: dict[str, dict] = {}
    cash_total, any_cash = 0.0, False
    for account in data["accounts"]:
        if account["cash"] is not None:
            cash_total, any_cash = cash_total + account["cash"], True
        for h in account["holdings"]:
            if not h["stock"]:
                continue      # a bond or fund certificate is not a position the agents size
            slot = totals.setdefault(h["symbol"], {"quantity": 0.0, "cost": 0.0, "priced": 0.0})
            slot["quantity"] += h["quantity"]
            if h["avgPrice"] is not None:
                slot["cost"] += h["avgPrice"] * h["quantity"]
                slot["priced"] += h["quantity"]
    positions = [Position(ticker=symbol, quantity=slot["quantity"],
                          average_price=(slot["cost"] / slot["priced"]) if slot["priced"] else None)
                 for symbol, slot in sorted(totals.items())]
    derivatives = data.get("derivatives") or {}
    for p in derivatives.get("positions") or []:     # a net short is a negative quantity, in contracts
        positions.append(Position(ticker=p["symbol"], quantity=p["net"], average_price=p["avgPrice"]))
    return PortfolioContext(cash=cash_total if any_cash else None, currency="VND", positions=positions)


# --- is it a Vietnamese listing? ---------------------------------------------------------

@functools.lru_cache(maxsize=512)
def listing_code(ticker: str) -> str | None:
    """The exchange code when ``ticker`` is a Vietnamese listing, else None.

    ``FPT.VN`` names Viet Nam itself. A bare code (``FPT``, but also ``NVDA``) is
    one only when a Vietnamese source lists it: TCBS when signed in, else
    vnstock when installed. With neither, a bare code is not read as Vietnamese,
    since most bare codes are US tickers; write it as ``FPT.VN``.
    """
    try:
        code, kind = vn_symbol(ticker)
    except NoMarketDataError:
        return None
    if kind == "futures":
        return code
    if kind != "stock":
        return None
    if ticker.strip().upper().endswith(_VN_SUFFIXES):
        return code
    if signed_in():
        try:
            return code if fetch_security(code) else None
        except (VendorUnavailableError, VendorNotConfiguredError, NoMarketDataError) as exc:
            logger.warning("TCBS could not say whether %s is listed: %s", code, exc)
    try:
        import vnstock

        overview = vnstock.Reference(source="fhsc").company(code).overview()
        return code if len(overview) and str(overview.iloc[0].get("symbol", "")).upper() == code else None
    except Exception as exc:  # noqa: BLE001 — without a source a bare code stays unresolved
        logger.debug("vnstock could not say whether %s is listed: %s", code, exc)
    return None
