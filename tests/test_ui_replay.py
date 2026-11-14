"""Tests for the replay / backtest engine."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest


@pytest.fixture
def market_db(tmp_path):
    db = tmp_path / "market.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE bars_1m "
        "(symbol TEXT, ts TEXT, day TEXT, open REAL, high REAL, low REAL, close REAL, volume INT)"
    )
    # HDB on 2026-10-01: two bars, prices in VND (collect stores full VND)
    con.execute(
        "INSERT INTO bars_1m VALUES "
        "('HDB','2026-10-01 09:15','2026-10-01', 22000, 22500, 21800, 22300, 1000)"
    )
    con.execute(
        "INSERT INTO bars_1m VALUES "
        "('HDB','2026-10-01 09:16','2026-10-01', 22300, 22400, 22100, 22200, 800)"
    )
    # TCB on 2026-10-01
    con.execute(
        "INSERT INTO bars_1m VALUES "
        "('TCB','2026-10-01 09:15','2026-10-01', 21000, 21500, 20800, 21300, 500)"
    )
    # HDB on 2026-10-02
    con.execute(
        "INSERT INTO bars_1m VALUES "
        "('HDB','2026-10-02 09:15','2026-10-02', 22500, 23000, 22400, 22800, 900)"
    )
    con.commit()
    con.close()
    return db


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------


def test_load_sessions(market_db):
    from tradingagents.ui.replay import _load_sessions

    assert _load_sessions(market_db) == ["2026-10-01", "2026-10-02"]


def test_db_minutes_returns_vnd(market_db):
    from tradingagents.ui.replay import _db_minutes

    con = sqlite3.connect(market_db)
    mins = _db_minutes(con, "HDB", "2026-10-01")
    assert mins is not None and len(mins) == 2
    assert mins[0]["close"] == 22_300.0
    assert mins[0]["time"] == "09:15"
    con.close()


def test_db_minutes_missing_symbol(market_db):
    from tradingagents.ui.replay import _db_minutes

    con = sqlite3.connect(market_db)
    assert _db_minutes(con, "FPT", "2026-10-01") is None
    con.close()


def test_db_bar(market_db):
    from tradingagents.ui.replay import _db_bar

    con = sqlite3.connect(market_db)
    bar = _db_bar(con, "HDB", "2026-10-01")
    assert bar is not None
    assert bar["Open"] == 22_000.0
    assert bar["High"] == 22_500.0
    assert bar["Low"] == 21_800.0
    assert bar["Close"] == 22_200.0
    con.close()


def test_close_prices(market_db):
    from tradingagents.ui.replay import _close_prices

    con = sqlite3.connect(market_db)
    prices = _close_prices(con, "2026-10-01")
    assert prices["HDB"] == 22_200.0
    assert prices["TCB"] == 21_300.0
    con.close()


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def _test_config(tmp_path: Path, market_db: Path) -> dict:
    results = tmp_path / "results"
    results.mkdir(exist_ok=True)
    return {
        "results_dir": str(results),
        "market_db_path": str(market_db),
        "default_model": "test",
    }


def _seed_ranking(config: dict, symbols: list[str] | None = None):
    """Write a minimal ranking JSON that rank.watch can load."""
    symbols = symbols or ["HDB"]
    rankings_dir = Path(config["results_dir"]) / "rankings"
    rankings_dir.mkdir(parents=True, exist_ok=True)
    picks = [
        {
            "rank": i + 1,
            "symbol": s,
            "weight_pct": 10.0,
            "action": "buy",
            "buy_on": 0,
            "entry_zone": [20_000, 23_000],
            "stop": 19_000,
            "reason": "test",
        }
        for i, s in enumerate(symbols)
    ]
    ranking = {
        "basket": "VN30",
        "as_of": "2026-09-28",
        "stance": {
            "stance": "neutral",
            "exposure_pct": 30.0,
            "tranches": [],
            "reduce_if": "none",
            "reduce_rule": None,
            "reduce_to_pct": None,
            "rationale": "test stance",
        },
        "picks": picks,
    }
    path = rankings_dir / "VN30_2026-09-28.json"
    path.write_text(json.dumps(ranking), encoding="utf-8")


def _wait_done(engine, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = engine.snapshot()
        if snap["status"] == "done":
            return snap
        time.sleep(0.05)
    raise TimeoutError(f"engine still {engine.snapshot()['status']} after {timeout}s")


# ---------------------------------------------------------------------------
# ReplayEngine
# ---------------------------------------------------------------------------


def test_replay_runs_all_sessions(market_db, tmp_path, monkeypatch):
    from tradingagents.ui.replay import ReplayEngine

    config = _test_config(tmp_path, market_db)
    _seed_ranking(config)
    # Stub index bars to avoid network
    monkeypatch.setattr("tradingagents.rank._index_bars", lambda code, as_of: _empty_df())
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=0)
    _wait_done(engine)
    snap = engine.snapshot()
    assert snap["status"] == "done"
    assert len(snap["equity_curve"]) == 2


def test_replay_no_ranking(market_db, tmp_path, monkeypatch):
    from tradingagents.ui.replay import ReplayEngine

    config = _test_config(tmp_path, market_db)
    monkeypatch.setattr("tradingagents.rank._index_bars", lambda code, as_of: _empty_df())
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=0)
    _wait_done(engine)
    assert engine.snapshot()["trades"] == []


def test_replay_missing_symbol(market_db, tmp_path, monkeypatch):
    from tradingagents.ui.replay import ReplayEngine

    config = _test_config(tmp_path, market_db)
    _seed_ranking(config, symbols=["FPT"])
    monkeypatch.setattr("tradingagents.rank._index_bars", lambda code, as_of: _empty_df())
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=0)
    _wait_done(engine)
    assert engine.snapshot()["status"] == "done"


def test_pause_resume(market_db, tmp_path, monkeypatch):
    from tradingagents.ui.replay import ReplayEngine

    config = _test_config(tmp_path, market_db)
    _seed_ranking(config)
    monkeypatch.setattr("tradingagents.rank._index_bars", lambda code, as_of: _empty_df())
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=100)
    engine.pause()
    assert engine.snapshot()["status"] == "paused"
    engine.resume()
    _wait_done(engine)
    assert engine.snapshot()["status"] == "done"


def test_seek_to_start(market_db, tmp_path, monkeypatch):
    from tradingagents.ui.replay import ReplayEngine

    config = _test_config(tmp_path, market_db)
    _seed_ranking(config)
    monkeypatch.setattr("tradingagents.rank._index_bars", lambda code, as_of: _empty_df())
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=0)
    _wait_done(engine)
    engine.seek(0)
    _wait_done(engine)
    snap = engine.snapshot()
    assert len(snap["equity_curve"]) == 2


def test_start_replaces_running(market_db, tmp_path, monkeypatch):
    from tradingagents.ui.replay import ReplayEngine

    config = _test_config(tmp_path, market_db)
    _seed_ranking(config)
    monkeypatch.setattr("tradingagents.rank._index_bars", lambda code, as_of: _empty_df())
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=100)
    engine.start(config, "VN30", capital=5_000_000, speed=0)
    _wait_done(engine)
    assert engine.snapshot()["equity_curve"][0]["equity"] <= 5_000_000


def _empty_df():
    import pandas as pd

    return pd.DataFrame(columns=["Date", "Open", "High", "Low", "Close", "Volume"])
