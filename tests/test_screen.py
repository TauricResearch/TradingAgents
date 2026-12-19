"""The screen: momentum and value factors from bars and statements, percentile
scores among the basket that ignore what is missing, the day's cache, and the
CLI table. Sources are fakes.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pandas as pd
import pytest

from tradingagents import screen
from tradingagents.dataflows.config import set_config


def _bars(n=260, start=50.0, step=0.1, volume=1_000_000):
    closes = [start + step * i for i in range(n)]
    return pd.DataFrame({"Date": pd.bdate_range(end="2026-10-24", periods=n), "Open": closes, "High": closes,
                         "Low": closes, "Close": closes, "Volume": [volume] * (n - 5) + [volume * 2] * 5})


def _statement(rows):
    return pd.DataFrame([{"period": p, "name": n, "value": v, "unit": "VNĐ"} for p, n, v in rows])


INCOME = _statement([(f"20{y}-Q{q}", "Profit After Tax for Shareholders of Parent Company", v)
                     for (y, q), v in zip([(26, 2), (26, 1), (25, 4), (25, 3), (25, 2), (25, 1), (24, 4), (24, 3)],
                                          [12, 11, 10, 9, 10, 8, 8, 7], strict=True)]
                    + [(f"20{y}-Q{q}", "Net Revenue", v)
                       for (y, q), v in zip([(26, 2), (26, 1), (25, 4), (25, 3), (25, 2), (25, 1), (24, 4), (24, 3)],
                                            [100, 95, 90, 88, 80, 78, 75, 70], strict=True)])
BALANCE = _statement([("2026-Q2", "Owners Equity", 200.0), ("2026-Q1", "Owners Equity", 190.0)])


@pytest.mark.unit
def test_momentum_metrics_from_bars():
    m = screen.momentum_metrics(_bars())
    assert m["last_close"] == pytest.approx(50 + 0.1 * 259)
    assert m["ret_20d"] == pytest.approx(2.0 / (50 + 0.1 * 239)) and m["above_ma200"] > 0
    assert m["volume_ratio"] == pytest.approx((2_000_000 * 5 / 5) / ((55 * 1_000_000 + 5 * 2_000_000) / 60))
    assert m["rsi"] == 100.0 and m["rsi_band"] == 0.0        # a straight line up is overbought
    short = screen.momentum_metrics(_bars(n=30))
    assert short["ret_60d"] is None and short["above_ma200"] is None and short["volume_ratio"] is None


@pytest.mark.unit
def test_fundamental_metrics_from_statements():
    f = screen.fundamental_metrics(INCOME, BALANCE, shares=10.0, price_vnd=60.0)
    assert f["market_cap"] == 600.0
    assert f["pe"] == pytest.approx(600 / 42) and f["pb"] == pytest.approx(3.0) and f["roe"] == pytest.approx(42 / 200)
    assert f["profit_growth_q"] == pytest.approx(12 / 10 - 1)            # 2026-Q2 on 2025-Q2
    assert f["profit_growth_ttm"] == pytest.approx(42 / 33 - 1)          # last four on the four before
    assert f["revenue_growth_q"] == pytest.approx(100 / 80 - 1)
    assert f["latest_period"] == "2026-Q2"
    # Dated 2026-05-01, 2026-Q2 (due 2026-08-14) and 2026-Q1 (due 2026-04-30 — filed) read as: Q1 known, Q2 not.
    dated = screen.fundamental_metrics(INCOME, BALANCE, shares=10.0, price_vnd=60.0, as_of="2026-05-01")
    assert dated["latest_period"] == "2026-Q1" and dated["pe"] == pytest.approx(600 / (11 + 10 + 9 + 10))
    assert dated["pb"] == pytest.approx(600 / 190)          # the equity on file then
    assert screen.fundamental_metrics(INCOME, BALANCE, 10.0, 60.0, as_of="2024-01-01")["pe"] is None
    bank = _statement([("2026-Q3", "Net Profit After Tax", 5.0), ("2026-Q2", "Net Profit After Tax", 4.0)])
    assert screen.fundamental_metrics(bank, pd.DataFrame(), None, None)["pe"] is None
    assert screen.fundamental_metrics(bank, pd.DataFrame(), None, None)["profit_growth_q"] is None


@pytest.mark.unit
def test_scores_are_percentiles_among_peers_and_ignore_what_is_missing():
    rows = [
        {"symbol": "A", "ret_20d": 0.10, "ret_60d": 0.2, "above_ma50": 0.05, "rsi_band": 1.0, "pe": 8.0, "roe": 0.20,
         "profit_growth_q": 0.3},
        {"symbol": "B", "ret_20d": 0.05, "ret_60d": 0.1, "above_ma50": 0.01, "rsi_band": 0.8, "pe": 12.0, "roe": 0.10,
         "profit_growth_q": 0.1},
        {"symbol": "C", "ret_20d": -0.02, "ret_60d": -0.1, "above_ma50": -0.05, "rsi_band": 0.5, "pe": None, "roe": None},
        {"symbol": "D", "foreign_net_ratio": 0.5},                       # one factor is no score
    ]
    scored = {r["symbol"]: r for r in screen.score(rows)}
    assert scored["A"]["short"] > scored["B"]["short"] > scored["C"]["short"]
    assert scored["A"]["long"] > scored["B"]["long"] and scored["C"]["long"] is None
    assert scored["C"]["combined"] == scored["C"]["short"]              # the long score is simply absent
    assert scored["D"]["short"] is None and scored["D"]["combined"] is None
    assert scored["A"]["ranks"]["pe"] > scored["B"]["ranks"]["pe"]       # cheaper ranks higher
    assert [r["symbol"] for r in screen.score(rows)] == ["A", "B", "C", "D"]
    assert screen.reasons(scored["D"]).startswith("no score: too few factors")


@pytest.mark.unit
def test_the_reasons_name_the_numbers():
    text = screen.reasons({"ret_20d": 0.081, "above_ma50": 0.03, "rsi": 58.2, "pe": 9.21, "roe": 0.18,
                           "profit_growth_q": 0.15, "foreign_net_ratio": 0.12, "notes": [], "short": 0.7, "long": 0.6})
    assert text == "20d +8.1%, above MA50 +3.0%, RSI 58, foreign net +12.0% of vol, P/E 9.2, ROE 18.0%, profit YoY +15.0%"


@pytest.mark.unit
def test_a_listing_s_metrics_combine_bars_the_quote_and_statements(monkeypatch):
    from tradingagents.dataflows.vendors import vnstock_source as vs

    library = SimpleNamespace(
        Fundamental=lambda source="fhsc": SimpleNamespace(equity=lambda c: SimpleNamespace(
            income_statement=lambda **k: INCOME, balance_sheet=lambda **k: BALANCE)))
    monkeypatch.setattr(vs, "_vnstock", lambda: library)
    monkeypatch.setattr(vs, "_exceptions", lambda: None)
    monkeypatch.setattr(vs, "fetch_bars", lambda code, start, end, kind="stock": _bars())
    row = screen.listing_metrics("FPT", {"price": 75_900.0, "volume": 1000.0, "foreign_buy": 300.0, "foreign_sell": 100.0,
                                         "shares": 10.0})
    assert row["price_vnd"] == 75_900.0 and row["foreign_net_ratio"] == pytest.approx(0.2)
    assert row["market_cap"] == 759_000.0 and row["pe"] == pytest.approx(759_000 / 42) and row["notes"] == []
    # Loaded once, computed for two dates: the later sees one more quarter and a different price.
    data = screen.load_listing("FPT", "2025-01-01", "2026-10-24", shares=10.0)
    june = screen.metrics_as_of(data, "2026-06-30")
    october = screen.metrics_as_of(data, "2026-10-24")
    assert june["latest_period"] == "2026-Q1" and october["latest_period"] == "2026-Q2"
    assert june["price_vnd"] < october["price_vnd"] and june["foreign_net_ratio"] is None
    monkeypatch.setattr(vs, "fetch_bars", lambda *a, **k: (_ for _ in ()).throw(vs.VendorUnavailableError("down")))
    row = screen.listing_metrics("FPT", None)
    assert row["notes"] == ["prices: down"] and row.get("ret_20d") is None and row["pe"] is None


@pytest.mark.unit
def test_the_pass_is_cached_per_day(monkeypatch, tmp_path):
    set_config({"data_cache_dir": str(tmp_path)})
    monkeypatch.setattr(screen, "universe", lambda basket: ["A", "B"])
    monkeypatch.setattr(screen, "day_quotes", lambda basket: {})
    monkeypatch.setattr(screen, "PACE_SECONDS", 0)
    monkeypatch.setattr(screen, "RETRY_SECONDS", 0)
    reads = []
    monkeypatch.setattr(screen, "listing_metrics", lambda code, quote, as_of: reads.append(code) or
                        {"symbol": code, "ret_20d": 0.1 if code == "A" else 0.0, "notes": []})
    first = screen.run_screen("VN30", as_of="2026-10-24")
    second = screen.run_screen("VN30", as_of="2026-10-24")
    assert reads == ["A", "B"] and [r["symbol"] for r in first] == ["A", "B"] == [r["symbol"] for r in second]
    cached = json.loads((tmp_path / "screen-VN30-2026-10-24.json").read_text())
    assert cached[0]["as_of"] == "2026-10-24"
    screen.run_screen("VN30", as_of="2026-10-24", refresh=True)
    assert reads == ["A", "B", "A", "B"]


@pytest.mark.unit
def test_expected_quarter():
    assert screen._expected_quarter("2026-11-01") == "2026-Q3"   # after 30 Oct
    assert screen._expected_quarter("2026-10-29") == "2026-Q2"   # before 30 Oct
    assert screen._expected_quarter("2026-08-01") == "2026-Q2"   # after 30 Jul
    assert screen._expected_quarter("2026-05-01") == "2026-Q1"   # after 30 Apr
    assert screen._expected_quarter("2026-03-01") == "2025-Q4"   # after 28 Feb
    assert screen._expected_quarter("2026-02-01") == "2025-Q3"   # before 28 Feb


@pytest.mark.unit
def test_statements_cache_skips_fetch_when_fresh(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from tradingagents.dataflows.vendors import vnstock_source as vs

    set_config({"data_cache_dir": str(tmp_path)})
    fetch_count = []

    library = SimpleNamespace(
        Fundamental=lambda source="fhsc": SimpleNamespace(equity=lambda c: SimpleNamespace(
            income_statement=lambda **k: (fetch_count.append(1), INCOME)[1],
            balance_sheet=lambda **k: BALANCE)))
    monkeypatch.setattr(vs, "_vnstock", lambda: library)
    monkeypatch.setattr(vs, "_exceptions", lambda: None)

    inc1, bal1, notes1 = screen._load_statements("FPT", "2026-10-01")
    assert len(fetch_count) == 1 and notes1 == []
    assert inc1 is not None and not inc1.empty

    inc2, bal2, notes2 = screen._load_statements("FPT", "2026-10-01")
    assert len(fetch_count) == 1  # no second fetch — cache hit (Q2 >= expected Q2)
    assert inc2 is not None


@pytest.mark.unit
def test_statements_cache_refreshes_when_new_quarter(monkeypatch, tmp_path):
    set_config({"data_cache_dir": str(tmp_path)})

    # Seed cache with Q2 data (latest period in INCOME is 2026-Q2)
    cache_dir = tmp_path / "statements"
    cache_dir.mkdir()
    blob = {"quarter": "2026-Q2", "fetched_at": "2026-08-01T00:00:00",
            "income": INCOME.to_dict(orient="list"), "balance": BALANCE.to_dict(orient="list")}
    (cache_dir / "FPT.json").write_text(json.dumps(blob))

    # as_of in Q2's window → cache hit
    inc, bal, notes = screen._load_statements("FPT", "2026-10-29")
    assert inc is not None and notes == []

    # as_of after Q3 deadline → cache stale, needs fetch
    from types import SimpleNamespace

    from tradingagents.dataflows.vendors import vnstock_source as vs
    fetch_count = []
    q3_income = _statement([("2026-Q3", "Profit After Tax for Shareholders of Parent Company", 15)])
    library = SimpleNamespace(
        Fundamental=lambda source="fhsc": SimpleNamespace(equity=lambda c: SimpleNamespace(
            income_statement=lambda **k: (fetch_count.append(1), q3_income)[1],
            balance_sheet=lambda **k: BALANCE)))
    monkeypatch.setattr(vs, "_vnstock", lambda: library)
    monkeypatch.setattr(vs, "_exceptions", lambda: None)

    inc3, bal3, notes3 = screen._load_statements("FPT", "2026-11-01")
    assert len(fetch_count) == 1  # fetched because Q3 expected


@pytest.mark.unit
def test_only_known_baskets_are_screened():
    with pytest.raises(ValueError, match="Unknown basket"):
        screen.universe("HOSE")


@pytest.mark.unit
def test_cli_screen_prints_the_table_and_runs_the_deep_analyses(monkeypatch):
    from typer.testing import CliRunner

    import cli.main as m

    rows = screen.score([
        {"symbol": "FPT", "price_vnd": 75_900.0, "ret_20d": 0.08, "ret_60d": 0.1, "above_ma50": 0.02, "rsi_band": 1.0,
         "pe": 9.2, "roe": 0.18, "profit_growth_q": 0.2, "notes": [], "as_of": "2026-10-24"},
        {"symbol": "HPG", "price_vnd": 21_000.0, "ret_20d": 0.02, "ret_60d": 0.0, "above_ma50": -0.01, "rsi_band": 0.6,
         "pe": 12.0, "roe": 0.10, "profit_growth_q": 0.05, "notes": [], "as_of": "2026-10-24"},
    ])
    monkeypatch.setattr(screen, "run_screen", lambda basket, as_of=None, refresh=False, progress=None: rows)
    ran = []
    monkeypatch.setattr(m, "run_analysis", lambda **kw: ran.append(kw["flags"]["ticker"]))
    result = CliRunner().invoke(m.app, ["screen", "VN30", "--top", "2", "--deep", "1"])
    assert result.exit_code == 0, result.output
    assert "FPT.VN" in result.output and "75,900" in result.output and "P/E 9.2" in result.output
    assert result.output.index("FPT.VN") < result.output.index("HPG.VN")
    assert ran == ["FPT.VN"]
    assert CliRunner().invoke(m.app, ["screen", "VN30", "--horizon", "sideways"]).exit_code == 1
