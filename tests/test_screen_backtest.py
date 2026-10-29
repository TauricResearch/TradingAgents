"""The screen backtest: forward returns from the first close after a date, picks per
horizon and date, the top-versus-bottom cells, the CSV, and the CLI table. The
basket is synthetic: listings with known trends, scored as of each grid date.
"""

from __future__ import annotations

import pandas as pd
import pytest

from tradingagents import screen_backtest as sb


def _listing(symbol, daily, periods=330, profit=10.0):
    """Bars rising ``daily`` a session from 2025-06-02, and statements with a constant profit."""
    dates = pd.bdate_range(start="2025-06-02", periods=periods)
    closes = [50.0 * (1 + daily) ** i for i in range(periods)]
    bars = pd.DataFrame({"Date": dates, "Open": closes, "High": closes, "Low": closes, "Close": closes,
                         "Volume": [1_000_000] * periods})
    quarters = ["2026-Q2", "2026-Q1", "2025-Q4", "2025-Q3", "2025-Q2", "2025-Q1", "2024-Q4", "2024-Q3"]
    income = pd.DataFrame([{"period": q, "name": "Profit After Tax for Shareholders of Parent Company", "value": profit,
                            "unit": "VNĐ"} for q in quarters])
    balance = pd.DataFrame([{"period": q, "name": "Owners Equity", "value": 400.0, "unit": "VNĐ"} for q in quarters])
    return {"symbol": symbol, "bars": bars, "income": income, "balance": balance, "shares": 10.0, "notes": []}


DATA = {"UP": _listing("UP", 0.004), "FLAT": _listing("FLAT", 0.0), "DOWN": _listing("DOWN", -0.003),
        "CHEAP": _listing("CHEAP", 0.001, profit=40.0)}


@pytest.mark.unit
def test_forward_return_enters_at_the_first_close_after_the_date():
    bars = DATA["UP"]["bars"]
    entry, ret = sb.forward_return(bars, "2026-03-13", 20)         # a Friday: entry is Monday the 16th
    assert entry == "2026-03-16" and ret == pytest.approx(1.004 ** 20 - 1)
    entry, ret = sb.forward_return(bars, "2027-12-31", 20)         # past the bars: no return
    assert (entry, ret) == (None, None)
    assert sb.forward_return(None, "2026-03-13", 20) == (None, None)


@pytest.mark.unit
def test_the_benchmark_is_valued_over_the_listing_s_own_sessions():
    bars = DATA["UP"]["bars"]
    etf = pd.Series([100.0 + i for i in range(400)], index=pd.bdate_range(start="2025-05-01", periods=400))
    bench = sb.benchmark_return(etf, "2026-03-16", bars, "2026-03-13", 20)
    exit_ = bars[bars["Date"] > pd.Timestamp("2026-03-13")].reset_index(drop=True).loc[20, "Date"]
    assert bench == pytest.approx(etf.asof(exit_) / etf.asof(pd.Timestamp("2026-03-16")) - 1)
    assert sb.benchmark_return(pd.Series(dtype=float), "2026-03-16", bars, "2026-03-13", 20) is None


@pytest.mark.unit
def test_the_uptrend_tops_the_short_horizon_and_the_cheap_one_the_long(monkeypatch):
    etf = pd.Series([100.0] * 400, index=pd.bdate_range(start="2025-05-01", periods=400))
    result = sb.run("VN30", "2026-02-02", "2026-04-30", every=30, top=1, data=DATA, etf=etf)
    assert result.dates == ["2026-02-02", "2026-03-04", "2026-04-03"]
    short_top = {p.symbol for p in result.picks if p.horizon == "short"}
    long_top = {p.symbol for p in result.picks if p.horizon == "long"}
    assert short_top == {"UP"} and long_top == {"CHEAP"}
    assert {p.symbol for p in result.bottoms if p.horizon == "short"} == {"DOWN"}
    top20 = result.cells[("short", "top", 20)]
    bottom20 = result.cells[("short", "bottom", 20)]
    assert top20.count == 3 and top20.mean_return == pytest.approx(1.004 ** 20 - 1)
    assert top20.mean_alpha == pytest.approx(top20.mean_return)        # the ETF is flat
    assert top20.beat_basket_rate == 1.0 and bottom20.beat_basket_rate == 0.0
    assert bottom20.mean_return < result.basket_mean[20] < top20.mean_return
    assert result.notes == []
    frame = sb.picks_frame(result)
    assert set(frame.columns) >= {"date", "horizon", "group", "symbol", "ret_20d", "alpha_60d"}
    assert len(frame) == 3 * 3 * 2            # dates x horizons x (top + bottom), one pick each


@pytest.mark.unit
def test_a_date_too_close_to_the_end_has_no_60_day_return():
    etf = pd.Series(dtype=float)
    result = sb.run("VN30", "2026-07-01", "2026-07-01", every=10, top=1, data=DATA, etf=etf)
    pick = next(p for p in result.picks if p.horizon == "short")
    assert 20 in pick.returns and 60 not in pick.returns          # bars end in early September
    assert "alphas are against the basket's mean" in result.notes[0]
    assert pick.alphas[20] == pytest.approx(pick.returns[20] - result.basket_mean[20])


@pytest.mark.unit
def test_cli_screen_backtest_prints_the_cells(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    import cli.main as m

    etf = pd.Series([100.0] * 400, index=pd.bdate_range(start="2025-05-01", periods=400))
    result = sb.run("VN30", "2026-02-02", "2026-04-30", every=30, top=1, data=DATA, etf=etf)
    monkeypatch.setattr(sb, "run", lambda *a, **k: result)
    out = tmp_path / "picks.csv"
    run = CliRunner().invoke(m.app, ["screen-backtest", "VN30", "--start", "2026-02-02", "--csv", str(out)])
    assert run.exit_code == 0, run.output
    assert "short" in run.output and "top" in run.output and "bottom" in run.output and "+8.31%" in run.output
    assert out.is_file() and "UP" in out.read_text()
