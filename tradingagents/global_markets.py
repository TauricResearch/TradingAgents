"""The world's markets as a Vietnamese session opens: the last close of the US and Asian
indices, oil, gold, the dollar, the US 10-year yield, the dong and bitcoin, against the close
before it and over 5 and 20 sessions, from Yahoo Finance. Read by the morning check and the
Market Strategist as context for Vietnamese stocks; nothing here is traded."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, timedelta

from tradingagents import tracing

logger = logging.getLogger(__name__)

# (name, Yahoo symbol, kind): an index or a price moves in percent, a yield in basis points.
MARKETS = (
    ("S&P 500", "^GSPC", "index"),
    ("Nasdaq", "^IXIC", "index"),
    ("Nikkei 225", "^N225", "index"),
    ("Hang Seng", "^HSI", "index"),
    ("Brent oil", "BZ=F", "price"),
    ("Gold", "GC=F", "price"),
    ("US dollar index", "DX-Y.NYB", "index"),
    ("US 10-year yield", "^TNX", "yield"),
    ("USD/VND", "VND=X", "price"),
    ("Bitcoin", "BTC-USD", "price"),   # trades every day: a read on the appetite for risk
)
TREND_SESSIONS = (5, 20)


def _since(series, kind: str, sessions: int) -> float | None:
    """The change over ``sessions``, in basis points for a yield; None with too few closes."""
    if len(series) <= sessions:
        return None
    last, before = float(series.iloc[-1]), float(series.iloc[-1 - sessions])
    return (last - before) * 100 if kind == "yield" else last / before - 1


@tracing.tool("world_markets")
def snapshot(day: str, closes: Callable | None = None) -> list[dict]:
    """Each market's last close before ``day`` (a session still trading on ``day`` is not
    closed), its date, its change from the close before and over ``TREND_SESSIONS`` (None with
    too few closes); a market that cannot be read is left out (logged)."""
    if closes is None:
        from tradingagents.dataflows.vendors.yahoo.market import get_closes

        closes = get_closes
    start = (date.fromisoformat(day) - timedelta(days=45)).isoformat()   # room for 20 sessions and the holidays
    end = day                         # Yahoo's end is exclusive
    out = []
    for name, symbol, kind in MARKETS:
        try:
            series = closes(symbol, start, end)
            series = series[series > 0].dropna()
        except Exception as exc:  # noqa: BLE001 — one market missing does not stop the rest
            logger.warning("%s (%s) unavailable: %s", name, symbol, exc)
            continue
        if len(series) < 2:
            continue
        out.append({"name": name, "symbol": symbol, "kind": kind, "close": float(series.iloc[-1]),
                    "change": _since(series, kind, 1),
                    **{f"change_{n}": _since(series, kind, n) for n in TREND_SESSIONS},
                    "date": series.index[-1].strftime("%Y-%m-%d")})
    return out


def change_text(row: dict, field: str = "change") -> str:
    value = row.get(field)
    if value is None:
        return "n/a"
    return f"{value:+.0f} bp" if row["kind"] == "yield" else f"{value:+.2%}"


def table(rows: list[dict]) -> str:
    """The snapshot as a markdown table, for a prompt or a report."""
    if not rows:
        return ""
    lines = ["| Market | Close | Change | 5 sessions | 20 sessions | Date |", "|---|---|---|---|---|---|"]
    lines += [f"| {r['name']} | {r['close']:,.2f} | {change_text(r)} | {change_text(r, 'change_5')} "
              f"| {change_text(r, 'change_20')} | {r['date']} |" for r in rows]
    return "\n".join(lines)
