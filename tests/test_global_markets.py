"""The world's markets at their last close before a Vietnamese session."""

import pandas as pd
import pytest

from tradingagents import global_markets


def _closes(symbol, start, end):
    if symbol == "^IXIC":
        raise OSError("down")
    days = pd.to_datetime(["2026-10-30", "2026-11-02"])
    if symbol == "^TNX":
        return pd.Series([4.92, 4.89], index=days)
    if symbol == "BZ=F":
        return pd.Series([100.0], index=days[:1])          # one close: no change to tell
    return pd.Series([100.0, 101.0], index=days)


@pytest.mark.unit
def test_the_snapshot_reads_each_market_s_last_two_closes():
    asked = []

    def closes(symbol, start, end):
        asked.append((start, end))
        return _closes(symbol, start, end)

    rows = {r["name"]: r for r in global_markets.snapshot("2026-11-03", closes)}
    assert asked[0] == ("2026-09-19", "2026-11-03")       # the day itself is still trading: excluded
    assert rows["S&P 500"]["change"] == pytest.approx(0.01) and rows["S&P 500"]["date"] == "2026-11-02"
    assert global_markets.change_text(rows["US 10-year yield"]) == "-3 bp"
    assert "Nasdaq" not in rows and "Brent oil" not in rows
    table = global_markets.table(list(rows.values()))
    assert "| S&P 500 | 101.00 | +1.00% | n/a | n/a | 2026-11-02 |" in table   # too few closes for a trend
    assert global_markets.table([]) == ""


@pytest.mark.unit
def test_the_snapshot_tells_the_trend_over_5_and_20_sessions():
    days = pd.bdate_range(end="2026-11-02", periods=21)
    prices = pd.Series([100.0] * 16 + [110.0] * 4 + [121.0], index=days)
    yields = pd.Series([5.00] * 16 + [4.90] * 4 + [4.80], index=days)
    rows = {r["name"]: r for r in global_markets.snapshot(
        "2026-11-03", lambda symbol, start, end: yields if symbol == "^TNX" else prices)}
    gold = rows["Gold"]
    assert gold["change"] == pytest.approx(0.10) and gold["change_5"] == pytest.approx(0.21)
    assert gold["change_20"] == pytest.approx(0.21)
    assert global_markets.change_text(rows["US 10-year yield"], "change_20") == "-20 bp"
    assert "| Bitcoin | 121.00 | +10.00% | +21.00% | +21.00% | 2026-11-02 |" in global_markets.table(list(rows.values()))
