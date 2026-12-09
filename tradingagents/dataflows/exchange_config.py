"""Configuration for exchange-first Indian equity market data."""

from dataclasses import dataclass
from datetime import time
from os import getenv
from zoneinfo import ZoneInfo

NSE_HISTORY_URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
NSE_QUOTE_URL = "https://mcp.nseindia.in/cmmkt/mcp"
NSE_HISTORY_TOOL = "get_stock_history"
NSE_QUOTE_TOOL = "cm_get_stock_quote"
BSE_MCP_QUOTE_TOOL = "bse_quote"
BSE_MCP_CODE_TOOL = "bse_get_scrip_code"
INDIA_TZ = ZoneInfo("Asia/Kolkata")
CASH_SESSION_OPEN = time(9, 15)
CASH_SESSION_CLOSE = time(15, 30)
QUOTE_MAX_AGE_MINUTES = 15
OFF_SESSION_QUOTE_MAX_AGE_DAYS = 4
EXCHANGE_TIMEOUT_SECONDS = 8
HISTORY_CACHE_SECONDS = 300
INDICATOR_HISTORY_DAYS = 400


@dataclass(frozen=True)
class ExchangeConfig:
    nse_enabled: bool
    nse_history_url: str
    nse_quote_url: str
    bse_url: str
    bse_token: str
    bse_mcp_quote_url: str


def exchange_config() -> ExchangeConfig:
    return ExchangeConfig(
        nse_enabled=getenv("TRADINGAGENTS_NSE_MCP_ENABLED", "").lower() in {"1", "true", "yes"},
        nse_history_url=getenv("TRADINGAGENTS_NSE_MCP_HISTORY_URL") or NSE_HISTORY_URL,
        nse_quote_url=getenv("TRADINGAGENTS_NSE_MCP_QUOTE_URL") or NSE_QUOTE_URL,
        bse_url=(getenv("TRADINGAGENTS_BSE_DATA_URL") or "").rstrip("/"),
        bse_token=getenv("TRADINGAGENTS_BSE_DATA_TOKEN") or "",
        bse_mcp_quote_url=getenv("TRADINGAGENTS_BSE_MCP_QUOTE_URL") or "",
    )
