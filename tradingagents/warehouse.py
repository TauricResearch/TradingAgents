"""The warehouse: one SQLite file that answers questions across days.

The JSON files stay the record (the journal, the paper account, the rankings, the research
notes); the warehouse is derived from them, so it can always be rebuilt (``rebuild``) and is
brought up to date after every morning and evening (``sync``). One row per fact, keyed by
what makes it unique, so syncing twice changes nothing:

- ``days``: a basket's day: breadth, index closes, the plan's exposure, drift, why to re-rank
- ``equity_daily``: the real and the paper account's capital and cash each evening, with the VN30
- ``positions_daily``: each listing held each evening, real and paper
- ``orders`` and ``guard_decisions``: what the plan asked each morning and evening, and what the guard let through
- ``executions``: the real account's matched trades
- ``paper_trades``: the paper account's fills
- ``holdings_reviews``: each holding's action and levels, morning and evening
- ``scan_alerts``: what the session's scans raised, first seen
- ``rankings`` and ``picks``: every ranking, its stance and its picks
- ``research_calls``: the brokers' ratings and targets

The view ``v_equity`` sets the real account, the paper account and the VN30 side by side,
each as a return from its start: the paper account's starting capital (``accounts``), the
real account's first evening (deposits and withdrawals are not told apart).
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    basket TEXT, account TEXT, started TEXT, initial REAL,
    PRIMARY KEY (basket, account));
CREATE TABLE IF NOT EXISTS days (
    basket TEXT, day TEXT, above_ma50 REAL, above_ma200 REAL, up_20d REAL, foreign_net REAL,
    vnindex REAL, vn30 REAL, ranked_on TEXT, exposure_pct REAL, drift REAL, rerank TEXT, written_at TEXT,
    PRIMARY KEY (basket, day));
CREATE TABLE IF NOT EXISTS equity_daily (
    basket TEXT, day TEXT, account TEXT, capital REAL, cash REAL, stocks_pct REAL, vn30 REAL,
    PRIMARY KEY (basket, day, account));
CREATE TABLE IF NOT EXISTS positions_daily (
    basket TEXT, day TEXT, account TEXT, symbol TEXT, shares REAL, price REAL, cost REAL, pct REAL,
    PRIMARY KEY (basket, day, account, symbol));
CREATE TABLE IF NOT EXISTS orders (
    basket TEXT, day TEXT, part TEXT, account TEXT, symbol TEXT, side TEXT, shares REAL, price REAL,
    PRIMARY KEY (basket, day, part, account, symbol, side));
CREATE TABLE IF NOT EXISTS guard_decisions (
    basket TEXT, day TEXT, part TEXT, account TEXT, symbol TEXT, side TEXT, asked REAL, shares REAL,
    status TEXT, reasons TEXT,
    PRIMARY KEY (basket, day, part, account, symbol, side));
CREATE TABLE IF NOT EXISTS executions (
    basket TEXT, day TEXT, account_no TEXT, trade_id TEXT, order_id TEXT, symbol TEXT, side TEXT,
    order_shares REAL, order_price REAL, shares REAL, price REAL, time TEXT,
    PRIMARY KEY (basket, day, account_no, trade_id, order_id, time, shares, price));
CREATE TABLE IF NOT EXISTS paper_trades (
    basket TEXT, day TEXT, symbol TEXT, side TEXT, shares REAL, price REAL, fees REAL, time TEXT,
    source TEXT, asked REAL,
    PRIMARY KEY (basket, day, symbol, side, time, shares));
CREATE TABLE IF NOT EXISTS holdings_reviews (
    basket TEXT, day TEXT, part TEXT, symbol TEXT, action TEXT, conviction INTEGER, stop REAL,
    take_profit REAL, add_low REAL, add_high REAL, reason TEXT, change_if TEXT,
    PRIMARY KEY (basket, day, part, symbol));
CREATE TABLE IF NOT EXISTS scan_alerts (
    basket TEXT, day TEXT, at TEXT, level TEXT, symbol TEXT, kind TEXT, message TEXT,
    PRIMARY KEY (basket, day, symbol, kind, level));
CREATE TABLE IF NOT EXISTS rankings (
    file TEXT PRIMARY KEY, basket TEXT, as_of TEXT, stance TEXT, exposure_pct REAL, target_pct REAL,
    summary TEXT, picks_return REAL, basket_return REAL, benchmark_return REAL, capital_return REAL);
CREATE TABLE IF NOT EXISTS picks (
    file TEXT, rank INTEGER, symbol TEXT, weight_pct REAL, action TEXT, buy_on INTEGER, entry_zone TEXT,
    stop TEXT, reason TEXT,
    PRIMARY KEY (file, symbol));
CREATE TABLE IF NOT EXISTS research_calls (
    note TEXT, broker TEXT, report_date TEXT, kind TEXT, title TEXT, symbol TEXT, rating TEXT, target_price REAL,
    PRIMARY KEY (note, symbol));
CREATE VIEW IF NOT EXISTS v_equity AS
    SELECT e.basket, e.day, e.account, e.capital, e.cash, e.vn30,
           e.capital / COALESCE((SELECT a.initial FROM accounts a WHERE a.basket = e.basket AND a.account = e.account),
                                (SELECT f.capital FROM equity_daily f WHERE f.basket = e.basket AND f.account = e.account
                                 ORDER BY f.day LIMIT 1)) - 1 AS return_since_start,
           e.vn30 / (SELECT f.vn30 FROM equity_daily f WHERE f.basket = e.basket AND f.account = e.account
                     AND f.vn30 IS NOT NULL ORDER BY f.day LIMIT 1) - 1 AS vn30_since_start
    FROM equity_daily e;
"""
TABLES = ("accounts", "days", "equity_daily", "positions_daily", "orders", "guard_decisions", "executions", "paper_trades",
          "holdings_reviews", "scan_alerts", "rankings", "picks", "research_calls")


def db_path(config: dict) -> Path:
    """``warehouse_path`` (the default config puts it at ~/.tradingagents/data/tradingagents.db),
    else a file in ``results_dir``."""
    given = config.get("warehouse_path")
    return Path(given).expanduser() if given else Path(config["results_dir"]).expanduser() / "warehouse.db"


def connect(config: dict) -> sqlite3.Connection:
    path = db_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def _put(conn: sqlite3.Connection, table: str, row: dict) -> None:
    cols = ", ".join(row)
    conn.execute(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


# --- the journal ---------------------------------------------------------------------------------

def ingest_day(conn: sqlite3.Connection, basket: str, day: str, body: dict) -> None:
    """One day of the journal: its evening's facts, both parts' orders, guard decisions and reviews,
    and the executions kept."""
    from tradingagents import executions

    evening = body.get("evening") or {}
    if evening:
        breadth, closes, plan = evening.get("breadth") or {}, evening.get("closes") or {}, evening.get("plan") or {}
        _put(conn, "days", {"basket": basket, "day": day, "above_ma50": breadth.get("above_ma50"),
                            "above_ma200": breadth.get("above_ma200"), "up_20d": breadth.get("up_20d"),
                            "foreign_net": breadth.get("foreign_net"), "vnindex": closes.get("VNINDEX"),
                            "vn30": closes.get("VN30"), "ranked_on": plan.get("ranked_on"),
                            "exposure_pct": plan.get("exposure_pct"), "drift": evening.get("drift"),
                            "rerank": "; ".join(evening.get("rerank") or []), "written_at": evening.get("written_at")})
        acct = evening.get("account")
        if acct:
            _put(conn, "equity_daily", {"basket": basket, "day": day, "account": "real", "capital": acct.get("capital"),
                                        "cash": acct.get("cash"), "stocks_pct": acct.get("stocks_pct"),
                                        "vn30": closes.get("VN30")})
            for symbol, p in (acct.get("positions") or {}).items():
                _put(conn, "positions_daily", {"basket": basket, "day": day, "account": "real", "symbol": symbol,
                                               "shares": p.get("shares"), "price": p.get("price"), "cost": p.get("cost"),
                                               "pct": p.get("pct")})
    for part in ("morning", "evening"):
        rec = body.get(part) or {}
        for o in rec.get("orders") or []:
            _put(conn, "orders", {"basket": basket, "day": day, "part": part, "account": "real", "symbol": o["symbol"],
                                  "side": o["side"], "shares": o.get("shares"), "price": o.get("price")})
        for key, account in (("guard", "real"), ("paper_orders", "paper")):
            for d in rec.get(key) or []:
                _put(conn, "guard_decisions", {"basket": basket, "day": day, "part": part, "account": account,
                                               "symbol": d["symbol"], "side": d["side"], "asked": d.get("asked"),
                                               "shares": d.get("shares"), "status": d.get("status"),
                                               "reasons": "; ".join(d.get("reasons") or [])})
        for p in ((rec.get("holdings_review") or {}).get("positions") or []):
            _put(conn, "holdings_reviews", {"basket": basket, "day": day, "part": part, "symbol": p["symbol"],
                                            **{k: p.get(k) for k in ("action", "conviction", "stop", "take_profit",
                                                                     "add_low", "add_high", "reason", "change_if")}})
    for a in (body.get("scans") or {}).get("alerts") or []:
        _put(conn, "scan_alerts", {"basket": basket, "day": day, "at": a.get("at"), "level": a["level"],
                                   "symbol": a["symbol"], "kind": a["kind"], "message": a.get("message")})
    for m in executions.kept(body):
        _put(conn, "executions", {"basket": basket, "day": day, "account_no": m.get("account") or "",
                                  "trade_id": m.get("trade_id") or "", "order_id": m.get("order_id") or "",
                                  "symbol": m["symbol"], "side": m["side"], "order_shares": m.get("order_shares"),
                                  "order_price": m.get("order_price"), "shares": m.get("shares"), "price": m.get("price"),
                                  "time": m.get("time") or ""})


# --- the paper account, the rankings, the research -----------------------------------------------

def ingest_paper(conn: sqlite3.Connection, basket: str, state: dict) -> None:
    _put(conn, "accounts", {"basket": basket, "account": "paper", "started": state.get("started"),
                            "initial": state.get("initial")})
    for e in state.get("equity") or []:
        _put(conn, "equity_daily", {"basket": basket, "day": e["day"], "account": "paper", "capital": e.get("value"),
                                    "cash": e.get("cash"), "stocks_pct": None, "vn30": e.get("vn30")})
    for t in state.get("trades") or []:
        _put(conn, "paper_trades", {"basket": basket, "day": t["day"], "symbol": t["symbol"], "side": t["side"],
                                    "shares": t["shares"], "price": t["price"], "fees": t.get("fees"),
                                    "time": t.get("time") or "", "source": t.get("source"), "asked": t.get("asked")})


def ingest_rankings(conn: sqlite3.Connection, config: dict, basket: str) -> None:
    from tradingagents import rank

    for path, r in rank.load_rankings(config, basket):
        stance, outcome = r.get("stance") or {}, r.get("outcome") or {}
        _put(conn, "rankings", {"file": path.name, "basket": r.get("basket_name", basket), "as_of": r.get("as_of"),
                                "stance": stance.get("stance"), "exposure_pct": stance.get("exposure_pct"),
                                "target_pct": stance.get("target_pct"), "summary": r.get("summary"),
                                "picks_return": outcome.get("picks_return"), "basket_return": outcome.get("basket_return"),
                                "benchmark_return": outcome.get("benchmark_return"),
                                "capital_return": outcome.get("capital_return")})
        for p in r.get("picks") or []:
            _put(conn, "picks", {"file": path.name, "rank": p.get("rank"), "symbol": p["symbol"],
                                 "weight_pct": p.get("weight_pct"), "action": rank.action(p), "buy_on": rank.buy_on(p),
                                 "entry_zone": p.get("entry_zone"), "stop": p.get("stop"), "reason": p.get("reason")})


def ingest_research(conn: sqlite3.Connection, config: dict) -> None:
    from tradingagents import research

    for n in research.load_notes(config):
        for c in n.get("calls") or [{"symbol": "", "rating": None, "target_price": None}]:
            _put(conn, "research_calls", {"note": n.get("note"), "broker": n.get("broker"), "report_date": n.get("report_date"),
                                          "kind": n.get("kind"), "title": n.get("title"), "symbol": c["symbol"],
                                          "rating": c.get("rating"), "target_price": c.get("target_price")})


# --- keeping it current ----------------------------------------------------------------------------

def sync(config: dict, basket: str, days: list[str] | None = None) -> None:
    """Bring the warehouse up to date from the records: the given journal days (every day when
    None), the paper account, the rankings and the research notes."""
    from tradingagents import daily, paper

    conn = connect(config)
    try:
        with conn:
            for day, body in daily.journal(config, basket):
                if days is None or day in days:
                    ingest_day(conn, basket.upper(), day, body)
            state = paper.load(config, basket)
            if state:
                ingest_paper(conn, basket.upper(), state)
            ingest_rankings(conn, config, basket)
            ingest_research(conn, config)
    finally:
        conn.close()


def rebuild(config: dict, basket: str) -> dict[str, int]:
    """Drop every table and build them again from the records; returns each table's row count."""
    conn = connect(config)
    try:
        with conn:
            conn.execute("DROP VIEW IF EXISTS v_equity")
            for table in TABLES:
                conn.execute(f"DROP TABLE IF EXISTS {table}")
            conn.executescript(SCHEMA)
    finally:
        conn.close()
    sync(config, basket)
    conn = connect(config)
    try:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
    finally:
        conn.close()


def query(config: dict, sql: str, params: tuple = ()) -> tuple[list[str], list[tuple]]:
    """Run a read-only query; returns its columns and rows."""
    path = db_path(config)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True) if path.exists() else connect(config)
    try:
        cur = conn.execute(sql, params)
        return [d[0] for d in cur.description or []], cur.fetchall()
    finally:
        conn.close()

