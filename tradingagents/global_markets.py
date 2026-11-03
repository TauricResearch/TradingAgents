"""The world's markets as a Vietnamese session opens: the last close of the US and Asian
indices, oil, gold, the dollar, the US 10-year yield and the dong, against the close
before it, from Yahoo Finance. Read by the morning check and the Market Strategist."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, timedelta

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
)


def snapshot(day: str, closes: Callable | None = None) -> list[dict]:
    """Each market's last close before ``day`` (a session still trading on ``day`` is not
    closed), its date and its change from the close before; a market that cannot be read
    is left out (logged)."""
    if closes is None:
        from tradingagents.dataflows.vendors.yahoo.market import get_closes

        closes = get_closes
    start = (date.fromisoformat(day) - timedelta(days=10)).isoformat()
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
        last, prev = float(series.iloc[-1]), float(series.iloc[-2])
        change = (last - prev) * 100 if kind == "yield" else last / prev - 1
        out.append({"name": name, "symbol": symbol, "kind": kind, "close": last, "change": change,
                    "date": series.index[-1].strftime("%Y-%m-%d")})
    return out


def change_text(row: dict) -> str:
    return f"{row['change']:+.0f} bp" if row["kind"] == "yield" else f"{row['change']:+.2%}"


def table(rows: list[dict]) -> str:
    """The snapshot as a markdown table, for a prompt or a report."""
    if not rows:
        return ""
    lines = ["| Market | Close | Change | Date |", "|---|---|---|---|"]
    lines += [f"| {r['name']} | {r['close']:,.2f} | {change_text(r)} | {r['date']} |" for r in rows]
    return "\n".join(lines)
