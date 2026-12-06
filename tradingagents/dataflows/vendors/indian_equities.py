"""Exchange-first transport and validated data for exchange-qualified Indian equities."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta
from functools import lru_cache
from math import isfinite
from time import monotonic
from typing import Any

import pandas as pd
import requests
import yfinance as yf

from tradingagents.dataflows.date_window import MAX_MARKET_DATA_AGE_DAYS, is_historical
from tradingagents.dataflows.exchange_config import (
    BSE_MCP_CODE_TOOL,
    BSE_MCP_QUOTE_TOOL,
    CASH_SESSION_CLOSE,
    CASH_SESSION_OPEN,
    EXCHANGE_TIMEOUT_SECONDS,
    HISTORY_CACHE_SECONDS,
    INDIA_TZ,
    NSE_HISTORY_TOOL,
    NSE_QUOTE_TOOL,
    OFF_SESSION_QUOTE_MAX_AGE_DAYS,
    QUOTE_MAX_AGE_MINUTES,
    ExchangeConfig,
    exchange_config,
)
from tradingagents.dataflows.symbols import normalize_symbol

logger = logging.getLogger(__name__)
_OHLCV = {
    "date": "Date",
    "open": "Open",
    "high": "High",
    "low": "Low",
    "close": "Close",
    "volume": "Volume",
}


async def _mcp_call(endpoint: str, tool: str, arguments: dict) -> Any:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with asyncio.timeout(EXCHANGE_TIMEOUT_SECONDS):
        async with (
            streamablehttp_client(endpoint) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            result = await session.call_tool(tool, arguments)
            if result.isError:
                raise ValueError(f"Market data MCP tool {tool} returned an error")
            if result.structuredContent is not None:
                return result.structuredContent
            return json.loads(next(block.text for block in result.content if block.type == "text"))


def _bse_call(config: ExchangeConfig, kind: str, symbol: str, **parameters: str) -> dict:
    response = requests.get(
        f"{config.bse_url}/{kind}",
        params={"symbol": symbol, **parameters},
        headers={"Authorization": f"Bearer {config.bse_token}"} if config.bse_token else {},
        timeout=EXCHANGE_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()


async def _bse_mcp_quote(endpoint: str, symbol: str) -> tuple[object, datetime]:
    numeric_symbol = bool(re.fullmatch(r"[0-9]{6}", symbol))
    if numeric_symbol:
        code = symbol
    elif re.fullmatch(r"[A-Z0-9][A-Z0-9&_-]*", symbol):
        code = str(await _mcp_call(endpoint, BSE_MCP_CODE_TOOL, {"scripname": symbol}))
    else:
        raise ValueError("Unsupported BSE listing identifier")
    if not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("BSE MCP did not return a scrip code")

    quote = await _mcp_call(endpoint, BSE_MCP_QUOTE_TOOL, {"scripcode": code})
    if str(quote["scripcode"]) != code or (
        not numeric_symbol and str(quote["symbol"]).upper() != symbol
    ):
        raise ValueError("BSE MCP returned a different listing")
    stamp = datetime.strptime(quote["as_on"], "%d %b %y | %H:%M").replace(tzinfo=INDIA_TZ)
    return quote["LTP"], stamp


def indian_listing(symbol: str) -> tuple[str, str] | None:
    canonical = normalize_symbol(symbol)
    if canonical.endswith(".NS"):
        return canonical, "NSE"
    if canonical.endswith(".BO"):
        return canonical, "BSE"
    return None


async def _nse_history(endpoint: str, ticker: str, start: pd.Timestamp, end: pd.Timestamp) -> list:
    rows: list = []
    cursor = end
    while cursor >= start:
        response = await _mcp_call(
            endpoint,
            NSE_HISTORY_TOOL,
            {"symbol": ticker, "months": 3, "endDate": cursor.date().isoformat()},
        )
        if response.get("symbol") != ticker or not response.get("data"):
            raise ValueError("NSE returned no history for the requested symbol")
        chunk = response["data"]
        if any(row.get("symbol") != ticker for row in chunk):
            raise ValueError("NSE returned history for a different symbol")
        rows.extend(chunk)
        earliest = min(pd.Timestamp(row["date"]) for row in chunk)
        if earliest <= start:
            break
        if cursor - earliest < pd.Timedelta(days=60) and not response.get("next_end_date"):
            # A short page may be the first listing date. Never extend it using another source.
            break
        next_cursor = (
            pd.Timestamp(response["next_end_date"])
            if response.get("next_end_date")
            else earliest - pd.Timedelta(days=1)
        )
        if pd.isna(next_cursor) or next_cursor >= cursor:
            raise ValueError("NSE history pagination did not move backwards")
        cursor = next_cursor
    return rows


@lru_cache(maxsize=128)
def _exchange_history(
    canonical: str,
    exchange: str,
    config: ExchangeConfig,
    start_date: str,
    end_date: str,
    cache_window: int,
) -> pd.DataFrame:
    start, end = pd.Timestamp(start_date), pd.Timestamp(end_date)
    if exchange == "NSE":
        rows = asyncio.run(_nse_history(config.nse_history_url, canonical[:-3], start, end))
        source = "NSE Bhavcopy MCP"
        basis = "unadjusted"
    else:
        response = _bse_call(config, "history", canonical[:-3], start=start_date, end=end_date)
        if response.get("symbol") != canonical[:-3] or response.get("exchange") != exchange:
            raise ValueError("BSE feed returned history for a different listing")
        rows = response["data"]
        source = "Configured BSE feed"
        basis = response["price_basis"]
        if basis not in {"adjusted", "unadjusted"}:
            raise ValueError("BSE feed did not identify its price basis")
    frame = pd.DataFrame(rows).rename(columns=_OHLCV)[list(_OHLCV.values())].copy()
    frame["Date"] = pd.to_datetime(frame["Date"], errors="coerce")
    for field in list(_OHLCV.values())[1:]:
        frame[field] = pd.to_numeric(frame[field], errors="coerce")
    frame = frame.replace([float("inf"), -float("inf")], float("nan")).dropna()
    frame = (
        frame[
            frame["Date"].between(start, end)
            & frame[["Open", "High", "Low", "Close"]].gt(0).all(axis=1)
            & frame["Volume"].ge(0)
        ]
        .drop_duplicates("Date")
        .sort_values("Date")
        .reset_index(drop=True)
    )
    if frame.empty or (end - frame["Date"].iloc[-1]).days > MAX_MARKET_DATA_AGE_DAYS:
        raise ValueError("Exchange history is missing or stale")
    frame.attrs.update(source=source, exchange=exchange, price_basis=basis)
    return frame


def preferred_history(symbol: str, start: str, end: str) -> pd.DataFrame | None:
    listing = indian_listing(symbol)
    if listing is None:
        return None
    canonical, exchange = listing
    config = exchange_config()
    if not (config.nse_enabled if exchange == "NSE" else config.bse_url):
        return None
    try:
        return _exchange_history(
            canonical, exchange, config, start, end, int(monotonic() // HISTORY_CACHE_SECONDS)
        ).copy()
    except Exception as exc:
        logger.warning(
            "%s history unavailable for %s (%s)", exchange, canonical, type(exc).__name__
        )
        return None


def _quote_timestamp(raw: object) -> datetime:
    if isinstance(raw, datetime) and raw.tzinfo is not None:
        return raw.astimezone(INDIA_TZ)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return datetime.fromtimestamp(raw, INDIA_TZ)
    if not isinstance(raw, str):
        raise ValueError("Quote timestamp missing")
    value = datetime.fromisoformat(raw)
    return value.replace(tzinfo=INDIA_TZ) if value.tzinfo is None else value.astimezone(INDIA_TZ)


def _validated_quote(
    price: Any,
    timestamp: object,
    canonical: str,
    exchange: str,
    source: str,
    fallback: bool,
) -> dict:
    price = float(price)
    stamp = _quote_timestamp(timestamp)
    now = datetime.now(INDIA_TZ)
    market_hours = now.weekday() < 5 and CASH_SESSION_OPEN <= now.time() <= CASH_SESSION_CLOSE
    cutoff = (
        timedelta(minutes=QUOTE_MAX_AGE_MINUTES)
        if market_hours
        else timedelta(days=OFF_SESSION_QUOTE_MAX_AGE_DAYS)
    )
    age = now - stamp
    if not isfinite(price) or price <= 0 or age < timedelta(0) or age > cutoff:
        raise ValueError("Quote is invalid, stale or from the future")
    return {
        "symbol": canonical,
        "exchange": exchange,
        "price": price,
        "observed_at": stamp.isoformat(),
        "observed_on": stamp.date().isoformat(),
        "source": source,
        "status": "available",
        "fallback": fallback,
        "price_basis": "unadjusted",
        "quote_type": "delayed" if market_hours else "last_session",
    }


def equity_quote(symbol: str) -> dict:
    listing = indian_listing(symbol)
    if listing is None:
        raise ValueError("Provide an exchange-qualified NSE (.NS) or BSE (.BO) listing")
    canonical, exchange = listing
    config = exchange_config()
    primary = (
        config.nse_enabled
        if exchange == "NSE"
        else bool(config.bse_url or config.bse_mcp_quote_url)
    )
    if primary:
        try:
            if exchange == "NSE":
                response = asyncio.run(
                    _mcp_call(config.nse_quote_url, NSE_QUOTE_TOOL, {"symbol": canonical[:-3]})
                )
                stock = response["stock"]
                if stock["symbol"] != canonical[:-3]:
                    raise ValueError("NSE returned a different symbol")
                raw_price, stamp, source = (
                    stock["lastTradedPrice"],
                    stock["latestTimestamp"],
                    "NSE CM Market MCP",
                )
            elif config.bse_url:
                stock = _bse_call(config, "quote", canonical[:-3])
                if stock["symbol"] != canonical[:-3] or stock["exchange"] != exchange:
                    raise ValueError("BSE returned a different listing")
                raw_price, stamp, source = (
                    stock["price"],
                    stock["observed_at"],
                    "Configured BSE feed",
                )
            else:
                raw_price, stamp = asyncio.run(
                    _bse_mcp_quote(config.bse_mcp_quote_url, canonical[:-3])
                )
                source = "BSE website via local MCP"
            return _validated_quote(raw_price, stamp, canonical, exchange, source, False)
        except Exception as exc:
            logger.warning(
                "%s quote unavailable for %s (%s)", exchange, canonical, type(exc).__name__
            )
    try:
        info = yf.Ticker(canonical).info
        if info.get("symbol") not in (None, canonical):
            raise ValueError("Yahoo returned a different listing")
        return _validated_quote(
            info.get("regularMarketPrice") or info.get("currentPrice"),
            info.get("regularMarketTime"),
            canonical,
            exchange,
            "Yahoo Finance",
            primary,
        )
    except Exception:
        return {
            "symbol": canonical,
            "exchange": exchange,
            "price": None,
            "observed_at": None,
            "observed_on": None,
            "source": "Yahoo Finance",
            "status": "missing",
            "fallback": primary,
            "price_basis": None,
            "quote_type": None,
        }


def completion_quote(symbol: str, asset_type: str, trade_date: str) -> dict | None:
    if (
        asset_type == "stock"
        and trade_date
        and not is_historical(trade_date)
        and indian_listing(symbol)
    ):
        return equity_quote(symbol)
    return None
