"""Storage: records written whole, the warehouse derived from them, upkeep and backups."""

import json
import os
import sqlite3
import tarfile
import time

import pandas as pd
import pytest

from tests.test_daily import ROWS, _closes, _plan
from tests.test_rank import _book
from tradingagents import daily, paper, upkeep, warehouse
from tradingagents.dataflows.files import write_json


@pytest.fixture
def config(tmp_path):
    cfg = {"results_dir": str(tmp_path / "logs"), "final_reports_dir": str(tmp_path / "final"),
           "research_dir": str(tmp_path / "research"), "data_cache_dir": str(tmp_path / "cache"),
           "memory_log_path": str(tmp_path / "memory" / "trading_memory.md"),
           "warehouse_path": str(tmp_path / "data" / "tradingagents.db")}
    _plan(cfg)
    return cfg


@pytest.mark.unit
def test_a_record_is_written_whole_or_not_at_all(tmp_path, monkeypatch):
    path = tmp_path / "a.json"
    write_json(path, {"v": 1})

    def broken(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", broken)
    with pytest.raises(OSError):
        write_json(path, {"v": 2})
    assert json.loads(path.read_text()) == {"v": 1} and list(tmp_path.glob("*.tmp")) == []


@pytest.mark.unit
def test_a_part_run_again_keeps_its_earlier_runs(config):
    for n in range(7):
        daily.write_day(config, "VN30", "2026-11-04", "evening", {"n": n})
    body = daily.read_day(config, "VN30", "2026-11-04")
    assert body["evening"]["n"] == 6 and [r["n"] for r in body["evening_runs"]] == [1, 2, 3, 4, 5]
    assert body["schema_version"] == daily.SCHEMA_VERSION


def _day(config):
    index = {"VNINDEX": _closes([1700], start="2026-11-03"), "VN30": _closes([1800], start="2026-11-03")}
    paper.start(config, "VN30", 10_000_000, day="2026-11-03")
    fills = [{"account": "0001N1", "trade_id": "t1", "symbol": "HDB", "side": "buy", "order_shares": 28,
              "order_price": 21_900, "shares": 28, "price": 21_900, "time": "10:41"}]
    bars = {("HDB", "2026-11-03"): {"Open": 21_800, "High": 21_900, "Low": 21_700, "Close": 21_800}}
    daily.morning(config, "VN30", _book(10_000_000, TCB=433), today="2026-11-03", news=False, holdings=False,
                  index_bars=lambda c, t: index[c], price={"HDB": 21_800, "TCB": 21_400}.get,
                  world_closes=lambda *a: pd.Series(dtype=float))
    daily.evening(config, "VN30", _book(10_000_000, TCB=433), today="2026-11-03", index_bars=lambda c, t: index[c],
                  rows=ROWS, holdings=False, price={"HDB": 21_800, "TCB": 21_400}.get, executions=lambda: fills,
                  paper_bar=lambda c, d: bars.get((c, d)), paper_minutes=lambda c, d: None)


@pytest.mark.unit
def test_the_routines_keep_the_warehouse_current(config):
    _day(config)
    _cols, rows = warehouse.query(config, "SELECT account, capital FROM equity_daily ORDER BY account")
    assert [r[0] for r in rows] == ["paper", "real"]
    one = lambda sql: warehouse.query(config, sql)[1][0][0]  # noqa: E731
    assert one("SELECT above_ma50 FROM days") == 0.5 and one("SELECT vn30 FROM days") == 1800
    assert one("SELECT COUNT(*) FROM positions_daily WHERE account = 'real' AND symbol = 'TCB'") == 1
    assert one("SELECT COUNT(*) FROM executions WHERE trade_id = 't1'") == 1
    assert one("SELECT COUNT(*) FROM paper_trades WHERE symbol = 'HDB'") == 1
    assert one("SELECT COUNT(*) FROM guard_decisions WHERE account = 'paper'") >= 1
    assert one("SELECT COUNT(*) FROM picks") == 1 and one("SELECT stance FROM rankings") == "defensive"
    assert one("SELECT return_since_start FROM v_equity WHERE account = 'real'") == 0
    # The paper account's return is from its starting capital, not from its first evening.
    assert one("SELECT return_since_start FROM v_equity WHERE account = 'paper'") == pytest.approx(
        one("SELECT capital FROM equity_daily WHERE account = 'paper'") / 10_000_000 - 1)
    assert one("SELECT initial FROM accounts WHERE account = 'paper'") == 10_000_000


@pytest.mark.unit
def test_the_warehouse_rebuilds_from_the_records_the_same(config):
    _day(config)
    before = {t: warehouse.query(config, f"SELECT COUNT(*) FROM {t}")[1][0][0] for t in warehouse.TABLES}
    warehouse.sync(config, "VN30")                                    # syncing again adds nothing
    assert {t: warehouse.query(config, f"SELECT COUNT(*) FROM {t}")[1][0][0] for t in warehouse.TABLES} == before
    assert warehouse.rebuild(config, "VN30") == before
    with pytest.raises(sqlite3.OperationalError):
        warehouse.query(config, "DELETE FROM days")                   # queries are read-only


@pytest.mark.unit
def test_housekeeping_lists_then_deletes_only_what_is_old(config, tmp_path):
    old, new = tmp_path / "logs" / "reports" / "VN30_old", tmp_path / "logs" / "reports" / "VN30_new"
    for d in (old, new):
        d.mkdir(parents=True)
        (d / "complete_report.html").write_text("x" * 1000)
    (tmp_path / "cache").mkdir()
    stale = tmp_path / "cache" / "HPG-TCBS-data.csv"
    stale.write_text("y")
    past = time.time() - 90 * 86_400
    os.utime(old, (past, past))
    os.utime(stale, (past, past))
    found = upkeep.housekeeping(config)
    assert [p.name for p, _b in found] == ["VN30_old", "HPG-TCBS-data.csv"] and old.exists()   # listed, kept
    upkeep.housekeeping(config, apply=True)
    assert not old.exists() and not stale.exists() and new.exists()


@pytest.mark.unit
def test_a_backup_holds_the_records_but_not_the_sign_in_the_pages_or_the_cache(config, tmp_path):
    _day(config)
    (tmp_path / "logs" / "reports" / "x").mkdir(parents=True)
    (tmp_path / "logs" / "reports" / "x" / "complete_report.html").write_text("page")
    (tmp_path / "logs" / "tcbs-auth.json").write_text("secret")
    (tmp_path / "memory").mkdir()
    (tmp_path / "memory" / "trading_memory.md").write_text("lessons")
    path = upkeep.backup(config, tmp_path / "backups")
    with tarfile.open(path) as tar:
        names = tar.getnames()
    assert "logs/journal/VN30/2026-11-03.json" in names and "logs/paper/VN30.json" in names
    assert "memory/trading_memory.md" in names and "data/tradingagents.db" in names
    assert not any("reports/" in n or "tcbs-auth" in n or n.startswith("cache") for n in names)


@pytest.mark.unit
def test_the_db_commands(config, monkeypatch):
    from typer.testing import CliRunner

    import cli.main
    from cli.main import app

    _day(config)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(cli.main.console, "width", 200)
    out = CliRunner().invoke(app, ["db", "summary"]).output
    assert "Tài khoản so với VN30" in out and "paper" in out and "Lớp rủi ro" in out
    out = CliRunner().invoke(app, ["db", "sql", "SELECT symbol FROM paper_trades"]).output
    assert "HDB" in out
    assert CliRunner().invoke(app, ["db", "sql", "DROP TABLE days"]).exit_code == 1
    assert "paper_trades" in CliRunner().invoke(app, ["db", "rebuild"]).output
